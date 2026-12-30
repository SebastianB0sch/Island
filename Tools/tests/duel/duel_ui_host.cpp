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
#include <unordered_map>
#include <unordered_set>

namespace
{
	std::string Upper(std::string Text)
	{
		for (char& C : Text) C = (char)std::toupper((unsigned char)C);
		return Text;
	}

	/** Every card name in capitals, by number, and which of them a line of text contains. The screen is drawn a hundred
	 *  thousand times with mostly the same lines, so the answer for a line is kept. */
	class FCardNames
	{
		std::vector<std::string> Names;
		std::unordered_map<std::string, int32> Numbers;
		/** Card id -> the name it had last; a card can be renamed, so the text is compared. */
		std::unordered_map<int32, std::pair<std::string, int32>> ByCard;
		/** The names that begin with these two letters; there is a card called "7", so the second may be none. */
		std::unordered_map<int32, std::vector<int32>> ByStart;
		std::unordered_map<std::string, std::vector<int32>> Found;
		static int32 Start(const char* Text) { return (uint8)Text[0] << 8 | (uint8)Text[1]; }
	public:
		int32 Num() const { return (int32)Names.size(); }
		const std::string& operator[](int32 Number) const { return Names[Number]; }
		int32 Of(int32 CardId, const std::string& Name)
		{
			auto& [Known, Number] = ByCard[CardId];
			if (Known == Name && !Name.empty()) return Number;
			Known = Name;
			std::string Capitals = Upper(Name);
			const auto [Entry, bNew] = Numbers.try_emplace(Capitals, Num());
			if (bNew)
			{
				ByStart[Start(Capitals.c_str())].push_back(Num());
				Names.push_back(std::move(Capitals));
				Found.clear();
			}
			return Number = Entry->second;
		}
		const std::vector<int32>& In(const std::string& Line)
		{
			const auto [Entry, bNew] = Found.try_emplace(Line);
			if (bNew)
			{
				const std::string Text = Upper(Line);
				for (size_t At = 0; At < Text.size(); ++At) for (const int32 Key : { Start(Text.c_str() + At), (uint8)Text[At] << 8 })
				{
					const auto Bucket = ByStart.find(Key);
					if (Bucket == ByStart.end()) continue;
					for (const int32 Name : Bucket->second)
					{
						if (Text.compare(At, Names[Name].size(), Names[Name]) == 0 && std::find(Entry->second.begin(), Entry->second.end(), Name) == Entry->second.end()) Entry->second.push_back(Name);
					}
				}
			}
			return Entry->second;
		}
	};

	/** A set of card names that is cheap to empty and to ask. */
	struct FNameSet
	{
		std::vector<int32> List;
		std::vector<bool> Has;
		void Add(int32 Name)
		{
			if (Name >= (int32)Has.size()) Has.resize(Name + 256);
			if (!Has[Name]) List.push_back(Name);
			Has[Name] = true;
		}
		bool Contains(int32 Name) const { return Name < (int32)Has.size() && Has[Name]; }
		void Clear() { for (const int32 Name : List) Has[Name] = false; List.clear(); }
	};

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
		/** The frame before this one. */
		std::vector<FDrawCommand> LastCommands;
		bool bChecked = false;
		std::vector<const FDuelHitTarget*> Buttons;
		FCardNames Names;
		/** Card names the player has had a fair look at in this duel. */
		FNameSet Known;
		/** Names the player may not see now, and the cards that have them. */
		FNameSet Secret;
		std::vector<std::pair<int32, int32>> SecretCards;
		std::string PublicLog;
		/** The log as it was last read, and every line read in this duel. */
		std::vector<std::pair<std::string, std::string>> LogShown;
		std::unordered_set<std::string> LogRead;

		void ForgetDuel()
		{
			Known.Clear();
			PublicLog.clear();
			LogShown.clear();
			LogRead.clear();
		}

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
			// The board shakes on damage; allow for that and for the text outline.
			const float Slack = 4.f + FMath::Abs(Ui.DuelShakeX) + FMath::Abs(Ui.DuelShakeY);
			const auto Outside = [&](double X, double Y, double W, double H)
			{
				return X < -Slack || Y < -Slack || X + W > Canvas.ClipX + Slack || Y + H > Canvas.ClipY + Slack;
			};
			// Only text that stays where it was counts as laid out: banners and cut-ins slide in from the side.
			const auto Stayed = [&](const FDrawCommand& C)
			{
				return std::any_of(LastCommands.begin(), LastCommands.end(), [&C](const FDrawCommand& Last)
				{
					return Last.Kind == FDrawCommand::Text && !(Last.Color.A < 0.5f) && (int)Last.X == (int)C.X && (int)Last.Y == (int)C.Y && Last.Label == C.Label;
				});
			};
			const auto Mode = [&] { return "mode " + std::to_string((int)Ui.DuelMode) + ": "; };
			Buttons.clear();
			for (const FDuelHitTarget& Hit : Ui.DuelHitTargets)
			{
				if (Outside(Hit.X, Hit.Y, Hit.W, Hit.H) && Hit.Action != "skipfx") Problem(Mode() + "button outside the window: " + Hit.Action.S);
				if (Hit.W < 1.f || Hit.H < 1.f) Problem(Mode() + "empty button: " + Hit.Action.S);
				// A button's label is centred on it; cards are taller than buttons.
				if (Ui.DuelPileType == EDuelPileType::None && !(Hit.H > 60.f * Ui.DuelScale) && Hit.Action != "skipfx" && Hit.Action != "pile") Buttons.push_back(&Hit);
			}
			for (const FDrawCommand& C : Canvas.Commands)
			{
				if (!std::isfinite(C.X + C.Y + C.W + C.H + C.Color.A)) Problem(Mode() + "draw call without a finite position");
				if (C.Kind != FDrawCommand::Text || C.Color.A < 0.5f) continue;
				if (Outside(C.X, C.Y, C.W, C.H) && Stayed(C)) Problem(Mode() + "text outside the window: " + C.Label.substr(0, 48));
				const double MidX = C.X + C.W * 0.5, MidY = C.Y + C.H * 0.5;
				for (const FDuelHitTarget* Button : Buttons)
				{
					const FDuelHitTarget& Hit = *Button;
					if (C.W > Hit.W && FMath::Abs(MidX - Hit.X - Hit.W * 0.5) < 3.0 && Hit.Contains(FVector2D(MidX, MidY))) Problem(Mode() + "label wider than its button (" + Hit.Action.S + "): " + C.Label.substr(0, 48));
				}
			}
			bChecked = true;
		}

		/** The card whose picture this is (".../123.png"); 0 for any other picture. */
		static int32 PicturedCard(const std::string& Path)
		{
			const size_t Slash = Path.rfind('/');
			if (Slash == std::string::npos || Slash + 1 >= Path.size() || Path[Slash + 1] < '1' || Path[Slash + 1] > '9') return 0;
			char* End = nullptr;
			const long Id = std::strtol(Path.c_str() + Slash + 1, &End, 10);
			return *End == '.' ? (int32)Id : 0;
		}

		/** What a card did in the open is public; what was drawn, Set or picked up face-down is not. */
		void ReadLog(const TArray<FDuelLogEntry>& Log)
		{
			LogShown.resize(Log.Num());
			for (int32 I = 0; I < Log.Num(); ++I)
			{
				const FDuelLogEntry& Entry = Log[I];
				if (LogShown[I].second == Entry.Message.S && LogShown[I].first == Entry.Tone.S) continue;
				LogShown[I] = { Entry.Tone.S, Entry.Message.S };
				if (!LogRead.insert(Entry.Tone.S + "|" + Entry.Message.S).second) continue;
				const std::string Line = Upper(Entry.Message.S);
				bool bPrivate = Entry.Tone == "debug";
				for (const char* Word : { " DRAWS ", " RETURNS ", " SETS ", " ATTACKS " }) bPrivate |= Line.find(Word) != std::string::npos;
				if (!bPrivate && PublicLog.find(Line + "\n") == std::string::npos) PublicLog += Line + "\n";
			}
		}

		/** The opponent's hand, Deck and face-down cards may not be named anywhere on the screen. */
		void CheckSecrets()
		{
			if (Ui.DuelMode != EDuelUiMode::Duel || !Ui.DuelEngine) return;
			const FDuelEngine& Engine = *Ui.DuelEngine;
			Secret.Clear();
			SecretCards.clear();
			for (EDuelOwner Owner : { EDuelOwner::Player, EDuelOwner::Opponent })
			{
				const FDuelSide& Side = Engine.GetSide(Owner);
				const bool bOpponent = Owner == EDuelOwner::Opponent;
				const auto Look = [&](const FDuelCard& Card, bool bHidden)
				{
					if (!Card.IsValid()) return;
					const int32 Name = Names.Of(Card.Data.Id, Card.Data.Name.S);
					(bHidden ? Secret : Known).Add(Name);
					if (bHidden) SecretCards.emplace_back(Card.Data.Id, Name);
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
					if (Card && Card->Owner == EDuelOwner::Player && Card->Controller == EDuelOwner::Player) Known.Add(Names.Of(Card->Data.Id, Card->Data.Name.S));
				}
			}
			ReadLog(Engine.GetLog());
			// Card text the player is allowed to read may mention other cards.
			const auto IsBeingRead = [&](const std::string& Name)
			{
				const FDuelCard* Card = Ui.GetDuelSelectedCard();
				return Card && (Card->Controller == EDuelOwner::Player || Card->bFaceUp) && Upper(Card->Data.Description.S + Card->Data.Name.S).find(Name) != std::string::npos;
			};
			const FDrawCommand* LastLine = nullptr;
			const std::vector<int32>* Named = nullptr;
			for (const FDrawCommand& C : Canvas.Commands)
			{
				if (C.Kind != FDrawCommand::Text)
				{
					if (C.Label.empty()) continue;
					const int32 Pictured = PicturedCard(C.Label);
					if (Pictured == 0) continue;
					const auto Card = std::find_if(SecretCards.begin(), SecretCards.end(), [Pictured](const auto& Hidden) { return Hidden.first == Pictured; });
					if (Card != SecretCards.end() && !Known.Contains(Card->second) && PublicLog.find(Names[Card->second]) == std::string::npos)
					{
						Problem("the opponent's secret card is shown, turn " + std::to_string(Engine.GetTurnNumber()) + ": " + Names[Card->second]);
						Save("secret");
					}
					continue;
				}
				// A few effects let the player look through the opponent's hand.
				if (C.Label.size() < 4 || C.Label.rfind("Opponent's hand: ", 0) == 0) continue;
				// A line is drawn several times in a row for its outline.
				if (!LastLine || LastLine->Label != C.Label) Named = &Names.In(C.Label);
				LastLine = &C;
				for (const int32 Number : *Named)
				{
					if (!Secret.Contains(Number) || Known.Contains(Number)) continue;
					const std::string& Name = Names[Number];
					if (IsBeingRead(Name) || PublicLog.find(Name) != std::string::npos) continue;
					const std::string Text = Upper(C.Label);
					bool bPartOfKnown = false;
					for (const int32 Seen : Known.List)
					{
						const std::string& Other = Names[Seen];
						bPartOfKnown |= Other.find(Name) != std::string::npos && (Text.find(Other) != std::string::npos || Other.find(Text) != std::string::npos);
					}
					if (!bPartOfKnown) { Problem("the opponent's secret card is named, turn " + std::to_string(Engine.GetTurnNumber()) + " " + (Engine.GetPendingChoice() ? "(" + Engine.GetPendingChoice()->Prompt.S + ")" : "") + ": " + C.Label.substr(0, 90)); Save("secret"); }
				}
			}
		}

		void Step(float Delta = 0.05f)
		{
			Hud.World.Seconds += Delta;
			Ui.Update(Delta);
			Hud.Controller.Pressed.clear();
			if (bChecked) std::swap(LastCommands, Canvas.Commands);
			bChecked = false;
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
			else if (Ui.DuelGoals.Num() > 0 && Ui.DuelSelectedUid == 0 && !Ui.IsDuelPresentationActive() && Engine.GetTurnNumber() > 2) Save("practical");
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

		/** Lets the animations end, the way an impatient player does. */
		void Settle()
		{
			Step();
			for (int32 I = 0; I < 400 && Ui.DuelMode == EDuelUiMode::Duel && (Ui.IsDuelPresentationActive() || Ui.IsDuelResponseHoldActive()); ++I) Press(EKeys::SpaceBar);
			Step();
		}

		bool ClickOn(const char* Action, int32 Value)
		{
			for (const FDuelHitTarget& Hit : Ui.DuelHitTargets)
			{
				if (Hit.Action != Action || Hit.Value != Value) continue;
				// Cards of a full hand overlap: any visible part will do.
				for (const double Part : { 0.5, 0.2, 0.8 })
				{
					const double X = Hit.X + Hit.W * Part, Y = Hit.Y + Hit.H * 0.5;
					if (TopAt(X, Y) != &Hit) continue;
					++Clicks[Action];
					Click(X, Y);
					Settle();
					return true;
				}
			}
			return false;
		}

		bool AnswerQuestions(TArray<TArray<FString>>& Answers, std::string& Why)
		{
			for (int32 I = 0; Ui.DuelMode == EDuelUiMode::Duel && Ui.DuelEngine->HasPendingChoice(); ++I)
			{
				const FDuelChoiceRequest Request = *Ui.DuelEngine->GetPendingChoice();
				TArray<int32> Ids = FDAPuzzleRuntime::PickAnswer(*Ui.DuelEngine, Request, Answers);
				if (Ids.IsEmpty()) Ui.DuelEngine->BuildAutoChoiceAnswer(Request, Ids);
				bool bOk = I < 64;
				for (const int32 Id : Ids)
				{
					bool bClicked = false;
					while (ClickOn("choiceprev", 0)) {}
					do bClicked = ClickOn("choiceoption", Id); while (!bClicked && ClickOn("choicenext", 0));
					bOk &= bClicked;
				}
				if (Request.MaxSelections > 1 || Ids.IsEmpty()) bOk &= ClickOn("choiceconfirm", 0) || ClickOn("choicecancel", 0);
				if (bOk) continue;
				Why = "the question \"" + Request.Prompt.S + "\" cannot be answered";
				return false;
			}
			return true;
		}

		/** One step of a timed duel's solution, with nothing but clicks. */
		bool PlayStep(const FDAPuzzleSolutionStep& Step, std::string& Why)
		{
			const std::string Action = Step.Action.S;
			const FDuelEngine& Engine = *Ui.DuelEngine;
			const FDuelSide& Side = Engine.GetSide(EDuelOwner::Player);
			TArray<TArray<FString>> Answers = Step.Choose;
			if (Action == "main_phase_2") return ClickOn("endbattle", 0) && AnswerQuestions(Answers, Why);
			if (Action == "attack" && Engine.GetPhase() != EDuelPhase::Battle && !(ClickOn("battle", 0) && AnswerQuestions(Answers, Why))) return false;

			// Where the card can be, and the button that does this step there.
			TArray<int32> InPlay, InGrave;
			const auto Collect = [&](const TArray<FDuelCard>& Cards, TArray<int32>& Out)
			{
				for (const FDuelCard& Card : Cards)
				{
					if (Card.IsValid() && (Step.AttackerName.IsEmpty() ? Card.Data.Id == (Action == "attack" ? Step.AttackerCardId : Step.CardId) : Card.Data.Name == Step.AttackerName)) Out.Add(Card.Uid);
				}
			};
			Collect(Side.Hand, InPlay);
			Collect(Side.Monsters, InPlay);
			Collect(Side.Spells, InPlay);
			Collect({ Side.Field }, InPlay);
			Collect(Side.Graveyard, InGrave);
			std::vector<const char*> Buttons;
			int32 Target = -1;
			if (Action == "attack")
			{
				Buttons = { "attack" };
				Target = 0;
				for (const FDuelCard& Card : Engine.GetSide(EDuelOwner::Opponent).Monsters)
				{
					if (!Step.bTargetDirect && Card.IsValid() && (Step.TargetName.IsEmpty() ? Card.Data.Id == Step.TargetCardId : Card.Data.Name == Step.TargetName)) { Target = Card.Uid; break; }
				}
			}
			else if (Action == "normal_summon") Buttons = { "summon" };
			else if (Action == "set_monster") Buttons = { "setmonster" };
			else if (Action == "special_summon") Buttons = { "special" };
			else if (Action == "activate_spell") Buttons = { "activatespell", "activatetrap" };
			else if (Action == "set_spell_trap") Buttons = { "settrap" };
			else if (Action == "activate_trap") Buttons = { "activatetrap" };
			else if (Action == "flip_summon") Buttons = { "flip" };
			else if (Action == "change_position") Buttons = { "position" };
			else if (Action == "contact_fusion") Buttons = { "contactfusion" };
			else if (Action == "activate_effect") Buttons = { "effect", "fieldeffect" };
			for (const TArray<int32>* Zone : { &InPlay, &InGrave })
			{
				for (const int32 Uid : *Zone)
				{
					if (Ui.DuelSelectedUid != Uid)
					{
						if (Zone == &InPlay ? !ClickOn("select", Uid) : !(ClickOn("pile", (int32)EDuelPileType::Graveyard) && ClickOn("inspect", Uid))) continue;
					}
					for (const char* Button : Buttons)
					{
						if (!ClickOn(Button, Target >= 0 ? Target : Uid)) continue;
						if (Ui.IsDuelTributeMode())
						{
							TSet<int32> Used;
							for (const int32 Id : Step.TributeCardIds)
							{
								for (const FDuelCard& Card : Side.Monsters)
								{
									if (Card.Data.Id != Id || Used.Contains(Card.Uid) || !ClickOn("tribute", Card.Uid)) continue;
									Used.Add(Card.Uid);
									break;
								}
							}
							if (!ClickOn("confirmtribute", 0)) { Why = "the Tributes cannot be chosen"; return false; }
						}
						if (Frames["timed"] < 3 && Random.RandHelper(3) == 0) Save("timed");
						return AnswerQuestions(Answers, Why);
					}
				}
			}
			Why = "no button for it";
			return false;
		}

		/** Solves the open timed duel; the board must offer every step of the documented solution. */
		bool SolveBoard(const FDAPuzzleDefinition& Puzzle)
		{
			ForgetDuel();
			Settle();
			// Ending the only turn takes two clicks, and the first one says so.
			const int32 Turn = Ui.DuelEngine->GetTurnNumber();
			if (!ClickOn("endturn", 0) || Ui.DuelEngine->GetTurnNumber() != Turn || Ui.DuelEngine->HasWinner()) Problem("a timed duel gives up on the first click: " + Puzzle.Id.S);
			for (int32 I = 0; I < Puzzle.Solution.Num(); ++I)
			{
				std::string Why;
				if (Ui.DuelMode == EDuelUiMode::Duel && PlayStep(Puzzle.Solution[I], Why)) continue;
				Problem("the board does not offer the solution of " + Puzzle.Id.S + ", step " + std::to_string(I + 1) + " " + Puzzle.Solution[I].Action.S + " "
					+ std::to_string(FMath::Max(Puzzle.Solution[I].CardId, Puzzle.Solution[I].AttackerCardId)) + ": " + Why);
				Save("unsolved");
				return false;
			}
			for (int32 I = 0; I < 200 && Ui.DuelMode == EDuelUiMode::Duel; ++I) Step();
			for (int32 I = 0; I < 40; ++I) Step();
			Save("solved");
			return Ui.DuelMode == EDuelUiMode::Result && Ui.bDuelResultWon;
		}

		/** Plays the open board to its result screen. */
		bool PlayBoard(const std::string& Name)
		{
			// The scripted player is no champion: a weakened opponent lets it see both result screens.
			if (Random.RandHelper(2) == 0) Ui.DuelEngine->SideRef(EDuelOwner::Opponent).LP = 1000;
			ForgetDuel();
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

/** A share plays every Of-th duel from Share on: each is dealt by its own number, so all shares together play what one run plays. */
int RunDuelUi(int32 Games, const char* FrameDir, int32 Share, int32 Of)
{
	static const FVector2D Windows[] = { { 1600, 900 }, { 1920, 1080 }, { 1280, 720 }, { 2560, 1080 }, { 1024, 768 }, { 3840, 2160 } };
	FHost Host;
	Host.FrameDir = FrameDir ? FrameDir : "";
	for (const auto& Card : UGameInstance::Get()->GetSubsystem<UCardDatabaseSubsystem>()->GetCards()) Host.Names.Of(Card.Key, Card.Value.Name.S);
	UDAProfileSubsystem* Profile = UGameInstance::Get()->GetSubsystem<UDAProfileSubsystem>();
	UDAOpponentSubsystem* Opponents = UGameInstance::Get()->GetSubsystem<UDAOpponentSubsystem>();
	UDAStorySubsystem* Story = UGameInstance::Get()->GetSubsystem<UDAStorySubsystem>();
	const char* const Asked = std::getenv("DUEL_SEED");
	const uint32 Seed = Asked ? (uint32)std::strtoul(Asked, nullptr, 10) : FPlatformTime::Cycles();
	int32 Number = 0;
	const auto Mine = [&Number, Seed, Share, Of]
	{
		FPlatformTime::Fixed() = (Seed * 7907u + (uint32)Number * 7919u) | 1u;
		return Number++ % Of == Share;
	};
	const auto SetWindow = [&Host](int32 Which)
	{
		const FVector2D Window = Host.FrameDir.empty() ? Windows[Which % UE_ARRAY_COUNT(Windows)] : Windows[0];
		Host.Canvas.ClipX = (float)Window.X;
		Host.Canvas.ClipY = (float)Window.Y;
	};
	int32 Finished = 0, Wins = 0, Duels = 0;
	for (int32 Game = 0; Game < Games; ++Game)
	{
		if (!Mine()) continue;
		++Duels;
		Host.Random.Initialize(Game * 7919 + 1);
		std::srand((unsigned)Game);
		SetWindow(Game);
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
	const TArray<FDADuelGoal> Goals = { { "battle", "Destroy 3 monsters by battle", 3 }, { "spells", "Activate 3 Spell Cards", 3 }, { "traps", "Activate 2 Trap Cards", 2 },
		{ "damage", "Inflict 3000 battle damage", 3000 }, { "fusion", "Perform 1 Fusion Summon", 1 }, { "ritual", "Perform 1 Ritual Summon", 1 }, { "special_summon", "Perform 2 Special Summons", 2 } };
	for (int32 Game = 0; Game < Games / 2 && !Puzzles.IsEmpty(); ++Game)
	{
		if (!Mine()) continue;
		Host.Random.Initialize(Game * 104729 + 5);
		SetWindow(Games - 1);
		const FDAPuzzleDefinition& Puzzle = Puzzles[Game * 7 % Puzzles.Num()];
		const FDAOpponentDef& Opponent = Opponents->GetOpponents()[Game % Opponents->GetOpponents().Num()];
		const bool bPuzzle = Game % 2 == 0;
		const std::string Name = bPuzzle ? "puzzle " + Puzzle.Id.S : "practical against " + Opponent.Id.S;
		FDuelScenario Scenario;
		if (!(bPuzzle ? FDAPuzzleRuntime::BuildScenario(Puzzle, Scenario, Error) && Host.Ui.StartScenarioDuel(Scenario, TEXT("timed_puzzle"), true, Error)
			: Host.Ui.StartPracticalDuel(Opponent.Id, Opponent.Name, Opponent.DefaultDeck, Decks[0].Deck.Id, 6, 600.f, Goals, Error)))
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

	// Every timed duel must be solvable on the board itself, with the clicks a player has. A few runs do a part.
	int32 Solved = 0, Tried = 0;
	for (int32 I = 0; I < Puzzles.Num(); I += Games >= 40 ? 1 : 10)
	{
		if (!Mine()) continue;
		Host.Random.Initialize(I + 77);
		SetWindow(I);
		FDuelScenario Scenario;
		++Tried;
		if (!FDAPuzzleRuntime::BuildScenario(Puzzles[I], Scenario, Error) || !Host.Ui.StartScenarioDuel(Scenario, TEXT("timed_puzzle"), true, Error))
		{
			Host.Problem(Puzzles[I].Id.S + " did not start: " + Error.S);
			continue;
		}
		const bool bWon = Host.SolveBoard(Puzzles[I]);
		if (Host.Ui.DuelMode == EDuelUiMode::Result) Host.ClickSomething("return"); else Host.Ui.CloseDuel();
		FDAScenarioDuelResult Result;
		if (Host.Ui.ConsumeScenarioDuelResult(Result) && Result.bSolved && bWon) ++Solved;
		else Host.Problem("the solution of " + Puzzles[I].Id.S + " did not count as solved: " + Result.EndReason.S);
	}
	// The clock runs while the player thinks, and running out of it loses.
	FDuelScenario Clock;
	SetWindow(FMath::Max(0, Puzzles.Num() - 1));
	if (Mine() && !Puzzles.IsEmpty() && FDAPuzzleRuntime::BuildScenario(Puzzles[0], Clock, Error) && Host.Ui.StartScenarioDuel(Clock, TEXT("timed_puzzle"), true, Error))
	{
		Host.Settle();
		float Waited = 0.f;
		for (; Host.Ui.DuelMode == EDuelUiMode::Duel && !Host.Ui.DuelEngine->HasWinner() && Waited < 1000.f; Waited += 0.5f) Host.Step(0.5f);
		if (FMath::Abs(Waited - Puzzles[0].TimeLimitSeconds) > 2.f) Host.Problem("the clock of a timed duel ran for " + std::to_string(Waited) + " seconds");
		for (int32 I = 0; I < 200 && Host.Ui.DuelMode == EDuelUiMode::Duel; ++I) Host.Step();
		Host.Step();
		Host.Save("timeout");
		Host.ClickSomething("return");
		FDAScenarioDuelResult Result;
		if (!Host.Ui.ConsumeScenarioDuelResult(Result) || Result.bSolved || !Result.bTimedOut) Host.Problem("running out of time is not reported: " + Result.EndReason.S);
	}
	std::printf("Timed duels: %d of %d solved with clicks on the board\n", Solved, Tried);

	for (const auto& [Text, Count] : Host.Problems) std::printf("FAIL %s (%d frames)\n", Text.c_str(), Count);
	const bool bPass = Host.Problems.empty() && Finished == Duels;
	std::string Used;
	for (const auto& [Action, Count] : Host.Clicks) Used += " " + Action + ":" + std::to_string(Count);
	std::printf("Duel UI: %d of %d duels finished (%d won), %d exam duels, %lld frames, profile %d DP, clicks%s, RESULT %s\n", Finished, Duels, Wins, ExamDuels,
		Host.FrameCount, Profile->GetDP(), Used.c_str(), bPass ? "PASS" : "FAIL");
	if (!bPass) std::printf("The same duels again: DUEL_SEED=%u\n", Seed);
	return bPass ? 0 : 1;
}
