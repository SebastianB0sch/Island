// Stand-in for Public/DASaveGame.h: the opponent and exam subsystems only need the provider interface.
#pragma once

#include "UnrealShim.h"

class IDASavePayloadProvider
{
public:
	virtual ~IDASavePayloadProvider() = default;
	virtual FString GetSaveSectionName() const = 0;
	virtual bool WriteSaveSection(TSharedPtr<FJsonObject>& OutSection) const = 0;
	virtual bool ValidateSaveSection(const TSharedPtr<FJsonObject>& InSection, FString& OutError) const
	{
		OutError.Reset();
		return InSection.IsValid();
	}
	virtual bool ReadSaveSection(const TSharedPtr<FJsonObject>& InSection, FString& OutError) = 0;
	virtual void ResetSaveSectionState() {}
};

class UDASaveSubsystem : public UGameInstanceSubsystem
{
public:
	void RegisterPayloadProvider(IDASavePayloadProvider*) {}
	void UnregisterPayloadProvider(IDASavePayloadProvider*) {}
	void RequestAutosave(const FString&) {}
};
