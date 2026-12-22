// Duel Academy Island - opponent roster/deck/AI loader.

#include "DAOpponentSubsystem.h"

#include "DACardRecords.h"
#include "DuelAcademyIsland.h"
#include "Dom/JsonObject.h"
#include "Dom/JsonValue.h"
#include "Engine/GameInstance.h"
#include "HAL/FileManager.h"
#include "Subsystems/SubsystemCollection.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

namespace
{
	FString OppReadString(const TSharedPtr<FJsonObject>& Object, const TCHAR* Field)
	{
		FString Value;
		if (Object.IsValid())
		{
			Object->TryGetStringField(Field, Value);
		}
		return Value;
	}

	int32 OppReadInt(const TSharedPtr<FJsonObject>& Object, const TCHAR* Field, int32 Default = 0)
	{
		int32 Value = Default;
		if (Object.IsValid())
		{
			Object->TryGetNumberField(Field, Value);
		}
		return Value;
	}

	bool OppReadBool(const TSharedPtr<FJsonObject>& Object, const TCHAR* Field, bool bDefault = false)
	{
		bool bValue = bDefault;
		if (Object.IsValid())
		{
			Object->TryGetBoolField(Field, bValue);
		}
		return bValue;
	}

	void OppReadStringArray(const TSharedPtr<FJsonObject>& Object, const TCHAR* Field, TArray<FString>& Out)
	{
		const TArray<TSharedPtr<FJsonValue>>* Values = nullptr;
		if (Object.IsValid() && Object->TryGetArrayField(Field, Values))
		{
			for (const TSharedPtr<FJsonValue>& Value : *Values)
			{
				if (Value.IsValid())
				{
					Out.Add(Value->AsString());
				}
			}
		}
	}

	void ReadIntArray(const TSharedPtr<FJsonObject>& Object, const TCHAR* Field, TArray<int32>& Out)
	{
		const TArray<TSharedPtr<FJsonValue>>* Values = nullptr;
		if (Object.IsValid() && Object->TryGetArrayField(Field, Values))
		{
			for (const TSharedPtr<FJsonValue>& Value : *Values)
			{
				if (!Value.IsValid() || Value->Type != EJson::Number)
				{
					continue;
				}
				const double Number = Value->AsNumber();
				if (!FMath::IsFinite(Number))
				{
					continue;
				}
				Out.Add(static_cast<int32>(FMath::Clamp(
					Number, static_cast<double>(TNumericLimits<int32>::Min()),
					static_cast<double>(TNumericLimits<int32>::Max()))));
			}
		}
	}

	TSharedPtr<FJsonObject> ReadObject(const TSharedPtr<FJsonObject>& Object, const TCHAR* Field)
	{
		const TSharedPtr<FJsonObject>* Found = nullptr;
		if (Object.IsValid() && Object->TryGetObjectField(Field, Found) && Found && Found->IsValid())
		{
			return *Found;
		}
		return nullptr;
	}

	void ReadNumberMap(const TSharedPtr<FJsonObject>& Object, const TCHAR* Field, TMap<FString, float>& Out)
	{
		const TSharedPtr<FJsonObject> MapObject = ReadObject(Object, Field);
		if (!MapObject.IsValid())
		{
			return;
		}
		for (const TPair<FString, TSharedPtr<FJsonValue>>& Pair : MapObject->Values)
		{
			if (Pair.Value.IsValid() && Pair.Value->Type == EJson::Number)
			{
				Out.Add(Pair.Key, static_cast<float>(Pair.Value->AsNumber()));
			}
		}
	}

	void ReadBoolMap(const TSharedPtr<FJsonObject>& Object, const TCHAR* Field, TMap<FString, bool>& Out)
	{
		const TSharedPtr<FJsonObject> MapObject = ReadObject(Object, Field);
		if (!MapObject.IsValid())
		{
			return;
		}
		for (const TPair<FString, TSharedPtr<FJsonValue>>& Pair : MapObject->Values)
		{
			if (Pair.Value.IsValid() && Pair.Value->Type == EJson::Boolean)
			{
				Out.Add(Pair.Key, Pair.Value->AsBool());
			}
		}
	}

	void OppWriteIntMap(const TMap<FString, int32>& Map, TSharedPtr<FJsonObject>& OutObject)
	{
		OutObject = MakeShared<FJsonObject>();
		for (const TPair<FString, int32>& Pair : Map)
		{
			if (!Pair.Key.IsEmpty())
			{
				OutObject->SetNumberField(Pair.Key, Pair.Value);
			}
		}
	}

	void OppReadIntMap(const TSharedPtr<FJsonObject>& Object, const TCHAR* Field, TMap<FString, int32>& OutMap)
	{
		const TSharedPtr<FJsonObject> Source = ReadObject(Object, Field);
		if (!Source.IsValid())
		{
			return;
		}
		for (const TPair<FJsonObject::FStringType, TSharedPtr<FJsonValue>>& Pair : Source->Values)
		{
			const FString Key(*Pair.Key);
			if (Key.IsEmpty() || !Pair.Value.IsValid() || Pair.Value->Type != EJson::Number)
			{
				continue;
			}
			const double Number = Pair.Value->AsNumber();
			if (!FMath::IsFinite(Number))
			{
				continue;
			}
			OutMap.Add(Key, static_cast<int32>(FMath::Clamp(
				Number, 0.0, static_cast<double>(TNumericLimits<int32>::Max()))));
		}
	}

	void OppWriteSortedStringArray(const TArray<FString>& Values, const TCHAR* Field,
		const TSharedPtr<FJsonObject>& OutObject)
	{
		TArray<FString> Sorted = Values;
		Sorted.Sort();
		TArray<TSharedPtr<FJsonValue>> Array;
		for (const FString& Value : Sorted)
		{
			if (!Value.IsEmpty())
			{
				Array.Add(MakeShared<FJsonValueString>(Value));
			}
		}
		OutObject->SetArrayField(Field, Array);
	}

	void OppReadStringArrayField(const TSharedPtr<FJsonObject>& Object, const TCHAR* Field, TArray<FString>& Out)
	{
		const TArray<TSharedPtr<FJsonValue>>* Values = nullptr;
		if (!Object.IsValid() || !Object->TryGetArrayField(Field, Values) || !Values)
		{
			return;
		}
		for (const TSharedPtr<FJsonValue>& Value : *Values)
		{
			if (Value.IsValid() && Value->Type == EJson::String)
			{
				const FString Text = Value->AsString();
				if (!Text.IsEmpty())
				{
					Out.AddUnique(Text);
				}
			}
		}
	}

	bool OppIsStringArrayField(const TSharedPtr<FJsonObject>& Object, const TCHAR* Field)
	{
		if (!Object.IsValid() || !Object->HasField(Field))
		{
			return true;
		}
		const TArray<TSharedPtr<FJsonValue>>* Values = nullptr;
		if (!Object->TryGetArrayField(Field, Values) || !Values)
		{
			return false;
		}
		for (const TSharedPtr<FJsonValue>& Value : *Values)
		{
			if (!Value.IsValid() || Value->Type != EJson::String)
			{
				return false;
			}
		}
		return true;
	}

	bool LoadJson(const FString& Path, TSharedPtr<FJsonValue>& OutRoot, FString& OutError)
	{
		FString Raw;
		if (!FFileHelper::LoadFileToString(Raw, *Path))
		{
			OutError = FString::Printf(TEXT("File not found: %s"), *Path);
			return false;
		}
		const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(Raw);
		if (!FJsonSerializer::Deserialize(Reader, OutRoot) || !OutRoot.IsValid())
		{
			OutError = FString::Printf(TEXT("JSON parse failed: %s"), *Path);
			return false;
		}
		return true;
	}
}

void UDAOpponentSubsystem::Initialize(FSubsystemCollectionBase& Collection)
{
	Super::Initialize(Collection);

	// Runtime state is now part of the save payload; make sure the save
	// subsystem exists before registering, regardless of creation order.
	Collection.InitializeDependency<UDASaveSubsystem>();

	FString Error;
	Reload(Error);
	TryRegisterSaveProvider();
}

void UDAOpponentSubsystem::Deinitialize()
{
	if (bSaveProviderRegistered)
	{
		if (UGameInstance* GameInstance = GetGameInstance())
		{
			if (UDASaveSubsystem* Save = GameInstance->GetSubsystem<UDASaveSubsystem>())
			{
				Save->UnregisterPayloadProvider(this);
			}
		}
		bSaveProviderRegistered = false;
	}
	Super::Deinitialize();
}

void UDAOpponentSubsystem::TryRegisterSaveProvider()
{
	if (bSaveProviderRegistered)
	{
		return;
	}
	if (UGameInstance* GameInstance = GetGameInstance())
	{
		if (UDASaveSubsystem* Save = GameInstance->GetSubsystem<UDASaveSubsystem>())
		{
			Save->RegisterPayloadProvider(this);
			bSaveProviderRegistered = true;
		}
	}
}

bool UDAOpponentSubsystem::Reload(FString& OutError)
{
	OutError.Reset();
	Opponents.Reset();
	OpponentIndex.Reset();
	DeckList.Reset();
	DeckIndex.Reset();
	AIProfileList.Reset();
	AIProfileIndex.Reset();
	RuntimeState = FDAOpponentRuntimeState();
	bLoaded = false;

	const FString DataRoot = FPaths::Combine(FPaths::ProjectContentDir(), TEXT("Data/Opponents"));
	if (!LoadRosterFile(FPaths::Combine(DataRoot, TEXT("roster.json")), OutError))
	{
		return false;
	}

	TArray<FString> Warnings;
	LoadDeckDirectory(FPaths::Combine(DataRoot, TEXT("decks")), Warnings);
	LoadAIProfileDirectory(FPaths::Combine(DataRoot, TEXT("ai")), Warnings);
	for (const FString& Warning : Warnings)
	{
		UE_LOG(LogDuelAcademyIsland, Warning, TEXT("[Opponents] %s"), *Warning);
	}

	// A04's FDuelEngine::Start resolves both sides through
	// UCardDatabaseSubsystem::FindDeck, which historically only knew the
	// A06 starter list in Data/decks.json.  Register the A07 opponent decks
	// through the narrow card-database hook rather than teaching A06 economy
	// code about Content/Data/Opponents.
	if (UGameInstance* GameInstance = GetGameInstance())
	{
		if (UCardDatabaseSubsystem* CardDatabase = GameInstance->GetSubsystem<UCardDatabaseSubsystem>())
		{
			int32 Registered = 0;
			for (const FDAOpponentDeckDef& OpponentDeck : DeckList)
			{
				FStarterDeckDef RegisteredDeck;
				RegisteredDeck.Id = OpponentDeck.Id;
				RegisteredDeck.Name = OpponentDeck.Name;
				RegisteredDeck.Cards = OpponentDeck.Cards;
				RegisteredDeck.Extra = OpponentDeck.Extra;
				if (CardDatabase->RegisterDeck(RegisteredDeck))
				{
					++Registered;
				}
			}
			UE_LOG(LogDuelAcademyIsland, Log,
				TEXT("[Opponents] Registered %d/%d opponent decks with the card database."),
				Registered, DeckList.Num());
		}
		else
		{
			UE_LOG(LogDuelAcademyIsland, Warning,
				TEXT("[Opponents] Card database unavailable; opponent deck ids will not resolve in FDuelEngine::Start."));
		}
	}

	bLoaded = Opponents.Num() > 0;
	if (!bLoaded)
	{
		OutError = TEXT("Roster loaded no duelists.");
		return false;
	}
	UE_LOG(LogDuelAcademyIsland, Log, TEXT("[Opponents] %d duelists, %d decks, %d AI profiles."),
		Opponents.Num(), DeckList.Num(), AIProfileList.Num());
	return true;
}

bool UDAOpponentSubsystem::LoadRosterFile(const FString& Path, FString& OutError)
{
	TSharedPtr<FJsonValue> Root;
	if (!LoadJson(Path, Root, OutError))
	{
		return false;
	}

	const TSharedPtr<FJsonObject> RootObject = Root->AsObject();
	if (!RootObject.IsValid())
	{
		OutError = TEXT("roster.json root must be an object.");
		return false;
	}

	const TArray<TSharedPtr<FJsonValue>>* DuelistValues = nullptr;
	if (!RootObject->TryGetArrayField(TEXT("duelists"), DuelistValues))
	{
		OutError = TEXT("roster.json has no duelists array.");
		return false;
	}

	for (const TSharedPtr<FJsonValue>& Value : *DuelistValues)
	{
		const TSharedPtr<FJsonObject> Object = Value.IsValid() ? Value->AsObject() : nullptr;
		if (!Object.IsValid())
		{
			continue;
		}

		FDAOpponentDef Duelist;
		Duelist.Id = OppReadString(Object, TEXT("id"));
		if (Duelist.Id.IsEmpty())
		{
			continue;
		}
		Duelist.Name = OppReadString(Object, TEXT("name"));
		OppReadStringArray(Object, TEXT("aliases"), Duelist.Aliases);
		Duelist.Role = OppReadString(Object, TEXT("role"));
		Duelist.Rank = OppReadInt(Object, TEXT("rank"));
		Duelist.Dorm = OppReadString(Object, TEXT("dorm"));
		Duelist.Year = OppReadInt(Object, TEXT("year"), 1);
		Duelist.Title = OppReadString(Object, TEXT("title"));
		Duelist.AIProfile = OppReadString(Object, TEXT("ai_profile"));
		OppReadStringArray(Object, TEXT("decks"), Duelist.Decks);
		ReadIntArray(Object, TEXT("signature_card_ids"), Duelist.SignatureCardIds);
		OppReadStringArray(Object, TEXT("signature_cards"), Duelist.SignatureCards);
		ReadIntArray(Object, TEXT("canon_gift_card_ids"), Duelist.CanonGiftCardIds);
		Duelist.CanonSource = OppReadString(Object, TEXT("canon_source"));
		Duelist.CanonConfidence = OppReadString(Object, TEXT("canon_confidence"));
		Duelist.DefaultDeck = OppReadString(Object, TEXT("default_deck"));
		ReadIntArray(Object, TEXT("ante"), Duelist.Ante);
		Duelist.Confidence = OppReadString(Object, TEXT("confidence"));
		Duelist.Source = OppReadString(Object, TEXT("source"));
		Duelist.Notes = OppReadString(Object, TEXT("notes"));

		const TArray<TSharedPtr<FJsonValue>>* EvolutionValues = nullptr;
		if (Object->TryGetArrayField(TEXT("evolution_rules"), EvolutionValues))
		{
			for (const TSharedPtr<FJsonValue>& EvolutionValue : *EvolutionValues)
			{
				const TSharedPtr<FJsonObject> EvolutionObject = EvolutionValue.IsValid() ? EvolutionValue->AsObject() : nullptr;
				if (!EvolutionObject.IsValid())
				{
					continue;
				}
				FDAOpponentEvolutionRule Rule;
				Rule.Id = OppReadString(EvolutionObject, TEXT("id"));
				Rule.AfterWins = OppReadInt(EvolutionObject, TEXT("after_wins"), 1);
				Rule.Counter = OppReadString(EvolutionObject, TEXT("counter"));
				Rule.Deck = OppReadString(EvolutionObject, TEXT("deck"));
				Rule.Description = OppReadString(EvolutionObject, TEXT("description"));
				Rule.Confidence = OppReadString(EvolutionObject, TEXT("confidence"));
				Rule.Source = OppReadString(EvolutionObject, TEXT("source"));
				Duelist.EvolutionRules.Add(MoveTemp(Rule));
			}
		}

		const TArray<TSharedPtr<FJsonValue>>* LocationValues = nullptr;
		if (Object->TryGetArrayField(TEXT("locations"), LocationValues))
		{
			for (const TSharedPtr<FJsonValue>& LocationValue : *LocationValues)
			{
				const TSharedPtr<FJsonObject> LocationObject = LocationValue.IsValid() ? LocationValue->AsObject() : nullptr;
				if (!LocationObject.IsValid())
				{
					continue;
				}
				FDAOpponentLocation Location;
				Location.Zone = OppReadString(LocationObject, TEXT("zone"));
				Location.Interior = OppReadString(LocationObject, TEXT("interior"));
				Location.Name = OppReadString(LocationObject, TEXT("name"));
				Duelist.Locations.Add(MoveTemp(Location));
			}
		}

		const TArray<TSharedPtr<FJsonValue>>* ScheduleValues = nullptr;
		if (Object->TryGetArrayField(TEXT("schedule"), ScheduleValues))
		{
			for (const TSharedPtr<FJsonValue>& ScheduleValue : *ScheduleValues)
			{
				const TSharedPtr<FJsonObject> ScheduleObject = ScheduleValue.IsValid() ? ScheduleValue->AsObject() : nullptr;
				if (!ScheduleObject.IsValid())
				{
					continue;
				}
				FDAOpponentScheduleSlot Slot;
				OppReadStringArray(ScheduleObject, TEXT("weekdays"), Slot.Weekdays);
				OppReadStringArray(ScheduleObject, TEXT("periods"), Slot.Periods);
				Slot.Zone = OppReadString(ScheduleObject, TEXT("zone"));
				Slot.Interior = OppReadString(ScheduleObject, TEXT("interior"));
				Duelist.Schedule.Add(MoveTemp(Slot));
			}
		}

		if (const TSharedPtr<FJsonObject> AccessObject = ReadObject(Object, TEXT("access")))
		{
			Duelist.Access.RequiresFlag = OppReadString(AccessObject, TEXT("requires_flag"));
			Duelist.Access.RequiresTitle = OppReadString(AccessObject, TEXT("requires_title"));
			Duelist.Access.RequiresDorm = OppReadString(AccessObject, TEXT("requires_dorm"));
			Duelist.Access.bEventOnly = OppReadBool(AccessObject, TEXT("event_only"));
			Duelist.Access.MinDay = OppReadInt(AccessObject, TEXT("min_day"));
		}

		if (const TSharedPtr<FJsonObject> EmailObject = ReadObject(Object, TEXT("email")))
		{
			Duelist.Email.UnlockFlag = OppReadString(EmailObject, TEXT("unlock_flag"));
			Duelist.Email.Address = OppReadString(EmailObject, TEXT("address"));
			const TArray<TSharedPtr<FJsonValue>>* ThreadValues = nullptr;
			if (EmailObject->TryGetArrayField(TEXT("threads"), ThreadValues))
			{
				for (const TSharedPtr<FJsonValue>& ThreadValue : *ThreadValues)
				{
					const TSharedPtr<FJsonObject> ThreadObject = ThreadValue.IsValid() ? ThreadValue->AsObject() : nullptr;
					if (!ThreadObject.IsValid())
					{
						continue;
					}
					FDAOpponentEmailThread Thread;
					Thread.Id = OppReadString(ThreadObject, TEXT("id"));
					Thread.Subject = OppReadString(ThreadObject, TEXT("subject"));
					Thread.UnlockFlag = OppReadString(ThreadObject, TEXT("unlock_flag"));
					Duelist.Email.Threads.Add(MoveTemp(Thread));
				}
			}
		}

		if (const TSharedPtr<FJsonObject> RequestObject = ReadObject(Object, TEXT("duel_request")))
		{
			Duelist.DuelRequest.UnlockFlag = OppReadString(RequestObject, TEXT("unlock_flag"));
			Duelist.DuelRequest.MinWins = OppReadInt(RequestObject, TEXT("min_wins"));
			Duelist.DuelRequest.CooldownDays = OppReadInt(RequestObject, TEXT("cooldown_days"), 1);
			Duelist.DuelRequest.MaxPerDay = OppReadInt(RequestObject, TEXT("max_per_day"), 1);
		}

		const TArray<TSharedPtr<FJsonValue>>* GiftValues = nullptr;
		if (Object->TryGetArrayField(TEXT("gifts"), GiftValues))
		{
			for (const TSharedPtr<FJsonValue>& GiftValue : *GiftValues)
			{
				const TSharedPtr<FJsonObject> GiftObject = GiftValue.IsValid() ? GiftValue->AsObject() : nullptr;
				if (!GiftObject.IsValid())
				{
					continue;
				}
				FDAOpponentGift Gift;
				Gift.Id = OppReadString(GiftObject, TEXT("id"));
				Gift.Type = OppReadString(GiftObject, TEXT("type"));
				Gift.Amount = OppReadInt(GiftObject, TEXT("amount"));
				Gift.CardId = OppReadInt(GiftObject, TEXT("card_id"));
				Gift.Event = OppReadString(GiftObject, TEXT("event"));
				Gift.Confidence = OppReadString(GiftObject, TEXT("confidence"));
				Gift.Source = OppReadString(GiftObject, TEXT("source"));
				Duelist.Gifts.Add(MoveTemp(Gift));
			}
		}

		if (const TSharedPtr<FJsonObject> WalkObject = ReadObject(Object, TEXT("walk_home")))
		{
			Duelist.WalkHome.bEnabled = OppReadBool(WalkObject, TEXT("enabled"));
			Duelist.WalkHome.Zone = OppReadString(WalkObject, TEXT("zone"));
			OppReadStringArray(WalkObject, TEXT("weekdays"), Duelist.WalkHome.Weekdays);
			Duelist.WalkHome.Period = OppReadString(WalkObject, TEXT("period"));
			Duelist.WalkHome.Flag = OppReadString(WalkObject, TEXT("flag"));
			Duelist.WalkHome.Confidence = OppReadString(WalkObject, TEXT("confidence"));
			Duelist.WalkHome.Source = OppReadString(WalkObject, TEXT("source"));
		}

		if (!OpponentIndex.Contains(Duelist.Id))
		{
			OpponentIndex.Add(Duelist.Id, Opponents.Num());
			Opponents.Add(MoveTemp(Duelist));
		}
		else
		{
			UE_LOG(LogDuelAcademyIsland, Warning, TEXT("[Opponents] Duplicate duelist id '%s' ignored."), *Duelist.Id);
		}
	}

	return Opponents.Num() > 0;
}

bool UDAOpponentSubsystem::LoadDeckFile(const FString& Path, FString& OutError)
{
	TSharedPtr<FJsonValue> Root;
	if (!LoadJson(Path, Root, OutError))
	{
		return false;
	}
	const TSharedPtr<FJsonObject> Object = Root->AsObject();
	if (!Object.IsValid())
	{
		OutError = FString::Printf(TEXT("Deck root is not an object: %s"), *Path);
		return false;
	}

	FDAOpponentDeckDef Deck;
	Deck.Id = OppReadString(Object, TEXT("id"));
	if (Deck.Id.IsEmpty())
	{
		OutError = FString::Printf(TEXT("Deck has no id: %s"), *Path);
		return false;
	}
	Deck.Opponent = OppReadString(Object, TEXT("opponent"));
	Deck.Name = OppReadString(Object, TEXT("name"));
	Deck.Variant = OppReadString(Object, TEXT("variant"));
	Deck.Confidence = OppReadString(Object, TEXT("confidence"));
	Deck.Source = OppReadString(Object, TEXT("source"));
	Deck.Notes = OppReadString(Object, TEXT("notes"));
	ReadIntArray(Object, TEXT("cards"), Deck.Cards);
	ReadIntArray(Object, TEXT("extra"), Deck.Extra);
	ReadIntArray(Object, TEXT("side"), Deck.Side);

	if (DeckIndex.Contains(Deck.Id))
	{
		OutError = FString::Printf(TEXT("Duplicate deck id '%s' in %s"), *Deck.Id, *Path);
		return false;
	}
	DeckIndex.Add(Deck.Id, DeckList.Num());
	DeckList.Add(MoveTemp(Deck));
	return true;
}

void UDAOpponentSubsystem::LoadDeckDirectory(const FString& Directory, TArray<FString>& OutWarnings)
{
	TArray<FString> Files;
	IFileManager::Get().FindFiles(Files, *FPaths::Combine(Directory, TEXT("*.json")), true, false);
	Files.Sort();
	for (const FString& File : Files)
	{
		FString Error;
		if (!LoadDeckFile(FPaths::Combine(Directory, File), Error))
		{
			OutWarnings.Add(Error);
		}
	}
}

void UDAOpponentSubsystem::LoadAIProfileDirectory(const FString& Directory, TArray<FString>& OutWarnings)
{
	TArray<FString> Files;
	IFileManager::Get().FindFiles(Files, *FPaths::Combine(Directory, TEXT("*.json")), true, false);
	Files.Sort();
	for (const FString& File : Files)
	{
		const FString Path = FPaths::Combine(Directory, File);
		TSharedPtr<FJsonValue> Root;
		FString Error;
		if (!LoadJson(Path, Root, Error))
		{
			OutWarnings.Add(Error);
			continue;
		}
		const TSharedPtr<FJsonObject> Object = Root->AsObject();
		if (!Object.IsValid())
		{
			OutWarnings.Add(FString::Printf(TEXT("AI profile root is not an object: %s"), *Path));
			continue;
		}

		FDAIProfileDef Profile;
		Profile.Id = OppReadString(Object, TEXT("id"));
		if (Profile.Id.IsEmpty() || AIProfileIndex.Contains(Profile.Id))
		{
			OutWarnings.Add(FString::Printf(TEXT("AI profile missing/duplicate id: %s"), *Path));
			continue;
		}
		Profile.Label = OppReadString(Object, TEXT("label"));
		Profile.Strategy = OppReadString(Object, TEXT("strategy"));
		Profile.Difficulty = OppReadInt(Object, TEXT("difficulty"), 2);
		double Aggression = 0.7;
		Object->TryGetNumberField(TEXT("aggression"), Aggression);
		Profile.Aggression = static_cast<float>(Aggression);
		ReadNumberMap(Object, TEXT("weights"), Profile.Weights);
		ReadNumberMap(Object, TEXT("thresholds"), Profile.Thresholds);
		ReadBoolMap(Object, TEXT("thresholds"), Profile.BoolThresholds);
		OppReadStringArray(Object, TEXT("preferred_card_names"), Profile.PreferredCardNames);
		OppReadStringArray(Object, TEXT("avoid_card_names"), Profile.AvoidCardNames);
		Profile.Confidence = OppReadString(Object, TEXT("confidence"));
		Profile.Source = OppReadString(Object, TEXT("source"));
		Profile.Notes = OppReadString(Object, TEXT("notes"));

		AIProfileIndex.Add(Profile.Id, AIProfileList.Num());
		AIProfileList.Add(MoveTemp(Profile));
	}
}

const FDAOpponentDef* UDAOpponentSubsystem::FindOpponent(const FString& OpponentId) const
{
	if (const int32* Index = OpponentIndex.Find(OpponentId))
	{
		return Opponents.IsValidIndex(*Index) ? &Opponents[*Index] : nullptr;
	}
	return nullptr;
}

const FDAOpponentDeckDef* UDAOpponentSubsystem::FindDeck(const FString& DeckId) const
{
	if (const int32* Index = DeckIndex.Find(DeckId))
	{
		return DeckList.IsValidIndex(*Index) ? &DeckList[*Index] : nullptr;
	}
	return nullptr;
}

const FDAIProfileDef* UDAOpponentSubsystem::FindAIProfile(const FString& ProfileId) const
{
	if (const int32* Index = AIProfileIndex.Find(ProfileId))
	{
		return AIProfileList.IsValidIndex(*Index) ? &AIProfileList[*Index] : nullptr;
	}
	return nullptr;
}

FDuelAiProfile UDAOpponentSubsystem::MakeDuelAiProfile(const FDAIProfileDef& Definition)
{
	FDuelAiProfile Profile;
	Profile.Id = Definition.Id;
	Profile.Difficulty = FMath::Clamp(Definition.Difficulty, 1, 3);
	Profile.Aggression = FMath::Clamp(Definition.Aggression, 0.0f, 1.0f);
	Profile.Weights = Definition.Weights;
	auto Threshold = [&Definition](const TCHAR* Key, int32 Default)
	{
		const float* Found = Definition.Thresholds.Find(Key);
		return Found ? FMath::RoundToInt(*Found) : Default;
	};
	auto Flag = [&Definition](const TCHAR* Key, bool bDefault)
	{
		const bool* Found = Definition.BoolThresholds.Find(Key);
		return Found ? *Found : bDefault;
	};
	Profile.AttackIntoSetAtk = Threshold(TEXT("attack_into_set_atk"), Profile.AttackIntoSetAtk);
	Profile.TributeMinGain = Threshold(TEXT("tribute_min_gain"), Profile.TributeMinGain);
	Profile.SaveRemovalForAtk = Threshold(TEXT("save_removal_for_atk"), Profile.SaveRemovalForAtk);
	Profile.HoldTrapLp = Threshold(TEXT("hold_trap_lp"), Profile.HoldTrapLp);
	Profile.bDirectAttackWhenLethal = Flag(TEXT("direct_attack_when_lethal"), Profile.bDirectAttackWhenLethal);
	Profile.bRespectFaceDown = Flag(TEXT("respect_face_down"), Profile.bRespectFaceDown);
	Profile.PreferredCards = Definition.PreferredCardNames;
	Profile.AvoidCards = Definition.AvoidCardNames;
	return Profile;
}

FDuelAiProfile UDAOpponentSubsystem::GetDuelAiProfileFor(const FString& OpponentId) const
{
	const FDAOpponentDef* Duelist = FindOpponent(OpponentId);
	const FDAIProfileDef* Definition = Duelist ? FindAIProfile(Duelist->AIProfile) : nullptr;
	return Definition ? MakeDuelAiProfile(*Definition) : FDuelAiProfile();
}

bool UDAOpponentSubsystem::GetDeckCards(const FString& DeckId, TArray<int32>& OutMain, TArray<int32>& OutExtra) const
{
	const FDAOpponentDeckDef* Deck = FindDeck(DeckId);
	if (!Deck)
	{
		OutMain.Reset();
		OutExtra.Reset();
		return false;
	}
	OutMain = Deck->Cards;
	OutExtra = Deck->Extra;
	return true;
}

TArray<FString> UDAOpponentSubsystem::GetDuelistIds() const
{
	TArray<FString> Ids;
	Ids.Reserve(Opponents.Num());
	for (const FDAOpponentDef& Opponent : Opponents)
	{
		Ids.Add(Opponent.Id);
	}
	return Ids;
}

TArray<FString> UDAOpponentSubsystem::GetDeckIds() const
{
	TArray<FString> Ids;
	Ids.Reserve(DeckList.Num());
	for (const FDAOpponentDeckDef& Deck : DeckList)
	{
		Ids.Add(Deck.Id);
	}
	return Ids;
}

TArray<const FDAOpponentDef*> UDAOpponentSubsystem::GetDuelistsByRank() const
{
	TArray<const FDAOpponentDef*> Result;
	Result.Reserve(Opponents.Num());
	for (const FDAOpponentDef& Opponent : Opponents)
	{
		Result.Add(&Opponent);
	}
	Result.Sort([](const FDAOpponentDef& A, const FDAOpponentDef& B)
	{
		const bool bARanked = A.Role.Equals(TEXT("ranked"), ESearchCase::IgnoreCase) && A.Rank > 0;
		const bool bBRanked = B.Role.Equals(TEXT("ranked"), ESearchCase::IgnoreCase) && B.Rank > 0;
		if (bARanked != bBRanked)
		{
			return bARanked;
		}
		if (A.Rank != B.Rank)
		{
			return A.Rank < B.Rank;
		}
		return A.Id < B.Id;
	});
	return Result;
}

bool UDAOpponentSubsystem::IsDuelistUnlocked(const FString& OpponentId, const FString& PlayerTitle,
	const FString& PlayerDorm, const TSet<FString>& Flags, int32 DayIndex, FString& OutReason) const
{
	OutReason.Reset();
	const FDAOpponentDef* Opponent = FindOpponent(OpponentId);
	if (!Opponent)
	{
		OutReason = FString::Printf(TEXT("Unknown duelist '%s'."), *OpponentId);
		return false;
	}
	if (!Opponent->Access.RequiresFlag.IsEmpty() && !Flags.Contains(Opponent->Access.RequiresFlag))
	{
		OutReason = FString::Printf(TEXT("Requires flag '%s'."), *Opponent->Access.RequiresFlag);
		return false;
	}
	if (!Opponent->Access.RequiresTitle.IsEmpty() && !PlayerTitle.Equals(Opponent->Access.RequiresTitle, ESearchCase::IgnoreCase))
	{
		OutReason = FString::Printf(TEXT("Requires title '%s'."), *Opponent->Access.RequiresTitle);
		return false;
	}
	if (!Opponent->Access.RequiresDorm.IsEmpty() && !PlayerDorm.Equals(Opponent->Access.RequiresDorm, ESearchCase::IgnoreCase))
	{
		OutReason = FString::Printf(TEXT("Requires dorm '%s'."), *Opponent->Access.RequiresDorm);
		return false;
	}
	if (Opponent->Access.MinDay > 0 && DayIndex < Opponent->Access.MinDay)
	{
		OutReason = FString::Printf(TEXT("Available from day %d."), Opponent->Access.MinDay);
		return false;
	}
	return true;
}

bool UDAOpponentSubsystem::CanDuelAtLocation(const FString& OpponentId, const FString& Zone,
	const FString& Interior, const FString& Weekday, const FString& Period, FString& OutReason) const
{
	OutReason.Reset();
	const FDAOpponentDef* Opponent = FindOpponent(OpponentId);
	if (!Opponent)
	{
		OutReason = FString::Printf(TEXT("Unknown duelist '%s'."), *OpponentId);
		return false;
	}
	if (Opponent->Schedule.Num() == 0)
	{
		return true;
	}
	for (const FDAOpponentScheduleSlot& Slot : Opponent->Schedule)
	{
		if (!Slot.Zone.Equals(Zone, ESearchCase::IgnoreCase))
		{
			continue;
		}
		if (!Slot.Interior.IsEmpty() && !Slot.Interior.Equals(Interior, ESearchCase::IgnoreCase))
		{
			continue;
		}
		if (Slot.Weekdays.Num() > 0 && !Slot.Weekdays.Contains(Weekday))
		{
			continue;
		}
		if (Slot.Periods.Num() > 0 && !Slot.Periods.Contains(Period))
		{
			continue;
		}
		return true;
	}
	OutReason = FString::Printf(TEXT("%s is not scheduled at %s/%s on %s %s."),
		*Opponent->Name, *Zone, *Interior, *Weekday, *Period);
	return false;
}

FString UDAOpponentSubsystem::ResolveDeckFor(const FString& OpponentId, const TMap<FString, int32>& Counters) const
{
	const FDAOpponentDef* Opponent = FindOpponent(OpponentId);
	if (!Opponent)
	{
		return FString();
	}
	FString Result = Opponent->DefaultDeck;
	int32 BestWins = -1;
	for (const FDAOpponentEvolutionRule& Rule : Opponent->EvolutionRules)
	{
		if (Rule.Deck.IsEmpty() || !FindDeck(Rule.Deck))
		{
			continue;
		}
		FString CounterKey = Rule.Counter;
		if (CounterKey.IsEmpty())
		{
			CounterKey = FString::Printf(TEXT("wins_%s"), *OpponentId);
		}
		const int32* Value = Counters.Find(CounterKey);
		const int32 Wins = Value ? *Value : 0;
		if (Wins >= Rule.AfterWins && Rule.AfterWins >= BestWins)
		{
			BestWins = Rule.AfterWins;
			Result = Rule.Deck;
		}
	}
	if (Result.IsEmpty() || !FindDeck(Result))
	{
		return Opponent->DefaultDeck;
	}
	return Result;
}

FDAOpponentDuelOutcome UDAOpponentSubsystem::RecordDuelResult(const FString& OpponentId, bool bPlayerWon, bool bDraw)
{
	FDAOpponentDuelOutcome Outcome;
	Outcome.OpponentId = OpponentId;
	Outcome.bPlayerWon = bPlayerWon;
	Outcome.bDraw = bDraw;

	if (!FindOpponent(OpponentId))
	{
		return Outcome;
	}

	if (bDraw)
	{
		RuntimeState.Draws.FindOrAdd(OpponentId)++;
	}
	else if (bPlayerWon)
	{
		RuntimeState.Wins.FindOrAdd(OpponentId)++;
	}
	else
	{
		RuntimeState.Losses.FindOrAdd(OpponentId)++;
	}

	Outcome.Wins = GetWins(OpponentId);
	Outcome.Losses = GetLosses(OpponentId);

	const FDAOpponentDef* Opponent = FindOpponent(OpponentId);
	int32 BestWins = -1;
	for (const FDAOpponentEvolutionRule& Rule : Opponent->EvolutionRules)
	{
		if (Outcome.Wins >= Rule.AfterWins && Rule.AfterWins >= BestWins && FindDeck(Rule.Deck))
		{
			BestWins = Rule.AfterWins;
			Outcome.EvolutionDeckId = Rule.Deck;
			Outcome.bEvolutionUnlocked = true;
		}
	}
	return Outcome;
}

int32 UDAOpponentSubsystem::GetWins(const FString& OpponentId) const
{
	const int32* Wins = RuntimeState.Wins.Find(OpponentId);
	return Wins ? *Wins : 0;
}

int32 UDAOpponentSubsystem::GetLosses(const FString& OpponentId) const
{
	const int32* Losses = RuntimeState.Losses.Find(OpponentId);
	return Losses ? *Losses : 0;
}

bool UDAOpponentSubsystem::IsEmailUnlocked(const FString& OpponentId, const FString& ThreadId) const
{
	const FDAOpponentEmailRuntime* State = RuntimeState.Emails.Find(OpponentId);
	return State && State->UnlockedThreads.Contains(ThreadId);
}

bool UDAOpponentSubsystem::UnlockEmail(const FString& OpponentId, const FString& ThreadId)
{
	const FDAOpponentDef* Opponent = FindOpponent(OpponentId);
	if (!Opponent)
	{
		return false;
	}
	const bool bKnownThread = Opponent->Email.Threads.ContainsByPredicate([&ThreadId](const FDAOpponentEmailThread& Thread)
	{
		return Thread.Id == ThreadId;
	});
	if (!bKnownThread)
	{
		return false;
	}
	FDAOpponentEmailRuntime& State = RuntimeState.Emails.FindOrAdd(OpponentId);
	State.bUnlocked = true;
	State.UnlockedThreads.AddUnique(ThreadId);
	return true;
}

bool UDAOpponentSubsystem::MarkEmailRead(const FString& OpponentId, const FString& ThreadId)
{
	FDAOpponentEmailRuntime* State = RuntimeState.Emails.Find(OpponentId);
	if (!State || !State->UnlockedThreads.Contains(ThreadId))
	{
		return false;
	}
	State->ReadThreads.AddUnique(ThreadId);
	return true;
}

bool UDAOpponentSubsystem::CanRequestDuel(const FString& OpponentId, int32 DayIndex, int32 PlayerWins, FString& OutReason) const
{
	OutReason.Reset();
	const FDAOpponentDef* Opponent = FindOpponent(OpponentId);
	if (!Opponent)
	{
		OutReason = FString::Printf(TEXT("Unknown duelist '%s'."), *OpponentId);
		return false;
	}
	if (Opponent->Role.Equals(TEXT("exam"), ESearchCase::IgnoreCase))
	{
		OutReason = TEXT("Exam opponents cannot be challenged from the PDA.");
		return false;
	}
	if (PlayerWins < Opponent->DuelRequest.MinWins)
	{
		OutReason = FString::Printf(TEXT("Requires %d total wins."), Opponent->DuelRequest.MinWins);
		return false;
	}
	if (RuntimeState.RequestDay == DayIndex)
	{
		const int32* Count = RuntimeState.RequestsToday.Find(OpponentId);
		if (Count && *Count >= Opponent->DuelRequest.MaxPerDay)
		{
			OutReason = TEXT("No more duel requests from this opponent today.");
			return false;
		}
	}

	// CooldownDays applies between request days; MaxPerDay already covers
	// multiple requests on the same day.
	if (const int32* LastDay = RuntimeState.LastRequestDay.Find(OpponentId))
	{
		const int64 ElapsedDays = static_cast<int64>(DayIndex) - static_cast<int64>(*LastDay);
		if (ElapsedDays < 0)
		{
			// P4-09: a backwards day jump (older save, calendar override or a
			// tampered runtime state) makes the stored cooldown unreachable —
			// blocking here would last until a game day caught up with the
			// stale entry. Treat the entry as expired; ConsumeDuelRequest
			// realigns (and clears) the state at its next request.
			UE_LOG(LogDuelAcademyIsland, Verbose,
				TEXT("Opponent '%s': request day %d is ahead of the runtime bookkeeping (%d); cooldown ignored."),
				*OpponentId, *LastDay, DayIndex);
		}
		else
		{
			const int64 CooldownDays = FMath::Max(0, Opponent->DuelRequest.CooldownDays);
			if (ElapsedDays > 0 && CooldownDays > 0 && ElapsedDays < CooldownDays)
			{
				OutReason = FString::Printf(TEXT("This opponent needs %lld more day(s) before another request."),
					CooldownDays - ElapsedDays);
				return false;
			}
		}
	}
	return true;
}

bool UDAOpponentSubsystem::ConsumeDuelRequest(const FString& OpponentId, int32 DayIndex, int32 PlayerWins, FString& OutReason)
{
	if (RuntimeState.RequestDay != DayIndex)
	{
		ResetDailyRequests(DayIndex);
	}
	if (!CanRequestDuel(OpponentId, DayIndex, PlayerWins, OutReason))
	{
		return false;
	}
	RuntimeState.RequestsToday.FindOrAdd(OpponentId)++;
	RuntimeState.LastRequestDay.Add(OpponentId, DayIndex);
	return true;
}

void UDAOpponentSubsystem::ResetDailyRequests(int32 DayIndex)
{
	if (RuntimeState.RequestDay != DayIndex)
	{
		RuntimeState.RequestDay = DayIndex;
		RuntimeState.RequestsToday.Reset();

		// P4-09: a save can realign the day backwards (or story data can move
		// the calendar back). Cooldown entries recorded on a later day can
		// never expire in the new timeline, so drop them instead of blocking
		// requests forever; entries on/before the new day stay accurate.
		for (auto It = RuntimeState.LastRequestDay.CreateIterator(); It; ++It)
		{
			if (It.Value() > DayIndex)
			{
				It.RemoveCurrent();
			}
		}
	}
}

// ------------------------------------------------------------------------ persistence

FString UDAOpponentSubsystem::GetSaveSectionName() const
{
	return TEXT("opponents");
}

bool UDAOpponentSubsystem::WriteSaveSection(TSharedPtr<FJsonObject>& OutSection) const
{
	if (!OutSection.IsValid())
	{
		OutSection = MakeShared<FJsonObject>();
	}
	OutSection->SetNumberField(TEXT("version"), 1);

	TSharedPtr<FJsonObject> Wins;
	OppWriteIntMap(RuntimeState.Wins, Wins);
	OutSection->SetObjectField(TEXT("wins"), Wins);

	TSharedPtr<FJsonObject> Losses;
	OppWriteIntMap(RuntimeState.Losses, Losses);
	OutSection->SetObjectField(TEXT("losses"), Losses);

	TSharedPtr<FJsonObject> Draws;
	OppWriteIntMap(RuntimeState.Draws, Draws);
	OutSection->SetObjectField(TEXT("draws"), Draws);

	TSharedPtr<FJsonObject> RequestsToday;
	OppWriteIntMap(RuntimeState.RequestsToday, RequestsToday);
	OutSection->SetObjectField(TEXT("requests_today"), RequestsToday);

	// LastRequestDay drives DuelRequest.CooldownDays; RequestDay scopes the
	// per-day request counters. Both must survive a save or the limits reset.
	TSharedPtr<FJsonObject> LastRequestDay;
	OppWriteIntMap(RuntimeState.LastRequestDay, LastRequestDay);
	OutSection->SetObjectField(TEXT("last_request_day"), LastRequestDay);
	OutSection->SetNumberField(TEXT("request_day"), RuntimeState.RequestDay);

	TSharedPtr<FJsonObject> Emails = MakeShared<FJsonObject>();
	for (const TPair<FString, FDAOpponentEmailRuntime>& Pair : RuntimeState.Emails)
	{
		if (Pair.Key.IsEmpty())
		{
			continue;
		}
		TSharedPtr<FJsonObject> EmailObject = MakeShared<FJsonObject>();
		EmailObject->SetBoolField(TEXT("unlocked"), Pair.Value.bUnlocked);
		OppWriteSortedStringArray(Pair.Value.UnlockedThreads, TEXT("unlocked_threads"), EmailObject);
		OppWriteSortedStringArray(Pair.Value.ReadThreads, TEXT("read_threads"), EmailObject);
		Emails->SetObjectField(Pair.Key, EmailObject);
	}
	OutSection->SetObjectField(TEXT("emails"), Emails);

	return true;
}

bool UDAOpponentSubsystem::ValidateSaveSection(const TSharedPtr<FJsonObject>& InSection, FString& OutError) const
{
	if (!InSection.IsValid())
	{
		OutError = TEXT("Opponent save section is missing.");
		return false;
	}

	if (InSection->HasField(TEXT("version")))
	{
		double Version = 0.0;
		if (!InSection->TryGetNumberField(TEXT("version"), Version) || !FMath::IsFinite(Version))
		{
			OutError = TEXT("Opponent save section has an invalid version.");
			return false;
		}
	}

	static const TCHAR* const MapFields[] = {
		TEXT("wins"), TEXT("losses"), TEXT("draws"), TEXT("requests_today"), TEXT("last_request_day")
	};
	for (const TCHAR* Field : MapFields)
	{
		if (!InSection->HasField(Field))
		{
			continue;
		}
		const TSharedPtr<FJsonObject>* MapObject = nullptr;
		if (!InSection->TryGetObjectField(Field, MapObject) || !MapObject || !MapObject->IsValid())
		{
			OutError = FString::Printf(TEXT("Opponent save field '%s' is not an object."), Field);
			return false;
		}
	}

	if (InSection->HasField(TEXT("request_day")))
	{
		double RequestDayNumber = 0.0;
		if (!InSection->TryGetNumberField(TEXT("request_day"), RequestDayNumber)
			|| !FMath::IsFinite(RequestDayNumber)
			|| FMath::FloorToDouble(RequestDayNumber) != RequestDayNumber
			|| RequestDayNumber < static_cast<double>(TNumericLimits<int32>::Min())
			|| RequestDayNumber > static_cast<double>(TNumericLimits<int32>::Max()))
		{
			OutError = TEXT("Opponent save field 'request_day' is not a number.");
			return false;
		}
		const int32 RequestDay = static_cast<int32>(RequestDayNumber);

		// P4-09: last_request_day entries cannot be later than the tracked
		// request day (a consume sets the entry on the day it realigned to).
		// Later entries only come from a corrupted/tampered save and would
		// block every request forever, so reject the section up front.
		if (RequestDay >= 0)
		{
			const TSharedPtr<FJsonObject>* LastMap = nullptr;
			if (InSection->TryGetObjectField(TEXT("last_request_day"), LastMap) && LastMap && LastMap->IsValid())
			{
				for (const TPair<FJsonObject::FStringType, TSharedPtr<FJsonValue>>& Pair : (*LastMap)->Values)
				{
					double Entry = 0.0;
					if (Pair.Value.IsValid() && Pair.Value->TryGetNumber(Entry)
						&& FMath::IsFinite(Entry)
						&& FMath::FloorToDouble(Entry) > static_cast<double>(RequestDay))
					{
						OutError = FString::Printf(
							TEXT("Opponent save entry '%s' has a request day %.0f later than the tracked request day %d."),
							*FString(*Pair.Key), Entry, RequestDay);
						return false;
					}
				}
			}
		}
	}

	if (InSection->HasField(TEXT("emails")))
	{
		const TSharedPtr<FJsonObject>* EmailsObject = nullptr;
		if (!InSection->TryGetObjectField(TEXT("emails"), EmailsObject) || !EmailsObject || !EmailsObject->IsValid())
		{
			OutError = TEXT("Opponent save field 'emails' is not an object.");
			return false;
		}
		for (const TPair<FJsonObject::FStringType, TSharedPtr<FJsonValue>>& Pair : (*EmailsObject)->Values)
		{
			if (!Pair.Value.IsValid() || Pair.Value->Type != EJson::Object || !Pair.Value->AsObject().IsValid())
			{
				OutError = FString::Printf(TEXT("Opponent save email '%s' is not an object."), *FString(*Pair.Key));
				return false;
			}
			const TSharedPtr<FJsonObject> EmailObject = Pair.Value->AsObject();
			if (EmailObject->HasField(TEXT("unlocked")))
			{
				bool bUnlocked = false;
				if (!EmailObject->TryGetBoolField(TEXT("unlocked"), bUnlocked))
				{
					OutError = FString::Printf(TEXT("Opponent save email '%s' has an invalid unlocked flag."), *FString(*Pair.Key));
					return false;
				}
			}
			if (!OppIsStringArrayField(EmailObject, TEXT("unlocked_threads"))
				|| !OppIsStringArrayField(EmailObject, TEXT("read_threads")))
			{
				OutError = FString::Printf(TEXT("Opponent save email '%s' has an invalid thread list."), *FString(*Pair.Key));
				return false;
			}
		}
	}

	OutError.Reset();
	return true;
}

bool UDAOpponentSubsystem::ReadSaveSection(const TSharedPtr<FJsonObject>& InSection, FString& OutError)
{
	if (!ValidateSaveSection(InSection, OutError))
	{
		return false;
	}

	FDAOpponentRuntimeState Loaded;
	OppReadIntMap(InSection, TEXT("wins"), Loaded.Wins);
	OppReadIntMap(InSection, TEXT("losses"), Loaded.Losses);
	OppReadIntMap(InSection, TEXT("draws"), Loaded.Draws);
	OppReadIntMap(InSection, TEXT("requests_today"), Loaded.RequestsToday);
	OppReadIntMap(InSection, TEXT("last_request_day"), Loaded.LastRequestDay);
	InSection->TryGetNumberField(TEXT("request_day"), Loaded.RequestDay);

	const TSharedPtr<FJsonObject> Emails = ReadObject(InSection, TEXT("emails"));
	if (Emails.IsValid())
	{
		for (const TPair<FJsonObject::FStringType, TSharedPtr<FJsonValue>>& Pair : Emails->Values)
		{
			const FString OpponentId(*Pair.Key);
			if (OpponentId.IsEmpty() || !Pair.Value.IsValid() || Pair.Value->Type != EJson::Object)
			{
				continue;
			}
			const TSharedPtr<FJsonObject> EmailObject = Pair.Value->AsObject();
			if (!EmailObject.IsValid())
			{
				continue;
			}
			FDAOpponentEmailRuntime& Email = Loaded.Emails.FindOrAdd(OpponentId);
			EmailObject->TryGetBoolField(TEXT("unlocked"), Email.bUnlocked);
			OppReadStringArrayField(EmailObject, TEXT("unlocked_threads"), Email.UnlockedThreads);
			OppReadStringArrayField(EmailObject, TEXT("read_threads"), Email.ReadThreads);
		}
	}

	RuntimeState = MoveTemp(Loaded);
	OutError.Reset();
	return true;
}

void UDAOpponentSubsystem::ResetSaveSectionState()
{
	RuntimeState = FDAOpponentRuntimeState();
}
