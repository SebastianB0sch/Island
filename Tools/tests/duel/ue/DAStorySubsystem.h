// Stand-in for Public/DAStorySubsystem.h: the economy code only takes unopened packs from the story, and
// the real subsystem needs the HUD, the camera and actors. Same rules as its pending_packs queue.
#pragma once

#include "UnrealShim.h"

class UDAStorySubsystem : public UGameInstanceSubsystem
{
	TMap<FString, int32> PendingPackGrants;
public:
	/** Set by a test that plays a story duel; the UI reports back through NotifyDuelResult. */
	bool bWaitingForDuel = false;
	int32 Results = 0;
	int32 TimeSpent = 0;
	bool bLastWon = false;
	static UDAStorySubsystem* Get(const UObject*) { return UGameInstance::Get()->GetSubsystem<UDAStorySubsystem>(); }
	bool HasPendingDuel() const { return bWaitingForDuel; }
	void NotifyDuelResult(bool bWon, bool) { bWaitingForDuel = false; bLastWon = bWon; ++Results; }
	void NotifyDuelTimeSpent(const FString&) { ++TimeSpent; }

	TArray<FString> GetPendingPackGrants() const
	{
		TArray<FString> Ids;
		PendingPackGrants.GetKeys(Ids);
		Ids.Sort();
		return Ids;
	}
	bool ConsumePendingPackGrant(const FString& PackId)
	{
		int32* Count = PendingPackGrants.Find(PackId);
		if (!Count || *Count <= 0) return false;
		if (--(*Count) <= 0) PendingPackGrants.Remove(PackId);
		return true;
	}
	FString SaveState() const
	{
		auto Packs = MakeShared<FJsonObject>();
		for (const auto& Pair : PendingPackGrants) Packs->SetNumberField(Pair.Key, Pair.Value);
		auto Root = MakeShared<FJsonObject>();
		Root->SetObjectField("pending_packs", Packs);
		FString Out;
		FJsonSerializer::Serialize(Root, TJsonWriterFactory<>::Create(&Out));
		return Out;
	}
	bool LoadState(const FString& Json, FString& OutError)
	{
		TSharedPtr<FJsonObject> Root;
		if (!FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json), Root)) { OutError = "story state is invalid JSON"; return false; }
		PendingPackGrants.Reset();
		const TSharedPtr<FJsonObject>* Packs = nullptr;
		if (Root->TryGetObjectField("pending_packs", Packs))
		{
			for (const auto& Pair : (*Packs)->Values)
			{
				double Count = 0;
				if (Pair.Value->TryGetNumber(Count) && Count >= 1) PendingPackGrants.Add(Pair.Key, (int32)Count);
			}
		}
		return true;
	}
};
