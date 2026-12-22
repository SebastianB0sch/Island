// Duel Academy Island - cards that negate an activation.
//
// One table says which card answers what and what it costs, so the player's
// response window, the AI and the automatic mode all follow the same rules.

#include "DADuelEngine.h"

#include "DAEffectRuntime.h"
#include "DuelAcademyIsland.h"

namespace
{
	enum class ECounterCost : uint8 { None, LifePoints, Discard, SpellCounters, TributeSelf };
	enum class ECounterExtra : uint8 { None, DrawOne, DestroyMonsters, DestroySpellTraps };

	struct FCounterRule
	{
		const TCHAR* Name;
		bool bAgainstSpell;
		/** Only against this card or this subtype; nullptr answers anything. */
		const TCHAR* OnlyName;
		const TCHAR* OnlySubtype;
		ECounterCost Cost;
		ECounterExtra Extra = ECounterExtra::None;
	};

	const FCounterRule CounterRules[] = {
		// The cheapest answers come first: the AI takes the first that fits.
		{ TEXT("Call of the Grave"), true, TEXT("Monster Reborn"), nullptr, ECounterCost::None },
		{ TEXT("Jar Robber"), true, TEXT("Pot of Greed"), nullptr, ECounterCost::None, ECounterExtra::DrawOne },
		{ TEXT("White Hole"), true, TEXT("Dark Hole"), nullptr, ECounterCost::None, ECounterExtra::DestroyMonsters },
		{ TEXT("Anti Raigeki"), true, TEXT("Raigeki"), nullptr, ECounterCost::None, ECounterExtra::DestroyMonsters },
		{ TEXT("Gryphon Wing"), true, TEXT("Harpie's Feather Duster"), nullptr, ECounterCost::None, ECounterExtra::DestroySpellTraps },
		{ TEXT("Armor Break"), true, nullptr, TEXT("Equip"), ECounterCost::None },
		{ TEXT("Spell-Stopping Statute"), true, nullptr, TEXT("Continuous"), ECounterCost::None },
		{ TEXT("Anti-Spell"), true, nullptr, nullptr, ECounterCost::SpellCounters },
		{ TEXT("Magic Jammer"), true, nullptr, nullptr, ECounterCost::Discard },
		{ TEXT("Dark Paladin"), true, nullptr, nullptr, ECounterCost::Discard },
		{ TEXT("Maryokutai"), true, nullptr, nullptr, ECounterCost::TributeSelf },
		{ TEXT("Royal Surrender"), false, nullptr, TEXT("Continuous"), ECounterCost::None },
		{ TEXT("Trap Jammer"), false, nullptr, nullptr, ECounterCost::None },
		{ TEXT("Seven Tools of the Bandit"), false, nullptr, nullptr, ECounterCost::LifePoints },
		{ TEXT("A-Team: Trap Disposal Unit"), false, nullptr, nullptr, ECounterCost::TributeSelf },
	};
	constexpr int32 SevenToolsCost = 1000;
	constexpr int32 AntiSpellCounters = 2;

	const FCounterRule* FindCounterRule(const FString& Name)
	{
		for (const FCounterRule& Rule : CounterRules)
		{
			if (Name == Rule.Name) return &Rule;
		}
		return nullptr;
	}
}

bool FDuelEngine::IsCounterCardName(const FString& Name)
{
	return FindCounterRule(Name) != nullptr;
}

bool FDuelEngine::CanCounterWith(const FDuelCard& Card, EDuelOwner Side, const FDuelCard& Activated) const
{
	const FCounterRule* Rule = Card.IsValid() ? FindCounterRule(Card.Data.Name) : nullptr;
	if (!Rule || Card.Uid == Activated.Uid || Rule->bAgainstSpell != Activated.IsSpell() || (!Rule->bAgainstSpell && !Activated.IsTrap())
		|| (Rule->OnlyName && Activated.Data.Name != Rule->OnlyName)
		|| (Rule->OnlySubtype && Activated.Data.Subtype != Rule->OnlySubtype))
	{
		return false;
	}
	if (Card.IsMonster())
	{
		if (!Card.bFaceUp || (EffectRuntime && EffectRuntime->IsMonsterEffectLocked())) return false;
	}
	else if (Card.bFaceUp || Card.SetTurn >= TurnNumber || (EffectRuntime && EffectRuntime->IsCardActivationLocked(Card)))
	{
		return false;
	}
	if (Card.Data.Name == TEXT("Trap Jammer") && Phase != EDuelPhase::Battle) return false;
	if (Card.Data.Name == TEXT("Maryokutai") && ActiveSide == Side) return false;
	switch (Rule->Cost)
	{
	case ECounterCost::LifePoints: return SideRef(Side).LP > SevenToolsCost;
	case ECounterCost::Discard: return SideRef(Side).Hand.Num() > 0;
	case ECounterCost::SpellCounters:
		return EffectRuntime && EffectRuntime->CountSideCounters(Side, TEXT("spell")) >= AntiSpellCounters;
	default: return true;
	}
}

TArray<int32> FDuelEngine::CollectCounterCards(EDuelOwner Side, const FDuelCard& Activated) const
{
	TArray<int32> Uids;
	const FDuelSide& State = SideRef(Side);
	for (const FCounterRule& Rule : CounterRules)
	{
		for (const TArray<FDuelCard>* Zone : { &State.Spells, &State.Monsters })
		{
			for (const FDuelCard& Card : *Zone)
			{
				// A monster worn as an Equip Card has no effect of its own.
				if (Card.IsValid() && Card.Data.Name == Rule.Name && Card.EquippedToUid == 0 && CanCounterWith(Card, Side, Activated))
				{
					Uids.Add(Card.Uid);
				}
			}
		}
	}
	return Uids;
}

void FDuelEngine::AddCounterCandidates(const FDuelCard& Activated, EResponseKind Kind,
	TArray<FResponseCandidate>& OutCandidates) const
{
	for (int32 Uid : CollectCounterCards(EDuelOwner::Player, Activated))
	{
		FResponseCandidate Candidate;
		Candidate.Kind = Kind;
		Candidate.CardUid = Uid;
		Candidate.Label = DescribeResponseCard(*FindCard(Uid));
		OutCandidates.Add(Candidate);
	}
}

void FDuelEngine::ActivateCounterCard(int32 CounterUid, EDuelOwner Side, const FDuelCard& Activated, TFunction<void(bool)> OnDone)
{
	FDuelCard* Live = FindCard(CounterUid);
	const FCounterRule* Rule = Live ? FindCounterRule(Live->Data.Name) : nullptr;
	if (bWinnerSet || !Rule || !CanCounterWith(*Live, Side, Activated))
	{
		if (OnDone) OnDone(false);
		return;
	}
	const FDuelCard Source = *Live;
	if (Source.IsMonster())
	{
		Log(FString::Printf(TEXT("%s uses its effect!"), *CardName(Source)), TEXT("effect"));
		EmitVisual(EDuelVisualEventType::Effect, Side, Live, 0, CardName(Source));
	}
	else
	{
		RevealActivatedTrap(*Live, Side);
	}
	const ECounterExtra Extra = Rule->Extra;
	auto Resolve = [this, Source, Side, Extra, Activated, OnDone]()
	{
		if (!Source.IsMonster())
		{
			if (FDuelCard* Done = FindSpellTrap(Source.Uid)) DestroySpellTrap(*Done, true);
		}
		Log(FString::Printf(TEXT("%s is negated."), *CardName(Activated)), TEXT("trap"));
		if (Extra == ECounterExtra::DrawOne && !bWinnerSet)
		{
			Draw(Side, 1);
		}
		else if (Extra != ECounterExtra::None)
		{
			// The destruction strikes the duelist who called for it.
			const FDuelSide& Caster = SideRef(Other(Side));
			TArray<int32> Uids;
			for (const FDuelCard& Card : Extra == ECounterExtra::DestroyMonsters ? Caster.Monsters : Caster.Spells)
			{
				if (Card.IsValid() && Card.Uid != Activated.Uid) Uids.Add(Card.Uid);
			}
			if (Extra == ECounterExtra::DestroySpellTraps && Caster.Field.IsValid()) Uids.Add(Caster.Field.Uid);
			for (int32 Uid : Uids)
			{
				if (bWinnerSet) break;
				if (FDuelCard* Monster = FindMonster(Uid)) DestroyMonster(*Monster, false, nullptr, false, CardName(Source));
				else if (FDuelCard* Spell = FindSpellTrap(Uid)) DestroySpellTrap(*Spell, true);
			}
		}
		if (OnDone) OnDone(!bWinnerSet);
	};
	switch (Rule->Cost)
	{
	case ECounterCost::LifePoints:
		PayLp(Side, SevenToolsCost, CardName(Source));
		break;
	case ECounterCost::SpellCounters:
		EffectRuntime->SpendSideCounters(Side, TEXT("spell"), AntiSpellCounters);
		break;
	case ECounterCost::TributeSelf:
	{
		FDuelCard Copy;
		if (RemoveFromZone(Copy, CounterUid))
		{
			CleanupEquips(Copy);
			MoveToGrave(Copy, TEXT("tribute"), true);
		}
		break;
	}
	case ECounterCost::Discard:
		DiscardChosen(Side, Source, 1, CardName(Source), Resolve);
		return;
	default:
		break;
	}
	Resolve();
}

bool FDuelEngine::TryCounterCard(EDuelOwner Defender, const FDuelCard* Activated)
{
	if (bWinnerSet || !Activated)
	{
		return false;
	}
	const FDuelCard Copy = *Activated;
	const TArray<int32> Counters = CollectCounterCards(Defender, Copy);
	if (Counters.Num() == 0)
	{
		return false;
	}
	const FDuelCard* First = FindCard(Counters[0]);
	const FCounterRule* Rule = First ? FindCounterRule(First->Data.Name) : nullptr;
	// A card made for exactly this activation is always worth it.
	if (Defender == EDuelOwner::Opponent && !(Rule && Rule->OnlyName) && !AiWantsToCounter(Defender, &Copy))
	{
		return false;
	}
	bool bNegated = false;
	const bool bWasAuto = bAutoAnswerAllChoices;
	bAutoAnswerAllChoices = true;
	ActivateCounterCard(Counters[0], Defender, Copy, [&bNegated](bool bResult) { bNegated = bResult; });
	bAutoAnswerAllChoices = bWasAuto;
	return bNegated;
}

void FDuelEngine::DiscardKuriboh(EDuelOwner Side)
{
	const FDuelCard* Kuriboh = FindMonsterInHand(Side, TEXT("Kuriboh"));
	if (!Kuriboh || (EffectRuntime && EffectRuntime->IsMonsterEffectLocked()))
	{
		return;
	}
	const FDuelCard Copy = *Kuriboh;
	SideRef(Side).bAttackDamageZero = true;
	Log(FString::Printf(TEXT("%s Kuriboh to stop the battle damage."), *SideDoes(Side, TEXT("discard"))), TEXT("effect"));
	DiscardCard(Copy, TEXT("Kuriboh"));
}
