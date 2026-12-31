// Duel Academy Island - what a data-driven effect is worth, and which cards it
// should take.
//
// The same ranking is used three times: as the AI's answer when an effect asks
// it to pick cards, as the preselected answer in the player's prompt, and to
// estimate an activation before the AI commits to it.  The scale is the one in
// DADuelEngineAI.cpp: an average card is 100.

#include "DAEffectRuntime.h"

#include "DAEffectScriptJson.h"
#include "DuelAcademyIsland.h"

using namespace DAEffectJson;

namespace DAEffectValue
{
	constexpr int32 Win = 5000;

	/** Operations that hurt whoever controls the card they are applied to. */
	bool IsHarmful(const FString& Op)
	{
		return Op == TEXT("destroy") || Op == TEXT("banish") || Op == TEXT("send_to_graveyard")
			|| Op == TEXT("send_to_grave") || Op == TEXT("return_to_hand") || Op == TEXT("return_to_deck")
			|| Op == TEXT("return_to_extra") || Op == TEXT("discard") || Op == TEXT("discard_random")
			|| Op == TEXT("tribute") || Op == TEXT("take_control") || Op == TEXT("control")
			|| Op == TEXT("attack_lock") || Op == TEXT("must_attack") || Op == TEXT("change_position")
			|| Op == TEXT("battle_position_lock") || Op == TEXT("negate") || Op == TEXT("negate_activation");
	}

	int32 SummonValue(const FDuelCard& Card)
	{
		return 40 + FMath::Max(Card.Data.Atk, Card.Data.Def / 2) / 14;
	}
}

using namespace DAEffectValue;

bool FDAEffectRuntime::IsOnField(const FDuelCard& Card) const
{
	return Engine && (Engine->FindMonster(Card.Uid) != nullptr || Engine->FindSpellTrap(Card.Uid) != nullptr);
}

bool FDAEffectRuntime::IsHarmfulStep(const TSharedPtr<FJsonObject>& Step, const FDuelCard& Source) const
{
	const FString Op = ReadString(Step, TEXT("op"));
	if (Op == TEXT("modify_atk") || Op == TEXT("modify_def"))
	{
		return ReadInt(Step, TEXT("amount"), 0) < 0;
	}
	if (Op == TEXT("toss_coin") || Op == TEXT("roll_die"))
	{
		const TArray<TSharedPtr<FJsonValue>>* Success = nullptr;
		if (Step->TryGetArrayField(TEXT("success_operations"), Success) && Success && Success->Num() > 0)
		{
			return IsHarmfulStep((*Success)[0]->AsObject(), Source);
		}
		return false;
	}
	if (Op == TEXT("equip"))
	{
		// An Equip Spell that weakens or locks its bearer belongs on an enemy.
		const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(Source.Data.Id);
		if (Scripts)
		{
			for (const FDEffectScript& Script : *Scripts)
			{
				if (Script.Trigger != EDEffectTrigger::EquipContinuous && Script.Trigger != EDEffectTrigger::Continuous) continue;
				for (const TSharedPtr<FJsonObject>& Operation : Script.Operations)
				{
					const FString EquipOp = ReadString(Operation, TEXT("op"));
					if (EquipOp == TEXT("attack_lock") || EquipOp == TEXT("battle_position_lock")) return true;
					if (EquipOp == TEXT("modify_atk") && ReadInt(Operation, TEXT("amount"), 0) != 0)
					{
						return ReadInt(Operation, TEXT("amount"), 0) < 0;
					}
				}
			}
		}
		return false;
	}
	return IsHarmful(Op);
}

TSharedPtr<FJsonObject> FDAEffectRuntime::FindTargetStep(const FDEffectScript& Script) const
{
	for (const TSharedPtr<FJsonObject>& Operation : Script.Operations)
	{
		if (ReadString(Operation, TEXT("target")) == TEXT("$target")) return Operation;
		const FString Op = ReadString(Operation, TEXT("op"));
		if (Op == TEXT("toss_coin") || Op == TEXT("roll_die")) return Operation;
	}
	for (const TSharedPtr<FJsonObject>& Cost : Script.Costs)
	{
		if (ReadString(Cost, TEXT("target")) == TEXT("$target")) return Cost;
	}
	return Script.Operations.Num() > 0 ? Script.Operations[0] : TSharedPtr<FJsonObject>();
}

EDuelOwner FDAEffectRuntime::SummonReceiver(const TSharedPtr<FJsonObject>& Step, const FDuelCard& Card, EDuelOwner Side) const
{
	// Whoever owns the card gets the monster, unless the effect says who does.
	const FString To = ReadString(Step, TEXT("to"));
	if (To == TEXT("self")) return Side;
	return To == TEXT("opponent") ? Other(Side) : Card.Owner;
}

int32 FDAEffectRuntime::ScorePick(const FDuelCard& Card, const TSharedPtr<FJsonObject>& Step,
	const FDuelCard& Source, EDuelOwner Chooser) const
{
	const FString Op = ReadString(Step, TEXT("op"));
	if (Op == TEXT("special_summon") || Op == TEXT("summon"))
	{
		return SummonReceiver(Step, Card, Source.Controller) == Chooser ? SummonValue(Card) : -SummonValue(Card);
	}
	if (IsOnField(Card))
	{
		int32 Value = Engine->AiFieldValue(Card, Chooser);
		if (Op == TEXT("equip") || Op == TEXT("modify_atk") || Op == TEXT("extra_attack")
			|| Op == TEXT("attack_directly") || Op == TEXT("piercing"))
		{
			// Attack Position monsters make use of a boost right away.
			if (Card.Position == EDuelPosition::Attack) Value += 40;
		}
		if ((Op == TEXT("modify_atk") || Op == TEXT("modify_def"))
			&& (Card.Uid == Engine->BattleAttackerUid || Card.Uid == Engine->BattleTargetUid))
		{
			// In the Damage Step only the two monsters fighting matter.
			Value += Win;
		}
		return (Card.Controller == Chooser) != IsHarmfulStep(Step, Source) ? Value : -Value;
	}
	const int32 Value = Engine->AiCardValue(Card);
	const bool bOwn = Card.Controller == Chooser;
	const FDuelSide& Side = Engine->GetSide(Card.Controller);
	const int32 Uid = Card.Uid;
	const bool bInHand = Side.Hand.ContainsByPredicate([Uid](const FDuelCard& C) { return C.Uid == Uid; });
	if (Op == TEXT("search") || (!bInHand && (Op == TEXT("return_to_hand") || Op == TEXT("return_to_deck"))))
	{
		return bOwn ? Value : -Value;
	}
	// Discards, banished Graveyard cards and similar losses.
	return bOwn ? -Value : Value;
}

void FDAEffectRuntime::RankPicks(TArray<int32>& Uids, const TSharedPtr<FJsonObject>& Step,
	const FDuelCard& Source, EDuelOwner Chooser) const
{
	if (!Engine || !Step.IsValid() || Uids.Num() < 2)
	{
		return;
	}
	struct FScored { int32 Uid; int32 Score; int32 Order; };
	TArray<FScored> Scored;
	for (int32 I = 0; I < Uids.Num(); ++I)
	{
		const FDuelCard* Card = Engine->FindCard(Uids[I]);
		Scored.Add({ Uids[I], Card ? ScorePick(*Card, Step, Source, Chooser) : TNumericLimits<int32>::Lowest(), I });
	}
	Scored.Sort([](const FScored& A, const FScored& B)
	{
		return A.Score != B.Score ? A.Score > B.Score : A.Order < B.Order;
	});
	for (int32 I = 0; I < Uids.Num(); ++I)
	{
		Uids[I] = Scored[I].Uid;
	}
}

FDEffectEvent FDAEffectRuntime::MakeOwnEvent(const FDuelCard& Card, EDEffectTrigger Trigger) const
{
	FDEffectEvent Event;
	Event.Trigger = Trigger;
	Event.SourceCard = Card;
	Event.EventCard = Card;
	Event.SourceController = Card.Controller;
	Event.EventController = Card.Controller;
	return Event;
}

bool FDAEffectRuntime::CanStartScript(const FDEffectScript& Script, const FDuelCard& Card,
	const FDEffectEvent& Event) const
{
	if (!Engine || IsOncePerTurnBlocked(Script, Card) || !EvaluateCondition(Script.Condition, Card, Card, Event))
	{
		return false;
	}
	FDEffectContext Context;
	Context.Script = Script;
	Context.SourceCard = Card;
	Context.Event = Event;
	Context.Chooser = Card.Controller;
	if (Script.Target.IsValid())
	{
		TArray<int32> Resolved;
		TArray<int32> Candidates;
		bool bNeedsPrompt = false;
		int32 Min = 0;
		int32 Max = 0;
		FString Prompt;
		if (!ResolveScriptTarget(Script, Card, Event, Resolved, Candidates, bNeedsPrompt, Context.Chooser, Min, Max, Prompt)
			|| (Resolved.Num() == 0 && Candidates.Num() == 0))
		{
			return false;
		}
		if (Resolved.Num() > 0)
		{
			Context.TargetUids = Resolved;
		}
		else if (Candidates.Num() == 1)
		{
			Context.TargetUids = Candidates;
		}
	}
	for (const TSharedPtr<FJsonObject>& Cost : Script.Costs)
	{
		FString Error;
		if (!CanPayCost(Cost, Context, Error))
		{
			return false;
		}
	}
	return true;
}

bool FDAEffectRuntime::CanInherentSummon(const FDuelCard& Card) const
{
	const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(Card.Data.Id);
	if (!Engine || !Scripts || IsSummonLocked(Card.Controller, true))
	{
		return false;
	}
	const FDEffectEvent Event = MakeOwnEvent(Card, EDEffectTrigger::InherentSummon);
	for (const FDEffectScript& Script : *Scripts)
	{
		if (Script.Trigger == EDEffectTrigger::InherentSummon && IsSourceAvailable(Script, Card, Event)
			&& CanStartScript(Script, Card, Event))
		{
			return true;
		}
	}
	return false;
}

int32 FDAEffectRuntime::EstimateStepCost(const TSharedPtr<FJsonObject>& Cost, const FDEffectContext& Context) const
{
	const FString Op = ReadString(Cost, TEXT("op"));
	const EDuelOwner Side = Context.SourceCard.Controller;
	const int32 Lp = Engine->GetSide(Side).LP;
	if (Op == TEXT("pay_lp"))
	{
		const int32 Amount = ReadInt(Cost, TEXT("amount"), 0);
		if (Amount >= Lp) return Win;
		return Lp - Amount < 2000 ? Amount / 10 : Amount / 25;
	}
	if (Op == TEXT("remove_counter") || Op == TEXT("reveal") || Op == TEXT("shuffle") || Op == TEXT("change_position")) return 5;
	if (Op == TEXT("skip_draw")) return 90;
	if (Op == TEXT("destroy_self")) return Engine->AiFieldValue(Context.SourceCard, Side);

	TArray<int32> Uids;
	ResolveCostTargets(Cost, Context, Uids);
	if (Uids.Num() == 0)
	{
		return Op == TEXT("discard") || Op == TEXT("discard_random") ? 70 * FMath::Max(1, ReadInt(Cost, TEXT("count"), 1)) : 0;
	}
	int32 Total = 0;
	for (int32 Uid : Uids)
	{
		const FDuelCard* Card = Engine->FindCard(Uid);
		if (!Card) continue;
		if (IsOnField(*Card)) Total += Engine->AiFieldValue(*Card, Side);
		else if (ZoneStringOf(*Card).Contains(TEXT("hand"))) Total += Engine->AiCardValue(*Card) * 3 / 4;
		else Total += 8;
	}
	return Total;
}

int32 FDAEffectRuntime::EstimateOperation(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context) const
{
	const FString Op = ReadString(Operation, TEXT("op"));
	const EDuelOwner Side = Context.SourceCard.Controller;
	const EDuelOwner Opp = Other(Side);
	const FDuelSide& Own = Engine->GetSide(Side);
	const FDuelSide& Enemy = Engine->GetSide(Opp);
	const FDuelAiProfile& Profile = Engine->AiProfile(Side);
	const FString Player = ReadString(Operation, TEXT("player"), ReadString(Operation, TEXT("to"), TEXT("self")));
	const bool bSelf = Player != TEXT("opponent");
	const bool bEnemy = Player == TEXT("opponent") || Player == TEXT("both");
	const bool bBattleAhead = Engine->IsBattlePhaseAllowed()
		&& (Engine->ActiveSide != Side || Engine->Phase == EDuelPhase::Main1 || Engine->Phase == EDuelPhase::Battle);

	TArray<int32> Uids;
	ResolveOperationTargets(Operation, Context, Context.SourceCard, Context.Event, Uids);

	bool bSpecial = false;
	const int32 Special = EstimateSpecialOperation(Op, Operation, Context, bSpecial);
	if (bSpecial) return Special;
	if (Op == TEXT("draw") && ReadString(Operation, TEXT("mode")) == TEXT("until"))
	{
		return bSelf ? 100 * FMath::Max(0, ReadInt(Operation, TEXT("count"), 0) - Own.Hand.Num()) : 0;
	}
	if (Op == TEXT("draw"))
	{
		const int32 Count = FMath::Max(1, ReadInt(Operation, TEXT("count"), 1));
		int32 Value = 0;
		if (bSelf) Value += Own.Deck.Num() > Count + 2 ? Count * 100 : -Win;
		if (bEnemy) Value += Enemy.Deck.Num() < Count ? Win : -Count * 90;
		return Value;
	}
	if (Op == TEXT("mill"))
	{
		const int32 Count = FMath::Max(1, ReadInt(Operation, TEXT("count"), 1));
		return (bEnemy ? Count * 12 : 0) - (bSelf ? Count * 12 : 0);
	}
	if (Op == TEXT("damage") || Op == TEXT("inflict_damage") || Op == TEXT("heal") || Op == TEXT("gain_lp"))
	{
		const FString Mode = ReadString(Operation, TEXT("mode"));
		const int32 Amount = Mode.IsEmpty() || Mode == TEXT("flat")
			? ReadInt(Operation, TEXT("amount"), 0) : ComputeDynamicAmount(Operation, Context, Context.SourceCard);
		int32 Value = 0;
		if (Op == TEXT("heal") || Op == TEXT("gain_lp"))
		{
			const float Need = 0.4f + Profile.Weight(TEXT("heal"), 0.2f) + (Own.LP < 3000 ? 0.6f : 0.f);
			if (bSelf) Value += FMath::RoundToInt(Amount / 25 * Need);
			if (bEnemy) Value -= Amount / 25;
			return Value;
		}
		if (bEnemy) Value += Amount >= Enemy.LP ? Win : FMath::RoundToInt(Amount / 12 * (0.4f + Profile.Weight(TEXT("burn"), 0.1f)));
		if (bSelf) Value -= Amount >= Own.LP ? 2 * Win : Amount / 15;
		return Value;
	}
	if (Op == TEXT("discard") && Uids.Num() == 0)
	{
		const int32 Count = FMath::Max(1, ReadInt(Operation, TEXT("count"), 1));
		int32 Value = 0;
		if (bEnemy) Value += 75 * FMath::Min(Count, Enemy.Hand.Num());
		if (bSelf) Value -= FMath::Min(Count, Own.Hand.Num()) * Engine->AiLowestHandValue(Side, Context.SourceCard.Uid) * 3 / 4;
		return Value;
	}
	if (Op == TEXT("skip_draw")) return bSelf ? -70 : 70;
	if (Op == TEXT("skip_phase"))
	{
		if (!bSelf) return Engine->CountMonsters(Opp) > 0 ? 75 : 15;
		return bBattleAhead && Engine->CountMonsters(Side) > 0 ? -45 : -5;
	}
	if (Op == TEXT("choose"))
	{
		int32 Best = 0;
		const TArray<TSharedPtr<FJsonValue>>* Options = nullptr;
		if (!Operation->TryGetArrayField(TEXT("options"), Options) || !Options) return 0;
		for (const TSharedPtr<FJsonValue>& Value : *Options)
		{
			const TSharedPtr<FJsonObject> Option = Value.IsValid() ? Value->AsObject() : nullptr;
			if (!Option.IsValid()) continue;
			const TSharedPtr<FJsonObject>* Condition = nullptr;
			if (Option->TryGetObjectField(TEXT("condition"), Condition) && Condition
				&& !EvaluateCondition(*Condition, Context.SourceCard, Context.SourceCard, Context.Event)) continue;
			int32 Value2 = 0;
			const TArray<TSharedPtr<FJsonValue>>* Steps = nullptr;
			if (Option->TryGetArrayField(TEXT("operations"), Steps) && Steps)
			{
				for (const TSharedPtr<FJsonValue>& Step : *Steps)
				{
					if (Step.IsValid() && Step->AsObject().IsValid()) Value2 += EstimateOperation(Step->AsObject(), Context);
				}
			}
			Best = FMath::Max(Best, Value2);
		}
		return Best;
	}
	if (Op == TEXT("win_duel")) return Win;
	if (Op == TEXT("win_countdown")) return Own.WinCountdown == 0 ? 95 : -200;
	if (Op == TEXT("excavate_monster")) return Engine->EmptyMonsterZone(Side) != INDEX_NONE ? 90 : -60;
	if (Op == TEXT("offer_cards")) return 80;
	if (Op == TEXT("swap_deck_and_graveyard")) return Own.Deck.Num() < 6 && Own.Graveyard.Num() > Own.Deck.Num() ? 90 : -90;
	if (Op == TEXT("reset_duelists"))
	{
		const int32 Mine = Engine->CountMonsters(Side) * 2 + Engine->CountSpells(Side) + Own.Hand.Num();
		const int32 Theirs = Engine->CountMonsters(Opp) * 2 + Engine->CountSpells(Opp) + Enemy.Hand.Num();
		return (Theirs - Mine) * 20;
	}
	if (Op == TEXT("summon_token"))
	{
		const int32 Count = FMath::Max(1, ReadInt(Operation, TEXT("count"), 1));
		return bSelf ? Count * (12 + ReadInt(Operation, TEXT("atk"), 0) / 40) : 45;
	}
	if (Op == TEXT("pay_lp"))
	{
		const FString Mode = ReadString(Operation, TEXT("mode"));
		const int32 Amount = Mode == TEXT("half") ? Own.LP / 2 : (Mode.IsEmpty() ? ReadInt(Operation, TEXT("amount"), 0)
			: ComputeDynamicAmount(Operation, Context, Context.SourceCard));
		return Amount >= Own.LP ? -2 * Win : -Amount / 20;
	}
	if (Op == TEXT("place_face_up")) return Uids.Num() > 0 ? 40 : 0;
	if (Op == TEXT("end_battle_phase")) return Engine->ActiveSide != Side ? 45 : 0;
	if (Op == TEXT("none") || Op == TEXT("declare") || Op == TEXT("set") || Op == TEXT("remove_counter")
		|| Op == TEXT("look_at_deck") || Op == TEXT("modify_level")) return 5;
	if (Op == TEXT("fusion"))
	{
		return Engine->FindFusionOption(Side, ReadString(Operation, TEXT("fusion_type"), TEXT("Polymerization")), nullptr, nullptr) ? 130 : 0;
	}
	if (Op == TEXT("ritual")) return 100;
	if (Op == TEXT("toss_coin") || Op == TEXT("roll_die"))
	{
		int32 Total = 0;
		for (const TCHAR* Branch : { TEXT("success_operations"), TEXT("failure_operations") })
		{
			const TArray<TSharedPtr<FJsonValue>>* Steps = nullptr;
			if (!Operation->TryGetArrayField(Branch, Steps) || !Steps) continue;
			for (const TSharedPtr<FJsonValue>& Step : *Steps)
			{
				if (Step.IsValid() && Step->AsObject().IsValid()) Total += EstimateOperation(Step->AsObject(), Context);
			}
		}
		return Total / 2;
	}
	if (Op == TEXT("attack_lock") && Uids.Num() == 0)
	{
		// Buying a turn is worth it when there is something to be afraid of.
		const int32 Threat = Engine->AiBestAtk(Opp, false) > Engine->AiBestAtk(Side, false) ? 90 : 25;
		int32 Value = 0;
		if (bEnemy && Engine->CountMonsters(Opp) > 0) Value += FMath::RoundToInt(Threat * (0.6f + Profile.Weight(TEXT("stall"), 0.1f)));
		if (bSelf && bBattleAhead && Engine->CountMonsters(Side) > 0) Value -= 50;
		return Value;
	}
	if (Op == TEXT("summon_lock")) return (bEnemy ? 50 : 0) - (bSelf ? 40 : 0);
	if (Op == TEXT("prevent_battle_damage")) return Engine->CountMonsters(Opp) > 0 ? 40 : 0;
	if (Op == TEXT("lock_activation")) return Engine->CountSpells(Opp) > 0 ? 55 : 25;
	if (Op == TEXT("allow_fusion")) return FMath::RoundToInt(60 * Profile.Weight(TEXT("fusion"), 0.3f));
	if (Op == TEXT("shuffle") || Op == TEXT("reveal")) return 0;
	if (Op == TEXT("add_counter") || Op == TEXT("place_counter")) return 20;
	if (Op == TEXT("negate_attack")) return 60;
	if (Op == TEXT("negate") || Op == TEXT("negate_activation")) return 70;

	int32 Total = 0;
	for (int32 Uid : Uids)
	{
		const FDuelCard* Card = Engine->FindCard(Uid);
		if (!Card) continue;
		const bool bOwn = Card->Controller == Side;
		const int32 Sign = bOwn ? -1 : 1;
		const bool bField = IsOnField(*Card);
		const int32 Worth = bField ? (bOwn ? Engine->AiFieldValue(*Card, Side) : Engine->AiRemovalBenefit(Side, *Card)) : 0;
		if (Op == TEXT("destroy") || Op == TEXT("banish") || Op == TEXT("send_to_graveyard") || Op == TEXT("send_to_grave"))
		{
			if (bField) Total += Sign * Worth;
			else if (ZoneStringOf(*Card).Contains(TEXT("hand"))) Total += Sign * 80;
			else if (ZoneStringOf(*Card).Contains(TEXT("graveyard"))) Total += Sign * 12;
			else Total += 12;
		}
		else if (Op == TEXT("discard"))
		{
			Total += bOwn ? -Engine->AiCardValue(*Card) * 3 / 4 : 80;
		}
		else if (Op == TEXT("return_to_hand") || Op == TEXT("return_to_deck") || Op == TEXT("return_to_extra"))
		{
			if (bField) Total += Sign * (Op == TEXT("return_to_hand") ? Worth * 3 / 5 : Worth);
			else if (Op == TEXT("return_to_hand")) Total += bOwn ? Engine->AiCardValue(*Card) : -80;
			else if (ZoneStringOf(*Card).Contains(TEXT("hand"))) Total += Sign * 80;
			else Total += Own.Deck.Num() < 6 && bOwn ? 60 : 8;
		}
		else if (Op == TEXT("search"))
		{
			Total += bOwn ? FMath::Max(60, Engine->AiCardValue(*Card) + 10) : 0;
		}
		else if (Op == TEXT("special_summon") || Op == TEXT("summon") || Op == TEXT("inherent_special_summon"))
		{
			Total += SummonReceiver(Operation, *Card, Side) == Side ? SummonValue(*Card) : -SummonValue(*Card);
		}
		else if (Op == TEXT("destroy_at_end"))
		{
			Total += Sign * Worth / 2;
		}
		else if (Op == TEXT("take_control") || Op == TEXT("control") || Op == TEXT("absorb"))
		{
			Total += bOwn ? 0 : Worth * 3 / 2;
		}
		else if (Op == TEXT("modify_atk") || Op == TEXT("modify_def"))
		{
			const FString Mode = ReadString(Operation, TEXT("mode"));
			int32 Amount = ReadInt(Operation, TEXT("amount"), 0);
			if (Mode == TEXT("set_atk") || Mode == TEXT("set_def"))
			{
				Amount -= Op == TEXT("modify_atk") ? Engine->GetAtk(*Card) : Engine->GetDef(*Card);
			}
			else if (!Mode.IsEmpty() && Mode != TEXT("flat"))
			{
				Amount = ComputeDynamicAmount(Operation, Context, *Card);
			}
			const bool bTemporary = Context.Script.Duration.StartsWith(TEXT("until"));
			if (bTemporary && !bBattleAhead) continue;
			// A boost only matters where there is a fight to win with it.
			int32 Gain = -Sign * Amount / (Op == TEXT("modify_atk") ? 12 : 30);
			if (bTemporary && Engine->CountMonsters(Opp) == 0 && Gain > 0) Gain /= 2;
			Total += Gain;
		}
		else if (Op == TEXT("change_position"))
		{
			const FString Position = ReadString(Operation, TEXT("position"));
			const bool bToDefense = Position.IsEmpty() ? Card->Position == EDuelPosition::Attack : Position != TEXT("attack");
			if (bToDefense) Total += Card->Position == EDuelPosition::Attack ? Sign * 45 : 0;
			else Total += Card->Position == EDuelPosition::Defense && Engine->GetAtk(*Card) < Engine->GetDef(*Card) ? Sign * 30 : 0;
		}
		else if (Op == TEXT("attack_lock") || Op == TEXT("battle_position_lock") || Op == TEXT("must_attack"))
		{
			Total += Sign * (bOwn ? 30 : 45);
		}
		else if (Op == TEXT("equip"))
		{
			Total += EstimateEquip(Context.SourceCard, *Card);
		}
		else if (Op == TEXT("extra_attack") || Op == TEXT("attack_directly"))
		{
			Total += bOwn && bBattleAhead ? Engine->GetAtk(*Card) / 14 : 0;
		}
		else if (Op == TEXT("piercing"))
		{
			Total += bOwn ? 25 : 0;
		}
		else if (Op == TEXT("destruction_replacement") || Op == TEXT("destroy_replace"))
		{
			Total += bOwn ? 40 : -40;
		}
		else
		{
			Total += 10;
		}
	}
	return Total;
}

int32 FDAEffectRuntime::EstimateEquip(const FDuelCard& Equip, const FDuelCard& Bearer) const
{
	const bool bOwn = Bearer.Controller == Equip.Controller;
	int32 Total = 0;
	if (const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(Equip.Data.Id))
	{
		for (const FDEffectScript& Script : *Scripts)
		{
			if (Script.Trigger == EDEffectTrigger::Continuous)
			{
				// Spellbinding Circle and its kind hold the monster by a rule of their own.
				for (const TSharedPtr<FJsonObject>& Operation : Script.Operations)
				{
					const FString Op = ReadString(Operation, TEXT("op"));
					if (ReadString(Operation, TEXT("target")) != TEXT("$equipped")) continue;
					if (Op == TEXT("attack_lock") || Op == TEXT("battle_position_lock")) Total -= 80;
				}
			}
			if (Script.Trigger != EDEffectTrigger::EquipContinuous) continue;
			FDEffectContext Context;
			Context.Script = Script;
			Context.SourceCard = Equip;
			Context.SourceCard.EquippedToUid = Bearer.Uid;
			Context.Event = MakeOwnEvent(Equip, EDEffectTrigger::EquipContinuous);
			if (!EvaluateCondition(Script.Condition, Bearer, Context.SourceCard, Context.Event, true)) continue;
			for (const TSharedPtr<FJsonObject>& Operation : Script.Operations)
			{
				const FString Op = ReadString(Operation, TEXT("op"));
				if (Op == TEXT("modify_atk")) Total += ComputeDynamicAmount(Operation, Context, Bearer) / 10;
				else if (Op == TEXT("modify_def")) Total += ComputeDynamicAmount(Operation, Context, Bearer) / 40;
				else if (Op == TEXT("attack_lock") || Op == TEXT("battle_position_lock")) Total -= 80;
				else Total += 30;
			}
		}
	}
	if (!bOwn) return -Total;
	// Equipping a face-down or defending monster helps nobody this turn.
	return Bearer.Position == EDuelPosition::Attack ? Total : Total / 3;
}

int32 FDAEffectRuntime::EstimateScript(const FDEffectScript& Script, const FDuelCard& Card, const FDEffectEvent& Event) const
{
	FDEffectContext Context;
	Context.Script = Script;
	Context.SourceCard = Card;
	Context.Event = Event;
	Context.Chooser = Card.Controller;
	if (Script.Target.IsValid())
	{
		TArray<int32> Resolved;
		TArray<int32> Candidates;
		bool bNeedsPrompt = false;
		int32 Min = 0;
		int32 Max = 0;
		FString Prompt;
		if (!ResolveScriptTarget(Script, Card, Event, Resolved, Candidates, bNeedsPrompt, Context.Chooser, Min, Max, Prompt))
		{
			return 0;
		}
		Context.TargetUids = bNeedsPrompt
			? BestTargets(Script, Card, Candidates, Context.Chooser, Min, Max) : Resolved;
		if (Context.TargetUids.Num() == 0)
		{
			return 0;
		}
	}
	int32 Total = 0;
	for (const TSharedPtr<FJsonObject>& Operation : Script.Operations) Total += EstimateOperation(Operation, Context);
	for (const TSharedPtr<FJsonObject>& Cost : Script.Costs) Total -= EstimateStepCost(Cost, Context);
	return Total;
}

TArray<int32> FDAEffectRuntime::BestTargets(const FDEffectScript& Script, const FDuelCard& Card,
	const TArray<int32>& Candidates, EDuelOwner Chooser, int32 Min, int32 Max) const
{
	TArray<int32> Ranked = Candidates;
	const TSharedPtr<FJsonObject> Step = FindTargetStep(Script);
	RankPicks(Ranked, Step, Card, Chooser);
	TArray<int32> Result;
	for (int32 Uid : Ranked)
	{
		if (Result.Num() >= Max) break;
		// Past the minimum, only take what actually helps.
		const FDuelCard* Target = Engine->FindCard(Uid);
		if (Result.Num() >= Min && Step.IsValid() && Target && ScorePick(*Target, Step, Card, Chooser) <= 0) break;
		Result.Add(Uid);
	}
	return Result;
}

bool FDAEffectRuntime::IsBattleTrick(const FDuelCard& Card) const
{
	const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(Card.Data.Id);
	if (!Scripts) return false;
	bool bChangesStats = false;
	for (const FDEffectScript& Script : *Scripts)
	{
		if (Script.Trigger != EDEffectTrigger::OnActivate) continue;
		for (const TSharedPtr<FJsonObject>& Operation : Script.Operations)
		{
			const FString Op = ReadString(Operation, TEXT("op"));
			if (Op == TEXT("modify_atk") || Op == TEXT("modify_def")) bChangesStats = true;
			else if (Op != TEXT("roll_die") && Op != TEXT("destroy_at_end")) return false;
		}
	}
	return bChangesStats;
}

bool FDAEffectRuntime::ProjectBattleTrick(const FDuelCard& Card, int32 AttackerUid, int32 TargetUid,
	int32& OutAttackerAtk, int32& OutTargetAtk, int32& OutTargetDef, int32& OutCost) const
{
	OutAttackerAtk = OutTargetAtk = OutTargetDef = OutCost = 0;
	if (!Engine || !IsBattleTrick(Card)) return false;
	const FDEffectEvent Event = MakeOwnEvent(Card, EDEffectTrigger::OnActivate);
	for (const FDEffectScript& Script : *ScriptsByCard->Find(Card.Data.Id))
	{
		if (Script.Trigger != EDEffectTrigger::OnActivate || !CanStartScript(Script, Card, Event)) continue;
		FDEffectContext Context;
		Context.Script = Script;
		Context.SourceCard = Card;
		Context.Event = Event;
		Context.Chooser = Card.Controller;
		if (Script.Target.IsValid())
		{
			TArray<int32> Resolved;
			TArray<int32> Candidates;
			bool bNeedsPrompt = false;
			int32 Min = 0;
			int32 Max = 0;
			FString Prompt;
			if (!ResolveScriptTarget(Script, Card, Event, Resolved, Candidates, bNeedsPrompt, Context.Chooser, Min, Max, Prompt)) continue;
			if (bNeedsPrompt)
			{
				// It goes on the monster in this battle that it helps: a boost on its own, a drain on the enemy.
				const bool bHarmful = IsHarmfulStep(FindTargetStep(Script), Card);
				for (int32 Uid : { AttackerUid, TargetUid })
				{
					const FDuelCard* Battler = Uid > 0 ? Engine->FindMonster(Uid) : nullptr;
					if (Battler && Candidates.Contains(Uid) && (Battler->Controller == Card.Controller) != bHarmful) Resolved = { Uid };
				}
			}
			Context.TargetUids = Resolved;
			if (Context.TargetUids.Num() == 0) continue;
		}
		for (const TSharedPtr<FJsonObject>& Operation : Script.Operations)
		{
			const FString Op = ReadString(Operation, TEXT("op"));
			if (Op != TEXT("modify_atk") && Op != TEXT("modify_def")) continue;
			TArray<int32> Uids;
			ResolveOperationTargets(Operation, Context, Card, Event, Uids);
			for (int32 Uid : { AttackerUid, TargetUid })
			{
				const FDuelCard* Battler = Uid > 0 && Uids.Contains(Uid) ? Engine->FindMonster(Uid) : nullptr;
				if (!Battler) continue;
				const FString Mode = ReadString(Operation, TEXT("mode"));
				int32 Amount = ReadInt(Operation, TEXT("amount"), 0);
				if (Mode == TEXT("per_roll")) Amount *= 3;
				else if (!Mode.IsEmpty() && Mode != TEXT("flat")) Amount = ComputeDynamicAmount(Operation, Context, *Battler);
				if (Uid == AttackerUid) OutAttackerAtk += Op == TEXT("modify_atk") ? Amount : 0;
				else (Op == TEXT("modify_atk") ? OutTargetAtk : OutTargetDef) += Amount;
			}
		}
		for (const TSharedPtr<FJsonObject>& Cost : Script.Costs) OutCost += EstimateStepCost(Cost, Context);
		for (const TSharedPtr<FJsonObject>& Operation : Script.Operations)
		{
			// Limiter Removal pays with the monsters it boosted.
			if (ReadString(Operation, TEXT("op")) != TEXT("destroy_at_end")) continue;
			TArray<int32> Uids;
			ResolveOperationTargets(Operation, Context, Card, Event, Uids);
			for (int32 Uid : Uids)
			{
				if (const FDuelCard* Lost = Engine->FindMonster(Uid)) OutCost += Engine->AiFieldValue(*Lost, Card.Controller);
			}
		}
		return OutAttackerAtk != 0 || OutTargetAtk != 0 || OutTargetDef != 0;
	}
	return false;
}

int32 FDAEffectRuntime::EstimateManualScript(const FDuelCard& Card, int32 ScriptIndex) const
{
	const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(Card.Data.Id);
	return Scripts && Scripts->IsValidIndex(ScriptIndex)
		? EstimateScript((*Scripts)[ScriptIndex], Card, MakeOwnEvent(Card, EDEffectTrigger::Manual)) : 0;
}

int32 FDAEffectRuntime::EstimateActivation(const FDuelCard& Card, EDEffectTrigger Trigger) const
{
	const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(Card.Data.Id);
	if (!Engine || !Scripts)
	{
		return 0;
	}
	if (Trigger == EDEffectTrigger::Manual)
	{
		int32 Best = 0;
		for (int32 Index : GetAvailableManualScripts(Card)) Best = FMath::Max(Best, EstimateManualScript(Card, Index));
		return Best;
	}
	const FDEffectEvent Event = MakeOwnEvent(Card, Trigger);
	// A Spell or Trap is itself a card spent.
	int32 Total = Card.IsMonster() ? 0 : -30;
	bool bAny = false;
	for (const FDEffectScript& Script : *Scripts)
	{
		if (Script.Trigger == Trigger)
		{
			if (!CanStartScript(Script, Card, Event)) continue;
			Total += EstimateScript(Script, Card, Event);
			bAny = true;
		}
		else if (Trigger == EDEffectTrigger::OnActivate && Script.Trigger == EDEffectTrigger::Continuous)
		{
			// A Continuous Spell/Trap: count what it does once it is face-up.
			FDEffectContext Context;
			Context.Script = Script;
			Context.SourceCard = Card;
			Context.Event = Event;
			int32 Passive = 25;
			for (const TSharedPtr<FJsonObject>& Operation : Script.Operations) Passive += EstimateOperation(Operation, Context);
			Total += Passive;
			bAny = true;
		}
		else if (Trigger == EDEffectTrigger::OnActivate && Script.Trigger != EDEffectTrigger::EquipContinuous
			&& Card.Data.Subtype == TEXT("Continuous"))
		{
			Total += 45;
			bAny = true;
		}
	}
	return bAny ? Total : 0;
}

int32 FDAEffectRuntime::EstimateSummonEffect(const FDuelCard& Card) const
{
	const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(Card.Data.Id);
	if (!Engine || !Scripts)
	{
		return 0;
	}
	int32 Total = 0;
	for (const FDEffectScript& Script : *Scripts)
	{
		if (Script.Trigger == EDEffectTrigger::OnSummon || Script.Trigger == EDEffectTrigger::OnNormalSummon)
		{
			Total += EstimateScript(Script, Card, MakeOwnEvent(Card, Script.Trigger));
		}
		else if (Script.Trigger == EDEffectTrigger::Continuous)
		{
			for (const TSharedPtr<FJsonObject>& Operation : Script.Operations)
			{
				const FString Op = ReadString(Operation, TEXT("op"));
				if (Op == TEXT("attack_lock")) Total -= ReadString(Operation, TEXT("target")) == TEXT("$self") ? 50 : 0;
				else if (Op == TEXT("spirit_return")) Total -= 30;
				else if (Op == TEXT("attack_directly") || Op == TEXT("extra_attack")) Total += 25;
			}
		}
	}
	return Total;
}

int32 FDAEffectRuntime::EstimateCosts(const FDuelCard& Card, EDEffectTrigger Trigger) const
{
	const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(Card.Data.Id);
	int32 Total = 0;
	if (Engine && Scripts)
	{
		for (const FDEffectScript& Script : *Scripts)
		{
			if (Script.Trigger != Trigger) continue;
			FDEffectContext Context;
			Context.Script = Script;
			Context.SourceCard = Card;
			Context.Event = MakeOwnEvent(Card, Trigger);
			for (const TSharedPtr<FJsonObject>& Cost : Script.Costs) Total += EstimateStepCost(Cost, Context);
		}
	}
	return Total;
}

EDEffectRole FDAEffectRuntime::GetEffectRole(int32 CardId) const
{
	const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(CardId);
	if (!Scripts)
	{
		return EDEffectRole::Other;
	}
	for (const FDEffectScript& Script : *Scripts)
	{
		if (Script.Trigger != EDEffectTrigger::OnActivate) continue;
		for (const TSharedPtr<FJsonObject>& Operation : Script.Operations)
		{
			const FString Op = ReadString(Operation, TEXT("op"));
			const TSharedPtr<FJsonObject>* Target = nullptr;
			Operation->TryGetObjectField(TEXT("target"), Target);
			const FString Zone = ReadString(Target ? *Target : Script.Target, TEXT("zone"));
			if (Op == TEXT("draw")) return EDEffectRole::Draw;
			if (Op == TEXT("search") || (Op == TEXT("return_to_hand") && Zone.Contains(TEXT("graveyard")))) return EDEffectRole::Search;
			if (Op == TEXT("special_summon") || Op == TEXT("fusion") || Op == TEXT("ritual")) return EDEffectRole::Summon;
			if (Op == TEXT("inflict_damage") || Op == TEXT("damage") || Op == TEXT("gain_lp") || Op == TEXT("heal")) return EDEffectRole::Burn;
			if (Op == TEXT("destroy") || Op == TEXT("banish") || Op == TEXT("return_to_hand") || Op == TEXT("take_control"))
			{
				return Zone.Contains(TEXT("spell_trap")) ? EDEffectRole::Backrow : EDEffectRole::Removal;
			}
		}
	}
	return EDEffectRole::Other;
}

bool FDAEffectRuntime::ReturnsToDeckTop(int32 CardId) const
{
	const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(CardId);
	return Scripts && Scripts->ContainsByPredicate([](const FDEffectScript& Script)
	{
		return Script.Trigger == EDEffectTrigger::OnSentToGraveyard && Script.Costs.Num() == 0
			&& Script.Operations.Num() > 0 && ReadString(Script.Operations[0], TEXT("op")) == TEXT("return_to_deck")
			&& ReadString(Script.Operations[0], TEXT("destination")) == TEXT("deck_top");
	});
}
