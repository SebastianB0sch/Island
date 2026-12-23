// Does a change make the opponent stronger?
//
// The AI plays both seats with the Decks and profiles of the campus duelists. Every deal is played twice with the
// two sides of the comparison swapped, so luck and the better Deck cancel out: 50% means no difference.
// The tested side gets one trait set ("aggression=1", "attack_into_set_atk=1500"), the other plays as shipped.

#include "DADuelEngine.h"
#include "DAOpponentSubsystem.h"

#include <cmath>
#include <string>

namespace
{
	/** Sets one trait, "name=value": a field of the profile or one of its weights. */
	void Apply(FDuelAiProfile& Profile, const std::string& Trait)
	{
		const size_t Split = Trait.find('=');
		const std::string Name = Trait.substr(0, Split);
		const float Value = static_cast<float>(std::atof(Trait.c_str() + Split + 1));
		if (Name == "plan") Profile.bPlanBattles = Value > 0.f;
		else if (Name == "aggression") Profile.Aggression = Value;
		else if (Name == "difficulty") Profile.Difficulty = static_cast<int32>(Value);
		else if (Name == "attack_into_set_atk") Profile.AttackIntoSetAtk = static_cast<int32>(Value);
		else if (Name == "tribute_min_gain") Profile.TributeMinGain = static_cast<int32>(Value);
		else if (Name == "save_removal_for_atk") Profile.SaveRemovalForAtk = static_cast<int32>(Value);
		else if (Name == "hold_trap_lp") Profile.HoldTrapLp = static_cast<int32>(Value);
		else Profile.Weights.Add(FString(Name), Value);
	}
}

int RunArena(UCardDatabaseSubsystem* Database, const UDAOpponentSubsystem* Opponents, int32 Deals, const std::string& Tested)
{
	struct FSeat { TArray<int32> Main; TArray<int32> Extra; FDuelAiProfile Profile; };
	TArray<FSeat> Seats;
	for (const FDAOpponentDef& Duelist : Opponents->GetOpponents())
	{
		FSeat Seat;
		if (!Opponents->GetDeckCards(Duelist.DefaultDeck, Seat.Main, Seat.Extra) || Seat.Main.Num() < 40) continue;
		Seat.Profile = Opponents->GetDuelAiProfileFor(Duelist.Id);
		Seats.Add(Seat);
	}
	if (Seats.Num() < 2) return 1;

	int32 Wins = 0;
	int32 Losses = 0;
	int32 Undecided = 0;
	for (int32 Deal = 0; Deal < Deals; ++Deal)
	{
		FRandomStream Rng(5150 + Deal);
		const FSeat& First = Seats[Rng.RandRange(0, Seats.Num() - 1)];
		const FSeat& Second = Seats[Rng.RandRange(0, Seats.Num() - 1)];
		FDuelScenario Setup;
		Setup.Id = TEXT("ARENA");
		Setup.Name = TEXT("Arena");
		Setup.Seed = 100 + Deal;
		const auto Shuffle = [&Rng](TArray<int32> Cards, TArray<int32>& Deck, TArray<int32>& Hand)
		{
			for (int32 I = Cards.Num() - 1; I > 0; --I) Cards.Swap(I, Rng.RandRange(0, I));
			for (int32 I = 0; I < Cards.Num(); ++I) (I < 5 ? Hand : Deck).Add(Cards[I]);
		};
		Shuffle(First.Main, Setup.PlayerDeck, Setup.PlayerHand);
		Shuffle(Second.Main, Setup.OpponentDeck, Setup.OpponentHand);
		Setup.PlayerExtra = First.Extra;
		Setup.OpponentExtra = Second.Extra;
		for (const bool bFirstIsTested : { true, false })
		{
			FDuelAiProfile One = First.Profile;
			FDuelAiProfile Two = Second.Profile;
			Apply(bFirstIsTested ? One : Two, Tested);
			const int32 Result = FDuelEngine::PlayAiDuel(Database, Setup, One, Two) * (bFirstIsTested ? 1 : -1);
			(Result > 0 ? Wins : Result < 0 ? Losses : Undecided) += 1;
		}
	}
	const double Decided = Wins + Losses;
	const double Rate = Decided > 0 ? 100.0 * Wins / Decided : 0.0;
	std::printf("Arena, %s: %d duels, %d won, %d lost, %d undecided, win rate %.1f%% (+/- %.1f)\n",
		Tested.c_str(), Deals * 2, Wins, Losses, Undecided, Rate, Decided > 0 ? 196.0 * std::sqrt(0.25 / Decided) : 0.0);
	return Undecided * 50 < Deals ? 0 : 1;
}
