// Plays duels through the shipped FDADuelUI: a scripted mouse and keyboard on a recording canvas.
//
// The player clicks whatever the board offers at that moment, at a random size of window, against random
// opponents, from the deck picker to the result screen. Every frame is checked: nothing clickable or readable
// may lie outside the window, the duel must keep moving, and its result must reach the profile.

#include "DAHUD.h"
#include "DADeckLogic.h"
#include "DAOpponentSubsystem.h"
#include "DAProfileSubsystem.h"
#include "DAPuzzleRuntime.h"
#include "DAStorySubsystem.h"

// The host reads the board's hit targets and state; it never calls anything private.
#define private public
#include "DADuelEngine.h"
#include "DADuelUI.h"
#undef private

#include <map>
#include <set>

namespace
{
	struct FHost
	{
		ADAHUD Hud;
		FDADuelUI Ui{ &Hud };
		UCanvas Canvas;
		FRandomStream Random;
		std::string FrameDir;
		std::map<std::string, int> Problems;
		std::map<std::string, int> Clicks;
		std::map<std::string, int> Frames;
		int64 FrameCount = 0;
		std::set<std::string> LastText;
		/** Card names the player has had a fair look at in this duel. */
		std::set<std::string> Known;
		std::string PublicLog;

		void Problem(const std::string& Text) { ++Problems[Text]; }

		static std::string Quote(const std::string& In)
		{
			std::string Out = "\"";
			for (const char C : In)
			{
				if (C == '"' || C == '\\') Out += '\\';
				if ((unsigned char)C >= 0x20) Out += C;
			}
			return Out + "\"";
		}

		/** Writes the frame for render_frame.py, a few of each kind. */
		void Save(const std::string& Kind)
		{
			if (FrameDir.empty() || Frames[Kind] >= 3) return;
			const std::string Path = FrameDir + "/" + Kind + "_" + std::to_string(++Frames[Kind]) + ".json";
			FILE* F = std::fopen(Path.c_str(), "wb");
			if (!F) return;
			std::fprintf(F, "{\"w\":%g,\"h\":%g,\"items\":[", Canvas.ClipX, Canvas.ClipY);
			const char* Sep = "";
			for (const FDrawCommand& C : Canvas.Commands)
			{
				std::fprintf(F, "%s[%d,%.1f,%.1f,%.1f,%.1f,%.4f,%.4f,%.4f,%.4f,%s,%.2f,%g,%g,%g,%g]\n", Sep, (int)C.Kind, C.X, C.Y, C.W, C.H,
					C.Color.R, C.Color.G, C.Color.B, C.Color.A, Quote(C.Label).c_str(), C.Size, C.U0, C.V0, C.U1, C.V1);
				Sep = ",";
			}
			std::fprintf(F, "]}\n");
			std::fclose(F);
		}

		void CheckFrame()
		{
			// Only text that stays where it was counts as laid out: banners and cut-ins slide in from the side.
			std::set<std::string> Text;
			// The board shakes on damage; allow for that and for the text outline.
			const float Slack = 4.f + FMath::Abs(Ui.DuelShakeX) + FMath::Abs(Ui.DuelShakeY);
			const auto Outside = [&](double X, double Y, double W, double H)
			{
				return X < -Slack || Y < -Slack || X + W > Canvas.ClipX + Slack || Y + H > Canvas.ClipY + Slack;
			};
			const std::string Mode = "mode " + std::to_string((int)Ui.DuelMode) + ": ";
			for (const FDuelHitTarget& Hit : Ui.DuelHitTargets)
			{
				if (Hit.Action != "skipfx" && Outside(Hit.X, Hit.Y, Hit.W, Hit.H)) Problem(Mode + "button outside the window: " + Hit.Action.S);
				if (Hit.W < 1.f || Hit.H < 1.f) Problem(Mode + "empty button: " + Hit.Action.S);
			}
			for (const FDrawCommand& C : Canvas.Commands)
			{
				if (!std::isfinite(C.X + C.Y + C.W + C.H + C.Color.A)) Problem(Mode + "draw call without a finite position");
				if (C.Kind != FDrawCommand::Text || C.Color.A < 0.5f) continue;
				const std::string Key = C.Label + "@" + std::to_string((int)C.X) + "," + std::to_string((int)C.Y);
				Text.insert(Key);
				if (LastText.count(Key) && Outside(C.X, C.Y, C.W, C.H)) Problem(Mode + "text outside the window: " + C.Label.substr(0, 48));
				if (Ui.DuelPileType != EDuelPileType::None) continue;
				for (const FDuelHitTarget& Hit : Ui.DuelHitTargets)
				{
					// A button's label is centred on it; cards are taller than buttons.
					const double MidX = C.X + C.W * 0.5, MidY = C.Y + C.H * 0.5;
					if (Hit.Action == "skipfx" || Hit.Action == "pile" || Hit.H > 60.f * Ui.DuelScale || !Hit.Contains(FVector2D(MidX, MidY))) continue;
					if (FMath::Abs(MidX - Hit.X - Hit.W * 0.5) < 3.0 && C.W > Hit.W) Problem(Mode + "label wider than its button (" + Hit.Action.S + "): " + C.Label.substr(0, 48));
				}
			}
			LastText = Text;
		}

		static std::string Upper(std::string Text)
		{
			for (char& C : Text) C = (char)std::toupper((unsigned char)C);
			return Text;
		}

		/** The opponent's hand, Deck and face-down cards may not be named anywhere on the screen. */
		void CheckSecrets()
		{
			if (Ui.DuelMode != EDuelUiMode::Duel || !Ui.DuelEngine) return;
			const FDuelEngine& Engine = *Ui.DuelEngine;
			std::set<std::string> Secret;
			std::map<std::string, std::string> Scans;
			for (EDuelOwner Owner : { EDuelOwner::Player, EDuelOwner::Opponent })
			{
				const FDuelSide& Side = Engine.GetSide(Owner);
				const bool bOpponent = Owner == EDuelOwner::Opponent;
				const auto Look = [&](const FDuelCard& Card, bool bHidden)
				{
					if (!Card.IsValid()) return;
					(bHidden ? Secret : Known).insert(Upper(Card.Data.Name.S));
					if (bHidden) Scans["/" + std::to_string(Card.Data.Id) + "."] = Upper(Card.Data.Name.S);
				};
				for (const FDuelCard& C : Side.Hand) Look(C, bOpponent && !Engine.IsHandRevealed(Owner));
				for (const FDuelCard& C : Side.Deck) if (bOpponent) Look(C, true);
				for (const FDuelCard& C : Side.Monsters) Look(C, bOpponent && !C.bFaceUp);
				for (const FDuelCard& C : Side.Spells) Look(C, bOpponent && !C.bFaceUp);
				Look(Side.Field, bOpponent && !Side.Field.bFaceUp);
				for (const FDuelCard& C : Side.Graveyard) Look(C, false);
				for (const FDuelCard& C : Side.Banished) Look(C, false);
			}
			// A search lists the player's own Deck.
			if (const FDuelChoiceRequest* Request = Engine.GetPendingChoice())
			{
				for (const FDuelChoiceOption& Option : Request->Options)
				{
					const FDuelCard* Card = Option.CardUid ? Engine.FindCard(Option.CardUid) : nullptr;
					if (Card && Card->Owner == EDuelOwner::Player && Card->Controller == EDuelOwner::Player) Known.insert(Upper(Card->Data.Name.S));
				}
			}
			// What a card did in the open is public; what was drawn, Set or picked up face-down is not.
			for (const FDuelLogEntry& Entry : Engine.GetLog())
			{
				const std::string Line = Upper(Entry.Message.S);
				bool bPrivate = Entry.Tone == "debug";
				for (const char* Word : { " DRAWS ", " RETURNS ", " SETS ", " ATTACKS " }) bPrivate |= Line.find(Word) != std::string::npos;
				if (!bPrivate && PublicLog.find(Line + "\n") == std::string::npos) PublicLog += Line + "\n";
			}
			// Card text the player is allowed to read may mention other cards.
			std::string Reading;
			if (const FDuelCard* Card = Ui.GetDuelSelectedCard())
			{
				if (Card->Controller == EDuelOwner::Player || Card->bFaceUp) Reading = Upper(Card->Data.Description.S + Card->Data.Name.S);
			}
			for (const FDrawCommand& C : Canvas.Commands)
			{
				if (C.Kind != FDrawCommand::Text)
				{
					const size_t Slash = C.Label.rfind('/');
					const auto Scan = Slash == std::string::npos ? Scans.end() : Scans.find(C.Label.substr(Slash, C.Label.find('.', Slash) + 1 - Slash));
					if (Scan != Scans.end() && !Known.count(Scan->second) && PublicLog.find(Scan->second) == std::string::npos)
					{
						Problem("the opponent's secret card is shown, turn " + std::to_string(Engine.GetTurnNumber()) + ": " + Scan->second);
						Save("secret");
					}
					continue;
				}
				// A few effects let the player look through the opponent's hand.
				if (C.Label.size() < 4 || C.Label.rfind("Opponent's hand: ", 0) == 0) continue;
				const std::string Text = Upper(C.Label);
				for (const std::string& Name : Secret)
				{
					if (Known.count(Name) || Text.find(Name) == std::string::npos || Reading.find(Name) != std::string::npos || PublicLog.find(Name) != std::string::npos) continue;
					bool bPartOfKnown = false;
					for (const std::string& Other : Known) bPartOfKnown |= Other.find(Name) != std::string::npos && (Text.find(Other) != std::string::npos || Other.find(Text) != std::string::npos);
					if (!bPartOfKnown) { Problem("the opponent's secret card is named, turn " + std::to_string(Engine.GetTurnNumber()) + " " + (Engine.GetPendingChoice() ? "(" + Engine.GetPendingChoice()->Prompt.S + ")" : "") + ": " + C.Label.substr(0, 90)); Save("secret"); }
				}
			}
		}

		void Step(float Delta = 0.05f)
		{
			Hud.World.Seconds += Delta;
			Ui.Update(Delta);
			Hud.Controller.Pressed.clear();
			Canvas.Commands.clear();
			Ui.Draw(&Canvas);
			if (Ui.IsOpen()) { CheckFrame(); CheckSecrets(); }
			++FrameCount;
		}
		void Press(const FKey& Key) { Hud.Controller.Pressed.insert(Key.Name); Step(); }
		void Click(double X, double Y) { Hud.Controller.Mouse = FVector2D(X, Y); Press(EKeys::LeftMouseButton); }

		/** The target a click at this point reaches: the last one drawn there. */
		const FDuelHitTarget* TopAt(double X, double Y) const
		{
			for (int32 I = Ui.DuelHitTargets.Num() - 1; I >= 0; --I)
			{
				if (Ui.DuelHitTargets[I].Contains(FVector2D(X, Y))) return &Ui.DuelHitTargets[I];
			}
			return nullptr;
		}

		static int32 Weight(const FString& Action)
		{
			if (Action == "endturn") return 3;
			if (Action == "pile") return 1;
			if (Action == "select") return 2;
			if (Action == "skipfx") return 3;
			if (Action == "canceltribute" || Action == "position" || Action == "endbattle") return 1;
			if (Action == "choicecancel") return 3;
			if (Action == "attack" || Action == "choiceconfirm") return 60;
			if (Action == "summon" || Action == "special" || Action == "activatespell" || Action == "flip" || Action == "tribute") return 60;
			if (Action == "confirmtribute") return 90;
			return 8;
		}

		/** Clicks one of the visible controls, like a player who tries everything. */
		bool ClickSomething(const char* Only = nullptr)
		{
			TArray<FDuelHitTarget> Options;
			int32 Total = 0;
			for (const FDuelHitTarget& Hit : Ui.DuelHitTargets)
			{
				const FDuelHitTarget* Top = TopAt(Hit.X + Hit.W * 0.5, Hit.Y + Hit.H * 0.5);
				if (Top != &Hit || (Only && Hit.Action != Only)) continue;
				Options.Add(Hit);
				Total += Weight(Hit.Action);
			}
			if (Options.IsEmpty()) return false;
			int32 Pick = Random.RandHelper(Total);
			for (const FDuelHitTarget& Hit : Options)
			{
				Pick -= Weight(Hit.Action);
				if (Pick >= 0) continue;
				++Clicks[Hit.Action.S];
				Click(Hit.X + Hit.W * 0.5, Hit.Y + Hit.H * 0.5);
				return true;
			}
			return false;
		}

		void SaveInteresting()
		{
			if (FrameDir.empty()) return;
			const FDuelEngine& Engine = *Ui.DuelEngine;
			const FDuelChoiceRequest* Choice = Engine.GetPendingChoice();
			if (Ui.DuelCutInTime > 0.4f && Ui.DuelCutInAge > 0.5f) Save("cutin");
			else if (Choice && !Ui.IsDuelResponseHoldActive()) Save(Choice->Type == EDuelChoiceType::ChainResponse ? "response" : "choice");
			else if (Ui.DuelPileType != EDuelPileType::None) Save("pile");
			else if (Ui.IsDuelTributeMode()) Save("tribute");
			else if (Engine.IsAwaitingDiscard()) Save("discard");
			else if (Ui.DuelFx.Num() > 0 && Random.RandHelper(40) == 0) Save("animation");
			else if (Ui.DuelSelectedUid != 0 && !Ui.IsDuelPresentationActive() && Engine.GetTurnNumber() > 5)
			{
				Save(Engine.GetPhase() == EDuelPhase::Battle ? "battle" : "selected");
			}
		}

		bool PickDeck()
		{
			for (int32 Try = 0; Try < 60 && Ui.DuelMode == EDuelUiMode::DeckSelect; ++Try) ClickSomething("deck");
			return Ui.DuelMode == EDuelUiMode::Duel;
		}

		/** The opponent picks up a Set card the player is looking at; true once it happened. */
		bool PickUpSelectedCard()
		{
			FDuelEngine& Engine = *Ui.DuelEngine;
			if (!Engine.IsPlayerTurn() || Engine.HasPendingChoice() || Ui.IsDuelPresentationActive() || Ui.IsDuelTributeMode()) return false;
			const FDuelSide& Side = Engine.GetSide(EDuelOwner::Opponent);
			for (const TArray<FDuelCard>* Zone : { &Side.Spells, &Side.Monsters })
			{
				for (const FDuelCard& Card : *Zone)
				{
					FDuelCard Copy;
					if (!Card.IsValid() || Card.bFaceUp || Card.Owner != EDuelOwner::Opponent) continue;
					Ui.DuelSelectedUid = Card.Uid;
					Step();
					if (Engine.RemoveFromZone(Copy, Ui.DuelSelectedUid)) Engine.MoveToHand(Copy);
					Step();
					return true;
				}
			}
			return false;
		}

		/** Plays the open board to its result screen. */
		bool PlayBoard(const std::string& Name)
		{
			// The scripted player is no champion: a weakened opponent lets it see both result screens.
			if (Random.RandHelper(2) == 0) Ui.DuelEngine->SideRef(EDuelOwner::Opponent).LP = 1000;
			Known.clear();
			PublicLog.clear();
			std::string Before;
			int32 Idle = 0;
			bool bPickedUp = false;
			for (int32 Frame = 0; Ui.DuelMode == EDuelUiMode::Duel; ++Frame)
			{
				const FDuelEngine& Engine = *Ui.DuelEngine;
				const std::string Now = std::to_string(Engine.GetTurnNumber()) + "/" + std::to_string((int)Engine.GetPhase()) + "/" + std::to_string(Engine.GetLog().Num());
				Idle = Now == Before ? Idle + 1 : 0;
				Before = Now;
				if (Idle > 3000 || Frame > 60000)
				{
					Problem("the duel stopped moving: " + Name + " at " + Now);
					Save("stuck");
					return false;
				}
				SaveInteresting();
				if (!bPickedUp) bPickedUp = PickUpSelectedCard();
				const int32 Dice = Random.RandHelper(100);
				if (Dice < 40) Step();
				else if (Dice < 50) Press(EKeys::SpaceBar);
				else if (Dice < 52) Press(EKeys::Escape);
				else if (Dice < 53) Press(EKeys::B);
				else if (Dice < 54) Press(EKeys::Enter);
				else if (Dice < 55) Press(EKeys::One);
				else if (Dice < 56) Click(Random.FRand() * Canvas.ClipX, Random.FRand() * Canvas.ClipY);
				else if (!ClickSomething()) Step();
			}
			for (int32 I = 0; I < 40; ++I) Step();
			Save("result");
			if (Ui.DuelMode != EDuelUiMode::Result) Problem("no result screen: " + Name);
			return Ui.DuelMode == EDuelUiMode::Result;
		}
	};
}

int RunDuelUi(int32 Games, const char* FrameDir)
{
	static const FVector2D Windows[] = { { 1600, 900 }, { 1920, 1080 }, { 1280, 720 }, { 2560, 1080 }, { 1024, 768 }, { 3840, 2160 } };
	FHost Host;
	Host.FrameDir = FrameDir ? FrameDir : "";
	UDAProfileSubsystem* Profile = UGameInstance::Get()->GetSubsystem<UDAProfileSubsystem>();
	UDAOpponentSubsystem* Opponents = UGameInstance::Get()->GetSubsystem<UDAOpponentSubsystem>();
	UDAStorySubsystem* Story = UGameInstance::Get()->GetSubsystem<UDAStorySubsystem>();
	int32 Finished = 0, Wins = 0;
	for (int32 Game = 0; Game < Games; ++Game)
	{
		Host.Random.Initialize(Game * 7919 + 1);
		std::srand((unsigned)Game);
		const FVector2D Window = Host.FrameDir.empty() ? Windows[Game % UE_ARRAY_COUNT(Windows)] : Windows[0];
		Host.Canvas.ClipX = (float)Window.X;
		Host.Canvas.ClipY = (float)Window.Y;
		const FDAOpponentDef& Opponent = Opponents->GetOpponents()[Game % Opponents->GetOpponents().Num()];
		const std::string Name = Opponent.Id.S + " (game " + std::to_string(Game) + ")";

		// Every fourth duel belongs to the story, which waits for the result.
		const bool bStory = Game % 4 == 3;
		Story->bWaitingForDuel = bStory;
		const int32 StoryResults = Story->Results, TimeSpent = Story->TimeSpent, Dp = Profile->GetDP();
		const int32 Played = Opponents->GetWins(Opponent.Id) + Opponents->GetLosses(Opponent.Id) + Opponents->GetRuntimeState().Draws.FindRef(Opponent.Id);
		Host.Ui.OpenDeckSelect(Opponent.Id, Opponent.Name, Opponent.DefaultDeck, bStory ? TEXT("story") : TEXT("free"), !bStory);
		Host.Step();
		Host.Save("picker");
		if (Host.Random.RandHelper(3) == 0) Host.ClickSomething("decknext");
		if (!Host.PickDeck())
		{
			Host.Problem("the picker did not start a duel: " + Name);
			Host.Ui.CloseDuel();
			continue;
		}
		if (!Host.PlayBoard(Name)) { Host.Ui.CloseDuel(); continue; }

		++Finished;
		Wins += Host.Ui.bDuelResultWon;
		const int32 PlayedNow = Opponents->GetWins(Opponent.Id) + Opponents->GetLosses(Opponent.Id) + Opponents->GetRuntimeState().Draws.FindRef(Opponent.Id);
		if (PlayedNow != Played + 1) Host.Problem("the duel was recorded " + std::to_string(PlayedNow - Played) + " times: " + Name);
		if (bStory && Profile->GetDP() != Dp) Host.Problem("a story duel without DP paid out: " + Name);
		bool bWon = Host.Ui.bDuelResultWon;
		if (Host.Random.RandHelper(3) == 0)
		{
			// A rematch opens the picker again. Half the time the player plays it, half the time they back out;
			// the first duel counts either way.
			Host.ClickSomething("rematch");
			if (Host.Ui.DuelMode != EDuelUiMode::DeckSelect) Host.Problem("rematch did not open the picker: " + Name);
			if (Host.Random.RandHelper(2) == 0 && Host.PickDeck() && Host.PlayBoard(Name + " rematch"))
			{
				bWon |= Host.Ui.bDuelResultWon;
				if (bStory && Profile->GetDP() != Dp) Host.Problem("the rematch of a story duel without DP paid out: " + Name);
				if (bStory && Host.Ui.DuelOpponentDeckId != Opponent.DefaultDeck) Host.Problem("the rematch of a story duel changed the deck: " + Name);
			}
			Host.Press(EKeys::Escape);
		}
		else Host.ClickSomething("return");
		if (Host.Ui.IsOpen()) Host.Problem("the result screen did not close: " + Name);
		if (Story->TimeSpent != TimeSpent + 1) Host.Problem("the duel took no time of the day: " + Name);
		if (bStory && Story->Results != StoryResults + 1) Host.Problem("the story duel got no result: " + Name);
		if (bStory && Story->bLastWon != bWon) Host.Problem("the story duel got the wrong result: " + Name);
	}

	// Puzzles and practical exams open the board without a picker and hold their result for the exam.
	TArray<FDAPuzzleDefinition> Puzzles;
	FString Error;
	FDAPuzzleRuntime::LoadPuzzleDirectory(FPaths::Combine(FPaths::ProjectContentDir(), "Data/Puzzles"), Puzzles, Error);
	const TArray<FDADuelDeckOption> Decks = UGameInstance::Get()->GetSubsystem<UDADeckLogic>()->GetDuelDeckOptions();
	int32 ExamDuels = 0;
	for (int32 Game = 0; Game < Games / 2 && !Puzzles.IsEmpty(); ++Game)
	{
		Host.Random.Initialize(Game * 104729 + 5);
		const FDAPuzzleDefinition& Puzzle = Puzzles[Game * 7 % Puzzles.Num()];
		const FDAOpponentDef& Opponent = Opponents->GetOpponents()[Game % Opponents->GetOpponents().Num()];
		const bool bPuzzle = Game % 2 == 0;
		const std::string Name = bPuzzle ? "puzzle " + Puzzle.Id.S : "practical against " + Opponent.Id.S;
		FDuelScenario Scenario;
		if (!(bPuzzle ? FDAPuzzleRuntime::BuildScenario(Puzzle, Scenario, Error) && Host.Ui.StartScenarioDuel(Scenario, TEXT("timed_puzzle"), true, Error)
			: Host.Ui.StartPracticalDuel(Opponent.Id, Opponent.Name, Opponent.DefaultDeck, Decks[0].Deck.Id, 6, 600.f, Error)))
		{
			Host.Problem(Name + " did not start: " + Error.S);
			continue;
		}
		if (!Host.PlayBoard(Name)) { Host.Ui.CloseDuel(); continue; }
		Host.ClickSomething("return");
		FDAScenarioDuelResult Result;
		if (Host.Ui.IsOpen()) Host.Problem("the result screen did not close: " + Name);
		if (!Host.Ui.ConsumeScenarioDuelResult(Result) || Host.Ui.ConsumeScenarioDuelResult(Result)) Host.Problem("the exam did not get exactly one result: " + Name);
		++ExamDuels;
	}

	for (const auto& [Text, Count] : Host.Problems) std::printf("FAIL %s (%d frames)\n", Text.c_str(), Count);
	std::string Used;
	for (const auto& [Action, Count] : Host.Clicks) Used += " " + Action + ":" + std::to_string(Count);
	std::printf("Duel UI: %d of %d duels finished (%d won), %d exam duels, %lld frames, profile %d DP, clicks%s, RESULT %s\n", Finished, Games, Wins, ExamDuels,
		Host.FrameCount, Profile->GetDP(), Used.c_str(), Host.Problems.empty() && Finished == Games ? "PASS" : "FAIL");
	return Host.Problems.empty() && Finished == Games ? 0 : 1;
}
