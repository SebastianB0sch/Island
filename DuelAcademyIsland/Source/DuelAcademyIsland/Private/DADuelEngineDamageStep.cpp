// Duel Academy Island - the Damage Step window.
//
// Once a monster has been turned face-up both duelists may still change the
// ATK and DEF of the monsters fighting, turn player first, until both pass in
// a row.  Only Counter Traps and cards that change ATK or DEF may be used
// (FDuelEngine::IsActivationLegal enforces it).

#include "DADuelEngine.h"

#include "DAEffectRuntime.h"
#include "DuelAcademyIsland.h"

namespace
{
	constexpr int32 DuelWon = 5000;
	/** A card held is worth about 100, so a little extra damage does not justify spending one. */
	constexpr int32 TrickPrice = 90;
}

void FDuelEngine::RunDamageStepWindow(EDuelOwner Priority, int32 Passes, TFunction<void()> Done)
{
	if (bWinnerSet || Passes >= 2 || !EffectRuntime || !FindMonster(BattleAttackerUid)
		|| (BattleTargetUid > 0 && !FindMonster(BattleTargetUid)))
	{
		bDamageStepWindow = false;
		Done();
		return;
	}
	bDamageStepWindow = true;
	bDamageStepAnswered = false;
	if (Priority == EDuelOwner::Opponent || !UsesPlayerResponseWindows())
	{
		bDamageStepAnswered = AiAnswerDamageStep(Priority);
	}
	else if (!IsPlayerPassingThisTurn())
	{
		TArray<FResponseCandidate> Candidates;
		CollectSetCardResponses(EDuelTimingWindow::DamageStep, Candidates);
		if (ActiveSide == EDuelOwner::Player && EmptySpellZone(EDuelOwner::Player) != INDEX_NONE && CanAffordHandPlay(EDuelOwner::Player))
		{
			for (const FDuelCard& Card : Player.Hand)
			{
				if (!Card.IsSpell() || Card.Data.Subtype != TEXT("Quick-Play") || EffectRuntime->IsCardActivationLocked(Card)
					|| !IsActivationLegal(Card, EDuelTimingWindow::DamageStep, nullptr) || !HasActivationRequirements(Card)) continue;
				FResponseCandidate Candidate;
				Candidate.Kind = EResponseKind::HandQuickPlay;
				Candidate.CardUid = Card.Uid;
				Candidate.Label = CardName(Card) + TEXT(" (from your hand)");
				Candidates.Add(Candidate);
			}
		}
		const FDuelCard& Attacker = *FindMonster(BattleAttackerUid);
		const FDuelCard* Target = BattleTargetUid > 0 ? FindMonster(BattleTargetUid) : nullptr;
		FString Prompt = FString::Printf(TEXT("Damage Step: %s (ATK %d) "), *CardName(Attacker), GetBattleAtk(Attacker, Target));
		if (!Target) Prompt += TEXT("attacks directly.");
		else if (Target->Position == EDuelPosition::Attack) Prompt += FString::Printf(TEXT("battles %s (ATK %d)."), *CardName(*Target), GetAtk(*Target));
		else Prompt += FString::Printf(TEXT("battles %s (DEF %d)."), *CardName(*Target), GetDef(*Target));
		OpenPlayerResponseWindow(EDuelTimingWindow::DamageStep, Prompt + TEXT(" Activate a card?"), BattleAttackerUid, Candidates,
			[this](const FResponseCandidate* Chosen)
			{
				if (!Chosen) return;
				const FResponseCandidate Picked = *Chosen;
				bDamageStepAnswered = ActivateResponseCandidate(Picked);
			});
	}
	ContinueAfterPlayerChoices([this, Priority, Passes, Done]()
	{
		RunDamageStepWindow(Other(Priority), bDamageStepAnswered ? 0 : Passes + 1, Done);
	});
}

bool FDuelEngine::AiAnswerDamageStep(EDuelOwner Side)
{
	const FDuelCard* Attacker = FindMonster(BattleAttackerUid);
	int32 Uid = 0;
	if (!Attacker || AiBestBattleTrick(Side, *Attacker, BattleTargetUid > 0 ? FindMonster(BattleTargetUid) : nullptr, Uid) <= 0)
	{
		return false;
	}
	if (FDuelCard* Placed = FindSpellTrap(Uid))
	{
		if (Placed->IsTrap()) return ActivateTrapInternal(*Placed, Side, true);
		FString Ignored;
		return ActivateSetSpellInternal(Uid, Ignored);
	}
	if (FDuelCard* Held = FindCard(Uid))
	{
		AiActivateSpellCard(*Held);
		return true;
	}
	return false;
}

int32 FDuelEngine::AiBattleOutcome(const FDuelCard& Attacker, const FDuelCard* Target, EDuelOwner Side,
	int32 AttackerAtkChange, int32 TargetAtkChange, int32 TargetDefChange) const
{
	const EDuelOwner DefenderSide = Other(Attacker.Controller);
	const int32 Atk = FMath::Max(0, GetBattleAtk(Attacker, Target) + AttackerAtkChange);
	auto Survives = [this](const FDuelCard& Card)
	{
		return EffectRuntime && EffectRuntime->ShouldPreventDestruction(Card, true, TEXT("battle"));
	};
	// Positive values favour the attacker.
	int32 Score = 0;
	auto Hurt = [this, &Score](EDuelOwner Victim, int32 Damage, int32 Sign)
	{
		Score += Sign * (Damage >= GetSide(Victim).LP ? DuelWon : Damage / 12);
	};
	if (!Target)
	{
		Hurt(DefenderSide, Atk, 1);
	}
	else if (Target->Position == EDuelPosition::Attack)
	{
		const int32 Guard = FMath::Max(0, GetAtk(*Target) + TargetAtkChange);
		if (Atk >= Guard && Atk > 0 && !Survives(*Target)) Score += AiFieldValue(*Target, Attacker.Controller);
		if (Atk <= Guard && Guard > 0 && !Survives(Attacker)) Score -= AiFieldValue(Attacker, Attacker.Controller);
		if (Atk > Guard) Hurt(DefenderSide, Atk - Guard, 1);
		else Hurt(Attacker.Controller, Guard - Atk, -1);
	}
	else
	{
		const int32 Guard = FMath::Max(0, GetDef(*Target) + TargetDefChange);
		if (Atk > Guard && !Survives(*Target)) Score += AiFieldValue(*Target, Attacker.Controller);
		if (Atk < Guard) Hurt(Attacker.Controller, Guard - Atk, -1);
		else if (IsName(Attacker, TEXT("Spear Dragon")) || (EffectRuntime && EffectRuntime->HasPiercing(Attacker.Uid)))
		{
			Hurt(DefenderSide, Atk - Guard, 1);
		}
	}
	return Side == Attacker.Controller ? Score : -Score;
}

int32 FDuelEngine::AiBestBattleTrick(EDuelOwner Side, const FDuelCard& Attacker, const FDuelCard* Target, int32& OutCardUid) const
{
	OutCardUid = 0;
	if (!EffectRuntime || (Target && !Target->bFaceUp)) return 0;
	const int32 Now = AiBattleOutcome(Attacker, Target, Side, 0, 0, 0);
	int32 Best = 0;
	auto Consider = [&](const FDuelCard& Card)
	{
		int32 AttackerAtk = 0;
		int32 TargetAtk = 0;
		int32 TargetDef = 0;
		int32 Cost = 0;
		if (!EffectRuntime->ProjectBattleTrick(Card, Attacker.Uid, Target ? Target->Uid : 0, AttackerAtk, TargetAtk, TargetDef, Cost)) return;
		const int32 Gain = AiBattleOutcome(Attacker, Target, Side, AttackerAtk, TargetAtk, TargetDef) - Now - Cost - TrickPrice;
		if (Gain > Best)
		{
			Best = Gain;
			OutCardUid = Card.Uid;
		}
	};
	for (const FDuelCard& Card : GetSide(Side).Spells)
	{
		if (CanActivateSetCardInWindow(Card, EDuelTimingWindow::DamageStep)) Consider(Card);
	}
	if (ActiveSide != Side || EmptySpellZone(Side) == INDEX_NONE || !CanAffordHandPlay(Side)) return Best;
	for (const FDuelCard& Card : GetSide(Side).Hand)
	{
		if (Card.IsSpell() && Card.Data.Subtype == TEXT("Quick-Play") && !EffectRuntime->IsCardActivationLocked(Card)) Consider(Card);
	}
	return Best;
}
