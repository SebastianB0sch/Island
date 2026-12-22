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
	else if (Card.bFaceUp || IsSetTooRecently(Card) || (EffectRuntime && EffectRuntime->IsCardActivationLocked(Card)))
	{
		return false;
	}
	if (Card.Data.Name == TEXT("Trap Jammer") && Phase != EDuelPhase::Battle) return false;
	if (Card.Data.Name == TEXT("Maryokutai") && ActiveSide == Side) return false;
	switch (Rule->Cost)
	{
	case ECounterCost::LifePoints: return SideRef(Side).LP > SevenToolsCost;
	case ECounterCost::Discard: return SideRef(Side).Hand.Num() > 0;
	case ECounterCost::TributeSelf: return !IsTributeLocked();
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
	if (bNegated) PayNegatedCosts(Copy);
	return bNegated;
}

void FDuelEngine::PayNegatedCosts(const FDuelCard& Activated)
{
	if (bWinnerSet) return;
	struct FEngineCost
	{
		const TCHAR* Name;
		int32 Lp;
		int32 Discards;
		/** The monster to Tribute: one of this Attribute, or the one with this name. */
		const TCHAR* TributeAttribute;
		const TCHAR* TributeName;
	};
	// The cards whose effect, and so whose cost, is written in the engine; every other cost is in the card's script.
	static const FEngineCost EngineCosts[] = {
		{ TEXT("Premature Burial"), 800, 0, nullptr, nullptr },
		{ TEXT("Autonomous Action Unit"), 1500, 0, nullptr, nullptr },
		{ TEXT("Tribute to the Doomed"), 0, 1, nullptr, nullptr },
		{ TEXT("Monster Reincarnation"), 0, 1, nullptr, nullptr },
		{ TEXT("Special Hurricane"), 0, 1, nullptr, nullptr },
		{ TEXT("Transcendent Wings"), 0, 2, nullptr, TEXT("Winged Kuriboh") },
		{ TEXT("Spiritual Fire Art - Kurenai"), 0, 0, TEXT("FIRE"), nullptr },
		{ TEXT("Spiritual Water Art - Aoi"), 0, 0, TEXT("WATER"), nullptr },
		{ TEXT("Spiritual Wind Art - Miyabi"), 0, 0, TEXT("WIND"), nullptr },
	};
	const EDuelOwner Side = Activated.Controller;
	for (const FEngineCost& Cost : EngineCosts)
	{
		if (Activated.Data.Name != Cost.Name) continue;
		if (Cost.Lp > 0) PayLp(Side, Cost.Lp, Activated.Data.Name);
		TArray<int32> Tributes;
		int32 Cheapest = 0;
		for (const FDuelCard& Monster : SideRef(Side).Monsters)
		{
			if (!Monster.IsValid() || !((Cost.TributeAttribute && Monster.HasAttribute(Cost.TributeAttribute))
				|| (Cost.TributeName && Monster.bFaceUp && IsName(Monster, Cost.TributeName)))) continue;
			const FDuelCard* Best = FindMonster(Cheapest);
			if (!Best || MaterialCost(Monster, Side) < MaterialCost(*Best, Side)) Cheapest = Monster.Uid;
			Tributes.Add(Monster.Uid);
		}
		const auto Discard = [this, Side, Activated, Count = Cost.Discards]()
		{
			if (Count > 0 && !bWinnerSet) DiscardChosen(Side, Activated, Count, Activated.Data.Name, nullptr);
		};
		if (Tributes.Num() == 0)
		{
			Discard();
			return;
		}
		ChooseCardsFor(Side, Activated, FString::Printf(TEXT("Choose a monster to Tribute for %s."), *Activated.Data.Name),
			Tributes, 1, { Cheapest }, [this, Discard](const TArray<int32>& Picked)
			{
				FDuelCard Tribute;
				if (Picked.Num() > 0 && FindMonster(Picked[0]) && RemoveFromZone(Tribute, Picked[0]))
				{
					CleanupEquips(Tribute);
					Log(FString::Printf(TEXT("%s is Tributed."), *CardName(Tribute)), TEXT("effect"));
					MoveToGrave(Tribute, TEXT("tribute"), true);
				}
				Discard();
			});
		return;
	}
	if (EffectRuntime) EffectRuntime->PayActivationCosts(Activated, false);
}

bool FDuelEngine::OfferMonsterNegation(const FDuelCard& Source, TFunction<void(bool)> OnDone)
{
	if (bWinnerSet || !EffectRuntime || !Source.IsMonster()) return false;
	const EDuelOwner Side = Other(Source.Controller);
	const FDuelCard* Trap = SideRef(Side).Spells.FindByPredicate([this](const FDuelCard& Card)
	{
		return Card.IsValid() && IsName(Card, TEXT("Divine Wrath")) && !Card.bFaceUp && !IsSetTooRecently(Card)
			&& !EffectRuntime->IsCardActivationLocked(Card);
	});
	if (!Trap || SideRef(Side).Hand.Num() == 0) return false;

	const FDuelCard* Live = FindMonster(Source.Uid);
	const bool bWorthIt = Live && Live->bFaceUp && (AiRemovalBenefit(Side, *Live) >= 85
		|| (Side == EDuelOwner::Opponent && SideRef(Side).LP <= AiProfile(Side).HoldTrapLp));
	const bool bAsk = Side == EDuelOwner::Player && UsesPlayerResponseWindows();
	if (bAsk ? IsPlayerPassingThisTurn() : !bWorthIt) return false;

	const FDuelCard TrapCopy = *Trap;
	const FDuelCard Victim = Source;
	auto Resolve = [this, TrapCopy, Victim, Side, OnDone](bool bCountered)
	{
		if (FDuelCard* Done = FindSpellTrap(TrapCopy.Uid)) SendResolvedTrap(Done->Uid);
		if (bCountered || bWinnerSet)
		{
			if (bCountered) Log(TEXT("Divine Wrath is negated."), TEXT("trap"));
			OnDone(false);
			return;
		}
		Log(FString::Printf(TEXT("Divine Wrath negates the effect of %s."), *CardName(Victim)), TEXT("trap"));
		if (FDuelCard* Monster = FindMonster(Victim.Uid)) DestroyMonster(*Monster, false, nullptr, false, TEXT("Divine Wrath"));
		OnDone(true);
	};
	auto Activate = [this, TrapCopy, Side, Resolve]()
	{
		if (FDuelCard* Set = FindSpellTrap(TrapCopy.Uid)) RevealActivatedTrap(*Set, Side);
		DiscardChosen(Side, TrapCopy, 1, CardName(TrapCopy), [this, TrapCopy, Side, Resolve]()
		{
			if (Side == EDuelOwner::Opponent && UsesPlayerResponseWindows())
			{
				OfferResponsesToOpponentTrap(TrapCopy.Uid, [Resolve](bool bNegated, bool) { Resolve(bNegated); });
				return;
			}
			Resolve(TryCounterTrap(Side, Other(Side), FindSpellTrap(TrapCopy.Uid)));
		});
	};
	if (!bAsk)
	{
		Activate();
		return true;
	}
	return RequestOptionalTrigger(TrapCopy, FString::Printf(TEXT("%s activates its effect. Discard a card to negate it with Divine Wrath?"),
		*CardName(Victim)), bWorthIt, [Activate, OnDone](bool bYes)
		{
			if (bYes) Activate();
			else OnDone(false);
		}) != 0;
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
