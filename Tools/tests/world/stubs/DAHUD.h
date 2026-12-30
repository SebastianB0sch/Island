// Stand-in for the canvas HUD: which screen is open is set by a check, and what the world asks it to open is written down.
#pragma once
#include "WorldShim.h"
#include "DADialogueUI.h"
#include "DAHUD.generated.h"

class ADALocationVolume;
struct FDuelScenario;
UCLASS()
class ADAHUD : public AHUD
{
	GENERATED_BODY()
public:
	UPROPERTY(EditAnywhere) bool bDuelOpen = false;
	UPROPERTY(EditAnywhere) bool bMapOpen = false;
	UPROPERTY(EditAnywhere) bool bDialogueOpen = false;
	UPROPERTY(EditAnywhere) bool bPDAOpen = false;
	UPROPERTY(EditAnywhere) bool bTitleOpen = false;
	UPROPERTY(EditAnywhere) bool bGameplayUIOpen = false;
	UPROPERTY(EditAnywhere) bool bHelpOpen = false;
	UPROPERTY(EditAnywhere) FString LastOpponent;
	bool IsDuelOpen() const { return bDuelOpen; }
	bool IsMapOpen() const { return bMapOpen; }
	bool IsDialogueOpen() const { return bDialogueOpen; }
	bool IsPDAOpen() const { return bPDAOpen; }
	bool IsTitleOpen() const { return bTitleOpen; }
	bool IsGameplayUIOpen() const { return bGameplayUIOpen; }
	bool IsHelpOpen() const { return bHelpOpen; }
	bool IsModalOpen() const { return bDuelOpen || bMapOpen || bDialogueOpen || bPDAOpen || bTitleOpen || bGameplayUIOpen || bHelpOpen; }
	void ToggleMap() { bMapOpen = !bMapOpen; }
	void ToggleHelp() { bHelpOpen = !bHelpOpen; }
	void OpenDuelDeckSelect(const FString& Id = TEXT("jaden"), const FString& = FString(), const FString& = FString(), const FString& = TEXT("free"), bool = true) { LastOpponent = Id; bDuelOpen = true; }
	void CloseDuel() { bDuelOpen = false; }
	void BeginDialogue(const TArray<FDADialogueLine>& Lines, const FString& Id = FString()) { bDialogueOpen = true; }
	void BeginDialogueLine(const FDADialogueLine&) { bDialogueOpen = true; }
	class FDADialogueUI* GetDialogueUI() const { return nullptr; }
	class FDADuelUI* GetDuelUI() const { return nullptr; }
	void CloseDialogue() { bDialogueOpen = false; }
};
