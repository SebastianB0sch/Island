// Duel Academy Island - how an AI-controlled duelist decides what to do.
//
// The Main Phase is a loop: collect everything the active side could do, score
// each idea, perform the best one, look again.  Because nothing is remembered
// between steps except which ideas were already tried this turn, the loop can
// be suspended behind a player question and simply re-entered afterwards.
//
// Every worth below is on one scale: an average card is 100.  Only public
// information is used - an opponent's Set card is worth "a Set card".
//
// An FDuelAiProfile (Content/Data/Opponents/ai) turns the same machinery into
// a burn, stall, beatdown, fusion, ... duelist.

#include "DADuelEngine.h"

#include "DAEffectRuntime.h"
#include "DuelAcademyIsland.h"

namespace
{
	/** What a face-down card the viewer has never seen is worth. */
	constexpr int32 UnknownMonsterValue = 95;
	constexpr int32 UnknownSpellTrapValue = 90;
	/** An unknown Set monster is assumed to have about this much DEF. */
	constexpr int32 UnknownDef = 1400;
	/** A beginner leaves Set monsters alone below this ATK. */
	constexpr int32 FearSetAtk = 2000;
	/** An idea scoring below this is not worth a card or a risk. */
	constexpr int32 MinimumBenefit = 10;
	constexpr int32 LethalBonus = 5000;
	/** Tries per card, action and turn; effects without a once-per-turn limit use them all. */
	constexpr int32 MaxAttempts = 5;
	constexpr int32 MaxActionsPerPhase = 40;

	/** The order in which equally sensible ideas are carried out. */
	constexpr int32 DrawFirst = 900;
	constexpr int32 ClearBackrow = 800;
	constexpr int32 SearchDeck = 700;
	constexpr int32 RemoveMonsters = 600;
	constexpr int32 BigSummons = 550;
	constexpr int32 FlipBeforeSummon = 510;
	constexpr int32 SummonFromHand = 500;
	constexpr int32 Revive = 450;
	constexpr int32 PowerUp = 400;
	constexpr int32 UseEffects = 350;
	constexpr int32 Reposition = 300;
	constexpr int32 BurnAndHeal = 200;
	constexpr int32 SetBackrow = 100;

	/** Spells and Traps the engine resolves in C++ (everything else needs a script). */
	const TSet<FString>& EngineSpellTrapNames()
	{
		static const TSet<FString> Names = {
			TEXT("Pot of Greed"), TEXT("Graceful Charity"), TEXT("Upstart Goblin"), TEXT("Card Destruction"),
			TEXT("Heavy Storm"), TEXT("Giant Trunade"), TEXT("Fissure"), TEXT("Tribute to the Doomed"),
			TEXT("Book of Moon"), TEXT("Premature Burial"), TEXT("Snatch Steal"), TEXT("Autonomous Action Unit"),
			TEXT("Monster Reincarnation"), TEXT("Salvage"), TEXT("Nobleman of Extermination"),
			TEXT("Special Hurricane"), TEXT("Transcendent Wings"), TEXT("Elegant Egotist"),
			TEXT("Sparks"), TEXT("Polymerization"), TEXT("Miracle Fusion"),
			TEXT("Dragon's Mirror"), TEXT("Power Bond"), TEXT("Umi"), TEXT("A Legendary Ocean"), TEXT("Umiiruka"),
			TEXT("Rising Air Current"), TEXT("Harpies' Hunting Ground"), TEXT("Skyscraper"),
			TEXT("Black Pendant"), TEXT("Burning Spear"), TEXT("Salamandra"), TEXT("Gust Fan"),
			TEXT("Steel Shell"), TEXT("Power of Kaishin"), TEXT("Cyber Shield"), TEXT("United We Stand"),
			TEXT("Mage Power"), TEXT("Fusion Weapon"), TEXT("Mirror Force"), TEXT("Magic Cylinder"),
			TEXT("Negate Attack"), TEXT("A Hero Emerges"), TEXT("Trap Hole"), TEXT("Torrential Tribute"),
			TEXT("Magic Jammer"), TEXT("Divine Wrath"), TEXT("Seven Tools of the Bandit"), TEXT("Call of the Haunted"), TEXT("Backfire"),
			TEXT("Spiritual Fire Art - Kurenai"), TEXT("Spiritual Water Art - Aoi"),
			TEXT("Spiritual Wind Art - Miyabi"), TEXT("Infinite Cards"), TEXT("Kishido Spirit"),
		};
		return Names;
	}

	const TSet<FString>& EngineFlipNames()
	{
		static const TSet<FString> Names = {
			TEXT("Man-Eater Bug"), TEXT("Penguin Soldier"), TEXT("Hane-Hane"), TEXT("Gale Lizard"),
			TEXT("Needle Worm"), TEXT("Magician of Faith"), TEXT("Princess of Tsurugi"),
			TEXT("Lady Assailant of Flames"), TEXT("Cyber Jar"),
		};
		return Names;
	}

	bool IsPowerCard(const FString& Name)
	{
		static const TSet<FString> Names = {
			TEXT("Pot of Greed"), TEXT("Graceful Charity"), TEXT("Snatch Steal"), TEXT("Premature Burial"),
			TEXT("Heavy Storm"), TEXT("Mirror Force"), TEXT("Magic Cylinder"), TEXT("Torrential Tribute"),
			TEXT("Call of the Haunted"), TEXT("Ring of Destruction"), TEXT("Raigeki"), TEXT("Dark Hole"),
			TEXT("Monster Reborn"), TEXT("Change of Heart"), TEXT("Harpie's Feather Duster"),
		};
		return Names.Contains(Name);
	}

	int32 AttemptKey(int32 Uid, int32 Kind)
	{
		return Uid * 16 + Kind;
	}

	int32 Scaled(int32 Value, float Weight)
	{
		return FMath::RoundToInt(static_cast<float>(Value) * Weight);
	}
}

// ---------------------------------------------------------------------------
// Profile and card worth
// ---------------------------------------------------------------------------

void FDuelEngine::SetAiProfile(EDuelOwner Side, const FDuelAiProfile& Profile)
{
	(Side == EDuelOwner::Player ? PlayerAiProfile : OpponentAiProfile) = Profile;
}

const FDuelAiProfile& FDuelEngine::AiProfile(EDuelOwner Side) const
{
	return Side == EDuelOwner::Player ? PlayerAiProfile : OpponentAiProfile;
}

int32 FDuelEngine::AiTasteBonus(const FDuelCard& Card) const
{
	const FDuelAiProfile& Profile = AiProfile(Card.Controller);
	int32 Bonus = 0;
	if (Profile.PreferredCards.Contains(Card.Data.Name)) Bonus += 30;
	if (Profile.AvoidCards.Contains(Card.Data.Name)) Bonus -= 40;
	return Bonus;
}

bool FDuelEngine::HasCardEffect(const FDuelCard& Card) const
{
	if (Card.IsMonster())
	{
		return true;
	}
	return EngineSpellTrapNames().Contains(Card.Data.Name) || IsCounterCardName(Card.Data.Name) || IsRitualSpell(Card)
		|| (EffectRuntime && EffectRuntime->HasScript(Card.Data.Id));
}

bool FDuelEngine::IsBattlePhaseAllowed() const
{
	return (bScenarioActive || TurnNumber > 1) && SideRef(ActiveSide).SkipBattles == 0
		&& !(EffectRuntime && EffectRuntime->IsBattlePhaseLocked());
}

bool FDuelEngine::AiHasFlipEffect(const FDuelCard& Card) const
{
	return EngineFlipNames().Contains(Card.Data.Name)
		|| (EffectRuntime && EffectRuntime->HasScriptTrigger(Card.Data.Id, EDEffectTrigger::OnFlip));
}

int32 FDuelEngine::AiCardValue(const FDuelCard& Card) const
{
	const EDuelOwner Side = Card.Controller;
	int32 Value = AiTasteBonus(Card);
	if (Card.IsMonster())
	{
		if (Card.Data.Name.Contains(TEXT("Forbidden One")))
		{
			return 400;
		}
		Value += 40 + FMath::Max(Card.Data.Atk, Card.Data.Def * 4 / 5) / 20;
		if (Card.Data.CardType != TEXT("Normal Monster")) Value += 10;
		if (AiHasFlipEffect(Card)) Value += 25;
		if (Card.IsFusion()) Value += 40;
		// A monster that cannot reach the field soon is a dead draw.
		const int32 Tributes = GetTributeCount(Card);
		if (Tributes == 1) Value -= 20;
		else if (Tributes == 2) Value -= CountMonsters(Side) >= 2 ? 35 : 65;
		return FMath::Max(5, Value);
	}
	if (!HasCardEffect(Card))
	{
		return 5;
	}
	const FString& Name = Card.Data.Name;
	Value += 90;
	if (IsPowerCard(Name)) Value += 80;
	if (IsFusionSpellName(Name)) Value += FindFusionOption(Side, Name, nullptr, nullptr) ? 60 : -20;
	if (Card.Data.Subtype == TEXT("Equip")) Value -= 15;
	if (Name == TEXT("Sparks")) Value -= 60;
	if (IsFieldSpellCard(Card) && SideRef(Side).Field.IsValid() && SideRef(Side).Field.Data.Name == Name) Value -= 70;
	return FMath::Max(5, Value);
}

int32 FDuelEngine::AiFieldValue(const FDuelCard& Card, EDuelOwner Viewer) const
{
	if (!Card.IsValid())
	{
		return 0;
	}
	const bool bKnown = Card.bFaceUp || Card.Controller == Viewer;
	if (Card.IsMonster())
	{
		if (!bKnown)
		{
			return UnknownMonsterValue;
		}
		int32 Value = 40 + FMath::Max(GetAtk(Card), GetDef(Card) * 3 / 4) / 14;
		if (Card.Data.CardType != TEXT("Normal Monster")) Value += 10;
		if (Card.Controller == Viewer) Value += AiTasteBonus(Card) / 2;
		return Value;
	}
	if (!bKnown)
	{
		return UnknownSpellTrapValue;
	}
	if (!HasCardEffect(Card))
	{
		return 5;
	}
	const int32 LinkedUid = Card.EquippedToUid != 0 ? Card.EquippedToUid : Card.TiedToUid;
	if (Card.bFaceUp && LinkedUid != 0)
	{
		const FDuelCard* Linked = FindMonster(LinkedUid);
		if (!Linked)
		{
			return 5;
		}
		const FString& Name = Card.Data.Name;
		const bool bCarriesMonster = Name == TEXT("Snatch Steal") || Name == TEXT("Premature Burial")
			|| Name == TEXT("Call of the Haunted") || Name == TEXT("Autonomous Action Unit");
		return bCarriesMonster ? AiFieldValue(*Linked, Viewer) + 40 : 70;
	}
	return AiCardValue(Card);
}

int32 FDuelEngine::AiBoardValue(EDuelOwner Side, EDuelOwner Viewer, bool bMonsters, bool bSpells) const
{
	const FDuelSide& State = SideRef(Side);
	int32 Total = 0;
	if (bMonsters)
	{
		for (const FDuelCard& Card : State.Monsters) Total += AiFieldValue(Card, Viewer);
	}
	if (bSpells)
	{
		for (const FDuelCard& Card : State.Spells) Total += AiFieldValue(Card, Viewer);
		Total += AiFieldValue(State.Field, Viewer);
	}
	return Total;
}

int32 FDuelEngine::AiBestAtk(EDuelOwner Side, bool bAttackPositionOnly) const
{
	int32 Best = 0;
	for (const FDuelCard& Card : SideRef(Side).Monsters)
	{
		if (Card.IsValid() && Card.bFaceUp
			&& (!bAttackPositionOnly || Card.Position == EDuelPosition::Attack))
		{
			Best = FMath::Max(Best, GetAtk(Card));
		}
	}
	return Best;
}

int32 FDuelEngine::AiLowestHandValue(EDuelOwner Side, int32 ExceptUid) const
{
	int32 Lowest = TNumericLimits<int32>::Max();
	for (const FDuelCard& Card : SideRef(Side).Hand)
	{
		if (Card.Uid != ExceptUid) Lowest = FMath::Min(Lowest, AiCardValue(Card));
	}
	return Lowest == TNumericLimits<int32>::Max() ? 0 : Lowest;
}

int32 FDuelEngine::AiRemovalBenefit(EDuelOwner Side, const FDuelCard& Target) const
{
	const FDuelAiProfile& Profile = AiProfile(Side);
	const int32 Value = Scaled(AiFieldValue(Target, Side), 0.6f + 0.6f * Profile.Weight(TEXT("removal"), 0.6f));
	if (Profile.Difficulty <= 1 || !Target.IsMonster() || !Target.bFaceUp)
	{
		return Value;
	}
	// Keep the card for a real threat when a monster already deals with this one.
	const int32 OwnBest = AiBestAtk(Side, false);
	const int32 Guard = Target.Position == EDuelPosition::Attack ? GetAtk(Target) : GetDef(Target);
	const bool bHandledInBattle = OwnBest > Guard && IsBattlePhaseAllowed();
	return bHandledInBattle && GetAtk(Target) < Profile.SaveRemovalForAtk ? 0 : Value;
}

// ---------------------------------------------------------------------------
// Main Phase: the loop
// ---------------------------------------------------------------------------

void FDuelEngine::AiPlayMainPhase()
{
	for (int32 Step = 0; Step < MaxActionsPerPhase; ++Step)
	{
		if (bWinnerSet || !IsMainPhase() || HasPendingChoiceFor(EDuelOwner::Player)
			|| DeferredContinuations.Num() > 0 || !AiTakeMainAction())
		{
			return;
		}
	}
}

bool FDuelEngine::AiTakeMainAction()
{
	if (bWinnerSet || !IsMainPhase())
	{
		return false;
	}
	TArray<FAiAction> Actions;
	AiCollectSpellActions(Actions);
	AiCollectSummonActions(Actions);
	AiCollectFieldActions(Actions);

	const FAiAction* Best = nullptr;
	for (const FAiAction& Action : Actions)
	{
		const int32 Tried = AiAttempts.FindRef(AttemptKey(Action.Uid, static_cast<int32>(Action.Kind)));
		const int32 Limit = Action.Kind == EAiActionKind::MonsterEffect ? MaxAttempts : 1;
		if (Tried < Limit && (!Best || Action.Score > Best->Score))
		{
			Best = &Action;
		}
	}
	if (!Best)
	{
		return false;
	}
	++AiAttempts.FindOrAdd(AttemptKey(Best->Uid, static_cast<int32>(Best->Kind)), 0);
	AiPerform(*Best);
	return true;
}

bool FDuelEngine::AiPerform(const FAiAction& Action)
{
	const EDuelOwner Side = ActiveSide;
	FString Error;
	switch (Action.Kind)
	{
	case EAiActionKind::Spell:
		if (FDuelCard* Card = FindCard(Action.Uid))
		{
			AiActivateSpellCard(*Card);
			return true;
		}
		return false;
	case EAiActionKind::NormalSummon:
		AiPerformNormalSummon(Action);
		return true;
	case EAiActionKind::SpecialSummon:
		return SpecialSummonFor(Side, Action.Uid, Error);
	case EAiActionKind::FlipSummon:
		return FlipSummonFor(Side, Action.Uid, Error);
	case EAiActionKind::ChangePosition:
		return ChangePositionFor(Side, Action.Uid, Error);
	case EAiActionKind::MonsterEffect:
		return ActivateMonsterEffect(Action.Uid, Error);
	case EAiActionKind::SetTrap:
		if (FDuelCard* Trap = FindSpellTrap(Action.Uid))
		{
			return ActivateTrapInternal(*Trap, Side, false);
		}
		return false;
	case EAiActionKind::FieldFusion:
		return UseFusionGateFor(Side, Action.Uid, Error);
	case EAiActionKind::ContactFusion:
		if (const FDuelCard* Material = FindMonster(Action.Uid))
		{
			const FDuelCard Copy = *Material;
			return PerformFusionFor(Side, Copy, TEXT("Contact Fusion"));
		}
		return false;
	case EAiActionKind::SetCard:
		return AiSetSpellTrap(Action.Uid);
	default:
		return false;
	}
}

// ---------------------------------------------------------------------------
// Main Phase: Spells
// ---------------------------------------------------------------------------

void FDuelEngine::AiCollectSpellActions(TArray<FAiAction>& Out)
{
	const EDuelOwner Side = ActiveSide;
	// The benefit functions look at (and briefly change) the board, so work on
	// uids instead of holding references into the hand.
	TArray<int32> Uids;
	for (const FDuelCard& Card : SideRef(Side).Hand)
	{
		if (Card.IsSpell() || Card.IsTrap()) Uids.Add(Card.Uid);
	}
	for (int32 Uid : Uids)
	{
		const FDuelCard* Found = FindCard(Uid);
		if (!Found) continue;
		const FDuelCard Card = *Found;
		FAiAction Action;
		Action.Uid = Uid;
		if (Card.IsSpell() && HasCardEffect(Card) && CanActivateSpellCard(Card))
		{
			const int32 Benefit = AiSpellBenefit(Card);
			if (Benefit >= MinimumBenefit)
			{
				Action.Kind = EAiActionKind::Spell;
				Action.Score = Benefit;
				const FString& Name = Card.Data.Name;
				if (Name == TEXT("Pot of Greed") || Name == TEXT("Graceful Charity") || Name == TEXT("Upstart Goblin")) Action.Score += DrawFirst;
				else if (Name == TEXT("Heavy Storm") || Name == TEXT("Giant Trunade") || Name == TEXT("Nobleman of Extermination")) Action.Score += ClearBackrow;
				else if (Name == TEXT("Salvage") || Name == TEXT("Monster Reincarnation")) Action.Score += SearchDeck;
				else if (Name == TEXT("Fissure") || Name == TEXT("Tribute to the Doomed") || Name == TEXT("Snatch Steal")
					|| Name == TEXT("Special Hurricane") || Name == TEXT("Book of Moon")) Action.Score += RemoveMonsters;
				else if (IsFusionSpellName(Name) || IsRitualSpell(Card) || Name == TEXT("Elegant Egotist")) Action.Score += BigSummons;
				else if (Name == TEXT("Premature Burial") || Name == TEXT("Autonomous Action Unit") || Name == TEXT("Transcendent Wings")) Action.Score += Revive;
				else if (Name == TEXT("Sparks") || Name == TEXT("Card Destruction")) Action.Score += BurnAndHeal;
				else if (IsFieldSpellCard(Card)) Action.Score += SummonFromHand + 60;
				else if (Card.Data.Subtype == TEXT("Equip")) Action.Score += PowerUp;
				else if (EffectRuntime)
				{
					switch (EffectRuntime->GetEffectRole(Card.Data.Id))
					{
					case EDEffectRole::Draw: Action.Score += DrawFirst; break;
					case EDEffectRole::Backrow: Action.Score += ClearBackrow; break;
					case EDEffectRole::Search: Action.Score += SearchDeck; break;
					case EDEffectRole::Removal: Action.Score += RemoveMonsters; break;
					case EDEffectRole::Summon: Action.Score += BigSummons; break;
					case EDEffectRole::Burn: Action.Score += BurnAndHeal; break;
					default: Action.Score += UseEffects; break;
					}
				}
				Out.Add(Action);
				continue;
			}
		}
		const int32 SetBenefit = AiSetCardBenefit(Card);
		if (SetBenefit >= MinimumBenefit)
		{
			Action.Kind = EAiActionKind::SetCard;
			Action.Score = SetBackrow + SetBenefit / 10;
			Out.Add(Action);
		}
	}
}

int32 FDuelEngine::AiSetCardBenefit(const FDuelCard& Card)
{
	const EDuelOwner Side = Card.Controller;
	if (!HasCardEffect(Card) || EmptySpellZone(Side) == INDEX_NONE || !CanAffordHandPlay(Side))
	{
		return 0;
	}
	if (Card.IsSpell())
	{
		// Set Quick-Plays can answer the player's turn.
		if (Card.Data.Subtype != TEXT("Quick-Play")) return 0;
		// It answers damage from an own attack, so it belongs in the hand.
		if (IsName(Card, TEXT("Sebek's Blessing"))) return 0;
		// A boost may decide this turn's battles; what is left is Set afterwards.
		if (Phase == EDuelPhase::Main1 && AiWantsBattlePhase() && EffectRuntime && EffectRuntime->IsBattleTrick(Card)) return 0;
	}
	else if (!Card.IsTrap())
	{
		return 0;
	}
	// Leave one zone open for a Spell drawn later.
	int32 Occupied = 0;
	int32 Copies = 0;
	for (const FDuelCard& Spell : SideRef(Side).Spells)
	{
		if (!Spell.IsValid()) continue;
		++Occupied;
		if (Spell.Data.Id == Card.Data.Id && Spell.Data.Subtype == TEXT("Continuous")) ++Copies;
	}
	if (Occupied >= 4 || Copies > 0)
	{
		return 0;
	}
	if (AiProfile(Side).Difficulty >= 3 && Occupied >= 3)
	{
		// Do not hand Heavy Storm a full row.
		return 0;
	}
	return Scaled(AiCardValue(Card), 0.5f + 0.5f * AiWeight(Side, TEXT("set_trap"), 0.7f));
}

bool FDuelEngine::AiSetSpellTrap(int32 Uid)
{
	const EDuelOwner Side = ActiveSide;
	FDuelCard Copy;
	if (EmptySpellZone(Side) == INDEX_NONE || !RemoveFromZone(Copy, Uid))
	{
		return false;
	}
	if (!PlaceSpellTrap(Side, Copy, false, false))
	{
		MoveToHand(Copy);
		return false;
	}
	Log(FString::Printf(TEXT("%s Sets a card face-down."), *SideRef(Side).Name), TEXT("set"));
	FDuelVisualEvent& SetEvent = EmitVisual(EDuelVisualEventType::SetCard, Side, &Copy, 0, TEXT("Set Card"), true);
	SetEvent.Zone = FindSpellZone(Side, Uid);
	PayHandPlayCost(Side);
	return true;
}

int32 FDuelEngine::AiFusionBenefit(EDuelOwner Side, const FString& FusionType) const
{
	const TArray<FFusionOption> Options = CollectFusionOptions(Side, FusionType);
	if (Options.Num() == 0)
	{
		return 0;
	}
	const FDuelCard* Result = FindCard(Options[0].ResultUid);
	int32 Value = Options[0].Score + Scaled(60, AiWeight(Side, TEXT("fusion"), 0.3f) - 0.3f);
	if (FusionType == TEXT("Power Bond") && Result)
	{
		// The recoil has to be survivable, or not matter any more.
		const bool bLethal = Phase == EDuelPhase::Main1 && IsBattlePhaseAllowed() && CountMonsters(Other(Side)) == 0
			&& Result->Data.Atk * 2 >= SideRef(Other(Side)).LP;
		if (!bLethal) Value -= Result->Data.Atk >= SideRef(Side).LP ? 1000 : Result->Data.Atk / 20;
	}
	return Value;
}

int32 FDuelEngine::AiFieldSpellBenefit(const FDuelCard& Card)
{
	const EDuelOwner Side = Card.Controller;
	FDuelSide& State = SideRef(Side);
	if (State.Field.IsValid() && State.Field.Data.Name == Card.Data.Name)
	{
		return 0;
	}
	auto Strength = [this, Side]()
	{
		int32 Total = 0;
		for (const FDuelCard& Own : SideRef(Side).Monsters) if (Own.IsValid()) Total += GetAtk(Own);
		for (const FDuelCard& Own : SideRef(Side).Hand) if (Own.IsMonster()) Total += GetAtk(Own) / 2;
		for (const FDuelCard& Enemy : SideRef(Other(Side)).Monsters) if (Enemy.IsValid() && Enemy.bFaceUp) Total -= GetAtk(Enemy);
		return Total;
	};
	// Try the field on for size: every stat rule already reads the Field Zones.
	const int32 Before = Strength();
	const FDuelCard OwnField = State.Field;
	const FDuelCard EnemyField = SideRef(Other(Side)).Field;
	State.Field = Card;
	State.Field.bFaceUp = true;
	SideRef(Other(Side)).Field = FDuelCard();
	if (EffectRuntime) EffectRuntime->RecomputeContinuous();
	const int32 After = Strength();
	State.Field = OwnField;
	SideRef(Other(Side)).Field = EnemyField;
	if (EffectRuntime) EffectRuntime->RecomputeContinuous();

	int32 Value = (After - Before) / 8 + AiTasteBonus(Card);
	// Fields with a rule instead of a stat change (Skyscraper, Fusion Gate, ...).
	if (After == Before) Value += Card.Data.Name == TEXT("Fusion Gate") && State.Extra.Num() > 0 ? 70 : 25;
	if (EnemyField.IsValid()) Value += 40;
	if (OwnField.IsValid()) Value -= 40;
	return Scaled(Value, 0.4f + 0.8f * AiWeight(Side, TEXT("field_spell"), 0.7f));
}

int32 FDuelEngine::AiSpellBenefit(const FDuelCard& Card)
{
	const EDuelOwner Side = Card.Controller;
	const EDuelOwner Opp = Other(Side);
	const FDuelSide& State = SideRef(Side);
	const FDuelSide& Enemy = SideRef(Opp);
	const FDuelAiProfile& Profile = AiProfile(Side);
	const FString& Name = Card.Data.Name;
	const int32 Taste = AiTasteBonus(Card);

	auto BestIn = [this, Side](const TArray<FDuelCard>& Pile, bool bMustBeSummonable)
	{
		int32 Best = 0;
		for (const FDuelCard& Candidate : Pile)
		{
			if (!Candidate.IsMonster() || (bMustBeSummonable && !CanBeSpecialSummonedByEffect(Candidate))) continue;
			Best = FMath::Max(Best, 40 + Candidate.Data.Atk / 14);
		}
		return Best;
	};

	if (Name == TEXT("Pot of Greed")) return State.Deck.Num() > 4 ? 200 : 0;
	if (Name == TEXT("Graceful Charity")) return State.Deck.Num() > 5 ? 150 : 0;
	if (Name == TEXT("Upstart Goblin")) return State.Deck.Num() > 3 ? 40 + Scaled(60, Profile.Weight(TEXT("draw"), 0.4f)) : 0;
	if (Name == TEXT("Card Destruction"))
	{
		int32 Own = 0;
		int32 OwnCount = 0;
		for (const FDuelCard& HandCard : State.Hand)
		{
			if (HandCard.Uid == Card.Uid) continue;
			Own += AiCardValue(HandCard);
			++OwnCount;
		}
		if (State.Deck.Num() <= OwnCount) return 0;
		if (Enemy.Deck.Num() < Enemy.Hand.Num()) return LethalBonus;
		// New cards are average; giving the opponent new ones is roughly neutral.
		return OwnCount * 95 - Own - 20;
	}
	if (Name == TEXT("Sparks"))
	{
		return Enemy.LP <= 200 ? LethalBonus : Scaled(30, Profile.Weight(TEXT("burn"), 0.1f) + 0.5f);
	}
	if (Name == TEXT("Heavy Storm"))
	{
		return AiBoardValue(Opp, Side, false, true) - AiBoardValue(Side, Side, false, true) - 110;
	}
	if (Name == TEXT("Giant Trunade"))
	{
		// Only worth it to clear the way for an attack this turn.
		return IsBattlePhaseAllowed() && Phase == EDuelPhase::Main1 && AiBestAtk(Side, true) > 0
			? CountSpells(Opp) * 60 - CountSpells(Side) * 25 - 70 : 0;
	}
	if (Name == TEXT("Nobleman of Extermination"))
	{
		return SideRef(Opp).Spells.ContainsByPredicate([](const FDuelCard& C) { return C.IsValid() && !C.bFaceUp; }) ? 60 : 0;
	}
	if (IsFusionSpellName(Name))
	{
		const int32 Benefit = AiFusionBenefit(Side, Name);
		return Benefit > 0 ? Benefit + Taste : 0;
	}
	if (Name == TEXT("Fissure"))
	{
		const FDuelCard* Target = ChooseMonster(Opp, [](const FDuelCard& C) { return C.bFaceUp; }, false);
		return Target ? AiRemovalBenefit(Side, *Target) - 30 : 0;
	}
	if (Name == TEXT("Tribute to the Doomed"))
	{
		const FDuelCard* Target = ChooseMonster(Opp, [](const FDuelCard&) { return true; }, true);
		return Target ? AiRemovalBenefit(Side, *Target) - AiLowestHandValue(Side, Card.Uid) / 2 - 30 : 0;
	}
	if (Name == TEXT("Snatch Steal"))
	{
		const FDuelCard* Target = ChooseMonster(Opp, [](const FDuelCard& C) { return C.bFaceUp; }, true);
		return Target && GetAtk(*Target) >= FMath::Min(1400, AiBestAtk(Side, false) + 1) ? AiFieldValue(*Target, Side) * 3 / 2 - 60 : 0;
	}
	if (Name == TEXT("Book of Moon"))
	{
		// Turn the monster we cannot beat into one we can.
		if (Phase != EDuelPhase::Main1 || !IsBattlePhaseAllowed()) return 0;
		const FDuelCard* Target = ChooseMonster(Opp, [](const FDuelCard& C) { return C.bFaceUp; }, true);
		const int32 OwnBest = AiBestAtk(Side, true);
		return Target && GetAtk(*Target) >= OwnBest && OwnBest > GetDef(*Target) ? AiFieldValue(*Target, Side) - 40 : 0;
	}
	if (Name == TEXT("Premature Burial"))
	{
		const int32 Best = BestIn(State.Graveyard, true);
		return State.LP > 1600 || Best >= 200 ? Best - 70 : 0;
	}
	if (Name == TEXT("Autonomous Action Unit"))
	{
		const int32 Best = BestIn(Enemy.Graveyard, true);
		return State.LP > 3000 ? Best - 80 : (State.LP > 1500 ? Best - 180 : 0);
	}
	if (Name == TEXT("Monster Reincarnation"))
	{
		return BestIn(State.Graveyard, false) - AiLowestHandValue(Side, Card.Uid) - 20;
	}
	if (Name == TEXT("Salvage")) return 110;
	if (Name == TEXT("Special Hurricane"))
	{
		int32 Net = -AiLowestHandValue(Side, Card.Uid) / 2 - 50;
		for (const FDuelCard& Monster : Enemy.Monsters) if (Monster.IsValid() && Monster.bSpecialSummoned) Net += AiFieldValue(Monster, Side);
		for (const FDuelCard& Monster : State.Monsters) if (Monster.IsValid() && Monster.bSpecialSummoned) Net -= AiFieldValue(Monster, Side);
		return Net;
	}
	if (IsRitualSpell(Card))
	{
		const TArray<FRitualOption> Options = CollectRitualOptions(Side, Card);
		return Options.Num() > 0 ? Options[0].Score + Scaled(80, Profile.Weight(TEXT("ritual"), 0.2f)) + Taste : 0;
	}
	if (Name == TEXT("Transcendent Wings")) return AiBestAtk(Opp, true) > AiBestAtk(Side, false) ? 60 : 0;
	if (Name == TEXT("Elegant Egotist")) return 130;
	if (Card.Data.Subtype == TEXT("Equip"))
	{
		const FDuelCard* Bearer = nullptr;
		if (EffectRuntime && EffectRuntime->HasScript(Card.Data.Id))
		{
			return EffectRuntime->EstimateActivation(Card, EDEffectTrigger::OnActivate) + Taste
				+ Scaled(20, Profile.Weight(TEXT("equip"), 0.5f));
		}
		Bearer = ChooseEquipTarget(Side, Name);
		return Bearer ? Scaled(60, 0.5f + Profile.Weight(TEXT("equip"), 0.5f)) + Taste : 0;
	}
	if (IsFieldSpellCard(Card)) return AiFieldSpellBenefit(Card);
	// A Quick-Play that only changes ATK or DEF is kept for the Damage Step.
	if (EffectRuntime && EffectRuntime->IsBattleTrick(Card) && Card.Data.Subtype == TEXT("Quick-Play")) return 0;
	if (EffectRuntime && EffectRuntime->HasScript(Card.Data.Id))
	{
		const int32 Estimate = EffectRuntime->EstimateActivation(Card, EDEffectTrigger::OnActivate);
		return Estimate > 0 ? Estimate + Taste : 0;
	}
	return 0;
}

void FDuelEngine::AiActivateSpellCard(FDuelCard& Card)
{
	const EDuelOwner Side = ActiveSide;
	const EDuelOwner Opp = Other(Side);
	const int32 Uid = Card.Uid;
	const FString Name = Card.Data.Name;
	const bool bFieldSpell = IsFieldSpellCard(Card);

	FDuelCard Copy;
	if (!RemoveFromZone(Copy, Uid))
	{
		return;
	}
	if (Copy.LastZone == EDuelZone::Hand) PayHandPlayCost(Side);
	if (Opp == EDuelOwner::Player && UsesPlayerResponseWindows())
	{
		// The Spell is activated on the field first so the player can see it
		// and answer it (Magic Jammer, Mystical Space Typhoon, ...).
		Log(FString::Printf(TEXT("%s %s."), *SideDoes(Side, TEXT("activate")), *Name), TEXT("spell"));
		if (!PlaceSpellTrap(Side, Copy, true, bFieldSpell))
		{
			MoveToHand(Copy);
			return;
		}
		if (FDuelCard* Placed = FindSpellTrap(Uid))
		{
			FDuelVisualEvent& SpellEvent = EmitVisual(EDuelVisualEventType::Spell, Side, Placed, 0, Name);
			SpellEvent.Zone = FindSpellZone(Side, Uid);
		}
		OfferResponsesToOpponentSpell(Uid, [this, Uid, Side, bFieldSpell](bool bNegated)
		{
			if (bWinnerSet)
			{
				return;
			}
			if (bNegated)
			{
				FDuelCard Countered;
				if (RemoveFromZone(Countered, Uid))
				{
					MoveToGrave(Countered, TEXT("countered"), true);
				}
				return;
			}
			FinishActivatedSpell(Uid, Side, bFieldSpell);
		});
		return;
	}
	if (TryCounterSpell(Side, Opp, &Copy))
	{
		MoveToGrave(Copy, TEXT("countered"), false);
		return;
	}
	Log(FString::Printf(TEXT("%s %s."), *SideDoes(Side, TEXT("activate")), *Name), TEXT("spell"));
	if (!PlaceSpellTrap(Side, Copy, true, bFieldSpell))
	{
		MoveToHand(Copy);
		return;
	}
	if (FDuelCard* Placed = FindSpellTrap(Uid))
	{
		FDuelVisualEvent& SpellEvent = EmitVisual(EDuelVisualEventType::Spell, Side, Placed, 0, Name);
		SpellEvent.Zone = FindSpellZone(Side, Uid);
		FinishActivatedSpell(Uid, Side, bFieldSpell);
	}
}

// ---------------------------------------------------------------------------
// Main Phase: summoning
// ---------------------------------------------------------------------------

int32 FDuelEngine::AiSummonValue(const FDuelCard& Card, EDuelOwner Side, bool bSet) const
{
	const FDuelAiProfile& Profile = AiProfile(Side);
	const EDuelOwner Opp = Other(Side);
	const int32 Atk = GetAtk(Card);
	const int32 Def = GetDef(Card);
	const int32 EnemyBest = AiBestAtk(Opp, false);
	const int32 OwnBest = AiBestAtk(Side, true);
	const float Stall = Profile.Weight(TEXT("stall"), 0.1f);
	const bool bBattleAhead = Phase == EDuelPhase::Main1 && IsBattlePhaseAllowed();
	const bool bFlip = AiHasFlipEffect(Card);

	if (Card.Data.Name.Contains(TEXT("Forbidden One")))
	{
		return -400;
	}
	int32 Value = AiTasteBonus(Card);
	if (bSet)
	{
		Value += 25 + Def / 18 + Scaled(40, Stall);
		if (bFlip) Value += 70;
		if (Def >= EnemyBest) Value += 30;
		// Setting a strong attacker wastes it.
		if (Atk > Def) Value -= (Atk - Def) / 30;
		return Value;
	}

	Value += 30 + Atk / 14;
	if (bFlip) Value -= 40;
	if (EffectRuntime)
	{
		Value += FMath::Clamp(EffectRuntime->EstimateSummonEffect(Card), -80, 150);
	}
	if (bBattleAhead)
	{
		int32 Attack = 0;
		if (CountMonsters(Opp) == 0)
		{
			Attack = Scaled(Atk / 12, Profile.Weight(TEXT("direct_attack"), 0.8f));
		}
		else
		{
			// What this monster adds is a target the board could not beat before.
			for (const FDuelCard& Enemy : SideRef(Opp).Monsters)
			{
				if (!Enemy.IsValid() || !Enemy.bFaceUp) continue;
				const int32 Guard = Enemy.Position == EDuelPosition::Attack ? GetAtk(Enemy) : GetDef(Enemy);
				if (Atk > Guard)
				{
					Attack = FMath::Max(Attack, AiFieldValue(Enemy, Side) / (OwnBest > Guard ? 4 : 2));
				}
			}
			Attack = Scaled(Attack, Profile.Weight(TEXT("attack"), 0.8f));
		}
		Value += Attack;
	}
	// A weaker monster left in Attack Position costs Life Points and a card.
	const int32 Exposure = FMath::Max(EnemyBest, CountMonsters(Opp) == 0 && Profile.Difficulty > 1 ? 1300 : 0);
	if (Exposure > Atk && Profile.Difficulty > 1)
	{
		const bool bBoardAnswersIt = bBattleAhead && OwnBest > EnemyBest;
		const float Caution = (1.35f - 0.7f * Profile.Aggression) * (bBoardAnswersIt ? 0.35f : 1.0f);
		Value -= Scaled((Exposure - Atk) / 9 + 35, Caution);
	}
	return Value - Scaled(35, Stall);
}

bool FDuelEngine::AiChooseTributes(EDuelOwner Side, int32 Count, TArray<int32>& OutUids, int32& OutCost,
	int32& OutBestAtk) const
{
	OutUids.Reset();
	OutCost = 0;
	OutBestAtk = 0;
	TArray<const FDuelCard*> Candidates;
	for (const FDuelCard& Monster : SideRef(Side).Monsters)
	{
		if (Monster.IsValid() && !Monster.bNoTributeSummon) Candidates.Add(&Monster);
	}
	if (Candidates.Num() < Count || (Count > 0 && EffectRuntime && EffectRuntime->IsTributeLocked()))
	{
		return false;
	}
	for (int32 Pick = 0; Pick < Count; ++Pick)
	{
		int32 Cheapest = 0;
		for (int32 I = 1; I < Candidates.Num(); ++I)
		{
			if (AiFieldValue(*Candidates[I], Side) < AiFieldValue(*Candidates[Cheapest], Side)) Cheapest = I;
		}
		OutUids.Add(Candidates[Cheapest]->Uid);
		OutCost += AiFieldValue(*Candidates[Cheapest], Side);
		OutBestAtk = FMath::Max(OutBestAtk, GetAtk(*Candidates[Cheapest]));
		Candidates.RemoveAt(Cheapest);
	}
	return true;
}

void FDuelEngine::AiCollectSummonActions(TArray<FAiAction>& Out)
{
	const EDuelOwner Side = ActiveSide;
	const FDuelSide& State = SideRef(Side);
	const FDuelAiProfile& Profile = AiProfile(Side);
	if (!CanAffordHandPlay(Side)) return;
	const bool bRoom = EmptyMonsterZone(Side) != INDEX_NONE;
	const bool bCanNormal = CanPlaceFromHand(Side, false);
	const bool bCanSet = CanPlaceFromHand(Side, true);

	FAiAction BestSummon;
	for (const FDuelCard& Card : State.Hand)
	{
		if (!Card.IsMonster()) continue;

		const bool bInherent = EffectRuntime && EffectRuntime->HasInherentSummon(Card);
		if (bRoom && (CanSpecialSummon(Card) || (bInherent && EffectRuntime->CanInherentSummon(Card))))
		{
			const int32 Cost = bInherent ? EffectRuntime->EstimateCosts(Card, EDEffectTrigger::InherentSummon) : 20;
			const int32 Score = AiSummonValue(Card, Side, false) - Cost;
			if (Score >= MinimumBenefit)
			{
				FAiAction Action;
				Action.Kind = EAiActionKind::SpecialSummon;
				Action.Uid = Card.Uid;
				Action.Score = BigSummons + Score / 2;
				Out.Add(Action);
			}
		}

		if ((!bCanNormal && !bCanSet) || IsNormalSummonLocked(Card)) continue;
		const int32 Required = GetTributeCount(Card);
		TArray<int32> Tributes;
		int32 TributeCost = 0;
		int32 TributeAtk = 0;
		if (Required == 0 ? !bRoom : !AiChooseTributes(Side, Required, Tributes, TributeCost, TributeAtk)) continue;
		for (bool bSet : { false, true })
		{
			if (bSet ? !bCanSet : !bCanNormal) continue;
			if (bSet && Required == 0 && IsName(Card, TEXT("Swift Gaia the Fierce Knight"))) continue;
			int32 Score = AiSummonValue(Card, Side, bSet);
			if (Required > 0)
			{
				const int32 Body = bSet ? GetDef(Card) : GetAtk(Card);
				if (Body < TributeAtk + Profile.TributeMinGain) continue;
				Score += Scaled(Body / 14, Profile.Weight(TEXT("big_monster"), 0.6f)) - TributeCost;
			}
			if (Score >= MinimumBenefit && Score > BestSummon.Score)
			{
				BestSummon.Kind = EAiActionKind::NormalSummon;
				BestSummon.Uid = Card.Uid;
				BestSummon.Score = Score;
				BestSummon.TributeUids = Tributes;
				BestSummon.bSet = bSet;
			}
		}
	}
	if (BestSummon.Kind != EAiActionKind::None)
	{
		BestSummon.Score = SummonFromHand + FMath::Min(BestSummon.Score, 400) / 10;
		Out.Add(BestSummon);
	}
}

void FDuelEngine::AiPerformNormalSummon(const FAiAction& Action)
{
	const EDuelOwner Side = ActiveSide;
	FDuelSide& State = SideRef(Side);
	const int32 Uid = Action.Uid;
	FDuelCard Copy;
	if (State.bNormalSummoned || !RemoveFromZone(Copy, Uid))
	{
		return;
	}
	const FString Name = Copy.Data.Name;
	for (int32 TributeUid : Action.TributeUids)
	{
		FDuelCard Tribute;
		if (RemoveFromZone(Tribute, TributeUid))
		{
			CleanupEquips(Tribute);
			Log(FString::Printf(TEXT("%s %s."), *SideDoes(Side, TEXT("tribute")), *CardName(Tribute)), TEXT("summon"));
			MoveToGrave(Tribute, TEXT("tribute summon"), true);
			if (bWinnerSet)
			{
				State.Hand.Add(Copy);
				return;
			}
		}
	}
	const int32 Tributes = Action.TributeUids.Num();
	const bool bFaceDown = Action.bSet && !MustSetFaceUp();
	if (!PlaceMonster(Side, Copy, !bFaceDown, Action.bSet ? EDuelPosition::Defense : EDuelPosition::Attack))
	{
		MoveToGrave(Copy, TEXT("no monster zone"), false);
		return;
	}
	State.bNormalSummoned = true;
	PayHandPlayCost(Side);
	// The name of a Set monster stays hidden from the other side of the table.
	Log(bFaceDown
		? FString::Printf(TEXT("%s Sets a monster."), *State.Name)
		: FString::Printf(TEXT("%s %s Summons %s."), *State.Name, Tributes > 0 ? TEXT("Tribute") : TEXT("Normal"), *Name),
		TEXT("summon"));
	FDuelCard* Placed = bWinnerSet ? nullptr : FindMonster(Uid);
	if (!Placed)
	{
		return;
	}
	if (bFaceDown)
	{
		FDuelVisualEvent& SetEvent = EmitVisual(EDuelVisualEventType::SetCard, Side, Placed, Tributes, TEXT("Set Monster"), true);
		SetEvent.Zone = FindMonsterZone(Side, Uid);
	}
	else
	{
		OnSummon(*Placed, false, Tributes);
	}
	if (!bWinnerSet)
	{
		if (bFaceDown) AfterMonsterSet(Uid, Tributes);
		else if (FDuelCard* Live = FindMonster(Uid)) TriggerSummonTraps(*Live, true);
	}
}

// ---------------------------------------------------------------------------
// Main Phase: cards already on the field
// ---------------------------------------------------------------------------

int32 FDuelEngine::AiMonsterEffectBenefit(const FDuelCard& Card)
{
	const EDuelOwner Side = Card.Controller;
	const EDuelOwner Opp = Other(Side);
	const FDuelSide& State = SideRef(Side);
	const FDuelSide& Enemy = SideRef(Opp);
	const int32 DiscardCost = AiLowestHandValue(Side, 0) * 2 / 3;

	if (IsName(Card, TEXT("Elemental Hero Thunder Giant")))
	{
		int32 Best = 0;
		for (const FDuelCard& Monster : Enemy.Monsters)
		{
			if (Monster.IsValid() && Monster.bFaceUp && Monster.Data.Atk < GetAtk(Card)) Best = FMath::Max(Best, AiRemovalBenefit(Side, Monster));
		}
		return Best > 0 ? Best - DiscardCost : 0;
	}
	if (IsName(Card, TEXT("Legendary Flame Lord")))
	{
		return AiBoardValue(Opp, Side, true, false) - (AiBoardValue(Side, Side, true, false) - AiFieldValue(Card, Side)) - 40;
	}
	if (IsName(Card, TEXT("Gray Wing")))
	{
		return IsBattlePhaseAllowed() && (CountMonsters(Opp) == 0 || GetAtk(Card) > AiBestAtk(Opp, false))
			? GetAtk(Card) / 14 - DiscardCost : 0;
	}
	if (IsName(Card, TEXT("Lady Ninja Yae")))
	{
		return IsBattlePhaseAllowed() ? CountSpells(Opp) * 50 - 80 : 0;
	}
	if (IsName(Card, TEXT("Levia-Dragon - Daedalus")) || IsName(Card, TEXT("Ocean Dragon Lord - Neo-Daedalus")))
	{
		int32 Net = AiBoardValue(Opp, Side, true, true) - (AiBoardValue(Side, Side, true, true) - AiFieldValue(Card, Side));
		if (IsName(Card, TEXT("Ocean Dragon Lord - Neo-Daedalus"))) Net += (Enemy.Hand.Num() - State.Hand.Num()) * 80;
		return Net;
	}
	if (IsName(Card, TEXT("Ultimate Baseball Kid")))
	{
		return Enemy.LP <= 500 ? LethalBonus : 0;
	}
	return EffectRuntime ? EffectRuntime->EstimateActivation(Card, EDEffectTrigger::Manual) : 0;
}

void FDuelEngine::AiCollectFieldActions(TArray<FAiAction>& Out)
{
	const EDuelOwner Side = ActiveSide;
	const EDuelOwner Opp = Other(Side);
	const FDuelAiProfile& Profile = AiProfile(Side);
	const int32 EnemyBest = AiBestAtk(Opp, false);
	const bool bEnemyEmpty = CountMonsters(Opp) == 0;

	for (const FDuelCard& Monster : SideRef(Side).Monsters)
	{
		if (!Monster.IsValid()) continue;
		FAiAction Action;
		Action.Uid = Monster.Uid;
		if (!Monster.bFaceUp)
		{
			if (!CanFlipSummon(Monster)) continue;
			// Keep a good wall down; turn over anything that wants to act.
			int32 Benefit = AiHasFlipEffect(Monster)
				? (EnemyBest > 0 || !bEnemyEmpty ? 60 : 15)
				: AiSummonValue(Monster, Side, false) - AiSummonValue(Monster, Side, true) - 5;
			if (Phase == EDuelPhase::Main2) Benefit -= 40;
			if (Benefit >= MinimumBenefit)
			{
				Action.Kind = EAiActionKind::FlipSummon;
				Action.Score = FlipBeforeSummon + Benefit / 20;
				Out.Add(Action);
			}
			continue;
		}
		if (GetMonsterEffectActionsFor(Monster).Num() > 0)
		{
			const int32 Benefit = AiMonsterEffectBenefit(Monster);
			if (Benefit >= MinimumBenefit)
			{
				Action.Kind = EAiActionKind::MonsterEffect;
				Action.Score = UseEffects + FMath::Min(Benefit, 300) / 2 + (Benefit >= LethalBonus ? LethalBonus : 0);
				Out.Add(Action);
			}
		}
		if (CanChangePosition(Monster))
		{
			const int32 Atk = GetAtk(Monster);
			const int32 Def = GetDef(Monster);
			bool bChange = false;
			if (Monster.Position == EDuelPosition::Defense)
			{
				bChange = Phase == EDuelPhase::Main1 && IsBattlePhaseAllowed()
					&& Scaled(100, Profile.Weight(TEXT("attack"), 0.8f)) >= 20
					&& (Atk > EnemyBest ? Atk > 0 : (Profile.Aggression >= 0.9f && Atk + 300 > EnemyBest && Atk > Def));
			}
			else
			{
				// Main Phase 2 (or a turn without a battle): cover the monsters
				// that would only lose Life Points next turn.
				bChange = Profile.Difficulty > 1 && (Phase == EDuelPhase::Main2 || !IsBattlePhaseAllowed())
					&& EnemyBest > Atk && (Def > Atk || Atk < 1500 || EnemyBest - Atk >= 500);
			}
			if (bChange)
			{
				Action.Kind = EAiActionKind::ChangePosition;
				Action.Score = Reposition;
				Out.Add(Action);
			}
		}
	}

	// Effects that are activated from a face-up Spell/Trap or from the hand.
	TArray<const FDuelCard*> Sources;
	for (const FDuelCard& Card : SideRef(Side).Spells) if (Card.IsValid() && Card.bFaceUp) Sources.Add(&Card);
	for (const FDuelCard& Card : SideRef(Side).Hand) if (Card.IsMonster()) Sources.Add(&Card);
	if (SideRef(Side).Field.IsValid()) Sources.Add(&SideRef(Side).Field);
	for (const FDuelCard* Card : Sources)
	{
		if (!EffectRuntime || !EffectRuntime->HasManualEffect(*Card)
			|| EffectRuntime->GetAvailableManualScripts(*Card).Num() == 0) continue;
		const int32 Benefit = EffectRuntime->EstimateActivation(*Card, EDEffectTrigger::Manual);
		if (Benefit >= MinimumBenefit)
		{
			FAiAction Action;
			Action.Uid = Card->Uid;
			Action.Kind = EAiActionKind::MonsterEffect;
			Action.Score = UseEffects + FMath::Min(Benefit, 300) / 2 + (Benefit >= LethalBonus ? LethalBonus : 0);
			Out.Add(Action);
		}
	}

	for (const FDuelCard* Gate : { &SideRef(Side).Field, &SideRef(Opp).Field })
	{
		const int32 Benefit = Gate->IsValid() && CanUseFusionGate(*Gate, Side) ? AiFusionBenefit(Side, TEXT("Fusion Gate")) : 0;
		if (Benefit >= MinimumBenefit)
		{
			FAiAction Action;
			Action.Uid = Gate->Uid;
			Action.Kind = EAiActionKind::FieldFusion;
			Action.Score = BigSummons + Benefit;
			Out.Add(Action);
		}
	}
	const int32 ContactBenefit = AiFusionBenefit(Side, TEXT("Contact Fusion"));
	if (ContactBenefit >= MinimumBenefit)
	{
		const FDuelCard* Material = SideRef(Side).Monsters.FindByPredicate([this, Side](const FDuelCard& C)
		{
			return C.IsValid() && CanContactFuseWith(C, Side);
		});
		if (Material)
		{
			FAiAction Action;
			Action.Uid = Material->Uid;
			Action.Kind = EAiActionKind::ContactFusion;
			Action.Score = BigSummons + ContactBenefit;
			Out.Add(Action);
		}
	}

	for (const FDuelCard& Trap : SideRef(Side).Spells)
	{
		if (!Trap.IsValid() || !Trap.IsTrap() || !CanActivateSetCardInWindow(Trap, GetCurrentTimingWindow())) continue;
		FAiAction Action;
		Action.Uid = Trap.Uid;
		Action.Kind = EAiActionKind::SetTrap;
		int32 Benefit = 0;
		if (IsName(Trap, TEXT("Call of the Haunted")))
		{
			int32 Best = 0;
			for (const FDuelCard& Dead : SideRef(Side).Graveyard)
			{
				if (Dead.IsMonster() && CanBeSpecialSummonedByEffect(Dead)) Best = FMath::Max(Best, Dead.Data.Atk);
			}
			Benefit = Best >= 1400 || CountMonsters(Side) == 0 ? 40 + Best / 14 - 60 : 0;
		}
		else if (IsName(Trap, TEXT("Backfire")))
		{
			Benefit = 60;
		}
		else if (Trap.Data.Name.Contains(TEXT("Spiritual ")))
		{
			const TCHAR* Attribute = IsName(Trap, TEXT("Spiritual Fire Art - Kurenai")) ? TEXT("FIRE")
				: (IsName(Trap, TEXT("Spiritual Water Art - Aoi")) ? TEXT("WATER") : TEXT("WIND"));
			const FDuelCard* Fuel = ChooseMonster(Side, [Attribute](const FDuelCard& C) { return C.HasAttribute(Attribute); },
				FCString::Strcmp(Attribute, TEXT("FIRE")) == 0);
			if (!Fuel) continue;
			const int32 Cost = AiFieldValue(*Fuel, Side);
			if (FCString::Strcmp(Attribute, TEXT("FIRE")) == 0)
			{
				Benefit = Fuel->Data.Atk >= SideRef(Opp).LP ? LethalBonus
					: Scaled(Fuel->Data.Atk / 8, 0.3f + Profile.Weight(TEXT("burn"), 0.1f)) - Cost;
			}
			else if (FCString::Strcmp(Attribute, TEXT("WATER")) == 0)
			{
				Benefit = SideRef(Opp).Hand.Num() > 0 ? 130 - Cost : 0;
			}
			else
			{
				Benefit = AiBestAtk(Opp, false) > AiBestAtk(Side, false) ? 60 + AiBestAtk(Opp, false) / 14 - Cost : 0;
			}
		}
		else if (EffectRuntime && EffectRuntime->HasScript(Trap.Data.Id) && !EffectRuntime->IsBattleTrick(Trap))
		{
			Benefit = EffectRuntime->EstimateActivation(Trap, EDEffectTrigger::OnActivate);
		}
		if (Benefit >= MinimumBenefit)
		{
			Action.Score = UseEffects + FMath::Min(Benefit, 300) / 2 + (Benefit >= LethalBonus ? LethalBonus : 0);
			Out.Add(Action);
		}
	}
}

// ---------------------------------------------------------------------------
// Battle Phase
// ---------------------------------------------------------------------------

int32 FDuelEngine::AiScoreAttack(const FDuelCard& Attacker, const FDuelCard* Target) const
{
	const EDuelOwner Side = Attacker.Controller;
	const EDuelOwner Opp = Other(Side);
	const FDuelAiProfile& Profile = AiProfile(Side);
	const int32 Atk = GetBattleAtk(Attacker, Target);
	const int32 EnemyLp = SideRef(Opp).LP;
	const float Press = Profile.Weight(TEXT("attack"), 0.8f);

	int32 Score = 0;
	int32 Damage = 0;
	if (!Target)
	{
		Damage = Atk;
		Score = Scaled(20 + Atk / 10, Profile.Weight(TEXT("direct_attack"), 0.8f));
		if (Atk <= 0) return 0;
	}
	else
	{
		const int32 Worth = AiFieldValue(*Target, Side);
		const bool bSurvives = EffectRuntime && Target->bFaceUp
			&& EffectRuntime->ShouldPreventDestruction(*Target, true, TEXT("battle"));
		if (!Target->bFaceUp)
		{
			if (IsName(Attacker, TEXT("Sasuke Samurai")))
			{
				Score = Worth;
			}
			else
			{
				// It may be a wall or a flip effect, but leaving it alone loses more duels than
				// finding out (duel_runner arena). Only beginners are afraid of it.
				const int32 Needed = Profile.Difficulty <= 1 ? FearSetAtk : !Profile.bRespectFaceDown ? 1
					: Profile.AttackIntoSetAtk - Scaled(600, FMath::Max(0.f, Profile.Aggression - 0.5f));
				if (Atk < Needed) return 0;
				Score = 45 + (Atk - UnknownDef) / 20;
			}
			Score = Scaled(Score, Press);
		}
		else if (Target->Position == EDuelPosition::Attack)
		{
			const int32 Guard = GetAtk(*Target);
			if (Atk > Guard)
			{
				Damage = Atk - Guard;
				Score = Scaled((bSurvives ? 0 : Worth) + Damage / 10, Press);
			}
			else if (Atk == Guard && Atk > 0 && !bSurvives)
			{
				const int32 Trade = Worth - AiFieldValue(Attacker, Side);
				const bool bSafe = IsName(Attacker, TEXT("Kaiser Glider"))
					|| (EffectRuntime && EffectRuntime->ShouldPreventDestruction(Attacker, true, TEXT("battle")));
				if (IsName(*Target, TEXT("Kaiser Glider")) && !bSafe) return 0;
				Score = bSafe ? Scaled(Worth, Press) : Scaled(Trade + Scaled(30, Profile.Aggression - 0.5f), Press);
			}
			else
			{
				int32 Trick = 0;
				return Scaled(AiBestBattleTrick(Side, Attacker, Target, Trick) / 2, Press);
			}
		}
		else
		{
			const int32 Guard = GetDef(*Target);
			if (Atk <= Guard)
			{
				int32 Trick = 0;
				return Scaled(AiBestBattleTrick(Side, Attacker, Target, Trick) / 2, Press);
			}
			const bool bPiercing = IsName(Attacker, TEXT("Spear Dragon"))
				|| (EffectRuntime && EffectRuntime->HasPiercing(Attacker.Uid));
			Damage = bPiercing ? Atk - Guard : 0;
			Score = Scaled((bSurvives ? 0 : Worth) + Damage / 10, Press);
		}
	}
	if (Damage >= EnemyLp && Profile.bDirectAttackWhenLethal)
	{
		return LethalBonus;
	}
	// Send the weakest monster that does the job and keep the big ones free.
	return Score > 0 ? FMath::Max(1, Score - Atk / 200) : 0;
}

FDuelEngine::FAiAttackPlan FDuelEngine::AiPlanAttacks(const TSet<int32>& Refused) const
{
	const EDuelOwner Side = ActiveSide;
	const EDuelOwner Opp = Other(Side);
	const int32 EnemyLp = SideRef(Opp).LP;
	TArray<const FDuelCard*> Attackers;
	TArray<const FDuelCard*> Targets;
	for (const FDuelCard& Card : SideRef(Side).Monsters) if (Card.IsValid() && !Refused.Contains(Card.Uid) && CanAttack(Card)) Attackers.Add(&Card);
	for (const FDuelCard& Card : SideRef(Opp).Monsters) if (Card.IsValid()) Targets.Add(&Card);
	FAiAttackPlan Plan;
	if (Attackers.Num() == 0) return Plan;

	// What each attack is worth, deals and clears; the last column is the direct attack.
	struct FMove { int32 Score = 0; int32 Damage = 0; bool bLegal = false; bool bClears = false; };
	constexpr int32 Zones = 5;
	FMove Moves[Zones][Zones + 1];
	bool bAlwaysDirect[Zones] = {};
	const int32 Direct = Targets.Num();
	for (int32 A = 0; A < Attackers.Num(); ++A)
	{
		const FDuelCard& Attacker = *Attackers[A];
		bAlwaysDirect[A] = (IsName(Attacker, TEXT("Amphibious Bugroth MK-3")) && HasUmi(Side))
			|| (EffectRuntime && EffectRuntime->CanAttackDirectly(Attacker));
		// A monster that must attack goes even when nothing about it is good.
		const int32 Floor = EffectRuntime && EffectRuntime->MustAttack(Attacker) ? 1 : 8;
		for (int32 T = 0; T <= Targets.Num(); ++T)
		{
			const FDuelCard* Target = T < Direct ? Targets[T] : nullptr;
			FMove& Move = Moves[A][T];
			if ((Target && !CanBeAttackTarget(Attacker, *Target))
				|| (EffectRuntime && !EffectRuntime->CanDeclareAttack(Attacker, Target == nullptr))) continue;
			Move.Score = AiScoreAttack(Attacker, Target);
			Move.bLegal = Move.Score >= Floor;
			const int32 Atk = GetBattleAtk(Attacker, Target);
			if (!Target) Move.Damage = Atk;
			else if (Target->bFaceUp)
			{
				const bool bAttackPosition = Target->Position == EDuelPosition::Attack;
				const int32 Guard = bAttackPosition ? GetAtk(*Target) : GetDef(*Target);
				const bool bPiercing = IsName(Attacker, TEXT("Spear Dragon")) || (EffectRuntime && EffectRuntime->HasPiercing(Attacker.Uid));
				if (Atk > Guard && (bAttackPosition || bPiercing)) Move.Damage = Atk - Guard;
				Move.bClears = (Atk > Guard || (Atk == Guard && Atk > 0 && bAttackPosition))
					&& !(EffectRuntime && EffectRuntime->ShouldPreventDestruction(*Target, true, TEXT("battle")));
			}
			else
			{
				// A guess: good enough to plan with, never enough to count on for the win.
				Move.bClears = Atk > UnknownDef;
			}
			// A single attack that wins is worth its damage here; the plan as a whole decides about winning.
			if (Move.Score >= LethalBonus) Move.Score = 100 + Move.Damage / 10;
		}
	}

	struct FResult { int32 Value = 0; int32 Damage = 0; int32 Attacker = INDEX_NONE; int32 Target = INDEX_NONE; bool bKnown = false; };
	FResult Memo[1 << Zones][1 << Zones];
	// bSure only trusts what is face-up: it looks for the most damage instead of the best trades.
	TFunction<FResult(int32, int32, bool)> Solve = [&](int32 Left, int32 Standing, bool bSure) -> FResult
	{
		FResult& Best = Memo[Left][Standing];
		if (Best.bKnown) return Best;
		FResult Found;
		Found.bKnown = true;
		for (int32 A = 0; A < Attackers.Num(); ++A)
		{
			if (!(Left & (1 << A))) continue;
			for (int32 T = 0; T <= Direct; ++T)
			{
				const FMove& Move = Moves[A][T];
				if (T < Direct ? !(Standing & (1 << T)) : (Standing != 0 && !bAlwaysDirect[A])) continue;
				if (!Move.bLegal && !(bSure && Move.Damage > 0) && !(bSure && Move.bClears)) continue;
				const bool bClears = T < Direct && Move.bClears && !(bSure && !Targets[T]->bFaceUp);
				const FResult Rest = Solve(Left & ~(1 << A), bClears ? Standing & ~(1 << T) : Standing, bSure);
				const int32 Damage = Move.Damage + Rest.Damage;
				const int32 Value = bSure ? Damage : Move.Score + Rest.Value;
				// Equal plans start with the attack that is worth most by itself.
				if (Value > Found.Value || (Value == Found.Value && Found.Attacker != INDEX_NONE
					&& Move.Score > Moves[Found.Attacker][Found.Target].Score))
				{
					Found.Value = Value;
					Found.Damage = Damage;
					Found.Attacker = A;
					Found.Target = T;
				}
			}
		}
		Best = Found;
		return Found;
	};
	const int32 AllAttackers = (1 << Attackers.Num()) - 1;
	const int32 AllTargets = (1 << Targets.Num()) - 1;
	FResult Chosen = Solve(AllAttackers, AllTargets, true);
	const bool bWins = Chosen.Damage >= EnemyLp && AiProfile(Side).bDirectAttackWhenLethal;
	if (!bWins)
	{
		for (FResult (&Row)[1 << Zones] : Memo) for (FResult& Entry : Row) Entry = FResult();
		Chosen = Solve(AllAttackers, AllTargets, false);
	}
	if (Chosen.Attacker == INDEX_NONE) return Plan;
	Plan.AttackerUid = Attackers[Chosen.Attacker]->Uid;
	Plan.TargetUid = Chosen.Target < Direct ? Targets[Chosen.Target]->Uid : 0;
	Plan.Damage = Chosen.Damage;
	Plan.Score = bWins ? LethalBonus : Chosen.Value;
	return Plan;
}

bool FDuelEngine::AiWantsBattlePhase() const
{
	if (bWinnerSet || !IsBattlePhaseAllowed())
	{
		return false;
	}
	return SideRef(ActiveSide).Monsters.ContainsByPredicate([this](const FDuelCard& C)
	{
		return C.IsValid() && C.bFaceUp && !C.bCannotAttack
			&& (C.Position == EDuelPosition::Attack || (EffectRuntime && EffectRuntime->CanAttackInDefense(C.Uid)));
	});
}

void FDuelEngine::AiPlayBattlePhase()
{
	const EDuelOwner Side = ActiveSide;
	const EDuelOwner Opp = Other(Side);
	TSet<int32> Refused;

	for (int32 Pass = 0; Pass < 16; ++Pass)
	{
		if (bWinnerSet || Phase != EDuelPhase::Battle)
		{
			return;
		}
		int32 BestScore = 0;
		int32 BestAttacker = 0;
		int32 BestTarget = 0;
		for (const FDuelCard& Attacker : SideRef(Side).Monsters)
		{
			if (!Attacker.IsValid() || Refused.Contains(Attacker.Uid) || !CanAttack(Attacker)) continue;
			// A monster that must attack goes even when nothing about it is good.
			const int32 Floor = EffectRuntime && EffectRuntime->MustAttack(Attacker) ? 1 : 8;
			const bool bDirect = CountMonsters(Opp) == 0
				|| (IsName(Attacker, TEXT("Amphibious Bugroth MK-3")) && HasUmi(Side))
				|| (EffectRuntime && EffectRuntime->CanAttackDirectly(Attacker));
			auto Consider = [&](const FDuelCard* Target)
			{
				if (EffectRuntime && !EffectRuntime->CanDeclareAttack(Attacker, Target == nullptr)) return;
				const int32 Score = AiScoreAttack(Attacker, Target);
				if (Score >= Floor && Score > BestScore)
				{
					BestScore = Score;
					BestAttacker = Attacker.Uid;
					BestTarget = Target ? Target->Uid : 0;
				}
			};
			if (bDirect) Consider(nullptr);
			for (const FDuelCard& Defender : SideRef(Opp).Monsters)
			{
				if (Defender.IsValid() && CanBeAttackTarget(Attacker, Defender)) Consider(&Defender);
			}
		}
		if (AiProfile(Side).bPlanBattles)
		{
			const FAiAttackPlan Plan = AiPlanAttacks(Refused);
			BestAttacker = Plan.AttackerUid;
			BestTarget = Plan.TargetUid;
		}
		if (BestAttacker == 0)
		{
			return;
		}
		FString Error;
		if (!ExecuteAttack(Side, BestAttacker, BestTarget, Error))
		{
			Refused.Add(BestAttacker);
		}
		if (HasPendingChoiceFor(EDuelOwner::Player) || DeferredContinuations.Num() > 0)
		{
			// The attack is waiting for the player's response; the rest of the
			// Battle Phase resumes from RunOpponentTurn.
			return;
		}
	}
}

// ---------------------------------------------------------------------------
// Answering the other side
// ---------------------------------------------------------------------------

bool FDuelEngine::AiWantsToCounter(EDuelOwner Side, const FDuelCard* Activated) const
{
	if (!Activated)
	{
		return true;
	}
	const FDuelAiProfile& Profile = AiProfile(Side);
	if (Profile.Difficulty <= 1 || SideRef(Side).LP <= Profile.HoldTrapLp)
	{
		return true;
	}
	return AiCardValue(*Activated) >= 85;
}

void FDuelEngine::AiRespondWithSetCard(EDuelTimingWindow Window)
{
	if (bWinnerSet || !EffectRuntime || ActiveSide == EDuelOwner::Opponent)
	{
		return;
	}
	const FDuelAiProfile& Profile = AiProfile(EDuelOwner::Opponent);
	const bool bDesperate = SideRef(EDuelOwner::Opponent).LP <= Profile.HoldTrapLp;
	int32 BestUid = 0;
	int32 BestBenefit = bDesperate ? MinimumBenefit : 45;
	for (const FDuelCard& Card : SideRef(EDuelOwner::Opponent).Spells)
	{
		// Cards that only change ATK or DEF wait for the Damage Step.
		if (!Card.IsValid() || !Card.IsTrap() || !EffectRuntime->HasScript(Card.Data.Id) || EffectRuntime->IsBattleTrick(Card)
			|| !CanActivateSetCardInWindow(Card, Window))
		{
			continue;
		}
		const int32 Benefit = EffectRuntime->EstimateActivation(Card, EDEffectTrigger::OnActivate);
		if (Benefit >= BestBenefit)
		{
			BestBenefit = Benefit;
			BestUid = Card.Uid;
		}
	}
	if (FDuelCard* Trap = BestUid != 0 ? FindSpellTrap(BestUid) : nullptr)
	{
		ActivateTrapInternal(*Trap, EDuelOwner::Opponent, true);
	}
}

void FDuelEngine::AiAnswerAttackResult()
{
	// Quick-Plays that need the damage of this very attack: Set ones on either turn, held ones on its own.
	const EDuelOwner Side = EDuelOwner::Opponent;
	const FDuelSide& State = SideRef(Side);
	auto Usable = [this](const FDuelCard& Card)
	{
		return Card.IsValid() && (IsName(Card, TEXT("Sebek's Blessing")) || IsName(Card, TEXT("Inferno Tempest")))
			&& !EffectRuntime->IsCardActivationLocked(Card) && EffectRuntime->CanActivateScriptNow(Card, false)
			&& EffectRuntime->EstimateActivation(Card, EDEffectTrigger::OnActivate) >= MinimumBenefit;
	};
	for (const FDuelCard& Card : State.Spells)
	{
		if (Card.bFaceUp || IsSetTooRecently(Card) || !Usable(Card)) continue;
		FString Ignored;
		ActivateSetSpellInternal(Card.Uid, Ignored);
		return;
	}
	if (ActiveSide != Side || EmptySpellZone(Side) == INDEX_NONE || !CanAffordHandPlay(Side)) return;
	for (const FDuelCard& Card : State.Hand)
	{
		if (!Usable(Card)) continue;
		if (FDuelCard* Live = FindCard(Card.Uid)) AiActivateSpellCard(*Live);
		return;
	}
}

void FDuelEngine::AiDiscardToLimit()
{
	const EDuelOwner Side = ActiveSide;
	FDuelSide& State = SideRef(Side);
	while (!bWinnerSet && State.Hand.Num() > GetHandLimit(Side))
	{
		const TArray<int32> Lowest = LowestValueHandUids(Side, 1);
		FDuelCard Card;
		if (Lowest.Num() == 0 || !RemoveFromZone(Card, Lowest[0]))
		{
			return;
		}
		EmitVisual(EDuelVisualEventType::Discard, Side, &Card, 0, TEXT("HAND LIMIT"));
		{
			TGuardValue<bool> Cost(bDiscardIsCost, true);
			MoveToGrave(Card, TEXT("discard"), false);
		}
		Log(FString::Printf(TEXT("%s %s to the 6-card hand limit."), *SideDoes(Side, TEXT("discard")), *CardName(Card)), TEXT("phase"));
	}
}
