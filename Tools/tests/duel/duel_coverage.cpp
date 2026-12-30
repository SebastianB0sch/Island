// Does every card effect run?
//
// Random Decks rarely bring a card together with the cards it needs. Here each card with a script is dealt
// with the cards its text names, cards of the Types and Attributes it mentions, and a random field, and random
// duels are played until each of its effects has run to its end. An effect that never does is reported.

#include "DADuelEngine.h"
#include "DAEffectRuntime.h"

#include <map>
#include <set>
#include <string>

namespace
{
	/** Conditions too steep for a random deal; DADuelCardScriptSelfTest.cpp and DADuelCardRulingSelfTest.cpp play each of them by hand. */
	const std::set<std::string> ByHand = {
		"1029_activate", "1083_blast_4", "1083_blast_5", "1083_blast_6", "1083_blast_7", "1131_activate", "1187_activate", "345_on_flip_summon_search_named", "345_on_normal_summon_search_named",
		"602_letter_a", "602_letter_l", "801_activate", "805_activate", "858_foe", "872_activate", "881_activate", "987_activate", "1183_activate",
		"1002_tempest", "283_black_metal", "283_metalzoa", "588_forgive", "602_fate", "626_supply", "671_activate", "705_needles",
		"830_special_summon_destroy", "973_revive_zombie_normals"
	};
	/** Fewer duels than this per card only look for broken rules. */
	constexpr int32 GamesForVerdict = 300;

	/** Card id -> its effects that start by themselves; an effect that only applies continuously never "runs". */
	std::map<int32, std::set<std::string>> LoadActiveScripts()
	{
		std::map<int32, std::set<std::string>> Out;
		TArray<FString> Files;
		const FString Folder = FPaths::ProjectContentDir() + "Data/Effects/scripts";
		IFileManager::Get().FindFiles(Files, *(Folder + "/*.json"), true, false);
		for (const FString& File : Files)
		{
			FString Text;
			TSharedPtr<FJsonObject> Root;
			FFileHelper::LoadFileToString(Text, *(Folder + "/" + File));
			if (!FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text), Root) || !Root.IsValid()) continue;
			int32 CardId = 0;
			Root->TryGetNumberField(TEXT("card_id"), CardId);
			const TArray<TSharedPtr<FJsonValue>>* Scripts = nullptr;
			if (!Root->TryGetArrayField(TEXT("scripts"), Scripts)) continue;
			for (const TSharedPtr<FJsonValue>& Value : *Scripts)
			{
				const FString Trigger = Value->AsObject()->GetStringField(TEXT("trigger"));
				if (!Trigger.Contains(TEXT("continuous"))) Out[CardId].insert(Value->AsObject()->GetStringField(TEXT("id")).S);
			}
		}
		return Out;
	}

	struct FDealer
	{
		const UCardDatabaseSubsystem& Database;
		TArray<int32> Monsters;
		TArray<int32> Fusions;
		TArray<int32> Others;
		/** What the card's text names, and what it describes by Type or Attribute. */
		TArray<int32> Named;
		TArray<int32> Fitting;
		const FCardRecord* Card = nullptr;

		explicit FDealer(const UCardDatabaseSubsystem& InDatabase) : Database(InDatabase)
		{
			for (const auto& Pair : Database.GetCards())
			{
				if (Pair.Value.CardType.Contains(TEXT("Fusion"))) { Fusions.Add(Pair.Key); continue; }
				(Pair.Value.CardType.Contains(TEXT("Monster")) ? Monsters : Others).Add(Pair.Key);
			}
			Monsters.Sort();
			Others.Sort();
			Fusions.Sort();
		}

		void Study(int32 CardId)
		{
			Card = Database.FindCard(CardId);
			Named.Reset();
			Fitting.Reset();
			const std::string Text = Card->Description.S;
			for (const auto& Pair : Database.GetCards())
			{
				const FCardRecord& Other = Pair.Value;
				if (Pair.Key != CardId && Text.find(Other.Name.S) != std::string::npos) Named.Add(Pair.Key);
				else if (Other.CardType.Contains(TEXT("Monster")) && !Other.CardType.Contains(TEXT("Fusion")) && ((!Other.MonsterType.IsEmpty() && Text.find(Other.MonsterType.S) != std::string::npos)
					|| (!Other.Attribute.IsEmpty() && Text.find(Other.Attribute.S) != std::string::npos))) Fitting.Add(Pair.Key);
			}
			Named.Sort();
			Fitting.Sort();
		}

		static int32 Any(const TArray<int32>& From, FRandomStream& Rng) { return From[Rng.RandRange(0, From.Num() - 1)]; }

		int32 Random(FRandomStream& Rng) const { return Any(Rng.FRand() < 0.65f ? Monsters : Others, Rng); }

		/** Puts a card somewhere on a side; a full or unfit place sends it to the hand. */
		void Put(int32 Id, FRandomStream& Rng, bool bPlayer, FDuelScenario& Setup, float Roll) const
		{
			const FCardRecord& Record = *Database.FindCard(Id);
			TArray<FDuelScenarioCard>& Field = bPlayer ? Setup.PlayerField : Setup.OpponentField;
			if (Record.CardType.Contains(TEXT("Fusion")) && Roll < 0.7f)
			{
				if (Rng.FRand() < 0.5f) { (bPlayer ? Setup.PlayerExtra : Setup.OpponentExtra).Add(Id); return; }
				Roll = 0.5f;
			}
			const bool bMonster = Record.CardType.Contains(TEXT("Monster"));
			if (Roll >= 0.35f && Roll < 0.75f && Record.Subtype != TEXT("Field"))
			{
				FDuelScenarioCard Entry;
				Entry.CardId = Id;
				Entry.Zone = bMonster ? EDuelZone::Monster : EDuelZone::SpellTrap;
				Entry.ZoneIndex = 0;
				for (const FDuelScenarioCard& Other : Field) Entry.ZoneIndex += Other.Zone == Entry.Zone;
				Entry.bFaceDown = bMonster ? Rng.FRand() < 0.3f : Record.CardType == TEXT("Trap") || Rng.FRand() < 0.5f;
				Entry.bDefense = Entry.bFaceDown || Rng.FRand() < 0.3f;
				if (Entry.ZoneIndex < (bMonster ? 4 : 5)) { Field.Add(Entry); return; }
			}
			if (Roll >= 0.75f && Roll < 0.88f) (bPlayer ? Setup.PlayerGraveyard : Setup.OpponentGraveyard).Add(Id);
			else if (Roll >= 0.88f) (bPlayer ? Setup.PlayerDeck : Setup.OpponentDeck).Insert(Id, 0);
			else (bPlayer ? Setup.PlayerHand : Setup.OpponentHand).Add(Id);
		}

		void Deal(int32 Batch, FRandomStream& Rng, FDuelScenario& Setup) const
		{
			for (int32 I = 0; I < Batch * 7; ++I) Rng.FRand();
			const int32 Lps[] = { 8000, 8000, 3000, 1000 };
			Setup.PlayerLp = Lps[Rng.RandRange(0, 3)];
			Setup.OpponentLp = Lps[Rng.RandRange(0, 3)];
			while (Setup.PlayerDeck.Num() < 14) Setup.PlayerDeck.Add(Random(Rng));
			while (Setup.OpponentDeck.Num() < 14) Setup.OpponentDeck.Add(Random(Rng));
			// The card itself, what it names, what it describes; then everything else.
			Put(Card->Id, Rng, true, Setup, Rng.FRand() * 0.8f);
			if (Rng.FRand() < 0.4f) Put(Card->Id, Rng, true, Setup, Rng.FRand());
			if (!Card->CardType.Contains(TEXT("Fusion")) && Rng.FRand() < 0.6f) for (int32 I = 0; I < 2; ++I) Setup.PlayerDeck.Insert(Card->Id, Rng.RandRange(0, Setup.PlayerDeck.Num()));
			for (int32 I = 0; I < 4; ++I) { Setup.PlayerExtra.Add(Any(Fusions, Rng)); Setup.OpponentExtra.Add(Any(Fusions, Rng)); }
			const bool bAllInHand = Rng.FRand() < 0.2f, bAllInGrave = Rng.FRand() < 0.2f, bAllOnField = Rng.FRand() < 0.2f;
			for (int32 Id : Named) if (Named.Num() < 8 || Rng.FRand() < 0.3f)
			{
				Put(Id, Rng, true, Setup, bAllInHand ? 0.1f : bAllInGrave ? 0.8f : bAllOnField ? 0.5f : Rng.FRand());
			}
			if (Fitting.Num() > 0) for (int32 I = 0; I < 6; ++I) Put(Any(Fitting, Rng), Rng, true, Setup, bAllInGrave ? 0.8f : bAllOnField ? 0.5f : Rng.FRand());
			// Cards that speak of banished ones find some there, in half of the duels.
			if (Card->Description.Contains(TEXT("removed from play")) && Rng.FRand() < 0.5f) for (int32 I = 0; I < 6; ++I)
			{
				Setup.PlayerBanished.Add(Rng.FRand() < 0.5f && Fitting.Num() > 0 ? Any(Fitting, Rng) : Any(Monsters, Rng));
				Setup.OpponentBanished.Add(Any(Monsters, Rng));
			}
			for (int32 I = Rng.RandRange(0, 4); I > 0; --I) Put(Random(Rng), Rng, true, Setup, Rng.FRand());
			for (int32 I = Rng.RandRange(3, 10); I > 0; --I) Put(Rng.FRand() < 0.15f && Fitting.Num() > 0 ? Any(Fitting, Rng) : Random(Rng), Rng, false, Setup, Rng.FRand());
		}
	};
}

int RunCoverage(UCardDatabaseSubsystem* Database, int32 Games, int32 OnlyCard, int32 Share, int32 Of)
{
	FDealer Dealer(*Database);
	int32 Number = 0, Cards = 0, Effects = 0, Missing = 0, Duels = 0, Broken = 0;
	for (auto& [CardId, Ids] : LoadActiveScripts())
	{
		if (!Database->FindCard(CardId) || (OnlyCard && CardId != OnlyCard) || Number++ % Of != Share) continue;
		++Cards;
		Effects += (int32)Ids.size();
		Dealer.Study(CardId);
		const int32 PerBatch = FMath::Min(10, Games);
		for (int32 Batch = 0; Batch * PerBatch < Games && !Ids.empty(); ++Batch)
		{
			const FString Summary = FDuelEngine::RunInteractiveSelfTest(Database, PerBatch, false,
				[&Dealer, Batch, Id = CardId](int32 Game, FRandomStream& Rng, FDuelScenario& Setup)
				{
					Setup.Seed = Id * 1000 + Batch * 10 + Game;
					Dealer.Deal(Batch, Rng, Setup);
				},
				[&Ids = Ids](const FDuelEngine& Duel)
				{
					for (const FString& Ran : Duel.GetEffectRuntime()->GetExecutedScriptIds()) Ids.erase(Ran.S);
				});
			Duels += PerBatch;
			if (!Summary.Contains(TEXT("RESULT PASS")))
			{
				++Broken;
				std::printf("FAIL %d %s, batch %d: %s\n", CardId, *Dealer.Card->Name, Batch, *Summary);
			}
		}
		for (const std::string& Id : Ids)
		{
			if (ByHand.count(Id)) continue;
			++Missing;
			std::printf("%s %s never ran: %s\n", Games >= GamesForVerdict ? "FAIL" : "note", *Dealer.Card->Name, Id.c_str());
		}
	}
	const bool bPass = Broken == 0 && Effects > 0 && (Missing == 0 || Games < GamesForVerdict);
	std::printf("Effect coverage: %d effects of %d cards, %d never ran, %d duels, %d batches with a broken rule, RESULT %s\n",
		Effects, Cards, Missing, Duels, Broken, bPass ? "PASS" : "FAIL");
	return bPass ? 0 : 1;
}
