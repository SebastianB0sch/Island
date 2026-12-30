// Duel Academy Island - card effects that change a rule of the duel or that
// follow a procedure of their own.
//
// The first half registers continuous rules (Mask of Restrict, DNA Surgery,
// Ceremonial Bell, ...): RecomputeContinuous calls it for every face-up card.
// The second half resolves one-shot operations that no general operation
// covers (Trap Monsters, Morphing Jar #2, Dice Jar, ...).

#include "DAEffectRuntime.h"

#include "DAEffectScriptJson.h"
#include "DuelAcademyIsland.h"

using namespace DAEffectJson;

namespace
{
	constexpr EDuelOwner BothSides[] = { EDuelOwner::Player, EDuelOwner::Opponent };

	bool IsIdentityOp(const FString& Op)
	{
		return Op == TEXT("set_type") || Op == TEXT("set_attribute");
	}

	bool IsKaminoteFighter(const FDuelCard& Card)
	{
		return Card.Data.Name == TEXT("Chu-Ske the Mouse Fighter") || Card.Data.Name == TEXT("Monk Fighter")
			|| Card.Data.Name == TEXT("Master Monk");
	}
}

// ---------------------------------------------------------------------------
// Continuous rules
// ---------------------------------------------------------------------------

void FDAEffectRuntime::GetExtraAttributes(int32 CardId, TArray<FString>& OutAttributes) const
{
	OutAttributes.Reset();
	const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(CardId);
	if (!Scripts) return;
	for (const FDEffectScript& Script : *Scripts)
	{
		for (const TSharedPtr<FJsonObject>& Operation : Script.Operations)
		{
			if (ReadString(Operation, TEXT("op")) != TEXT("extra_attributes")) continue;
			ReadString(Operation, TEXT("mode")).ParseIntoArray(OutAttributes, TEXT(","));
		}
	}
}

bool FDAEffectRuntime::IsHandRevealed(EDuelOwner Side) const
{
	return RevealedHandSides.Contains(static_cast<uint8>(Side))
		|| (bTurnPlayerHandRevealed && Engine && Engine->ActiveSide == Side);
}

void FDAEffectRuntime::ApplyIdentityOverrides(bool bTrapsNegated)
{
	for (EDuelOwner Side : BothSides)
	{
		FDuelSide& State = Engine->SideRef(Side);
		for (FDuelCard& Monster : State.Monsters)
		{
			if (!Monster.IsValid()) continue;
			Monster.RestoreIdentity();
			// A monster forgets what it became when it is turned face-down.
			if (!Monster.bFaceUp) DeclaredValues.Remove(Monster.Uid);
		}
		for (int32& SourceUid : State.ZoneLocks)
		{
			const FDuelCard* Source = SourceUid != 0 ? Engine->FindMonster(SourceUid) : nullptr;
			if (!Source && SourceUid != 0) Source = Engine->FindSpellTrap(SourceUid);
			if (!Source || !Source->bFaceUp) SourceUid = 0;
		}
	}

	struct FOverride
	{
		TSharedPtr<FJsonObject> Operation;
		FDEffectContext Context;
	};
	TArray<FOverride> Everyone;
	TArray<FOverride> OneMonster;
	for (EDuelOwner Side : BothSides)
	{
		const FDuelSide& State = Engine->GetSide(Side);
		auto Collect = [&](const FDuelCard& Card)
		{
			if (!Card.IsValid() || !Card.bFaceUp || (Card.IsSpell() && bSpellEffectsNegated) || (Card.IsTrap() && bTrapsNegated)) return;
			const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(Card.Data.Id);
			if (!Scripts) return;
			for (const FDEffectScript& Script : *Scripts)
			{
				if (Script.Trigger != EDEffectTrigger::Continuous && Script.Trigger != EDEffectTrigger::EquipContinuous) continue;
				for (const TSharedPtr<FJsonObject>& Operation : Script.Operations)
				{
					if (!IsIdentityOp(ReadString(Operation, TEXT("op")))) continue;
					FOverride Found;
					Found.Operation = Operation;
					Found.Context.Script = Script;
					Found.Context.SourceCard = Card;
					Found.Context.Event = MakeOwnEvent(Card, Script.Trigger);
					Found.Context.Chooser = Side;
					FString Reference;
					(Operation->TryGetStringField(TEXT("target"), Reference) ? OneMonster : Everyone).Add(Found);
				}
			}
		};
		for (const FDuelCard& Card : State.Monsters) Collect(Card);
		for (const FDuelCard& Card : State.Spells) Collect(Card);
		Collect(State.Field);
	}
	// What a single card changes counts over what the whole field was changed to.
	for (const TArray<FOverride>* Pass : { &Everyone, &OneMonster })
	{
		for (const FOverride& Override : *Pass)
		{
			const FDuelCard& Source = Override.Context.SourceCard;
			const bool bType = ReadString(Override.Operation, TEXT("op")) == TEXT("set_type");
			FString Value = ReadString(Override.Operation, bType ? TEXT("monster_type") : TEXT("attribute"));
			if (Value.IsEmpty())
			{
				const FString* Declared = DeclaredValues.Find(Source.Uid);
				if (!Declared) continue;
				Value = *Declared;
			}
			TArray<int32> Uids;
			if (!CollectWholeZoneOperationTargets(Override.Operation, Source, Override.Context.Event, Uids))
			{
				ResolveOperationTargets(Override.Operation, Override.Context, Source, Override.Context.Event, Uids);
			}
			for (int32 Uid : Uids)
			{
				FDuelCard* Monster = Engine->FindMonster(Uid);
				if (!Monster || !Monster->bFaceUp) continue;
				FString& Printed = bType ? Monster->PrintedType : Monster->PrintedAttribute;
				FString& Current = bType ? Monster->Data.MonsterType : Monster->Data.Attribute;
				if (Printed.IsEmpty()) Printed = Current;
				Current = Value;
			}
		}
	}
}

bool FDAEffectRuntime::RegisterContinuousRule(const FString& Op, const TSharedPtr<FJsonObject>& Operation,
	const FDEffectContext& Context, const FDuelCard& Subject)
{
	const EDuelOwner Side = Context.SourceCard.Controller;
	if (Op == TEXT("tribute_lock")) bTributeLocked = true;
	else if (Op == TEXT("no_face_down_monsters")) bFaceDownSetLocked = true;
	else if (Op == TEXT("hand_play_cost")) HandPlayCost += FMath::Max(0, ReadInt(Operation, TEXT("amount"), 0));
	else if (Op == TEXT("trap_haste")) TrapHasteSides.Add(static_cast<uint8>(Side));
	else if (Op == TEXT("attack_in_defense")) DefenseAttackUids.Add(Subject.Uid);
	else if (Op == TEXT("battle_damage_as_effect")) EffectDamageUids.Add(Subject.Uid);
	else if (Op == TEXT("lock_card")) LockedCardNames.Add(ReadString(Operation, TEXT("name")));
	else if (Op == TEXT("reveal_hand"))
	{
		const FString Player = ReadString(Operation, TEXT("player"), TEXT("both"));
		if (Player == TEXT("turn_player")) bTurnPlayerHandRevealed = true;
		if (Player == TEXT("self") || Player == TEXT("both")) RevealedHandSides.Add(static_cast<uint8>(Side));
		if (Player == TEXT("opponent") || Player == TEXT("both")) RevealedHandSides.Add(static_cast<uint8>(Other(Side)));
	}
	else return false;
	return true;
}

void FDAEffectRuntime::DestroyDoomedBattlers(const FDuelCard& Attacker, const FDuelCard& Target)
{
	if (!Engine || Engine->bWinnerSet) return;
	TArray<int32> Doomed;
	if (DoomBattlerUids.Contains(Attacker.Uid)) Doomed.Add(Target.Uid);
	if (DoomBattlerUids.Contains(Target.Uid)) Doomed.Add(Attacker.Uid);
	for (int32 Uid : Doomed)
	{
		FDuelCard* Monster = Engine->bWinnerSet ? nullptr : Engine->FindMonster(Uid);
		if (Monster) Engine->DestroyMonster(*Monster, false, nullptr, false, TEXT("Kaminote Blow"));
	}
}

// ---------------------------------------------------------------------------
// Operations with their own procedure
// ---------------------------------------------------------------------------

bool FDAEffectRuntime::ExecuteSpecialOperation(const FString& Op, const TSharedPtr<FJsonObject>& Operation,
	const FDEffectContext& Context)
{
	const FDuelCard& Source = Context.SourceCard;
	const EDuelOwner Side = Source.Controller;
	const EDuelOwner Named = ReadString(Operation, TEXT("player")) == TEXT("opponent") ? Other(Side) : Side;
	if (Op == TEXT("become_monster")) BecomeMonster(Operation, Context);
	else if (Op == TEXT("equip_to_attacker")) EquipToAttacker(Context);
	else if (Op == TEXT("recycle_monsters")) RecycleMonsters(Source);
	else if (Op == TEXT("dice_duel")) RollDiceDuel(Source);
	else if (Op == TEXT("zone_die")) RollZoneDie(Source);
	else if (Op == TEXT("offer_revival")) OfferRevival(Source);
	else if (Op == TEXT("lock_zones"))
	{
		LockZones(Source, ReadString(Operation, TEXT("player")) != TEXT("opponent"),
			FMath::Max(1, ReadInt(Operation, TEXT("count"), 1)), ReadBool(Operation, TEXT("optional"), false));
	}
	else if (Op == TEXT("skip_turn"))
	{
		Engine->SideRef(Named).SkipTurns += FMath::Max(1, ReadInt(Operation, TEXT("count"), 1));
	}
	else if (Op == TEXT("peek_hand"))
	{
		const TArray<FDuelCard>& Hand = Engine->GetSide(Named).Hand;
		if (Hand.Num() == 0) return true;
		const FDuelCard Seen = Hand[Engine->Random.RandRange(0, Hand.Num() - 1)];
		// Only the duelist who looks learns which card it is.
		Engine->Log(Side == EDuelOwner::Player
			? FString::Printf(TEXT("%s shows you a card in %s's hand: %s."), *CardName(Source), *Engine->GetSide(Named).Name, *CardName(Seen))
			: FString::Printf(TEXT("%s looks at a card in your hand: %s."), *Engine->GetSide(Side).Name, *CardName(Seen)), TEXT("effect"));
		Engine->EmitVisual(EDuelVisualEventType::Search, Side, &Seen, 0, TEXT("REVEAL"));
	}
	else if (Op == TEXT("tie"))
	{
		TArray<int32> Uids;
		ResolveOperationTargets(Operation, Context, Source, Context.Event, Uids);
		FDuelCard* Card = Uids.Num() > 0 ? Engine->FindSpellTrap(Source.Uid) : nullptr;
		if (!Card && Uids.Num() > 0) Card = Engine->FindMonster(Source.Uid);
		if (Card) Card->TiedToUid = Uids[0];
	}
	else if (Op == TEXT("doom_battlers"))
	{
		for (const FDuelCard& Monster : Engine->GetSide(Side).Monsters)
		{
			if (Monster.IsValid() && Monster.bFaceUp && IsKaminoteFighter(Monster)) DoomBattlerUids.Add(Monster.Uid);
		}
	}
	else if (Op == TEXT("tribute"))
	{
		TArray<int32> Uids;
		LastMovedCount = 0;
		LastMovedUid = 0;
		if (bTributeLocked) return true;
		ResolveOperationTargets(Operation, Context, Source, Context.Event, Uids);
		for (int32 Uid : Uids)
		{
			FDuelCard Copy;
			if (!Engine->FindMonster(Uid) || !Engine->RemoveFromZone(Copy, Uid)) continue;
			Engine->CleanupEquips(Copy);
			Engine->Log(FString::Printf(TEXT("%s is Tributed for %s."), *CardName(Copy), *CardName(Source)), TEXT("effect"));
			Engine->MoveToGrave(Copy, TEXT("tribute"), true);
			++LastMovedCount;
			LastMovedUid = Uid;
		}
	}
	else
	{
		// Continuous rules do nothing by themselves; they count while their card is face-up.
		return IsIdentityOp(Op) || Op == TEXT("extra_attributes") || Op == TEXT("attack_in_defense") || Op == TEXT("hand_play_cost")
			|| Op == TEXT("reveal_hand") || Op == TEXT("no_face_down_monsters") || Op == TEXT("tribute_lock")
			|| Op == TEXT("trap_haste") || Op == TEXT("lock_card") || Op == TEXT("battle_damage_as_effect");
	}
	return true;
}

void FDAEffectRuntime::BecomeMonster(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context)
{
	const FDuelCard& Source = Context.SourceCard;
	const EDuelOwner Side = Source.Controller;
	FDuelCard Copy;
	if (!Engine->FindSpellTrap(Source.Uid) || Engine->EmptyMonsterZone(Side) == INDEX_NONE || IsSummonLocked(Side, true)
		|| !Engine->RemoveFromZone(Copy, Source.Uid))
	{
		return;
	}
	Copy.bAlteredData = true;
	Copy.bCannotAttack = ReadString(Operation, TEXT("mode")) == TEXT("cannot_attack");
	Copy.Data.CardType = TEXT("Effect Monster");
	Copy.Data.Subtype = TEXT("Trap Monster");
	Copy.Data.MonsterType = ReadString(Operation, TEXT("monster_type"));
	Copy.Data.Attribute = ReadString(Operation, TEXT("attribute"));
	Copy.Data.Level = ReadInt(Operation, TEXT("level"), 1);
	Copy.Data.Atk = ReadInt(Operation, TEXT("atk"), 0);
	Copy.Data.Def = ReadInt(Operation, TEXT("def"), 0);
	const FString Wanted = ReadString(Operation, TEXT("position"), TEXT("choose"));
	auto Place = [this, Side, Copy](EDuelPosition Position)
	{
		if (!Engine->PlaceMonster(Side, Copy, true, Position))
		{
			FDuelCard Lost = Copy;
			Engine->RestorePrintedData(Lost);
			Engine->MoveToGrave(Lost, TEXT("no monster zone"), true);
			return;
		}
		FDuelCard* Placed = Engine->FindMonster(Copy.Uid);
		Placed->bSpecialSummoned = true;
		Engine->Log(FString::Printf(TEXT("%s becomes a monster (%d/%d) in %s Position."), *CardName(*Placed), Placed->Data.Atk,
			Placed->Data.Def, Position == EDuelPosition::Attack ? TEXT("Attack") : TEXT("Defense")), TEXT("summon"));
		Engine->OnSummon(*Placed, true, 0);
	};
	if (Wanted != TEXT("choose"))
	{
		Place(Wanted == TEXT("defense") ? EDuelPosition::Defense : EDuelPosition::Attack);
		return;
	}
	Engine->RequestOption(Side, Copy, FString::Printf(TEXT("Special Summon %s in which position?"), *CardName(Copy)),
		{ TEXT("Attack Position"), TEXT("Defense Position") }, Engine->PreferredSummonPosition(Copy, Side) == EDuelPosition::Attack ? 0 : 1,
		[Place](int32 Index) { Place(Index == 0 ? EDuelPosition::Attack : EDuelPosition::Defense); });
}

void FDAEffectRuntime::EquipToAttacker(const FDEffectContext& Context)
{
	const EDuelOwner Side = Context.SourceCard.Controller;
	const int32 Uid = Context.SourceCard.Uid;
	const int32 AttackerUid = Context.Event.AttackerUid;
	FDuelCard Copy;
	if (!Engine->FindMonster(Uid) || !Engine->FindMonster(AttackerUid) || Engine->EmptySpellZone(Side) == INDEX_NONE
		|| !Engine->RemoveFromZone(Copy, Uid))
	{
		return;
	}
	Engine->CleanupEquips(Copy);
	// It lends the monster it clings to neither ATK nor DEF.
	Copy.TokenDamage = -1;
	if (!Engine->PlaceSpellTrap(Side, Copy, true, false)) return;
	FDuelCard* Equip = Engine->FindSpellTrap(Uid);
	const FDuelCard* Attacker = Engine->FindMonster(AttackerUid);
	if (!Equip || !Attacker) return;
	Equip->EquippedToUid = AttackerUid;
	Engine->Log(FString::Printf(TEXT("%s attaches itself to %s; no damage is calculated."), *CardName(*Equip), *CardName(*Attacker)),
		TEXT("effect"));
	Engine->EmitVisual(EDuelVisualEventType::Effect, Side, Equip, 0, TEXT("EQUIPPED"));
	RecomputeContinuous();
}

void FDAEffectRuntime::RecycleMonsters(const FDuelCard& Source)
{
	const EDuelOwner Order[] = { Source.Controller, Other(Source.Controller) };
	int32 Returned[] = { 0, 0 };
	TArray<int32> Uids;
	for (EDuelOwner Side : Order)
	{
		for (const FDuelCard& Monster : Engine->GetSide(Side).Monsters) if (Monster.IsValid()) Uids.Add(Monster.Uid);
	}
	Engine->Log(FString::Printf(TEXT("%s returns every monster on the field to the Decks."), *CardName(Source)), TEXT("effect"));
	for (int32 Uid : Uids)
	{
		FDuelCard Copy;
		if (Engine->bWinnerSet) return;
		if (!Engine->FindMonster(Uid) || !Engine->RemoveFromZone(Copy, Uid)) continue;
		Engine->CleanupEquips(Copy);
		// Tokens vanish, Fusion Monsters go to the Extra Deck and Trap Monsters are Traps again.
		if (!Copy.bToken && !Copy.bExtra && Copy.IsMonster()) ++Returned[Copy.Owner == Order[0] ? 0 : 1];
		if (!Copy.bToken) Engine->MoveToDeckBottom(Copy);
	}
	for (EDuelOwner Side : Order) Engine->ShuffleSide(Engine->SideRef(Side));
	for (int32 Seat = 0; Seat < 2; ++Seat)
	{
		const EDuelOwner Side = Order[Seat];
		int32 Found = 0;
		while (Found < Returned[Seat] && Engine->GetSide(Side).Deck.Num() > 0 && !Engine->bWinnerSet)
		{
			FDuelCard Copy;
			if (!Engine->RemoveFromZone(Copy, Engine->GetSide(Side).Deck.Last().Uid)) break;
			if (Copy.IsMonster()) ++Found;
			if (Copy.IsMonster() && Copy.Data.Level <= 4 && Engine->CanBeSpecialSummonedByEffect(Copy)
				&& Engine->PlaceMonster(Side, Copy, false, EDuelPosition::Defense))
			{
				if (FDuelCard* Placed = Engine->FindMonster(Copy.Uid)) Placed->bSpecialSummoned = true;
				Engine->Log(FString::Printf(TEXT("%s a monster in face-down Defense Position."),
					*Engine->SideDoes(Side, TEXT("Special Summon"))), TEXT("summon"));
			}
			else
			{
				Engine->Log(FString::Printf(TEXT("%s %s."), *Engine->SideDoes(Side, TEXT("discard")), *CardName(Copy)), TEXT("discard"));
				Engine->MoveToGrave(Copy, TEXT("excavated"), false);
			}
		}
	}
	RecomputeContinuous();
}

void FDAEffectRuntime::RollDiceDuel(const FDuelCard& Source)
{
	int32 Mine = 0;
	int32 Theirs = 0;
	// Equal rolls are repeated; the guard only keeps a broken random stream from hanging the duel.
	for (int32 Guard = 0; Guard < 100 && Mine == Theirs; ++Guard)
	{
		Mine = Engine->Random.RandRange(1, 6);
		Theirs = Engine->Random.RandRange(1, 6);
		Engine->Log(FString::Printf(TEXT("%s: %s %d, %s %d."), *CardName(Source), *Engine->SideDoes(Source.Controller, TEXT("roll")),
			Mine, *Engine->SideDoes(Other(Source.Controller), TEXT("roll")), Theirs), TEXT("effect"));
		Engine->EmitVisual(EDuelVisualEventType::Effect, Source.Controller, &Source, Mine, TEXT("DIE"));
		Engine->EmitVisual(EDuelVisualEventType::Effect, Other(Source.Controller), &Source, Theirs, TEXT("DIE"));
	}
	if (Mine == Theirs) return;
	const int32 High = FMath::Max(Mine, Theirs);
	LastRandomResult = High;
	Engine->InflictDamage(Mine > Theirs ? Other(Source.Controller) : Source.Controller, High == 6 ? 6000 : High * 500, CardName(Source));
}

void FDAEffectRuntime::RollZoneDie(const FDuelCard& Source)
{
	int32 Roll = 6;
	for (int32 Guard = 0; Guard < 100 && Roll == 6; ++Guard) Roll = Engine->Random.RandRange(1, 6);
	if (Roll == 6) return;
	LastRandomResult = Roll;
	// Zones are stored from the player's left; the count starts at the roller's right.
	const int32 Zone = Source.Controller == EDuelOwner::Player ? 5 - Roll : Roll - 1;
	const EDuelOwner Enemy = Other(Source.Controller);
	Engine->Log(FString::Printf(TEXT("%s: the die shows %d (Monster Zone %d)."), *CardName(Source), Roll, Zone + 1), TEXT("effect"));
	Engine->EmitVisual(EDuelVisualEventType::Effect, Source.Controller, &Source, Roll, TEXT("DIE"));
	FDuelCard& Struck = Engine->SideRef(Enemy).Monsters[Zone];
	if (Struck.IsValid()) Engine->DestroyMonster(Struck, false, nullptr, false, CardName(Source));
}

void FDAEffectRuntime::OfferRevival(const FDuelCard& Source)
{
	const EDuelOwner Side = Other(Source.Controller);
	if (Engine->EmptyMonsterZone(Side) == INDEX_NONE) return;
	TArray<FDuelCard> Options = Engine->GetSide(Side).Graveyard.FilterByPredicate([this](const FDuelCard& Card)
	{
		return Card.IsMonster() && Engine->CanBeSpecialSummonedByEffect(Card);
	});
	if (Options.Num() == 0) return;
	Options.Sort([](const FDuelCard& A, const FDuelCard& B) { return A.Data.Atk > B.Data.Atk; });
	TArray<int32> Uids;
	for (const FDuelCard& Card : Options) Uids.Add(Card.Uid);
	const FDuelCard Cause = Source;
	auto Choose = [this, Side, Uids, Cause](bool bAccept)
	{
		if (!bAccept) return;
		Engine->ChooseCardsFor(Side, Cause, FString::Printf(TEXT("%s: choose a monster to Special Summon from your Graveyard."), *CardName(Cause)),
			Uids, 1, Uids, [this, Side, Cause](const TArray<int32>& Picked)
			{
				FDuelCard Copy;
				if (Picked.Num() == 0 || Engine->EmptyMonsterZone(Side) == INDEX_NONE || !Engine->RemoveFromZone(Copy, Picked[0])) return;
				Copy.SummonedBy = CardName(Cause);
				if (!Engine->PlaceMonster(Side, Copy, true, EDuelPosition::Attack)) return;
				Engine->Log(FString::Printf(TEXT("%s %s from the Graveyard."), *Engine->SideDoes(Side, TEXT("Special Summon")),
					*CardName(Copy)), TEXT("summon"));
				Engine->ChooseSummonPosition(Side, Copy.Uid, [this](FDuelCard& Placed) { Engine->OnSummon(Placed, true, 0); });
			});
	};
	if (Side != EDuelOwner::Player) { Choose(true); return; }
	Engine->RequestOptionalTrigger(Source, FString::Printf(TEXT("%s: Special Summon a monster from your Graveyard?"), *CardName(Source)), true, Choose);
}

void FDAEffectRuntime::LockZones(FDuelCard Source, bool bAnySide, int32 Count, bool bOptional)
{
	if (Count <= 0 || Engine->bWinnerSet) return;
	const EDuelOwner Side = Source.Controller;
	struct FZone { EDuelOwner Side; int32 Index; };
	TArray<FZone> Zones;
	TArray<FString> Labels;
	// The other duelist's zones come first: that is what the AI takes and what is preselected.
	for (EDuelOwner Seat : { Other(Side), Side })
	{
		if (Seat == Side && !bAnySide) continue;
		const TArray<FDuelCard>& Row = Engine->GetSide(Seat).Monsters;
		for (int32 I = Row.Num() - 1; I >= 0; --I)
		{
			if (Row[I].IsValid() || Engine->IsZoneLocked(Seat, I)) continue;
			Zones.Add({ Seat, I });
			Labels.Add(FString::Printf(TEXT("%s Monster Zone %d"), Seat == EDuelOwner::Player ? TEXT("Your") : TEXT("Opponent's"), I + 1));
		}
	}
	if (Zones.Num() == 0) return;
	if (bOptional) Labels.Add(TEXT("Done"));
	Engine->RequestOption(Side, Source, FString::Printf(TEXT("%s: choose a Monster Zone to close (%d left)."), *CardName(Source), Count),
		Labels, 0, [this, Source, Zones, bAnySide, Count, bOptional](int32 Index)
		{
			if (!Zones.IsValidIndex(Index)) return;
			Engine->LockZone(Zones[Index].Side, Zones[Index].Index, Source.Uid);
			Engine->Log(FString::Printf(TEXT("%s closes %s Monster Zone %d."), *CardName(Source),
				Zones[Index].Side == EDuelOwner::Player ? TEXT("your") : TEXT("the opponent's"), Zones[Index].Index + 1), TEXT("effect"));
			LockZones(Source, bAnySide, Count - 1, bOptional);
		});
}

// ---------------------------------------------------------------------------
// What these operations are worth to the AI
// ---------------------------------------------------------------------------

int32 FDAEffectRuntime::EstimateSpecialOperation(const FString& Op, const TSharedPtr<FJsonObject>& Operation,
	const FDEffectContext& Context, bool& bOutKnown) const
{
	bOutKnown = true;
	const EDuelOwner Side = Context.SourceCard.Controller;
	const EDuelOwner Opp = Other(Side);
	const FDuelSide& Own = Engine->GetSide(Side);
	const FDuelSide& Enemy = Engine->GetSide(Opp);
	auto CountIn = [](const TArray<FDuelCard>& Cards, TFunction<bool(const FDuelCard&)> Matches)
	{
		int32 Count = 0;
		for (const FDuelCard& Card : Cards) if (Card.IsValid() && Matches(Card)) ++Count;
		return Count;
	};
	auto IsMonster = [](const FDuelCard& Card) { return Card.IsMonster(); };

	if (Op == TEXT("become_monster"))
	{
		return 40 + FMath::Max(ReadInt(Operation, TEXT("atk"), 0), ReadInt(Operation, TEXT("def"), 0) / 2) / 14;
	}
	if (Op == TEXT("skip_turn")) return ReadString(Operation, TEXT("player")) == TEXT("opponent") ? 250 : -150;
	if (Op == TEXT("peek_hand") || Op == TEXT("lock_card") || Op == TEXT("tie")) return 10;
	if (Op == TEXT("reveal_hand")) return 15;
	if (Op == TEXT("trap_haste")) return 30;
	if (Op == TEXT("dice_duel")) return Own.LP <= 6000 && Own.LP < Enemy.LP ? 0 : 20;
	if (Op == TEXT("zone_die")) return 40;
	if (Op == TEXT("lock_zones")) return 25 * FMath::Min(FMath::Max(1, ReadInt(Operation, TEXT("count"), 1)), 5 - Engine->CountMonsters(Opp));
	if (Op == TEXT("offer_revival")) return Enemy.Graveyard.ContainsByPredicate(IsMonster) ? -60 : 0;
	if (Op == TEXT("doom_battlers")) return Engine->CountMonsters(Opp) > 0 ? 70 : 0;
	if (Op == TEXT("equip_to_attacker") || Op == TEXT("attack_in_defense") || Op == TEXT("battle_damage_as_effect")) return 30;
	if (Op == TEXT("recycle_monsters")) return 35 * (Engine->CountMonsters(Opp) - Engine->CountMonsters(Side));
	if (Op == TEXT("tribute_lock") || Op == TEXT("no_face_down_monsters") || Op == TEXT("hand_play_cost"))
	{
		// A rule for both sides helps whoever has less left to do.
		auto BigMonster = [](const FDuelCard& Card) { return Card.IsMonster() && Card.Data.Level >= 5 && !Card.bExtra; };
		if (Op == TEXT("tribute_lock")) return 45 - 25 * CountIn(Own.Hand, BigMonster);
		return 25 + 8 * (Enemy.Hand.Num() - Own.Hand.Num());
	}
	if (Op == TEXT("set_type") || Op == TEXT("set_attribute")) return 25;
	if (Op == TEXT("extra_attributes")) return 0;
	if (Op == TEXT("banish"))
	{
		// Whole Decks and Graveyards count by what each side loses, not per card.
		const TSharedPtr<FJsonObject>* Target = nullptr;
		if (Operation->TryGetObjectField(TEXT("target"), Target) && Target)
		{
			const FString Zone = ReadString(*Target, TEXT("zone"));
			if (Zone == TEXT("deck")) return 30 + 6 * (CountIn(Enemy.Deck, IsMonster) - CountIn(Own.Deck, IsMonster));
			if (Zone == TEXT("graveyard")) return 6 * (CountIn(Enemy.Graveyard, IsMonster) - CountIn(Own.Graveyard, IsMonster));
		}
	}
	bOutKnown = false;
	return 0;
}
