// Duel Academy Island - puzzle JSON loader and authored-line replay.

#include "DAPuzzleRuntime.h"

#include "DACardRecords.h"
#include "DADuelEngine.h"

#include "Dom/JsonObject.h"
#include "Dom/JsonValue.h"
#include "HAL/FileManager.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

namespace
{
	bool PuzzleReadJsonFile(const FString& Path, TSharedPtr<FJsonObject>& OutObject, FString& OutError)
	{
		FString Raw;
		if (!FFileHelper::LoadFileToString(Raw, *Path))
		{
			OutError = FString::Printf(TEXT("Could not read puzzle file '%s'."), *Path);
			return false;
		}
		TSharedPtr<FJsonValue> Root;
		const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(Raw);
		if (!FJsonSerializer::Deserialize(Reader, Root) || !Root.IsValid())
		{
			OutError = FString::Printf(TEXT("Puzzle JSON parse failed: '%s'."), *Path);
			return false;
		}
		OutObject = Root->AsObject();
		if (!OutObject.IsValid())
		{
			OutError = FString::Printf(TEXT("Puzzle JSON root is not an object: '%s'."), *Path);
			return false;
		}
		return true;
	}

	FString PuzzleReadString(const TSharedPtr<FJsonObject>& Object, const TCHAR* Field)
	{
		FString Value;
		if (Object.IsValid())
		{
			Object->TryGetStringField(Field, Value);
		}
		return Value;
	}

	int32 PuzzleReadInt(const TSharedPtr<FJsonObject>& Object, const TCHAR* Field, int32 Default = 0)
	{
		int32 Value = Default;
		if (Object.IsValid())
		{
			Object->TryGetNumberField(Field, Value);
		}
		return Value;
	}

	bool PuzzleReadBool(const TSharedPtr<FJsonObject>& Object, const TCHAR* Field, bool bDefault = false)
	{
		bool bValue = bDefault;
		if (Object.IsValid())
		{
			Object->TryGetBoolField(Field, bValue);
		}
		return bValue;
	}

	TSharedPtr<FJsonObject> PuzzleReadObject(const TSharedPtr<FJsonObject>& Object, const TCHAR* Field)
	{
		const TSharedPtr<FJsonObject>* Found = nullptr;
		if (Object.IsValid() && Object->TryGetObjectField(Field, Found) && Found && Found->IsValid())
		{
			return *Found;
		}
		return nullptr;
	}

	bool PuzzleReadCardIdArray(const TSharedPtr<FJsonObject>& Object, const TCHAR* Field,
		const FString& Label, TArray<int32>& Out, FString& OutError)
	{
		const TArray<TSharedPtr<FJsonValue>>* Values = nullptr;
		if (!Object.IsValid() || !Object->TryGetArrayField(Field, Values))
		{
			return true;
		}
		int32 Index = 0;
		for (const TSharedPtr<FJsonValue>& Value : *Values)
		{
			double Number = 0.0;
			const bool bNumeric = Value.IsValid() && Value->Type == EJson::Number
				&& Value->TryGetNumber(Number);
			if (!bNumeric || !FMath::IsFinite(Number) || Number < 1.0
				|| Number > static_cast<double>(TNumericLimits<int32>::Max())
				|| FMath::FloorToDouble(Number) != Number)
			{
				OutError = FString::Printf(TEXT("%s.%s[%d] is not a positive card id."),
					*Label, Field, Index);
				return false;
			}
			Out.Add(static_cast<int32>(Number));
			++Index;
		}
		return true;
	}

	bool PuzzleIdIsSafe(const FString& PuzzleId)
	{
		if (PuzzleId.IsEmpty() || PuzzleId.Len() > 64)
		{
			return false;
		}
		for (const TCHAR Character : PuzzleId)
		{
			if (!FChar::IsAlnum(Character) && Character != TEXT('_') && Character != TEXT('-'))
			{
				return false;
			}
		}
		return true;
	}

	bool PuzzleValidateCardIds(const TArray<int32>& CardIds, const FString& Label, FString& OutError)
	{
		for (int32 Index = 0; Index < CardIds.Num(); ++Index)
		{
			if (CardIds[Index] <= 0)
			{
				OutError = FString::Printf(TEXT("%s[%d] is not a positive card id."), *Label, Index);
				return false;
			}
		}
		return true;
	}

	bool PuzzleValidateField(const TArray<FDuelScenarioCard>& Field, const FString& Label, FString& OutError)
	{
		TSet<int32> UsedZones;
		for (int32 Index = 0; Index < Field.Num(); ++Index)
		{
			const FDuelScenarioCard& Card = Field[Index];
			if (Card.CardId <= 0)
			{
				OutError = FString::Printf(TEXT("%s[%d] is not a positive card id."), *Label, Index);
				return false;
			}
			if (Card.Zone != EDuelZone::Monster && Card.Zone != EDuelZone::SpellTrap)
			{
				OutError = FString::Printf(TEXT("%s[%d] is not a monster or Spell/Trap."), *Label, Index);
				return false;
			}
			if (Card.ZoneIndex < 0 || Card.ZoneIndex >= 5)
			{
				OutError = FString::Printf(TEXT("%s[%d] has zone index %d outside 0-4."),
					*Label, Index, Card.ZoneIndex);
				return false;
			}
			const int32 ZoneKey = static_cast<int32>(Card.Zone) * 8 + Card.ZoneIndex;
			if (UsedZones.Contains(ZoneKey))
			{
				OutError = FString::Printf(TEXT("%s[%d] reuses zone %d."), *Label, Index, Card.ZoneIndex);
				return false;
			}
			UsedZones.Add(ZoneKey);
		}
		return true;
	}

	bool PuzzleStartingFieldMatches(const FDuelSide& Side, const TArray<FDuelScenarioCard>& Authored,
		const FString& Label, FString& OutError)
	{
		for (const FDuelScenarioCard& Spec : Authored)
		{
			const TArray<FDuelCard>& Zones = Spec.Zone == EDuelZone::Monster ? Side.Monsters : Side.Spells;
			if (Spec.Zone == EDuelZone::SpellTrap && Side.Field.IsValid() && Side.Field.Data.Id == Spec.CardId) continue;
			if (!Zones.IsValidIndex(Spec.ZoneIndex) || !Zones[Spec.ZoneIndex].IsValid())
			{
				OutError = FString::Printf(TEXT("%s card %d is missing from zone %d."),
					*Label, Spec.CardId, Spec.ZoneIndex);
				return false;
			}
			const FDuelCard& Card = Zones[Spec.ZoneIndex];
			if (Card.Data.Id != Spec.CardId)
			{
				OutError = FString::Printf(TEXT("%s zone %d contains card %d instead of card %d."),
					*Label, Spec.ZoneIndex, Card.Data.Id, Spec.CardId);
				return false;
			}
			if (Card.bFaceUp == Spec.bFaceDown)
			{
				OutError = FString::Printf(TEXT("%s card %d has the wrong face-up state."),
					*Label, Spec.CardId);
				return false;
			}
			if (Spec.Zone == EDuelZone::Monster)
			{
				const EDuelPosition Expected = (Spec.bDefense || Spec.bFaceDown)
					? EDuelPosition::Defense : EDuelPosition::Attack;
				if (Card.Position != Expected)
				{
					OutError = FString::Printf(TEXT("%s card %d has the wrong battle position."),
						*Label, Spec.CardId);
					return false;
				}
			}
		}
		return true;
	}

	bool PuzzleReadSide(const TSharedPtr<FJsonObject>& Side, const TCHAR* Label,
		int32& OutLp, TArray<int32>& OutHand, TArray<int32>& OutDeck, TArray<int32>& OutGraveyard,
		TArray<int32>& OutExtra, TArray<FDuelScenarioCard>& OutField, FString& OutError)
	{
		if (!Side.IsValid())
		{
			OutError = FString::Printf(TEXT("%s state is missing."), Label);
			return false;
		}
		OutLp = PuzzleReadInt(Side, TEXT("lp"));
		if (OutLp <= 0)
		{
			OutError = FString::Printf(TEXT("%s.lp must be positive."), Label);
			return false;
		}
		if (!PuzzleReadCardIdArray(Side, TEXT("hand"), Label, OutHand, OutError)
			|| !PuzzleReadCardIdArray(Side, TEXT("deck"), Label, OutDeck, OutError)
			|| !PuzzleReadCardIdArray(Side, TEXT("graveyard"), Label, OutGraveyard, OutError)
			|| !PuzzleReadCardIdArray(Side, TEXT("extra"), Label, OutExtra, OutError))
		{
			return false;
		}

		const TArray<TSharedPtr<FJsonValue>>* FieldValues = nullptr;
		if (Side->TryGetArrayField(TEXT("field"), FieldValues))
		{
			int32 ZoneIndex = 0;
			for (const TSharedPtr<FJsonValue>& Value : *FieldValues)
			{
				const TSharedPtr<FJsonObject> Entry = Value.IsValid() ? Value->AsObject() : nullptr;
				if (!Entry.IsValid())
				{
					OutError = FString::Printf(TEXT("%s.field has a non-object entry."), Label);
					return false;
				}
				FDuelScenarioCard Card;
				Card.CardId = PuzzleReadInt(Entry, TEXT("card_id"));
				Card.Zone = EDuelZone::Monster;
				Card.ZoneIndex = ZoneIndex++;
				const FString Position = PuzzleReadString(Entry, TEXT("position")).ToLower();
				Card.bDefense = Position == TEXT("defense");
				Card.bFaceDown = !PuzzleReadBool(Entry, TEXT("face_up"), true);
				Card.bStolen = PuzzleReadBool(Entry, TEXT("stolen"), false);
				Card.bSpecialSummoned = PuzzleReadBool(Entry, TEXT("special_summoned"), false);
				if (Card.CardId <= 0 || Card.ZoneIndex >= 5 || (!Position.IsEmpty() && Position != TEXT("attack") && Position != TEXT("defense")))
				{
					OutError = FString::Printf(TEXT("%s.field entry is invalid (card %d, position '%s')."),
						Label, Card.CardId, *Position);
					return false;
				}
				OutField.Add(Card);
			}
			if (ZoneIndex > 5)
			{
				OutError = FString::Printf(TEXT("%s.field has more than five monsters."), Label);
				return false;
			}
		}

		const TArray<TSharedPtr<FJsonValue>>* SpellValues = nullptr;
		if (Side->TryGetArrayField(TEXT("spell_traps"), SpellValues))
		{
			int32 ZoneIndex = 0;
			for (const TSharedPtr<FJsonValue>& Value : *SpellValues)
			{
				const TSharedPtr<FJsonObject> Entry = Value.IsValid() ? Value->AsObject() : nullptr;
				if (!Entry.IsValid())
				{
					OutError = FString::Printf(TEXT("%s.spell_traps has a non-object entry."), Label);
					return false;
				}
				FDuelScenarioCard Card;
				Card.CardId = PuzzleReadInt(Entry, TEXT("card_id"));
				Card.Zone = EDuelZone::SpellTrap;
				Card.ZoneIndex = ZoneIndex++;
				Card.bFaceDown = !PuzzleReadBool(Entry, TEXT("face_up"), false);
				Card.AttachedTo = PuzzleReadInt(Entry, TEXT("attached_to"), INDEX_NONE);
				if (Card.CardId <= 0 || Card.ZoneIndex >= 5)
				{
					OutError = FString::Printf(TEXT("%s.spell_traps entry is invalid (card %d)."), Label, Card.CardId);
					return false;
				}
				OutField.Add(Card);
			}
			if (ZoneIndex > 5)
			{
				OutError = FString::Printf(TEXT("%s.spell_traps has more than five cards."), Label);
				return false;
			}
		}
		return true;
	}

	bool PuzzleReadSolution(const TArray<TSharedPtr<FJsonValue>>* Values,
		TArray<FDAPuzzleSolutionStep>& OutSolution, FString& OutError)
	{
		if (!Values || Values->Num() == 0)
		{
			OutError = TEXT("solution must be a non-empty array.");
			return false;
		}
		for (const TSharedPtr<FJsonValue>& Value : *Values)
		{
			const TSharedPtr<FJsonObject> StepObject = Value.IsValid() ? Value->AsObject() : nullptr;
			if (!StepObject.IsValid())
			{
				OutError = TEXT("solution contains a non-object step.");
				return false;
			}
			FDAPuzzleSolutionStep Step;
			Step.Action = PuzzleReadString(StepObject, TEXT("action")).TrimStartAndEnd().ToLower();
			Step.CardId = PuzzleReadInt(StepObject, TEXT("card_id"));
			Step.AttackerCardId = PuzzleReadInt(StepObject, TEXT("attacker_card_id"));
			Step.Position = PuzzleReadString(StepObject, TEXT("position")).TrimStartAndEnd().ToLower();
			if (Step.Action.IsEmpty())
			{
				OutError = TEXT("solution step has no action.");
				return false;
			}
			if (!PuzzleReadCardIdArray(StepObject, TEXT("tribute_card_ids"), TEXT("solution"),
					Step.TributeCardIds, OutError))
			{
				return false;
			}
			if (StepObject->HasField(TEXT("target")))
			{
				FString TargetText;
				if (StepObject->TryGetStringField(TEXT("target"), TargetText))
				{
					TargetText.TrimStartAndEndInline();
					Step.bTargetDirect = TargetText.Equals(TEXT("direct"), ESearchCase::IgnoreCase);
					if (!Step.bTargetDirect)
					{
						// UE's JSON reader may coerce a numeric target into a string;
						// accept both "363" and 363 as a card id.
						const int32 ParsedTarget = FCString::Atoi(*TargetText);
						if (ParsedTarget > 0)
						{
							Step.TargetCardId = ParsedTarget;
						}
						else
						{
							OutError = FString::Printf(TEXT("solution step target '%s' is not supported."), *TargetText);
							return false;
						}
					}
				}
				else if (!StepObject->TryGetNumberField(TEXT("target"), Step.TargetCardId)
					|| Step.TargetCardId <= 0)
				{
					OutError = TEXT("solution step target must be 'direct' or a positive card id.");
					return false;
				}
			}
			Step.AttackerName = PuzzleReadString(StepObject, TEXT("attacker_name"));
			Step.TargetName = PuzzleReadString(StepObject, TEXT("target_name"));
			const TArray<TSharedPtr<FJsonValue>>* Answers = nullptr;
			if (StepObject->TryGetArrayField(TEXT("choose"), Answers) && Answers)
			{
				for (const TSharedPtr<FJsonValue>& Answer : *Answers)
				{
					const TArray<TSharedPtr<FJsonValue>>* Items = nullptr;
					if (!Answer.IsValid() || !Answer->TryGetArray(Items) || !Items || Items->Num() == 0)
					{
						OutError = TEXT("solution step choose must hold non-empty arrays.");
						return false;
					}
					TArray<FString>& Wanted = Step.Choose.AddDefaulted_GetRef();
					for (const TSharedPtr<FJsonValue>& Item : *Items) Wanted.Add(Item->AsString());
				}
			}
			const bool bNeedsCard = Step.Action == TEXT("normal_summon")
				|| Step.Action == TEXT("special_summon")
				|| Step.Action == TEXT("flip_summon")
				|| Step.Action == TEXT("set_monster")
				|| Step.Action == TEXT("activate_effect")
				|| Step.Action == TEXT("contact_fusion")
				|| Step.Action == TEXT("activate_spell")
				|| Step.Action == TEXT("set_spell_trap")
				|| Step.Action == TEXT("activate_trap")
				|| Step.Action == TEXT("change_position");
			if (bNeedsCard && Step.CardId <= 0)
			{
				OutError = FString::Printf(TEXT("solution step action '%s' has no card_id."), *Step.Action);
				return false;
			}
			if (Step.Action == TEXT("attack") && Step.AttackerCardId <= 0 && Step.AttackerName.IsEmpty())
			{
				OutError = TEXT("solution attack step has no attacker_card_id.");
				return false;
			}
			if (Step.Action == TEXT("change_position")
				&& Step.Position != TEXT("attack") && Step.Position != TEXT("defense"))
			{
				OutError = FString::Printf(TEXT("solution change_position step has invalid position '%s'."),
					*Step.Position);
				return false;
			}
			OutSolution.Add(MoveTemp(Step));
		}
		return true;
	}

	int32 PuzzleFindHandUid(const FDuelEngine& Engine, EDuelOwner Side, int32 CardId)
	{
		for (const FDuelCard& Card : Engine.GetSide(Side).Hand)
		{
			if (Card.Data.Id == CardId)
			{
				return Card.Uid;
			}
		}
		return 0;
	}

	int32 PuzzleFindMonsterUid(const FDuelEngine& Engine, EDuelOwner Side, int32 CardId,
		bool bRequireAttacker = false, const FString& Name = FString())
	{
		for (const FDuelCard& Card : Engine.GetSide(Side).Monsters)
		{
			if (!Card.IsValid() || (Name.IsEmpty() ? Card.Data.Id != CardId : Card.Data.Name != Name))
			{
				continue;
			}
			if (bRequireAttacker && Engine.GetAttackTargets(Card.Uid).Num() == 0)
			{
				continue;
			}
			return Card.Uid;
		}
		return 0;
	}

	int32 PuzzleFindSpellTrapUid(const FDuelEngine& Engine, EDuelOwner Side, int32 CardId, bool bFaceDown)
	{
		for (const FDuelCard& Card : Engine.GetSide(Side).Spells)
		{
			if (Card.IsValid() && Card.Data.Id == CardId && Card.bFaceUp != bFaceDown)
			{
				return Card.Uid;
			}
		}
		return 0;
	}

	/** The options that give this answer; empty when the question does not offer all of it. */
	TArray<int32> PuzzleMatchAnswer(const FDuelEngine& Duel, const FDuelChoiceRequest& Request, const TArray<FString>& Wanted)
	{
		TArray<int32> Ids;
		for (const FString& Item : Wanted)
		{
			const bool bFoe = Item.StartsWith(TEXT("foe:"));
			const FString Text = bFoe ? Item.RightChop(4) : Item;
			const int32 CardId = Text.IsNumeric() ? FCString::Atoi(*Text) : 0;
			const FDuelChoiceOption* Match = Request.Options.FindByPredicate([&](const FDuelChoiceOption& Option)
			{
				if (!Option.IsEnabled() || Ids.Contains(Option.Id)) return false;
				if (CardId <= 0) return Option.Label.Contains(Text);
				const FDuelCard* Card = Option.CardUid > 0 ? Duel.FindCard(Option.CardUid) : nullptr;
				return Card && Card->Data.Id == CardId && (!bFoe || Card->Controller == EDuelOwner::Opponent);
			});
			if (!Match) return TArray<int32>();
			Ids.Add(Match->Id);
		}
		return Ids.Num() >= Request.MinSelections && Ids.Num() <= FMath::Max(1, Request.MaxSelections) ? Ids : TArray<int32>();
	}

	bool PuzzleAutoAnswerChoices(FDuelEngine& Duel, int32 StepIndex, const TArray<TArray<FString>>& Answers, FString& OutError)
	{
		TArray<TArray<FString>> Left = Answers;
		// Choices can chain (an answered trigger may enqueue another request).
		// Drain the queue rather than assuming exactly one pending choice.
		constexpr int32 MaxResolvedChoices = 64;
		int32 ResolvedChoices = 0;
		while (Duel.HasPendingChoice())
		{
			FString ChoiceError;
			const FDuelChoiceRequest Request = *Duel.GetPendingChoice();
			const TArray<int32> Ids = FDAPuzzleRuntime::PickAnswer(Duel, Request, Left);
			if (Ids.Num() > 0 ? !Duel.AnswerChoice(Request.RequestId, Ids, ChoiceError) : !Duel.AutoAnswerPendingChoice(&ChoiceError))
			{
				OutError = StepIndex >= 0
					? FString::Printf(TEXT("step %d could not resolve a choice: %s"), StepIndex, *ChoiceError)
					: FString::Printf(TEXT("could not resolve a pending choice after the solution: %s"), *ChoiceError);
				return false;
			}
			if (++ResolvedChoices > MaxResolvedChoices)
			{
				OutError = StepIndex >= 0
					? FString::Printf(TEXT("step %d left more than %d chained choices unresolved."),
						StepIndex, MaxResolvedChoices)
					: FString::Printf(TEXT("solution left more than %d chained choices unresolved."),
						MaxResolvedChoices);
				return false;
			}
		}
		return true;
	}

	bool PuzzleExecuteStep(FDuelEngine& Duel, const FDAPuzzleSolutionStep& Step,
		int32 StepIndex, FDAPuzzleReplayResult& OutResult, FString& OutError)
	{
		if (Step.Action == TEXT("attack"))
		{
			if (Duel.GetPhase() != EDuelPhase::Battle)
			{
				Duel.EnterBattlePhase();
				// The opponent may answer the start of the Battle Phase.
				if (!PuzzleAutoAnswerChoices(Duel, StepIndex, Step.Choose, OutError)) return false;
			}
			const int32 AttackerUid = PuzzleFindMonsterUid(Duel, EDuelOwner::Player, Step.AttackerCardId, true, Step.AttackerName);
			if (AttackerUid == 0)
			{
				OutError = FString::Printf(TEXT("step %d: attacker card %d cannot attack."),
					StepIndex, Step.AttackerCardId);
				return false;
			}
			int32 TargetUid = 0;
			if (!Step.bTargetDirect && (Step.TargetCardId != 0 || !Step.TargetName.IsEmpty()))
			{
				TargetUid = PuzzleFindMonsterUid(Duel, EDuelOwner::Opponent, Step.TargetCardId, false, Step.TargetName);
				if (TargetUid == 0)
				{
					OutError = FString::Printf(TEXT("step %d: attack target card %d is not on the opponent's field."),
						StepIndex, Step.TargetCardId);
					return false;
				}
			}
			if (!Duel.Attack(AttackerUid, TargetUid, OutError))
			{
				OutError = FString::Printf(TEXT("step %d attack failed: %s"), StepIndex, *OutError);
				return false;
			}
			OutResult.StepLog.Add(FString::Printf(TEXT("attack card=%d target=%s"),
				Step.AttackerCardId, Step.bTargetDirect ? TEXT("direct") : *FString::FromInt(Step.TargetCardId)));
			return true;
		}

		if (Step.Action == TEXT("normal_summon") || Step.Action == TEXT("set_monster"))
		{
			const int32 SummonUid = PuzzleFindHandUid(Duel, EDuelOwner::Player, Step.CardId);
			if (SummonUid == 0)
			{
				OutError = FString::Printf(TEXT("step %d: summon card %d is not in hand."), StepIndex, Step.CardId);
				return false;
			}
			TArray<int32> TributeUids;
			TSet<int32> Used;
			for (int32 TributeId : Step.TributeCardIds)
			{
				int32 TributeUid = 0;
				for (const FDuelCard& Card : Duel.GetSide(EDuelOwner::Player).Monsters)
				{
					if (Card.IsValid() && Card.Data.Id == TributeId && !Used.Contains(Card.Uid))
					{
						TributeUid = Card.Uid;
						break;
					}
				}
				if (TributeUid == 0)
				{
					OutError = FString::Printf(TEXT("step %d: tribute card %d is not on the player's field."),
						StepIndex, TributeId);
					return false;
				}
				Used.Add(TributeUid);
				TributeUids.Add(TributeUid);
			}
			if (!Duel.NormalSummon(SummonUid, TributeUids, Step.Action == TEXT("set_monster"), OutError))
			{
				OutError = FString::Printf(TEXT("step %d summon failed: %s"), StepIndex, *OutError);
				return false;
			}
			OutResult.StepLog.Add(FString::Printf(TEXT("normal_summon card=%d tributes=%d"),
				Step.CardId, TributeUids.Num()));
			return true;
		}

		if (Step.Action == TEXT("activate_spell"))
		{
			int32 Uid = PuzzleFindHandUid(Duel, EDuelOwner::Player, Step.CardId);
			if (Uid == 0)
			{
				// A Set Quick-Play Spell.
				Uid = PuzzleFindSpellTrapUid(Duel, EDuelOwner::Player, Step.CardId, true);
				if (Uid != 0 && Duel.ActivateSetSpell(Uid, OutError)) return true;
			}
			if (Uid == 0)
			{
				OutError = FString::Printf(TEXT("step %d: spell card %d is not in hand."), StepIndex, Step.CardId);
				return false;
			}
			if (!(Duel.GetPhase() == EDuelPhase::Battle ? Duel.ActivateQuickPlayFromHand(Uid, OutError) : Duel.ActivateSpell(Uid, OutError)))
			{
				OutError = FString::Printf(TEXT("step %d spell activation failed: %s"), StepIndex, *OutError);
				return false;
			}
			OutResult.StepLog.Add(FString::Printf(TEXT("activate_spell card=%d"), Step.CardId));
			return true;
		}

		if (Step.Action == TEXT("set_spell_trap"))
		{
			const int32 Uid = PuzzleFindHandUid(Duel, EDuelOwner::Player, Step.CardId);
			if (Uid == 0)
			{
				OutError = FString::Printf(TEXT("step %d: set card %d is not in hand."), StepIndex, Step.CardId);
				return false;
			}
			if (!Duel.SetSpellTrap(Uid, OutError))
			{
				OutError = FString::Printf(TEXT("step %d set failed: %s"), StepIndex, *OutError);
				return false;
			}
			OutResult.StepLog.Add(FString::Printf(TEXT("set_spell_trap card=%d"), Step.CardId));
			return true;
		}

		if (Step.Action == TEXT("activate_trap"))
		{
			const int32 Uid = PuzzleFindSpellTrapUid(Duel, EDuelOwner::Player, Step.CardId, true);
			if (Uid == 0)
			{
				OutError = FString::Printf(TEXT("step %d: trap card %d is not Set."), StepIndex, Step.CardId);
				return false;
			}
			if (!Duel.ActivateSetTrap(Uid, OutError))
			{
				OutError = FString::Printf(TEXT("step %d trap activation failed: %s"), StepIndex, *OutError);
				return false;
			}
			OutResult.StepLog.Add(FString::Printf(TEXT("activate_trap card=%d"), Step.CardId));
			return true;
		}

		if (Step.Action == TEXT("change_position"))
		{
			const int32 Uid = PuzzleFindMonsterUid(Duel, EDuelOwner::Player, Step.CardId);
			if (Uid == 0)
			{
				OutError = FString::Printf(TEXT("step %d: position-change card %d is not on the player's field."),
					StepIndex, Step.CardId);
				return false;
			}
			if (!Duel.ChangePosition(Uid, OutError))
			{
				OutError = FString::Printf(TEXT("step %d position change failed: %s"), StepIndex, *OutError);
				return false;
			}
			const FDuelCard* Changed = Duel.FindMonster(Uid);
			const EDuelPosition Wanted = Step.Position == TEXT("defense") ? EDuelPosition::Defense : EDuelPosition::Attack;
			if (!Changed || Changed->Position != Wanted)
			{
				OutError = FString::Printf(TEXT("step %d did not reach the authored '%s' position."),
					StepIndex, *Step.Position);
				return false;
			}
			OutResult.StepLog.Add(FString::Printf(TEXT("change_position card=%d position=%s"),
				Step.CardId, *Step.Position));
			return true;
		}

		if (Step.Action == TEXT("main_phase_2"))
		{
			Duel.EndBattlePhase();
			return true;
		}

		if (Step.Action == TEXT("special_summon") || Step.Action == TEXT("flip_summon")
			|| Step.Action == TEXT("activate_effect") || Step.Action == TEXT("contact_fusion"))
		{
			// The first copy that can do it: on the field, face-up among the Spells, in the hand or the Graveyard.
			TArray<int32> Candidates;
			const FDuelSide& Side = Duel.GetSide(EDuelOwner::Player);
			auto Consider = [&Candidates, &Step](const TArray<FDuelCard>& Cards)
			{
				for (const FDuelCard& Card : Cards) if (Card.IsValid() && Card.Data.Id == Step.CardId) Candidates.Add(Card.Uid);
			};
			if (Step.Action == TEXT("special_summon")) Consider(Side.Hand);
			else
			{
				Consider(Side.Monsters);
				Consider(Side.Spells);
				if (Side.Field.IsValid() && Side.Field.Data.Id == Step.CardId) Candidates.Add(Side.Field.Uid);
				Consider(Side.Hand);
				Consider(Side.Graveyard);
			}
			FString Reason = TEXT("the card is not there");
			for (const int32 Uid : Candidates)
			{
				if (Step.Action == TEXT("special_summon") ? Duel.SpecialSummon(Uid, Reason)
					: Step.Action == TEXT("flip_summon") ? Duel.FlipSummon(Uid, Reason)
					: Step.Action == TEXT("contact_fusion") ? Duel.ContactFusion(Uid, Reason)
					: Duel.ActivateMonsterEffect(Uid, Reason))
				{
					OutResult.StepLog.Add(FString::Printf(TEXT("%s card=%d"), *Step.Action, Step.CardId));
					return true;
				}
			}
			OutError = FString::Printf(TEXT("step %d %s of card %d failed: %s"), StepIndex, *Step.Action, Step.CardId, *Reason);
			return false;
		}

		OutError = FString::Printf(TEXT("step %d uses unsupported action '%s'."), StepIndex, *Step.Action);
		return false;
	}

	int32 PuzzleCountValid(const TArray<FDuelCard>& Cards)
	{
		int32 Count = 0;
		for (const FDuelCard& Card : Cards)
		{
			if (Card.IsValid())
			{
				++Count;
			}
		}
		return Count;
	}

	int32 PuzzleCountSpellTraps(const FDuelSide& Side)
	{
		return PuzzleCountValid(Side.Spells) + (Side.Field.IsValid() ? 1 : 0);
	}
}

TArray<int32> FDAPuzzleRuntime::PickAnswer(const FDuelEngine& Duel, const FDuelChoiceRequest& Request, TArray<TArray<FString>>& Answers)
{
	for (int32 I = 0; I < Answers.Num(); ++I)
	{
		const TArray<int32> Ids = PuzzleMatchAnswer(Duel, Request, Answers[I]);
		if (Ids.Num() == 0) continue;
		Answers.RemoveAt(I);
		return Ids;
	}
	return PuzzleMatchAnswer(Duel, Request, { TEXT("Attack Position") });
}

bool FDAPuzzleRuntime::LoadPuzzleFile(const FString& Path, FDAPuzzleDefinition& OutPuzzle, FString& OutError)
{
	OutError.Reset();
	TSharedPtr<FJsonObject> Root;
	if (!PuzzleReadJsonFile(Path, Root, OutError))
	{
		return false;
	}

	FDAPuzzleDefinition Puzzle;
	Puzzle.Id = PuzzleReadString(Root, TEXT("id"));
	Puzzle.Title = PuzzleReadString(Root, TEXT("title"));
	Puzzle.Objective = PuzzleReadString(Root, TEXT("objective"));
	Puzzle.Opponent = PuzzleReadString(Root, TEXT("opponent"));
	Puzzle.Template = PuzzleReadString(Root, TEXT("template"));
	Puzzle.Level = PuzzleReadInt(Root, TEXT("level"));
	Puzzle.Seed = PuzzleReadInt(Root, TEXT("seed"));
	Puzzle.TurnLimit = PuzzleReadInt(Root, TEXT("turn_limit"));
	Puzzle.TimeLimitSeconds = PuzzleReadInt(Root, TEXT("time_limit"));
	Puzzle.bEngineReady = PuzzleReadBool(Root, TEXT("engine_ready"), false);
	if (const TSharedPtr<FJsonObject> Reward = PuzzleReadObject(Root, TEXT("reward")))
	{
		Puzzle.RewardDp = PuzzleReadInt(Reward, TEXT("dp"));
	}

	if (Puzzle.Id.IsEmpty())
	{
		OutError = FString::Printf(TEXT("%s has no puzzle id."), *Path);
		return false;
	}
	if (!PuzzleIdIsSafe(Puzzle.Id))
	{
		OutError = FString::Printf(TEXT("%s: puzzle id '%s' is not a plain file stem."), *Path, *Puzzle.Id);
		return false;
	}
	if (Puzzle.Level < 1 || Puzzle.Level > 5)
	{
		OutError = FString::Printf(TEXT("%s: level %d is outside 1-5."), *Puzzle.Id, Puzzle.Level);
		return false;
	}
	if (Puzzle.Objective.IsEmpty() || Puzzle.TurnLimit < 1 || Puzzle.TimeLimitSeconds < 10 || Puzzle.RewardDp < 0)
	{
		OutError = FString::Printf(TEXT("%s: objective/turn_limit/time_limit/reward are invalid."), *Puzzle.Id);
		return false;
	}

	if (!PuzzleReadSide(PuzzleReadObject(Root, TEXT("player")), TEXT("player"), Puzzle.PlayerLp,
			Puzzle.PlayerHand, Puzzle.PlayerDeck, Puzzle.PlayerGraveyard, Puzzle.PlayerExtra,
			Puzzle.PlayerField, OutError))
	{
		return false;
	}
	if (!PuzzleReadSide(PuzzleReadObject(Root, TEXT("opponent_state")), TEXT("opponent_state"), Puzzle.OpponentLp,
			Puzzle.OpponentHand, Puzzle.OpponentDeck, Puzzle.OpponentGraveyard, Puzzle.OpponentExtra,
			Puzzle.OpponentField, OutError))
	{
		return false;
	}

	const TArray<TSharedPtr<FJsonValue>>* SolutionValues = nullptr;
	if (!Root->TryGetArrayField(TEXT("solution"), SolutionValues)
		|| !PuzzleReadSolution(SolutionValues, Puzzle.Solution, OutError))
	{
		return false;
	}

	OutPuzzle = MoveTemp(Puzzle);
	return true;
}

bool FDAPuzzleRuntime::LoadPuzzleDirectory(const FString& Directory, TArray<FDAPuzzleDefinition>& OutPuzzles, FString& OutError)
{
	OutError.Reset();
	OutPuzzles.Reset();

	TArray<FString> Files;
	IFileManager::Get().FindFiles(Files, *FPaths::Combine(Directory, TEXT("P*.json")), true, false);
	Files.Sort();
	if (Files.Num() == 0)
	{
		OutError = FString::Printf(TEXT("No puzzle files found in '%s'."), *Directory);
		return false;
	}

	TArray<FDAPuzzleDefinition> Loaded;
	TSet<FString> SeenIds;
	Loaded.Reserve(Files.Num());
	for (const FString& File : Files)
	{
		FDAPuzzleDefinition Puzzle;
		if (!LoadPuzzleFile(FPaths::Combine(Directory, File), Puzzle, OutError))
		{
			return false;
		}
		const FString IdKey = Puzzle.Id.ToLower();
		if (SeenIds.Contains(IdKey))
		{
			OutError = FString::Printf(TEXT("Duplicate puzzle id '%s' in '%s'."), *Puzzle.Id, *File);
			return false;
		}
		SeenIds.Add(IdKey);
		Loaded.Add(MoveTemp(Puzzle));
	}
	OutPuzzles = MoveTemp(Loaded);
	return true;
}

bool FDAPuzzleRuntime::BuildScenario(const FDAPuzzleDefinition& Puzzle, FDuelScenario& OutScenario, FString& OutError)
{
	OutError.Reset();
	OutScenario = FDuelScenario();
	if (Puzzle.Id.IsEmpty())
	{
		OutError = TEXT("Puzzle has no id.");
		return false;
	}
	if (Puzzle.PlayerLp <= 0 || Puzzle.OpponentLp <= 0)
	{
		OutError = FString::Printf(TEXT("%s: both starting life totals must be positive."), *Puzzle.Id);
		return false;
	}
	if (Puzzle.TurnLimit < 1)
	{
		OutError = FString::Printf(TEXT("%s: turn_limit must be at least 1."), *Puzzle.Id);
		return false;
	}
	if (Puzzle.TimeLimitSeconds < 0)
	{
		OutError = FString::Printf(TEXT("%s: time_limit cannot be negative."), *Puzzle.Id);
		return false;
	}
	struct FCardListRef
	{
		const TArray<int32>* Cards = nullptr;
		const TCHAR* Label = TEXT("");
	};
	const FCardListRef CardLists[] = {
		{ &Puzzle.PlayerHand, TEXT("player.hand") },
		{ &Puzzle.PlayerDeck, TEXT("player.deck") },
		{ &Puzzle.PlayerGraveyard, TEXT("player.graveyard") },
		{ &Puzzle.PlayerExtra, TEXT("player.extra") },
		{ &Puzzle.OpponentHand, TEXT("opponent_state.hand") },
		{ &Puzzle.OpponentDeck, TEXT("opponent_state.deck") },
		{ &Puzzle.OpponentGraveyard, TEXT("opponent_state.graveyard") },
		{ &Puzzle.OpponentExtra, TEXT("opponent_state.extra") },
	};
	for (const FCardListRef& Entry : CardLists)
	{
		if (!PuzzleValidateCardIds(*Entry.Cards, Entry.Label, OutError))
		{
			return false;
		}
	}
	if (!PuzzleValidateField(Puzzle.PlayerField, TEXT("player.field"), OutError)
		|| !PuzzleValidateField(Puzzle.OpponentField, TEXT("opponent_state.field"), OutError))
	{
		return false;
	}

	OutScenario.Id = Puzzle.Id;
	OutScenario.Name = Puzzle.Title;
	OutScenario.OpponentId = Puzzle.Opponent;
	OutScenario.Objective = Puzzle.Objective;
	OutScenario.Mode = TEXT("puzzle");
	OutScenario.PlayerLp = Puzzle.PlayerLp;
	OutScenario.OpponentLp = Puzzle.OpponentLp;
	OutScenario.PlayerHand = Puzzle.PlayerHand;
	OutScenario.PlayerDeck = Puzzle.PlayerDeck;
	OutScenario.PlayerGraveyard = Puzzle.PlayerGraveyard;
	OutScenario.PlayerExtra = Puzzle.PlayerExtra;
	OutScenario.OpponentHand = Puzzle.OpponentHand;
	OutScenario.OpponentDeck = Puzzle.OpponentDeck;
	OutScenario.OpponentGraveyard = Puzzle.OpponentGraveyard;
	OutScenario.OpponentExtra = Puzzle.OpponentExtra;
	OutScenario.PlayerField = Puzzle.PlayerField;
	OutScenario.OpponentField = Puzzle.OpponentField;
	OutScenario.TurnLimit = Puzzle.TurnLimit;
	OutScenario.TimeLimitSeconds = static_cast<float>(Puzzle.TimeLimitSeconds);
	OutScenario.bPlayerGoesFirst = true;
	OutScenario.bDrawOnFirstTurn = false;
	OutScenario.bStartInMainPhase = true;
	OutScenario.Seed = Puzzle.Seed;
	return true;
}

bool FDAPuzzleRuntime::Replay(UCardDatabaseSubsystem* Database, const FDAPuzzleDefinition& Puzzle,
	FDAPuzzleReplayResult& OutResult, FString& OutError)
{
	OutResult = FDAPuzzleReplayResult();
	OutError.Reset();
	auto Fail = [&OutResult, &OutError](const FString& Message)
	{
		OutError = Message;
		OutResult.Error = Message;
		return false;
	};

	if (!Database)
	{
		return Fail(TEXT("A card database is required to replay puzzles."));
	}
	if (Puzzle.Solution.Num() == 0)
	{
		return Fail(FString::Printf(TEXT("%s: solution is empty."), *Puzzle.Id));
	}

	FDuelScenario Scenario;
	if (!BuildScenario(Puzzle, Scenario, OutError))
	{
		return Fail(OutError);
	}

	FDuelEngine Duel(Database, Puzzle.Seed);
	struct FKeepLog
	{
		const FDuelEngine& Duel;
		FDAPuzzleReplayResult& Result;
		~FKeepLog() { for (const FDuelLogEntry& Entry : Duel.GetLog()) Result.DuelLog.Add(Entry.Message); }
	} KeepLog{ Duel, OutResult };
	// Played the way the player plays it: every question is asked, and no Trap goes off by itself.
	if (!Duel.StartScenario(Scenario, OutError))
	{
		return Fail(FString::Printf(TEXT("start failed: %s"), *OutError));
	}
	OutResult.bStarted = true;
	OutResult.PlayerLp = Duel.GetSide(EDuelOwner::Player).LP;
	OutResult.OpponentLp = Duel.GetSide(EDuelOwner::Opponent).LP;
	OutResult.PlayerTurns = Duel.GetScenarioPlayerTurnsTaken();

	const FDuelScenario& Active = Duel.GetActiveScenario();
	if (Active.Id != Puzzle.Id || Active.Objective != Puzzle.Objective || Active.Seed != Puzzle.Seed
		|| Active.TurnLimit != Puzzle.TurnLimit || !FMath::IsNearlyEqual(Active.TimeLimitSeconds, (float)Puzzle.TimeLimitSeconds))
	{
		return Fail(TEXT("scenario metadata does not match the puzzle JSON."));
	}
	int32 ExpectedPlayerMonsters = 0;
	int32 ExpectedPlayerSpells = 0;
	int32 ExpectedOpponentMonsters = 0;
	int32 ExpectedOpponentSpells = 0;
	for (const FDuelScenarioCard& Card : Puzzle.PlayerField)
	{
		if (Card.Zone == EDuelZone::Monster)
		{
			++ExpectedPlayerMonsters;
		}
		else
		{
			++ExpectedPlayerSpells;
		}
	}
	for (const FDuelScenarioCard& Card : Puzzle.OpponentField)
	{
		if (Card.Zone == EDuelZone::Monster)
		{
			++ExpectedOpponentMonsters;
		}
		else
		{
			++ExpectedOpponentSpells;
		}
	}

	const FDuelSide& Player = Duel.GetSide(EDuelOwner::Player);
	const FDuelSide& Opponent = Duel.GetSide(EDuelOwner::Opponent);
	if (Player.LP != Puzzle.PlayerLp || Opponent.LP != Puzzle.OpponentLp
		|| Player.Hand.Num() != Puzzle.PlayerHand.Num()
		|| Opponent.Hand.Num() != Puzzle.OpponentHand.Num()
		|| Player.Deck.Num() != Puzzle.PlayerDeck.Num()
		|| Opponent.Deck.Num() != Puzzle.OpponentDeck.Num()
		|| Player.Graveyard.Num() != Puzzle.PlayerGraveyard.Num()
		|| Opponent.Graveyard.Num() != Puzzle.OpponentGraveyard.Num()
		|| Player.Extra.Num() != Puzzle.PlayerExtra.Num()
		|| Opponent.Extra.Num() != Puzzle.OpponentExtra.Num()
		|| PuzzleCountValid(Player.Monsters) != ExpectedPlayerMonsters
		|| PuzzleCountValid(Opponent.Monsters) != ExpectedOpponentMonsters
		|| PuzzleCountSpellTraps(Player) != ExpectedPlayerSpells
		|| PuzzleCountSpellTraps(Opponent) != ExpectedOpponentSpells)
	{
		return Fail(TEXT("starting board does not match the authored puzzle state."));
	}
	if (!PuzzleStartingFieldMatches(Player, Puzzle.PlayerField, TEXT("player.field"), OutError)
		|| !PuzzleStartingFieldMatches(Opponent, Puzzle.OpponentField, TEXT("opponent_state.field"), OutError))
	{
		return Fail(OutError);
	}
	if (Duel.GetScenarioPlayerTurnsTaken() != 1
		|| Duel.GetScenarioTurnsRemaining() != FMath::Max(0, Puzzle.TurnLimit - 1))
	{
		return Fail(TEXT("scenario turn counter is not in the authored first-turn state."));
	}
	if (Duel.CheckScenarioTimeout(FMath::Max(0.f, (float)Puzzle.TimeLimitSeconds - 0.5f)) || Duel.IsOver())
	{
		return Fail(TEXT("scenario timed out before the authored solution started."));
	}

	for (int32 StepIndex = 0; StepIndex < Puzzle.Solution.Num(); ++StepIndex)
	{
		if (!PuzzleExecuteStep(Duel, Puzzle.Solution[StepIndex], StepIndex, OutResult, OutError))
		{
			return Fail(OutError);
		}
		if (!PuzzleAutoAnswerChoices(Duel, StepIndex, Puzzle.Solution[StepIndex].Choose, OutError))
		{
			return Fail(OutError);
		}
		++OutResult.StepsExecuted;
		OutResult.PlayerLp = Duel.GetSide(EDuelOwner::Player).LP;
		OutResult.OpponentLp = Duel.GetSide(EDuelOwner::Opponent).LP;
		if (Duel.IsOver())
		{
			const bool bLastStep = StepIndex == Puzzle.Solution.Num() - 1;
			if (!bLastStep)
			{
				return Fail(FString::Printf(TEXT("duel ended after step %d, before the final authored step."), StepIndex));
			}
			break;
		}
	}

	if (!PuzzleAutoAnswerChoices(Duel, INDEX_NONE, TArray<TArray<FString>>(), OutError))
	{
		return Fail(OutError);
	}
	// A win is authoritative: alternate objectives (Exodia, deck-out, scenario
	// objective completion) end the duel without reducing the opponent to 0 LP.
	if (!Duel.IsOver() || Duel.GetWinner() != EDuelOwner::Player)
	{
		return Fail(FString::Printf(TEXT("solution did not win (phase %d, player LP %d, opponent LP %d)."),
			static_cast<int32>(Duel.GetPhase()), Duel.GetSide(EDuelOwner::Player).LP,
			Duel.GetSide(EDuelOwner::Opponent).LP));
	}

	OutResult.bWon = true;
	OutResult.PlayerLp = Duel.GetSide(EDuelOwner::Player).LP;
	OutResult.OpponentLp = Duel.GetSide(EDuelOwner::Opponent).LP;
	OutResult.PlayerTurns = Duel.GetScenarioPlayerTurnsTaken();
	return true;
}

bool FDAPuzzleRuntime::LoadPuzzleById(const FString& PuzzleId, FDAPuzzleDefinition& OutPuzzle, FString& OutError)
{
	OutError.Reset();
	if (PuzzleId.IsEmpty())
	{
		OutError = TEXT("Puzzle id is empty.");
		return false;
	}
	if (!PuzzleIdIsSafe(PuzzleId))
	{
		OutError = FString::Printf(TEXT("Puzzle id '%s' contains unsupported characters."), *PuzzleId);
		return false;
	}
	const FString Path = FPaths::Combine(FPaths::ProjectContentDir(), TEXT("Data/Puzzles"), PuzzleId + TEXT(".json"));
	return LoadPuzzleFile(Path, OutPuzzle, OutError);
}

bool FDAPuzzleRuntime::ReplayById(UCardDatabaseSubsystem* Database, const FString& PuzzleId,
	FDAPuzzleReplayResult& OutResult, FString& OutError)
{
	OutResult = FDAPuzzleReplayResult();
	OutError.Reset();
	auto Fail = [&OutResult, &OutError](const FString& Message)
	{
		OutError = Message;
		OutResult.Error = Message;
		return false;
	};
	FDAPuzzleDefinition Puzzle;
	if (!LoadPuzzleById(PuzzleId, Puzzle, OutError))
	{
		return Fail(OutError);
	}
	return Replay(Database, Puzzle, OutResult, OutError);
}
