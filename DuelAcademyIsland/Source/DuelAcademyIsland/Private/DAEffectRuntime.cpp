#include "DAEffectRuntime.h"

#include "DACardRecords.h"
#include "DAEffectScriptJson.h"
#include "DuelAcademyIsland.h"

#include "Dom/JsonObject.h"
#include "Dom/JsonValue.h"
#include "GenericPlatform/GenericPlatformFile.h"
#include "HAL/FileManager.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

using namespace DAEffectJson;

namespace
{
	/** Bounds for effect-driven event cascades so a trigger loop cannot stall a duel. */
	constexpr int32 MaxPendingEffectEvents = 64;
	constexpr int32 MaxEffectEventsPerCascade = 128;

	bool ScriptHasOperation(const FDEffectScript& Script, const TCHAR* Operation)
	{
		for (const TSharedPtr<FJsonObject>& Step : Script.Operations)
		{
			if (ReadString(Step, TEXT("op")) == Operation)
			{
				return true;
			}
		}
		return false;
	}

	/** Triggers that belong to the card the event happened to.  A script on a
	 *  different copy of the same card must not fire for another copy's event.
	 *  Spell/Trap field responses are still scanned (Bottomless, Sakuretsu). */
	bool IsSourceBoundTrigger(EDEffectTrigger Trigger)
	{
		switch (Trigger)
		{
		case EDEffectTrigger::OnSummon:
		case EDEffectTrigger::OnNormalSummon:
		case EDEffectTrigger::OnSpecialSummon:
		case EDEffectTrigger::OnFlipSummon:
		case EDEffectTrigger::OnFlip:
		case EDEffectTrigger::OnFusionSummon:
		case EDEffectTrigger::OnRitualSummon:
		case EDEffectTrigger::OnActivate:
		case EDEffectTrigger::OnChain:
		case EDEffectTrigger::OnAttackDeclared:
		case EDEffectTrigger::OnAttackTarget:
		case EDEffectTrigger::OnDamageStep:
		case EDEffectTrigger::OnDamageCalculated:
		case EDEffectTrigger::OnBattleDamage:
		case EDEffectTrigger::OnBattleDestroy:
		case EDEffectTrigger::OnBattleDestroyByAttacker:
		case EDEffectTrigger::OnDestroy:
		case EDEffectTrigger::OnSentToGraveyard:
		case EDEffectTrigger::OnRemovedFromField:
		case EDEffectTrigger::OnPositionChange:
		case EDEffectTrigger::OnTributeSummon:
		case EDEffectTrigger::InherentSummon:
			return true;
		default:
			return false;
		}
	}

	/** Triggers whose natural subject is the card they happened to.  A05's
	 *  scripts can opt into a field-wide scan with `field_scan: true` or
	 *  `event_source_is_self: false`. */
	bool IsSelfOnlyTrigger(EDEffectTrigger Trigger)
	{
		switch (Trigger)
		{
		case EDEffectTrigger::OnBattleDestroy:
		case EDEffectTrigger::OnSentToGraveyard:
		case EDEffectTrigger::OnTributeSummon:
		case EDEffectTrigger::OnPositionChange:
		case EDEffectTrigger::OnBattleDestroyByAttacker:
		case EDEffectTrigger::OnBattleDamage:
			return true;
		default:
			return false;
		}
	}

	bool IsSummonTrigger(EDEffectTrigger Trigger)
	{
		return Trigger == EDEffectTrigger::OnSummon
			|| Trigger == EDEffectTrigger::OnNormalSummon
			|| Trigger == EDEffectTrigger::OnSpecialSummon
			|| Trigger == EDEffectTrigger::OnFlipSummon;
	}

	bool ConditionRequestsFieldScan(const TSharedPtr<FJsonObject>& Condition)
	{
		if (!Condition.IsValid())
		{
			return false;
		}
		bool bValue = false;
		if (Condition->TryGetBoolField(TEXT("field_scan"), bValue) && bValue)
		{
			return true;
		}
		if (Condition->TryGetBoolField(TEXT("event_source_is_self"), bValue) && !bValue)
		{
			return true;
		}
		for (const TCHAR* Key : { TEXT("all"), TEXT("any") })
		{
			const TArray<TSharedPtr<FJsonValue>>* Values = nullptr;
			if (Condition->TryGetArrayField(Key, Values) && Values)
			{
				for (const TSharedPtr<FJsonValue>& Value : *Values)
				{
					if (Value.IsValid() && ConditionRequestsFieldScan(Value->AsObject()))
					{
						return true;
					}
				}
			}
		}
		const TSharedPtr<FJsonObject>* NotCondition = nullptr;
		if (Condition->TryGetObjectField(TEXT("not"), NotCondition) && NotCondition && NotCondition->IsValid())
		{
			if (ConditionRequestsFieldScan(*NotCondition))
			{
				return true;
			}
		}
		return false;
	}

	bool IsKnownOp(const FString& Op)
	{
		static const TSet<FString> Known = {
			TEXT("add_counter"), TEXT("allow_fusion"), TEXT("attack_directly"), TEXT("attack_lock"),
			TEXT("banish"), TEXT("battle_damage_zero"), TEXT("battle_damage_modifier"), TEXT("battle_position_lock"),
			TEXT("change_position"), TEXT("copy"), TEXT("declare_name"), TEXT("destroy"),
			TEXT("destruction_replacement"), TEXT("destroy_replace"), TEXT("discard"), TEXT("draw"),
			TEXT("equip"), TEXT("excavate"), TEXT("extra_attack"), TEXT("fusion"), TEXT("gain_lp"),
			TEXT("heal"), TEXT("inherent_special_summon"), TEXT("inflict_damage"), TEXT("lock_activation"),
			TEXT("look_at_deck"), TEXT("mill"), TEXT("modify_atk"), TEXT("modify_def"), TEXT("must_attack"),
			TEXT("negate"), TEXT("negate_activation"), TEXT("negate_attack"), TEXT("piercing"),
			TEXT("place_counter"), TEXT("prevent_battle_damage"), TEXT("redirect_attack"),
			TEXT("redirect_battle_damage"), TEXT("remove_counter"), TEXT("return_to_extra"),
			TEXT("return_to_hand"), TEXT("return_to_deck"), TEXT("reveal"), TEXT("ritual"),
			TEXT("roll_die"), TEXT("search"), TEXT("send_to_grave"), TEXT("send_to_graveyard"), TEXT("set"),
			TEXT("shuffle"), TEXT("skip_phase"), TEXT("special_summon"), TEXT("spirit_return"),
			TEXT("summon"), TEXT("summon_lock"), TEXT("take_control"), TEXT("control"), TEXT("toss_coin"),
			TEXT("union_equip"), TEXT("union_unequip"), TEXT("damage"),
			TEXT("none"), TEXT("pay_lp"), TEXT("skip_draw"), TEXT("destroy_at_end"), TEXT("end_battle_phase"), TEXT("summon_token"),
			TEXT("effect_damage_zero"), TEXT("attack_response_lock"), TEXT("summon_response_lock"),
			TEXT("attack_cost"), TEXT("shield_from_attacks"), TEXT("control_lock"), TEXT("negate_battle_victims"),
			TEXT("self_destruct"), TEXT("draw_lock"),
			TEXT("choose"), TEXT("declare"), TEXT("absorb"), TEXT("place_face_up"), TEXT("win_duel"),
			TEXT("win_countdown"), TEXT("banish_all"), TEXT("battle_phase_lock"), TEXT("modify_level"),
			TEXT("excavate_monster"), TEXT("offer_cards"), TEXT("swap_deck_and_graveyard"), TEXT("reset_duelists"),
			TEXT("set_type"), TEXT("set_attribute"), TEXT("extra_attributes"), TEXT("attack_in_defense"),
			TEXT("hand_play_cost"), TEXT("reveal_hand"), TEXT("no_face_down_monsters"), TEXT("tribute_lock"),
			TEXT("trap_haste"), TEXT("lock_card"), TEXT("battle_damage_as_effect"),
			TEXT("equip_to_attacker"), TEXT("skip_turn"), TEXT("peek_hand"), TEXT("recycle_monsters"), TEXT("tie"),
			TEXT("lock_zones"), TEXT("become_monster"), TEXT("dice_duel"), TEXT("zone_die"), TEXT("doom_battlers"),
			TEXT("offer_revival"), TEXT("tribute"),
			TEXT("must_target"), TEXT("share_battle_damage"), TEXT("grave_banish_lock")
		};
		return Known.Contains(Op);
	}

	bool IsKnownCostOp(const FString& Op)
	{
		static const TSet<FString> Known = {
			TEXT("pay_lp"), TEXT("discard"), TEXT("discard_random"), TEXT("tribute"),
			TEXT("send_to_graveyard"), TEXT("banish"), TEXT("return_to_hand"), TEXT("return_to_deck"),
			TEXT("reveal"), TEXT("mill"), TEXT("remove_counter"), TEXT("change_position"),
			TEXT("skip_draw"), TEXT("destroy_self"), TEXT("shuffle")
		};
		return Known.Contains(Op);
	}

	bool IsKnownTargetRef(const FString& Value)
	{
		static const TSet<FString> Known = {
			TEXT("$self"), TEXT("$target"), TEXT("$cost"), TEXT("$trigger"),
			TEXT("$attacker"), TEXT("$attack_target"), TEXT("$equipped"),
			TEXT("$battle_opponent"), TEXT("$last"), TEXT("$event_source"), TEXT("$tied")
		};
		return Known.Contains(Value);
	}

	bool IsKnownZone(const FString& Zone)
	{
		static const TSet<FString> Known = {
			TEXT("self"), TEXT("self_monster"), TEXT("self_spell_trap"), TEXT("self_field"),
			TEXT("self_hand"), TEXT("self_deck"), TEXT("self_graveyard"), TEXT("self_banished"),
			TEXT("self_extra"), TEXT("opponent"), TEXT("opponent_monster"), TEXT("opponent_spell_trap"),
			TEXT("opponent_field"), TEXT("opponent_hand"), TEXT("opponent_deck"), TEXT("opponent_graveyard"),
			TEXT("opponent_banished"), TEXT("opponent_extra"), TEXT("any_monster"), TEXT("any_spell_trap"),
			TEXT("all_monsters"), TEXT("all_spell_traps"), TEXT("all_cards"), TEXT("all_hands"),
			TEXT("attacking_monster"), TEXT("attack_target"), TEXT("trigger_source"), TEXT("chain_link"),
			TEXT("banished"), TEXT("graveyard"), TEXT("deck"), TEXT("hand"), TEXT("extra"),
			TEXT("deck_top"), TEXT("equipped_monster"), TEXT("self_all"), TEXT("opponent_all"),
			TEXT("all_cards_and_hands"), TEXT("self_hand_deck_graveyard"), TEXT("self_hand_deck"), TEXT("self_hand_deck_extra"),
			TEXT("self_field_cards"), TEXT("opponent_field_cards")
		};
		return Known.Contains(Zone);
	}

	bool IsKnownConditionKey(const FString& Key)
	{
		static const TSet<FString> Known = {
			TEXT("all"), TEXT("any"), TEXT("not"), TEXT("controller"), TEXT("face_up"),
			TEXT("position"), TEXT("zone"), TEXT("card_type"), TEXT("subtype"), TEXT("attribute"),
			TEXT("monster_type"), TEXT("level_min"), TEXT("level_max"), TEXT("atk_min"), TEXT("atk_max"),
			TEXT("def_min"), TEXT("def_max"), TEXT("name"), TEXT("name_contains"), TEXT("name_on_field"),
			TEXT("has_counter"), TEXT("lp_min"), TEXT("lp_max"), TEXT("hand_min"), TEXT("hand_max"),
			TEXT("field_spell"), TEXT("summon_type"), TEXT("reason"), TEXT("custom"),
			TEXT("turn"), TEXT("phase"), TEXT("count_zone"), TEXT("count_zones"), TEXT("count_filter"),
			TEXT("count_min"), TEXT("count_max"), TEXT("equipped_min"), TEXT("tribute_min"),
			TEXT("graveyard_min"), TEXT("banished_min"), TEXT("deck_min"), TEXT("extra_min"),
			TEXT("monster_min"), TEXT("spell_trap_min"), TEXT("damage_step"), TEXT("attack_direct"),
			TEXT("has_attacked"), TEXT("is_turn_player"), TEXT("event_source_is_self"), TEXT("field_scan"),
			TEXT("source"), TEXT("battle_opponent"), TEXT("is_self"), TEXT("level_is_roll"),
			TEXT("summoned_this_turn"), TEXT("monster_deficit_min"), TEXT("event_source"), TEXT("opponent_lp_max"),
			TEXT("ref"), TEXT("flip_effect"), TEXT("effect_monster"), TEXT("token"), TEXT("declared"),
			TEXT("lp_deficit_min"), TEXT("lp_lead_min"), TEXT("opponent_hand_min"), TEXT("opponent_hand_max"),
			TEXT("side_counters_min"), TEXT("holds_counters"), TEXT("special_summoned"), TEXT("same_name_min"),
			TEXT("summoned_by"), TEXT("battle_destroyed_this_turn"), TEXT("fusion_material")
		};
		return Known.Contains(Key);
	}

	bool IsKnownCustom(const FString& Custom)
	{
		return Custom == TEXT("sent_from_field_to_graveyard")
			|| Custom == TEXT("ignition_main_phase")
			|| Custom == TEXT("battle_involving_self")
			|| Custom == TEXT("damage_step")
			|| Custom == TEXT("inherent_summon")
			|| Custom == TEXT("opponent_activation")
			|| Custom == TEXT("attack_declared_against_controller")
			|| Custom == TEXT("self_attacking")
			|| Custom == TEXT("self_attacked")
			|| Custom == TEXT("attacker_atk_below_self_def")
			|| Custom == TEXT("damage_to_opponent")
			|| Custom == TEXT("damage_to_self")
			|| Custom == TEXT("equipped_dealt_damage")
			|| Custom == TEXT("first_of_draw")
			|| Custom == TEXT("lp_gain_by_self")
			|| Custom == TEXT("equipped_to_source")
			|| Custom == TEXT("sent_from_hand")
			|| Custom == TEXT("equipped_is_event_source")
			|| Custom == TEXT("discarded")
			|| Custom == TEXT("discarded_by_effect")
			|| Custom == TEXT("battle_kill_this_turn")
			|| Custom == TEXT("effect_damage_to_opponent")
			|| Custom == TEXT("returned_to_hand")
			|| Custom == TEXT("draw_phase")
			|| Custom == TEXT("attacker_loses_to_defender")
			|| Custom == TEXT("ritual_spell")
			|| Custom == TEXT("spirit_monster")
			|| Custom == TEXT("free_monster_zone")
			|| Custom == TEXT("two_free_monster_zones")
			|| Custom == TEXT("can_tribute")
			|| Custom == TEXT("tie_broken")
			|| Custom == TEXT("direct_damage_dealt")
			|| Custom == TEXT("heavy_battle_damage")
			|| Custom == TEXT("summoned_from_graveyard")
			|| Custom == TEXT("not_summoned_this_turn")
			|| Custom == TEXT("not_normal_summoned_this_turn");
	}

	bool ValidateConditionJson(const TSharedPtr<FJsonObject>& Condition, FString& OutError, int32 Depth = 0)
	{
		if (!Condition.IsValid())
		{
			return true;
		}
		if (Depth > 8)
		{
			OutError = TEXT("condition nesting is too deep");
			return false;
		}
		const TArray<TSharedPtr<FJsonValue>>* AllValues = nullptr;
		const TArray<TSharedPtr<FJsonValue>>* AnyValues = nullptr;
		Condition->TryGetArrayField(TEXT("all"), AllValues);
		Condition->TryGetArrayField(TEXT("any"), AnyValues);
		auto ValidateList = [&OutError, Depth](const TArray<TSharedPtr<FJsonValue>>* Values) -> bool
		{
			if (!Values)
			{
				return true;
			}
			for (const TSharedPtr<FJsonValue>& Value : *Values)
			{
				const TSharedPtr<FJsonObject> Child = Value.IsValid() ? Value->AsObject() : nullptr;
				if (!Child.IsValid())
				{
					OutError = TEXT("condition list contains a non-object entry");
					return false;
				}
				if (!ValidateConditionJson(Child, OutError, Depth + 1))
				{
					return false;
				}
			}
			return true;
		};
		if (!ValidateList(AllValues) || !ValidateList(AnyValues))
		{
			return false;
		}
		const TSharedPtr<FJsonObject>* NotCondition = nullptr;
		if (Condition->TryGetObjectField(TEXT("not"), NotCondition) && NotCondition && NotCondition->IsValid())
		{
			if (!ValidateConditionJson(*NotCondition, OutError, Depth + 1))
			{
				return false;
			}
		}
		for (const TCHAR* Key : { TEXT("count_filter"), TEXT("source"), TEXT("battle_opponent"), TEXT("event_source") })
		{
			const TSharedPtr<FJsonObject>* Nested = nullptr;
			if (Condition->TryGetObjectField(Key, Nested) && Nested && Nested->IsValid()
				&& !ValidateConditionJson(*Nested, OutError, Depth + 1))
			{
				return false;
			}
		}
		const TArray<TSharedPtr<FJsonValue>>* CountZones = nullptr;
		if (Condition->TryGetArrayField(TEXT("count_zones"), CountZones) && CountZones)
		{
			for (const TSharedPtr<FJsonValue>& Value : *CountZones)
			{
				if (!Value.IsValid() || !IsKnownZone(Value->AsString()))
				{
					OutError = FString::Printf(TEXT("unknown count zone '%s'"),
						Value.IsValid() ? *Value->AsString() : TEXT(""));
					return false;
				}
			}
		}
		for (const auto& Pair : Condition->Values)
		{
			const FString ConditionKey(*Pair.Key);
			if (!IsKnownConditionKey(ConditionKey))
			{
				OutError = FString::Printf(TEXT("unknown condition key '%s'"), *ConditionKey);
				return false;
			}
		}
		const FString Zone = ReadString(Condition, TEXT("zone"));
		if (!Zone.IsEmpty() && !IsKnownZone(Zone))
		{
			OutError = FString::Printf(TEXT("unknown condition zone '%s'"), *Zone);
			return false;
		}
		const FString Custom = ReadString(Condition, TEXT("custom"));
		if (!Custom.IsEmpty() && !IsKnownCustom(Custom))
		{
			OutError = FString::Printf(TEXT("unknown condition custom '%s'"), *Custom);
			return false;
		}
		return true;
	}

	bool ValidateTargetJson(const TSharedPtr<FJsonObject>& Target, FString& OutError)
	{
		if (!Target.IsValid())
		{
			return true;
		}
		const FString Zone = ReadString(Target, TEXT("zone"));
		if (Zone.IsEmpty() || !IsKnownZone(Zone))
		{
			OutError = FString::Printf(TEXT("unknown target zone '%s'"), *Zone);
			return false;
		}
		const TSharedPtr<FJsonObject>* Filter = nullptr;
		if (Target->TryGetObjectField(TEXT("filter"), Filter) && Filter && Filter->IsValid())
		{
			if (!ValidateConditionJson(*Filter, OutError))
			{
				return false;
			}
		}
		const TSharedPtr<FJsonObject>* Count = nullptr;
		if (Target->TryGetObjectField(TEXT("count"), Count) && Count && Count->IsValid())
		{
			for (const auto& Pair : (*Count)->Values)
			{
				if (Pair.Key != TEXT("min") && Pair.Key != TEXT("max"))
				{
					OutError = FString::Printf(TEXT("unknown target count key '%s'"), *FString(Pair.Key));
					return false;
				}
			}
		}
		return true;
	}

	bool ValidateOperationJsonArray(const TArray<TSharedPtr<FJsonValue>>& Values, FString& OutError, int32 Depth = 0)
	{
		if (Depth > 8)
		{
			OutError = TEXT("operation nesting is too deep");
			return false;
		}
		for (const TSharedPtr<FJsonValue>& OpValue : Values)
		{
			const TSharedPtr<FJsonObject> Op = OpValue.IsValid() ? OpValue->AsObject() : nullptr;
			if (!Op.IsValid())
			{
				OutError = TEXT("contains a non-object operation");
				return false;
			}
			const FString OpName = ReadString(Op, TEXT("op"));
			if (!IsKnownOp(OpName))
			{
				OutError = FString::Printf(TEXT("uses unknown operation '%s'"), *OpName);
				return false;
			}
			const TSharedPtr<FJsonObject>* OpTarget = nullptr;
			if (Op->TryGetObjectField(TEXT("target"), OpTarget) && OpTarget && OpTarget->IsValid())
			{
				if (!ValidateTargetJson(*OpTarget, OutError))
				{
					return false;
				}
			}
			else if (Op->HasField(TEXT("target")))
			{
				FString TargetRef;
				if (!Op->TryGetStringField(TEXT("target"), TargetRef) || !IsKnownTargetRef(TargetRef))
				{
					OutError = FString::Printf(TEXT("uses unknown target reference '%s'"), *TargetRef);
					return false;
				}
			}
			const TSharedPtr<FJsonObject>* IfLast = nullptr;
			if (Op->TryGetObjectField(TEXT("if_last"), IfLast) && IfLast && IfLast->IsValid()
				&& !ValidateConditionJson(*IfLast, OutError))
			{
				return false;
			}
			const FString StatSource = ReadString(Op, TEXT("of"));
			if (!StatSource.IsEmpty() && !IsKnownTargetRef(StatSource))
			{
				OutError = FString::Printf(TEXT("reads the stats of unknown reference '%s'"), *StatSource);
				return false;
			}
			const FString Destination = ReadString(Op, TEXT("destination"));
			if (!Destination.IsEmpty() && !IsKnownZone(Destination))
			{
				OutError = FString::Printf(TEXT("uses unknown destination '%s'"), *Destination);
				return false;
			}
			const TArray<TSharedPtr<FJsonValue>>* CountZones = nullptr;
			if (Op->TryGetArrayField(TEXT("count_zones"), CountZones) && CountZones)
			{
				for (const TSharedPtr<FJsonValue>& Value : *CountZones)
				{
					if (!Value.IsValid() || !IsKnownZone(Value->AsString()))
					{
						OutError = FString::Printf(TEXT("uses unknown count zone '%s'"),
							Value.IsValid() ? *Value->AsString() : TEXT(""));
						return false;
					}
				}
			}
			const TArray<TSharedPtr<FJsonValue>>* Options = nullptr;
			if (OpName == TEXT("choose") && (!Op->TryGetArrayField(TEXT("options"), Options) || !Options || Options->Num() == 0))
			{
				OutError = TEXT("offers a choice without options");
				return false;
			}
			for (int32 I = 0; Options && I < Options->Num(); ++I)
			{
				const TSharedPtr<FJsonObject> Option = (*Options)[I].IsValid() ? (*Options)[I]->AsObject() : nullptr;
				const TArray<TSharedPtr<FJsonValue>>* Steps = nullptr;
				const TSharedPtr<FJsonObject>* When = nullptr;
				if (!Option.IsValid() || ReadString(Option, TEXT("label")).IsEmpty()
					|| !Option->TryGetArrayField(TEXT("operations"), Steps) || !Steps)
				{
					OutError = TEXT("offers an option without a label or operations");
					return false;
				}
				if (!ValidateOperationJsonArray(*Steps, OutError, Depth + 1)
					|| (Option->TryGetObjectField(TEXT("condition"), When) && When && !ValidateConditionJson(*When, OutError)))
				{
					return false;
				}
			}
			for (const TCHAR* BranchKey : { TEXT("success_operations"), TEXT("failure_operations") })
			{
				const TArray<TSharedPtr<FJsonValue>>* Branch = nullptr;
				if (!Op->HasField(BranchKey))
				{
					continue;
				}
				if (!Op->TryGetArrayField(BranchKey, Branch) || !Branch)
				{
					OutError = FString::Printf(TEXT("uses a non-array %s"), BranchKey);
					return false;
				}
				if (!ValidateOperationJsonArray(*Branch, OutError, Depth + 1))
				{
					return false;
				}
			}
		}
		return true;
	}

	bool IsFieldZoneString(const FString& Zone)
	{
		return Zone.Contains(TEXT("monster")) || Zone.Contains(TEXT("spell_trap"))
			|| Zone.Contains(TEXT("field")) || Zone == TEXT("self") || Zone == TEXT("opponent");
	}

	bool IsGraveyardZoneString(const FString& Zone)
	{
		return Zone == TEXT("self_graveyard") || Zone == TEXT("opponent_graveyard");
	}

	/** Changes when a script is added, removed or saved.  Only the editor looks: the files of a packaged game never change. */
	uint32 ScriptFolderStamp(const FString& Directory)
	{
		uint32 Stamp = 0;
		if (GIsEditor)
		{
			IFileManager::Get().IterateDirectoryStat(*Directory, [&Stamp](const TCHAR* Name, const FFileStatData& File)
			{
				Stamp += HashCombine(GetTypeHash(FString(Name)), GetTypeHash(File.ModificationTime.GetTicks() ^ File.FileSize));
				return true;
			});
		}
		return Stamp;
	}
}

FDAEffectRuntime::FDAEffectRuntime(FDuelEngine* InEngine)
	: Engine(InEngine)
	, ScriptsByCard(MakeShared<FDEffectScriptMap>())
{
}

FDAEffectRuntime::~FDAEffectRuntime() = default;

bool FDAEffectRuntime::LoadDefaultScripts(FString& OutError)
{
	// Reading and checking several hundred files takes long enough to be seen when a duel starts, and they are the same
	// for every duel: the first one loads them, the others share the result, which nothing changes afterwards.
	struct FShippedScripts
	{
		FString Directory;
		uint32 Stamp = 0;
		TSharedPtr<const FDEffectScriptMap> Scripts;
		FString Error;
		bool bComplete = false;
	};
	static FShippedScripts Shipped;
	check(IsInGameThread());

	const FString Directory = FPaths::ProjectContentDir() / TEXT("Data/Effects/scripts");
	const uint32 Stamp = ScriptFolderStamp(Directory);
	if (!Shipped.Scripts.IsValid() || Shipped.Stamp != Stamp || Shipped.Directory != Directory)
	{
		if (!FPaths::DirectoryExists(Directory))
		{
			OutError = FString::Printf(TEXT("Effect script directory '%s' does not exist."), *Directory);
			return false;
		}
		// In a running game one bad file must only cost that one card its effect, not
		// every scripted card in the duel.
		TArray<FString> Files;
		IFileManager::Get().FindFiles(Files, *(Directory / TEXT("*.json")), true, false);
		Files.Sort();
		const TSharedRef<FDEffectScriptMap> Loaded = MakeShared<FDEffectScriptMap>();
		FString Errors;
		for (const FString& File : Files)
		{
			FString JsonText;
			FString FileError;
			if (!FFileHelper::LoadFileToString(JsonText, *(Directory / File)))
			{
				FileError = TEXT("could not be read");
			}
			else if (ParseScripts(JsonText, *Loaded, FileError))
			{
				continue;
			}
			Errors += FString::Printf(TEXT("%s%s: %s"), Errors.IsEmpty() ? TEXT("") : TEXT("; "), *File, *FileError);
		}
		if (Loaded->Num() == 0)
		{
			OutError = Files.Num() > 0 ? Errors : FString::Printf(TEXT("No effect scripts found in '%s'."), *Directory);
			return false;
		}
		Shipped.Directory = Directory;
		Shipped.Stamp = Stamp;
		Shipped.Scripts = Loaded;
		Shipped.Error = Errors;
		Shipped.bComplete = Errors.IsEmpty();
	}
	ScriptsByCard = Shipped.Scripts.ToSharedRef();
	OutError = Shipped.Error;
	return Shipped.bComplete;
}

bool FDAEffectRuntime::LoadScriptsFromDirectory(const FString& Directory, FString& OutError)
{
	TArray<FString> Files;
	IFileManager::Get().FindFiles(Files, *(Directory / TEXT("*.json")), true, false);
	Files.Sort();
	if (Files.Num() == 0)
	{
		OutError = FString::Printf(TEXT("No effect scripts found in '%s'."), *Directory);
		return false;
	}

	// A public reload must not leave a partially loaded directory behind when a
	// later file fails validation, so the copy only takes over at the end.
	const TSharedRef<FDEffectScriptMap> Extended = MakeShared<FDEffectScriptMap>(*ScriptsByCard);
	for (const FString& File : Files)
	{
		FString JsonText;
		const FString Path = Directory / File;
		if (!FFileHelper::LoadFileToString(JsonText, *Path))
		{
			OutError = FString::Printf(TEXT("Could not read effect script '%s'."), *Path);
			return false;
		}
		if (!ParseScripts(JsonText, *Extended, OutError))
		{
			OutError = FString::Printf(TEXT("%s: %s"), *Path, *OutError);
			return false;
		}
	}
	ScriptsByCard = Extended;
	return true;
}

bool FDAEffectRuntime::LoadScriptJsonText(const FString& JsonText, FString& OutError)
{
	const TSharedRef<FDEffectScriptMap> Extended = MakeShared<FDEffectScriptMap>(*ScriptsByCard);
	if (!ParseScripts(JsonText, *Extended, OutError))
	{
		return false;
	}
	ScriptsByCard = Extended;
	return true;
}

bool FDAEffectRuntime::ParseScripts(const FString& JsonText, FDEffectScriptMap& InOutScripts, FString& OutError) const
{
	TSharedPtr<FJsonValue> RootValue;
	const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(JsonText);
	if (!FJsonSerializer::Deserialize(Reader, RootValue) || !RootValue.IsValid())
	{
		OutError = TEXT("Effect script JSON could not be parsed.");
		return false;
	}
	const TSharedPtr<FJsonObject> Root = RootValue->AsObject();
	if (!Root.IsValid())
	{
		OutError = TEXT("Effect script root must be an object.");
		return false;
	}

	const int32 CardId = ReadInt(Root, TEXT("card_id"), 0);
	if (CardId <= 0)
	{
		OutError = TEXT("Effect script has no valid card_id.");
		return false;
	}
	const TArray<TSharedPtr<FJsonValue>>* ScriptValues = nullptr;
	if (!Root->TryGetArrayField(TEXT("scripts"), ScriptValues) || !ScriptValues)
	{
		OutError = FString::Printf(TEXT("Card %d has no scripts array."), CardId);
		return false;
	}

	TArray<FDEffectScript> Parsed;
	for (const TSharedPtr<FJsonValue>& Value : *ScriptValues)
	{
		const TSharedPtr<FJsonObject> Object = Value.IsValid() ? Value->AsObject() : nullptr;
		if (!Object.IsValid())
		{
			OutError = FString::Printf(TEXT("Card %d contains a non-object script."), CardId);
			return false;
		}

		FDEffectScript Script;
		Script.CardId = CardId;
		Script.Id = ReadString(Object, TEXT("id"));
		Script.Trigger = TriggerFromString(ReadString(Object, TEXT("trigger")));
		if (Script.Id.IsEmpty() || Script.Trigger == EDEffectTrigger::None)
		{
			OutError = FString::Printf(TEXT("Card %d has a script with a missing id or unknown trigger."), CardId);
			return false;
		}

		const TSharedPtr<FJsonObject>* Condition = nullptr;
		if (Object->HasField(TEXT("condition")))
		{
			if (!Object->TryGetObjectField(TEXT("condition"), Condition) || !Condition || !Condition->IsValid())
			{
				OutError = FString::Printf(TEXT("Card %d script '%s' has a non-object condition."), CardId, *Script.Id);
				return false;
			}
			Script.Condition = *Condition;
			if (!ValidateConditionJson(Script.Condition, OutError))
			{
				OutError = FString::Printf(TEXT("Card %d script '%s': %s"), CardId, *Script.Id, *OutError);
				return false;
			}
		}
		const TSharedPtr<FJsonObject>* Target = nullptr;
		if (Object->HasField(TEXT("target")))
		{
			if (!Object->TryGetObjectField(TEXT("target"), Target) || !Target || !Target->IsValid())
			{
				OutError = FString::Printf(TEXT("Card %d script '%s' has a non-object target."), CardId, *Script.Id);
				return false;
			}
			Script.Target = *Target;
			if (!ValidateTargetJson(Script.Target, OutError))
			{
				OutError = FString::Printf(TEXT("Card %d script '%s': %s"), CardId, *Script.Id, *OutError);
				return false;
			}
		}

		const TArray<TSharedPtr<FJsonValue>>* Costs = nullptr;
		if (Object->HasField(TEXT("cost")))
		{
			if (!Object->TryGetArrayField(TEXT("cost"), Costs) || !Costs)
			{
				OutError = FString::Printf(TEXT("Card %d script '%s' has a non-array cost."), CardId, *Script.Id);
				return false;
			}
			for (const TSharedPtr<FJsonValue>& CostValue : *Costs)
			{
				const TSharedPtr<FJsonObject> Cost = CostValue.IsValid() ? CostValue->AsObject() : nullptr;
				if (!Cost.IsValid())
				{
					OutError = FString::Printf(TEXT("Card %d script '%s' contains a non-object cost."), CardId, *Script.Id);
					return false;
				}
				const FString CostOp = ReadString(Cost, TEXT("op"));
				if (!IsKnownCostOp(CostOp))
				{
					OutError = FString::Printf(TEXT("Card %d script '%s' uses unknown cost op '%s'."), CardId, *Script.Id, *CostOp);
					return false;
				}
				const TSharedPtr<FJsonObject>* CostTarget = nullptr;
				if (Cost->HasField(TEXT("target")))
				{
					if (Cost->TryGetObjectField(TEXT("target"), CostTarget) && CostTarget && CostTarget->IsValid())
					{
						if (!ValidateTargetJson(*CostTarget, OutError))
						{
							return false;
						}
					}
					else
					{
						FString CostTargetRef;
						if (!Cost->TryGetStringField(TEXT("target"), CostTargetRef) || !IsKnownTargetRef(CostTargetRef))
						{
							OutError = FString::Printf(TEXT("Card %d script '%s' uses unknown cost target reference '%s'."),
								CardId, *Script.Id, *CostTargetRef);
							return false;
						}
					}
				}
				const FString CostZone = ReadString(Cost, TEXT("zone"));
				if (!CostZone.IsEmpty() && !IsKnownZone(CostZone))
				{
					OutError = FString::Printf(TEXT("Card %d script '%s' uses unknown cost zone '%s'."), CardId, *Script.Id, *CostZone);
					return false;
				}
				Script.Costs.Add(Cost);
			}
		}

		const TArray<TSharedPtr<FJsonValue>>* Operations = nullptr;
		if (!Object->TryGetArrayField(TEXT("operations"), Operations) || !Operations || Operations->Num() == 0)
		{
			OutError = FString::Printf(TEXT("Card %d script '%s' has no operations."), CardId, *Script.Id);
			return false;
		}
		for (const TSharedPtr<FJsonValue>& OpValue : *Operations)
		{
			const TSharedPtr<FJsonObject> Op = OpValue.IsValid() ? OpValue->AsObject() : nullptr;
			if (!Op.IsValid())
			{
				OutError = FString::Printf(TEXT("Card %d script '%s' contains a non-object operation."), CardId, *Script.Id);
				return false;
			}
		}
		if (!ValidateOperationJsonArray(*Operations, OutError))
		{
			OutError = FString::Printf(TEXT("Card %d script '%s' %s."), CardId, *Script.Id, *OutError);
			return false;
		}
		for (const TSharedPtr<FJsonValue>& OpValue : *Operations)
		{
			Script.Operations.Add(OpValue->AsObject());
		}

		Script.Duration = ReadString(Object, TEXT("duration"), TEXT("instant"));
		Script.bOptional = ReadBool(Object, TEXT("optional"), false);
		Script.SpellSpeed = FMath::Clamp(ReadInt(Object, TEXT("spell_speed"), 1), 1, 3);
		bool bOnce = false;
		if (Object->TryGetBoolField(TEXT("once_per_turn"), bOnce))
		{
			Script.bOncePerTurn = bOnce;
		}
		else
		{
			FString OnceValue;
			if (Object->TryGetStringField(TEXT("once_per_turn"), OnceValue))
			{
				if (OnceValue == TEXT("duel"))
				{
					Script.bOncePerDuel = true;
				}
				else
				{
					OutError = FString::Printf(TEXT("Card %d script '%s' has invalid once_per_turn '%s'."),
						CardId, *Script.Id, *OnceValue);
					return false;
				}
			}
			else if (Object->HasField(TEXT("once_per_turn")))
			{
				OutError = FString::Printf(TEXT("Card %d script '%s' has a non-bool once_per_turn."), CardId, *Script.Id);
				return false;
			}
		}
		Script.SourceText = ReadString(Object, TEXT("source_text"));
		Parsed.Add(Script);
	}

	if (Parsed.Num() == 0)
	{
		OutError = FString::Printf(TEXT("Card %d has an empty scripts array."), CardId);
		return false;
	}
	const TArray<FDEffectScript>* ExistingScripts = InOutScripts.Find(CardId);
	TSet<FString> NewIds;
	for (const FDEffectScript& Script : Parsed)
	{
		// Reloading the same file must not register every trigger twice.
		if (NewIds.Contains(Script.Id)
			|| (ExistingScripts && ExistingScripts->ContainsByPredicate([&Script](const FDEffectScript& Loaded)
			{
				return Loaded.Id == Script.Id;
			})))
		{
			OutError = FString::Printf(TEXT("Card %d has duplicate script id '%s'."), CardId, *Script.Id);
			return false;
		}
		NewIds.Add(Script.Id);
	}
	InOutScripts.FindOrAdd(CardId).Append(MoveTemp(Parsed));
	return true;
}

void FDAEffectRuntime::ResetForNewDuel()
{
	DeferredResponses.Reset();
	bForceDeferredStart = false;
	UsedThisTurn.Reset();
	PaidActivations.Reset();
	UsedThisDuel.Reset();
	Counters.Reset();
	LingeringModifiers.Reset();
	ContinuousAtkModifiers.Reset();
	ContinuousDefModifiers.Reset();
	AllowedFusionTypes.Reset();
	RedirectBattleDamageUids.Reset();
	PreventBattleDamageSides.Reset();
	BattleDamageZeroUids.Reset();
	BattleDamageMultipliers.Reset();
	DepartedCounters.Reset();
	ContinuousBattleDamageMultipliers.Reset();
	CannotAttackUids.Reset();
	CannotAttackUidsThisTurn.Reset();
	MustAttackUids.Reset();
	DirectAttackAllowedUids.Reset();
	DirectAttackForbiddenUids.Reset();
	PiercingUids.Reset();
	ExtraAttackUids.Reset();
	CannotChangePositionUids.Reset();
	EndBattleDefenseUids.Reset();
	PositionLockUntilTurn.Reset();
	BattleKills.Reset();
	PreventDestructionUids.Reset();
	PreventBattleDestructionUids.Reset();
	BanishInsteadOfGraveUids.Reset();
	SpiritReturnUids.Reset();
	ControlReturnUids.Reset();
	EndPhaseDepartures.Reset();
	EndPhaseDestroyUids.Reset();
	DeclaredValues.Reset();
	ContinuousLevelModifiers.Reset();
	bGraveyardSealed = false;
	bBattlePhaseLocked = false;
	bSpellEffectsNegated = false;
	bFlipEffectsNegated = false;
	ReferenceCard = FDuelCard();
	ContinuousCannotAttackUids.Reset();
	ContinuousMustAttackUids.Reset();
	ContinuousDirectAttackAllowedUids.Reset();
	ContinuousDirectAttackForbiddenUids.Reset();
	ContinuousPiercingUids.Reset();
	ContinuousExtraAttackUids.Reset();
	ContinuousCannotChangePositionUids.Reset();
	ContinuousPreventDestructionUids.Reset();
	ContinuousPreventBattleDestructionUids.Reset();
	ContinuousBanishInsteadOfGraveUids.Reset();
	ContinuousSpiritReturnUids.Reset();
	CannotAttackSidesThisTurn.Reset();
	CannotAttackDirectlySidesThisTurn.Reset();
	MaxAttackersPerSide.Reset();
	MaxAttackersThisTurn.Reset();
	SummonLocks.Reset();
	ContinuousSummonLocks.Reset();
	DamageStepProtectedUids.Reset();
	UsedBattleProtectionUids.Reset();
	NegatedUids.Reset();
	EndPhaseDestroyUids.Reset();
	AttackLockUntilTurn.Reset();
	DelayedDestroys.Reset();
	DoomBattlerUids.Reset();
	ResetContinuousMarks();
	LastMovedUid = 0;
	LastRandomResult = 0;
	LastRandomResults.Reset();
	bTrapActivationLocked = false;
	bTrapEffectNegated = false;
	bSpellActivationLocked = false;
	bMonsterEffectLocked = false;
	bAttackNegated = false;
	bExecuting = false;
	bRecomputing = false;
	bDispatchingEvents = false;
	bEventBudgetWarned = false;
	PendingEvents.Reset();
	PromptCount = 0;
	ExecutedScripts = 0;
	FailedScripts = 0;
	ExecutedScriptIds.Reset();
}

void FDAEffectRuntime::ResetContinuousMarks()
{
	BattleOncePerTurnUids.Reset();
	AttackResponseLockUids.Reset();
	SummonResponseLockUids.Reset();
	ShieldedFromAttackUids.Reset();
	ControlLockUids.Reset();
	NegateVictimUids.Reset();
	NegateFlipVictimUids.Reset();
	SelfDestructUids.Reset();
	DrawLockSides.Reset();
	AttackLpCosts.Reset();
	AttackTributeCosts.Reset();
	PreventEffectDamageSides.Reset();
	TrapLockSides.Reset();
	SpellLockSides.Reset();
	QuickPlayLockSides.Reset();
	bTributeLocked = false;
	bFaceDownSetLocked = false;
	bTurnPlayerHandRevealed = false;
	HandPlayCost = 0;
	RevealedHandSides.Reset();
	TrapHasteSides.Reset();
	DefenseAttackUids.Reset();
	EffectDamageUids.Reset();
	LockedCardNames.Reset();
	RequiredTargets.Reset();
	ShareDamageUids.Reset();
	SpellTrapProofUids.Reset();
	GraveBanishLockSides.Reset();
}

void FDAEffectRuntime::ResetTestStats()
{
	PromptCount = 0;
	ExecutedScripts = 0;
	FailedScripts = 0;
	ExecutedScriptIds.Reset();
}

int32 FDAEffectRuntime::GetLoadedScriptCount() const
{
	int32 Count = 0;
	for (const TPair<int32, TArray<FDEffectScript>>& Pair : *ScriptsByCard)
	{
		Count += Pair.Value.Num();
	}
	return Count;
}

int32 FDAEffectRuntime::GetScriptCount(int32 CardId) const
{
	const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(CardId);
	return Scripts ? Scripts->Num() : 0;
}

FString FDAEffectRuntime::GetScriptId(int32 CardId, int32 ScriptIndex) const
{
	const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(CardId);
	return Scripts && Scripts->IsValidIndex(ScriptIndex) ? (*Scripts)[ScriptIndex].Id : FString();
}

EDEffectTrigger FDAEffectRuntime::GetScriptTrigger(int32 CardId, int32 ScriptIndex) const
{
	const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(CardId);
	return Scripts && Scripts->IsValidIndex(ScriptIndex) ? (*Scripts)[ScriptIndex].Trigger : EDEffectTrigger::None;
}

FString FDAEffectRuntime::TriggerToString(EDEffectTrigger Trigger) const
{
	switch (Trigger)
	{
	case EDEffectTrigger::OnDuelStart: return TEXT("on_duel_start");
	case EDEffectTrigger::OnTurnStart: return TEXT("on_turn_start");
	case EDEffectTrigger::OnTurnEnd: return TEXT("on_turn_end");
	case EDEffectTrigger::OnActivate: return TEXT("on_activate");
	case EDEffectTrigger::OnNormalSummon: return TEXT("on_normal_summon");
	case EDEffectTrigger::OnSpecialSummon: return TEXT("on_special_summon");
	case EDEffectTrigger::OnFlipSummon: return TEXT("on_flip_summon");
	case EDEffectTrigger::OnSummon: return TEXT("on_summon");
	case EDEffectTrigger::OnFlip: return TEXT("on_flip");
	case EDEffectTrigger::OnBattleStart: return TEXT("on_battle_start");
	case EDEffectTrigger::OnAttackDeclared: return TEXT("on_attack_declared");
	case EDEffectTrigger::OnAttackTarget: return TEXT("on_attack_target");
	case EDEffectTrigger::OnDamageStep: return TEXT("on_damage_step");
	case EDEffectTrigger::OnDamageCalculated: return TEXT("on_damage_calculated");
	case EDEffectTrigger::OnDamageStepEnd: return TEXT("on_damage_step_end");
	case EDEffectTrigger::OnLpGain: return TEXT("on_lp_gain");
	case EDEffectTrigger::OnDamageTaken: return TEXT("on_damage_taken");
	case EDEffectTrigger::OnSpellActivated: return TEXT("on_spell_activated");
	case EDEffectTrigger::OnTrapActivated: return TEXT("on_trap_activated");
	case EDEffectTrigger::OnBanished: return TEXT("on_banished");
	case EDEffectTrigger::OnEquip: return TEXT("on_equip");
	case EDEffectTrigger::OnBattleDamage: return TEXT("on_battle_damage");
	case EDEffectTrigger::OnBattleDestroy: return TEXT("on_battle_destroy");
	case EDEffectTrigger::OnBattleDestroyByAttacker: return TEXT("on_battle_destroy_by_attacker");
	case EDEffectTrigger::OnDestroy: return TEXT("on_destroy");
	case EDEffectTrigger::OnSentToGraveyard: return TEXT("on_sent_to_graveyard");
	case EDEffectTrigger::OnRemovedFromField: return TEXT("on_removed_from_field");
	case EDEffectTrigger::OnPositionChange: return TEXT("on_position_change");
	case EDEffectTrigger::OnDraw: return TEXT("on_draw");
	case EDEffectTrigger::OnStandby: return TEXT("on_standby");
	case EDEffectTrigger::OnSet: return TEXT("on_set");
	case EDEffectTrigger::OnMain: return TEXT("on_main");
	case EDEffectTrigger::OnEnd: return TEXT("on_end");
	case EDEffectTrigger::OnChain: return TEXT("on_chain");
	case EDEffectTrigger::OnRitualSummon: return TEXT("on_ritual_summon");
	case EDEffectTrigger::OnFusionSummon: return TEXT("on_fusion_summon");
	case EDEffectTrigger::OnTributeSummon: return TEXT("on_tribute_summon");
	case EDEffectTrigger::InherentSummon: return TEXT("inherent_summon");
	case EDEffectTrigger::Continuous: return TEXT("continuous");
	case EDEffectTrigger::EquipContinuous: return TEXT("equip_continuous");
	case EDEffectTrigger::FieldContinuous: return TEXT("field_continuous");
	case EDEffectTrigger::Manual: return TEXT("manual");
	default: return TEXT("none");
	}
}

EDEffectTrigger FDAEffectRuntime::TriggerFromString(const FString& Value) const
{
	static const TMap<FString, EDEffectTrigger> Triggers = {
		{ TEXT("on_duel_start"), EDEffectTrigger::OnDuelStart },
		{ TEXT("on_turn_start"), EDEffectTrigger::OnTurnStart },
		{ TEXT("on_turn_end"), EDEffectTrigger::OnTurnEnd },
		{ TEXT("on_activate"), EDEffectTrigger::OnActivate },
		{ TEXT("on_normal_summon"), EDEffectTrigger::OnNormalSummon },
		{ TEXT("on_special_summon"), EDEffectTrigger::OnSpecialSummon },
		{ TEXT("on_flip_summon"), EDEffectTrigger::OnFlipSummon },
		{ TEXT("on_summon"), EDEffectTrigger::OnSummon },
		{ TEXT("on_flip"), EDEffectTrigger::OnFlip },
		{ TEXT("on_battle_start"), EDEffectTrigger::OnBattleStart },
		{ TEXT("on_attack_declared"), EDEffectTrigger::OnAttackDeclared },
		{ TEXT("on_attack_target"), EDEffectTrigger::OnAttackTarget },
		{ TEXT("on_damage_step"), EDEffectTrigger::OnDamageStep },
		{ TEXT("on_damage_calculated"), EDEffectTrigger::OnDamageCalculated },
		{ TEXT("on_damage_step_end"), EDEffectTrigger::OnDamageStepEnd },
		{ TEXT("on_lp_gain"), EDEffectTrigger::OnLpGain },
		{ TEXT("on_damage_taken"), EDEffectTrigger::OnDamageTaken },
		{ TEXT("on_spell_activated"), EDEffectTrigger::OnSpellActivated },
		{ TEXT("on_trap_activated"), EDEffectTrigger::OnTrapActivated },
		{ TEXT("on_banished"), EDEffectTrigger::OnBanished },
		{ TEXT("on_equip"), EDEffectTrigger::OnEquip },
		{ TEXT("on_battle_damage"), EDEffectTrigger::OnBattleDamage },
		{ TEXT("on_battle_destroy"), EDEffectTrigger::OnBattleDestroy },
		{ TEXT("on_battle_destroy_by_attacker"), EDEffectTrigger::OnBattleDestroyByAttacker },
		{ TEXT("on_destroy"), EDEffectTrigger::OnDestroy },
		{ TEXT("on_sent_to_graveyard"), EDEffectTrigger::OnSentToGraveyard },
		{ TEXT("on_removed_from_field"), EDEffectTrigger::OnRemovedFromField },
		{ TEXT("on_position_change"), EDEffectTrigger::OnPositionChange },
		{ TEXT("on_draw"), EDEffectTrigger::OnDraw },
		{ TEXT("on_standby"), EDEffectTrigger::OnStandby },
		{ TEXT("on_set"), EDEffectTrigger::OnSet },
		{ TEXT("on_main"), EDEffectTrigger::OnMain },
		{ TEXT("on_end"), EDEffectTrigger::OnEnd },
		{ TEXT("on_chain"), EDEffectTrigger::OnChain },
		{ TEXT("on_ritual_summon"), EDEffectTrigger::OnRitualSummon },
		{ TEXT("on_fusion_summon"), EDEffectTrigger::OnFusionSummon },
		{ TEXT("on_tribute_summon"), EDEffectTrigger::OnTributeSummon },
		{ TEXT("inherent_summon"), EDEffectTrigger::InherentSummon },
		{ TEXT("continuous"), EDEffectTrigger::Continuous },
		{ TEXT("equip_continuous"), EDEffectTrigger::EquipContinuous },
		{ TEXT("field_continuous"), EDEffectTrigger::FieldContinuous },
		{ TEXT("manual"), EDEffectTrigger::Manual }
	};
	const EDEffectTrigger* Found = Triggers.Find(Value);
	return Found ? *Found : EDEffectTrigger::None;
}

FString FDAEffectRuntime::CardName(const FDuelCard& Card) const
{
	return Card.Data.Name.IsEmpty() ? FString::Printf(TEXT("Card %d"), Card.Data.Id) : Card.Data.Name;
}

EDuelOwner FDAEffectRuntime::Other(EDuelOwner Side) const
{
	return Side == EDuelOwner::Player ? EDuelOwner::Opponent : EDuelOwner::Player;
}

FString FDAEffectRuntime::ZoneStringOf(const FDuelCard& Card) const
{
	if (!Engine || Card.Uid <= 0)
	{
		return TEXT("none");
	}
	auto ZoneOf = [&Card](const FDuelSide& Side, const TCHAR* Prefix) -> FString
	{
		for (const FDuelCard& C : Side.Monsters) if (C.Uid == Card.Uid) return FString::Printf(TEXT("%s_monster"), Prefix);
		for (const FDuelCard& C : Side.Spells) if (C.Uid == Card.Uid) return FString::Printf(TEXT("%s_spell_trap"), Prefix);
		if (Side.Field.Uid == Card.Uid) return FString::Printf(TEXT("%s_field"), Prefix);
		for (const FDuelCard& C : Side.Hand) if (C.Uid == Card.Uid) return FString::Printf(TEXT("%s_hand"), Prefix);
		for (const FDuelCard& C : Side.Deck) if (C.Uid == Card.Uid) return FString::Printf(TEXT("%s_deck"), Prefix);
		for (const FDuelCard& C : Side.Graveyard) if (C.Uid == Card.Uid) return FString::Printf(TEXT("%s_graveyard"), Prefix);
		for (const FDuelCard& C : Side.Banished) if (C.Uid == Card.Uid) return FString::Printf(TEXT("%s_banished"), Prefix);
		for (const FDuelCard& C : Side.Extra) if (C.Uid == Card.Uid) return FString::Printf(TEXT("%s_extra"), Prefix);
		return FString();
	};
	FString Result = ZoneOf(Engine->Player, TEXT("self"));
	if (!Result.IsEmpty())
	{
		return Result;
	}
	Result = ZoneOf(Engine->Opponent, TEXT("opponent"));
	return Result.IsEmpty() ? TEXT("none") : Result;
}

FString FDAEffectRuntime::ScriptKey(int32 SourceUid, const FDEffectScript& Script) const
{
	return FString::Printf(TEXT("%d:%d:%s"), SourceUid, Script.CardId, *Script.Id);
}

// ---------------------------------------------------------------------------
// Event bus
// ---------------------------------------------------------------------------

void FDAEffectRuntime::OnDuelStart()
{
	FDEffectEvent Event;
	Event.Trigger = EDEffectTrigger::OnDuelStart;
	FireEvent(Event);
	RecomputeContinuous();
}

void FDAEffectRuntime::OnTurnStart(EDuelOwner Side)
{
	UsedThisTurn.Reset();
	PaidActivations.Reset();
	UsedBattleProtectionUids.Reset();
	ResetTurnRestrictions();
	FDEffectEvent Event;
	Event.Trigger = EDEffectTrigger::OnTurnStart;
	Event.SourceController = Side;
	Event.EventController = Side;
	FireEvent(Event);
	ExpireLingering(Side, false);
	RecomputeContinuous();
}

void FDAEffectRuntime::OnDraw(EDuelOwner Side, const FDuelCard& Card, bool bFirstOfBatch)
{
	FDEffectEvent Event;
	Event.bFirstOfBatch = bFirstOfBatch;
	Event.Trigger = EDEffectTrigger::OnDraw;
	Event.SourceCard = Card;
	Event.EventCard = Card;
	Event.SourceController = Side;
	Event.EventController = Side;
	Event.SummonType = TEXT("draw");
	Event.bDrawPhase = Engine && Engine->bDrawPhaseDraw;
	FireEvent(Event);
	// The hand grew: Muka Muka and friends count it.
	RecomputeContinuous();
}

void FDAEffectRuntime::OnLpGained(EDuelOwner Side, int32 Amount)
{
	FDEffectEvent Event;
	Event.Trigger = EDEffectTrigger::OnLpGain;
	Event.SourceController = Side;
	Event.EventController = Side;
	Event.DamageReceiver = Side;
	Event.DamageAmount = Amount;
	FireEvent(Event);
}

void FDAEffectRuntime::OnCardActivated(EDuelOwner Side, bool bTrap, const FDuelCard* Card)
{
	FDEffectEvent Event;
	Event.Trigger = bTrap ? EDEffectTrigger::OnTrapActivated : EDEffectTrigger::OnSpellActivated;
	if (Card)
	{
		Event.SourceCard = *Card;
		Event.EventCard = *Card;
	}
	Event.SourceController = Side;
	Event.EventController = Side;
	FireEvent(Event);
}

void FDAEffectRuntime::OnDamageTaken(EDuelOwner Side, int32 Amount, bool bByBattle)
{
	FDEffectEvent Event;
	Event.Trigger = EDEffectTrigger::OnDamageTaken;
	Event.SourceController = Side;
	Event.EventController = Side;
	Event.DamageReceiver = Side;
	Event.DamageAmount = Amount;
	Event.bByBattle = bByBattle;
	Event.Reason = Engine ? Engine->LastDamageReason : FString();
	FireEvent(Event);
}

void FDAEffectRuntime::OnStandby(EDuelOwner Side)
{
	FDEffectEvent Event;
	Event.Trigger = EDEffectTrigger::OnStandby;
	Event.SourceController = Side;
	Event.EventController = Side;
	FireEvent(Event);
}

void FDAEffectRuntime::OnMonsterSet(const FDuelCard& Card, int32 TributeCount)
{
	FDEffectEvent Event;
	Event.TributeCount = TributeCount;
	Event.Trigger = EDEffectTrigger::OnSet;
	Event.SourceCard = Card;
	Event.EventCard = Card;
	Event.SourceController = Card.Controller;
	Event.EventController = Card.Controller;
	Event.SummonType = TEXT("set");
	FireEvent(Event);
}

void FDAEffectRuntime::OnMain(EDuelOwner Side)
{
	FDEffectEvent Event;
	Event.Trigger = EDEffectTrigger::OnMain;
	Event.SourceController = Side;
	Event.EventController = Side;
	FireEvent(Event);
	RecomputeContinuous();
}

void FDAEffectRuntime::OnBattleStart(EDuelOwner Side)
{
	FDEffectEvent Event;
	// "During the Battle Phase" effects switch on with the phase.
	RecomputeContinuous();
	Event.Trigger = EDEffectTrigger::OnBattleStart;
	Event.SourceController = Side;
	Event.EventController = Side;
	FireEvent(Event);
	RecomputeContinuous();
}

void FDAEffectRuntime::OnBattleEnd()
{
	TArray<int32> Positions = EndBattleDefenseUids.Array();
	for (int32 Uid : Positions)
	{
		FDuelCard* Card = Engine ? Engine->FindMonster(Uid) : nullptr;
		// Only a monster that attacked in this Battle Phase pays for it.
		if (!Card || Card->AttacksUsed <= 0 || Card->Controller != Engine->ActiveSide) continue;
		PositionLockUntilTurn.Add(Uid, Engine->TurnNumber + 2);
		if (Card->bFaceUp && Card->Position != EDuelPosition::Defense)
		{
			const EDuelPosition Previous = Card->Position;
			Card->Position = EDuelPosition::Defense;
			Card->PositionChangedTurn = Engine->TurnNumber;
			Engine->Log(FString::Printf(TEXT("%s changes to Defense Position at the end of the Battle Phase."),
				*CardName(*Card)), TEXT("effect"));
			Engine->EmitVisual(EDuelVisualEventType::Position, Card->Controller, Card, 0, TEXT("BATTLE END: DEFENSE"));
			OnPositionChanged(*Card, Previous);
		}
	}
	EndBattleDefenseUids.Reset();
	ExpireLingering(EDuelOwner::Player, true);
	RecomputeContinuous();
}

void FDAEffectRuntime::OnEnd(EDuelOwner Side)
{
	// Spirit Monsters return to the owner's hand during their controller's End
	// Phase.  The marker is registered by a continuous/ignition script so the
	// legacy engine does not need a card-name table.
	TArray<int32> Spirits;
	TSet<int32> AllSpirits = SpiritReturnUids;
	for (int32 Uid : ContinuousSpiritReturnUids)
	{
		AllSpirits.Add(Uid);
	}
	for (int32 Uid : AllSpirits)
	{
		const FDuelCard* Card = Engine ? Engine->FindMonster(Uid) : nullptr;
		if (Card && Card->Controller == Side && Card->bFaceUp)
		{
			Spirits.Add(Uid);
		}
	}
	for (int32 Uid : Spirits)
	{
		FDuelCard Copy;
		if (Engine && Engine->RemoveFromZone(Copy, Uid))
		{
			Engine->CleanupEquips(Copy);
			Engine->MoveToHand(Copy);
			Engine->Log(FString::Printf(TEXT("%s returns to the hand during the End Phase."), *CardName(Copy)), TEXT("effect"));
		}
	}

	const TArray<int32> Borrowed = ControlReturnUids.Array();
	ControlReturnUids.Reset();
	for (int32 Uid : Borrowed)
	{
		if (FDuelCard* Card = Engine && !Engine->bWinnerSet ? Engine->FindMonster(Uid) : nullptr) Engine->ReturnControl(*Card);
	}
	const TMap<int32, FString> Departures = EndPhaseDepartures;
	EndPhaseDepartures.Reset();
	for (const TPair<int32, FString>& Pair : Departures)
	{
		FDuelCard Copy;
		if (!Engine || Engine->bWinnerSet || !Engine->FindMonster(Pair.Key) || !Engine->RemoveFromZone(Copy, Pair.Key)) continue;
		Engine->CleanupEquips(Copy);
		Engine->Log(FString::Printf(TEXT("%s leaves the field at the end of the turn."), *CardName(Copy)), TEXT("effect"));
		if (Pair.Value == TEXT("banish")) Engine->MoveToBanished(Copy);
		else
		{
			Copy.bExtra = Copy.bExtra || Pair.Value == TEXT("return_to_extra");
			Engine->MoveToDeckBottom(Copy);
		}
	}

	if (Engine)
	{
		for (const TPair<int32, int32>& Pair : DelayedDestroys)
		{
			if (Engine->TurnNumber >= Pair.Value) EndPhaseDestroyUids.Add(Pair.Key);
		}
	}
	const TArray<int32> Doomed = EndPhaseDestroyUids.Array();
	EndPhaseDestroyUids.Reset();
	for (int32 Uid : Doomed)
	{
		FDuelCard* Card = Engine && !Engine->bWinnerSet ? Engine->FindMonster(Uid) : nullptr;
		if (Card) Engine->DestroyMonster(*Card, false, nullptr, false, TEXT("end of the turn"));
	}
	if (Engine && Engine->bWinnerSet)
	{
		return;
	}

	FDEffectEvent Event;
	Event.Trigger = EDEffectTrigger::OnTurnEnd;
	Event.SourceController = Side;
	Event.EventController = Side;
	FireEvent(Event);
	Event.Trigger = EDEffectTrigger::OnEnd;
	FireEvent(Event);
	ExpireLingering(Side, true);
	ExpireLingering(Side, false);
	RecomputeContinuous();
}

void FDAEffectRuntime::OnSummon(FDuelCard& Card, bool bSpecial, bool bFlipSummon, int32 TributeCount)
{
	NegatedUids.Remove(Card.Uid);
	FDEffectEvent Event;
	Event.SourceCard = Card;
	Event.EventCard = Card;
	Event.SourceController = Card.Controller;
	Event.EventController = Card.Controller;
	Event.SummonType = bSpecial ? TEXT("special") : (bFlipSummon ? TEXT("flip") : TEXT("normal"));
	Event.Reason = FString::Printf(TEXT("%s summon"), *Event.SummonType);
	Event.TributeCount = TributeCount;
	Event.Trigger = EDEffectTrigger::OnSummon;
	FireEvent(Event);

	if (bSpecial)
	{
		Event.Trigger = EDEffectTrigger::OnSpecialSummon;
		FireEvent(Event);
	}
	else if (bFlipSummon)
	{
		Event.Trigger = EDEffectTrigger::OnFlipSummon;
		FireEvent(Event);
	}
	else
	{
		Event.Trigger = EDEffectTrigger::OnNormalSummon;
		FireEvent(Event);
		if (TributeCount > 0)
		{
			Event.Trigger = EDEffectTrigger::OnTributeSummon;
			FireEvent(Event);
		}
	}
	RecomputeContinuous();
}

void FDAEffectRuntime::OnFlip(FDuelCard& Card)
{
	FDEffectEvent Event;
	Event.Trigger = EDEffectTrigger::OnFlip;
	Event.SourceCard = Card;
	Event.EventCard = Card;
	Event.SourceController = Card.Controller;
	Event.EventController = Card.Controller;
	if (Engine)
	{
		Event.AttackerUid = Engine->BattleAttackerUid;
		Event.AttackTargetUid = Engine->BattleTargetUid;
	}
	FireEvent(Event);
}

void FDAEffectRuntime::OnFusionSummon(FDuelCard& Card)
{
	FDEffectEvent Event;
	Event.Trigger = EDEffectTrigger::OnFusionSummon;
	Event.SourceCard = Card;
	Event.EventCard = Card;
	Event.SourceController = Card.Controller;
	Event.EventController = Card.Controller;
	Event.SummonType = TEXT("fusion");
	FireEvent(Event);
	RecomputeContinuous();
}

void FDAEffectRuntime::OnRitualSummon(FDuelCard& Card)
{
	FDEffectEvent Event;
	Event.Trigger = EDEffectTrigger::OnRitualSummon;
	Event.SourceCard = Card;
	Event.EventCard = Card;
	Event.SourceController = Card.Controller;
	Event.EventController = Card.Controller;
	Event.SummonType = TEXT("ritual");
	FireEvent(Event);
	RecomputeContinuous();
}

void FDAEffectRuntime::PayActivationCosts(const FDuelCard& Card, bool bKeep)
{
	if (PaidActivations.Remove(Card.Uid) > 0 && !bKeep) return;
	const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(Card.Data.Id);
	if (!Engine || Engine->bWinnerSet || !Scripts) return;
	const FDEffectEvent Event = MakeOwnEvent(Card, EDEffectTrigger::OnActivate);
	for (const FDEffectScript& Script : *Scripts)
	{
		if (Script.Trigger != EDEffectTrigger::OnActivate || Script.Costs.Num() == 0) continue;
		FDEffectContext Context;
		Context.Script = Script;
		Context.SourceCard = Card;
		Context.Event = Event;
		Context.Chooser = Card.Controller;
		Context.bCostsOnly = true;
		Context.bKeepPayment = bKeep;
		FString Error;
		bool bPayable = true;
		for (const TSharedPtr<FJsonObject>& Cost : Script.Costs) bPayable &= CanPayCost(Cost, Context, Error);
		if (!bPayable) continue;
		ContinueScript(Context);
		return;
	}
}

void FDAEffectRuntime::OnActivate(FDuelCard& Card)
{
	FDEffectEvent Event;
	Event.Trigger = EDEffectTrigger::OnActivate;
	Event.SourceCard = Card;
	Event.EventCard = Card;
	Event.SourceController = Card.Controller;
	Event.EventController = Card.Controller;
	FireEvent(Event);
}

void FDAEffectRuntime::OnChain(const FDuelChainLink& Link)
{
	FDEffectEvent Event;
	Event.Trigger = EDEffectTrigger::OnChain;
	Event.ChainLink = Link.LinkIndex;
	Event.SourceController = Link.Controller;
	Event.EventController = Link.Controller;
	if (const FDuelCard* Card = Engine ? Engine->FindCard(Link.CardUid) : nullptr)
	{
		Event.SourceCard = *Card;
		Event.EventCard = *Card;
	}
	FireEvent(Event);
}

void FDAEffectRuntime::OnAttackDeclared(FDuelCard& Attacker, FDuelCard* Target)
{
	FDEffectEvent Event;
	Event.Trigger = EDEffectTrigger::OnAttackDeclared;
	Event.SourceCard = Attacker;
	Event.EventCard = Attacker;
	Event.SourceController = Attacker.Controller;
	Event.EventController = Attacker.Controller;
	Event.AttackerUid = Attacker.Uid;
	Event.AttackTargetUid = Target ? Target->Uid : 0;
	Event.bDirectAttack = Target == nullptr;
	Event.Reason = TEXT("attack declared");
	FireEvent(Event);
}

void FDAEffectRuntime::OnAttackTarget(FDuelCard& Attacker, FDuelCard* Target)
{
	FDEffectEvent Event;
	Event.Trigger = EDEffectTrigger::OnAttackTarget;
	Event.SourceCard = Attacker;
	Event.EventCard = Target ? *Target : Attacker;
	Event.SourceController = Attacker.Controller;
	Event.EventController = Target ? Target->Controller : Attacker.Controller;
	Event.AttackerUid = Attacker.Uid;
	Event.AttackTargetUid = Target ? Target->Uid : 0;
	Event.Reason = TEXT("attack target");
	FireEvent(Event);
}

void FDAEffectRuntime::OnDamageStep(FDuelCard& Attacker, FDuelCard* Target)
{
	FDEffectEvent Event;
	Event.Trigger = EDEffectTrigger::OnDamageStep;
	Event.SourceCard = Attacker;
	Event.EventCard = Target ? *Target : Attacker;
	Event.SourceController = Attacker.Controller;
	Event.EventController = Target ? Target->Controller : Attacker.Controller;
	Event.AttackerUid = Attacker.Uid;
	Event.AttackTargetUid = Target ? Target->Uid : 0;
	Event.bDamageStep = true;
	Event.Reason = TEXT("damage step");
	FireEvent(Event);
}

void FDAEffectRuntime::OnDamageCalculated(FDuelCard& Attacker, FDuelCard* Target)
{
	FDEffectEvent Event;
	Event.Trigger = EDEffectTrigger::OnDamageCalculated;
	Event.SourceCard = Attacker;
	Event.EventCard = Target ? *Target : Attacker;
	Event.SourceController = Attacker.Controller;
	Event.EventController = Target ? Target->Controller : Attacker.Controller;
	Event.AttackerUid = Attacker.Uid;
	Event.AttackTargetUid = Target ? Target->Uid : 0;
	Event.bDamageStep = true;
	Event.Reason = TEXT("damage calculation");
	FireEvent(Event);
}

void FDAEffectRuntime::OnDamageStepEnd(const FDuelCard& Attacker, const FDuelCard* Target)
{
	// The effects at the end of the Damage Step all speak of the two monsters that fought.
	if (Target)
	{
		FDEffectEvent Event;
		Event.Trigger = EDEffectTrigger::OnDamageStepEnd;
		Event.SourceCard = Attacker;
		Event.EventCard = *Target;
		Event.SourceController = Attacker.Controller;
		Event.EventController = Target->Controller;
		Event.AttackerUid = Attacker.Uid;
		Event.AttackTargetUid = Target->Uid;
		Event.bDamageStep = true;
		Event.Reason = TEXT("end of the damage step");
		FireEvent(Event);
	}

	DamageStepProtectedUids.Reset();
	for (int32 I = LingeringModifiers.Num() - 1; I >= 0; --I)
	{
		if (LingeringModifiers[I].Duration == TEXT("until_end_of_damage_step"))
		{
			LingeringModifiers.RemoveAt(I);
		}
	}
	RecomputeContinuous();
}

void FDAEffectRuntime::OnBattleDamage(EDuelOwner Receiver, int32 Amount, FDuelCard& Attacker, FDuelCard* Target, bool bDirect)
{
	if (Amount <= 0)
	{
		return;
	}
	FDEffectEvent Event;
	Event.Trigger = EDEffectTrigger::OnBattleDamage;
	Event.SourceCard = Attacker;
	Event.EventCard = Target ? *Target : Attacker;
	Event.SourceController = Attacker.Controller;
	Event.EventController = Target ? Target->Controller : Receiver;
	Event.AttackerUid = Attacker.Uid;
	Event.AttackTargetUid = Target ? Target->Uid : 0;
	Event.DamagedUid = Target ? Target->Uid : 0;
	Event.DamageReceiver = Receiver;
	Event.DamageAmount = Amount;
	Event.bDirectAttack = bDirect;
	Event.Reason = bDirect ? TEXT("direct battle damage") : TEXT("battle damage");
	FireEvent(Event);
}

void FDAEffectRuntime::OnBattleDestroyByAttacker(FDuelCard& Attacker, const FDuelCard& Destroyed)
{
	++BattleKills.FindOrAdd(Attacker.Uid);
	FDEffectEvent Event;
	Event.Trigger = EDEffectTrigger::OnBattleDestroyByAttacker;
	Event.SourceCard = Attacker;
	Event.EventCard = Destroyed;
	Event.SourceController = Attacker.Controller;
	Event.EventController = Destroyed.Controller;
	Event.AttackerUid = Attacker.Uid;
	Event.DamagedUid = Destroyed.Uid;
	Event.bByBattle = true;
	Event.Reason = TEXT("destroyed by battle");
	FireEvent(Event);
}

void FDAEffectRuntime::OnPositionChanged(FDuelCard& Card, EDuelPosition PreviousPosition)
{
	FDEffectEvent Event;
	Event.Trigger = EDEffectTrigger::OnPositionChange;
	Event.SourceCard = Card;
	Event.EventCard = Card;
	Event.SourceController = Card.Controller;
	Event.EventController = Card.Controller;
	Event.PreviousPosition = PreviousPosition;
	Event.Reason = TEXT("position change");
	FireEvent(Event);
}

void FDAEffectRuntime::OnCounterTrapResponse(FDuelCard& Trap, int32 TargetChainLink)
{
	FDEffectEvent Event;
	Event.Trigger = EDEffectTrigger::OnActivate;
	Event.SourceCard = Trap;
	Event.EventCard = Trap;
	Event.SourceController = Trap.Controller;
	Event.EventController = Trap.Controller;
	Event.ChainLink = TargetChainLink;
	Event.Reason = TEXT("counter trap response");
	FireEvent(Event);
}

void FDAEffectRuntime::OnDestroyed(const FDuelCard& Card, bool bByBattle, const FString& Reason,
	bool bToGraveyard)
{
	FDEffectEvent Event;
	Event.Trigger = EDEffectTrigger::OnDestroy;
	Event.SourceCard = Card;
	Event.EventCard = Card;
	Event.SourceController = Card.Controller;
	Event.EventController = Card.Controller;
	Event.Reason = Reason;
	Event.bByBattle = bByBattle;
	if (bByBattle && Engine)
	{
		Event.AttackerUid = Engine->BattleAttackerUid;
		Event.AttackTargetUid = Engine->BattleTargetUid;
	}
	Event.bFromField = true;
	FireEvent(Event);

	if (bByBattle)
	{
		Event.Trigger = EDEffectTrigger::OnBattleDestroy;
		FireEvent(Event);
	}
	FireLeftField(Card);

	// The engine tells us the actual destination.  A destruction replaced by
	// banish/return still fires on_destroy, but it must not masquerade as a
	// Graveyard move.  For a real Graveyard destruction the queued dispatch is
	// still verified so an explicit destroy-then-banish script stays silent.
	if (bToGraveyard)
	{
		Event.Trigger = EDEffectTrigger::OnSentToGraveyard;
		FireEventInternal(Event, true);
	}
	ClearCardState(Card.Uid);
	RecomputeContinuous();
}

void FDAEffectRuntime::OnSentToGraveyard(const FDuelCard& Card, bool bFromField, const FString& Reason)
{
	// The engine's authoritative MoveToGrave calls this exactly once per move.
	// Clearing here keeps direct engine moves and effect sends consistent with
	// the old send-to-grave operation path, which cleared state separately.
	ClearCardState(Card.Uid);
	FDEffectEvent Event;
	Event.Trigger = EDEffectTrigger::OnSentToGraveyard;
	Event.SourceCard = Card;
	Event.EventCard = Card;
	Event.SourceController = Card.Controller;
	Event.EventController = Card.Controller;
	Event.Reason = Reason;
	Event.bFromField = bFromField;
	Event.bCostDiscard = Engine && Engine->bDiscardIsCost;
	FireEvent(Event);
	if (bFromField) FireLeftField(Card);
}

void FDAEffectRuntime::OnCardLeftField(const FDuelCard& Card)
{
	if (Card.LastZone == EDuelZone::Monster || Card.LastZone == EDuelZone::SpellTrap || Card.LastZone == EDuelZone::Field)
	{
		FireLeftField(Card);
	}
	ClearCardState(Card.Uid);
	RecomputeContinuous();
}

void FDAEffectRuntime::FireLeftField(const FDuelCard& Card)
{
	FDEffectEvent Event;
	Event.Trigger = EDEffectTrigger::OnRemovedFromField;
	Event.SourceCard = Card;
	Event.EventCard = Card;
	Event.SourceController = Card.Controller;
	Event.EventController = Card.Controller;
	Event.bFromField = true;
	FireEvent(Event);
}

void FDAEffectRuntime::OnBanished(const FDuelCard& Card)
{
	FDEffectEvent Event;
	Event.Trigger = EDEffectTrigger::OnBanished;
	Event.SourceCard = Card;
	Event.EventCard = Card;
	Event.SourceController = Card.Controller;
	Event.EventController = Card.Controller;
	Event.Reason = TEXT("banished");
	FireEvent(Event);
}

void FDAEffectRuntime::OnEquipped(const FDuelCard& Equip, const FDuelCard& Bearer)
{
	FDEffectEvent Event;
	Event.Trigger = EDEffectTrigger::OnEquip;
	Event.SourceCard = Equip;
	Event.EventCard = Bearer;
	Event.SourceController = Equip.Controller;
	Event.EventController = Bearer.Controller;
	FireEvent(Event);
}

int32 FDAEffectRuntime::FireEvent(const FDEffectEvent& Event)
{
	return FireEventInternal(Event, false);
}

int32 FDAEffectRuntime::FireEventInternal(const FDEffectEvent& Event, bool bRequireGraveyardDestination)
{
	if (!Engine)
	{
		return 0;
	}

	FDEffectEvent LocalEvent = Event;
	if (LocalEvent.SourceController != LocalEvent.SourceCard.Controller
		&& LocalEvent.SourceCard.Uid > 0)
	{
		LocalEvent.SourceController = LocalEvent.SourceCard.Controller;
	}
	if (LocalEvent.EventController != LocalEvent.EventCard.Controller
		&& LocalEvent.EventCard.Uid > 0)
	{
		LocalEvent.EventController = LocalEvent.EventCard.Controller;
	}
	if (LocalEvent.SourceZoneAtEvent.IsEmpty() && LocalEvent.SourceCard.Uid > 0)
	{
		LocalEvent.SourceZoneAtEvent = ZoneStringOf(LocalEvent.SourceCard);
	}

	// Effects run synchronously inside DispatchEvent.  Any event raised by their
	// operations is queued and handled FIFO after the current effect, never by
	// re-entering a script that is already on the stack.
	if (bDispatchingEvents || bExecuting)
	{
		EnqueueEvent(LocalEvent, bRequireGraveyardDestination);
		return 0;
	}

	bDispatchingEvents = true;
	bEventBudgetWarned = false;
	int32 Started = DispatchEvent(LocalEvent);
	Started += DrainQueuedEvents();
	PendingEvents.Reset();
	bDispatchingEvents = false;
	ProcessSelfDestructs();
	return Started;
}

void FDAEffectRuntime::ProcessSelfDestructs()
{
	for (int32 Guard = 0; Guard < 12 && SelfDestructUids.Num() > 0 && Engine && !Engine->bWinnerSet; ++Guard)
	{
		const int32 Uid = SelfDestructUids.Array()[0];
		SelfDestructUids.Remove(Uid);
		if (FDuelCard* Monster = Engine->FindMonster(Uid))
		{
			// Destroying it dispatches events, which come back here for the next one.
			Engine->DestroyMonster(*Monster, false, nullptr, false, TEXT("its own effect"));
		}
		else if (FDuelCard* Spell = Engine->FindSpellTrap(Uid))
		{
			Engine->DestroySpellTrap(*Spell, true);
		}
	}
}

void FDAEffectRuntime::NarrowPicks(const TSharedPtr<FJsonObject>& Selector, TArray<int32>& Uids) const
{
	const FString Pick = ReadString(Selector, TEXT("pick"));
	if ((Pick != TEXT("highest_atk") && Pick != TEXT("highest_def")) || !Engine)
	{
		return;
	}
	auto Stat = [this, &Pick](const FDuelCard& Card)
	{
		return Pick == TEXT("highest_atk") ? Engine->GetAtk(Card) : Engine->GetDef(Card);
	};
	int32 Best = -1;
	for (int32 Uid : Uids)
	{
		if (const FDuelCard* Card = Engine->FindMonster(Uid)) Best = FMath::Max(Best, Stat(*Card));
	}
	Uids = Uids.FilterByPredicate([this, Best, &Stat](int32 Uid)
	{
		const FDuelCard* Card = Engine->FindMonster(Uid);
		return Card && Stat(*Card) == Best;
	});
}

int32 FDAEffectRuntime::DispatchEvent(const FDEffectEvent& Event)
{
	if (!Engine)
	{
		return 0;
	}
	const bool bPreviousExecuting = bExecuting;
	bExecuting = true;

	const FDEffectEvent& LocalEvent = Event;

	int32 Started = 0;
	TSet<FString> Seen;
	const bool bSourceBoundTrigger = IsSourceBoundTrigger(LocalEvent.Trigger);
	const bool bSelfOnlyTrigger = IsSelfOnlyTrigger(LocalEvent.Trigger);
	const bool bSummonTrigger = IsSummonTrigger(LocalEvent.Trigger);
	const bool bStrictSourceOnly = LocalEvent.Trigger == EDEffectTrigger::OnActivate
		|| LocalEvent.Trigger == EDEffectTrigger::OnChain;
	auto ConsiderCardIn = [&](const FDuelCard& Source, const FDEffectEvent& SeenEvent)
	{
		const bool bIsSource = Source.Uid == LocalEvent.SourceCard.Uid;
		if (bStrictSourceOnly && !bIsSource)
		{
			return;
		}

		const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(Source.Data.Id);
		if (!Scripts || NegatedUids.Contains(Source.Uid))
		{
			return;
		}
		for (int32 Index = 0; Index < Scripts->Num(); ++Index)
		{
			const FDEffectScript& Script = (*Scripts)[Index];
			if (Script.Trigger != LocalEvent.Trigger)
			{
				continue;
			}

			// Self triggers only react to their own card's event.  A05 can
			// explicitly opt into a field-wide scan with field_scan:true or
			// event_source_is_self:false.  Summon responses from Spell/Trap
			// cards (Bottomless, Mispolymerization) remain field-scanned.
			bool bRequiresSelf = bSelfOnlyTrigger;
			if (bSummonTrigger && !(Source.IsSpell() || Source.IsTrap()))
			{
				bRequiresSelf = true;
			}
			if (ConditionRequestsFieldScan(Script.Condition))
			{
				bRequiresSelf = false;
			}
			if (bRequiresSelf && !bIsSource)
			{
				continue;
			}
			// A different copy of the same card never fires merely because it
			// shares the card id.  Different cards can still be field-wide
			// responses for non-self triggers.
			if (bSourceBoundTrigger && !bRequiresSelf && !bIsSource
				&& Source.Data.Id == LocalEvent.SourceCard.Data.Id)
			{
				continue;
			}

			const FString Key = FString::Printf(TEXT("%d:%d"), Source.Uid, Index);
			if (Seen.Contains(Key))
			{
				continue;
			}
			Seen.Add(Key);
			if (TryStartScript(Script, Source, SeenEvent))
			{
				++Started;
			}
		}
	};
	auto ConsiderCard = [&](const FDuelCard& Source) { ConsiderCardIn(Source, LocalEvent); };

	const FDuelCard& Fallen = LocalEvent.SourceCard;
	const bool bFellFromField = LocalEvent.Trigger == EDEffectTrigger::OnDestroy || LocalEvent.Trigger == EDEffectTrigger::OnBattleDestroy
		|| LocalEvent.Trigger == EDEffectTrigger::OnSentToGraveyard || LocalEvent.Trigger == EDEffectTrigger::OnRemovedFromField;
	if (bFellFromField && Fallen.Controller != Fallen.Owner
		&& Engine->GetSide(Fallen.Owner).Graveyard.ContainsByPredicate([&Fallen](const FDuelCard& C) { return C.Uid == Fallen.Uid; }))
	{
		// An effect that starts in the Graveyard belongs to the owner of the card, not to whoever borrowed it.
		FDEffectEvent OwnersEvent = LocalEvent;
		OwnersEvent.SourceCard.Controller = OwnersEvent.SourceCard.Owner;
		OwnersEvent.EventCard.Controller = OwnersEvent.EventCard.Owner;
		OwnersEvent.SourceController = OwnersEvent.SourceCard.Owner;
		OwnersEvent.EventController = OwnersEvent.EventCard.Owner;
		ConsiderCardIn(OwnersEvent.SourceCard, OwnersEvent);
	}
	else if (LocalEvent.SourceCard.Uid > 0)
	{
		ConsiderCard(LocalEvent.SourceCard);
	}
	if (LocalEvent.Trigger == EDEffectTrigger::OnDamageStepEnd && LocalEvent.EventCard.Uid > 0)
	{
		// The defender's own effect still applies when the battle destroyed it.
		ConsiderCard(LocalEvent.EventCard);
	}

	const bool bScanField = Event.Trigger == EDEffectTrigger::OnTurnStart
		|| Event.Trigger == EDEffectTrigger::OnTurnEnd
		|| Event.Trigger == EDEffectTrigger::OnSummon
		|| Event.Trigger == EDEffectTrigger::OnNormalSummon
		|| Event.Trigger == EDEffectTrigger::OnSpecialSummon
		|| Event.Trigger == EDEffectTrigger::OnFlipSummon
		|| Event.Trigger == EDEffectTrigger::OnAttackDeclared
		|| Event.Trigger == EDEffectTrigger::OnAttackTarget
		|| Event.Trigger == EDEffectTrigger::OnDamageStep
		|| Event.Trigger == EDEffectTrigger::OnBattleStart
		|| Event.Trigger == EDEffectTrigger::OnDamageCalculated
		|| Event.Trigger == EDEffectTrigger::OnDamageStepEnd
		|| Event.Trigger == EDEffectTrigger::OnLpGain
		|| Event.Trigger == EDEffectTrigger::OnDamageTaken
		|| Event.Trigger == EDEffectTrigger::OnSpellActivated
		|| Event.Trigger == EDEffectTrigger::OnTrapActivated
		|| Event.Trigger == EDEffectTrigger::OnBanished
		|| Event.Trigger == EDEffectTrigger::OnEquip
		|| Event.Trigger == EDEffectTrigger::OnBattleDamage
		|| Event.Trigger == EDEffectTrigger::OnDestroy
		|| Event.Trigger == EDEffectTrigger::OnBattleDestroy
		|| Event.Trigger == EDEffectTrigger::OnBattleDestroyByAttacker
		|| Event.Trigger == EDEffectTrigger::OnSentToGraveyard
		|| Event.Trigger == EDEffectTrigger::OnRemovedFromField
		|| Event.Trigger == EDEffectTrigger::OnPositionChange
		|| Event.Trigger == EDEffectTrigger::OnTributeSummon
		|| Event.Trigger == EDEffectTrigger::OnDraw
		|| Event.Trigger == EDEffectTrigger::OnStandby
		|| Event.Trigger == EDEffectTrigger::OnSet
		|| Event.Trigger == EDEffectTrigger::OnMain
		|| Event.Trigger == EDEffectTrigger::OnEnd;
	if (bScanField)
	{
		for (const FDuelCard& Card : CollectCardsInZone(TEXT("all_cards"), EDuelOwner::Player))
		{
			ConsiderCard(Card);
		}
	}
	if (LocalEvent.Trigger == EDEffectTrigger::OnStandby)
	{
		// Only scripts that ask for it work from the Graveyard (Marie the Fallen One).
		for (const FDuelCard& Card : CollectCardsInZone(TEXT("graveyard"), EDuelOwner::Player))
		{
			const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(Card.Data.Id);
			if (Scripts && Scripts->ContainsByPredicate([](const FDEffectScript& Script)
				{
					return Script.Trigger == EDEffectTrigger::OnStandby
						&& ReadString(Script.Condition, TEXT("zone")) == TEXT("self_graveyard");
				}))
			{
				ConsiderCard(Card);
			}
		}
	}

	bExecuting = bPreviousExecuting;
	return Started;
}

void FDAEffectRuntime::EnqueueEvent(const FDEffectEvent& Event, bool bRequireGraveyardDestination)
{
	if (PendingEvents.Num() >= MaxPendingEffectEvents)
	{
		if (!bEventBudgetWarned && Engine)
		{
			Engine->Log(FString::Printf(TEXT("Effect event queue is full; dropping '%s' event."),
				*TriggerToString(Event.Trigger)), TEXT("effect"));
			bEventBudgetWarned = true;
		}
		return;
	}
	FPendingEffectEvent Pending;
	Pending.Event = Event;
	Pending.bRequireGraveyardDestination = bRequireGraveyardDestination;
	PendingEvents.Add(Pending);
}

int32 FDAEffectRuntime::DrainQueuedEvents()
{
	int32 Started = 0;
	int32 Dispatched = 0;
	while (Engine && !Engine->bWinnerSet && PendingEvents.Num() > 0)
	{
		if (Dispatched >= MaxEffectEventsPerCascade)
		{
			if (!bEventBudgetWarned)
			{
				Engine->Log(TEXT("Effect event cascade limit reached; dropping queued events."), TEXT("effect"));
				bEventBudgetWarned = true;
			}
			PendingEvents.Reset();
			break;
		}

		FPendingEffectEvent Pending = PendingEvents[0];
		PendingEvents.RemoveAt(0);
		if (Pending.bRequireGraveyardDestination
			&& !IsGraveyardZoneString(ZoneStringOf(Pending.Event.EventCard)))
		{
			continue;
		}
		++Dispatched;
		Started += DispatchEvent(Pending.Event);
	}
	if (Engine && Engine->bWinnerSet)
	{
		PendingEvents.Reset();
	}
	return Started;
}

int32 FDAEffectRuntime::DrainPendingEvents()
{
	if (!Engine || bDispatchingEvents)
	{
		return 0;
	}
	bDispatchingEvents = true;
	bEventBudgetWarned = false;
	const int32 Started = DrainQueuedEvents();
	PendingEvents.Reset();
	bDispatchingEvents = false;
	return Started;
}

// ---------------------------------------------------------------------------
// Conditions and selectors
// ---------------------------------------------------------------------------

int32 FDAEffectRuntime::BattleOpponentUid(const FDuelCard& Source, const FDEffectEvent& Event) const
{
	const int32 Bearer = Source.EquippedToUid != 0 ? Source.EquippedToUid : Source.Uid;
	if (Event.AttackerUid == Bearer) return Event.AttackTargetUid;
	if (Event.AttackTargetUid == Bearer) return Event.AttackerUid;
	return 0;
}

int32 FDAEffectRuntime::ResolveReference(const FString& Reference, const FDEffectContext& Context) const
{
	if (Reference == TEXT("$self")) return Context.SourceCard.Uid;
	if (Reference == TEXT("$equipped"))
	{
		const FDuelCard* Source = Engine ? Engine->FindCard(Context.SourceCard.Uid) : nullptr;
		return Source && Source->EquippedToUid != 0 ? Source->EquippedToUid : Context.SourceCard.EquippedToUid;
	}
	if (Reference == TEXT("$target")) return Context.TargetUids.Num() > 0 ? Context.TargetUids[0] : 0;
	if (Reference == TEXT("$cost")) return Context.CostUids.Num() > 0 ? Context.CostUids[0] : 0;
	if (Reference == TEXT("$trigger")) return Context.Event.EventCard.Uid;
	if (Reference == TEXT("$attacker")) return Context.Event.AttackerUid;
	if (Reference == TEXT("$attack_target")) return Context.Event.AttackTargetUid;
	if (Reference == TEXT("$battle_opponent")) return BattleOpponentUid(Context.SourceCard, Context.Event);
	if (Reference == TEXT("$last")) return LastMovedUid;
	if (Reference == TEXT("$tied"))
	{
		const FDuelCard* Source = Engine ? Engine->FindCard(Context.SourceCard.Uid) : nullptr;
		return Source && Source->TiedToUid != 0 ? Source->TiedToUid : Context.SourceCard.TiedToUid;
	}
	if (Reference == TEXT("$event_source")) return Context.Event.SourceCard.Uid;
	return 0;
}

bool FDAEffectRuntime::EvaluateCustomCondition(const FString& Custom, const FDuelCard& Subject,
	const FDuelCard& SourceCard, const FDEffectEvent& Event) const
{
	if (Custom == TEXT("self_attacking"))
	{
		return Event.AttackerUid == SourceCard.Uid;
	}
	if (Custom == TEXT("self_attacked"))
	{
		return Event.AttackTargetUid == SourceCard.Uid;
	}
	if (Custom == TEXT("attacker_atk_below_self_def"))
	{
		const FDuelCard* Attacker = Engine ? Engine->FindMonster(Event.AttackerUid) : nullptr;
		const FDuelCard* Self = Engine ? Engine->FindMonster(SourceCard.Uid) : nullptr;
		return Attacker && Self && Event.AttackTargetUid == Self->Uid && Engine->GetAtk(*Attacker) < Engine->GetDef(*Self);
	}
	if (Custom == TEXT("damage_to_opponent"))
	{
		return Event.DamageAmount > 0 && Event.DamageReceiver != SourceCard.Controller;
	}
	if (Custom == TEXT("equipped_to_source"))
	{
		return Subject.EquippedToUid != 0 && Subject.EquippedToUid == SourceCard.Uid;
	}
	if (Custom == TEXT("damage_to_self") || Custom == TEXT("lp_gain_by_self"))
	{
		return Event.DamageAmount > 0 && Event.DamageReceiver == SourceCard.Controller;
	}
	if (Custom == TEXT("equipped_dealt_damage"))
	{
		return SourceCard.EquippedToUid != 0 && Event.SourceCard.Uid == SourceCard.EquippedToUid
			&& Event.DamageReceiver != SourceCard.Controller;
	}
	if (Custom == TEXT("equipped_is_event_source"))
	{
		return SourceCard.EquippedToUid != 0 && Event.SourceCard.Uid == SourceCard.EquippedToUid;
	}
	if (Custom == TEXT("discarded"))
	{
		return !Event.bFromField && Event.EventCard.LastZone == EDuelZone::Hand;
	}
	if (Custom == TEXT("battle_kill_this_turn"))
	{
		return BattleKillsThisTurn(SourceCard.Uid) > 0;
	}
	if (Custom == TEXT("discarded_by_effect"))
	{
		return !Event.bFromField && !Event.bCostDiscard && Event.EventCard.LastZone == EDuelZone::Hand;
	}
	if (Custom == TEXT("effect_damage_to_opponent"))
	{
		// A card never answers the damage it dealt itself.
		return !Event.bByBattle && Event.DamageAmount > 0 && Event.DamageReceiver != SourceCard.Controller
			&& Event.Reason != SourceCard.Data.Name;
	}
	if (Custom == TEXT("returned_to_hand")) return ZoneStringOf(Event.EventCard).Contains(TEXT("hand"));
	if (Custom == TEXT("draw_phase")) return Event.bDrawPhase;
	if (Custom == TEXT("attacker_loses_to_defender"))
	{
		const FDuelCard* Attacker = Engine ? Engine->FindMonster(Event.AttackerUid) : nullptr;
		const FDuelCard* Defender = Engine ? Engine->FindMonster(Event.AttackTargetUid) : nullptr;
		return Attacker && Defender && Defender->Controller == SourceCard.Controller
			&& Defender->Position == EDuelPosition::Defense && Engine->GetAtk(*Attacker) < Engine->GetDef(*Defender);
	}
	if (Custom == TEXT("ritual_spell")) return Engine && Engine->IsRitualSpell(Subject);
	if (Custom == TEXT("spirit_monster"))
	{
		return Subject.IsMonster() && Subject.Data.Description.Contains(TEXT("returns to the owner's hand during the End Phase"));
	}
	if (Custom == TEXT("first_of_draw"))
	{
		return Event.bFirstOfBatch;
	}
	if (Custom == TEXT("sent_from_hand"))
	{
		return !Event.bFromField && Event.Reason != TEXT("mill")
			&& (Event.EventCard.LastZone == EDuelZone::Hand || Event.EventCard.LastZone == EDuelZone::None);
	}
	if (Custom == TEXT("summoned_from_graveyard"))
	{
		return Event.SummonType == TEXT("special") && Event.EventCard.LastZone == EDuelZone::Graveyard;
	}
	if (Custom == TEXT("free_monster_zone") || Custom == TEXT("two_free_monster_zones"))
	{
		if (!Engine) return false;
		if (Custom == TEXT("free_monster_zone"))
		{
			return Engine->EmptyMonsterZone(SourceCard.Controller) != INDEX_NONE && !IsSummonLocked(SourceCard.Controller, true);
		}
		int32 Free = 0;
		for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
		{
			const TArray<FDuelCard>& Zones = Engine->GetSide(Side).Monsters;
			for (int32 I = 0; I < Zones.Num(); ++I) if (!Zones[I].IsValid() && !Engine->IsZoneLocked(Side, I)) ++Free;
		}
		return Free >= 2;
	}
	if (Custom == TEXT("not_summoned_this_turn"))
	{
		return Engine && Engine->GetSide(SourceCard.Controller).LastSummonTurn != Engine->TurnNumber;
	}
	if (Custom == TEXT("not_normal_summoned_this_turn")) return Engine && !Engine->GetSide(SourceCard.Controller).bNormalSummoned;
	if (Custom == TEXT("can_tribute")) return !bTributeLocked;
	if (Custom == TEXT("tie_broken"))
	{
		const FDuelCard* Live = Engine ? Engine->FindSpellTrap(SourceCard.Uid) : nullptr;
		if (!Live && Engine) Live = Engine->FindMonster(SourceCard.Uid);
		return Live && Live->TiedToUid != 0 && !Engine->FindSpellTrap(Live->TiedToUid) && !Engine->FindMonster(Live->TiedToUid);
	}
	if (Custom == TEXT("direct_damage_dealt")) return Engine && Engine->GetSide(SourceCard.Controller).DirectDamageDealt > 0;
	if (Custom == TEXT("heavy_battle_damage")) return Engine && Engine->GetSide(SourceCard.Controller).BattleDamageTaken >= 4000;
	if (Custom == TEXT("sent_from_field_to_graveyard"))
	{
		return Event.bFromField && (Event.Trigger == EDEffectTrigger::OnSentToGraveyard
			|| Event.Trigger == EDEffectTrigger::OnDestroy
			|| Event.Trigger == EDEffectTrigger::OnBattleDestroy);
	}
	if (Custom == TEXT("ignition_main_phase"))
	{
		return Engine && Engine->IsMainPhase() && !Engine->bWinnerSet
			&& Engine->ActiveSide == SourceCard.Controller;
	}
	if (Custom == TEXT("battle_involving_self"))
	{
		return Event.AttackerUid == Subject.Uid || Event.AttackTargetUid == Subject.Uid
			|| Event.AttackerUid == SourceCard.Uid || Event.AttackTargetUid == SourceCard.Uid;
	}
	if (Custom == TEXT("damage_step"))
	{
		return Event.bDamageStep || Event.Trigger == EDEffectTrigger::OnDamageStep
			|| Event.Trigger == EDEffectTrigger::OnDamageCalculated;
	}
	if (Custom == TEXT("inherent_summon"))
	{
		return Event.Trigger == EDEffectTrigger::InherentSummon
			|| (Event.Trigger == EDEffectTrigger::OnSpecialSummon && Event.SourceCard.Uid == Subject.Uid);
	}
	if (Custom == TEXT("opponent_activation"))
	{
		return (Event.Trigger == EDEffectTrigger::OnActivate || Event.Trigger == EDEffectTrigger::OnChain)
			&& Event.SourceController != SourceCard.Controller;
	}
	if (Custom == TEXT("attack_declared_against_controller"))
	{
		if (!Engine || Event.AttackerUid == 0)
		{
			return false;
		}
		const FDuelCard* Attacker = Engine->FindMonster(Event.AttackerUid);
		return Attacker && Attacker->Controller != SourceCard.Controller;
	}
	return false;
}

bool FDAEffectRuntime::EvaluateCondition(const TSharedPtr<FJsonObject>& Condition, const FDuelCard& Subject,
	const FDuelCard& SourceCard, const FDEffectEvent& Event, bool bContinuousRegistration) const
{
	if (!Condition.IsValid())
	{
		return true;
	}

	const TArray<TSharedPtr<FJsonValue>>* AllValues = nullptr;
	if (Condition->TryGetArrayField(TEXT("all"), AllValues) && AllValues)
	{
		for (const TSharedPtr<FJsonValue>& Value : *AllValues)
		{
			const TSharedPtr<FJsonObject> Child = Value.IsValid() ? Value->AsObject() : nullptr;
			if (!EvaluateCondition(Child, Subject, SourceCard, Event, bContinuousRegistration))
			{
				return false;
			}
		}
	}
	const TArray<TSharedPtr<FJsonValue>>* AnyValues = nullptr;
	if (Condition->TryGetArrayField(TEXT("any"), AnyValues) && AnyValues && AnyValues->Num() > 0)
	{
		bool bAny = false;
		for (const TSharedPtr<FJsonValue>& Value : *AnyValues)
		{
			const TSharedPtr<FJsonObject> Child = Value.IsValid() ? Value->AsObject() : nullptr;
			if (EvaluateCondition(Child, Subject, SourceCard, Event, bContinuousRegistration))
			{
				bAny = true;
				break;
			}
		}
		if (!bAny)
		{
			return false;
		}
	}
	const TSharedPtr<FJsonObject>* NotCondition = nullptr;
	if (Condition->TryGetObjectField(TEXT("not"), NotCondition) && NotCondition && NotCondition->IsValid())
	{
		if (EvaluateCondition(*NotCondition, Subject, SourceCard, Event, bContinuousRegistration))
		{
			return false;
		}
	}
	// "source" and "battle_opponent" ask about that card instead of the subject.
	const TSharedPtr<FJsonObject>* Nested = nullptr;
	if (Condition->TryGetObjectField(TEXT("source"), Nested) && Nested && Nested->IsValid())
	{
		const FDuelCard* Live = Engine ? Engine->FindCard(SourceCard.Uid) : nullptr;
		if (!EvaluateCondition(*Nested, Live ? *Live : SourceCard, SourceCard, Event, bContinuousRegistration))
		{
			return false;
		}
	}
	if (Condition->TryGetObjectField(TEXT("event_source"), Nested) && Nested && Nested->IsValid()
		&& !EvaluateCondition(*Nested, Event.SourceCard, SourceCard, Event, bContinuousRegistration))
	{
		return false;
	}
	if (Condition->TryGetObjectField(TEXT("battle_opponent"), Nested) && Nested && Nested->IsValid())
	{
		const FDuelCard* Rival = Engine ? Engine->FindCard(BattleOpponentUid(SourceCard, Event)) : nullptr;
		if (!Rival || !EvaluateCondition(*Nested, *Rival, SourceCard, Event, bContinuousRegistration))
		{
			return false;
		}
	}

	const FString Controller = ReadString(Condition, TEXT("controller"));
	if (!Controller.IsEmpty())
	{
		if (Controller == TEXT("self") && Subject.Controller != SourceCard.Controller) return false;
		if (Controller == TEXT("opponent") && Subject.Controller == SourceCard.Controller) return false;
	}

	bool bHasFaceUp = false;
	if (Condition->TryGetBoolField(TEXT("face_up"), bHasFaceUp) && Subject.bFaceUp != bHasFaceUp)
	{
		return false;
	}

	const FString Position = ReadString(Condition, TEXT("position"));
	if (!Position.IsEmpty() && Position != TEXT("any"))
	{
		if (Position == TEXT("attack") && (Subject.Position != EDuelPosition::Attack || !Subject.bFaceUp)) return false;
		if (Position == TEXT("defense") && (Subject.Position != EDuelPosition::Defense || !Subject.bFaceUp)) return false;
		if (Position == TEXT("face_down") && Subject.bFaceUp
			&& !(Engine && Subject.Uid == Engine->BattleFlippedUid && Event.Trigger == EDEffectTrigger::OnDamageStep)) return false;
	}

	const FString Zone = ReadString(Condition, TEXT("zone"));
	if (!Zone.IsEmpty())
	{
		FString Actual = (!Event.SourceZoneAtEvent.IsEmpty()
			&& Subject.Uid == Event.SourceCard.Uid)
			? Event.SourceZoneAtEvent
			: ZoneStringOf(Subject);
		// ZoneStringOf names zones from the player's seat; a condition names
		// them from the seat of the card that carries it.
		if (SourceCard.Controller == EDuelOwner::Opponent)
		{
			if (Actual.StartsWith(TEXT("self_"))) Actual = TEXT("opponent_") + Actual.RightChop(5);
			else if (Actual.StartsWith(TEXT("opponent_"))) Actual = TEXT("self_") + Actual.RightChop(9);
		}
		const bool bFromFieldSpecial = Event.bFromField && Subject.Uid == Event.SourceCard.Uid
			&& IsFieldZoneString(Zone) && Event.Trigger != EDEffectTrigger::None;
		if (!bFromFieldSpecial)
		{
			if ((Zone == TEXT("self") || Zone == TEXT("opponent")))
			{
				if (!Actual.StartsWith(Zone + TEXT("_"))) return false;
			}
			else if (Actual != Zone)
			{
				return false;
			}
		}
	}

	const FString CardType = ReadString(Condition, TEXT("card_type"));
	if (!CardType.IsEmpty())
	{
		if (CardType == TEXT("Monster") && !Subject.IsMonster()) return false;
		else if (CardType != TEXT("Monster") && !Subject.Data.CardType.Contains(CardType)) return false;
	}
	const FString Subtype = ReadString(Condition, TEXT("subtype"));
	if (!Subtype.IsEmpty() && Subject.Data.Subtype != Subtype
		// The card data files every Ritual Spell under "Normal".
		&& !(Subtype == TEXT("Ritual") && Engine && Engine->IsRitualSpell(Subject))) return false;
	const FString Attribute = ReadString(Condition, TEXT("attribute"));
	if (!Attribute.IsEmpty() && !Subject.HasAttribute(Attribute)) return false;
	const FString MonsterType = ReadString(Condition, TEXT("monster_type"));
	if (!MonsterType.IsEmpty() && Subject.Data.MonsterType != MonsterType) return false;
	const FString Name = ReadString(Condition, TEXT("name"));
	if (!Name.IsEmpty() && Subject.Data.Name != Name) return false;
	const FString NameContains = ReadString(Condition, TEXT("name_contains"));
	if (!NameContains.IsEmpty() && !Subject.Data.Name.Contains(NameContains, ESearchCase::IgnoreCase)) return false;

	auto HasNamedCardOnField = [this, &SourceCard](const FString& Wanted, bool bSubstring) -> bool
	{
		if (!Engine)
		{
			return false;
		}
		for (const FDuelCard& Card : CollectCardsInZone(TEXT("all_cards"), SourceCard.Controller))
		{
			if (!Card.IsValid())
			{
				continue;
			}
			if (bSubstring ? Card.Data.Name.Contains(Wanted, ESearchCase::IgnoreCase) : Card.Data.Name == Wanted)
			{
				return true;
			}
		}
		return false;
	};
	const FString NameOnField = ReadString(Condition, TEXT("name_on_field"));
	if (!NameOnField.IsEmpty() && !HasNamedCardOnField(NameOnField, false)) return false;

	const FString Turn = ReadString(Condition, TEXT("turn"));
	if (!Turn.IsEmpty() && Turn != TEXT("any"))
	{
		const EDuelOwner TurnSide = Event.SourceController;
		if (Turn == TEXT("self") && TurnSide != SourceCard.Controller) return false;
		if (Turn == TEXT("opponent") && TurnSide == SourceCard.Controller) return false;
	}
	const FString PhaseName = ReadString(Condition, TEXT("phase"));
	if (!PhaseName.IsEmpty() && PhaseName != TEXT("any"))
	{
		if (!Engine) return false;
		const bool bBattle = Engine->GetPhase() == EDuelPhase::Battle;
		const bool bMain = Engine->GetPhase() == EDuelPhase::Main1 || Engine->GetPhase() == EDuelPhase::Main2;
		if (PhaseName == TEXT("battle") && !bBattle) return false;
		if (PhaseName == TEXT("main") && !bMain) return false;
	}
	bool bBoolValue = false;
	if (Condition->TryGetBoolField(TEXT("damage_step"), bBoolValue) && bBoolValue
		&& !(Event.bDamageStep || Event.Trigger == EDEffectTrigger::OnDamageStep
			|| Event.Trigger == EDEffectTrigger::OnDamageCalculated))
	{
		return false;
	}
	if (Condition->TryGetBoolField(TEXT("attack_direct"), bBoolValue) && Event.bDirectAttack != bBoolValue) return false;
	if (Condition->TryGetBoolField(TEXT("has_attacked"), bBoolValue) && Subject.bHasAttacked != bBoolValue) return false;
	if (Condition->TryGetBoolField(TEXT("event_source_is_self"), bBoolValue) && bBoolValue
		&& Event.SourceCard.Uid != SourceCard.Uid) return false;
	if (Condition->TryGetBoolField(TEXT("is_turn_player"), bBoolValue) && Engine
		&& (Engine->ActiveSide == SourceCard.Controller) != bBoolValue) return false;
	int32 Number = 0;
	if (Condition->TryGetBoolField(TEXT("is_self"), bBoolValue) && (Subject.Uid == SourceCard.Uid) != bBoolValue) return false;
	if (Condition->TryGetBoolField(TEXT("summoned_this_turn"), bBoolValue) && Engine
		&& (Subject.SummonedTurn == Engine->TurnNumber) != bBoolValue) return false;
	if (Condition->TryGetBoolField(TEXT("level_is_roll"), bBoolValue) && bBoolValue
		&& (LastRandomResult >= 6 ? Subject.Data.Level < 6 : Subject.Data.Level != LastRandomResult)) return false;
	if (Condition->TryGetNumberField(TEXT("tribute_min"), Number) && Event.TributeCount < Number) return false;
	if (Condition->TryGetNumberField(TEXT("monster_deficit_min"), Number) && Engine
		&& Engine->CountMonsters(Other(SourceCard.Controller)) - Engine->CountMonsters(SourceCard.Controller) < Number) return false;
	if (Condition->TryGetNumberField(TEXT("equipped_min"), Number))
	{
		int32 Equipped = 0;
		if (Engine)
		{
			for (EDuelOwner EquipSide : { EDuelOwner::Player, EDuelOwner::Opponent })
			{
				for (const FDuelCard& Spell : Engine->GetSide(EquipSide).Spells)
				{
					// A Trap holding a monster in place is not an Equip Card.
					if (Spell.IsValid() && Spell.EquippedToUid == Subject.Uid
						&& (!Spell.IsTrap() || Spell.Data.Subtype != TEXT("Continuous"))) ++Equipped;
				}
			}
		}
		if (Equipped < Number) return false;
	}

	auto CountConditionZone = [this, &Condition, &SourceCard, &Event](const FString& Zone) -> int32
	{
		const TSharedPtr<FJsonObject>* CountFilter = nullptr;
		Condition->TryGetObjectField(TEXT("count_filter"), CountFilter);
		// A "ref" in a condition compares with the card the event is about (Chain Destruction).
		TGuardValue<FDuelCard> Compared(ReferenceCard, Event.EventCard.Uid > 0 ? Event.EventCard : ReferenceCard);
		return CountMatchingZoneCards(Zone, SourceCard, Event, CountFilter ? *CountFilter : nullptr);
	};
	int32 CountTotal = 0;
	bool bHasCount = false;
	const FString CountZone = ReadString(Condition, TEXT("count_zone"));
	if (!CountZone.IsEmpty())
	{
		bHasCount = true;
		CountTotal += CountConditionZone(CountZone);
	}
	const TArray<TSharedPtr<FJsonValue>>* CountZones = nullptr;
	if (Condition->TryGetArrayField(TEXT("count_zones"), CountZones) && CountZones)
	{
		bHasCount = true;
		for (const TSharedPtr<FJsonValue>& Value : *CountZones)
		{
			if (Value.IsValid())
			{
				CountTotal += CountConditionZone(Value->AsString());
			}
		}
	}
	if (Condition->TryGetNumberField(TEXT("count_min"), Number) && CountTotal < Number) return false;
	if (Condition->TryGetNumberField(TEXT("count_max"), Number) && CountTotal > Number) return false;
	if (bHasCount && Condition->HasField(TEXT("count_min")) == false
		&& Condition->HasField(TEXT("count_max")) == false && CountTotal <= 0)
	{
		return false;
	}

	auto SideCount = [this, &SourceCard](EDuelOwner Side, const FString& What) -> int32
	{
		if (!Engine) return 0;
		const FDuelSide& State = Engine->GetSide(Side);
		if (What == TEXT("hand")) return State.Hand.Num();
		if (What == TEXT("graveyard")) return State.Graveyard.Num();
		if (What == TEXT("banished")) return State.Banished.Num();
		if (What == TEXT("deck")) return State.Deck.Num();
		if (What == TEXT("extra")) return State.Extra.Num();
		if (What == TEXT("monster")) return State.Monsters.FilterByPredicate([](const FDuelCard& C) { return C.IsValid(); }).Num();
		if (What == TEXT("spell_trap")) return State.Spells.FilterByPredicate([](const FDuelCard& C) { return C.IsValid(); }).Num();
		return 0;
	};
	const TPair<FString, FString> MinimumKeys[] = {
		{ TEXT("graveyard_min"), TEXT("graveyard") }, { TEXT("banished_min"), TEXT("banished") },
		{ TEXT("deck_min"), TEXT("deck") }, { TEXT("extra_min"), TEXT("extra") },
		{ TEXT("monster_min"), TEXT("monster") }, { TEXT("spell_trap_min"), TEXT("spell_trap") }
	};
	for (const TPair<FString, FString>& Pair : MinimumKeys)
	{
		if (Condition->TryGetNumberField(*Pair.Key, Number)
			&& SideCount(SourceCard.Controller, Pair.Value) < Number) return false;
	}

	auto EffectiveLevel = [this, &Subject]() -> int32
	{
		return Engine && Engine->FindMonster(Subject.Uid) ? Engine->GetEffectiveLevel(Subject) : Subject.Data.Level;
	};
	auto EffectiveAtk = [this, &Subject]() -> int32
	{
		return Engine && Engine->FindMonster(Subject.Uid) ? Engine->GetAtk(Subject) : Subject.Data.Atk;
	};
	auto EffectiveDef = [this, &Subject]() -> int32
	{
		return Engine && Engine->FindMonster(Subject.Uid) ? Engine->GetDef(Subject) : Subject.Data.Def;
	};

	// Only a monster has a Level, ATK or DEF: "1500 ATK or less" never means a Spell or Trap.
	if (!Subject.IsMonster())
	{
		for (const TCHAR* Key : { TEXT("level_min"), TEXT("level_max"), TEXT("atk_min"), TEXT("atk_max"), TEXT("def_min"), TEXT("def_max") })
		{
			if (Condition->HasField(Key)) return false;
		}
	}
	if (Condition->TryGetNumberField(TEXT("level_min"), Number) && EffectiveLevel() < Number) return false;
	if (Condition->TryGetNumberField(TEXT("level_max"), Number) && EffectiveLevel() > Number) return false;
	if (Condition->TryGetNumberField(TEXT("atk_min"), Number) && EffectiveAtk() < Number) return false;
	if (Condition->TryGetNumberField(TEXT("atk_max"), Number) && EffectiveAtk() > Number) return false;
	if (Condition->TryGetNumberField(TEXT("def_min"), Number) && EffectiveDef() < Number) return false;
	if (Condition->TryGetNumberField(TEXT("def_max"), Number) && EffectiveDef() > Number) return false;

	const FString Ref = ReadString(Condition, TEXT("ref"));
	if (!Ref.IsEmpty())
	{
		if (Ref == TEXT("same_name") && Subject.Data.Name != ReferenceCard.Data.Name) return false;
		if (Ref == TEXT("same_level") && EffectiveLevel() != ReferenceCard.Data.Level) return false;
		if (Ref == TEXT("level_plus_3") && EffectiveLevel() > ReferenceCard.Data.Level + 3) return false;
		if (Ref == TEXT("def_at_most_atk") && EffectiveDef() > ReferenceCardAtk) return false;
		if (Ref == TEXT("def_at_most_own_atk"))
		{
			const FDuelCard* Self = Engine ? Engine->FindMonster(SourceCard.Uid) : nullptr;
			if (EffectiveDef() > (Self ? Engine->GetAtk(*Self) : SourceCard.Data.Atk)) return false;
		}
		if (Ref == TEXT("def_below_atk") && EffectiveDef() >= ReferenceCardAtk) return false;
		if (Ref == TEXT("other_card") && Subject.Uid == ReferenceCard.Uid) return false;
	}
	if (Condition->TryGetBoolField(TEXT("flip_effect"), bBoolValue)
		&& Subject.Data.Description.StartsWith(TEXT("FLIP"), ESearchCase::IgnoreCase) != bBoolValue) return false;
	if (Condition->TryGetBoolField(TEXT("effect_monster"), bBoolValue)
		&& (Subject.IsMonster() && Subject.Data.CardType.Contains(TEXT("Effect"))) != bBoolValue) return false;
	if (Condition->TryGetBoolField(TEXT("token"), bBoolValue) && Subject.bToken != bBoolValue) return false;
	if (Condition->TryGetBoolField(TEXT("special_summoned"), bBoolValue) && Subject.bSpecialSummoned != bBoolValue) return false;
	if (Condition->TryGetBoolField(TEXT("holds_counters"), bBoolValue)
		&& Subject.Data.Description.Contains(TEXT("Spell Counter on this card")) != bBoolValue) return false;
	if (Condition->TryGetBoolField(TEXT("declared"), bBoolValue))
	{
		const FString* Declared = DeclaredValues.Find(SourceCard.Uid);
		const bool bMatches = Declared && (Subject.Data.MonsterType == *Declared || Subject.HasAttribute(*Declared));
		if (bMatches != bBoolValue) return false;
	}
	const FString SummonedBy = ReadString(Condition, TEXT("summoned_by"));
	if (!SummonedBy.IsEmpty() && Subject.SummonedBy != SummonedBy) return false;
	if (Condition->TryGetBoolField(TEXT("battle_destroyed_this_turn"), bBoolValue)
		&& (Engine && Subject.BattleDestroyedTurn == Engine->TurnNumber) != bBoolValue) return false;
	if (Condition->TryGetBoolField(TEXT("fusion_material"), bBoolValue) && Subject.bFusionMaterial != bBoolValue) return false;
	if (Condition->TryGetNumberField(TEXT("same_name_min"), Number) && Engine)
	{
		int32 Copies = 0;
		for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
		{
			for (const FDuelCard& Card : Engine->GetSide(Side).Monsters)
			{
				if (Card.IsValid() && Card.bFaceUp && Card.Data.Name == Subject.Data.Name) ++Copies;
			}
		}
		if (Copies < Number) return false;
	}

	const TSharedPtr<FJsonObject>* Counter = nullptr;
	if (Condition->TryGetObjectField(TEXT("has_counter"), Counter) && Counter && Counter->IsValid())
	{
		const FString CounterName = ReadString(*Counter, TEXT("counter"));
		const int32 Minimum = ReadInt(*Counter, TEXT("min"), 1);
		if (GetCounterCount(Subject.Uid, CounterName) < Minimum)
		{
			return false;
		}
	}

	if (Condition->TryGetNumberField(TEXT("lp_min"), Number)
		&& Engine && Engine->GetSide(SourceCard.Controller).LP < Number) return false;
	if (Condition->TryGetNumberField(TEXT("lp_max"), Number)
		&& Engine && Engine->GetSide(SourceCard.Controller).LP > Number) return false;
	if (Engine)
	{
		const FDuelSide& Own = Engine->GetSide(SourceCard.Controller);
		const FDuelSide& Enemy = Engine->GetSide(Other(SourceCard.Controller));
		if (Condition->TryGetNumberField(TEXT("lp_deficit_min"), Number) && Enemy.LP - Own.LP < Number) return false;
		if (Condition->TryGetNumberField(TEXT("lp_lead_min"), Number) && Own.LP - Enemy.LP < Number) return false;
		if (Condition->TryGetNumberField(TEXT("opponent_hand_min"), Number) && Enemy.Hand.Num() < Number) return false;
		if (Condition->TryGetNumberField(TEXT("opponent_hand_max"), Number) && Enemy.Hand.Num() > Number) return false;
		if (Condition->TryGetNumberField(TEXT("side_counters_min"), Number)
			&& CountSideCounters(SourceCard.Controller, TEXT("spell")) < Number) return false;
	}
	if (Condition->TryGetNumberField(TEXT("opponent_lp_max"), Number)
		&& Engine && Engine->GetSide(Other(SourceCard.Controller)).LP > Number) return false;
	// The hand without the card itself: whether it is played from the hand, was
	// Set before or is already resolving, the same cards are left to pay with.
	auto OtherHandCards = [this, &SourceCard]()
	{
		int32 Count = 0;
		for (const FDuelCard& Card : Engine->GetSide(SourceCard.Controller).Hand) Count += Card.Uid != SourceCard.Uid;
		return Count;
	};
	if (Engine && Condition->TryGetNumberField(TEXT("hand_min"), Number) && OtherHandCards() < Number) return false;
	if (Engine && Condition->TryGetNumberField(TEXT("hand_max"), Number) && OtherHandCards() > Number) return false;

	const FString FieldSpell = ReadString(Condition, TEXT("field_spell"));
	if (!FieldSpell.IsEmpty() && (!Engine || !Engine->HasField(SourceCard.Controller, *FieldSpell)))
	{
		return false;
	}

	const FString SummonType = ReadString(Condition, TEXT("summon_type"));
	if (!SummonType.IsEmpty() && SummonType != TEXT("any") && Event.SummonType != SummonType)
	{
		return false;
	}

	const FString Reason = ReadString(Condition, TEXT("reason"));
	if (!Reason.IsEmpty() && !Event.Reason.Contains(Reason))
	{
		return false;
	}

	const FString Custom = ReadString(Condition, TEXT("custom"));
	if (!Custom.IsEmpty())
	{
		if (!(bContinuousRegistration && Custom == TEXT("battle_involving_self")))
		{
			if (!EvaluateCustomCondition(Custom, Subject, SourceCard, Event))
			{
				return false;
			}
		}
	}
	return true;
}

bool FDAEffectRuntime::MatchesFilter(const FDuelCard& Candidate, const TSharedPtr<FJsonObject>& Filter,
	const FDuelCard& SourceCard, const FDEffectEvent& Event) const
{
	return !Filter.IsValid() || EvaluateCondition(Filter, Candidate, SourceCard, Event);
}

TArray<FDuelCard> FDAEffectRuntime::CollectCardsInZone(const FString& Zone, EDuelOwner Side) const
{
	TArray<FDuelCard> Result;
	if (!Engine)
	{
		return Result;
	}

	auto AddSide = [&Result, Zone](const FDuelSide& State, const TCHAR* Prefix)
	{
		const FString P(Prefix);
		auto AddArray = [&Result](const TArray<FDuelCard>& Cards)
		{
			for (const FDuelCard& Card : Cards)
			{
				if (Card.IsValid())
				{
					Result.Add(Card);
				}
			}
		};
		if (Zone == P + TEXT("_monster") || Zone == TEXT("all_monsters") || Zone == TEXT("any_monster"))
		{
			AddArray(State.Monsters);
		}
		if (Zone == P + TEXT("_spell_trap") || Zone == TEXT("all_spell_traps") || Zone == TEXT("any_spell_trap"))
		{
			AddArray(State.Spells);
			if (State.Field.IsValid()) Result.Add(State.Field);
		}
		if (Zone == P + TEXT("_field"))
		{
			if (State.Field.IsValid()) Result.Add(State.Field);
		}
		if (Zone == P + TEXT("_hand") || Zone == TEXT("all_hands"))
		{
			AddArray(State.Hand);
		}
		if (Zone == P + TEXT("_deck") || Zone == TEXT("deck") || Zone == TEXT("deck_top"))
		{
			if (Zone == TEXT("deck_top"))
			{
				if (State.Deck.Num() > 0) Result.Add(State.Deck.Last());
			}
			else
			{
				AddArray(State.Deck);
			}
		}
		if (Zone == P + TEXT("_graveyard") || Zone == TEXT("graveyard"))
		{
			AddArray(State.Graveyard);
		}
		if (Zone == P + TEXT("_banished") || Zone == TEXT("banished"))
		{
			AddArray(State.Banished);
		}
		if (Zone == P + TEXT("_extra") || Zone == TEXT("extra"))
		{
			AddArray(State.Extra);
		}
		if (Zone == TEXT("all_cards") || Zone == P || Zone == P + TEXT("_all"))
		{
			AddArray(State.Monsters);
			AddArray(State.Spells);
			if (State.Field.IsValid()) Result.Add(State.Field);
			if (Zone != TEXT("all_cards")) AddArray(State.Hand);
		}
		if (Zone == P + TEXT("_field_cards"))
		{
			AddArray(State.Monsters);
			AddArray(State.Spells);
			if (State.Field.IsValid()) Result.Add(State.Field);
		}
		if (Zone == P + TEXT("_hand_deck_graveyard"))
		{
			AddArray(State.Hand);
			AddArray(State.Deck);
			AddArray(State.Graveyard);
		}
		if (Zone == P + TEXT("_hand_deck") || Zone == P + TEXT("_hand_deck_extra"))
		{
			AddArray(State.Hand);
			AddArray(State.Deck);
			if (Zone == P + TEXT("_hand_deck_extra")) AddArray(State.Extra);
		}
		if (Zone == TEXT("all_cards_and_hands"))
		{
			AddArray(State.Monsters);
			AddArray(State.Spells);
			if (State.Field.IsValid()) Result.Add(State.Field);
			AddArray(State.Hand);
		}
	};

	const bool bBoth = Zone == TEXT("any_monster") || Zone == TEXT("all_monsters")
		|| Zone == TEXT("any_spell_trap") || Zone == TEXT("all_spell_traps")
		|| Zone == TEXT("all_hands") || Zone == TEXT("all_cards")
		|| Zone == TEXT("all_cards_and_hands")
		|| Zone == TEXT("graveyard") || Zone == TEXT("deck") || Zone == TEXT("banished")
		|| Zone == TEXT("hand") || Zone == TEXT("extra");
	if (bBoth || Zone.StartsWith(TEXT("self")) || Zone == TEXT("all_cards"))
	{
		AddSide(Engine->GetSide(Side), TEXT("self"));
	}
	if (bBoth || Zone.StartsWith(TEXT("opponent")) || Zone == TEXT("all_cards"))
	{
		AddSide(Engine->GetSide(Other(Side)), TEXT("opponent"));
	}
	return Result;
}

TArray<FDuelCard> FDAEffectRuntime::CollectCandidates(const FString& Zone, const FDuelCard& SourceCard,
	const FDEffectEvent& Event) const
{
	if (!Engine)
	{
		return TArray<FDuelCard>();
	}
	if (Zone == TEXT("trigger_source"))
	{
		TArray<FDuelCard> Result;
		if (const FDuelCard* Card = Engine->FindCard(Event.EventCard.Uid))
		{
			Result.Add(*Card);
		}
		return Result;
	}
	if (Zone == TEXT("attacking_monster"))
	{
		TArray<FDuelCard> Result;
		if (const FDuelCard* Card = Engine->FindMonster(Event.AttackerUid))
		{
			Result.Add(*Card);
		}
		return Result;
	}
	if (Zone == TEXT("attack_target"))
	{
		TArray<FDuelCard> Result;
		if (const FDuelCard* Card = Engine->FindMonster(Event.AttackTargetUid))
		{
			Result.Add(*Card);
		}
		return Result;
	}
	if (Zone == TEXT("chain_link"))
	{
		TArray<FDuelCard> Result;
		const TArray<FDuelChainLink>& Links = Engine->GetChainLinks();
		const int32 WantedLink = Event.ChainLink > 0 ? Event.ChainLink : (Links.Num() > 0 ? Links.Last().LinkIndex : 0);
		for (const FDuelChainLink& Link : Links)
		{
			if (Link.LinkIndex == WantedLink)
			{
				if (const FDuelCard* Card = Engine->FindCard(Link.CardUid))
				{
					Result.Add(*Card);
				}
				break;
			}
		}
		return Result;
	}
	if (Zone == TEXT("equipped_monster"))
	{
		TArray<FDuelCard> Result;
		const FDuelCard* Source = Engine->FindCard(SourceCard.Uid);
		const int32 EquippedUid = Source ? Source->EquippedToUid : SourceCard.EquippedToUid;
		if (EquippedUid != 0)
		{
			if (const FDuelCard* Card = Engine->FindMonster(EquippedUid))
			{
				Result.Add(*Card);
			}
		}
		return Result;
	}
	return CollectCardsInZone(Zone, SourceCard.Controller);
}

TArray<FDuelCard> FDAEffectRuntime::CollectAllCards() const
{
	return CollectCardsInZone(TEXT("all_cards"), EDuelOwner::Player);
}

bool FDAEffectRuntime::IsSourceAvailable(const FDEffectScript& Script, const FDuelCard& Source,
	const FDEffectEvent& Event) const
{
	if (!Engine || Source.Uid <= 0)
	{
		return false;
	}
	const FDuelCard* Live = Engine->FindCard(Source.Uid);
	if (!Live)
	{
		// A leave-field trigger is dispatched after the card has been removed
		// from its zone.  The event carries the last known card snapshot, so the
		// source-bound script can still run without a live zone lookup.
		if (Script.Trigger == EDEffectTrigger::OnRemovedFromField
			&& Event.Trigger == EDEffectTrigger::OnRemovedFromField
			&& Event.SourceCard.Uid == Source.Uid
			&& Event.bFromField)
		{
			return true;
		}
		return false;
	}
	if ((Live->IsTrap() && bTrapActivationLocked) || (Live->IsSpell() && bSpellEffectsNegated && Live->bFaceUp))
	{
		return false;
	}
	if ((Live->IsSpell() || Live->IsTrap()) && !Live->bFaceUp && Engine->FindSpellTrap(Live->Uid))
	{
		// Set cards that may not answer this attack or summon.
		const FDuelCard* Attacker = Event.AttackerUid > 0 ? Engine->FindMonster(Event.AttackerUid) : nullptr;
		if (Attacker && Attacker->Controller != Live->Controller && AreAttackResponsesLocked(Attacker->Uid)) return false;
		if (Live->IsTrap() && (TrapLockSides.Contains(static_cast<uint8>(Live->Controller))
			|| (IsSummonTrigger(Event.Trigger) && Event.SummonType == TEXT("normal")
				&& Event.EventCard.Controller != Live->Controller && AreSummonResponsesLocked(Event.EventCard.Uid))))
		{
			return false;
		}
	}
	const FString Zone = ZoneStringOf(*Live);

	if (Script.Trigger == EDEffectTrigger::Manual
		|| Script.Trigger == EDEffectTrigger::InherentSummon)
	{
		if (Live->IsMonster() && Live->bFaceUp && Zone.Contains(TEXT("monster"))
			&& Engine->IsMainPhase() && !Engine->bWinnerSet)
		{
			return true;
		}
		if (Script.Trigger == EDEffectTrigger::InherentSummon && Live->IsMonster()
			&& Zone.Contains(TEXT("hand")) && Engine->IsMainPhase() && !Engine->bWinnerSet)
		{
			return true;
		}
		if (Script.Trigger == EDEffectTrigger::Manual && Engine->IsMainPhase() && !Engine->bWinnerSet)
		{
			// Face-up Spells/Traps, equipped Union monsters, and hand cards
			// whose text says they work from the hand.
			return Zone.Contains(TEXT("hand"))
				? ReadString(Script.Condition, TEXT("zone")) == TEXT("self_hand")
				: Live->bFaceUp && Zone.Contains(TEXT("spell_trap"));
		}
		return false;
	}
	if (Script.Trigger == EDEffectTrigger::Continuous
		|| Script.Trigger == EDEffectTrigger::EquipContinuous
		|| Script.Trigger == EDEffectTrigger::FieldContinuous)
	{
		return Live->bFaceUp && (Zone.Contains(TEXT("monster")) || Zone.Contains(TEXT("spell_trap")) || Zone.Contains(TEXT("field")));
	}
	if (Script.Trigger == EDEffectTrigger::OnActivate)
	{
		return true;
	}
	if (!Live->bFaceUp && ShouldStayOnFieldAfterActivation(*Live) && Engine->FindSpellTrap(Live->Uid))
	{
		// A Set Continuous card does nothing until it is activated.
		return false;
	}
	if (Live->IsTrap()
		&& (Script.Trigger == EDEffectTrigger::OnSummon
			|| Script.Trigger == EDEffectTrigger::OnAttackDeclared
			|| Script.Trigger == EDEffectTrigger::OnAttackTarget
			|| Script.Trigger == EDEffectTrigger::OnBattleStart
			|| Script.Trigger == EDEffectTrigger::OnStandby
			|| Script.Trigger == EDEffectTrigger::OnSet
			|| Script.Trigger == EDEffectTrigger::OnDamageCalculated
			|| Script.Trigger == EDEffectTrigger::OnDamageTaken
			|| ((Script.Trigger == EDEffectTrigger::OnDestroy
				|| Script.Trigger == EDEffectTrigger::OnSentToGraveyard
				|| Script.Trigger == EDEffectTrigger::OnPositionChange) && Event.SourceCard.Uid != Live->Uid)))
	{
		// A Continuous Trap keeps watching from its face-up place.
		if (ShouldStayOnFieldAfterActivation(*Live)) return Live->bFaceUp;
		return !Live->bFaceUp && !Engine->IsSetTooRecently(*Live);
	}
	return true;
}

bool FDAEffectRuntime::IsOncePerTurnBlocked(const FDEffectScript& Script, const FDuelCard& Source) const
{
	const FString Key = ScriptKey(Source.Uid, Script);
	return (Script.bOncePerTurn && UsedThisTurn.Contains(Key))
		|| (Script.bOncePerDuel && UsedThisDuel.Contains(Key));
}

void FDAEffectRuntime::MarkUsed(const FDEffectScript& Script, const FDuelCard& Source)
{
	const FString Key = ScriptKey(Source.Uid, Script);
	if (Script.bOncePerTurn)
	{
		UsedThisTurn.Add(Key);
	}
	if (Script.bOncePerDuel)
	{
		UsedThisDuel.Add(Key);
	}
}

bool FDAEffectRuntime::CanBegin(const FDEffectScript& Script, const FDuelCard& SourceCard, const FDEffectEvent& Event) const
{
	TArray<int32> Targets;
	TArray<int32> Candidates;
	bool bPrompt = false;
	EDuelOwner Chooser = SourceCard.Controller;
	int32 Min = 0;
	int32 Max = 0;
	FString Prompt;
	if (!ResolveScriptTarget(Script, SourceCard, Event, Targets, Candidates, bPrompt, Chooser, Min, Max, Prompt)) return false;
	// "All monsters" of none is nothing to do: the card stays where it is.
	if (Candidates.Num() == 0 && Script.Target.IsValid() && !ReadBool(Script.Target, TEXT("optional"), false)) return false;
	// A Union monster needs a zone to move to; without one it would be lost.
	if (ScriptHasOperation(Script, TEXT("union_equip")) && Engine->EmptySpellZone(SourceCard.Controller) == INDEX_NONE) return false;
	if (ScriptHasOperation(Script, TEXT("union_unequip")) && Engine->EmptyMonsterZone(SourceCard.Controller) == INDEX_NONE) return false;
	FDEffectContext Context;
	Context.Script = Script;
	Context.SourceCard = SourceCard;
	Context.Event = Event;
	FString Error;
	for (const TSharedPtr<FJsonObject>& Cost : Script.Costs)
	{
		if (!CanPayCost(Cost, Context, Error)) return false;
	}
	return true;
}

bool FDAEffectRuntime::TryStartScript(const FDEffectScript& Script, const FDuelCard& SourceCard,
	const FDEffectEvent& Event)
{
	if (!Engine || !Script.IsValid() || Engine->bWinnerSet)
	{
		return false;
	}
	if (Script.Trigger == EDEffectTrigger::Continuous
		|| Script.Trigger == EDEffectTrigger::EquipContinuous
		|| Script.Trigger == EDEffectTrigger::FieldContinuous)
	{
		return false;
	}
	// A card whose cost is paid was activated legally; paying may be what changed the board since.
	const bool bPaid = Event.Trigger == EDEffectTrigger::OnActivate && PaidActivations.Contains(SourceCard.Uid);
	if ((!bPaid && IsOncePerTurnBlocked(Script, SourceCard)) || !IsSourceAvailable(Script, SourceCard, Event))
	{
		return false;
	}

	const FDuelCard ConditionSubject = Event.EventCard.Uid > 0 ? Event.EventCard : SourceCard;
	if (!bPaid && !EvaluateCondition(Script.Condition, ConditionSubject, SourceCard, Event))
	{
		return false;
	}
	if (Event.Trigger != EDEffectTrigger::OnActivate && !CanBegin(Script, SourceCard, Event))
	{
		// Nobody is asked about an effect without a target or with a cost out of reach.
		return false;
	}
	if (ShouldDeferPlayerTrap(Script, SourceCard))
	{
		// The player decides when (and whether) this Trap answers the event;
		// the engine offers it in the matching response window.
		const bool bAlreadyQueued = DeferredResponses.ContainsByPredicate(
			[&Script, &SourceCard](const FDeferredResponse& Existing)
			{
				return Existing.SourceCard.Uid == SourceCard.Uid && Existing.Script.Id == Script.Id;
			});
		if (!bAlreadyQueued)
		{
			FDeferredResponse Response;
			Response.Script = Script;
			Response.SourceCard = SourceCard;
			Response.Event = Event;
			DeferredResponses.Add(Response);
		}
		return false;
	}

	FDEffectContext Context;
	Context.Script = Script;
	Context.SourceCard = SourceCard;
	Context.Event = Event;
	Context.Chooser = SourceCard.Controller;

	if (Script.bOptional && !bForceDeferredStart)
	{
		const FString Prompt = FString::Printf(TEXT("Activate %s?"), *CardName(SourceCard));
		if (SourceCard.Controller == EDuelOwner::Player)
		{
			++PromptCount;
			const int32 RequestId = Engine->RequestOptionalTrigger(SourceCard, Prompt, true,
				[this, Context](bool bActivate)
				{
					ContinueAfterOptional(Context, bActivate);
				});
			if (RequestId == 0)
			{
				--PromptCount;
				return false;
			}
		}
		else
		{
			// The AI declines an optional effect that would only cost it.
			ContinueAfterOptional(Context, EstimateScript(Script, SourceCard, Event) > 0);
		}
		return true;
	}

	ContinueToTargets(Context);
	return true;
}

void FDAEffectRuntime::ContinueAfterOptional(FDEffectContext Context, bool bActivate)
{
	if (!bActivate || !Engine || Engine->bWinnerSet)
	{
		return;
	}
	ContinueToTargets(Context);
}

void FDAEffectRuntime::ContinueToTargets(FDEffectContext Context)
{
	if (!Engine || Engine->bWinnerSet)
	{
		return;
	}
	if (!Context.Script.Target.IsValid())
	{
		ContinueAfterTargets(Context, TArray<int32>());
		return;
	}

	TArray<int32> TargetUids;
	TArray<int32> CandidateUids;
	bool bNeedsPrompt = false;
	EDuelOwner Chooser = Context.SourceCard.Controller;
	int32 Min = 0;
	int32 Max = 0;
	FString Prompt;
	if (!ResolveScriptTarget(Context.Script, Context.SourceCard, Context.Event, TargetUids,
		CandidateUids, bNeedsPrompt, Chooser, Min, Max, Prompt))
	{
		++FailedScripts;
		Engine->Log(FString::Printf(TEXT("%s finds no target."), *CardName(Context.SourceCard)), TEXT("effect"));
		return;
	}
	Context.Chooser = Chooser;
	if (!bNeedsPrompt)
	{
		ContinueAfterTargets(Context, TargetUids);
		return;
	}

	FDuelChoiceRequest Request;
	Request.Type = CandidateUids.Num() > 1 ? EDuelChoiceType::SelectCards : EDuelChoiceType::SelectCard;
	Request.Prompt = Prompt;
	Request.Side = Chooser;
	Request.MinSelections = Min;
	Request.MaxSelections = Max;
	Request.SourceCardUid = Context.SourceCard.Uid;
	Request.SourceCardId = Context.SourceCard.Data.Id;
	Request.bCancellable = Min == 0;
	Request.Context = Context.Script.Id;

	for (int32 Uid : CandidateUids)
	{
		const FDuelCard* Card = Engine->FindCard(Uid);
		if (!Card)
		{
			continue;
		}
		FDuelChoiceOption Option;
		Option.Id = Uid;
		Option.Label = Engine->DescribeChoiceCard(*Card);
		Option.CardUid = Uid;
		Option.CardId = Card->Data.Id;
		Option.Zone = EDuelZone::None;
		Request.Options.Add(Option);
	}
	// Preselected for the player, played as is by the AI.
	Request.DefaultOptionIds = BestTargets(Context.Script, Context.SourceCard, CandidateUids, Chooser, Min, Max);

	++PromptCount;
	if (Engine->RequestChoice(Request,
		[this, Context](const FDuelChoiceRequest&, const TArray<int32>& OptionIds)
		{
			ContinueAfterTargets(Context, OptionIds);
		}) == 0)
	{
		++FailedScripts;
	}
}

bool FDAEffectRuntime::ResolveScriptTarget(const FDEffectScript& Script, const FDuelCard& SourceCard,
	const FDEffectEvent& Event, TArray<int32>& OutUids, TArray<int32>& OutCandidateUids,
	bool& bOutNeedsPrompt, EDuelOwner& OutChooser, int32& OutMin, int32& OutMax, FString& OutPrompt) const
{
	OutUids.Reset();
	OutCandidateUids.Reset();
	bOutNeedsPrompt = false;
	OutChooser = SourceCard.Controller;
	OutMin = 0;
	OutMax = 0;

	if (!Script.Target.IsValid())
	{
		return true;
	}
	const FString Zone = ReadString(Script.Target, TEXT("zone"));
	if (Zone.IsEmpty())
	{
		return false;
	}

	const TSharedPtr<FJsonObject>* Filter = nullptr;
	Script.Target->TryGetObjectField(TEXT("filter"), Filter);
	// An Equip Spell is equipped to a face-up monster its controller controls.
	// The shipped scripts use "any_monster" as a shorthand, which would
	// otherwise let the player equip the opponent's monsters (and would offer
	// face-down monsters that cannot legally hold an Equip Spell).
	const bool bEquipScript = ScriptHasOperation(Script, TEXT("equip"))
		&& !Zone.StartsWith(TEXT("opponent"));
	const bool bBanishes = Script.Operations.ContainsByPredicate([](const TSharedPtr<FJsonObject>& Operation)
	{
		return ReadString(Operation, TEXT("op")) == TEXT("banish") && ReadString(Operation, TEXT("target")) == TEXT("$target");
	});
	for (const FDuelCard& Candidate : CollectCandidates(Zone, SourceCard, Event))
	{
		// A Spell leaves the hand before it resolves, so it cannot pick itself there.
		if (Script.Trigger == EDEffectTrigger::OnActivate && SourceCard.IsSpell()
			&& Candidate.Uid == SourceCard.Uid && Zone.Contains(TEXT("hand")))
		{
			continue;
		}
		// Equip Spells go on any face-up monster (either side); the AI's
		// default answer still prefers its own strongest monster.
		if (bEquipScript && (!Candidate.bFaceUp || !Candidate.IsMonster()))
		{
			continue;
		}
		if (bBanishes && IsBanishBlocked(Candidate, SourceCard.Controller))
		{
			continue;
		}
		if (MatchesFilter(Candidate, Filter ? *Filter : nullptr, SourceCard, Event))
		{
			OutCandidateUids.Add(Candidate.Uid);
		}
	}
	NarrowPicks(Script.Target, OutCandidateUids);

	int32 Min = 1;
	int32 Max = 1;
	const TSharedPtr<FJsonObject>* CountObject = nullptr;
	if (Script.Target->TryGetObjectField(TEXT("count"), CountObject) && CountObject && CountObject->IsValid())
	{
		Min = ReadInt(*CountObject, TEXT("min"), 1);
		Max = ReadInt(*CountObject, TEXT("max"), Min);
	}
	else
	{
		FString CountString;
		if (Script.Target->TryGetStringField(TEXT("count"), CountString) && CountString == TEXT("all"))
		{
			Min = OutCandidateUids.Num();
			Max = OutCandidateUids.Num();
		}
		else
		{
			int32 Count = 1;
			if (Script.Target->TryGetNumberField(TEXT("count"), Count))
			{
				Min = Count;
				Max = Count;
			}
		}
	}
	if (ReadBool(Script.Target, TEXT("optional"), false))
	{
		Min = 0;
	}
	Max = FMath::Min(Max, OutCandidateUids.Num());
	if (Min > OutCandidateUids.Num() || Min > Max || Max < 0)
	{
		return false;
	}
	OutMin = Min;
	OutMax = Max;
	const FString ChooserValue = ReadString(Script.Target, TEXT("chooser"), TEXT("controller"));
	if (ChooserValue == TEXT("opponent"))
	{
		OutChooser = Other(SourceCard.Controller);
	}
	else if (ChooserValue == TEXT("random"))
	{
		OutUids.Reset();
		const int32 SelectCount = FMath::Min(Max, OutCandidateUids.Num());
		TArray<int32> Pool = OutCandidateUids;
		for (int32 I = 0; I < SelectCount && Pool.Num() > 0; ++I)
		{
			const int32 Index = Engine ? Engine->Random.RandRange(0, Pool.Num() - 1) : 0;
			OutUids.Add(Pool[Index]);
			Pool.RemoveAt(Index);
		}
		return true;
	}
	else
	{
		OutChooser = SourceCard.Controller;
	}

	if (Min == 0 && Max == 0)
	{
		return true;
	}
	if (Min == Max && Min == OutCandidateUids.Num())
	{
		OutUids = OutCandidateUids;
		return true;
	}
	if (Min == 0 && OutCandidateUids.Num() == 0)
	{
		return true;
	}

	bOutNeedsPrompt = true;
	if (bEquipScript)
	{
		OutPrompt = FString::Printf(TEXT("Choose a face-up monster to equip with %s."),
			*CardName(SourceCard));
	}
	else
	{
		const FString HowMany = Max == 1 ? FString(TEXT("a card")) : (Min == Max
			? FString::Printf(TEXT("%d cards"), Max) : FString::Printf(TEXT("%d to %d cards"), Min, Max));
		OutPrompt = FString::Printf(TEXT("%s: choose %s."), *CardName(SourceCard), *HowMany);
	}
	return true;
}

void FDAEffectRuntime::ContinueAfterTargets(FDEffectContext Context, const TArray<int32>& TargetUids)
{
	if (!Engine || Engine->bWinnerSet)
	{
		return;
	}
	Context.TargetUids = TargetUids;
	if (Context.TargetUids.Num() == 0 && Context.Script.Target.IsValid()
		&& !ReadBool(Context.Script.Target, TEXT("optional"), false))
	{
		++FailedScripts;
		return;
	}

	ContinueScript(Context);
}

void FDAEffectRuntime::ContinueScript(FDEffectContext Context)
{
	if (!Engine || Engine->bWinnerSet)
	{
		return;
	}
	if (const FDEffectContext* Paid = !Context.bCostsPaid && !Context.bCostsOnly && Context.Script.Trigger == EDEffectTrigger::OnActivate
		? PaidActivations.Find(Context.SourceCard.Uid) : nullptr)
	{
		Context.CostUids = Paid->CostUids;
		SetReference(Context);
		if (Context.Script.Costs.ContainsByPredicate([](const TSharedPtr<FJsonObject>& Cost) { return ReadString(Cost, TEXT("op")) == TEXT("tribute"); }))
		{
			Context.Reference = Paid->Reference;
			Context.ReferenceAtk = Paid->ReferenceAtk;
		}
		Context.bCostsPaid = true;
		PaidActivations.Remove(Context.SourceCard.Uid);
	}
	if (!Context.bCostsPaid)
	{
		for (const TSharedPtr<FJsonObject>& Cost : Context.Script.Costs)
		{
			if (RequestStepPick(Context, Cost))
			{
				return;
			}
		}
	}

	const bool bPreviousExecuting = bExecuting;
	bExecuting = true;
	FString Error;
	if (!Context.bCostsPaid)
	{
		SetReference(Context);
		if (!PayCosts(Context, Error))
		{
			++FailedScripts;
			Engine->Log(FString::Printf(TEXT("The cost of %s cannot be paid any more."), *CardName(Context.SourceCard)), TEXT("effect"));
			Engine->Log(FString::Printf(TEXT("Effect %s cost failed: %s"), *Context.Script.Id, *Error), TEXT("debug"));
			bExecuting = bPreviousExecuting;
			if (!bPreviousExecuting && !bDispatchingEvents)
			{
				DrainPendingEvents();
			}
			return;
		}
		Context.bCostsPaid = true;
		MarkUsed(Context.Script, Context.SourceCard);
	}
	if (Context.bCostsOnly)
	{
		if (Context.bKeepPayment) PaidActivations.Add(Context.SourceCard.Uid, Context);
		bExecuting = bPreviousExecuting;
		if (!bPreviousExecuting && !bDispatchingEvents)
		{
			DrainPendingEvents();
		}
		return;
	}
	if (!Context.bNegationOffered && Context.OperationIndex == 0 && Context.SourceCard.IsMonster()
		&& Context.Script.Trigger != EDEffectTrigger::InherentSummon)
	{
		Context.bNegationOffered = true;
		bExecuting = bPreviousExecuting;
		const FDEffectContext Waiting = Context;
		if (Engine->OfferMonsterNegation(Context.SourceCard, [this, Waiting](bool bNegated)
			{
				if (!bNegated)
				{
					ContinueScript(Waiting);
					return;
				}
				if (!bExecuting && !bDispatchingEvents) DrainPendingEvents();
				RecomputeContinuous();
				Engine->CheckWinner();
			}))
		{
			return;
		}
		bExecuting = true;
	}

	if (Context.OperationIndex == 0)
	{
		// "Its ATK" still means something after the effect removed the monster.
		TArray<int32> Involved = Context.TargetUids;
		Involved.Add(Context.SourceCard.Uid);
		Involved.Add(Context.Event.EventCard.Uid);
		Involved.Add(Context.Event.AttackerUid);
		Involved.Add(Context.Event.AttackTargetUid);
		for (int32 Uid : Involved)
		{
			if (const FDuelCard* Monster = Engine->FindMonster(Uid))
			{
				Context.Stats.Add(Uid, { Engine->GetAtk(*Monster), Engine->GetDef(*Monster) });
			}
		}
		FDuelCard* Trap = Engine->FindSpellTrap(Context.SourceCard.Uid);
		if (Trap && Trap->IsTrap() && !Trap->bFaceUp && Context.Script.Trigger != EDEffectTrigger::OnActivate)
		{
			// The AI's event Traps start here without a chain window.
			if (Trap->Uid == Engine->AnnouncedTrapUid) Trap->bFaceUp = true;
			else Engine->RevealActivatedTrap(*Trap, Trap->Controller);
			Engine->AnnouncedTrapUid = 0;
		}
	}

	bool bSucceeded = true;
	if (Context.OperationIndex == 0) LastMovedCount = 0;
	while (Context.OperationIndex < Context.Script.Operations.Num() && !Engine->bWinnerSet)
	{
		const TSharedPtr<FJsonObject> Operation = Context.Script.Operations[Context.OperationIndex];
		ReferenceCard = Context.Reference;
		ReferenceCardAtk = Context.ReferenceAtk;
		// The pick may be answered later (or at once): this call is finished
		// either way and must not count as "executing" meanwhile.
		bExecuting = bPreviousExecuting;
		if (RequestStepPick(Context, Operation))
		{
			return;
		}
		bool bSuspended = false;
		if (ResolveStepOption(Context, bSuspended))
		{
			if (bSuspended) return;
			// The operation was replaced by what was chosen.
			continue;
		}
		bExecuting = true;
		++Context.OperationIndex;
		if (!ExecuteOperation(Operation, Context, Error))
		{
			bSucceeded = false;
			break;
		}
		if (SplicedOperations.Num() > 0)
		{
			for (int32 I = 0; I < SplicedOperations.Num(); ++I) Context.Script.Operations.Insert(SplicedOperations[I], Context.OperationIndex + I);
			SplicedOperations.Reset();
		}
	}
	if (bSucceeded)
	{
		++ExecutedScripts;
		ExecutedScriptIds.Add(Context.Script.Id);
	}
	else
	{
		++FailedScripts;
		Engine->Log(FString::Printf(TEXT("Effect %s failed: %s"), *Context.Script.Id, *Error), TEXT("debug"));
	}
	bExecuting = true;
	FinishScript(Context);
	bExecuting = bPreviousExecuting;

	// A manual activation is not inside FireEvent, so its effect-driven events
	// have to be drained here once the script is no longer on the stack.
	if (!bPreviousExecuting && !bDispatchingEvents)
	{
		DrainPendingEvents();
	}

	if (!Engine->bWinnerSet)
	{
		RecomputeContinuous();
		// This effect may have been the last thing a card was waiting for (Spark Gun's third shot).
		if (!bPreviousExecuting && !bDispatchingEvents) ProcessSelfDestructs();
		Engine->CheckWinner();
	}
	if (Context.Script.Trigger == EDEffectTrigger::InherentSummon && !Engine->bWinnerSet)
	{
		if (FDuelCard* Placed = Engine->FindMonster(Context.SourceCard.Uid))
		{
			Engine->TriggerSummonTraps(*Placed, false);
		}
	}
}

void FDAEffectRuntime::FinishScript(const FDEffectContext& Context)
{
	// Runtime-triggered Trap Cards are not sent to the Graveyard by the legacy
	// activation path.  Do it here for one-shot Trap scripts.
	if (Context.SourceCard.IsTrap()
		&& !ShouldStayOnFieldAfterActivation(Context.SourceCard)
		&& Context.Script.Duration != TEXT("while_face_up")
		&& Context.Script.Trigger != EDEffectTrigger::Continuous)
	{
		if (FDuelCard* Trap = Engine->FindSpellTrap(Context.SourceCard.Uid))
		{
			Engine->SendResolvedTrap(Trap->Uid);
		}
	}
}

void FDAEffectRuntime::SetReference(FDEffectContext& Context) const
{
	// The Tributed monster, else the target, else the card the event is about.
	int32 Uid = 0;
	for (const TSharedPtr<FJsonObject>& Cost : Context.Script.Costs)
	{
		TArray<int32> Offered;
		if (Uid == 0 && ReadString(Cost, TEXT("op")) == TEXT("tribute")) ResolveCostTargets(Cost, Context, Offered);
		if (Offered.Num() > 0) Uid = Offered[0];
	}
	if (Uid == 0 && Context.TargetUids.Num() > 0) Uid = Context.TargetUids[0];
	if (Uid == 0) Uid = Context.Event.EventCard.Uid;
	const FDuelCard* Card = Engine->FindCard(Uid);
	Context.Reference = Card ? *Card : Context.Event.EventCard;
	Context.ReferenceAtk = Card && Engine->FindMonster(Uid) ? Engine->GetAtk(*Card) : Context.Reference.Data.Atk;
	if (Card && Engine->FindMonster(Uid)) Context.Reference.Data.Level = Engine->GetEffectiveLevel(*Card);
}

TArray<FString> FDAEffectRuntime::DeclareOptions(const FString& Mode) const
{
	TArray<FString> Options;
	if (Mode == TEXT("attribute"))
	{
		Options = { TEXT("DARK"), TEXT("EARTH"), TEXT("FIRE"), TEXT("LIGHT"), TEXT("WATER"), TEXT("WIND") };
	}
	else if (Mode == TEXT("monster_type"))
	{
		Options = { TEXT("Aqua"), TEXT("Beast"), TEXT("Beast-Warrior"), TEXT("Dinosaur"), TEXT("Dragon"),
			TEXT("Fairy"), TEXT("Fiend"), TEXT("Fish"), TEXT("Insect"), TEXT("Machine"), TEXT("Plant"), TEXT("Pyro"),
			TEXT("Reptile"), TEXT("Rock"), TEXT("Sea Serpent"), TEXT("Spellcaster"), TEXT("Thunder"),
			TEXT("Warrior"), TEXT("Winged Beast"), TEXT("Zombie") };
	}
	else
	{
		// Only the Types that are face-up right now make sense to name.
		for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
		{
			for (const FDuelCard& Card : Engine->GetSide(Side).Monsters)
			{
				if (Card.IsValid() && Card.bFaceUp) Options.AddUnique(Card.Data.MonsterType);
			}
		}
	}
	return Options;
}

FString FDAEffectRuntime::BestDeclaration(const FString& Mode, const TArray<FString>& Options, EDuelOwner Side) const
{
	FString Best = Options.Num() > 0 ? Options[0] : FString();
	int32 BestScore = TNumericLimits<int32>::Lowest();
	for (const FString& Option : Options)
	{
		int32 Score = 0;
		for (EDuelOwner Seat : { EDuelOwner::Player, EDuelOwner::Opponent })
		{
			const int32 Sign = Seat == Side ? -1 : 1;
			for (const FDuelCard& Card : Engine->GetSide(Seat).Monsters)
			{
				if (!Card.IsValid() || !Card.bFaceUp) continue;
				if (Card.Data.MonsterType == Option || Card.HasAttribute(Option)) Score += Sign * Engine->AiFieldValue(Card, Side);
			}
			// What the opponent has shown so far says what else to expect.
			for (const FDuelCard& Card : Engine->GetSide(Seat).Graveyard)
			{
				if (Seat != Side && Mode == TEXT("monster_type") && Card.Data.MonsterType == Option) Score += 5;
			}
		}
		if (Score > BestScore)
		{
			BestScore = Score;
			Best = Option;
		}
	}
	return Best;
}

bool FDAEffectRuntime::ResolveStepOption(FDEffectContext& Context, bool& bOutSuspended)
{
	const TSharedPtr<FJsonObject> Step = Context.Script.Operations[Context.OperationIndex];
	const FString Op = ReadString(Step, TEXT("op"));
	const EDuelOwner Side = Context.SourceCard.Controller;
	const bool bChoose = Op == TEXT("choose");
	const bool bDeclare = Op == TEXT("declare") && ReadString(Step, TEXT("value")).IsEmpty();
	const bool bToken = Op == TEXT("summon_token");
	const bool bInherent = Op == TEXT("inherent_special_summon");
	const bool bPosition = (Op == TEXT("special_summon") || bInherent || bToken) && ReadString(Step, TEXT("position")) == TEXT("choose");
	bOutSuspended = false;
	if (!bChoose && !bPosition && !bDeclare)
	{
		return false;
	}

	// Every option is a list of operations that takes the step's place.
	TArray<FString> Labels;
	TArray<TArray<TSharedPtr<FJsonObject>>> Replacements;
	TArray<FDEffectContext::FStepPick> NewPicks;
	FString Prompt;
	int32 Best = 0;
	auto CloneWith = [&Step](const TCHAR* Key, const FString& Value)
	{
		TSharedPtr<FJsonObject> Copy = MakeShared<FJsonObject>();
		Copy->Values = Step->Values;
		Copy->SetStringField(Key, Value);
		return Copy;
	};
	if (bChoose)
	{
		Prompt = FString::Printf(TEXT("%s: choose an effect."), *CardName(Context.SourceCard));
		const TArray<TSharedPtr<FJsonValue>>* Options = nullptr;
		Step->TryGetArrayField(TEXT("options"), Options);
		int32 BestScore = TNumericLimits<int32>::Lowest();
		for (int32 I = 0; Options && I < Options->Num(); ++I)
		{
			const TSharedPtr<FJsonObject> Option = (*Options)[I]->AsObject();
			const TSharedPtr<FJsonObject>* When = nullptr;
			if (Option->TryGetObjectField(TEXT("condition"), When) && When
				&& !EvaluateCondition(*When, Context.SourceCard, Context.SourceCard, Context.Event)) continue;
			const TArray<TSharedPtr<FJsonValue>>* Steps = nullptr;
			Option->TryGetArrayField(TEXT("operations"), Steps);
			TArray<TSharedPtr<FJsonObject>> List;
			int32 Score = 0;
			for (int32 J = 0; Steps && J < Steps->Num(); ++J)
			{
				List.Add((*Steps)[J]->AsObject());
				Score += EstimateOperation(List.Last(), Context);
			}
			if (Score > BestScore)
			{
				BestScore = Score;
				Best = Labels.Num();
			}
			Labels.Add(ReadString(Option, TEXT("label")));
			Replacements.Add(List);
		}
	}
	else if (bDeclare)
	{
		const FString Mode = ReadString(Step, TEXT("mode"));
		Prompt = FString::Printf(TEXT("%s: declare %s."), *CardName(Context.SourceCard),
			Mode == TEXT("attribute") ? TEXT("an Attribute") : TEXT("a Type of monster"));
		Labels = DeclareOptions(Mode);
		const FString Wanted = BestDeclaration(Mode, Labels, Side);
		for (int32 I = 0; I < Labels.Num(); ++I)
		{
			Replacements.Add({ CloneWith(TEXT("value"), Labels[I]) });
			if (Labels[I] == Wanted) Best = I;
		}
	}
	else if (bToken)
	{
		FDuelCard Token;
		Token.Data.Atk = ReadInt(Step, TEXT("atk"), 0);
		Prompt = FString::Printf(TEXT("Special Summon %s in which position?"), *ReadString(Step, TEXT("name"), TEXT("the Token")));
		Labels = { TEXT("Attack Position"), TEXT("Defense Position") };
		for (const TCHAR* Position : { TEXT("attack"), TEXT("defense") }) Replacements.Add({ CloneWith(TEXT("position"), Position) });
		Best = Engine->PreferredSummonPosition(Token, Side) == EDuelPosition::Attack ? 0 : 1;
	}
	else
	{
		TArray<int32> Uids;
		if (bInherent) ResolveOperationTargetsOrDefault(Step, Context, Uids);
		else ResolveOperationTargets(Step, Context, Context.SourceCard, Context.Event, Uids);
		const FDuelCard* Card = Uids.Num() > 0 ? Engine->FindCard(Uids[0]) : nullptr;
		if (!Card || (Uids.Num() > 1 && (Side != EDuelOwner::Player || Engine->bAutoAnswerAllChoices)))
		{
			// Several monsters at once: each takes the position that suits it.
			return false;
		}
		if (Uids.Num() > 1)
		{
			// The player is asked for one monster after the other.
			TArray<TSharedPtr<FJsonObject>> Operations;
			for (int32 I = 0; I < Context.Script.Operations.Num(); ++I)
			{
				if (I != Context.OperationIndex)
				{
					Operations.Add(Context.Script.Operations[I]);
					continue;
				}
				for (int32 Uid : Uids)
				{
					const TSharedPtr<FJsonObject> Copy = CloneWith(TEXT("position"), TEXT("choose"));
					// A selector of its own, so that the pick below stands even for "$target".
					Copy->SetObjectField(TEXT("target"), MakeShared<FJsonObject>());
					Operations.Add(Copy);
					Context.StepPicks.Add({ Copy, { Uid } });
				}
			}
			Context.Script.Operations = Operations;
			return true;
		}
		Prompt = FString::Printf(TEXT("Special Summon %s in which position?"), *CardName(*Card));
		Labels = { TEXT("Attack Position"), TEXT("Defense Position") };
		for (const TCHAR* Position : { TEXT("attack"), TEXT("defense") })
		{
			const TSharedPtr<FJsonObject> Copy = CloneWith(TEXT("position"), Position);
			Replacements.Add({ Copy });
			NewPicks.Add({ Copy, Uids });
		}
		Best = Engine->PreferredSummonPosition(*Card, Side) == EDuelPosition::Attack ? 0 : 1;
		if (bInherent)
		{
			// Its strength comes from its own text (Megarock Dragon, Gradius' Option).
			if (Card->Data.Atk <= 0) Best = 0;
			// Lava Golem: standing sideways it falls to a monster that its ATK would beat.
			if (ReadString(Step, TEXT("to")) == TEXT("opponent"))
			{
				const int32 Own = Engine->AiBestAtk(Side, false);
				Best = Own > Card->Data.Def && Own < Card->Data.Atk ? 1 : 0;
			}
		}
	}

	if (Labels.Num() == 0)
	{
		++Context.OperationIndex;
		return true;
	}
	auto Splice = [Replacements, NewPicks](FDEffectContext& Target, int32 Index)
	{
		TArray<TSharedPtr<FJsonObject>> Operations;
		for (int32 I = 0; I < Target.Script.Operations.Num(); ++I)
		{
			if (I != Target.OperationIndex) Operations.Add(Target.Script.Operations[I]);
			else Operations.Append(Replacements[Index]);
		}
		Target.Script.Operations = Operations;
		Target.StepPicks.Append(NewPicks);
	};
	if (Labels.Num() == 1 || Side != EDuelOwner::Player || Engine->bAutoAnswerAllChoices)
	{
		if (bDeclare || bChoose)
		{
			Engine->Log(FString::Printf(TEXT("%s: %s."), *CardName(Context.SourceCard), *Labels[Best]), TEXT("effect"));
		}
		Splice(Context, Best);
		return true;
	}
	++PromptCount;
	bOutSuspended = true;
	Engine->RequestOption(Side, Context.SourceCard, Prompt, Labels, Best, [this, Context, Splice](int32 Index)
	{
		FDEffectContext Resumed = Context;
		Splice(Resumed, Index);
		ContinueScript(Resumed);
	});
	return true;
}

EDuelOwner FDAEffectRuntime::StepChooser(const TSharedPtr<FJsonObject>& Step, EDuelOwner Controller) const
{
	const TSharedPtr<FJsonObject>* Selector = nullptr;
	const bool bRival = Step.IsValid() && Step->TryGetObjectField(TEXT("target"), Selector) && Selector && Selector->IsValid()
		&& ReadString(*Selector, TEXT("chooser")) == TEXT("opponent");
	return bRival ? Other(Controller) : Controller;
}

bool FDAEffectRuntime::RequestStepPick(const FDEffectContext& Context, const TSharedPtr<FJsonObject>& Step)
{
	const EDuelOwner Chooser = StepChooser(Step, Context.SourceCard.Controller);
	if (Chooser != EDuelOwner::Player || Engine->bAutoAnswerAllChoices
		|| Context.StepPicks.ContainsByPredicate([&Step](const FDEffectContext::FStepPick& Pick) { return Pick.Step == Step; }))
	{
		return false;
	}
	TArray<int32> Options;
	int32 Min = 0;
	int32 Max = 0;
	if (!CollectStepOptions(Step, Context, Options, Min, Max) || Max <= 0 || (Options.Num() <= Max && Min >= Max))
	{
		return false;
	}
	const FString Op = ReadString(Step, TEXT("op"));
	const TCHAR* Verb = Op == TEXT("tribute") ? TEXT("Tribute")
		: (Op == TEXT("discard") ? TEXT("discard")
			: (Op == TEXT("banish") ? TEXT("banish")
				: (Op == TEXT("special_summon") ? TEXT("Special Summon")
					: (Op == TEXT("search") || Op == TEXT("return_to_hand") ? TEXT("add to the hand") : TEXT("use")))));
	const FString HowMany = Min < Max ? FString::Printf(TEXT("%d to %d"), Min, Max) : FString::FromInt(Max);
	const FString Prompt = FString::Printf(TEXT("%s: choose %s %s to %s."), *CardName(Context.SourceCard), *HowMany,
		Max == 1 ? TEXT("card") : TEXT("cards"), Verb);
	TArray<int32> Ranked = Options;
	RankPicks(Ranked, Step, Context.SourceCard, Chooser);
	++PromptCount;
	Engine->ChooseCardsFor(Chooser, Context.SourceCard, Prompt, Options, Max, Ranked,
		[this, Context, Step](const TArray<int32>& Picked)
		{
			FDEffectContext Resumed = Context;
			Resumed.StepPicks.Add({ Step, Picked });
			ContinueScript(Resumed);
		}, false, Min);
	return true;
}

// ---------------------------------------------------------------------------
// Costs
// ---------------------------------------------------------------------------

namespace
{
	/** A cost is paid in full or not at all: "banish 2" is not payable with 1. */
	bool HasRequiredCount(const TSharedPtr<FJsonObject>& Cost, int32 Available)
	{
		const TSharedPtr<FJsonObject>* Selector = nullptr;
		if (!Cost->TryGetObjectField(TEXT("target"), Selector) || !Selector || !Selector->IsValid())
		{
			return true;
		}
		const TSharedPtr<FJsonObject>* Range = nullptr;
		if ((*Selector)->TryGetObjectField(TEXT("count"), Range) && Range && Range->IsValid())
		{
			return Available >= ReadInt(*Range, TEXT("min"), 1);
		}
		return Available >= ReadInt(*Selector, TEXT("count"), 1);
	}
}

bool FDAEffectRuntime::CanPayCost(const TSharedPtr<FJsonObject>& Cost, const FDEffectContext& Context,
	FString& OutError) const
{
	if (!Cost.IsValid())
	{
		return false;
	}
	const FString Op = ReadString(Cost, TEXT("op"));
	const int32 Amount = ReadInt(Cost, TEXT("amount"), 0);
	const int32 Count = ReadInt(Cost, TEXT("count"), 1);

	TArray<int32> Targets;
	ResolveCostTargets(Cost, Context, Targets);
	const FDuelSide& Side = Engine->GetSide(Context.SourceCard.Controller);

	// A card still in the hand also has to be played from there (Chain Energy).
	const int32 PlayUid = Context.SourceCard.Uid;
	const int32 PlayCost = Side.Hand.ContainsByPredicate([PlayUid](const FDuelCard& C) { return C.Uid == PlayUid; }) ? HandPlayCost : 0;
	if (Op == TEXT("pay_lp") && Side.LP < Amount + PlayCost)
	{
		OutError = TEXT("not enough Life Points");
		return false;
	}
	if (Op == TEXT("discard") || Op == TEXT("discard_random"))
	{
		// The card being activated cannot pay for itself.
		const int32 SourceUid = Context.SourceCard.Uid;
		const int32 Available = Side.Hand.FilterByPredicate([SourceUid](const FDuelCard& C) { return C.Uid != SourceUid; }).Num();
		if (Targets.Num() > 0 ? !HasRequiredCount(Cost, Targets.Num()) : Available < FMath::Max(1, Count)
			|| Cost->HasField(TEXT("target")))
		{
			OutError = TEXT("not enough cards in hand");
			return false;
		}
		return true;
	}
	if (Op == TEXT("tribute"))
	{
		if (bTributeLocked)
		{
			OutError = TEXT("no monster can be Tributed");
			return false;
		}
		if (Targets.Num() == 0 || !HasRequiredCount(Cost, Targets.Num()))
		{
			OutError = TEXT("no tribute target");
			return false;
		}
		for (int32 Uid : Targets)
		{
			const FDuelCard* Offered = Engine->FindCard(Uid);
			if (!Offered || !Offered->IsMonster())
			{
				OutError = TEXT("tribute target is not a monster");
				return false;
			}
		}
		return true;
	}
	if (Op == TEXT("remove_counter"))
	{
		const FString Counter = ReadString(Cost, TEXT("counter"), TEXT("spell"));
		const int32 Uid = Targets.Num() > 0 ? Targets[0] : Context.SourceCard.Uid;
		// "side_total": from anywhere on this side of the field, not from one card.
		const int32 Available = ReadString(Cost, TEXT("mode")) == TEXT("side_total")
			? CountSideCounters(Context.SourceCard.Controller, Counter) : GetCounterCount(Uid, Counter);
		if (Available < FMath::Max(1, Count))
		{
			OutError = TEXT("not enough counters");
			return false;
		}
		return true;
	}
	if (Op == TEXT("destroy_self"))
	{
		if (!Engine->FindCard(Context.SourceCard.Uid))
		{
			OutError = TEXT("source is no longer on the field");
			return false;
		}
		return true;
	}
	if (Op == TEXT("skip_draw") || Op == TEXT("shuffle") || Op == TEXT("mill"))
	{
		return true;
	}
	if (Op == TEXT("banish") && Targets.ContainsByPredicate([this, &Context](int32 Uid)
		{
			const FDuelCard* Card = Engine->FindCard(Uid);
			return Card && IsBanishBlocked(*Card, Context.SourceCard.Controller);
		}))
	{
		OutError = TEXT("no card in a Graveyard can be removed from play");
		return false;
	}
	if (Op != TEXT("pay_lp") && (Targets.Num() == 0 || !HasRequiredCount(Cost, Targets.Num())))
	{
		OutError = TEXT("no cost target");
		return false;
	}
	return true;
}

bool FDAEffectRuntime::PayCosts(FDEffectContext& Context, FString& OutError)
{
	TGuardValue<bool> CostDiscards(Engine->bDiscardIsCost, true);
	for (const TSharedPtr<FJsonObject>& Cost : Context.Script.Costs)
	{
		if (!CanPayCost(Cost, Context, OutError))
		{
			return false;
		}
	}

	for (const TSharedPtr<FJsonObject>& Cost : Context.Script.Costs)
	{
		const FString Op = ReadString(Cost, TEXT("op"));
		const int32 Amount = ReadInt(Cost, TEXT("amount"), 0);
		const int32 Count = ReadInt(Cost, TEXT("count"), 1);
		TArray<int32> Targets;
		ResolveCostTargets(Cost, Context, Targets);
		Context.CostUids.Append(Targets);

		if (Op == TEXT("pay_lp"))
		{
			Engine->PayLp(Context.SourceCard.Controller, Amount, CardName(Context.SourceCard));
		}
		else if (Op == TEXT("discard") || Op == TEXT("discard_random"))
		{
			if (Op == TEXT("discard_random") || Targets.Num() == 0)
			{
				const int32 Needed = FMath::Max(1, Count);
				for (int32 I = 0; I < Needed && Engine->GetSide(Context.SourceCard.Controller).Hand.Num() > 0; ++I)
				{
					const int32 Index = Engine->Random.RandRange(0, Engine->GetSide(Context.SourceCard.Controller).Hand.Num() - 1);
					Engine->DiscardCard(Engine->SideRef(Context.SourceCard.Controller).Hand[Index], CardName(Context.SourceCard));
				}
			}
			else
			{
				for (int32 Uid : Targets)
				{
					if (FDuelCard* Card = Engine->FindCard(Uid))
					{
						Engine->DiscardCard(*Card, CardName(Context.SourceCard));
					}
				}
			}
		}
		else if (Op == TEXT("tribute"))
		{
			for (int32 Uid : Targets)
			{
				const FDuelCard* Card = Engine->FindCard(Uid);
				const bool bFromField = Card && IsFieldZoneString(ZoneStringOf(*Card));
				FDuelCard Copy;
				if (Engine->RemoveFromZone(Copy, Uid))
				{
					Engine->CleanupEquips(Copy);
					Engine->MoveToGrave(Copy, Context.Script.Id, bFromField);
					Engine->Log(FString::Printf(TEXT("%s is tributed for %s."), *CardName(Copy), *CardName(Context.SourceCard)), TEXT("cost"));
				}
			}
		}
		else if (Op == TEXT("send_to_graveyard"))
		{
			for (int32 Uid : Targets)
			{
				const FDuelCard* Card = Engine->FindCard(Uid);
				const bool bFromField = Card && IsFieldZoneString(ZoneStringOf(*Card));
				FDuelCard Copy;
				if (Engine->RemoveFromZone(Copy, Uid))
				{
					Engine->CleanupEquips(Copy);
					Engine->MoveToGrave(Copy, Context.Script.Id, bFromField);
				}
			}
		}
		else if (Op == TEXT("banish"))
		{
			for (int32 Uid : Targets)
			{
				FDuelCard Copy;
				if (Engine->RemoveFromZone(Copy, Uid))
				{
					Engine->CleanupEquips(Copy);
					Engine->MoveToBanished(Copy);
				}
			}
		}
		else if (Op == TEXT("return_to_hand"))
		{
			for (int32 Uid : Targets)
			{
				FDuelCard Copy;
				if (Engine->RemoveFromZone(Copy, Uid))
				{
					Engine->CleanupEquips(Copy);
					Engine->MoveToHand(Copy);
				}
			}
		}
		else if (Op == TEXT("return_to_deck"))
		{
			for (int32 Uid : Targets)
			{
				FDuelCard Copy;
				if (Engine->RemoveFromZone(Copy, Uid))
				{
					Engine->CleanupEquips(Copy);
					Engine->MoveToDeckBottom(Copy);
				}
			}
		}
		else if (Op == TEXT("reveal"))
		{
			for (int32 Uid : Targets)
			{
				if (const FDuelCard* Card = Engine->FindCard(Uid))
				{
					Engine->EmitVisual(EDuelVisualEventType::Search, Context.SourceCard.Controller, Card, 0, TEXT("REVEAL"));
				}
			}
		}
		else if (Op == TEXT("mill"))
		{
			Engine->Mill(Context.SourceCard.Controller, FMath::Max(1, Count));
		}
		else if (Op == TEXT("remove_counter"))
		{
			const FString Counter = ReadString(Cost, TEXT("counter"), TEXT("spell"));
			const int32 Uid = Targets.Num() > 0 ? Targets[0] : Context.SourceCard.Uid;
			if (ReadString(Cost, TEXT("mode")) == TEXT("side_total")) SpendSideCounters(Context.SourceCard.Controller, Counter, FMath::Max(1, Count));
			else RemoveCounter(Uid, Counter, FMath::Max(1, Count));
		}
		else if (Op == TEXT("change_position"))
		{
			if (Targets.Num() > 0)
			{
				if (FDuelCard* Card = Engine->FindMonster(Targets[0]))
				{
					Card->Position = Card->Position == EDuelPosition::Attack ? EDuelPosition::Defense : EDuelPosition::Attack;
					Card->PositionChangedTurn = Engine->TurnNumber;
				}
			}
		}
		else if (Op == TEXT("skip_draw"))
		{
			++Engine->SideRef(Context.SourceCard.Controller).SkipDraws;
		}
		else if (Op == TEXT("destroy_self"))
		{
			if (FDuelCard* Monster = Engine->FindMonster(Context.SourceCard.Uid))
			{
				Engine->DestroyMonster(*Monster, false, nullptr, false, CardName(Context.SourceCard));
			}
			else if (FDuelCard* Spell = Engine->FindSpellTrap(Context.SourceCard.Uid))
			{
				Engine->DestroySpellTrap(*Spell, true);
			}
		}
		else if (Op == TEXT("shuffle"))
		{
			Engine->ShuffleSide(Engine->SideRef(Context.SourceCard.Controller));
		}
	}
	return true;
}

bool FDAEffectRuntime::ResolveCostTargets(const TSharedPtr<FJsonObject>& Cost, const FDEffectContext& Context,
	TArray<int32>& OutUids) const
{
	OutUids.Reset();
	if (!Cost.IsValid())
	{
		return false;
	}
	FString TargetString;
	if (Cost->TryGetStringField(TEXT("target"), TargetString))
	{
		if (TargetString == TEXT("$self")) OutUids.Add(Context.SourceCard.Uid);
		else if (TargetString == TEXT("$target")) OutUids = Context.TargetUids;
		else if (TargetString == TEXT("$trigger")) OutUids.Add(Context.Event.EventCard.Uid);
		return OutUids.Num() > 0;
	}

	const TSharedPtr<FJsonObject>* TargetObject = nullptr;
	if (Cost->TryGetObjectField(TEXT("target"), TargetObject) && TargetObject && TargetObject->IsValid())
	{
		return ResolveStepSelector(Cost, Context, OutUids);
	}

	const FString Zone = ReadString(Cost, TEXT("zone"));
	if (!Zone.IsEmpty())
	{
		for (const FDuelCard& Card : CollectCandidates(Zone, Context.SourceCard, Context.Event))
		{
			OutUids.Add(Card.Uid);
		}
	}
	return OutUids.Num() > 0;
}

// ---------------------------------------------------------------------------
// Operations
// ---------------------------------------------------------------------------

bool FDAEffectRuntime::ResolveOperationTargets(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context,
	const FDuelCard& SourceCard, const FDEffectEvent& Event, TArray<int32>& OutUids) const
{
	OutUids.Reset();
	if (!Operation.IsValid())
	{
		return false;
	}
	FString TargetString;
	if (Operation->TryGetStringField(TEXT("target"), TargetString))
	{
		if (TargetString == TEXT("$target")) OutUids = Context.TargetUids;
		else if (TargetString == TEXT("$cost")) OutUids = Context.CostUids;
		else if (const int32 Uid = ResolveReference(TargetString, Context)) OutUids.Add(Uid);
		return OutUids.Num() > 0;
	}

	const TSharedPtr<FJsonObject>* TargetObject = nullptr;
	if (Operation->TryGetObjectField(TEXT("target"), TargetObject) && TargetObject && TargetObject->IsValid())
	{
		return ResolveStepSelector(Operation, Context, OutUids);
	}
	return false;
}

bool FDAEffectRuntime::CollectStepOptions(const TSharedPtr<FJsonObject>& Step, const FDEffectContext& Context,
	TArray<int32>& OutUids, int32& OutMin, int32& OutMax) const
{
	OutUids.Reset();
	OutMin = 0;
	OutMax = 0;
	const TSharedPtr<FJsonObject>* Selector = nullptr;
	if (!Step.IsValid() || !Step->TryGetObjectField(TEXT("target"), Selector) || !Selector || !Selector->IsValid())
	{
		return false;
	}
	const TSharedPtr<FJsonObject>* Filter = nullptr;
	(*Selector)->TryGetObjectField(TEXT("filter"), Filter);
	const FString Op = ReadString(Step, TEXT("op"));
	const bool bCost = Context.Script.Costs.Contains(Step);
	for (const FDuelCard& Card : CollectCandidates(ReadString(*Selector, TEXT("zone")), Context.SourceCard, Context.Event))
	{
		if (!MatchesFilter(Card, Filter ? *Filter : nullptr, Context.SourceCard, Context.Event)
			|| (Op == TEXT("banish") && IsBanishBlocked(Card, Context.SourceCard.Controller)))
		{
			continue;
		}
		if (bCost)
		{
			// The card being activated cannot pay for itself, the effect's
			// target cannot be spent before the effect reaches it, and one
			// card never pays two costs.
			const int32 Uid = Card.Uid;
			if ((Op == TEXT("discard") && Uid == Context.SourceCard.Uid) || Context.TargetUids.Contains(Uid)
				|| Context.StepPicks.ContainsByPredicate([&Step, Uid](const FDEffectContext::FStepPick& Pick)
				{
					return Pick.Step != Step && Pick.Uids.Contains(Uid);
				}))
			{
				continue;
			}
		}
		OutUids.Add(Card.Uid);
	}
	NarrowPicks(*Selector, OutUids);
	FString CountString;
	const TSharedPtr<FJsonObject>* CountObject = nullptr;
	if ((*Selector)->TryGetStringField(TEXT("count"), CountString) && CountString == TEXT("all"))
	{
		OutMax = OutUids.Num();
	}
	else if (CountString == TEXT("last"))
	{
		// "...a number of cards equal to the cards you discarded".
		OutMax = LastMovedCount;
	}
	else if ((*Selector)->TryGetObjectField(TEXT("count"), CountObject) && CountObject && CountObject->IsValid())
	{
		OutMin = ReadInt(*CountObject, TEXT("min"), 1);
		OutMax = ReadInt(*CountObject, TEXT("max"), OutMin);
	}
	else
	{
		OutMax = ReadInt(*Selector, TEXT("count"), 1);
	}
	OutMax = FMath::Clamp(OutMax, 0, OutUids.Num());
	OutMin = FMath::Min(OutMin > 0 ? OutMin : OutMax, OutMax);
	return OutUids.Num() > 0;
}

bool FDAEffectRuntime::IsBanishBlocked(const FDuelCard& Card, EDuelOwner Side) const
{
	return IsGraveBanishLocked(Side) && ZoneStringOf(Card).Contains(TEXT("graveyard"));
}

bool FDAEffectRuntime::ResolveStepSelector(const TSharedPtr<FJsonObject>& Step, const FDEffectContext& Context,
	TArray<int32>& OutUids) const
{
	for (const FDEffectContext::FStepPick& Pick : Context.StepPicks)
	{
		if (Pick.Step == Step)
		{
			OutUids = Pick.Uids;
			return OutUids.Num() > 0;
		}
	}
	int32 Min = 0;
	int32 Max = 0;
	if (!CollectStepOptions(Step, Context, OutUids, Min, Max))
	{
		return false;
	}
	if (OutUids.Num() > Max)
	{
		// Continuous effects re-resolve on every board change; ranking reads
		// the stats they are busy computing, so they keep the board order.
		if (!bRecomputing) RankPicks(OutUids, Step, Context.SourceCard, StepChooser(Step, Context.SourceCard.Controller));
		OutUids.SetNum(Max);
	}
	return OutUids.Num() > 0;
}

bool FDAEffectRuntime::ResolveOperationTargetsOrDefault(const TSharedPtr<FJsonObject>& Operation,
	const FDEffectContext& Context, TArray<int32>& OutUids) const
{
	ResolveOperationTargets(Operation, Context, Context.SourceCard, Context.Event, OutUids);
	if (OutUids.Num() == 0)
	{
		OutUids.Add(Context.SourceCard.Uid);
	}
	return OutUids.Num() > 0;
}

bool FDAEffectRuntime::CollectWholeZoneOperationTargets(const TSharedPtr<FJsonObject>& Operation,
	const FDuelCard& SourceCard, const FDEffectEvent& Event, TArray<int32>& OutUids) const
{
	OutUids.Reset();
	if (!Operation.IsValid())
	{
		return false;
	}
	const TSharedPtr<FJsonObject>* TargetObject = nullptr;
	if (!Operation->TryGetObjectField(TEXT("target"), TargetObject) || !TargetObject || !TargetObject->IsValid())
	{
		return false;
	}
	const FString Zone = ReadString(*TargetObject, TEXT("zone"));
	const bool bWholeZoneTarget = !(*TargetObject)->HasField(TEXT("count"))
		&& (Zone == TEXT("all_monsters") || Zone == TEXT("all_spell_traps")
			|| Zone == TEXT("all_cards") || Zone == TEXT("all_hands")
			|| Zone == TEXT("all_cards_and_hands"));
	if (!bWholeZoneTarget)
	{
		return false;
	}

	const TSharedPtr<FJsonObject>* Filter = nullptr;
	(*TargetObject)->TryGetObjectField(TEXT("filter"), Filter);
	for (const FDuelCard& Candidate : CollectCandidates(Zone, SourceCard, Event))
	{
		if (MatchesFilter(Candidate, Filter ? *Filter : nullptr, SourceCard, Event))
		{
			OutUids.Add(Candidate.Uid);
		}
	}
	return true;
}

bool FDAEffectRuntime::ExecuteDraw(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError)
{
	const FString Player = ReadString(Operation, TEXT("player"), ReadString(Operation, TEXT("to"), TEXT("self")));
	const FString Mode = ReadString(Operation, TEXT("mode"));
	const int32 Until = Mode == TEXT("until") ? ReadInt(Operation, TEXT("count"), 0) : 0;
	const int32 Count = !Mode.IsEmpty() && Until == 0
		? ComputeDynamicAmount(Operation, Context, Context.SourceCard) : FMath::Max(1, ReadInt(Operation, TEXT("count"), 1));
	auto DrawSide = [this, Count, Until](EDuelOwner Side)
	{
		const int32 Cards = Until > 0 ? Until - Engine->GetSide(Side).Hand.Num() : Count;
		if (Cards > 0) Engine->Draw(Side, Cards, false);
	};
	// Cards drawn in answer to a Draw Phase draw are drawn in that phase too.
	const bool bWasDrawPhaseDraw = Engine->bDrawPhaseDraw;
	Engine->bDrawPhaseDraw = Context.Event.bDrawPhase;
	if (Player == TEXT("both"))
	{
		DrawSide(Context.SourceCard.Controller);
		if (!Engine->bWinnerSet) DrawSide(Other(Context.SourceCard.Controller));
	}
	else if (Player == TEXT("opponent"))
	{
		DrawSide(Other(Context.SourceCard.Controller));
	}
	else
	{
		DrawSide(Context.SourceCard.Controller);
	}
	Engine->bDrawPhaseDraw = bWasDrawPhaseDraw;
	return true;
}

bool FDAEffectRuntime::ExecuteDiscard(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError)
{
	TArray<int32> Targets;
	ResolveOperationTargets(Operation, Context, Context.SourceCard, Context.Event, Targets);
	LastMovedCount = 0;
	const FString Player = ReadString(Operation, TEXT("player"), TEXT("self"));
	const int32 Count = FMath::Max(1, ReadInt(Operation, TEXT("count"), 1));

	if (Targets.Num() == 0)
	{
		const FString Mode = ReadString(Operation, TEXT("mode"));
		if (Mode == TEXT("next_draw_phase"))
		{
			Engine->SideRef(ReadString(Operation, TEXT("player")) == TEXT("opponent")
				? Other(Context.SourceCard.Controller) : Context.SourceCard.Controller).bDiscardHandNextDraw = true;
			return true;
		}
		auto DiscardFrom = [this, Count, &Mode, &Context](EDuelOwner Side)
		{
			LastMovedUid = 0;
			const int32 Wanted = Mode == TEXT("all") ? Engine->GetSide(Side).Hand.Num() : Count;
			for (int32 I = 0; I < Wanted && Engine->GetSide(Side).Hand.Num() > 0; ++I)
			{
				// D7: a discard trigger can end the duel mid-batch; engine
				// batch paths break on bWinnerSet, so this must too.
				if (Engine->bWinnerSet)
				{
					break;
				}
				const TArray<FDuelCard>& Hand = Engine->GetSide(Side).Hand;
				const TArray<int32> Lowest = Mode == TEXT("random")
					? TArray<int32>{ Hand[Engine->Random.RandRange(0, Hand.Num() - 1)].Uid }
					: Engine->LowestValueHandUids(Side, 1);
				if (FDuelCard* Card = Lowest.Num() > 0 ? Engine->FindCard(Lowest[0]) : nullptr)
				{
					LastMovedUid = Card->Uid;
					++LastMovedCount;
					Engine->DiscardCard(*Card, CardName(Context.SourceCard));
				}
			}
		};
		if (Player == TEXT("both"))
		{
			DiscardFrom(Context.SourceCard.Controller);
			if (!Engine->bWinnerSet)
			{
				DiscardFrom(Other(Context.SourceCard.Controller));
			}
		}
		else if (Player == TEXT("opponent"))
		{
			DiscardFrom(Other(Context.SourceCard.Controller));
		}
		else
		{
			DiscardFrom(Context.SourceCard.Controller);
		}
		return true;
	}

	for (int32 Uid : Targets)
	{
		if (Engine->bWinnerSet)
		{
			break;
		}
		if (FDuelCard* Card = Engine->FindCard(Uid))
		{
			LastMovedUid = Uid;
			++LastMovedCount;
			Engine->DiscardCard(*Card, CardName(Context.SourceCard));
		}
	}
	return true;
}

bool FDAEffectRuntime::ExecuteSearch(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError)
{
	TArray<int32> Targets;
	ResolveOperationTargets(Operation, Context, Context.SourceCard, Context.Event, Targets);
	const bool bReveal = ReadBool(Operation, TEXT("reveal"), true);
	const bool bShuffle = ReadBool(Operation, TEXT("shuffle"), true);

	for (int32 Uid : Targets)
	{
		FDuelCard* Card = Engine->FindCard(Uid);
		if (!Card)
		{
			continue;
		}
		const EDuelOwner Owner = Card->Owner;
		FDuelCard Copy;
		if (Engine->RemoveFromZone(Copy, Uid))
		{
			if (bReveal)
			{
				Engine->EmitVisual(EDuelVisualEventType::Search, Context.SourceCard.Controller, &Copy, 0, TEXT("SEARCH"));
			}
			Engine->MoveToHand(Copy);
			Engine->Log(FString::Printf(TEXT("%s adds %s to the hand."), *CardName(Context.SourceCard), *CardName(Copy)), TEXT("effect"));
		}
		if (bShuffle)
		{
			Engine->ShuffleSide(Engine->SideRef(Owner));
		}
	}
	return true;
}

bool FDAEffectRuntime::ExecuteMill(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError)
{
	const FString Player = ReadString(Operation, TEXT("player"), ReadString(Operation, TEXT("to"), TEXT("self")));
	const int32 Count = ReadString(Operation, TEXT("mode")).IsEmpty()
		? FMath::Max(1, ReadInt(Operation, TEXT("count"), 1)) : ComputeDynamicAmount(Operation, Context, Context.SourceCard);
	if (Player == TEXT("both"))
	{
		Engine->Mill(Context.SourceCard.Controller, Count);
		Engine->Mill(Other(Context.SourceCard.Controller), Count);
	}
	else if (Player == TEXT("opponent"))
	{
		Engine->Mill(Other(Context.SourceCard.Controller), Count);
	}
	else
	{
		Engine->Mill(Context.SourceCard.Controller, Count);
	}
	return true;
}

void FDAEffectRuntime::NoteDeckOpened(int32 Uid, TSet<uint8>& Opened) const
{
	for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
	{
		if (Engine->GetSide(Side).Deck.ContainsByPredicate([Uid](const FDuelCard& Card) { return Card.Uid == Uid; })) Opened.Add(static_cast<uint8>(Side));
	}
}

void FDAEffectRuntime::ShuffleOpened(const TSet<uint8>& Opened)
{
	for (uint8 Side : Opened)
	{
		if (!Engine->bWinnerSet) Engine->ShuffleSide(Engine->SideRef(static_cast<EDuelOwner>(Side)));
	}
}

bool FDAEffectRuntime::ExecuteBanish(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError)
{
	TArray<int32> Targets;
	ResolveOperationTargets(Operation, Context, Context.SourceCard, Context.Event, Targets);
	LastMovedCount = 0;
	TSet<uint8> OpenedDecks;
	for (int32 Uid : Targets)
	{
		// D7: stop once a trigger has ended the duel (engine batch behaviour).
		if (Engine->bWinnerSet)
		{
			break;
		}
		NoteDeckOpened(Uid, OpenedDecks);
		FDuelCard Copy;
		if (Engine->RemoveFromZone(Copy, Uid))
		{
			++LastMovedCount;
			LastMovedUid = Uid;
			Engine->CleanupEquips(Copy);
			Engine->MoveToBanished(Copy);
		}
	}
	ShuffleOpened(OpenedDecks);
	return true;
}

bool FDAEffectRuntime::ExecuteDestroy(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError)
{
	TArray<int32> Targets;
	ResolveOperationTargets(Operation, Context, Context.SourceCard, Context.Event, Targets);
	LastMovedCount = 0;
	const FString Reason = ReadString(Operation, TEXT("reason"), CardName(Context.SourceCard));
	Engine->BeginDestroyGroup();
	for (int32 Uid : Targets)
	{
		if (FDuelCard* Monster = Engine->FindMonster(Uid))
		{
			if (Engine->DestroyMonster(*Monster, false, nullptr, false, Reason)) ++LastMovedCount;
		}
		else if (FDuelCard* Spell = Engine->FindSpellTrap(Uid))
		{
			Engine->DestroySpellTrap(*Spell, true);
			++LastMovedCount;
		}
	}
	Engine->EndDestroyGroup();
	return true;
}

bool FDAEffectRuntime::ExecuteSendToGrave(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError)
{
	TArray<int32> Targets;
	ResolveOperationTargets(Operation, Context, Context.SourceCard, Context.Event, Targets);
	LastMovedCount = 0;
	TSet<uint8> OpenedDecks;
	const FString Reason = ReadString(Operation, TEXT("reason"), CardName(Context.SourceCard));
	for (int32 Uid : Targets)
	{
		// D7: stop once a trigger has ended the duel (engine batch behaviour).
		if (Engine->bWinnerSet)
		{
			break;
		}
		const FDuelCard* Card = Engine->FindCard(Uid);
		const bool bFromField = Card && IsFieldZoneString(ZoneStringOf(*Card));
		NoteDeckOpened(Uid, OpenedDecks);
		FDuelCard Copy;
		if (Engine->RemoveFromZone(Copy, Uid))
		{
			++LastMovedCount;
			LastMovedUid = Uid;
			Engine->CleanupEquips(Copy);
			// MoveToGrave owns the single Graveyard notification.
			Engine->MoveToGrave(Copy, Reason, bFromField);
		}
	}
	ShuffleOpened(OpenedDecks);
	return true;
}

bool FDAEffectRuntime::ExecuteSummon(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context,
	bool bSpecial, FString& OutError)
{
	(void)OutError;
	TArray<int32> Targets;
	ResolveOperationTargets(Operation, Context, Context.SourceCard, Context.Event, Targets);
	const FString PositionValue = ReadString(Operation, TEXT("position"), TEXT("attack"));
	const FString To = ReadString(Operation, TEXT("to"));
	const bool bFaceUp = PositionValue != TEXT("face_down") && PositionValue != TEXT("faceDown");
	LastMovedCount = 0;
	TSet<uint8> OpenedDecks;
	for (int32 Uid : Targets)
	{
		FDuelCard* Card = Engine->FindCard(Uid);
		if (!Card || !Card->IsMonster())
		{
			continue;
		}
		// "mode": the one effect a card names as its way onto the field.
		if (bSpecial && ReadString(Operation, TEXT("mode")) != TEXT("ignore_summon_conditions")
			&& !Engine->CanBeSpecialSummonedByEffect(*Card))
		{
			continue;
		}
		const EDuelOwner Side = To == TEXT("self") ? Context.SourceCard.Controller
			: (To == TEXT("opponent") ? Other(Context.SourceCard.Controller) : Card->Owner);
		if (Engine->EmptyMonsterZone(Side) == INDEX_NONE)
		{
			// Nowhere to go: the card stays where it is.
			continue;
		}
		EDuelPosition Position = PositionValue == TEXT("defense") || !bFaceUp ? EDuelPosition::Defense : EDuelPosition::Attack;
		if (PositionValue == TEXT("choose")) Position = Engine->PreferredSummonPosition(*Card, Side);
		NoteDeckOpened(Uid, OpenedDecks);
		FDuelCard Copy;
		if (!Engine->RemoveFromZone(Copy, Uid) || !Engine->PlaceMonster(Side, Copy, bFaceUp, Position))
		{
			continue;
		}
		++LastMovedCount;
		LastMovedUid = Uid;
		if (FDuelCard* Placed = Engine->FindMonster(Uid))
		{
			Placed->bSpecialSummoned = bSpecial;
			Placed->SummonedBy = CardName(Context.SourceCard);
			Engine->Log(FString::Printf(TEXT("%s %s in %s Position."),
				*Engine->SideDoes(Side, bSpecial ? TEXT("Special Summon") : TEXT("Summon")), *CardName(*Placed),
				bFaceUp ? (Position == EDuelPosition::Attack ? TEXT("Attack") : TEXT("Defense")) : TEXT("face-down Defense")),
				TEXT("summon"));
			if (bFaceUp) Engine->OnSummon(*Placed, bSpecial, 0);
		}
	}
	ShuffleOpened(OpenedDecks);
	return true;
}

bool FDAEffectRuntime::ExecuteSet(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError)
{
	TArray<int32> Targets;
	ResolveOperationTargets(Operation, Context, Context.SourceCard, Context.Event, Targets);
	for (int32 Uid : Targets)
	{
		FDuelCard* Card = Engine->FindCard(Uid);
		if (!Card)
		{
			continue;
		}
		FDuelCard Copy;
		if (!Engine->RemoveFromZone(Copy, Uid))
		{
			continue;
		}
		if (Copy.IsMonster())
		{
			if (!Engine->PlaceMonster(Copy.Owner, Copy, false, EDuelPosition::Defense))
			{
				Engine->MoveToGrave(Copy, TEXT("no monster zone"), false);
			}
		}
		else
		{
			if (!Engine->PlaceSpellTrap(Copy.Owner, Copy, false, false))
			{
				Engine->MoveToGrave(Copy, TEXT("no spell trap zone"), false);
			}
		}
	}
	return true;
}

bool FDAEffectRuntime::ExecutePosition(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError)
{
	TArray<int32> Targets;
	ResolveOperationTargets(Operation, Context, Context.SourceCard, Context.Event, Targets);
	const FString Wanted = ReadString(Operation, TEXT("position"));
	for (int32 Uid : Targets)
	{
		if (FDuelCard* Card = Engine->FindMonster(Uid))
		{
			// Without a position the monster simply switches.
			const FString Position = !Wanted.IsEmpty() ? Wanted
				: (Card->Position == EDuelPosition::Attack ? TEXT("defense") : TEXT("attack"));
			if (Position == TEXT("face_down") && Card->Data.Id == 0) continue; // Tokens cannot be face-down.
			const EDuelPosition Previous = Card->Position;
			const bool bFlipped = !Card->bFaceUp && Position != TEXT("face_down");
			Card->bFaceUp = Position != TEXT("face_down");
			if (Position != TEXT("face_up"))
			{
				Card->Position = Position == TEXT("defense") || Position == TEXT("face_down")
					? EDuelPosition::Defense : EDuelPosition::Attack;
			}
			Card->PositionChangedTurn = Engine->TurnNumber;
			Engine->EmitVisual(EDuelVisualEventType::Position, Card->Controller, Card, 0,
				Card->Position == EDuelPosition::Attack ? TEXT("ATTACK") : TEXT("DEFENSE"));
			OnPositionChanged(*Card, Previous);
			if (bFlipped && ReadString(Operation, TEXT("mode")) == TEXT("flip"))
			{
				// Turned face-up by an effect that lets FLIP effects activate.
				Engine->TriggerFlipEffect(*Card, Card->Controller);
				if (Engine->bWinnerSet) break;
			}
		}
	}
	return true;
}

bool FDAEffectRuntime::ExecuteStatModifier(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context,
	bool bAtk, FString& OutError)
{
	if (Context.Script.Trigger == EDEffectTrigger::Continuous
		|| Context.Script.Trigger == EDEffectTrigger::EquipContinuous
		|| Context.Script.Trigger == EDEffectTrigger::FieldContinuous)
	{
		return true;
	}
	TArray<int32> Targets;
	ResolveOperationTargets(Operation, Context, Context.SourceCard, Context.Event, Targets);
	const FString Mode = ReadString(Operation, TEXT("mode"));
	const FString Counter = ReadString(Operation, TEXT("counter"));
	const int32 BaseAmount = ReadInt(Operation, TEXT("amount"), 0);
	int32 Amount = BaseAmount;
	const bool bPerTarget = Mode == TEXT("double") || Mode == TEXT("become");
	if (!Mode.IsEmpty() && Mode != TEXT("flat") && !bPerTarget
		&& (Mode != TEXT("per_counter") || Counter.IsEmpty()))
	{
		Amount = ComputeDynamicAmount(Operation, Context, Context.SourceCard);
	}
	const FString Duration = Context.Script.Duration;
	int32 ExpiryTurn = -1;
	if (Duration == TEXT("until_end_of_turn") || Duration == TEXT("until_end_of_battle_phase")
		|| Duration == TEXT("until_end_of_damage_step"))
	{
		ExpiryTurn = Engine->TurnNumber;
	}
	else if (Duration == TEXT("until_next_standby") || Duration == TEXT("until_end_of_next_turn"))
	{
		ExpiryTurn = Engine->TurnNumber + 1;
	}
	for (int32 Uid : Targets)
	{
		const FDuelCard* TargetCard = Engine->FindCard(Uid);
		// per_counter is per target: multi-target scripts must use each card's
		// own counters instead of the first target's count.
		int32 TargetAmount = (Mode == TEXT("per_counter") && !Counter.IsEmpty())
			? BaseAmount * GetCounterCount(Uid, Counter)
			: Amount;
		if (Mode == TEXT("set_atk") || Mode == TEXT("set_def"))
		{
			if (!TargetCard) continue;
			TargetAmount = ReadInt(Operation, TEXT("amount"), bAtk ? TargetCard->Data.Atk : TargetCard->Data.Def)
				- (bAtk ? TargetCard->Data.Atk : TargetCard->Data.Def);
		}
		else if (bPerTarget)
		{
			if (!TargetCard) continue;
			const int32 Current = bAtk ? Engine->GetAtk(*TargetCard) : Engine->GetDef(*TargetCard);
			TargetAmount = Mode == TEXT("double") ? Current : BaseAmount - Current;
		}
		FDEffectModifier Modifier;
		Modifier.Uid = Uid;
		Modifier.Atk = bAtk ? TargetAmount : 0;
		Modifier.Def = bAtk ? 0 : TargetAmount;
		Modifier.ExpiryTurn = ExpiryTurn;
		Modifier.SourceId = Context.Script.Id;
		Modifier.Duration = Duration;
		LingeringModifiers.Add(Modifier);
		Engine->EmitVisual(EDuelVisualEventType::Effect, Context.SourceCard.Controller, Context.SourceCard.Uid > 0 ? &Context.SourceCard : nullptr,
			TargetAmount, bAtk ? TEXT("ATK") : TEXT("DEF"));
	}
	return true;
}

bool FDAEffectRuntime::ExecuteDamageOrHeal(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context,
	bool bHeal, FString& OutError)
{
	const FString Mode = ReadString(Operation, TEXT("mode"));
	int32 Amount = ReadInt(Operation, TEXT("amount"), 0);
	if (!Mode.IsEmpty() && Mode != TEXT("flat"))
	{
		Amount = ComputeDynamicAmount(Operation, Context, Context.SourceCard);
	}
	const FString Player = ReadString(Operation, TEXT("player"), ReadString(Operation, TEXT("to"), TEXT("self")));
	const FString Reason = ReadString(Operation, TEXT("reason"), CardName(Context.SourceCard));
	if (Amount <= 0)
	{
		return true;
	}
	auto Apply = [this, Amount, bHeal, &Reason](EDuelOwner Side)
	{
		if (bHeal) Engine->GainLp(Side, Amount, Reason);
		else Engine->InflictDamage(Side, Amount, Reason);
	};
	if (Player == TEXT("tied_controller"))
	{
		const FDuelCard* Tied = Engine->FindCard(ResolveReference(TEXT("$tied"), Context));
		if (Tied) Apply(Tied->Controller);
	}
	else if (Player == TEXT("equipped_controller"))
	{
		const FDuelCard* Bearer = Engine->FindMonster(ResolveReference(TEXT("$equipped"), Context));
		if (Bearer) Apply(Bearer->Controller);
	}
	else if (Player == TEXT("both") && !bHeal)
	{
		Engine->InflictDamageToBoth(Amount, Reason);
	}
	else if (Player == TEXT("both"))
	{
		Apply(Context.SourceCard.Controller);
		Apply(Other(Context.SourceCard.Controller));
	}
	else if (Player == TEXT("opponent"))
	{
		Apply(Other(Context.SourceCard.Controller));
	}
	else
	{
		Apply(Context.SourceCard.Controller);
	}
	return true;
}

bool FDAEffectRuntime::ExecuteCounter(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context,
	bool bRemove, FString& OutError)
{
	TArray<int32> Targets;
	ResolveOperationTargetsOrDefault(Operation, Context, Targets);
	const FString Counter = ReadString(Operation, TEXT("counter"), TEXT("spell"));
	const int32 Amount = FMath::Max(1, ReadInt(Operation, TEXT("amount"), ReadInt(Operation, TEXT("count"), 1)));
	const FString Mode = ReadString(Operation, TEXT("mode"));
	if (bRemove && Mode == TEXT("side_total"))
	{
		if (SpendSideCounters(Context.SourceCard.Controller, Counter, Amount)) return true;
		OutError = TEXT("not enough counters");
		return false;
	}
	if (bRemove && Mode == TEXT("all"))
	{
		for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
		{
			SpendSideCounters(Side, Counter, CountSideCounters(Side, Counter));
		}
		return true;
	}
	for (int32 Uid : Targets)
	{
		if (bRemove)
		{
			if (!RemoveCounter(Uid, Counter, Amount))
			{
				OutError = TEXT("counter removal failed");
				return false;
			}
		}
		else
		{
			const int32 Max = ReadInt(Operation, TEXT("max"), 99);
			// A card that is already full simply gets no more counters.
			AddCounter(Uid, Counter, Amount, Max);
		}
	}
	return true;
}

bool FDAEffectRuntime::ExecuteReturn(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError)
{
	TArray<int32> Targets;
	ResolveOperationTargets(Operation, Context, Context.SourceCard, Context.Event, Targets);
	LastMovedCount = 0;
	const FString Op = ReadString(Operation, TEXT("op"));
	for (int32 Uid : Targets)
	{
		FDuelCard* Card = Engine->FindCard(Uid);
		if (!Card)
		{
			continue;
		}
		FDuelCard Copy;
		if (!Engine->RemoveFromZone(Copy, Uid))
		{
			continue;
		}
		++LastMovedCount;
		LastMovedUid = Uid;
		Engine->CleanupEquips(Copy);
		if (Op == TEXT("return_to_extra"))
		{
			// Let the engine route the card to the Extra Deck so the leave-field
			// trigger and card bookkeeping still run.
			Copy.bExtra = true;
			Engine->MoveToDeckBottom(Copy);
		}
		else if (Op == TEXT("return_to_deck"))
		{
			const FString Destination = ReadString(Operation, TEXT("destination"));
			const FString Placement = ReadString(Operation, TEXT("position"));
			if (Destination == TEXT("deck_top") || Placement == TEXT("top"))
			{
				Engine->MoveToDeckTop(Copy);
			}
			else
			{
				Engine->MoveToDeckBottom(Copy);
			}
		}
		else
		{
			Engine->MoveToHand(Copy);
		}
	}
	return true;
}

bool FDAEffectRuntime::ExecuteEquip(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError)
{
	TArray<int32> Targets;
	ResolveOperationTargets(Operation, Context, Context.SourceCard, Context.Event, Targets);
	FDuelCard* Equip = Engine->FindSpellTrap(Context.SourceCard.Uid);
	if (!Equip)
	{
		return true;
	}
	if (Targets.Num() == 0)
	{
		return true;
	}

	FDuelCard* Target = Engine->FindMonster(Targets[0]);
	if (Target && Target->bFaceUp)
	{
		Engine->AttachEquip(*Equip, *Target);
		Engine->Log(FString::Printf(TEXT("%s equips to %s."), *CardName(*Equip), *CardName(*Target)), TEXT("effect"));
		return true;
	}

	// The selected monster left the field before this operation resolved.  An
	// Equip Spell with no legal target is destroyed rather than left face-up
	// with no equipped monster.
	const FString EquipName = CardName(*Equip);
	Engine->DestroySpellTrap(*Equip, true);
	Engine->Log(FString::Printf(TEXT("%s has no legal target and is destroyed."), *EquipName), TEXT("destroy"));
	return true;
}

bool FDAEffectRuntime::ExecuteControl(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError)
{
	(void)OutError;
	TArray<int32> Targets;
	ResolveOperationTargets(Operation, Context, Context.SourceCard, Context.Event, Targets);
	const bool bTemporary = Context.Script.Duration == TEXT("until_end_of_turn");
	for (int32 Uid : Targets)
	{
		if (!Engine->TakeControl(Uid, Context.SourceCard.Controller)) continue;
		if (bTemporary) ControlReturnUids.Add(Uid);
	}
	return true;
}

bool FDAEffectRuntime::ExecuteFusion(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError)
{
	const FString FusionType = ReadString(Operation, TEXT("fusion_type"), TEXT("Polymerization"));
	if (!Engine->PerformFusionFor(Context.SourceCard.Controller, Context.SourceCard, FusionType))
	{
		OutError = FString::Printf(TEXT("fusion '%s' failed"), *FusionType);
		return false;
	}
	return true;
}

bool FDAEffectRuntime::ExecuteRitual(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError)
{
	int32 MonsterId = 0;
	Operation->TryGetNumberField(TEXT("card_id"), MonsterId);
	TArray<int32> Tributes = Context.TargetUids;
	if (Tributes.Num() == 0)
	{
		OutError = TEXT("ritual requires tribute targets");
		return false;
	}

	FDuelCard* RitualMonster = nullptr;
	FDuelSide& SourceSide = Engine->SideRef(Context.SourceCard.Controller);
	if (MonsterId > 0)
	{
		for (FDuelCard& Card : SourceSide.Hand)
		{
			if (Card.Data.Id == MonsterId)
			{
				RitualMonster = &Card;
				break;
			}
		}
	}
	else
	{
		for (FDuelCard& Card : SourceSide.Hand)
		{
			if (Card.Data.CardType.Contains(TEXT("Ritual")))
			{
				RitualMonster = &Card;
				break;
			}
		}
	}
	if (!RitualMonster)
	{
		OutError = TEXT("ritual monster is not in hand");
		return false;
	}

	int32 TotalLevel = 0;
	for (int32 Uid : Tributes)
	{
		if (const FDuelCard* Tribute = Engine->FindCard(Uid))
		{
			TotalLevel += Engine->GetEffectiveLevel(*Tribute);
		}
	}
	if (TotalLevel < Engine->GetEffectiveLevel(*RitualMonster))
	{
		OutError = TEXT("ritual tribute levels are too low");
		return false;
	}
	Engine->CompleteRitual(Context.SourceCard.Controller, RitualMonster->Uid, Tributes);
	return true;
}

bool FDAEffectRuntime::ExecuteReveal(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError)
{
	TArray<int32> Targets;
	ResolveOperationTargets(Operation, Context, Context.SourceCard, Context.Event, Targets);
	for (int32 Uid : Targets)
	{
		if (const FDuelCard* Card = Engine->FindCard(Uid))
		{
			Engine->EmitVisual(EDuelVisualEventType::Search, Context.SourceCard.Controller, Card, 0, TEXT("REVEAL"));
		}
	}
	return true;
}

bool FDAEffectRuntime::ExecuteShuffle(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError)
{
	const FString Player = ReadString(Operation, TEXT("player"), ReadString(Operation, TEXT("to"), TEXT("self")));
	if (Player == TEXT("both"))
	{
		Engine->ShuffleSide(Engine->SideRef(Context.SourceCard.Controller));
		Engine->ShuffleSide(Engine->SideRef(Other(Context.SourceCard.Controller)));
	}
	else if (Player == TEXT("opponent"))
	{
		Engine->ShuffleSide(Engine->SideRef(Other(Context.SourceCard.Controller)));
	}
	else
	{
		Engine->ShuffleSide(Engine->SideRef(Context.SourceCard.Controller));
	}
	return true;
}

bool FDAEffectRuntime::ExecuteNegate(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError)
{
	TArray<int32> Targets;
	ResolveOperationTargets(Operation, Context, Context.SourceCard, Context.Event, Targets);
	for (FDuelChainLink& Link : Engine->ChainLinks)
	{
		if (Targets.Contains(Link.CardUid))
		{
			Link.bNegated = true;
		}
	}
	if (Context.Event.ChainLink > 0)
	{
		for (FDuelChainLink& Link : Engine->ChainLinks)
		{
			if (Link.LinkIndex == Context.Event.ChainLink && (Targets.Num() == 0 || Targets.Contains(Link.CardUid)))
			{
				Link.bNegated = true;
			}
		}
	}
	if (Engine->ChainLinks.Num() > 0 && Targets.Num() == 0 && Context.Event.ChainLink <= 0)
	{
		Engine->ChainLinks.Last().bNegated = true;
	}
	return true;
}

bool FDAEffectRuntime::ExecuteOperationsList(const TArray<TSharedPtr<FJsonObject>>& Operations,
	const FDEffectContext& Context, FString& OutError)
{
	for (const TSharedPtr<FJsonObject>& Operation : Operations)
	{
		if (!ExecuteOperation(Operation, Context, OutError))
		{
			return false;
		}
		if (Engine->bWinnerSet)
		{
			break;
		}
	}
	return true;
}

int32 FDAEffectRuntime::CountZoneForOperation(const TSharedPtr<FJsonObject>& Operation,
	const FDEffectContext& Context, const FDuelCard& Subject, const FString& Zone,
	const TSharedPtr<FJsonObject>& Filter) const
{
	(void)Operation;
	(void)Subject;
	return CountMatchingZoneCards(Zone, Context.SourceCard, Context.Event, Filter);
}

int32 FDAEffectRuntime::CountMatchingZoneCards(const FString& Zone, const FDuelCard& SourceCard,
	const FDEffectEvent& Event, const TSharedPtr<FJsonObject>& Filter) const
{
	int32 Count = 0;
	for (const FDuelCard& Card : CollectCandidates(Zone, SourceCard, Event))
	{
		if (MatchesFilter(Card, Filter, SourceCard, Event))
		{
			++Count;
		}
	}
	return Count;
}

int32 FDAEffectRuntime::ComputeDynamicAmount(const TSharedPtr<FJsonObject>& Operation,
	const FDEffectContext& Context, const FDuelCard& Subject) const
{
	const FString Mode = ReadString(Operation, TEXT("mode"), TEXT("flat"));
	int32 Base = ReadInt(Operation, TEXT("amount"), 0);
	const int32 Multiplier = ReadInt(Operation, TEXT("multiplier"), 1);
	const int32 Divisor = FMath::Max(1, ReadInt(Operation, TEXT("divisor"), 1));
	const TSharedPtr<FJsonObject>* Filter = nullptr;
	Operation->TryGetObjectField(TEXT("count_filter"), Filter);

	int32 Count = 0;
	bool bHasCount = false;
	const FString CountZone = ReadString(Operation, TEXT("count_zone"));
	if (!CountZone.IsEmpty())
	{
		bHasCount = true;
		Count += CountZoneForOperation(Operation, Context, Subject, CountZone, Filter ? *Filter : nullptr);
	}
	const TArray<TSharedPtr<FJsonValue>>* CountZones = nullptr;
	if (Operation->TryGetArrayField(TEXT("count_zones"), CountZones) && CountZones)
	{
		bHasCount = true;
		for (const TSharedPtr<FJsonValue>& Value : *CountZones)
		{
			if (Value.IsValid())
			{
				Count += CountZoneForOperation(Operation, Context, Subject, Value->AsString(), Filter ? *Filter : nullptr);
			}
		}
	}

	int32 SubjectUid = Subject.Uid;
	const FString Of = ReadString(Operation, TEXT("of"));
	if (!Of.IsEmpty())
	{
		SubjectUid = ResolveReference(Of, Context);
		if (SubjectUid == 0) return 0;
	}
	const FDuelCard* LiveSubject = Engine ? Engine->FindCard(SubjectUid) : nullptr;
	if (!LiveSubject && !Of.IsEmpty()) return 0;
	const FDuelCard& StatSubject = LiveSubject ? *LiveSubject : Subject;
	const EDuelOwner Controller = Context.SourceCard.Controller;
	auto CurrentStat = [this, &Context, &StatSubject](bool bAtk)
	{
		const FDEffectStats* Known = Engine->FindMonster(StatSubject.Uid) ? nullptr : Context.Stats.Find(StatSubject.Uid);
		if (Known) return bAtk ? Known->Atk : Known->Def;
		return bAtk ? Engine->GetAtk(StatSubject) : Engine->GetDef(StatSubject);
	};
	if (Mode == TEXT("per_target")) return Base * Context.TargetUids.Num();
	if (Mode == TEXT("per_cost")) return Base * Context.CostUids.Num();
	if (Mode == TEXT("per_last")) return Base * LastMovedCount;
	if (Mode == TEXT("ref_level")) return Base * Context.Reference.Data.Level;
	if (Mode == TEXT("ref_atk")) return Context.ReferenceAtk * Multiplier / Divisor;
	if (Mode == TEXT("sum_atk") || Mode == TEXT("equipped_atk") || Mode == TEXT("equipped_def"))
	{
		int32 Total = 0;
		if (Mode == TEXT("sum_atk"))
		{
			for (const FDuelCard& Card : CollectCardsInZone(CountZone, Controller))
			{
				if (Engine->FindMonster(Card.Uid)) Total += Engine->GetAtk(Card);
			}
			return Total * Multiplier / Divisor;
		}
		// A monster absorbed while face-down lends no stats.
		for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
		{
			for (const FDuelCard& Card : Engine->GetSide(Side).Spells)
			{
				if (Card.IsValid() && Card.IsMonster() && Card.EquippedToUid == Context.SourceCard.Uid && Card.TokenDamage >= 0)
				{
					Total += Mode == TEXT("equipped_atk") ? Card.Data.Atk : Card.Data.Def;
				}
			}
		}
		return Total;
	}
	if (Mode == TEXT("all_lp"))
	{
		return FMath::Max(Engine->GetSide(EDuelOwner::Player).LP, Engine->GetSide(EDuelOwner::Opponent).LP);
	}
	if (Mode == TEXT("doubling"))
	{
		return Base << FMath::Min(12, GetCounterCount(Context.SourceCard.Uid, ReadString(Operation, TEXT("counter"))));
	}
	if (Mode == TEXT("direct_damage_dealt")) return Engine->GetSide(Controller).DirectDamageDealt;
	if (Mode == TEXT("damage_dealt")) return Context.Event.DamageAmount * Multiplier / Divisor;
	if (Mode == TEXT("per_roll")) return Base * LastRandomResult;
	if (Mode == TEXT("base_atk")) return StatSubject.Data.Atk * Multiplier / Divisor;
	if (Mode == TEXT("base_def")) return StatSubject.Data.Def * Multiplier / Divisor;
	if (Mode == TEXT("base_level")) return Base * StatSubject.Data.Level;
	if (Mode == TEXT("double")) return CurrentStat(ReadString(Operation, TEXT("op")) != TEXT("modify_def"));
	if (Mode == TEXT("become")) return Base - CurrentStat(ReadString(Operation, TEXT("op")) != TEXT("modify_def"));

	if (Mode == TEXT("per_counter"))
	{
		const FString Counter = ReadString(Operation, TEXT("counter"), TEXT("spell"));
		if (!Engine->FindMonster(StatSubject.Uid) && !Engine->FindSpellTrap(StatSubject.Uid))
		{
			// "...for each counter that was on it": the card already left.
			const TMap<FString, int32>* Held = DepartedCounters.Find(StatSubject.Uid);
			const int32* Found = Held ? Held->Find(Counter) : nullptr;
			return Found ? Base * *Found : 0;
		}
		return Base * GetCounterCount(StatSubject.Uid, Counter);
	}
	if (Mode == TEXT("per_level"))
	{
		return Base * Engine->GetEffectiveLevel(StatSubject);
	}
	if (Mode == TEXT("per_atk") || Mode == TEXT("atk"))
	{
		return CurrentStat(true) * Multiplier / Divisor;
	}
	if (Mode == TEXT("per_def") || Mode == TEXT("def"))
	{
		return CurrentStat(false) * Multiplier / Divisor;
	}
	if (Mode == TEXT("half_atk"))
	{
		return Engine->GetAtk(StatSubject) / 2;
	}
	if (Mode == TEXT("half_def"))
	{
		return Engine->GetDef(StatSubject) / 2;
	}
	if (Mode == TEXT("per_hand"))
	{
		return Base * Engine->GetSide(Controller).Hand.Num();
	}
	if (Mode == TEXT("per_graveyard"))
	{
		return Base * Engine->GetSide(Controller).Graveyard.Num();
	}
	if (Mode == TEXT("per_banished"))
	{
		return Base * Engine->GetSide(Controller).Banished.Num();
	}
	if (Mode == TEXT("per_deck"))
	{
		return Base * Engine->GetSide(Controller).Deck.Num();
	}
	if (Mode == TEXT("per_extra"))
	{
		return Base * Engine->GetSide(Controller).Extra.Num();
	}
	if (Mode == TEXT("per_monster"))
	{
		int32 Monsters = 0;
		for (const FDuelCard& Card : Engine->GetSide(Controller).Monsters)
		{
			if (Card.IsValid() && Card.bFaceUp) ++Monsters;
		}
		return Base * Monsters;
	}
	if (Mode == TEXT("per_spell_trap"))
	{
		return Base * Engine->GetSide(Controller).Spells.FilterByPredicate(
			[](const FDuelCard& Card) { return Card.IsValid(); }).Num();
	}
	if (bHasCount || Mode == TEXT("per_card") || Mode == TEXT("count"))
	{
		return Base * Count * Multiplier / Divisor;
	}
	return Base * Multiplier / Divisor;
}

bool FDAEffectRuntime::ExecuteAttackLock(const TSharedPtr<FJsonObject>& Operation,
	const FDEffectContext& Context, FString& OutError)
{
	(void)OutError;
	TArray<int32> Targets;
	ResolveOperationTargets(Operation, Context, Context.SourceCard, Context.Event, Targets);
	const FString Op = ReadString(Operation, TEXT("op"));
	const FString Mode = ReadString(Operation, TEXT("mode"), Op == TEXT("must_attack") ? TEXT("must_attack") : TEXT("cannot_attack"));
	const FString Player = ReadString(Operation, TEXT("player"), TEXT("self"));
	const FString Duration = Context.Script.Duration;
	const bool bTurnScoped = Duration == TEXT("until_end_of_turn");
	if (const int32 Turns = ReadInt(Operation, TEXT("count"), 0))
	{
		// The next N turns of the locked monster's controller.
		for (int32 Uid : Targets)
		{
			if (const FDuelCard* Locked = Engine->FindMonster(Uid))
			{
				const int32 First = Engine->TurnNumber + (Locked->Controller == Engine->ActiveSide ? 2 : 1);
				AttackLockUntilTurn.Add(Uid, First + 2 * (Turns - 1));
			}
		}
		return true;
	}

	auto ApplySide = [this, &Mode, bTurnScoped](EDuelOwner Side)
	{
		if (Mode == TEXT("max_attackers") || Mode == TEXT("only_one_attacker"))
		{
			MaxAttackersThisTurn.Add(static_cast<uint8>(Side), 1);
		}
		else if (Mode == TEXT("cannot_attack_directly"))
		{
			CannotAttackDirectlySidesThisTurn.Add(static_cast<uint8>(Side));
		}
		else if (Mode == TEXT("must_attack"))
		{
			for (FDuelCard& Card : Engine->SideRef(Side).Monsters)
			{
				if (Card.IsValid()) MustAttackUids.Add(Card.Uid);
			}
		}
		else if (bTurnScoped)
		{
			CannotAttackSidesThisTurn.Add(static_cast<uint8>(Side));
		}
		else
		{
			for (FDuelCard& Card : Engine->SideRef(Side).Monsters)
			{
				if (Card.IsValid()) CannotAttackUids.Add(Card.Uid);
			}
		}
	};

	// "$last" names one monster: when it never came, nobody is locked.
	if (Targets.Num() == 0 && ReadString(Operation, TEXT("target")) == TEXT("$last")) return true;
	const bool bSideWide = Targets.Num() == 0 || ReadBool(Operation, TEXT("side_wide"), false);
	if (bSideWide)
	{
		if (Player == TEXT("both")) { ApplySide(EDuelOwner::Player); ApplySide(EDuelOwner::Opponent); }
		else if (Player == TEXT("opponent")) ApplySide(Other(Context.SourceCard.Controller));
		else ApplySide(Context.SourceCard.Controller);
	}
	for (int32 Uid : Targets)
	{
		const FDuelCard* Card = Engine->FindMonster(Uid);
		if (!Card)
		{
			continue;
		}
		if (Mode == TEXT("max_attackers") || Mode == TEXT("only_one_attacker"))
		{
			MaxAttackersThisTurn.Add(static_cast<uint8>(Card->Controller), 1);
		}
		else if (Mode == TEXT("cannot_attack_directly"))
		{
			DirectAttackForbiddenUids.Add(Uid);
		}
		else if (Mode == TEXT("must_attack"))
		{
			MustAttackUids.Add(Uid);
		}
		else
		{
			// A turn-scoped lock on specific cards must not become permanent:
			// CannotAttackUids is only cleared when the card leaves the field.
			if (bTurnScoped)
			{
				CannotAttackUidsThisTurn.Add(Uid);
			}
			else
			{
				CannotAttackUids.Add(Uid);
			}
		}
	}
	return true;
}

bool FDAEffectRuntime::ExecuteAttackDirectly(const TSharedPtr<FJsonObject>& Operation,
	const FDEffectContext& Context, FString& OutError)
{
	(void)OutError;
	TArray<int32> Targets;
	ResolveOperationTargetsOrDefault(Operation, Context, Targets);
	for (int32 Uid : Targets)
	{
		DirectAttackAllowedUids.Add(Uid);
	}
	return true;
}

bool FDAEffectRuntime::ExecutePiercing(const TSharedPtr<FJsonObject>& Operation,
	const FDEffectContext& Context, FString& OutError)
{
	(void)OutError;
	TArray<int32> Targets;
	ResolveOperationTargetsOrDefault(Operation, Context, Targets);
	for (int32 Uid : Targets)
	{
		PiercingUids.Add(Uid);
	}
	return true;
}

bool FDAEffectRuntime::ExecuteDestructionReplacement(const TSharedPtr<FJsonObject>& Operation,
	const FDEffectContext& Context, FString& OutError)
{
	(void)OutError;
	TArray<int32> Targets;
	ResolveOperationTargetsOrDefault(Operation, Context, Targets);
	const FString Mode = ReadString(Operation, TEXT("mode"), TEXT("cannot_be_destroyed"));
	for (int32 Uid : Targets)
	{
		if (Context.Script.Duration == TEXT("until_end_of_damage_step")) DamageStepProtectedUids.Add(Uid);
		else RegisterDestructionReplacement(Uid, Mode, false);
	}
	return true;
}

void FDAEffectRuntime::RegisterDestructionReplacement(int32 Uid, const FString& Mode, bool bContinuous)
{
	if (Mode == TEXT("spell_trap"))
	{
		SpellTrapProofUids.Add(Uid);
	}
	else if (Mode == TEXT("battle_once_per_turn"))
	{
		BattleOncePerTurnUids.Add(Uid);
	}
	else if (Mode.Contains(TEXT("battle")) && !Mode.Contains(TEXT("effect")))
	{
		if (bContinuous)
		{
			ContinuousPreventBattleDestructionUids.Add(Uid);
		}
		else
		{
			PreventBattleDestructionUids.Add(Uid);
		}
	}
	else if (Mode.Contains(TEXT("banish")))
	{
		if (bContinuous)
		{
			ContinuousBanishInsteadOfGraveUids.Add(Uid);
		}
		else
		{
			BanishInsteadOfGraveUids.Add(Uid);
		}
	}
	else
	{
		if (bContinuous)
		{
			ContinuousPreventDestructionUids.Add(Uid);
		}
		else
		{
			PreventDestructionUids.Add(Uid);
		}
	}
}

bool FDAEffectRuntime::ExecutePositionLock(const TSharedPtr<FJsonObject>& Operation,
	const FDEffectContext& Context, FString& OutError)
{
	(void)OutError;
	TArray<int32> Targets;
	ResolveOperationTargetsOrDefault(Operation, Context, Targets);
	const FString Mode = ReadString(Operation, TEXT("mode"), TEXT("cannot_change"));
	for (int32 Uid : Targets)
	{
		if (Mode.Contains(TEXT("end")) || Mode.Contains(TEXT("battle")))
		{
			EndBattleDefenseUids.Add(Uid);
		}
		else
		{
			CannotChangePositionUids.Add(Uid);
		}
	}
	return true;
}

bool FDAEffectRuntime::ExecuteSpiritReturn(const TSharedPtr<FJsonObject>& Operation,
	const FDEffectContext& Context, FString& OutError)
{
	(void)OutError;
	TArray<int32> Targets;
	ResolveOperationTargetsOrDefault(Operation, Context, Targets);
	for (int32 Uid : Targets)
	{
		SpiritReturnUids.Add(Uid);
	}
	return true;
}

bool FDAEffectRuntime::ExecuteUnionEquip(const TSharedPtr<FJsonObject>& Operation,
	const FDEffectContext& Context, bool bUnequip, FString& OutError)
{
	if (!bUnequip)
	{
		FDuelCard* Source = Engine->FindMonster(Context.SourceCard.Uid);
		if (!Source)
		{
			OutError = TEXT("union source is not a face-up monster");
			return false;
		}
		TArray<int32> Targets;
		ResolveOperationTargets(Operation, Context, Context.SourceCard, Context.Event, Targets);
		const int32 TargetUid = Targets.Num() > 0 ? Targets[0] : 0;
		FDuelCard* Target = Engine->FindMonster(TargetUid);
		if (!Target || Target->Uid == Source->Uid)
		{
			OutError = TEXT("union equip needs another monster target");
			return false;
		}
		const int32 SourceUid = Source->Uid;
		// Whatever this monster wore itself has nothing left to hold on to.
		Engine->CleanupEquips(*Source);
		Target = Engine->FindMonster(TargetUid);
		FDuelCard Copy;
		if (!Target || !Engine->RemoveFromZone(Copy, SourceUid))
		{
			OutError = TEXT("union source left the field");
			return false;
		}
		if (!Engine->PlaceSpellTrap(Context.SourceCard.Controller, Copy, true, false))
		{
			Engine->MoveToGrave(Copy, TEXT("no spell trap zone"), true);
			OutError = TEXT("no Spell/Trap zone for the Union monster");
			return false;
		}
		if (FDuelCard* Equip = Engine->FindSpellTrap(SourceUid))
		{
			Equip->EquippedToUid = TargetUid;
			OnEquipped(*Equip, *Target);
		}
		Engine->Log(FString::Printf(TEXT("%s equips to %s as a Union monster."), *CardName(Copy), *CardName(*Target)), TEXT("effect"));
		RecomputeContinuous();
		return true;
	}

	FDuelCard* Equip = Engine->FindSpellTrap(Context.SourceCard.Uid);
	if (!Equip)
	{
		OutError = TEXT("union card is not equipped");
		return false;
	}
	const int32 EquipUid = Equip->Uid;
	FDuelCard Copy;
	if (!Engine->RemoveFromZone(Copy, EquipUid))
	{
		OutError = TEXT("union card left the field");
		return false;
	}
	Copy.EquippedToUid = 0;
	const FString PositionValue = ReadString(Operation, TEXT("position"), TEXT("attack"));
	const EDuelPosition Position = PositionValue == TEXT("defense") ? EDuelPosition::Defense : EDuelPosition::Attack;
	if (!Engine->PlaceMonster(Context.SourceCard.Controller, Copy, true, Position))
	{
		Engine->MoveToGrave(Copy, TEXT("no monster zone"), true);
		OutError = TEXT("no monster zone for the Union monster");
		return false;
	}
	if (FDuelCard* Placed = Engine->FindMonster(EquipUid))
	{
		Placed->bSpecialSummoned = true;
		Engine->OnSummon(*Placed, true, 0);
	}
	RecomputeContinuous();
	return true;
}

bool FDAEffectRuntime::ExecuteInherentSummon(const TSharedPtr<FJsonObject>& Operation,
	const FDEffectContext& Context, FString& OutError)
{
	TArray<int32> Targets;
	ResolveOperationTargetsOrDefault(Operation, Context, Targets);
	const FString PositionValue = ReadString(Operation, TEXT("position"), TEXT("attack"));
	const EDuelPosition Position = PositionValue == TEXT("defense") ? EDuelPosition::Defense : EDuelPosition::Attack;
	const bool bToOpponent = ReadString(Operation, TEXT("to")) == TEXT("opponent");
	for (int32 Uid : Targets)
	{
		FDuelCard* Card = Engine->FindCard(Uid);
		if (!Card)
		{
			continue;
		}
		const bool bFromField = IsFieldZoneString(ZoneStringOf(*Card));
		FDuelCard Copy;
		if (!Engine->RemoveFromZone(Copy, Uid))
		{
			continue;
		}
		if (!Engine->PlaceMonster(bToOpponent ? Other(Copy.Owner) : Copy.Owner, Copy, true, Position))
		{
			Engine->MoveToGrave(Copy, TEXT("no monster zone"), bFromField);
			continue;
		}
		if (FDuelCard* Placed = Engine->FindMonster(Uid))
		{
			Placed->bSpecialSummoned = true;
			Engine->Log(FString::Printf(TEXT("%s %s by its own effect."),
				*Engine->SideDoes(Copy.Owner, TEXT("Special Summon")), *CardName(*Placed)), TEXT("summon"));
			Engine->OnSummon(*Placed, true, 0);
		}
	}
	return true;
}

bool FDAEffectRuntime::ExecuteRandomOutcome(const TSharedPtr<FJsonObject>& Operation,
	const FDEffectContext& Context, bool bDie, FString& OutError)
{
	const bool bCoin = !bDie;
	const int32 Count = FMath::Clamp(ReadInt(Operation, TEXT("count"), 1), 1, 10);
	LastRandomResults.Reset();
	int32 Sum = 0;
	int32 Heads = 0;
	for (int32 I = 0; I < Count; ++I)
	{
		const int32 Result = Engine->Random.RandRange(1, bDie ? 6 : 2);
		LastRandomResults.Add(Result);
		Sum += Result;
		if (bCoin && Result == 1)
		{
			++Heads;
		}
	}
	LastRandomResult = Sum;
	LastOutcome = bCoin ? Heads : Sum;
	int32 SuccessMin = ReadInt(Operation, TEXT("success_min"), ReadInt(Operation, TEXT("threshold"), bCoin ? 1 : 1));
	int32 SuccessMax = ReadInt(Operation, TEXT("success_max"), 999);
	if (bCoin && ReadInt(Operation, TEXT("success_min"), -1) < 0 && !Operation->HasField(TEXT("threshold")))
	{
		SuccessMin = 1;
	}
	const int32 CompareValue = bCoin ? Heads : Sum;
	const bool bSuccess = CompareValue >= SuccessMin && CompareValue <= SuccessMax;

	FString Results;
	for (int32 Result : LastRandomResults)
	{
		if (!Results.IsEmpty()) Results += TEXT(", ");
		Results += bCoin ? FString(Result == 1 ? TEXT("Heads") : TEXT("Tails")) : FString::FromInt(Result);
	}
	Engine->Log(FString::Printf(TEXT("%s: the %s %s %s."), *CardName(Context.SourceCard),
		bCoin ? (Count == 1 ? TEXT("coin") : TEXT("coins")) : (Count == 1 ? TEXT("die") : TEXT("dice")),
		bCoin ? (Count == 1 ? TEXT("lands on") : TEXT("land on")) : (Count == 1 ? TEXT("shows") : TEXT("show")), *Results), TEXT("effect"));

	Engine->EmitVisual(EDuelVisualEventType::Effect, Context.SourceCard.Controller, &Context.SourceCard,
		bCoin ? Heads : Sum, bCoin ? (bSuccess ? TEXT("COIN HEADS") : TEXT("COIN TAILS")) : TEXT("DIE"));

	auto RunBranch = [this, &Operation, &Context, &OutError](const TCHAR* Key) -> bool
	{
		const TArray<TSharedPtr<FJsonValue>>* Branch = nullptr;
		if (!Operation->TryGetArrayField(Key, Branch) || !Branch)
		{
			return true;
		}
		TArray<TSharedPtr<FJsonObject>> BranchOps;
		for (const TSharedPtr<FJsonValue>& Value : *Branch)
		{
			if (Value.IsValid() && Value->AsObject().IsValid())
			{
				BranchOps.Add(Value->AsObject());
			}
		}
		if (BranchOps.ContainsByPredicate([](const TSharedPtr<FJsonObject>& Step) { return ReadString(Step, TEXT("op")) == TEXT("choose"); }))
		{
			// A branch with a question becomes part of the script itself.
			SplicedOperations = BranchOps;
			return true;
		}
		return ExecuteOperationsList(BranchOps, Context, OutError);
	};
	if (!RunBranch(bSuccess ? TEXT("success_operations") : TEXT("failure_operations")))
	{
		return false;
	}
	return true;
}

bool FDAEffectRuntime::ApplyContinuousStat(const TSharedPtr<FJsonObject>& Operation,
	const FDEffectContext& Context, bool bAtk)
{
	const FDuelCard& Card = Context.SourceCard;
	TArray<int32> Targets;
	FString TargetString;
	const bool bStringTarget = Operation->TryGetStringField(TEXT("target"), TargetString);
	if (bStringTarget && (TargetString == TEXT("$self") || TargetString == TEXT("$equipped")))
	{
		if (Context.Script.Trigger == EDEffectTrigger::EquipContinuous || TargetString == TEXT("$equipped"))
		{
			if (Card.EquippedToUid != 0) Targets.Add(Card.EquippedToUid);
		}
		else if (Context.Script.Trigger == EDEffectTrigger::FieldContinuous)
		{
			for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
			{
				for (const FDuelCard& Monster : Engine->GetSide(Side).Monsters)
				{
					if (Monster.IsValid() && Monster.bFaceUp) Targets.Add(Monster.Uid);
				}
			}
		}
		else
		{
			Targets.Add(Card.Uid);
		}
	}
	else if (Operation->HasField(TEXT("target")))
	{
		if (!CollectWholeZoneOperationTargets(Operation, Card, Context.Event, Targets))
		{
			ResolveOperationTargets(Operation, Context, Card, Context.Event, Targets);
		}
	}
	else if (Context.Script.Trigger == EDEffectTrigger::EquipContinuous)
	{
		if (Card.EquippedToUid != 0) Targets.Add(Card.EquippedToUid);
	}
	else if (Context.Script.Trigger == EDEffectTrigger::FieldContinuous)
	{
		for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
		{
			for (const FDuelCard& Monster : Engine->GetSide(Side).Monsters)
			{
				if (Monster.IsValid() && Monster.bFaceUp) Targets.Add(Monster.Uid);
			}
		}
	}
	else
	{
		Targets.Add(Card.Uid);
	}

	const FString Mode = ReadString(Operation, TEXT("mode"), TEXT("flat"));
	for (int32 Uid : Targets)
	{
		const FDuelCard* Target = Engine->FindCard(Uid);
		if (!Target || !Target->IsMonster())
		{
			continue;
		}
		int32 Amount = ComputeDynamicAmount(Operation, Context, *Target);
		if (Mode == TEXT("set_atk") || Mode == TEXT("set_def"))
		{
			const int32 Wanted = ReadInt(Operation, TEXT("amount"), bAtk ? Target->Data.Atk : Target->Data.Def);
			Amount = Wanted - (bAtk ? Target->Data.Atk : Target->Data.Def);
		}
		if (bAtk)
		{
			ContinuousAtkModifiers.FindOrAdd(Uid) += Amount;
		}
		else
		{
			ContinuousDefModifiers.FindOrAdd(Uid) += Amount;
		}
	}
	return true;
}

bool FDAEffectRuntime::ApplyContinuousRestriction(const TSharedPtr<FJsonObject>& Operation,
	const FDEffectContext& Context)
{
	const FDuelCard& Card = Context.SourceCard;
	const FString Op = ReadString(Operation, TEXT("op"));
	TArray<int32> Targets;
	if (Operation->HasField(TEXT("target")))
	{
		if (!CollectWholeZoneOperationTargets(Operation, Card, Context.Event, Targets))
		{
			ResolveOperationTargets(Operation, Context, Card, Context.Event, Targets);
		}
	}
	else if (Context.Script.Trigger == EDEffectTrigger::EquipContinuous)
	{
		if (Card.EquippedToUid != 0) Targets.Add(Card.EquippedToUid);
	}
	else if (Context.Script.Trigger == EDEffectTrigger::FieldContinuous)
	{
		for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
		{
			for (const FDuelCard& Monster : Engine->GetSide(Side).Monsters)
			{
				if (Monster.IsValid() && Monster.bFaceUp) Targets.Add(Monster.Uid);
			}
		}
	}
	else
	{
		Targets.Add(Card.Uid);
	}

	const FString Mode = ReadString(Operation, TEXT("mode"), Op == TEXT("must_attack") ? TEXT("must_attack") : TEXT("cannot_attack"));
	const FString Player = ReadString(Operation, TEXT("player"), TEXT("self"));
	auto ApplySide = [this, &Mode](EDuelOwner Side)
	{
		if (Mode == TEXT("max_attackers") || Mode == TEXT("only_one_attacker"))
		{
			MaxAttackersPerSide.Add(static_cast<uint8>(Side), 1);
		}
		else if (Mode == TEXT("cannot_attack_directly"))
		{
			for (const FDuelCard& Monster : Engine->GetSide(Side).Monsters)
			{
				if (Monster.IsValid()) ContinuousDirectAttackForbiddenUids.Add(Monster.Uid);
			}
		}
		else if (Mode == TEXT("must_attack"))
		{
			for (const FDuelCard& Monster : Engine->GetSide(Side).Monsters)
			{
				if (Monster.IsValid()) ContinuousMustAttackUids.Add(Monster.Uid);
			}
		}
		else
		{
			for (const FDuelCard& Monster : Engine->GetSide(Side).Monsters)
			{
				if (Monster.IsValid()) ContinuousCannotAttackUids.Add(Monster.Uid);
			}
		}
	};
	// Only an operation that names a side covers a side: a lock on the opponent's
	// monsters reaches nobody while they control none.
	if (Operation->HasField(TEXT("player")) || ReadBool(Operation, TEXT("side_wide"), false))
	{
		if (Player == TEXT("both")) { ApplySide(EDuelOwner::Player); ApplySide(EDuelOwner::Opponent); }
		else if (Player == TEXT("opponent")) ApplySide(Other(Card.Controller));
		else ApplySide(Card.Controller);
	}
	for (int32 Uid : Targets)
	{
		if (Mode == TEXT("max_attackers") || Mode == TEXT("only_one_attacker"))
		{
			if (const FDuelCard* Monster = Engine->FindMonster(Uid))
			{
				MaxAttackersPerSide.Add(static_cast<uint8>(Monster->Controller), 1);
			}
		}
		else if (Mode == TEXT("cannot_attack_directly"))
		{
			ContinuousDirectAttackForbiddenUids.Add(Uid);
		}
		else if (Mode == TEXT("must_attack"))
		{
			ContinuousMustAttackUids.Add(Uid);
		}
		else
		{
			ContinuousCannotAttackUids.Add(Uid);
		}
	}
	return true;
}

bool FDAEffectRuntime::ExecuteOperation(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context,
	FString& OutError)
{
	const FString Op = ReadString(Operation, TEXT("op"));
	// Whoever's effect puts a monster on the field Summons it, on either side.
	TGuardValue<int32> Summoner(Engine->EffectSummoner, static_cast<int32>(Context.SourceCard.Controller));
	const TSharedPtr<FJsonObject>* IfRoll = nullptr;
	if (Operation->TryGetObjectField(TEXT("if_roll"), IfRoll) && IfRoll && IfRoll->IsValid()
		&& (LastOutcome < ReadInt(*IfRoll, TEXT("min"), 0) || LastOutcome > ReadInt(*IfRoll, TEXT("max"), 999)))
	{
		return true;
	}
	const TSharedPtr<FJsonObject>* IfLast = nullptr;
	if (Operation->TryGetObjectField(TEXT("if_last"), IfLast) && IfLast && IfLast->IsValid())
	{
		// "If the discarded card was a Monster Card, ..."
		const FDuelCard* Last = Engine->FindCard(LastMovedUid);
		if (!Last || !EvaluateCondition(*IfLast, *Last, Context.SourceCard, Context.Event)) return true;
	}
	if (Op == TEXT("draw")) return ExecuteDraw(Operation, Context, OutError);
	if (Op == TEXT("discard")) return ExecuteDiscard(Operation, Context, OutError);
	if (Op == TEXT("search")) return ExecuteSearch(Operation, Context, OutError);
	if (Op == TEXT("mill")) return ExecuteMill(Operation, Context, OutError);
	if (Op == TEXT("banish")) return ExecuteBanish(Operation, Context, OutError);
	if (Op == TEXT("destroy")) return ExecuteDestroy(Operation, Context, OutError);
	if (Op == TEXT("send_to_grave") || Op == TEXT("send_to_graveyard")) return ExecuteSendToGrave(Operation, Context, OutError);
	if (Op == TEXT("summon")) return ExecuteSummon(Operation, Context, false, OutError);
	if (Op == TEXT("special_summon")) return ExecuteSummon(Operation, Context, true, OutError);
	if (Op == TEXT("set")) return ExecuteSet(Operation, Context, OutError);
	if (Op == TEXT("change_position")) return ExecutePosition(Operation, Context, OutError);
	if (Op == TEXT("modify_atk")) return ExecuteStatModifier(Operation, Context, true, OutError);
	if (Op == TEXT("modify_def")) return ExecuteStatModifier(Operation, Context, false, OutError);
	if (Op == TEXT("damage") || Op == TEXT("inflict_damage")) return ExecuteDamageOrHeal(Operation, Context, false, OutError);
	if (Op == TEXT("heal") || Op == TEXT("gain_lp")) return ExecuteDamageOrHeal(Operation, Context, true, OutError);
	if (Op == TEXT("add_counter") || Op == TEXT("place_counter")) return ExecuteCounter(Operation, Context, false, OutError);
	if (Op == TEXT("remove_counter")) return ExecuteCounter(Operation, Context, true, OutError);
	if (Op == TEXT("return_to_hand") || Op == TEXT("return_to_deck") || Op == TEXT("return_to_extra")) return ExecuteReturn(Operation, Context, OutError);
	if (Op == TEXT("equip")) return ExecuteEquip(Operation, Context, OutError);
	if (Op == TEXT("take_control") || Op == TEXT("control")) return ExecuteControl(Operation, Context, OutError);
	if (Op == TEXT("fusion")) return ExecuteFusion(Operation, Context, OutError);
	if (Op == TEXT("ritual")) return ExecuteRitual(Operation, Context, OutError);
	if (Op == TEXT("reveal")) return ExecuteReveal(Operation, Context, OutError);
	if (Op == TEXT("shuffle")) return ExecuteShuffle(Operation, Context, OutError);
	if (Op == TEXT("negate")) return ExecuteNegate(Operation, Context, OutError);
	if (Op == TEXT("negate_activation")) return ExecuteNegate(Operation, Context, OutError);
	if (Op == TEXT("lock_activation"))
	{
		const FString Mode = ReadString(Operation, TEXT("mode"));
		if (Mode.Contains(TEXT("spell"))) bSpellActivationLocked = true;
		if (Mode.Contains(TEXT("monster"))) bMonsterEffectLocked = true;
		if (Mode.Contains(TEXT("trap")) || Mode.IsEmpty()) bTrapActivationLocked = true;
		if (Mode.Contains(TEXT("effect"))) bTrapEffectNegated = true;
		return true;
	}
	if (Op == TEXT("allow_fusion"))
	{
		AllowedFusionTypes.Add(ReadString(Operation, TEXT("fusion_type"), TEXT("Fusion Gate")));
		return true;
	}
	if (Op == TEXT("redirect_battle_damage")) { RedirectBattleDamageUids.Add(Context.SourceCard.Uid); return true; }
	if (Op == TEXT("prevent_battle_damage"))
	{
		Engine->SideRef(Context.SourceCard.Controller).bBattleDamageZeroThisTurn = true;
		return true;
	}
	if (Op == TEXT("battle_damage_zero")) { BattleDamageZeroUids.Add(Context.SourceCard.Uid); return true; }
	if (Op == TEXT("battle_damage_modifier"))
	{
		TArray<int32> Targets;
		ResolveOperationTargetsOrDefault(Operation, Context, Targets);
		const FString Mode = ReadString(Operation, TEXT("mode"), TEXT("zero"));
		const float Multiplier = Mode == TEXT("half") ? 0.5f : (Mode == TEXT("double") ? 2.f : 0.f);
		for (int32 Uid : Targets)
		{
			BattleDamageMultipliers.Add(Uid, Multiplier);
		}
		return true;
	}
	if (Op == TEXT("skip_phase") || Op == TEXT("skip_draw"))
	{
		const bool bEnemy = ReadString(Operation, TEXT("player")) == TEXT("opponent");
		const EDuelOwner Side = bEnemy ? Other(Context.SourceCard.Controller) : Context.SourceCard.Controller;
		const int32 Count = FMath::Max(1, ReadInt(Operation, TEXT("count"), 1));
		if (ReadString(Operation, TEXT("mode")) == TEXT("battle")) Engine->SkipBattlePhases(Side, Count);
		else if (ReadString(Operation, TEXT("mode")) == TEXT("standby")) Engine->SideRef(Side).SkipStandbys += Count;
		else Engine->SideRef(Side).SkipDraws += Count;
		return true;
	}
	if (Op == TEXT("declare"))
	{
		DeclaredValues.Add(Context.SourceCard.Uid, ReadString(Operation, TEXT("value")));
		return true;
	}
	if (Op == TEXT("win_duel"))
	{
		Engine->EndDuel(Context.SourceCard.Controller, ReadString(Operation, TEXT("reason"), CardName(Context.SourceCard)));
		return true;
	}
	if (Op == TEXT("win_countdown"))
	{
		int32& Turns = Engine->SideRef(Context.SourceCard.Controller).WinCountdown;
		if (Turns == 0) Turns = FMath::Max(1, ReadInt(Operation, TEXT("count"), 20));
		return true;
	}
	if (Op == TEXT("absorb") || Op == TEXT("place_face_up") || Op == TEXT("excavate_monster") || Op == TEXT("offer_cards")
		|| Op == TEXT("swap_deck_and_graveyard") || Op == TEXT("reset_duelists"))
	{
		return ExecuteDeckOperation(Op, Operation, Context);
	}
	// These only mean something while their card is face-up (RecomputeContinuous).
	if (Op == TEXT("banish_all") || Op == TEXT("battle_phase_lock") || Op == TEXT("modify_level")) return true;
	if (Op == TEXT("none")) return true;
	if (Op == TEXT("pay_lp"))
	{
		const FString Mode = ReadString(Operation, TEXT("mode"));
		const int32 Amount = Mode == TEXT("half") ? Engine->GetSide(Context.SourceCard.Controller).LP / 2
			: (Mode.IsEmpty() ? ReadInt(Operation, TEXT("amount"), 0) : ComputeDynamicAmount(Operation, Context, Context.SourceCard));
		Engine->PayLp(Context.SourceCard.Controller, Amount, CardName(Context.SourceCard));
		return true;
	}
	if (Op == TEXT("destroy_at_end"))
	{
		TArray<int32> Targets;
		ResolveOperationTargets(Operation, Context, Context.SourceCard, Context.Event, Targets);
		const FString Mode = ReadString(Operation, TEXT("mode"), TEXT("destroy"));
		for (int32 Uid : Targets)
		{
			if (const int32 Turns = ReadInt(Operation, TEXT("count"), 0)) DelayedDestroys.Add(Uid, Engine->TurnNumber + Turns);
			else if (Mode == TEXT("destroy")) EndPhaseDestroyUids.Add(Uid);
			else EndPhaseDepartures.Add(Uid, Mode);
		}
		return true;
	}
	if (Op == TEXT("end_battle_phase")) { Engine->EndBattlePhaseByEffect(); return true; }
	if (Op == TEXT("summon_token"))
	{
		const bool bEnemy = ReadString(Operation, TEXT("player")) == TEXT("opponent");
		FDuelTokenSpec Spec;
		Spec.Name = ReadString(Operation, TEXT("name"), TEXT("Token"));
		Spec.MonsterType = ReadString(Operation, TEXT("monster_type"));
		Spec.Attribute = ReadString(Operation, TEXT("attribute"));
		Spec.Level = ReadInt(Operation, TEXT("level"), 1);
		Spec.Atk = ReadInt(Operation, TEXT("atk"), 0);
		Spec.Def = ReadInt(Operation, TEXT("def"), 0);
		Spec.bNoTributeSummon = ReadString(Operation, TEXT("mode")) == TEXT("no_tribute_summon");
		Spec.bCannotAttack = ReadString(Operation, TEXT("mode")) == TEXT("cannot_attack");
		(ReadString(Operation, TEXT("mode")) == TEXT("battle_damage") ? Spec.BattleDamage : Spec.DestroyDamage) = ReadInt(Operation, TEXT("amount"), 0);
		const FString Position = ReadString(Operation, TEXT("position"));
		Spec.Position = Position == TEXT("attack") ? EDuelPosition::Attack : EDuelPosition::Defense;
		const FString CountZone = ReadString(Operation, TEXT("count_zone"));
		Engine->SummonTokens(bEnemy ? Other(Context.SourceCard.Controller) : Context.SourceCard.Controller, Spec,
			CountZone.IsEmpty() ? FMath::Max(1, ReadInt(Operation, TEXT("count"), 1))
				: CollectCardsInZone(CountZone, Context.SourceCard.Controller).Num());
		return true;
	}
	if (Op == TEXT("extra_attack"))
	{
		TArray<int32> Targets;
		ResolveOperationTargets(Operation, Context, Context.SourceCard, Context.Event, Targets);
		if (Targets.Num() == 0) Targets = Context.TargetUids;
		for (int32 Uid : Targets)
		{
			if (FDuelCard* Card = Engine->FindMonster(Uid))
			{
				Card->ExtraAttacks += FMath::Max(1, ReadInt(Operation, TEXT("count"), 1));
			}
		}
		return true;
	}
	if (Op == TEXT("attack_directly")) return ExecuteAttackDirectly(Operation, Context, OutError);
	if (Op == TEXT("attack_lock") || Op == TEXT("must_attack")) return ExecuteAttackLock(Operation, Context, OutError);
	if (Op == TEXT("negate_attack")) { bAttackNegated = true; return true; }
	if (Op == TEXT("piercing")) return ExecutePiercing(Operation, Context, OutError);
	if (Op == TEXT("destruction_replacement") || Op == TEXT("destroy_replace"))
	{
		return ExecuteDestructionReplacement(Operation, Context, OutError);
	}
	if (Op == TEXT("battle_position_lock")) return ExecutePositionLock(Operation, Context, OutError);
	if (Op == TEXT("spirit_return")) return ExecuteSpiritReturn(Operation, Context, OutError);
	if (Op == TEXT("summon_lock"))
	{
		const FString Player = ReadString(Operation, TEXT("player"), TEXT("both"));
		const FString Mode = ReadString(Operation, TEXT("mode"), TEXT("both"));
		const bool bNextTurn = Context.Script.Duration == TEXT("until_end_of_next_turn");
		auto LockSide = [this, &Mode, bNextTurn](EDuelOwner Side)
		{
			if (bNextTurn)
			{
				Engine->SideRef(Side).SummonLockTurn = Engine->TurnNumber + 1;
				return;
			}
			SummonLocks.Add(Side, Mode);
		};
		if (Player == TEXT("both")) { LockSide(EDuelOwner::Player); LockSide(EDuelOwner::Opponent); }
		else if (Player == TEXT("opponent")) LockSide(Other(Context.SourceCard.Controller));
		else LockSide(Context.SourceCard.Controller);
		return true;
	}
	if (Op == TEXT("union_equip")) return ExecuteUnionEquip(Operation, Context, false, OutError);
	if (Op == TEXT("union_unequip")) return ExecuteUnionEquip(Operation, Context, true, OutError);
	if (Op == TEXT("inherent_special_summon")) return ExecuteInherentSummon(Operation, Context, OutError);
	if (Op == TEXT("look_at_deck"))
	{
		const EDuelOwner Viewer = Context.SourceCard.Controller;
		const EDuelOwner DeckSide = ReadString(Operation, TEXT("player")) == TEXT("opponent") ? Other(Viewer) : Viewer;
		const TArray<FDuelCard>& Deck = Engine->GetSide(DeckSide).Deck;
		TArray<int32> Top;
		FString Names;
		for (int32 Index = Deck.Num() - 1; Index >= 0 && Top.Num() < FMath::Max(1, ReadInt(Operation, TEXT("count"), 1)); --Index)
		{
			Top.Add(Deck[Index].Uid);
			Names += (Names.IsEmpty() ? TEXT("") : TEXT(", ")) + CardName(Deck[Index]);
		}
		if (ReadString(Operation, TEXT("mode")) == TEXT("rearrange")) ArrangeDeckTop(Context.SourceCard, DeckSide, Top, TArray<int32>());
		else if (Viewer == EDuelOwner::Player)
		{
			Engine->Log(FString::Printf(TEXT("%s shows, from the top: %s."), *CardName(Context.SourceCard), *Names), TEXT("effect"));
		}
		return true;
	}
	if (Op == TEXT("declare_name") || Op == TEXT("redirect_attack"))
	{
		Engine->Log(FString::Printf(TEXT("Effect operation '%s' is recorded but has no visual callback."), *Op), TEXT("effect"));
		return true;
	}
	if (Op == TEXT("roll_die") || Op == TEXT("toss_coin"))
	{
		return ExecuteRandomOutcome(Operation, Context, Op == TEXT("roll_die"), OutError);
	}
	if (Op == TEXT("excavate"))
	{
		const int32 Count = FMath::Max(1, ReadInt(Operation, TEXT("count"), 1));
		Engine->Mill(Context.SourceCard.Controller, Count);
		return true;
	}
	if (Op == TEXT("copy"))
	{
		int32 SourceId = 0;
		Operation->TryGetNumberField(TEXT("card_id"), SourceId);
		if (SourceId > 0 && Engine)
		{
			if (const FCardRecord* Record = Engine->Database ? Engine->Database->FindCard(SourceId) : nullptr)
			{
				for (int32 Uid : Context.TargetUids)
				{
					if (FDuelCard* Card = Engine->FindCard(Uid))
					{
						Card->Data = *Record;
						Card->bAlteredData = true;
					}
				}
			}
		}
		return true;
	}

	if (ExecuteSpecialOperation(Op, Operation, Context)) return true;
	OutError = FString::Printf(TEXT("unsupported operation '%s'"), *Op);
	return false;
}

void FDAEffectRuntime::ArrangeDeckTop(const FDuelCard& Source, EDuelOwner DeckSide, const TArray<int32>& Remaining,
	const TArray<int32>& Ordered)
{
	if (Remaining.Num() > 1)
	{
		TArray<int32> Best = Remaining;
		Best.Sort([this](int32 A, int32 B)
		{
			const FDuelCard* Left = Engine->FindCard(A);
			const FDuelCard* Right = Engine->FindCard(B);
			return Left && Right && Engine->AiCardValue(*Left) > Engine->AiCardValue(*Right);
		});
		Engine->ChooseCardsFor(Source.Controller, Source, FString::Printf(TEXT("%s: choose card %d from the top of the Deck."),
			*CardName(Source), Ordered.Num() + 1), Remaining, 1, Best,
			[this, Source, DeckSide, Remaining, Ordered](const TArray<int32>& Picked)
			{
				TArray<int32> Left = Remaining;
				TArray<int32> Next = Ordered;
				for (int32 Uid : Picked)
				{
					Left.Remove(Uid);
					Next.Add(Uid);
				}
				ArrangeDeckTop(Source, DeckSide, Left, Next);
			});
		return;
	}
	TArray<int32> Final = Ordered;
	Final.Append(Remaining);
	TArray<FDuelCard>& Deck = Engine->SideRef(DeckSide).Deck;
	// The top of the Deck is the end of the array.
	for (int32 Index = Final.Num() - 1; Index >= 0; --Index)
	{
		const int32 Place = Deck.IndexOfByPredicate([Uid = Final[Index]](const FDuelCard& Card) { return Card.Uid == Uid; });
		if (Place == INDEX_NONE) continue;
		const FDuelCard Card = Deck[Place];
		Deck.RemoveAt(Place);
		Deck.Add(Card);
	}
}

bool FDAEffectRuntime::ExecuteDeckOperation(const FString& Op, const TSharedPtr<FJsonObject>& Operation,
	const FDEffectContext& Context)
{
	const EDuelOwner Side = Context.SourceCard.Controller;
	const FDuelCard& Source = Context.SourceCard;
	if (Op == TEXT("swap_deck_and_graveyard"))
	{
		for (EDuelOwner Seat : { Side, Other(Side) })
		{
			FDuelSide& State = Engine->SideRef(Seat);
			TArray<FDuelCard> NewDeck;
			for (const FDuelCard& Card : State.Graveyard)
			{
				if (Card.bExtra) State.Extra.Add(Card);
				else NewDeck.Add(Card);
			}
			State.Graveyard = State.Deck;
			State.Deck = NewDeck;
			Engine->ShuffleSide(State);
		}
		Engine->Log(TEXT("Both players exchange their Graveyard with their Deck."), TEXT("effect"));
		return true;
	}
	if (Op == TEXT("reset_duelists"))
	{
		for (EDuelOwner Seat : { Side, Other(Side) })
		{
			TArray<int32> Uids;
			const FDuelSide& State = Engine->GetSide(Seat);
			for (const TArray<FDuelCard>* Zone : { &State.Monsters, &State.Spells, &State.Hand, &State.Graveyard })
			{
				for (const FDuelCard& Card : *Zone) if (Card.IsValid()) Uids.Add(Card.Uid);
			}
			if (State.Field.IsValid()) Uids.Add(State.Field.Uid);
			for (int32 Uid : Uids)
			{
				FDuelCard Copy;
				if (Engine->RemoveFromZone(Copy, Uid)) Engine->MoveToDeckBottom(Copy);
			}
		}
		for (EDuelOwner Seat : { Side, Other(Side) })
		{
			Engine->ShuffleSide(Engine->SideRef(Seat));
			if (!Engine->bWinnerSet) Engine->Draw(Seat, FMath::Max(1, ReadInt(Operation, TEXT("count"), 5)));
		}
		return true;
	}
	if (Op == TEXT("excavate_monster"))
	{
		// Turn cards over until a monster that can be Normal Summoned appears.
		const EDuelOwner DeckSide = ReadString(Operation, TEXT("player")) == TEXT("opponent") ? Other(Side) : Side;
		const int32 Limit = ReadInt(Operation, TEXT("count"), 0);
		int32 Turned = 0;
		while (Engine->GetSide(DeckSide).Deck.Num() > 0 && !Engine->bWinnerSet)
		{
			const FDuelCard Top = Engine->GetSide(DeckSide).Deck.Last();
			++Turned;
			const bool bSummonable = Top.IsMonster() && !Top.bExtra && !Engine->IsNormalSummonLocked(Top)
				&& Engine->EmptyMonsterZone(Side) != INDEX_NONE;
			FDuelCard Copy;
			Engine->RemoveFromZone(Copy, Top.Uid);
			Engine->EmitVisual(EDuelVisualEventType::Search, DeckSide, &Copy, 0, TEXT("EXCAVATE"));
			Engine->Log(FString::Printf(TEXT("%s turns over %s."), *CardName(Source), *CardName(Copy)), TEXT("effect"));
			if (bSummonable)
			{
				if (Engine->PlaceMonster(Side, Copy, true, EDuelPosition::Attack))
				{
					Engine->Log(FString::Printf(TEXT("%s is Special Summoned."), *CardName(Copy)), TEXT("summon"));
					Engine->ChooseSummonPosition(Side, Copy.Uid, [this](FDuelCard& Placed) { Engine->OnSummon(Placed, true, 0); });
				}
				return true;
			}
			if (Limit > 0)
			{
				Engine->MoveToHand(Copy);
				if (Turned >= Limit) return true;
			}
			else Engine->MoveToGrave(Copy, TEXT("excavated"), false);
		}
		return true;
	}
	if (Op == TEXT("absorb"))
	{
		TArray<int32> Targets;
		ResolveOperationTargets(Operation, Context, Source, Context.Event, Targets);
		if (Targets.Num() == 0 || !Engine->FindMonster(Source.Uid) || Engine->EmptySpellZone(Side) == INDEX_NONE) return true;
		FDuelCard Copy;
		if (!Engine->FindMonster(Targets[0]) || !Engine->RemoveFromZone(Copy, Targets[0])) return true;
		Engine->CleanupEquips(Copy);
		if (Copy.bToken)
		{
			Engine->Log(FString::Printf(TEXT("%s takes %s, which vanishes."), *CardName(Source), *CardName(Copy)), TEXT("effect"));
			return true;
		}
		// A face-down monster lends no ATK or DEF.
		Copy.TokenDamage = Copy.bFaceUp ? 0 : -1;
		if (!Engine->PlaceSpellTrap(Side, Copy, true, false)) return true;
		if (FDuelCard* Equip = Engine->FindSpellTrap(Copy.Uid)) Equip->EquippedToUid = Source.Uid;
		Engine->Log(FString::Printf(TEXT("%s takes on the powers of %s."), *CardName(Source), *CardName(Copy)), TEXT("effect"));
		RecomputeContinuous();
		return true;
	}
	if (Op == TEXT("place_face_up"))
	{
		TArray<int32> Targets;
		ResolveOperationTargets(Operation, Context, Source, Context.Event, Targets);
		LastMovedCount = 0;
		for (int32 Uid : Targets)
		{
			if (Engine->EmptySpellZone(Side) == INDEX_NONE) break;
			FDuelCard Copy;
			const bool bFromDeck = Engine->GetSide(Side).Deck.ContainsByPredicate([Uid](const FDuelCard& C) { return C.Uid == Uid; });
			if (!Engine->RemoveFromZone(Copy, Uid) || !Engine->PlaceSpellTrap(Side, Copy, true, false)) continue;
			Engine->Log(FString::Printf(TEXT("%s places %s on the field."), *CardName(Source), *CardName(Copy)), TEXT("effect"));
			if (bFromDeck) Engine->ShuffleSide(Engine->SideRef(Side));
			++LastMovedCount;
		}
		RecomputeContinuous();
		return true;
	}
	if (Op == TEXT("offer_cards"))
	{
		// Painful Choice: show cards from the Deck, the opponent leaves one.
		const int32 Count = FMath::Max(2, ReadInt(Operation, TEXT("count"), 5));
		TArray<const FDuelCard*> Deck;
		for (const FDuelCard& Card : Engine->GetSide(Side).Deck) Deck.Add(&Card);
		Deck.Sort([this](const FDuelCard& A, const FDuelCard& B) { return Engine->AiCardValue(A) > Engine->AiCardValue(B); });
		TArray<int32> Uids;
		for (const FDuelCard* Card : Deck) Uids.Add(Card->Uid);
		Engine->ChooseCardsFor(Side, Source, FString::Printf(TEXT("%s: choose %d cards to show."), *CardName(Source), Count),
			Uids, Count, Uids, [this, Side, Source](const TArray<int32>& Shown)
			{
				TArray<int32> Worst = Shown;
				Worst.Sort([this](int32 A, int32 B)
				{
					const FDuelCard* Left = Engine->FindCard(A);
					const FDuelCard* Right = Engine->FindCard(B);
					return Left && Right && Engine->AiCardValue(*Left) < Engine->AiCardValue(*Right);
				});
				Engine->ChooseCardsFor(Other(Side), Source, FString::Printf(TEXT("%s: choose the card %s keeps."),
					*CardName(Source), *Engine->GetSide(Side).Name), Shown, 1, Worst, [this, Side, Source, Shown](const TArray<int32>& Kept)
					{
						for (int32 Uid : Shown)
						{
							FDuelCard Copy;
							if (!Engine->RemoveFromZone(Copy, Uid)) continue;
							if (Kept.Contains(Uid))
							{
								Engine->Log(FString::Printf(TEXT("%s adds %s to the hand."), *CardName(Source), *CardName(Copy)), TEXT("effect"));
								Engine->MoveToHand(Copy);
							}
							else Engine->MoveToGrave(Copy, TEXT("discard"), false);
						}
						Engine->ShuffleSide(Engine->SideRef(Side));
					});
			});
		return true;
	}
	return true;
}

void FDAEffectRuntime::RecomputeContinuous()
{
	if (!Engine || bRecomputing)
	{
		return;
	}
	bRecomputing = true;
	ResetContinuousMarks();
	ContinuousAtkModifiers.Reset();
	ContinuousDefModifiers.Reset();
	AllowedFusionTypes.Reset();
	RedirectBattleDamageUids.Reset();
	PreventBattleDamageSides.Reset();
	BattleDamageZeroUids.Reset();
	ContinuousCannotAttackUids.Reset();
	ContinuousMustAttackUids.Reset();
	ContinuousDirectAttackAllowedUids.Reset();
	ContinuousDirectAttackForbiddenUids.Reset();
	ContinuousPiercingUids.Reset();
	ContinuousExtraAttackUids.Reset();
	ContinuousCannotChangePositionUids.Reset();
	ContinuousPreventDestructionUids.Reset();
	ContinuousPreventBattleDestructionUids.Reset();
	ContinuousBanishInsteadOfGraveUids.Reset();
	ContinuousSpiritReturnUids.Reset();
	MaxAttackersPerSide.Reset();
	ContinuousSummonLocks.Reset();
	ContinuousBattleDamageMultipliers.Reset();
	bTrapActivationLocked = false;
	bTrapEffectNegated = false;
	bSpellActivationLocked = false;
	bMonsterEffectLocked = false;
	ContinuousLevelModifiers.Reset();
	bGraveyardSealed = false;
	bBattlePhaseLocked = false;
	bFlipEffectsNegated = false;
	bSpellEffectsNegated = false;
	// Whether Spells and Traps work has to be known before any of them is read.
	bool bTrapsNegated = false;
	auto NegatesTraps = [](const FDEffectScript& Script)
	{
		return Script.Trigger == EDEffectTrigger::Continuous && Script.Operations.Num() > 0
			&& ReadString(Script.Operations[0], TEXT("op")) == TEXT("lock_activation")
			&& ReadString(Script.Operations[0], TEXT("mode")) == TEXT("trap_activation_and_effects");
	};
	for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
	{
		const FDuelSide& State = Engine->GetSide(Side);
		for (const TArray<FDuelCard>* Zone : { &State.Monsters, &State.Spells })
		{
			for (const FDuelCard& Card : *Zone)
			{
				if (!Card.IsValid() || !Card.bFaceUp || Card.IsSpell()) continue;
				const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(Card.Data.Id);
				bSpellEffectsNegated |= Scripts && Scripts->ContainsByPredicate([](const FDEffectScript& Script)
				{
					return Script.Trigger == EDEffectTrigger::Continuous && Script.Operations.Num() > 0
						&& ReadString(Script.Operations[0], TEXT("op")) == TEXT("lock_activation")
						&& ReadString(Script.Operations[0], TEXT("mode")) == TEXT("spell_effect");
				});
				bTrapsNegated |= Scripts && Scripts->ContainsByPredicate(NegatesTraps);
			}
		}
	}

	ApplyIdentityOverrides(bTrapsNegated);

	// "Its ATK is always the ATK of ...": known once every other bonus has been added.
	struct FMirroredStat { TSharedPtr<FJsonObject> Operation; FDEffectContext Context; };
	TArray<FMirroredStat> Mirrored;
	auto ProcessCard = [this, bTrapsNegated, &NegatesTraps, &Mirrored](const FDuelCard& Card, EDuelOwner Side)
	{
		if (!Card.IsValid() || !Card.bFaceUp || (bSpellEffectsNegated && Card.IsSpell()))
		{
			return;
		}
		const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(Card.Data.Id);
		if (!Scripts || (bTrapsNegated && Card.IsTrap() && !Scripts->ContainsByPredicate(NegatesTraps)))
		{
			return;
		}
		for (const FDEffectScript& Script : *Scripts)
		{
			if (Script.Trigger != EDEffectTrigger::Continuous
				&& Script.Trigger != EDEffectTrigger::EquipContinuous
				&& Script.Trigger != EDEffectTrigger::FieldContinuous)
			{
				continue;
			}
			const FDuelCard* EquippedTarget = nullptr;
			if (Script.Trigger == EDEffectTrigger::EquipContinuous)
			{
				if (Card.EquippedToUid == 0)
				{
					continue;
				}
				EquippedTarget = Engine->FindMonster(Card.EquippedToUid);
				if (!EquippedTarget)
				{
					continue;
				}
			}
			const FDuelCard& Subject = EquippedTarget ? *EquippedTarget : Card;
			FDEffectEvent Event;
			Event.Trigger = Script.Trigger;
			Event.SourceCard = Card;
			Event.EventCard = Subject;
			Event.SourceController = Side;
			Event.EventController = Subject.Controller;
			if (!EvaluateCondition(Script.Condition, Subject, Card, Event, true))
			{
				continue;
			}
			FDEffectContext Context;
			Context.Script = Script;
			Context.SourceCard = Card;
			Context.Event = Event;
			Context.Chooser = Side;
			for (const TSharedPtr<FJsonObject>& Operation : Script.Operations)
			{
				const FString Op = ReadString(Operation, TEXT("op"));
				if (Op == TEXT("modify_atk") || Op == TEXT("modify_def"))
				{
					if (ReadString(Operation, TEXT("of")) == TEXT("$tied")) Mirrored.Add({ Operation, Context });
					else ApplyContinuousStat(Operation, Context, Op == TEXT("modify_atk"));
				}
				else if (Op == TEXT("attack_lock") || Op == TEXT("must_attack"))
				{
					ApplyContinuousRestriction(Operation, Context);
				}
				else if (Op == TEXT("lock_activation") && ReadString(Operation, TEXT("player")) == TEXT("opponent"))
				{
					const FString Mode = ReadString(Operation, TEXT("mode"));
					const uint8 Locked = static_cast<uint8>(Other(Side));
					if (Mode.Contains(TEXT("quick_play"))) QuickPlayLockSides.Add(Locked);
					else if (Mode.Contains(TEXT("spell"))) SpellLockSides.Add(Locked);
					if (Mode.Contains(TEXT("trap"))) TrapLockSides.Add(Locked);
				}
				else if (Op == TEXT("banish_all")) bGraveyardSealed = true;
				else if (Op == TEXT("battle_phase_lock")) bBattlePhaseLocked = true;
				else if (Op == TEXT("grave_banish_lock")) GraveBanishLockSides.Add(static_cast<uint8>(Other(Side)));
				else if (Op == TEXT("share_battle_damage")) ShareDamageUids.Add(Card.Uid);
				else if (Op == TEXT("must_target"))
				{
					TArray<int32> Targets;
					ResolveOperationTargets(Operation, Context, Card, Event, Targets);
					if (Targets.Num() > 0) RequiredTargets.Add(Card.Uid, Targets);
				}
				else if (Op == TEXT("modify_level"))
				{
					TArray<int32> Targets;
					ResolveOperationTargets(Operation, Context, Card, Event, Targets);
					if (Targets.Num() == 0) Targets.Add(Subject.Uid);
					for (int32 Uid : Targets) ContinuousLevelModifiers.FindOrAdd(Uid) += ReadInt(Operation, TEXT("amount"), 0);
				}
				else if (Op == TEXT("draw_lock"))
				{
					DrawLockSides.Add(static_cast<uint8>(Other(Side)));
				}
				else if (Op == TEXT("effect_damage_zero"))
				{
					PreventEffectDamageSides.Add(static_cast<uint8>(Side));
				}
				else if (Op == TEXT("attack_response_lock") || Op == TEXT("summon_response_lock") || Op == TEXT("attack_cost")
					|| Op == TEXT("shield_from_attacks") || Op == TEXT("control_lock") || Op == TEXT("negate_battle_victims")
					|| Op == TEXT("self_destruct"))
				{
					TArray<int32> Targets;
					if (!Operation->HasField(TEXT("target"))) Targets.Add(Subject.Uid);
					else if (!CollectWholeZoneOperationTargets(Operation, Card, Event, Targets))
					{
						ResolveOperationTargets(Operation, Context, Card, Event, Targets);
					}
					for (int32 Uid : Targets)
					{
						if (Op == TEXT("attack_response_lock")) AttackResponseLockUids.Add(Uid);
						else if (Op == TEXT("summon_response_lock")) SummonResponseLockUids.Add(Uid);
						else if (Op == TEXT("shield_from_attacks")) ShieldedFromAttackUids.Add(Uid);
						else if (Op == TEXT("control_lock")) ControlLockUids.Add(Uid);
						else if (Op == TEXT("self_destruct")) SelfDestructUids.Add(Uid);
						else if (Op == TEXT("negate_battle_victims"))
						{
							(ReadString(Operation, TEXT("mode")) == TEXT("flip") ? NegateFlipVictimUids : NegateVictimUids).Add(Uid);
						}
						else if (ReadString(Operation, TEXT("mode")) == TEXT("tribute")) AttackTributeCosts.FindOrAdd(Uid) += FMath::Max(1, ReadInt(Operation, TEXT("count"), 1));
						else AttackLpCosts.FindOrAdd(Uid) += ReadInt(Operation, TEXT("amount"), 0);
					}
				}
				else if (Op == TEXT("lock_activation"))
				{
					const FString Mode = ReadString(Operation, TEXT("mode"));
					if (Mode.Contains(TEXT("spell"))) bSpellActivationLocked = true;
					if (Mode.Contains(TEXT("monster"))) bMonsterEffectLocked = true;
					if (Mode.Contains(TEXT("trap")) || Mode.IsEmpty()) bTrapActivationLocked = true;
					if (Mode.Contains(TEXT("flip"))) bFlipEffectsNegated = true;
					if (Mode.Contains(TEXT("effect")) && !Mode.Contains(TEXT("spell"))) bTrapEffectNegated = true;
				}
				else if (Op == TEXT("allow_fusion"))
				{
					AllowedFusionTypes.Add(ReadString(Operation, TEXT("fusion_type"), TEXT("Fusion Gate")));
				}
				else if (Op == TEXT("redirect_battle_damage"))
				{
					RedirectBattleDamageUids.Add(Card.Uid);
				}
				else if (Op == TEXT("prevent_battle_damage"))
				{
					PreventBattleDamageSides.Add(static_cast<uint8>(Side));
				}
				else if (Op == TEXT("battle_damage_zero"))
				{
					TArray<int32> Targets;
					if (!Operation->HasField(TEXT("target"))) Targets.Add(Subject.Uid);
					else if (!CollectWholeZoneOperationTargets(Operation, Card, Event, Targets))
					{
						ResolveOperationTargets(Operation, Context, Card, Event, Targets);
					}
					for (int32 Uid : Targets) BattleDamageZeroUids.Add(Uid);
				}
				else if (Op == TEXT("attack_directly"))
				{
					TArray<int32> Targets;
					FString TargetString;
					if (Operation->TryGetStringField(TEXT("target"), TargetString) && TargetString == TEXT("$self"))
					{
						Targets.Add(EquippedTarget ? EquippedTarget->Uid : Card.Uid);
					}
					else if (Operation->HasField(TEXT("target")))
					{
						ResolveOperationTargets(Operation, Context, Card, Event, Targets);
					}
					else
					{
						Targets.Add(EquippedTarget ? EquippedTarget->Uid : Card.Uid);
					}
					for (int32 Uid : Targets)
					{
						ContinuousDirectAttackAllowedUids.Add(Uid);
					}
				}
				else if (Op == TEXT("piercing"))
				{
					TArray<int32> Targets;
					if (Operation->HasField(TEXT("target")))
					{
						ResolveOperationTargets(Operation, Context, Card, Event, Targets);
					}
					if (Targets.Num() == 0) Targets.Add(EquippedTarget ? EquippedTarget->Uid : Card.Uid);
					for (int32 Uid : Targets)
					{
						ContinuousPiercingUids.Add(Uid);
					}
				}
				else if (Op == TEXT("extra_attack"))
				{
					TArray<int32> Targets;
					if (Operation->HasField(TEXT("target")))
					{
						ResolveOperationTargets(Operation, Context, Card, Event, Targets);
					}
					if (Targets.Num() == 0) Targets.Add(EquippedTarget ? EquippedTarget->Uid : Card.Uid);
					for (int32 Uid : Targets)
					{
						ContinuousExtraAttackUids.Add(Uid);
					}
				}
				else if (Op == TEXT("destruction_replacement") || Op == TEXT("destroy_replace"))
				{
					TArray<int32> Targets;
					if (Operation->HasField(TEXT("target")))
					{
						ResolveOperationTargets(Operation, Context, Card, Event, Targets);
					}
					if (Targets.Num() == 0) Targets.Add(EquippedTarget ? EquippedTarget->Uid : Card.Uid);
					const FString Mode = ReadString(Operation, TEXT("mode"), TEXT("cannot_be_destroyed"));
					for (int32 Uid : Targets)
					{
						RegisterDestructionReplacement(Uid, Mode, true);
					}
				}
				else if (Op == TEXT("battle_position_lock"))
				{
					TArray<int32> Targets;
					if (Operation->HasField(TEXT("target")))
					{
						ResolveOperationTargets(Operation, Context, Card, Event, Targets);
					}
					if (Targets.Num() == 0) Targets.Add(EquippedTarget ? EquippedTarget->Uid : Card.Uid);
					const FString Mode = ReadString(Operation, TEXT("mode"), TEXT("cannot_change"));
					for (int32 Uid : Targets)
					{
						if (Mode.Contains(TEXT("end")) || Mode.Contains(TEXT("battle")))
						{
							EndBattleDefenseUids.Add(Uid);
						}
						else
						{
							ContinuousCannotChangePositionUids.Add(Uid);
						}
					}
				}
				else if (Op == TEXT("spirit_return"))
				{
					TArray<int32> Targets;
					if (Operation->HasField(TEXT("target")))
					{
						ResolveOperationTargets(Operation, Context, Card, Event, Targets);
					}
					if (Targets.Num() == 0) Targets.Add(EquippedTarget ? EquippedTarget->Uid : Card.Uid);
					for (int32 Uid : Targets)
					{
						ContinuousSpiritReturnUids.Add(Uid);
					}
				}
				else if (Op == TEXT("summon_lock"))
				{
					const FString Player = ReadString(Operation, TEXT("player"), TEXT("both"));
					const FString Mode = ReadString(Operation, TEXT("mode"), TEXT("both"));
					auto Lock = [this, &Mode](EDuelOwner LockSide) { ContinuousSummonLocks.Add(LockSide, Mode); };
					if (Player == TEXT("both")) { Lock(EDuelOwner::Player); Lock(EDuelOwner::Opponent); }
					else if (Player == TEXT("opponent")) Lock(Other(Side));
					else Lock(Side);
				}
				else if (Op == TEXT("battle_damage_modifier"))
				{
					TArray<int32> Targets;
					if (Operation->HasField(TEXT("target")))
					{
						ResolveOperationTargets(Operation, Context, Card, Event, Targets);
					}
					if (Targets.Num() == 0) Targets.Add(EquippedTarget ? EquippedTarget->Uid : Card.Uid);
					const FString Mode = ReadString(Operation, TEXT("mode"), TEXT("zero"));
					const float Value = Mode == TEXT("half") ? 0.5f : (Mode == TEXT("double") ? 2.f : 0.f);
					for (int32 Uid : Targets)
					{
						ContinuousBattleDamageMultipliers.Add(Uid, Value);
					}
				}
				else RegisterContinuousRule(Op, Operation, Context, Subject);
			}
		}
	};

	for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
	{
		const FDuelSide& State = Engine->GetSide(Side);
		for (const FDuelCard& Card : State.Monsters) ProcessCard(Card, Side);
		for (const FDuelCard& Card : State.Spells) ProcessCard(Card, Side);
		ProcessCard(State.Field, Side);
	}
	for (const FMirroredStat& Stat : Mirrored)
	{
		ApplyContinuousStat(Stat.Operation, Stat.Context, ReadString(Stat.Operation, TEXT("op")) == TEXT("modify_atk"));
	}
	bRecomputing = false;
}

int32 FDAEffectRuntime::GetAtkModifier(int32 Uid) const
{
	int32 Value = 0;
	if (const int32* Found = ContinuousAtkModifiers.Find(Uid))
	{
		Value += *Found;
	}
	for (const FDEffectModifier& Modifier : LingeringModifiers)
	{
		if (Modifier.Uid == Uid
			&& (Modifier.ExpiryTurn < 0 || !Engine || Engine->TurnNumber <= Modifier.ExpiryTurn))
		{
			Value += Modifier.Atk;
		}
	}
	return Value;
}

int32 FDAEffectRuntime::GetDefModifier(int32 Uid) const
{
	int32 Value = 0;
	if (const int32* Found = ContinuousDefModifiers.Find(Uid))
	{
		Value += *Found;
	}
	for (const FDEffectModifier& Modifier : LingeringModifiers)
	{
		if (Modifier.Uid == Uid
			&& (Modifier.ExpiryTurn < 0 || !Engine || Engine->TurnNumber <= Modifier.ExpiryTurn))
		{
			Value += Modifier.Def;
		}
	}
	return Value;
}

int32 FDAEffectRuntime::GetSpellSpeedOverride(int32 CardId) const
{
	const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(CardId);
	if (!Scripts)
	{
		return 0;
	}
	int32 Speed = 0;
	for (const FDEffectScript& Script : *Scripts)
	{
		Speed = FMath::Max(Speed, Script.SpellSpeed);
	}
	return Speed > 1 ? Speed : 0;
}

bool FDAEffectRuntime::IsCardActivationLocked(const FDuelCard& Card) const
{
	const uint8 Side = static_cast<uint8>(Card.Controller);
	if (LockedCardNames.Contains(Card.Data.Name)) return true;
	if (Card.IsTrap() && (bTrapActivationLocked || bTrapEffectNegated || TrapLockSides.Contains(Side)))
	{
		return true;
	}
	if (Card.IsSpell() && (bSpellActivationLocked || SpellLockSides.Contains(Side)
		|| (Card.Data.Subtype == TEXT("Quick-Play") && QuickPlayLockSides.Contains(Side))))
	{
		return true;
	}
	return false;
}

bool FDAEffectRuntime::CanCardAttack(const FDuelCard& Attacker) const
{
	if (!Attacker.IsValid())
	{
		return false;
	}
	if (CannotAttackUids.Contains(Attacker.Uid) || CannotAttackUidsThisTurn.Contains(Attacker.Uid)
		|| ContinuousCannotAttackUids.Contains(Attacker.Uid))
	{
		return false;
	}
	if (CannotAttackSidesThisTurn.Contains(static_cast<uint8>(Attacker.Controller)))
	{
		return false;
	}
	const int32* LockedUntil = AttackLockUntilTurn.Find(Attacker.Uid);
	if (LockedUntil && Engine->TurnNumber <= *LockedUntil)
	{
		return false;
	}
	if (const int32 Lp = GetAttackLpCost(Attacker.Uid))
	{
		if (Engine->GetSide(Attacker.Controller).LP <= Lp) return false;
	}
	if (GetAttackTributeCost(Attacker.Uid) > Engine->CountMonsters(Attacker.Controller) - 1)
	{
		return false;
	}
	const int32 MaxAttackers = GetMaxAttackers(Attacker.Controller);
	if (MaxAttackers > 0)
	{
		int32 Used = 0;
		for (const FDuelCard& Monster : Engine->GetSide(Attacker.Controller).Monsters)
		{
			if (Monster.IsValid() && (Monster.bHasAttacked || Monster.Uid == Attacker.Uid && Monster.AttacksUsed > 0))
			{
				++Used;
			}
		}
		if (Used >= MaxAttackers && Attacker.AttacksUsed == 0)
		{
			return false;
		}
	}
	return true;
}

bool FDAEffectRuntime::CanDeclareAttack(const FDuelCard& Attacker, bool bDirect) const
{
	if (!CanCardAttack(Attacker))
	{
		return false;
	}
	if (bDirect)
	{
		if (CannotAttackDirectlySidesThisTurn.Contains(static_cast<uint8>(Attacker.Controller))
			|| DirectAttackForbiddenUids.Contains(Attacker.Uid)
			|| ContinuousDirectAttackForbiddenUids.Contains(Attacker.Uid))
		{
			return false;
		}
	}
	return true;
}

bool FDAEffectRuntime::CanAttackDirectly(const FDuelCard& Attacker) const
{
	return DirectAttackAllowedUids.Contains(Attacker.Uid)
		|| ContinuousDirectAttackAllowedUids.Contains(Attacker.Uid);
}

bool FDAEffectRuntime::CanTarget(const FDuelCard& Attacker, const FDuelCard& Target) const
{
	const TArray<int32>* Required = RequiredTargets.Find(Attacker.Uid);
	if (!Required || Required->Contains(Target.Uid)) return true;
	// A required monster that cannot be attacked binds nobody.
	return !Required->ContainsByPredicate([this](int32 Uid)
	{
		const FDuelCard* Monster = Engine ? Engine->FindMonster(Uid) : nullptr;
		return Monster && CanBeAttacked(*Monster);
	});
}

bool FDAEffectRuntime::MustAttack(const FDuelCard& Attacker) const
{
	return MustAttackUids.Contains(Attacker.Uid) || ContinuousMustAttackUids.Contains(Attacker.Uid);
}

bool FDAEffectRuntime::IsPositionChangeLocked(const FDuelCard& Card) const
{
	const int32* LockedUntil = PositionLockUntilTurn.Find(Card.Uid);
	return CannotChangePositionUids.Contains(Card.Uid) || ContinuousCannotChangePositionUids.Contains(Card.Uid)
		|| (LockedUntil && Engine && Engine->TurnNumber <= *LockedUntil);
}

int32 FDAEffectRuntime::GetMaxAttackers(EDuelOwner Side) const
{
	int32 Max = 0;
	if (const int32* Found = MaxAttackersPerSide.Find(static_cast<uint8>(Side)))
	{
		Max = FMath::Max(Max, *Found);
	}
	if (const int32* Found = MaxAttackersThisTurn.Find(static_cast<uint8>(Side)))
	{
		Max = Max > 0 ? FMath::Min(Max, *Found) : *Found;
	}
	return Max;
}

bool FDAEffectRuntime::ConsumeAttackNegated()
{
	const bool bWasNegated = bAttackNegated;
	bAttackNegated = false;
	return bWasNegated;
}

bool FDAEffectRuntime::ShouldPreventDestruction(const FDuelCard& Card, bool bByBattle, const FString& Reason) const
{
	if (PreventDestructionUids.Contains(Card.Uid) || ContinuousPreventDestructionUids.Contains(Card.Uid))
	{
		return true;
	}
	if (!bByBattle && SpellTrapProofUids.Contains(Card.Uid) && Engine && Engine->IsSpellTrapReason(Reason))
	{
		return true;
	}
	if (bByBattle && (PreventBattleDestructionUids.Contains(Card.Uid)
		|| ContinuousPreventBattleDestructionUids.Contains(Card.Uid) || DamageStepProtectedUids.Contains(Card.Uid)))
	{
		return true;
	}
	return bByBattle && BattleOncePerTurnUids.Contains(Card.Uid) && !UsedBattleProtectionUids.Contains(Card.Uid);
}

void FDAEffectRuntime::ConsumeBattleProtection(int32 Uid)
{
	if (BattleOncePerTurnUids.Contains(Uid))
	{
		UsedBattleProtectionUids.Add(Uid);
	}
}

bool FDAEffectRuntime::ShouldBanishInsteadOfGrave(const FDuelCard& Card) const
{
	return BanishInsteadOfGraveUids.Contains(Card.Uid)
		|| ContinuousBanishInsteadOfGraveUids.Contains(Card.Uid)
		|| (bGraveyardSealed && !Card.bToken);
}

bool FDAEffectRuntime::IsSummonLocked(EDuelOwner Side, bool bSpecial) const
{
	const uint8 Key = static_cast<uint8>(Side);
	if (Engine && Engine->GetSide(Side).SummonLockTurn == Engine->TurnNumber) return true;
	return bSpecial
		? (SummonLocks.Special.Contains(Key) || ContinuousSummonLocks.Special.Contains(Key))
		: (SummonLocks.Normal.Contains(Key) || ContinuousSummonLocks.Normal.Contains(Key));
}

bool FDAEffectRuntime::IsMonsterSetLocked(EDuelOwner Side) const
{
	const uint8 Key = static_cast<uint8>(Side);
	return (Engine && Engine->GetSide(Side).SummonLockTurn == Engine->TurnNumber)
		|| SummonLocks.Set.Contains(Key) || ContinuousSummonLocks.Set.Contains(Key);
}

bool FDAEffectRuntime::IsFlipSummonLocked(EDuelOwner Side) const
{
	const uint8 Key = static_cast<uint8>(Side);
	return SummonLocks.Flip.Contains(Key) || ContinuousSummonLocks.Flip.Contains(Key);
}

void FDAEffectRuntime::FSummonLocks::Add(EDuelOwner Side, const FString& Mode)
{
	const uint8 Key = static_cast<uint8>(Side);
	if (Mode == TEXT("normal_only"))
	{
		// "You cannot Normal Summon or Set."
		Normal.Add(Key);
		Set.Add(Key);
		return;
	}
	if (Mode == TEXT("normal") || Mode == TEXT("both"))
	{
		// "You cannot Summon (including Flip Summon)": Setting stays possible.
		Normal.Add(Key);
		Flip.Add(Key);
	}
	if (Mode != TEXT("normal")) Special.Add(Key);
}

bool FDAEffectRuntime::ShouldStayOnFieldAfterActivation(const FDuelCard& Card) const
{
	if (!Card.IsSpell() && !Card.IsTrap())
	{
		return false;
	}
	// Printed card category is the primary rule.  A05's data scripts then
	// refine it for cards whose subtype metadata is generic.
	const FString& Subtype = Card.Data.Subtype;
	if (Subtype == TEXT("Equip") || Subtype == TEXT("Field") || Subtype == TEXT("Continuous"))
	{
		return true;
	}

	const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(Card.Data.Id);
	if (!Scripts)
	{
		return false;
	}
	for (const FDEffectScript& Script : *Scripts)
	{
		if (Script.Trigger == EDEffectTrigger::EquipContinuous
			|| Script.Trigger == EDEffectTrigger::FieldContinuous)
		{
			return true;
		}
		if (Script.Trigger == EDEffectTrigger::Continuous
			&& (Script.Duration == TEXT("while_face_up") || Script.Duration == TEXT("permanent")))
		{
			return true;
		}
		if (Script.Trigger == EDEffectTrigger::OnActivate
			&& (Script.Duration == TEXT("while_face_up") || Script.Duration == TEXT("permanent")))
		{
			return true;
		}
	}
	return false;
}

bool FDAEffectRuntime::HasEquipStatScript(int32 CardId) const
{
	return HasContinuousStatScript(CardId, EDEffectTrigger::EquipContinuous);
}

bool FDAEffectRuntime::HasFieldStatScript(int32 CardId) const
{
	return HasContinuousStatScript(CardId, EDEffectTrigger::FieldContinuous);
}

bool FDAEffectRuntime::HasContinuousStatScript(int32 CardId, EDEffectTrigger Trigger) const
{
	const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(CardId);
	if (!Scripts)
	{
		return false;
	}
	for (const FDEffectScript& Script : *Scripts)
	{
		if (Script.Trigger != Trigger)
		{
			continue;
		}
		for (const TSharedPtr<FJsonObject>& Operation : Script.Operations)
		{
			const FString Op = ReadString(Operation, TEXT("op"));
			if (Op == TEXT("modify_atk") || Op == TEXT("modify_def"))
			{
				return true;
			}
		}
	}
	return false;
}

bool FDAEffectRuntime::HasLegalEquipTarget(const FDuelCard& Card) const
{
	if (!Engine)
	{
		return false;
	}
	const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(Card.Data.Id);
	if (!Scripts)
	{
		return false;
	}

	FDEffectEvent Event;
	Event.Trigger = EDEffectTrigger::OnActivate;
	Event.SourceCard = Card;
	Event.EventCard = Card;
	Event.SourceController = Card.Controller;
	Event.EventController = Card.Controller;

	for (const FDEffectScript& Script : *Scripts)
	{
		if (Script.Trigger != EDEffectTrigger::OnActivate || !ScriptHasOperation(Script, TEXT("equip")))
		{
			continue;
		}
		TArray<int32> Resolved;
		TArray<int32> Candidates;
		bool bNeedsPrompt = false;
		EDuelOwner Chooser = Card.Controller;
		int32 Min = 0;
		int32 Max = 0;
		FString Prompt;
		if (ResolveScriptTarget(Script, Card, Event, Resolved, Candidates, bNeedsPrompt, Chooser, Min, Max, Prompt)
			&& (Resolved.Num() > 0 || Candidates.Num() > 0))
		{
			return true;
		}
	}
	return false;
}

namespace
{
	/** Event triggers a Set Trap can answer through a player response window. */
	bool IsDeferrableTrapTrigger(EDEffectTrigger Trigger)
	{
		return Trigger == EDEffectTrigger::OnSummon
			|| Trigger == EDEffectTrigger::OnNormalSummon
			|| Trigger == EDEffectTrigger::OnSpecialSummon
			|| Trigger == EDEffectTrigger::OnFlipSummon
			|| Trigger == EDEffectTrigger::OnAttackDeclared
			|| Trigger == EDEffectTrigger::OnAttackTarget
			|| Trigger == EDEffectTrigger::OnDamageTaken
			|| Trigger == EDEffectTrigger::OnStandby
			|| Trigger == EDEffectTrigger::OnSet
			|| Trigger == EDEffectTrigger::OnDestroy
			|| Trigger == EDEffectTrigger::OnSentToGraveyard
			|| Trigger == EDEffectTrigger::OnPositionChange;
	}
}

bool FDAEffectRuntime::CanActivateScriptNow(const FDuelCard& Card, bool bNoScript) const
{
	if (!Engine)
	{
		return false;
	}
	const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(Card.Data.Id);
	if (!Scripts)
	{
		return bNoScript;
	}

	FDEffectEvent Event;
	Event.Trigger = EDEffectTrigger::OnActivate;
	Event.SourceCard = Card;
	Event.EventCard = Card;
	Event.SourceController = Card.Controller;
	Event.EventController = Card.Controller;

	bool bHasActivateScript = false;
	for (const FDEffectScript& Script : *Scripts)
	{
		if (Script.Trigger != EDEffectTrigger::OnActivate)
		{
			continue;
		}
		bHasActivateScript = true;
		if (CanStartScript(Script, Card, Event))
		{
			return true;
		}
	}
	return bHasActivateScript ? false : bNoScript;
}

bool FDAEffectRuntime::HasEventTrapTrigger(int32 CardId) const
{
	const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(CardId);
	if (!Scripts)
	{
		return false;
	}
	for (const FDEffectScript& Script : *Scripts)
	{
		if (IsDeferrableTrapTrigger(Script.Trigger))
		{
			return true;
		}
	}
	return false;
}

bool FDAEffectRuntime::ShouldDeferPlayerTrap(const FDEffectScript& Script, const FDuelCard& SourceCard) const
{
	if (bForceDeferredStart || !Engine || !Engine->UsesPlayerResponseWindows())
	{
		return false;
	}
	if (!IsDeferrableTrapTrigger(Script.Trigger))
	{
		return false;
	}
	const FDuelCard* Live = Engine->FindSpellTrap(SourceCard.Uid);
	return Live && Live->IsTrap() && !Live->bFaceUp && Live->Controller == EDuelOwner::Player;
}

int32 FDAEffectRuntime::GetDeferredResponseCardUid(int32 Index) const
{
	return DeferredResponses.IsValidIndex(Index) ? DeferredResponses[Index].SourceCard.Uid : 0;
}

bool FDAEffectRuntime::IsDeferredResponseLegal(int32 Index) const
{
	if (!Engine || Engine->bWinnerSet || !DeferredResponses.IsValidIndex(Index))
	{
		return false;
	}
	const FDeferredResponse& Response = DeferredResponses[Index];
	const FDuelCard* Live = Engine->FindSpellTrap(Response.SourceCard.Uid);
	if (!Live || Live->bFaceUp || IsCardActivationLocked(*Live) || IsOncePerTurnBlocked(Response.Script, *Live))
	{
		return false;
	}
	if (!IsSourceAvailable(Response.Script, *Live, Response.Event))
	{
		return false;
	}
	// The summoned / attacking monster the Trap answers must still be there.
	const bool bAnswersDeparture = Response.Event.Trigger == EDEffectTrigger::OnDestroy
		|| Response.Event.Trigger == EDEffectTrigger::OnSentToGraveyard;
	if (!bAnswersDeparture && Response.Event.EventCard.Uid > 0 && !Engine->FindMonster(Response.Event.EventCard.Uid))
	{
		return false;
	}
	const FDuelCard ConditionSubject = Response.Event.EventCard.Uid > 0 ? Response.Event.EventCard : *Live;
	if (!EvaluateCondition(Response.Script.Condition, ConditionSubject, *Live, Response.Event))
	{
		return false;
	}
	if (Response.Script.Target.IsValid())
	{
		TArray<int32> Resolved;
		TArray<int32> Candidates;
		bool bNeedsPrompt = false;
		EDuelOwner Chooser = Live->Controller;
		int32 Min = 0;
		int32 Max = 0;
		FString Prompt;
		if (!ResolveScriptTarget(Response.Script, *Live, Response.Event, Resolved, Candidates, bNeedsPrompt,
			Chooser, Min, Max, Prompt))
		{
			return false;
		}
		if (Min > 0 && Resolved.Num() == 0 && Candidates.Num() == 0)
		{
			return false;
		}
	}
	return true;
}

bool FDAEffectRuntime::RunDeferredResponse(int32 Index)
{
	if (!Engine || !DeferredResponses.IsValidIndex(Index))
	{
		return false;
	}
	const FDeferredResponse Response = DeferredResponses[Index];
	// Every deferred response belongs to the window that is being answered;
	// the others were declined by choosing this one.
	DeferredResponses.Reset();
	const FDuelCard* Live = Engine->FindSpellTrap(Response.SourceCard.Uid);
	if (!Live || Live->bFaceUp)
	{
		return false;
	}
	const FDuelCard Source = *Live;
	const bool bPreviousForce = bForceDeferredStart;
	bForceDeferredStart = true;
	const bool bStarted = TryStartScript(Response.Script, Source, Response.Event);
	bForceDeferredStart = bPreviousForce;
	return bStarted;
}

bool FDAEffectRuntime::HasScriptTrigger(int32 CardId, EDEffectTrigger Trigger) const
{
	const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(CardId);
	if (!Scripts)
	{
		return false;
	}
	for (const FDEffectScript& Script : *Scripts)
	{
		if (Script.Trigger == Trigger)
		{
			return true;
		}
	}
	return false;
}

float FDAEffectRuntime::GetBattleDamageMultiplier(int32 CardUid) const
{
	if (const float* Found = BattleDamageMultipliers.Find(CardUid))
	{
		return *Found;
	}
	if (const float* Found = ContinuousBattleDamageMultipliers.Find(CardUid))
	{
		return *Found;
	}
	return 1.f;
}

bool FDAEffectRuntime::ShouldRedirectBattleDamage(int32 CardUid, EDuelOwner DamageReceiver, EDuelOwner& OutReceiver) const
{
	if (!Engine || !RedirectBattleDamageUids.Contains(CardUid))
	{
		return false;
	}
	const FDuelCard* Card = Engine->FindCard(CardUid);
	if (!Card || Card->Controller != DamageReceiver)
	{
		return false;
	}
	OutReceiver = Other(DamageReceiver);
	return true;
}

int32 FDAEffectRuntime::GetCounterCount(int32 Uid, const FString& Counter) const
{
	const TMap<FString, int32>* Map = Counters.Find(Uid);
	if (!Map)
	{
		return 0;
	}
	const int32* Found = Map->Find(Counter);
	return Found ? *Found : 0;
}

bool FDAEffectRuntime::AddCounter(int32 Uid, const FString& Counter, int32 Amount, int32 Max)
{
	if (Uid <= 0 || Amount <= 0)
	{
		return false;
	}
	TMap<FString, int32>& Map = Counters.FindOrAdd(Uid);
	int32& Value = Map.FindOrAdd(Counter);
	if (Value >= Max)
	{
		return false;
	}
	Value = FMath::Min(Value + Amount, Max);
	if (FDuelCard* Card = Engine ? Engine->FindCard(Uid) : nullptr)
	{
		int32 Total = 0;
		for (const TPair<FString, int32>& Pair : Map)
		{
			Total += Pair.Value;
		}
		Card->Counters = Total;
	}
	return true;
}

int32 FDAEffectRuntime::CountSideCounters(EDuelOwner Side, const FString& Counter) const
{
	int32 Total = 0;
	for (const FDuelCard& Card : CollectCardsInZone(TEXT("self_field_cards"), Side))
	{
		if (Card.bFaceUp) Total += GetCounterCount(Card.Uid, Counter);
	}
	return Total;
}

bool FDAEffectRuntime::SpendSideCounters(EDuelOwner Side, const FString& Counter, int32 Amount)
{
	if (CountSideCounters(Side, Counter) < Amount) return false;
	for (const FDuelCard& Card : CollectCardsInZone(TEXT("self_field_cards"), Side))
	{
		const int32 Taken = Card.bFaceUp ? FMath::Min(Amount, GetCounterCount(Card.Uid, Counter)) : 0;
		if (Taken > 0 && RemoveCounter(Card.Uid, Counter, Taken)) Amount -= Taken;
	}
	return true;
}

bool FDAEffectRuntime::RemoveCounter(int32 Uid, const FString& Counter, int32 Amount)
{
	if (Uid <= 0 || Amount <= 0)
	{
		return false;
	}
	TMap<FString, int32>* Map = Counters.Find(Uid);
	if (!Map)
	{
		return false;
	}
	int32* Value = Map->Find(Counter);
	if (!Value || *Value < Amount)
	{
		return false;
	}
	*Value -= Amount;
	if (*Value <= 0)
	{
		Map->Remove(Counter);
	}
	if (FDuelCard* Card = Engine ? Engine->FindCard(Uid) : nullptr)
	{
		int32 Total = 0;
		for (const TPair<FString, int32>& Pair : *Map)
		{
			Total += Pair.Value;
		}
		Card->Counters = Total;
	}
	return true;
}

void FDAEffectRuntime::ClearCardState(int32 Uid)
{
	if (const TMap<FString, int32>* Held = Counters.Find(Uid)) DepartedCounters.Add(Uid, *Held);
	Counters.Remove(Uid);
	ContinuousAtkModifiers.Remove(Uid);
	ContinuousDefModifiers.Remove(Uid);
	RedirectBattleDamageUids.Remove(Uid);
	BattleDamageZeroUids.Remove(Uid);
	CannotAttackUids.Remove(Uid);
	CannotAttackUidsThisTurn.Remove(Uid);
	MustAttackUids.Remove(Uid);
	DirectAttackAllowedUids.Remove(Uid);
	DirectAttackForbiddenUids.Remove(Uid);
	PiercingUids.Remove(Uid);
	ExtraAttackUids.Remove(Uid);
	CannotChangePositionUids.Remove(Uid);
	EndBattleDefenseUids.Remove(Uid);
	PreventDestructionUids.Remove(Uid);
	PreventBattleDestructionUids.Remove(Uid);
	BanishInsteadOfGraveUids.Remove(Uid);
	SpiritReturnUids.Remove(Uid);
	ContinuousCannotAttackUids.Remove(Uid);
	ContinuousMustAttackUids.Remove(Uid);
	ContinuousDirectAttackAllowedUids.Remove(Uid);
	ContinuousDirectAttackForbiddenUids.Remove(Uid);
	ContinuousPiercingUids.Remove(Uid);
	ContinuousExtraAttackUids.Remove(Uid);
	ContinuousCannotChangePositionUids.Remove(Uid);
	ContinuousPreventDestructionUids.Remove(Uid);
	ContinuousPreventBattleDestructionUids.Remove(Uid);
	ContinuousBanishInsteadOfGraveUids.Remove(Uid);
	ContinuousSpiritReturnUids.Remove(Uid);
	BattleDamageMultipliers.Remove(Uid);
	ContinuousBattleDamageMultipliers.Remove(Uid);
	ControlReturnUids.Remove(Uid);
	EndPhaseDepartures.Remove(Uid);
	DeclaredValues.Remove(Uid);
	DamageStepProtectedUids.Remove(Uid);
	UsedBattleProtectionUids.Remove(Uid);
	EndPhaseDestroyUids.Remove(Uid);
	AttackLockUntilTurn.Remove(Uid);
	PositionLockUntilTurn.Remove(Uid);
	BattleKills.Remove(Uid);
	DelayedDestroys.Remove(Uid);
	for (int32 I = LingeringModifiers.Num() - 1; I >= 0; --I)
	{
		if (LingeringModifiers[I].Uid == Uid)
		{
			LingeringModifiers.RemoveAt(I);
		}
	}
}

void FDAEffectRuntime::ResetTurnRestrictions()
{
	CannotAttackSidesThisTurn.Reset();
	CannotAttackDirectlySidesThisTurn.Reset();
	CannotAttackUidsThisTurn.Reset();
	MaxAttackersThisTurn.Reset();
	SummonLocks.Reset();
	DoomBattlerUids.Reset();
	BattleKills.Reset();
}

void FDAEffectRuntime::ExpireLingering(EDuelOwner EndingSide, bool bBattlePhaseOnly)
{
	for (int32 I = LingeringModifiers.Num() - 1; I >= 0; --I)
	{
		const FDEffectModifier& Modifier = LingeringModifiers[I];
		if (bBattlePhaseOnly)
		{
			if (Modifier.Duration == TEXT("until_end_of_battle_phase"))
			{
				LingeringModifiers.RemoveAt(I);
			}
			continue;
		}
		if (Modifier.Duration == TEXT("until_end_of_battle_phase"))
		{
			continue;
		}
		if (Modifier.ExpiryTurn >= 0 && Engine && Engine->TurnNumber > Modifier.ExpiryTurn)
		{
			LingeringModifiers.RemoveAt(I);
		}
	}
	(void)EndingSide;
}

bool FDAEffectRuntime::HasInherentSummon(const FDuelCard& Card) const
{
	const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(Card.Data.Id);
	if (!Scripts)
	{
		return false;
	}
	for (const FDEffectScript& Script : *Scripts)
	{
		if (Script.Trigger == EDEffectTrigger::InherentSummon)
		{
			return true;
		}
	}
	return false;
}

bool FDAEffectRuntime::ActivateInherentSummon(int32 CardUid, FString& OutError)
{
	if (!Engine)
	{
		OutError = TEXT("effect runtime has no engine");
		return false;
	}
	FDuelCard* Card = Engine->FindCard(CardUid);
	if (!Card || !Card->IsMonster())
	{
		OutError = TEXT("inherent summon source is not a monster");
		return false;
	}
	if (Engine->EmptyMonsterZone(Card->Controller) == INDEX_NONE)
	{
		OutError = TEXT("there is no empty Monster Zone for the inherent summon");
		return false;
	}
	const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(Card->Data.Id);
	if (!Scripts)
	{
		OutError = TEXT("inherent summon source has no script");
		return false;
	}
	for (const FDEffectScript& Script : *Scripts)
	{
		if (Script.Trigger != EDEffectTrigger::InherentSummon)
		{
			continue;
		}
		FDEffectEvent Event;
		Event.Trigger = EDEffectTrigger::InherentSummon;
		Event.SourceCard = *Card;
		Event.EventCard = *Card;
		Event.SourceController = Card->Controller;
		Event.EventController = Card->Controller;
		if (TryStartScript(Script, *Card, Event))
		{
			Engine->CheckWinner();
			return true;
		}
	}
	OutError = FString::Printf(TEXT("%s cannot be inherently Special Summoned right now."), *CardName(*Card));
	return false;
}

bool FDAEffectRuntime::HasManualEffect(const FDuelCard& Card) const
{
	const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(Card.Data.Id);
	if (!Scripts)
	{
		return false;
	}
	for (const FDEffectScript& Script : *Scripts)
	{
		if (Script.Trigger == EDEffectTrigger::Manual)
		{
			return true;
		}
	}
	return false;
}

TArray<int32> FDAEffectRuntime::GetAvailableManualScripts(const FDuelCard& Card) const
{
	TArray<int32> Available;
	const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(Card.Data.Id);
	const FDEffectEvent Event = MakeOwnEvent(Card, EDEffectTrigger::Manual);
	for (int32 I = 0; Scripts && I < Scripts->Num(); ++I)
	{
		const FDEffectScript& Script = (*Scripts)[I];
		if (Script.Trigger == EDEffectTrigger::Manual && IsSourceAvailable(Script, Card, Event)
			&& CanStartScript(Script, Card, Event))
		{
			Available.Add(I);
		}
	}
	return Available;
}

FString FDAEffectRuntime::GetScriptLabel(int32 CardId, int32 ScriptIndex) const
{
	const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(CardId);
	if (!Scripts || !Scripts->IsValidIndex(ScriptIndex)) return FString();
	const FDEffectScript& Script = (*Scripts)[ScriptIndex];
	return Script.SourceText.IsEmpty() ? FString::Printf(TEXT("Activate %s"), *Script.Id) : Script.SourceText;
}

TArray<FDuelActionInfo> FDAEffectRuntime::GetManualActions(const FDuelCard& Card) const
{
	// One button; when several effects qualify the engine asks which one.
	const TArray<int32> Available = GetAvailableManualScripts(Card);
	if (Available.Num() == 0)
	{
		return TArray<FDuelActionInfo>();
	}
	// The full card text is shown above the button; only a short label fits on it.
	const FString Label = GetScriptLabel(Card.Data.Id, Available[0]);
	return { { EDuelAction::ActivateEffect, Available.Num() > 1 ? FString(TEXT("Activate effect..."))
		: (Label.Len() <= 44 ? Label : FString(TEXT("Activate effect"))), 0 } };
}

bool FDAEffectRuntime::ActivateManualScript(int32 CardUid, int32 ScriptIndex, FString& OutError)
{
	if (!Engine)
	{
		OutError = TEXT("effect runtime has no engine");
		return false;
	}
	const FDuelCard* Found = Engine->FindCard(CardUid);
	if (!Found)
	{
		OutError = TEXT("manual effect source is gone");
		return false;
	}
	// The script may move the card while it is still being read here.
	const FDuelCard Source = *Found;
	const FDuelCard* Card = &Source;
	const TArray<FDEffectScript>* Scripts = ScriptsByCard->Find(Card->Data.Id);
	if (!Scripts || !Scripts->IsValidIndex(ScriptIndex))
	{
		OutError = TEXT("manual effect script index is invalid");
		return false;
	}
	const FDEffectScript& Script = (*Scripts)[ScriptIndex];
	if (Script.Trigger != EDEffectTrigger::Manual)
	{
		OutError = TEXT("script is not a manual effect");
		return false;
	}
	FDEffectEvent Event;
	Event.Trigger = EDEffectTrigger::Manual;
	Event.SourceCard = *Card;
	Event.EventCard = *Card;
	Event.SourceController = Card->Controller;
	Event.EventController = Card->Controller;
	if (Card->IsMonster() && !Engine->IsActivationLegal(*Card, Engine->GetCurrentTimingWindow()))
	{
		OutError = TEXT("manual effect is outside its activation window");
		return false;
	}
	if (TryStartScript(Script, *Card, Event))
	{
		return true;
	}
	OutError = FString::Printf(TEXT("%s cannot be activated right now."), *CardName(*Card));
	return false;
}
