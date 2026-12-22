// Duel Academy Island - interactive duel board presentation.

#include "DADuelUI.h"

#include "DAHUD.h"
#include "DAIslandSubsystem.h"
#include "DAMusicSubsystem.h"
#include "DAStudentCharacter.h"
#include "DAProfileSubsystem.h"
#include "DACalendarSubsystem.h"
#include "DAOpponentSubsystem.h"
#include "DAStorySubsystem.h"
#include "DACardArtSubsystem.h"
#include "DACharacterPortraitSubsystem.h"
#include "DACardRecords.h"
#include "DuelAcademyIsland.h"

#include "CanvasItem.h"
#include "Engine/Canvas.h"
#include "Engine/Engine.h"
#include "Engine/Font.h"
#include "Engine/GameInstance.h"
#include "Engine/Texture2D.h"
#include "Engine/World.h"
#include "GameFramework/PlayerController.h"
#include "HAL/PlatformTime.h"
#include "Misc/CommandLine.h"
#include "Misc/Guid.h"
#include "Misc/Parse.h"
#include "RenderUtils.h"
#include "TextureResource.h"

namespace
{
	enum class EDASfx
	{
		UiOpen, UiClose, UiClick, UiHover, CardFlip, CardPlace, Deny, DuelStart, LowLp,
		TurnStart, PhaseChange, CardDraw, Summon, SetCard, Spell, Trap, Attack, Impact, Damage,
		Heal, Destroy, Effect, Win, Lose, CardDiscard, CardBanish, CardSearch, CardMill,
		CardReturn, Position, Fusion, Ritual, Cost, Counter
	};

	/** Fire-and-forget UI cue: reuse the island's generated sound set. */
	void PlayCue(const UObject* WorldContextObject, EDASfx Cue, float Volume = 1.0f, float Pitch = 1.0f)
	{
		const TCHAR* Sound = TEXT("A_UIClick");
		switch (Cue)
		{
		case EDASfx::DuelStart: Sound = TEXT("A_DuelStart"); break;
		case EDASfx::Win:
		case EDASfx::Heal: Sound = TEXT("A_Discover"); break;
		case EDASfx::CardDraw:
		case EDASfx::CardFlip:
		case EDASfx::CardPlace:
		case EDASfx::Summon:
		case EDASfx::SetCard:
		case EDASfx::Spell:
		case EDASfx::Trap:
		case EDASfx::Attack:
		case EDASfx::Damage:
		case EDASfx::Destroy:
		case EDASfx::Effect:
		case EDASfx::CardDiscard:
		case EDASfx::CardBanish:
		case EDASfx::CardSearch:
		case EDASfx::CardMill:
		case EDASfx::CardReturn:
		case EDASfx::Position:
		case EDASfx::Fusion:
		case EDASfx::Ritual:
		case EDASfx::Cost:
		case EDASfx::Counter: Sound = TEXT("A_CardDraw"); break;
		default: break;
		}
		if (UDAIslandSubsystem* Sub = UDAIslandSubsystem::Get(WorldContextObject))
		{
			Sub->PlayUISound(Sound, Volume);
		}
	}

	void PlayDuelEventCue(const UObject* WorldContextObject, const FDuelVisualEvent& Event)
	{
		switch (Event.Type)
		{
		case EDuelVisualEventType::TurnStart: PlayCue(WorldContextObject, EDASfx::TurnStart, 0.95f); break;
		case EDuelVisualEventType::PhaseChange: PlayCue(WorldContextObject, EDASfx::PhaseChange, 0.8f); break;
		case EDuelVisualEventType::Draw: PlayCue(WorldContextObject, EDASfx::CardDraw, 0.9f); break;
		case EDuelVisualEventType::Summon: PlayCue(WorldContextObject, EDASfx::Summon, 1.0f); break;
		case EDuelVisualEventType::SetCard: PlayCue(WorldContextObject, EDASfx::SetCard, 0.95f); break;
		case EDuelVisualEventType::Spell: PlayCue(WorldContextObject, EDASfx::Spell, 1.0f); break;
		case EDuelVisualEventType::Trap: PlayCue(WorldContextObject, EDASfx::Trap, 1.0f); break;
		case EDuelVisualEventType::Attack: PlayCue(WorldContextObject, EDASfx::Attack, 1.0f); break;
		case EDuelVisualEventType::Damage:
			PlayCue(WorldContextObject, EDASfx::Impact, FMath::Clamp(0.45f + Event.Amount / 3200.0f, 0.45f, 1.0f));
			break;
		case EDuelVisualEventType::Heal: PlayCue(WorldContextObject, EDASfx::Heal, 0.9f); break;
		case EDuelVisualEventType::Destroy: PlayCue(WorldContextObject, EDASfx::Destroy, 1.0f); break;
		case EDuelVisualEventType::Effect: PlayCue(WorldContextObject, EDASfx::Effect, 0.85f); break;
		case EDuelVisualEventType::Win:
			PlayCue(WorldContextObject, Event.Side == EDuelOwner::Player ? EDASfx::Win : EDASfx::Lose, 1.0f);
			break;
		case EDuelVisualEventType::Discard: PlayCue(WorldContextObject, EDASfx::CardDiscard, 0.9f); break;
		case EDuelVisualEventType::Banish: PlayCue(WorldContextObject, EDASfx::CardBanish, 0.95f); break;
		case EDuelVisualEventType::Search: PlayCue(WorldContextObject, EDASfx::CardSearch, 0.95f); break;
		case EDuelVisualEventType::Mill: PlayCue(WorldContextObject, EDASfx::CardMill, 0.9f); break;
		case EDuelVisualEventType::Return: PlayCue(WorldContextObject, EDASfx::CardReturn, 0.9f); break;
		case EDuelVisualEventType::Position: PlayCue(WorldContextObject, EDASfx::Position, 0.9f); break;
		case EDuelVisualEventType::Fusion: PlayCue(WorldContextObject, EDASfx::Fusion, 1.0f); break;
		case EDuelVisualEventType::Ritual: PlayCue(WorldContextObject, EDASfx::Ritual, 1.0f); break;
		case EDuelVisualEventType::Cost: PlayCue(WorldContextObject, EDASfx::Cost, 0.9f); break;
		case EDuelVisualEventType::Counter: PlayCue(WorldContextObject, EDASfx::Counter, 1.0f); break;
		default: break;
		}
	}

	const FLinearColor Gold(0.86f, 0.67f, 0.28f, 1.0f);
	const FLinearColor GoldSoft(0.74f, 0.61f, 0.34f, 1.0f);
	const FLinearColor Ink(0.027f, 0.043f, 0.067f, 0.88f);
	const FLinearColor InkSoft(0.04f, 0.065f, 0.09f, 0.78f);
	const FLinearColor DuelLine(0.58f, 0.45f, 0.20f, 0.55f);
	const FLinearColor Paper(0.94f, 0.92f, 0.85f, 1.0f);
	const FLinearColor Muted(0.55f, 0.66f, 0.70f, 1.0f);
	const FLinearColor AccentCyan(0.38f, 0.82f, 0.94f, 1.0f);

	constexpr float DuelTextBoost = 1.55f;

	FString CleanDuelText(const FString& Text)
	{
		FString Clean;
		Clean.Reserve(Text.Len());
		for (TCHAR Char : Text)
		{
			if (Char == 0xF0 || Char == 0x80 || Char == 0xFFFD || Char == 0x7F
				|| (Char < 32 && Char != '\n' && Char != '\r'))
			{
				Clean.AppendChar(' ');
			}
			else
			{
				Clean.AppendChar(Char);
			}
		}
		return Clean;
	}

	FString CutInQuote(const FString& CharacterId, const FString& Expression)
	{
		const bool bJaden = CharacterId.Equals(TEXT("jaden"), ESearchCase::IgnoreCase);
		if (Expression == TEXT("happy"))
		{
			return bJaden ? TEXT("Now that's what I call a duel!") : TEXT("Nice! That's the play.");
		}
		if (Expression == TEXT("angry") || Expression == TEXT("determined"))
		{
			return bJaden ? TEXT("No way I'm letting that slide!") : TEXT("I'm not out of this yet!");
		}
		if (Expression == TEXT("shocked"))
		{
			return bJaden ? TEXT("Whoa! I did not see that coming!") : TEXT("No way!");
		}
		if (Expression == TEXT("sad"))
		{
			return bJaden ? TEXT("Man... that one really hurt.") : TEXT("That's going to leave a mark...");
		}
		if (Expression == TEXT("laugh"))
		{
			return bJaden ? TEXT("Ha! This is getting good!") : TEXT("Gotcha! Read the card.");
		}
		return bJaden ? TEXT("Get your game on!") : TEXT("All right. Let's duel.");
	}
}

// ---------------------------------------------------------------------------
// Lifetime / helpers
// ---------------------------------------------------------------------------

FDADuelUI::FDADuelUI(ADAHUD* InOwner)
	: OwnerHUD(InOwner)
{
	PlayerOwner = InOwner ? InOwner->GetOwningPlayerController() : nullptr;
}

FDADuelUI::~FDADuelUI() = default;

// Pinned cross-workstream contract #1.
bool FDADuelUI::WasDeckSelectClosedWithoutResult() const
{
	return bDeckSelectClosedWithoutResult;
}

// U4: the single-row deck picker keeps hard bounds. 4 fits the shipped
// decks.json; if a future layout raises the page size, 6 is the ceiling the
// 1600x900 board can carry (documented on the header constant).
static_assert(FDADuelUI::DeckSelectPageSize >= 1 && FDADuelUI::DeckSelectPageSize <= 6,
	"Deck select page size must stay within the single-row layout cap documented on FDADuelUI::DeckSelectPageSize");

void FDADuelUI::DebugSetStoryOwnedDuel(bool bStoryOwned)
{
	// Test-only override (DAA02GateTests): production captures this at
	// OpenDeckSelect via UDAStorySubsystem::HasPendingDuel.
	bDuelOpenedForStory = bStoryOwned;
}

int32 FDADuelUI::DeckSelectPageCount(int32 NumDecks)
{
	return FMath::Max(1, FMath::DivideAndRoundUp(FMath::Max(0, NumDecks), DeckSelectPageSize));
}

int32 FDADuelUI::DeckSelectPageFirstDeck(int32 Page)
{
	return FMath::Max(0, Page) * DeckSelectPageSize;
}

bool FDADuelUI::ComputeStoryDuelClosedWithoutResult(bool bOwnedByStoryAtOpen, bool bResultRecordedAtClose, bool bWasOpenAtClose)
{
	return bOwnedByStoryAtOpen && bWasOpenAtClose && !bResultRecordedAtClose;
}

UWorld* FDADuelUI::GetWorld() const
{
	return OwnerHUD.IsValid() ? OwnerHUD->GetWorld() : nullptr;
}

UGameInstance* FDADuelUI::GetGameInstance() const
{
	return OwnerHUD.IsValid() ? OwnerHUD->GetGameInstance() : nullptr;
}

UCardArtSubsystem* FDADuelUI::GetCardArt() const
{
	UGameInstance* GameInstance = GetGameInstance();
	return GameInstance ? GameInstance->GetSubsystem<UCardArtSubsystem>() : nullptr;
}

UCharacterPortraitSubsystem* FDADuelUI::GetPortraitArt() const
{
	UGameInstance* GameInstance = GetGameInstance();
	return GameInstance ? GameInstance->GetSubsystem<UCharacterPortraitSubsystem>() : nullptr;
}

UFont* FDADuelUI::GetFont(bool bLarge) const
{
	if (OwnerHUD.IsValid())
	{
		return bLarge ? OwnerHUD->GetBigFont() : OwnerHUD->GetSmallFont();
	}
	return bLarge ? (GEngine ? GEngine->GetLargeFont() : nullptr) : (GEngine ? GEngine->GetMediumFont() : nullptr);
}

void FDADuelUI::DrawRect(const FLinearColor& Color, float X, float Y, float W, float H)
{
	if (!Canvas || W <= 0.0f || H <= 0.0f)
	{
		return;
	}
	FCanvasTileItem Tile(FVector2D(X, Y), GWhiteTexture, FVector2D(W, H), Color);
	Tile.BlendMode = SE_BLEND_Translucent;
	Canvas->DrawItem(Tile);
}

void FDADuelUI::DrawText(const FString& Text, const FLinearColor& Color, float X, float Y, UFont* Font, float Scale)
{
	if (!Canvas || !Font || Text.IsEmpty())
	{
		return;
	}
	FCanvasTextItem Item(FVector2D(X, Y), FText::FromString(Text), Font, Color);
	Item.Scale = FVector2D(Scale, Scale);
	Item.EnableShadow(FLinearColor(0.0f, 0.0f, 0.0f, 0.0f));
	Canvas->DrawItem(Item);
}

void FDADuelUI::GetTextSize(const FString& Text, float& OutW, float& OutH, UFont* Font, float Scale) const
{
	if (!Font || Text.IsEmpty())
	{
		OutW = OutH = 0.0f;
		return;
	}
	OutW = Font->GetStringSize(*Text) * Scale;
	OutH = Font->GetStringHeightSize(*Text) * Scale;
}

void FDADuelUI::DrawTexture(UTexture* Texture, float X, float Y, float W, float H, float U, float V, float UW, float VH,
	const FLinearColor& Tint)
{
	if (!Canvas || !Texture || !Texture->GetResource() || W <= 0.0f || H <= 0.0f)
	{
		return;
	}
	FCanvasTileItem Tile(FVector2D(X, Y), Texture->GetResource(), FVector2D(W, H),
		FVector2D(U, V), FVector2D(U + UW, V + VH), Tint);
	Tile.BlendMode = SE_BLEND_Translucent;
	Canvas->DrawItem(Tile);
}

void FDADuelUI::DrawLine(float X1, float Y1, float X2, float Y2, const FLinearColor& Color, float Thickness)
{
	if (!Canvas)
	{
		return;
	}
	FCanvasLineItem LineItem(FVector2D(X1, Y1), FVector2D(X2, Y2));
	LineItem.SetColor(Color);
	LineItem.LineThickness = Thickness;
	Canvas->DrawItem(LineItem);
}

void FDADuelUI::PlaySfx(const TCHAR* SoundName, float Volume) const
{
	if (OwnerHUD.IsValid())
	{
		if (UDAIslandSubsystem* Sub = UDAIslandSubsystem::Get(OwnerHUD.Get()))
		{
			Sub->PlayUISound(SoundName, Volume);
		}
	}
}

void FDADuelUI::ShowToast(const FString& Text, FLinearColor Color)
{
	if (!OwnerHUD.IsValid())
	{
		return;
	}
	if (UDAIslandSubsystem* Sub = UDAIslandSubsystem::Get(OwnerHUD.Get()))
	{
		FDAMessage Msg;
		Msg.Title = TEXT("Duel");
		Msg.Body = Text;
		Msg.Accent = Color;
		Msg.Duration = 4.0f;
		Sub->PushMessage(Msg);
	}
}

void FDADuelUI::ShowBanner(const FString& Title, const FString& Subtitle)
{
	if (!OwnerHUD.IsValid())
	{
		return;
	}
	if (UDAIslandSubsystem* Sub = UDAIslandSubsystem::Get(OwnerHUD.Get()))
	{
		FDAMessage Msg;
		Msg.Title = Title;
		Msg.Body = Subtitle;
		Msg.Accent = Gold;
		Msg.Duration = 4.0f;
		Sub->PushMessage(Msg);
	}
}

void FDADuelUI::NotifyDuelFinished(bool bPlayerWon)
{
	const FDuelResultStats Stats = DuelEngine ? DuelEngine->GetResultStats() : FDuelResultStats();
	const bool bDraw = Stats.bDraw;
	const bool bWon = bPlayerWon && !bDraw;
	int32 DpEarned = 0;

	if (!DuelRequestContactId.IsEmpty() && GetGameInstance())
	{
		// Their own request comes first; otherwise this was one of the player's challenges for today.
		UDAProfileSubsystem* Profile = GetGameInstance()->GetSubsystem<UDAProfileSubsystem>();
		UDAOpponentSubsystem* Opponents = GetGameInstance()->GetSubsystem<UDAOpponentSubsystem>();
		const UDACalendarSubsystem* Calendar = GetGameInstance()->GetSubsystem<UDACalendarSubsystem>();
		FString Ignored;
		if (Profile && !Profile->ConsumeDuelRequest(DuelRequestContactId, Ignored) && Opponents)
		{
			Opponents->ConsumeDuelRequest(DuelRequestContactId, Calendar ? Calendar->GetAbsoluteDay() : 0,
				Profile->GetCounter(TEXT("wins_total")), Ignored);
		}
		DuelRequestContactId.Reset();
	}

	// A real duel must feed the same progression hooks the story and opponent
	// systems expect. Without this, DP, wins and story duel commands never move.
	if (UGameInstance* GameInstance = GetGameInstance())
	{
		if (UDAProfileSubsystem* Profile = GameInstance->GetSubsystem<UDAProfileSubsystem>())
		{
			FDAProfileDuelResult Result;
			Result.OpponentId = DuelOpponentId.IsEmpty() ? Stats.OpponentId : DuelOpponentId;
			Result.Mode = Stats.Mode.IsEmpty() ? DuelModeString : Stats.Mode;
			Result.bPlayerWon = bWon;
			Result.bDraw = bDraw;
			Result.Turns = Stats.Turns;
			Result.PlayerLp = Stats.PlayerLp;
			Result.OpponentLp = Stats.OpponentLp;
			Result.BattleDamageDealt = Stats.BattleDamageDealt;
			Result.MonstersDestroyedByBattle = Stats.MonstersDestroyedByBattle;
			Result.bWentSecond = Stats.bWentSecond;
			Result.bAwardDP = bDuelAwardDP;
			bool bAlreadyApplied = false;
			DpEarned = Profile->RecordDuelResultOnce(Result, DuelResultToken, bAlreadyApplied);
		}
		if (UDAOpponentSubsystem* Opponents = GameInstance->GetSubsystem<UDAOpponentSubsystem>())
		{
			Opponents->RecordDuelResult(DuelOpponentId, bWon, bDraw);
		}
	}

	DuelResultDpEarned = DpEarned;
	bDuelResultDraw = bDraw;
	// A rematch can turn a loss around for the story, but a win already earned stands.
	if (!bStoryResultPending || !bStoryResultWon)
	{
		bStoryResultPending = true;
		bStoryResultWon = bWon;
		bStoryResultDraw = bDraw;
	}

	// Pinned contract #1: a result was recorded, so any waiting no-result
	// state is answered for good (story resolves normally on close).
	bDeckSelectClosedWithoutResult = false;

	const FString RewardLine = DpEarned > 0 ? FString::Printf(TEXT(" +%d DP."), DpEarned) : FString();
	DuelResultTitle = bDraw ? TEXT("DUEL DRAW") : (bWon ? TEXT("DUEL WON") : TEXT("DUEL LOST"));
	DuelResultMessage = bDraw
		? FString::Printf(TEXT("The duel against %s ends in a draw."), *DuelOpponentName)
		: (bWon
			? FString::Printf(TEXT("You defeated %s.%s"), *DuelOpponentName, *RewardLine)
			: FString::Printf(TEXT("%s wins this one. Challenge them again any time."), *DuelOpponentName));
	DuelResultColor = bDraw ? FLinearColor(0.72f, 0.72f, 0.78f) : (bWon ? Gold : FLinearColor(0.85f, 0.3f, 0.25f));

	if (bDuelScenarioActive && !bScenarioResultValid)
	{
		ScenarioDuelResult = FDAScenarioDuelResult();
		ScenarioDuelResult.bSolved = bWon;
		ScenarioDuelResult.bTimedOut = Stats.EndReason.Contains(TEXT("time limit"), ESearchCase::IgnoreCase);
		ScenarioDuelResult.TurnsUsed = DuelEngine ? DuelEngine->GetScenarioPlayerTurnsTaken() : 0;
		ScenarioDuelResult.SecondsUsed = DuelScenarioElapsed;
		ScenarioDuelResult.ScenarioId = DuelEngine ? DuelEngine->GetActiveScenario().Id : FString();
		ScenarioDuelResult.EndReason = Stats.EndReason;
		ScenarioDuelResult.Stats = Stats;
		bScenarioResultValid = true;
	}

	if (ADAStudentCharacter* Student = PlayerOwner ? Cast<ADAStudentCharacter>(PlayerOwner->GetPawn()) : nullptr)
	{
		Student->SetDuelPose(false);
	}
}

void FDADuelUI::SetDuelRequest(const FString& ContactId)
{
	if (DuelMode == EDuelUiMode::DeckSelect && DuelOpponentId == ContactId) DuelRequestContactId = ContactId;
}

void FDADuelUI::OpenDeckSelect(const FString& OpponentId, const FString& OpponentName, const FString& OpponentDeckId,
	const FString& Mode, bool bInAwardDP)
{
	if (DuelMode == EDuelUiMode::Duel || DuelMode == EDuelUiMode::DeckSelect)
	{
		return;
	}
	DuelRequestContactId.Reset();
	DuelOpponentId = OpponentId.IsEmpty() ? TEXT("jaden") : OpponentId;
	DuelOpponentName = OpponentName.IsEmpty() ? TEXT("Jaden Yuki") : OpponentName;
	DuelOpponentDeckId = OpponentDeckId.IsEmpty() ? TEXT("jaden") : OpponentDeckId;
	DuelModeString = Mode.IsEmpty() ? TEXT("free") : Mode;
	bDuelAwardDP = bInAwardDP;
	DuelResultDpEarned = 0;

	// Pinned contract #1: read the pre-open story state first — a picker grown
	// from a result screen has bStoryResultPending set, which means the session
	// already recorded a result, so backing out of that rematch picker must
	// NOT re-open the story duel. A fresh story picker sees no recorded result
	// and a story command still waiting for a duel.
	const bool bStoryResultPendingBeforeOpen = bStoryResultPending;
	bool bStoryWaiting = false;
	if (OwnerHUD.IsValid())
	{
		UDAStorySubsystem* Story = UDAStorySubsystem::Get(OwnerHUD.Get());
		bStoryWaiting = Story && Story->HasPendingDuel();
	}
	const bool bStoryOwned = bStoryWaiting && !bStoryResultPendingBeforeOpen;

	// A free duel against someone you keep beating brings out their improved
	// deck.  Story duels name the deck they want, so they are left alone.
	if (!bStoryWaiting && DuelModeString.Equals(TEXT("free"), ESearchCase::IgnoreCase))
	{
		const UDAOpponentSubsystem* Opponents = GetGameInstance() ? GetGameInstance()->GetSubsystem<UDAOpponentSubsystem>() : nullptr;
		const UDAProfileSubsystem* Profile = GetGameInstance() ? GetGameInstance()->GetSubsystem<UDAProfileSubsystem>() : nullptr;
		const FDAOpponentDef* Opponent = Opponents ? Opponents->FindOpponent(DuelOpponentId) : nullptr;
		if (Opponent && Profile && Opponent->Decks.Contains(DuelOpponentDeckId))
		{
			DuelOpponentDeckId = Opponents->ResolveDeckFor(DuelOpponentId, Profile->GetCounters());
		}
	}

	// The result behind a rematch picker stays pending: backing out still has to
	// spend the duel's time and answer the story.
	// A brand-new picker supersedes the previous no-result state.
	bDeckSelectClosedWithoutResult = false;
	bDuelOpenedForStory = bStoryOwned;

	DuelMode = EDuelUiMode::DeckSelect;
	DeckSelectPage = 0;
	const UDADeckLogic* DeckLogic = GetGameInstance() ? GetGameInstance()->GetSubsystem<UDADeckLogic>() : nullptr;
	DeckSelectOptions = DeckLogic ? DeckLogic->GetDuelDeckOptions() : TArray<FDADuelDeckOption>();
	DuelEngine.Reset();
	DuelSelectedUid = 0;
	DuelTributeHandUid = 0;
	bDuelTributeSet = false;
	DuelTributeUids.Reset();
	DuelChoiceRequestId = 0;
	DuelChoicePage = 0;
	DuelChoiceSelected.Reset();
	DuelChoiceCardUids.Reset();
	DuelPileType = EDuelPileType::None;
	DuelMessage.Empty();
	DuelMessageTimer = 0.0f;
	bDuelResultWon = false;
	bDuelResultNotified = false;
	bDuelResultDraw = false;
	DuelResultTitle.Empty();
	DuelResultMessage.Empty();
	DuelResultToken.Reset();
	bDuelScenarioActive = false;
	bScenarioResultValid = false;
	DuelScenarioElapsed = 0.0f;
	DuelGiveUpTimer = 0.0f;
	DuelGoals.Reset();
	ScenarioDuelResult = FDAScenarioDuelResult();
	PlaySfx(TEXT("A_UIClick"), 0.9f);

	PlayerOwner = OwnerHUD.IsValid() ? OwnerHUD->GetOwningPlayerController() : nullptr;
	if (PlayerOwner)
	{
		PlayerOwner->bShowMouseCursor = true;
		PlayerOwner->SetInputMode(FInputModeGameAndUI());
	}
	if (ADAStudentCharacter* Student = PlayerOwner ? Cast<ADAStudentCharacter>(PlayerOwner->GetPawn()) : nullptr)
	{
		Student->SetDuelPose(true);
	}
	UE_LOG(LogDuelAcademyIsland, Verbose, TEXT("Duel deck select opened against %s."), *DuelOpponentName);
}

void FDADuelUI::RequestDuelBattlePhase()
{
	if (!DuelEngine)
	{
		return;
	}
	if (!DuelEngine->IsBattlePhaseAllowed())
	{
		DuelShowMessage(TEXT("The duelist who goes first cannot attack on the first turn."), FLinearColor(0.95f, 0.8f, 0.4f));
		return;
	}
	DuelEngine->EnterBattlePhase();
}

void FDADuelUI::ChooseDuelDeck(int32 OptionIndex)
{
	if (!DeckSelectOptions.IsValidIndex(OptionIndex) || !DeckSelectOptions[OptionIndex].Problem.IsEmpty())
	{
		PlayCue(OwnerHUD.Get(), EDASfx::Deny, 0.6f);
		return;
	}
	StartDuelWithDeck(FString(DeckSelectOptions[OptionIndex].Deck.Id));
}

void FDADuelUI::StartDuelWithDeck(const FString& DeckId)
{
	UCardDatabaseSubsystem* Cards = GetGameInstance() ? GetGameInstance()->GetSubsystem<UCardDatabaseSubsystem>() : nullptr;
	if (!Cards || !Cards->IsLoaded())
	{
		DuelShowMessage(TEXT("Card database is not loaded."));
		return;
	}

	DuelEngine = MakeUnique<FDuelEngine>(Cards, static_cast<int32>(FPlatformTime::Cycles()));
	DuelEngine->SetFirstTurn(EDuelFirstTurn::CoinToss);
	if (const UDAOpponentSubsystem* Opponents = GetGameInstance()->GetSubsystem<UDAOpponentSubsystem>())
	{
		DuelEngine->SetAiProfile(EDuelOwner::Opponent, Opponents->GetDuelAiProfileFor(DuelOpponentId));
	}
	DuelEngine->Start(DeckId, DuelOpponentDeckId, DuelOpponentName, DuelOpponentId);
	DuelEngine->SetDuelMode(DuelModeString);
	DuelMode = EDuelUiMode::Duel;
	DuelResultDpEarned = 0;
	DuelResultToken = FString::Printf(TEXT("duel:%s"), *FGuid::NewGuid().ToString(EGuidFormats::Digits));
	bDuelScenarioActive = false;
	bScenarioResultValid = false;
	DuelScenarioElapsed = 0.0f;
	DuelGiveUpTimer = 0.0f;
	DuelGoals.Reset();
	ScenarioDuelResult = FDAScenarioDuelResult();
	DuelSelectedUid = 0;
	DuelTributeHandUid = 0;
	bDuelTributeSet = false;
	DuelTributeUids.Reset();
	DuelChoiceRequestId = 0;
	DuelChoicePage = 0;
	DuelChoiceSelected.Reset();
	DuelChoiceCardUids.Reset();
	DuelPileType = EDuelPileType::None;
	DuelMessage.Empty();
	DuelMessageTimer = 0.0f;
	DuelAiTimer = 0.0f;
	bDuelResultWon = false;
	bDuelResultNotified = false;
	bDuelResultDraw = false;
	DuelIncomingEvents.Reset();
	DuelFx.Reset();
	DuelEventPumpTimer = 0.0f;
	DuelPlayerLpDisplay = 8000.0f;
	DuelOpponentLpDisplay = 8000.0f;
	DuelPlayerLpHit = 0.0f;
	DuelOpponentLpHit = 0.0f;
	DuelShakeTime = 0.0f;
	DuelShakeStrength = 0.0f;
	DuelFlashTime = 0.0f;
	DuelEventBannerTime = 0.0f;
	DuelEventBannerTitle.Empty();
	DuelEventBannerSubtitle.Empty();
	DuelIntroTime = 0.0f;
	DuelOpponentPortraitPulse = 0.0f;
	DuelPlayerPortraitPulse = 0.0f;
	DuelCutInCharacter.Empty();
	DuelCutInExpression.Empty();
	DuelCutInTitle.Empty();
	DuelCutInSubtitle.Empty();
	DuelCutInTime = 0.0f;
	DuelCutInAge = 0.0f;
	DuelCutInPriority = 0;
	DuelResultDelay = 0.0f;
	bDuelResultPending = false;
	bDuelPlayerLowLpWarned = false;
	bDuelOpponentLowLpWarned = false;
	DuelEventGap = 0.22f;
	bDuelEventsPrimed = true;
	bDuelAutoEndTurnDone = false;

	if (PlayerOwner)
	{
		PlayerOwner->bShowMouseCursor = true;
		PlayerOwner->SetInputMode(FInputModeGameAndUI());
	}
	const bool bPlayerFirst = DuelEngine->GetFirstSide() == EDuelOwner::Player;
	ShowBanner(DuelOpponentName.ToUpper(), bPlayerFirst ? TEXT("YOU GO FIRST") : TEXT("OPPONENT GOES FIRST"));
	ShowToast(bPlayerFirst
		? FString(TEXT("You won the coin toss. The first turn has no Battle Phase: Summon, Set and end your turn."))
		: FString::Printf(TEXT("%s won the coin toss and goes first."), *DuelOpponentName),
		FLinearColor(0.55f, 0.82f, 0.95f));
	PlaySfx(TEXT("A_DuelStart"), 0.8f);
	if (UDAMusicSubsystem* Music = UDAMusicSubsystem::Get(OwnerHUD.Get()))
	{
		Music->PlayCue(TEXT("BGM_Duel"), 0.8f);
	}
}

bool FDADuelUI::StartScenarioDuel(const FDuelScenario& Scenario, const FString& Mode, bool bInAwardDP, FString& OutError)
{
	OutError.Reset();
	if (IsOpen())
	{
		OutError = TEXT("A duel screen is already open.");
		return false;
	}
	UCardDatabaseSubsystem* Cards = GetGameInstance() ? GetGameInstance()->GetSubsystem<UCardDatabaseSubsystem>() : nullptr;
	if (!Cards || !Cards->IsLoaded())
	{
		OutError = TEXT("Card database is not loaded.");
		return false;
	}

	FDuelScenario ActiveScenario = Scenario;
	ActiveScenario.Mode = Mode.IsEmpty() ? TEXT("timed_puzzle") : Mode;
	if (ActiveScenario.OpponentName.IsEmpty() && !ActiveScenario.OpponentId.IsEmpty())
	{
		const UDAOpponentSubsystem* Opponents = GetGameInstance()->GetSubsystem<UDAOpponentSubsystem>();
		const FDAOpponentDef* Opponent = Opponents ? Opponents->FindOpponent(ActiveScenario.OpponentId) : nullptr;
		if (Opponent) ActiveScenario.OpponentName = Opponent->Name;
	}
	DuelEngine = MakeUnique<FDuelEngine>(Cards, Scenario.Seed != 0 ? Scenario.Seed : static_cast<int32>(FPlatformTime::Cycles()));
	if (!DuelEngine->StartScenario(ActiveScenario, OutError))
	{
		DuelEngine.Reset();
		return false;
	}

	DuelOpponentId = Scenario.Id.IsEmpty() ? TEXT("puzzle") : Scenario.Id;
	DuelOpponentName = !ActiveScenario.OpponentName.IsEmpty() ? ActiveScenario.OpponentName
		: Scenario.Name.IsEmpty() ? FString(TEXT("Puzzle Duelist")) : Scenario.Name;
	DuelOpponentDeckId = DuelOpponentId;
	DuelModeString = ActiveScenario.Mode;
	bDuelAwardDP = bInAwardDP;
	DuelMode = EDuelUiMode::Duel;
	DuelResultDpEarned = 0;
	DuelResultToken = FString::Printf(TEXT("scenario:%s:%s"), *DuelOpponentId,
		*FGuid::NewGuid().ToString(EGuidFormats::Digits));
	bStoryResultPending = false;
	bStoryResultWon = false;
	bStoryResultDraw = false;
	bDuelScenarioActive = true;
	bScenarioResultValid = false;
	DuelScenarioElapsed = 0.0f;
	DuelGiveUpTimer = 0.0f;
	DuelGoals.Reset();
	ScenarioDuelResult = FDAScenarioDuelResult();

	DuelSelectedUid = 0;
	DuelTributeHandUid = 0;
	bDuelTributeSet = false;
	DuelTributeUids.Reset();
	DuelChoiceRequestId = 0;
	DuelChoicePage = 0;
	DuelChoiceSelected.Reset();
	DuelChoiceCardUids.Reset();
	DuelPileType = EDuelPileType::None;
	DuelMessage.Empty();
	DuelMessageTimer = 0.0f;
	DuelAiTimer = 0.0f;
	bDuelResultWon = false;
	bDuelResultNotified = false;
	bDuelResultDraw = false;
	DuelResultTitle.Empty();
	DuelResultMessage.Empty();
	DuelIncomingEvents.Reset();
	DuelFx.Reset();
	DuelEventPumpTimer = 0.0f;
	DuelPlayerLpDisplay = static_cast<float>(Scenario.PlayerLp);
	DuelOpponentLpDisplay = static_cast<float>(Scenario.OpponentLp);
	DuelPlayerLpHit = 0.0f;
	DuelOpponentLpHit = 0.0f;
	DuelShakeTime = 0.0f;
	DuelShakeStrength = 0.0f;
	DuelFlashTime = 0.0f;
	DuelEventBannerTime = 0.0f;
	DuelEventBannerTitle.Empty();
	DuelEventBannerSubtitle.Empty();
	DuelIntroTime = 0.0f;
	DuelOpponentPortraitPulse = 0.0f;
	DuelPlayerPortraitPulse = 0.0f;
	DuelCutInCharacter.Empty();
	DuelCutInExpression.Empty();
	DuelCutInTitle.Empty();
	DuelCutInSubtitle.Empty();
	DuelCutInTime = 0.0f;
	DuelCutInAge = 0.0f;
	DuelCutInPriority = 0;
	DuelResultDelay = 0.0f;
	bDuelResultPending = false;
	bDuelPlayerLowLpWarned = false;
	bDuelOpponentLowLpWarned = false;
	DuelEventGap = 0.22f;
	bDuelEventsPrimed = true;
	bDuelAutoEndTurnDone = false;

	PlayerOwner = OwnerHUD.IsValid() ? OwnerHUD->GetOwningPlayerController() : nullptr;
	if (PlayerOwner)
	{
		PlayerOwner->bShowMouseCursor = true;
		PlayerOwner->SetInputMode(FInputModeGameAndUI());
	}
	ShowBanner(Scenario.Name.IsEmpty() ? DuelOpponentName.ToUpper() : Scenario.Name.ToUpper(), TEXT("TIMED DUEL"));
	ShowToast(IsTimedDuel() ? TEXT("Win this turn, before the clock runs out.") : TEXT("Win before the turn or time limit expires."),
		FLinearColor(0.55f, 0.82f, 0.95f));
	PlaySfx(TEXT("A_DuelStart"), 0.8f);
	if (UDAMusicSubsystem* Music = UDAMusicSubsystem::Get(OwnerHUD.Get()))
	{
		Music->PlayCue(TEXT("BGM_Duel"), 0.8f);
	}
	return true;
}

bool FDADuelUI::StartPracticalDuel(const FString& OpponentId, const FString& OpponentName, const FString& OpponentDeckId,
	const FString& PlayerDeckId, int32 TurnLimit, float TimeLimitSeconds, const TArray<FDADuelGoal>& Goals, FString& OutError)
{
	OutError.Reset();
	if (IsOpen())
	{
		OutError = TEXT("A duel screen is already open.");
		return false;
	}
	UCardDatabaseSubsystem* Cards = GetGameInstance() ? GetGameInstance()->GetSubsystem<UCardDatabaseSubsystem>() : nullptr;
	if (!Cards || !Cards->IsLoaded())
	{
		OutError = TEXT("Card database is not loaded.");
		return false;
	}
	if (!Cards->FindDeck(PlayerDeckId) || !Cards->FindDeck(OpponentDeckId))
	{
		OutError = TEXT("A Deck for the practical duel is missing.");
		return false;
	}

	PlayerOwner = OwnerHUD.IsValid() ? OwnerHUD->GetOwningPlayerController() : nullptr;
	DuelOpponentId = OpponentId;
	DuelOpponentName = OpponentName;
	DuelOpponentDeckId = OpponentDeckId;
	DuelModeString = TEXT("exam_practical");
	bDuelAwardDP = false;
	bDuelOpenedForStory = false;
	DuelResultTitle.Empty();
	DuelResultMessage.Empty();
	StartDuelWithDeck(PlayerDeckId);
	if (DuelMode != EDuelUiMode::Duel || !DuelEngine)
	{
		OutError = TEXT("The practical duel could not start.");
		return false;
	}
	DuelEngine->SetDuelLimits(TurnLimit, TimeLimitSeconds);
	DuelGoals = Goals;
	bDuelScenarioActive = true;
	return true;
}

bool FDADuelUI::ConsumeScenarioDuelResult(FDAScenarioDuelResult& OutResult)
{
	if (!bScenarioResultValid)
	{
		return false;
	}
	OutResult = ScenarioDuelResult;
	bScenarioResultValid = false;
	return true;
}

void FDADuelUI::AbortScenarioDuel()
{
	if (!bDuelScenarioActive)
	{
		return;
	}
	if (!bScenarioResultValid)
	{
		ScenarioDuelResult = FDAScenarioDuelResult();
		ScenarioDuelResult.bSolved = false;
		ScenarioDuelResult.TurnsUsed = DuelEngine ? DuelEngine->GetScenarioPlayerTurnsTaken() : 0;
		ScenarioDuelResult.SecondsUsed = DuelScenarioElapsed;
		ScenarioDuelResult.ScenarioId = DuelEngine ? DuelEngine->GetActiveScenario().Id : DuelOpponentId;
		ScenarioDuelResult.EndReason = TEXT("The exam duel was cancelled.");
		ScenarioDuelResult.Stats = DuelEngine ? DuelEngine->GetResultStats() : FDuelResultStats();
		bScenarioResultValid = true;
	}
	CloseDuel();
}

void FDADuelUI::CloseDuel()
{
	const bool bWasOpen = DuelMode != EDuelUiMode::None;
	// Pinned contract #1: fold the session's outcome into the public flag
	// before the mode is torn down. A second, already-closed call must not
	// clobber a flag the story has not consumed yet.
	if (DuelMode != EDuelUiMode::None)
	{
		bDeckSelectClosedWithoutResult = ComputeStoryDuelClosedWithoutResult(
			bDuelOpenedForStory, bStoryResultPending, true);
		bDuelOpenedForStory = false;
	}

	// An exam duel answers the exam screen, never a story duel that is waiting.
	const bool bNotifyStory = bStoryResultPending && !bDuelScenarioActive;
	const bool bStoryWon = bStoryResultWon;
	const bool bStoryDraw = bStoryResultDraw;
	bStoryResultPending = false;
	// Day flow: a duel that recorded a result spends a third of the school
	// day. Puzzle/exam scenarios keep their own clock (captured before the
	// scenario state is torn down below).
	const bool bSpendDuelTime = bNotifyStory;
	const FString TimedDuelMode = DuelModeString;

	// A scenario closed before its result screen still produces one terminal
	// result; the exam path turns it into a failed timed section.
	if (bDuelScenarioActive && !bScenarioResultValid && DuelMode != EDuelUiMode::Result)
	{
		ScenarioDuelResult = FDAScenarioDuelResult();
		ScenarioDuelResult.bSolved = false;
		ScenarioDuelResult.TurnsUsed = DuelEngine ? DuelEngine->GetScenarioPlayerTurnsTaken() : 0;
		ScenarioDuelResult.SecondsUsed = DuelScenarioElapsed;
		ScenarioDuelResult.ScenarioId = DuelEngine ? DuelEngine->GetActiveScenario().Id : DuelOpponentId;
		ScenarioDuelResult.EndReason = TEXT("The duel was closed before a result.");
		ScenarioDuelResult.Stats = DuelEngine ? DuelEngine->GetResultStats() : FDuelResultStats();
		bScenarioResultValid = true;
	}
	bDuelScenarioActive = false;

	if (DuelMode != EDuelUiMode::None)
	{
		PlaySfx(TEXT("A_UIClick"), 0.85f);
	}
	if (!DuelResultMessage.IsEmpty())
	{
		if (UDAIslandSubsystem* Sub = UDAIslandSubsystem::Get(OwnerHUD.Get()))
		{
			FDAMessage Msg;
			Msg.Title = DuelResultTitle;
			Msg.Body = DuelResultMessage;
			Msg.Accent = DuelResultColor;
			Msg.Duration = 8.0f;
			Sub->PushMessage(Msg);
		}
		DuelResultTitle.Empty();
		DuelResultMessage.Empty();
	}
	DuelMode = EDuelUiMode::None;
	if (bWasOpen)
	{
		if (UDAMusicSubsystem* Music = UDAMusicSubsystem::Get(OwnerHUD.Get()))
		{
			Music->SetAutoMode(1.25f);
		}
	}
	DuelEngine.Reset();
	DuelHitTargets.Reset();
	DuelPileType = EDuelPileType::None;
	DuelSelectedUid = 0;
	DuelTributeHandUid = 0;
	bDuelTributeSet = false;
	DuelTributeUids.Reset();
	DuelChoiceRequestId = 0;
	DuelChoicePage = 0;
	DuelChoiceSelected.Reset();
	DuelChoiceCardUids.Reset();
	DuelMessage.Empty();
	DuelIncomingEvents.Reset();
	DuelFx.Reset();
	DuelEventBannerTime = 0.0f;
	DuelFlashTime = 0.0f;
	DuelShakeTime = 0.0f;
	DuelCutInTime = 0.0f;
	DuelCutInPriority = 0;
	DuelResultDelay = 0.0f;
	bDuelResultPending = false;
	bDuelEventsPrimed = false;
	bDuelAutoEndTurnDone = false;
	if (ADAStudentCharacter* Student = PlayerOwner ? Cast<ADAStudentCharacter>(PlayerOwner->GetPawn()) : nullptr)
	{
		Student->SetDuelPose(false);
	}
	if (PlayerOwner)
	{
		PlayerOwner->SetInputMode(FInputModeGameOnly());
		PlayerOwner->bShowMouseCursor = false;
	}

	// Spend the duel's time first so a resumed story scene (and any event it
	// chains into) sees the new period. Inside a story event the date never
	// rolls over mid-scene; the story defers that to the event's end.
	if (bSpendDuelTime)
	{
		if (UDAStorySubsystem* Story = UDAStorySubsystem::Get(OwnerHUD.Get()))
		{
			Story->NotifyDuelTimeSpent(TimedDuelMode);
		}
	}

	// Advance a pending story duel only after the result screen is dismissed,
	// so the next dialogue cannot open behind the duel result overlay.
	if (bNotifyStory)
	{
		if (UDAStorySubsystem* Story = UDAStorySubsystem::Get(OwnerHUD.Get()))
		{
			if (Story->HasPendingDuel())
			{
				Story->NotifyDuelResult(bStoryWon, bStoryDraw);
			}
		}
	}
}

void FDADuelUI::Update(float DeltaSeconds)
{
	UpdateDuel(DeltaSeconds);
}

void FDADuelUI::DebugAutoPlayOpening()
{
	if (!DuelEngine || DuelMode != EDuelUiMode::Duel)
	{
		return;
	}
	for (const FDuelCard& Card : DuelEngine->GetSide(EDuelOwner::Player).Hand)
	{
		if (Card.IsMonster() && DuelEngine->GetEffectiveLevel(Card) <= 4 && DuelEngine->GetRequiredTributes(Card.Uid) == 0)
		{
			HandleDuelHit(TEXT("summon"), Card.Uid);
			break;
		}
	}
}

void FDADuelUI::DebugSelectFirstHandCard()
{
	if (!DuelEngine || DuelMode != EDuelUiMode::Duel)
	{
		return;
	}
	const FDuelSide& Player = DuelEngine->GetSide(EDuelOwner::Player);
	if (Player.Hand.Num() > 0)
	{
		HandleDuelHit(TEXT("select"), Player.Hand[0].Uid);
	}
}

void FDADuelUI::DebugFinishDuelWin()
{
	if (DuelEngine && DuelMode == EDuelUiMode::Duel)
	{
		DuelEngine->DebugFinishDuel(true);
	}
}

void FDADuelUI::DebugOpenEquipChoice()
{
	UCardDatabaseSubsystem* Cards = GetGameInstance() ? GetGameInstance()->GetSubsystem<UCardDatabaseSubsystem>() : nullptr;
	if (!Cards || !Cards->IsLoaded())
	{
		return;
	}

	FDuelScenario Scenario;
	Scenario.Id = TEXT("UI_EQUIP_CHOICE");
	Scenario.Name = TEXT("Equip Target Choice");
	Scenario.PlayerLp = 8000;
	Scenario.OpponentLp = 8000;
	Scenario.PlayerDeck = TArray<int32>{ 1, 2, 3, 4, 5, 6 };
	Scenario.OpponentDeck = TArray<int32>{ 7, 8, 9, 10, 11, 12 };
	Scenario.PlayerHand = TArray<int32>{ 117 };
	Scenario.bPlayerGoesFirst = true;
	Scenario.bDrawOnFirstTurn = false;

	auto AddMonster = [](TArray<FDuelScenarioCard>& Field, int32 CardId, int32 ZoneIndex)
	{
		FDuelScenarioCard Card;
		Card.CardId = CardId;
		Card.Zone = EDuelZone::Monster;
		Card.ZoneIndex = ZoneIndex;
		Field.Add(Card);
	};
	AddMonster(Scenario.PlayerField, 9, 0);
	AddMonster(Scenario.PlayerField, 9, 1);
	AddMonster(Scenario.OpponentField, 9, 0);

	DuelEngine = MakeUnique<FDuelEngine>(Cards, static_cast<int32>(FPlatformTime::Cycles()));
	FString Error;
	if (!DuelEngine->StartScenario(Scenario, Error))
	{
		DuelShowMessage(Error);
		DuelEngine.Reset();
		return;
	}

	DuelMode = EDuelUiMode::Duel;
	DuelSelectedUid = 0;
	DuelTributeHandUid = 0;
	bDuelTributeSet = false;
	DuelTributeUids.Reset();
	DuelChoiceRequestId = 0;
	DuelChoicePage = 0;
	DuelChoiceSelected.Reset();
	DuelChoiceCardUids.Reset();
	DuelPileType = EDuelPileType::None;
	DuelMessage.Empty();
	DuelMessageTimer = 0.0f;
	DuelAiTimer = 0.0f;
	DuelIncomingEvents.Reset();
	DuelFx.Reset();
	DuelEventPumpTimer = 0.0f;
	DuelPlayerLpDisplay = 8000.0f;
	DuelOpponentLpDisplay = 8000.0f;
	DuelEventBannerTime = 0.0f;
	DuelCutInTime = 0.0f;
	DuelCutInPriority = 0;
	DuelIntroTime = 3.0f;
	bDuelEventsPrimed = true;
	bDuelResultPending = false;

	int32 SpellUid = 0;
	for (const FDuelCard& Card : DuelEngine->GetSide(EDuelOwner::Player).Hand)
	{
		if (Card.Data.Id == 117)
		{
			SpellUid = Card.Uid;
			break;
		}
	}
	if (SpellUid != 0)
	{
		FString ActivateError;
		if (!DuelEngine->ActivateSpell(SpellUid, ActivateError))
		{
			DuelShowMessage(ActivateError);
		}
	}

	if (PlayerOwner)
	{
		PlayerOwner->bShowMouseCursor = true;
		PlayerOwner->SetInputMode(FInputModeGameAndUI());
	}
}

void FDADuelUI::Draw(UCanvas* InCanvas)
{
	if (!InCanvas || DuelMode == EDuelUiMode::None)
	{
		return;
	}
	Canvas = InCanvas;
	DuelScale = FMath::Min(Canvas->ClipX / 1600.0f, Canvas->ClipY / 900.0f);
	DuelOffsetX = (Canvas->ClipX - 1600.0f * DuelScale) * 0.5f;
	DuelOffsetY = (Canvas->ClipY - 900.0f * DuelScale) * 0.5f;
	DuelHitTargets.Reset();
	DrawDuel();
}

// ---------------------------------------------------------------------------
// Ported duel presentation
// ---------------------------------------------------------------------------

void FDADuelUI::DrawPanel(float X, float Y, float Width, float Height, const FLinearColor& Fill, const FLinearColor& Border)
{
	DrawRect(Border, X, Y, Width, Height);
	DrawRect(Fill, X + 1.0f, Y + 1.0f, Width - 2.0f, Height - 2.0f);
}

bool FDADuelUI::IsDuelHoverRect(float X, float Y, float W, float H) const
{
	return DuelMousePosition.X >= DX(X) && DuelMousePosition.X <= DX(X + W)
		&& DuelMousePosition.Y >= DY(Y) && DuelMousePosition.Y <= DY(Y + H);
}

float FDADuelUI::DuelTextScale(float Scale) const
{
	return DuelMode == EDuelUiMode::None ? Scale : Scale * DuelTextBoost;
}

void FDADuelUI::DrawShadowText(const FString& Text, float X, float Y, UFont* Font, float Scale,
	const FLinearColor& Color, bool bCenter, bool bApplyDuelBoost)
{
	UFont* UseFont = Font ? Font : GetFont(false);
	if (!UseFont)
	{
		return;
	}
	if (bApplyDuelBoost)
	{
		Scale = DuelTextScale(Scale);
	}
	float TextW = 0.0f;
	float TextH = 0.0f;
	GetTextSize(Text, TextW, TextH, UseFont, Scale);
	const float DrawX = bCenter ? X - TextW * 0.5f : X;
	const bool bDuel = DuelMode != EDuelUiMode::None;
	if (bDuel)
	{
		// A four-way dark outline keeps small rules text legible on top of
		// card scans and coloured panels, where a single drop shadow is not
		// enough at this type size.
		const float Outline = FMath::Max(1.0f, Scale * 0.06f);
		const FLinearColor Edge(0.0f, 0.0f, 0.0f, Color.A * 0.9f);
		DrawText(Text, Edge, DrawX - Outline, Y, UseFont, Scale);
		DrawText(Text, Edge, DrawX + Outline, Y, UseFont, Scale);
		DrawText(Text, Edge, DrawX, Y - Outline, UseFont, Scale);
		DrawText(Text, Edge, DrawX, Y + Outline, UseFont, Scale);
	}
	DrawText(Text, FLinearColor(0.0f, 0.0f, 0.0f, Color.A * 0.78f), DrawX + 1.5f, Y + 2.5f, UseFont, Scale);
	DrawText(Text, Color, DrawX, Y, UseFont, Scale);
}

void FDADuelUI::DrawShadowText(const FString& Text, const FLinearColor& Color, float X, float Y,
	UFont* Font, float Scale, bool bCenter, bool bApplyDuelBoost)
{
	DrawShadowText(Text, X, Y, Font, Scale, Color, bCenter, bApplyDuelBoost);
}

float FDADuelUI::DrawWrappedText(const FString& Text, float X, float Y, float MaxWidth, UFont* Font,
	float Scale, const FLinearColor& Color, float LineSpacing, int32 MaxLines, bool bCenter)
{
	UFont* UseFont = Font ? Font : GetFont(false);
	if (!UseFont)
	{
		return Y;
	}
	const float EffectiveScale = DuelTextScale(Scale);
	TArray<FString> Words;
	Text.ParseIntoArrayWS(Words);
	TArray<FString> Lines;
	FString CurrentLine;
	float Width = 0.0f;
	float LineHeight = 18.0f;
	GetTextSize(TEXT("Ag"), Width, LineHeight, UseFont, EffectiveScale);
	for (const FString& Word : Words)
	{
		const FString Candidate = CurrentLine.IsEmpty() ? Word : CurrentLine + TEXT(" ") + Word;
		float Height = 0.0f;
		GetTextSize(Candidate, Width, Height, UseFont, EffectiveScale);
		if (!CurrentLine.IsEmpty() && Width > MaxWidth)
		{
			Lines.Add(CurrentLine);
			CurrentLine = Word;
		}
		else
		{
			CurrentLine = Candidate;
		}
	}
	if (!CurrentLine.IsEmpty())
	{
		Lines.Add(CurrentLine);
	}
	if (MaxLines > 0 && Lines.Num() > MaxLines)
	{
		// Say that there is more, without running past the edge.
		Lines.SetNum(MaxLines);
		FString& Last = Lines[MaxLines - 1];
		float Height = 0.0f;
		GetTextSize(Last + TEXT("..."), Width, Height, UseFont, EffectiveScale);
		while (Last.Len() > 1 && Width > MaxWidth)
		{
			Last = Last.Left(Last.Len() - 1).TrimEnd();
			GetTextSize(Last + TEXT("..."), Width, Height, UseFont, EffectiveScale);
		}
		Last += TEXT("...");
	}
	for (const FString& Line : Lines)
	{
		DrawShadowText(Line, X, Y, UseFont, EffectiveScale, Color, bCenter, false);
		Y += LineHeight + LineSpacing;
	}
	return Y;
}

// ---------------------------------------------------------------------------
// Duel flow
// ---------------------------------------------------------------------------

bool FDADuelUI::IsDuelPresentationActive() const
{
	return DuelCutInTime > 0.0f || DuelEventBannerTime > 0.0f
		|| DuelIncomingEvents.Num() > 0 || DuelFx.Num() > 0;
}

bool FDADuelUI::IsDuelResponseHoldActive() const
{
	if (!DuelEngine)
	{
		return false;
	}
	const FDuelChoiceRequest* Head = DuelEngine->GetPendingChoice();
	// Never hold longer than a few seconds, even if a long reel is queued.
	return Head && Head->Side == EDuelOwner::Player && Head->Type == EDuelChoiceType::ChainResponse
		&& DuelResponseHoldTime < 3.0f && IsDuelPresentationActive();
}

void FDADuelUI::UpdateDuel(float DeltaSeconds)
{
	if (DuelMode == EDuelUiMode::None)
	{
		return;
	}

	if (PlayerOwner)
	{
		float MouseX = 0.0f;
		float MouseY = 0.0f;
		if (PlayerOwner->GetMousePosition(MouseX, MouseY))
		{
			DuelMousePosition = FVector2D(MouseX, MouseY);
		}
	}

	if (DuelMessageTimer > 0.0f)
	{
		DuelMessageTimer = FMath::Max(0.0f, DuelMessageTimer - DeltaSeconds);
		if (DuelEngine && DuelMessageTurn != DuelEngine->GetTurnNumber())
		{
			DuelMessageTimer = 0.0f;
		}
	}

	// Soft hover tick when the pointer moves onto a different duel control.
	// Hit targets are built by DrawHUD, so this reads the previous frame's list.
	{
		FString HoverAction;
		int32 HoverValue = 0;
		for (int32 Index = DuelHitTargets.Num() - 1; Index >= 0; --Index)
		{
			const FDuelHitTarget& Hit = DuelHitTargets[Index];
			if (Hit.Contains(DuelMousePosition))
			{
				HoverAction = Hit.Action;
				HoverValue = Hit.Value;
				break;
			}
		}
		DuelHoverCooldown = FMath::Max(0.0f, DuelHoverCooldown - DeltaSeconds);
		const bool bChanged = HoverAction != DuelHoverAction || HoverValue != DuelHoverValue;
		if (bChanged && DuelHoverCooldown <= 0.0f && !HoverAction.IsEmpty())
		{
			PlayCue(OwnerHUD.Get(), EDASfx::UiHover, 0.7f, 1.0f + 0.06f * FMath::FRand());
			DuelHoverCooldown = 0.07f;
		}
		DuelHoverAction = HoverAction;
		DuelHoverValue = HoverValue;
	}

	UpdateDuelVisuals(DeltaSeconds);
	if (DuelEngine)
	{
		// The single-player UI owns all player input, so an opponent-side
		// question can never be answered manually.  Drain it even if the
		// engine's auto-answer flag was switched off by a debug caller.
		const FDuelChoiceRequest* Head = DuelEngine->GetPendingChoice();
		if (Head && Head->Side == EDuelOwner::Opponent)
		{
			FString AutoError;
			DuelEngine->AutoAnswerPendingChoice(&AutoError);
		}
	}
	RefreshDuelChoiceState();
	if (DuelEngine)
	{
		const FDuelChoiceRequest* Head = DuelEngine->GetPendingChoice();
		if (Head && Head->Side == EDuelOwner::Player && Head->Type == EDuelChoiceType::ChainResponse)
		{
			DuelResponseHoldTime += FMath::Max(0.0f, DeltaSeconds);
		}
		else
		{
			DuelResponseHoldTime = 0.0f;
		}
	}
	if (DuelEngine && DuelEngine->HasPendingChoice() && DuelPileType != EDuelPileType::None)
	{
		DuelPileType = EDuelPileType::None;
	}

	// Fixed scenarios own their own clocks; the rules engine does not advance
	// time itself, so the live board is the only place the limit can fire.
	// The clock is the player's: it rests while the board plays an animation
	// and while the opponent thinks.
	DuelGiveUpTimer = FMath::Max(0.0f, DuelGiveUpTimer - DeltaSeconds);
	if (bDuelScenarioActive && DuelMode == EDuelUiMode::Duel && DuelEngine && !DuelEngine->HasWinner()
		&& !IsDuelPresentationActive() && !DuelEngine->IsAwaitingAi())
	{
		DuelScenarioElapsed += FMath::Max(0.0f, DeltaSeconds);
		DuelEngine->CheckScenarioTimeout(DuelScenarioElapsed);
	}

	if (DuelMode == EDuelUiMode::Duel && DuelEngine)
	{
		if (DuelEngine->HasWinner())
		{
			// Let the final attack, damage number, and win cut-in finish before
			// covering the board with the result card.
			if (!bDuelResultPending)
			{
				bDuelResultPending = true;
				DuelResultDelay = 3.2f;
			}
			DuelResultDelay = FMath::Max(0.0f, DuelResultDelay - DeltaSeconds);

			// This branch returns before the shared presentation-skip block, so
			// honour the skip hint here as well.  Clicking a cut-in is a skip
			// target too, but the hit list is owned by Draw.
			if (IsDuelPresentationActive() && PlayerOwner)
			{
				bool bSkipRequested = PlayerOwner->WasInputKeyJustPressed(EKeys::SpaceBar)
					|| PlayerOwner->WasInputKeyJustPressed(EKeys::RightMouseButton);
				if (!bSkipRequested && PlayerOwner->WasInputKeyJustPressed(EKeys::LeftMouseButton))
				{
					float MouseX = 0.0f;
					float MouseY = 0.0f;
					if (PlayerOwner->GetMousePosition(MouseX, MouseY))
					{
						const FVector2D Mouse(MouseX, MouseY);
						for (int32 I = DuelHitTargets.Num() - 1; I >= 0; --I)
						{
							const FDuelHitTarget& Hit = DuelHitTargets[I];
							if (Hit.Action == TEXT("skipfx") && Hit.Contains(Mouse))
							{
								bSkipRequested = true;
								break;
							}
						}
					}
				}
				if (bSkipRequested)
				{
					SkipDuelPresentation();
				}
			}

			const bool bReelIdle = DuelIncomingEvents.Num() == 0 && DuelFx.Num() == 0;
			if (DuelResultDelay <= 0.0f || (bReelIdle && DuelResultDelay < 1.0f))
			{
				DuelMode = EDuelUiMode::Result;
				bDuelResultDraw = DuelEngine->GetResultStats().bDraw;
				bDuelResultWon = !bDuelResultDraw && DuelEngine->GetWinner() == EDuelOwner::Player;
				bDuelResultNotified = false;
				DuelResultEnterTime = GetWorld() ? GetWorld()->GetTimeSeconds() : 0.0f;
				DuelSelectedUid = 0;
				DuelTributeHandUid = 0;
				bDuelTributeSet = false;
			}
			return;
		}

		// Debug aid for clean animation screenshots: let the opening hand settle,
		// then end the first turn so the AI event reel is on screen at capture time.
		if (!bDuelAutoEndTurnDone && DuelIntroTime > 1.35f
			&& FParse::Param(FCommandLine::Get(), TEXT("DADuelAutoEndTurn"))
			&& DuelEngine->IsPlayerTurn())
		{
			bDuelAutoEndTurnDone = true;
			DuelEngine->EndTurn();
		}

		if (DuelEngine->IsAwaitingAi())
		{
			if (DuelAiTimer <= 0.0f)
			{
				DuelAiTimer = 0.9f;
			}
			DuelAiTimer -= DeltaSeconds;
			if (DuelAiTimer <= 0.0f)
			{
				DuelAiTimer = 0.0f;
				DuelEngine->RunOpponentTurn();
				UE_LOG(LogDuelAcademyIsland, Verbose, TEXT("DUELAI %s"), *DuelEngine->GetLastAiMessage());
			}
		}
		else
		{
			DuelAiTimer = 0.0f;
		}
	}

	if (DuelMode == EDuelUiMode::Result && !bDuelResultNotified)
	{
		NotifyDuelFinished(bDuelResultWon);
		bDuelResultNotified = true;
	}

	if (PlayerOwner && PlayerOwner->WasInputKeyJustPressed(EKeys::LeftMouseButton))
	{
		float MouseX = 0.0f;
		float MouseY = 0.0f;
		const bool bHasMouse = PlayerOwner->GetMousePosition(MouseX, MouseY);
		UE_LOG(LogDuelAcademyIsland, Verbose, TEXT("DUELMBDOWN hasMouse=%d mouse=%.0f,%.0f hits=%d"), bHasMouse ? 1 : 0, MouseX, MouseY, DuelHitTargets.Num());
		if (bHasMouse)
		{
			for (int32 I = DuelHitTargets.Num() - 1; I >= 0; --I)
			{
				const FDuelHitTarget& Hit = DuelHitTargets[I];
				if (Hit.Contains(FVector2D(MouseX, MouseY)))
				{
					HandleDuelHit(Hit.Action, Hit.Value, Hit.Payload);
					break;
				}
			}
		}
	}

	if (DuelMode == EDuelUiMode::DeckSelect)
	{
		if (PlayerOwner)
		{
			UCardDatabaseSubsystem* Cards = GetGameInstance() ? GetGameInstance()->GetSubsystem<UCardDatabaseSubsystem>() : nullptr;
			if (Cards && DeckSelectOptions.Num() > 0)
			{
				const TArray<FDADuelDeckOption>& Decks = DeckSelectOptions;
				// U4: the picker paginates beyond one row of panels; number keys
				// address the decks visible on the current page only.
				const int32 PageCount = DeckSelectPageCount(Decks.Num());
				DeckSelectPage = FMath::Clamp(DeckSelectPage, 0, PageCount - 1);
				const int32 FirstDeck = DeckSelectPageFirstDeck(DeckSelectPage);
				const int32 PageDeckCount = FMath::Min(DeckSelectPageSize, Decks.Num() - FirstDeck);
				static const FKey DeckNumberKeys[6] = { EKeys::One, EKeys::Two, EKeys::Three, EKeys::Four,
					EKeys::Five, EKeys::Six };
				for (int32 Slot = 0; Slot < PageDeckCount; ++Slot)
				{
					const int32 DeckIndex = FirstDeck + Slot;
					if (Decks.IsValidIndex(DeckIndex)
						&& PlayerOwner->WasInputKeyJustPressed(DeckNumberKeys[Slot]))
					{
						ChooseDuelDeck(DeckIndex);
						break;
					}
				}
			}
			if (PlayerOwner->WasInputKeyJustPressed(EKeys::Escape))
			{
				CloseDuel();
			}
		}
	}
	else if (DuelMode == EDuelUiMode::Duel && PlayerOwner)
	{
		const FDuelChoiceRequest* PendingChoice = DuelEngine ? DuelEngine->GetPendingChoice() : nullptr;
		const bool bResponseHold = IsDuelResponseHoldActive();
		// While a response window waits for its reel, the question is not on
		// screen yet; the only input is skipping the presentation.
		const bool bChoicePending = PendingChoice != nullptr && PendingChoice->Side == EDuelOwner::Player
			&& !bResponseHold;

		const bool bPresentationActive = IsDuelPresentationActive();
		if (!bChoicePending && bPresentationActive
			&& (PlayerOwner->WasInputKeyJustPressed(EKeys::SpaceBar)
				|| PlayerOwner->WasInputKeyJustPressed(EKeys::RightMouseButton)))
		{
			SkipDuelPresentation();
		}

		if (PlayerOwner->WasInputKeyJustPressed(EKeys::Escape))
		{
			if (bChoicePending)
			{
				if (PendingChoice->bCancellable)
				{
					FString ChoiceError;
					if (DuelEngine->CancelChoice(PendingChoice->RequestId, ChoiceError))
					{
						DuelChoiceRequestId = 0;
						DuelChoicePage = 0;
						DuelChoiceSelected.Reset();
						DuelChoiceCardUids.Reset();
						DuelEventPumpTimer = 0.0f;
					}
					else if (!ChoiceError.IsEmpty())
					{
						DuelShowMessage(ChoiceError);
					}
				}
				else
				{
					DuelShowMessage(TEXT("Choose an option to continue the duel."),
						FLinearColor(0.95f, 0.78f, 0.40f));
				}
			}
			else if (bResponseHold) SkipDuelPresentation();
			else if (DuelPileType != EDuelPileType::None) DuelPileType = EDuelPileType::None;
			else if (IsDuelTributeMode()) DuelCancelTribute();
			else DuelSelectedUid = 0;
		}

		if (bChoicePending && PlayerOwner->WasInputKeyJustPressed(EKeys::Enter))
		{
			SubmitDuelChoice();
		}
		if (bChoicePending && PendingChoice)
		{
			static const FKey NumberKeys[8] = { EKeys::One, EKeys::Two, EKeys::Three, EKeys::Four,
				EKeys::Five, EKeys::Six, EKeys::Seven, EKeys::Eight };
			const int32 FirstVisible = DuelChoicePage * 8;
			for (int32 Index = 0; Index < 8; ++Index)
			{
				const int32 OptionIndex = FirstVisible + Index;
				if (OptionIndex >= PendingChoice->Options.Num())
				{
					break;
				}
				if (PlayerOwner->WasInputKeyJustPressed(NumberKeys[Index]))
				{
					HandleDuelChoiceOption(PendingChoice->Options[OptionIndex].Id);
					break;
				}
			}
		}

		if (DuelEngine && !bChoicePending && DuelEngine->IsPlayerTurn() && !DuelEngine->IsAwaitingAi())
		{
			if (PlayerOwner->WasInputKeyJustPressed(EKeys::B))
			{
				RequestDuelBattlePhase();
			}
			if (PlayerOwner->WasInputKeyJustPressed(EKeys::N) || PlayerOwner->WasInputKeyJustPressed(EKeys::End))
			{
				UE_LOG(LogDuelAcademyIsland, Verbose, TEXT("DUELKEY end-turn"));
				RequestDuelEndTurn();
			}
		}
	}
	else if (DuelMode == EDuelUiMode::Result && PlayerOwner)
	{
		const bool bConfirm = PlayerOwner->WasInputKeyJustPressed(EKeys::Enter)
			|| PlayerOwner->WasInputKeyJustPressed(EKeys::SpaceBar);
		if (bDuelScenarioActive)
		{
			// Scenario duels belong to their caller (exam); there is no rematch
			// picker, and any confirm/back dismisses the result for the caller.
			if (bConfirm || PlayerOwner->WasInputKeyJustPressed(EKeys::Escape))
			{
				CloseDuel();
			}
		}
		else
		{
			if (bConfirm)
			{
				OpenDeckSelect(DuelOpponentId, DuelOpponentName, DuelOpponentDeckId, DuelModeString, bDuelAwardDP);
			}
			if (PlayerOwner->WasInputKeyJustPressed(EKeys::Escape))
			{
				CloseDuel();
			}
		}
	}
}

// ---------------------------------------------------------------------------
// Duel animation feed
// ---------------------------------------------------------------------------

void FDADuelUI::PumpDuelVisualEvents(float DeltaSeconds)
{
	if (!DuelEngine)
	{
		return;
	}

	TArray<FDuelVisualEvent> NewEvents;
	DuelEngine->ConsumeVisualEvents(NewEvents);
	if (NewEvents.Num() > 0)
	{
		DuelIncomingEvents.Append(NewEvents);
	}

	// Hold the presentation reel while the duel is waiting for an answer.  A
	// card flight or banner playing under the choice panel made the target
	// frames drift away from the cards and stole focus from the question.
	// A response window is the exception: the attack/summon/activation it
	// answers plays first, and the question appears once the reel is idle.
	if (DuelEngine->HasPendingChoice() && !IsDuelResponseHoldActive())
	{
		return;
	}

	DuelEventPumpTimer -= DeltaSeconds;
	if (DuelEventPumpTimer > 0.0f || DuelIncomingEvents.Num() == 0)
	{
		return;
	}

	SpawnDuelFx(DuelIncomingEvents[0]);
	DuelIncomingEvents.RemoveAt(0);
	// Drain a backlog faster instead of making the player watch older beats
	// while the rules state has already moved on.
	DuelEventPumpTimer = FMath::Clamp(0.22f - DuelIncomingEvents.Num() * 0.018f, 0.07f, 0.22f);
}

void FDADuelUI::UpdateDuelVisuals(float DeltaSeconds)
{
	if (DuelMode == EDuelUiMode::None || !DuelEngine)
	{
		return;
	}

	PumpDuelVisualEvents(DeltaSeconds);
	DuelIntroTime += DeltaSeconds;

	for (int32 I = DuelFx.Num() - 1; I >= 0; --I)
	{
		DuelFx[I].Elapsed += DeltaSeconds;
		if (!DuelFx[I].IsAlive())
		{
			DuelFx.RemoveAt(I);
		}
	}

	const float CurrentPlayerLp = static_cast<float>(DuelEngine->GetSide(EDuelOwner::Player).LP);
	const float CurrentOppLp = static_cast<float>(DuelEngine->GetSide(EDuelOwner::Opponent).LP);
	DuelPlayerLpDisplay = FMath::FInterpTo(DuelPlayerLpDisplay, CurrentPlayerLp, DeltaSeconds, 8.0f);
	DuelOpponentLpDisplay = FMath::FInterpTo(DuelOpponentLpDisplay, CurrentOppLp, DeltaSeconds, 8.0f);
	if (FMath::Abs(DuelPlayerLpDisplay - CurrentPlayerLp) < 1.0f) DuelPlayerLpDisplay = CurrentPlayerLp;
	if (FMath::Abs(DuelOpponentLpDisplay - CurrentOppLp) < 1.0f) DuelOpponentLpDisplay = CurrentOppLp;

	DuelPlayerLpHit = FMath::Max(0.0f, DuelPlayerLpHit - DeltaSeconds * 2.5f);
	DuelOpponentLpHit = FMath::Max(0.0f, DuelOpponentLpHit - DeltaSeconds * 2.5f);
	DuelPlayerPortraitPulse = FMath::Max(0.0f, DuelPlayerPortraitPulse - DeltaSeconds * 2.2f);
	DuelOpponentPortraitPulse = FMath::Max(0.0f, DuelOpponentPortraitPulse - DeltaSeconds * 2.2f);

	if (DuelShakeTime > 0.0f)
	{
		DuelShakeTime = FMath::Max(0.0f, DuelShakeTime - DeltaSeconds);
		const float Strength = DuelShakeStrength * (DuelShakeTime / 0.34f);
		DuelShakeX = FMath::Sin(GetWorld() ? GetWorld()->GetTimeSeconds() * 94.0f : 0.0f) * Strength;
		DuelShakeY = FMath::Cos(GetWorld() ? GetWorld()->GetTimeSeconds() * 72.0f : 0.0f) * Strength * 0.55f;
	}
	else
	{
		DuelShakeX = 0.0f;
		DuelShakeY = 0.0f;
	}

	DuelFlashTime = FMath::Max(0.0f, DuelFlashTime - DeltaSeconds);
	DuelEventBannerTime = FMath::Max(0.0f, DuelEventBannerTime - DeltaSeconds);

	if (DuelCutInTime > 0.0f)
	{
		DuelCutInTime = FMath::Max(0.0f, DuelCutInTime - DeltaSeconds);
		DuelCutInAge += DeltaSeconds;
		if (DuelCutInTime <= 0.0f)
		{
			DuelCutInPriority = 0;
		}
	}

	// A low-LP warning is one of the strongest dramatic beats in the duel.
	// Trigger it once per side, on the actual rules value rather than the
	// interpolated display so a fast burn sequence cannot skip it.
	if (DuelMode == EDuelUiMode::Duel && !DuelEngine->HasWinner())
	{
		const int32 RulesPlayerLp = DuelEngine->GetSide(EDuelOwner::Player).LP;
		const int32 RulesOpponentLp = DuelEngine->GetSide(EDuelOwner::Opponent).LP;
		if (!bDuelPlayerLowLpWarned && RulesPlayerLp > 0 && RulesPlayerLp <= 2000)
		{
			bDuelPlayerLowLpWarned = true;
			PlayCue(OwnerHUD.Get(), EDASfx::LowLp, 0.8f);
			TriggerDuelCutIn(EDuelOwner::Player, TEXT("shocked"), TEXT("LOW LIFE POINTS"),
				TEXT("UNDER 2000 LP"), 86, 2.5f);
			DuelFlashColor = FLinearColor(0.72f, 0.04f, 0.03f, 0.18f);
			DuelFlashTime = 0.4f;
		}
		if (!bDuelOpponentLowLpWarned && RulesOpponentLp > 0 && RulesOpponentLp <= 2000)
		{
			bDuelOpponentLowLpWarned = true;
			PlayCue(OwnerHUD.Get(), EDASfx::LowLp, 0.65f, 0.94f);
			TriggerDuelCutIn(EDuelOwner::Opponent, TEXT("shocked"), TEXT("LOW LIFE POINTS"),
				TEXT("UNDER 2000 LP"), 86, 2.5f);
			DuelFlashColor = FLinearColor(0.72f, 0.04f, 0.03f, 0.18f);
			DuelFlashTime = 0.4f;
		}
	}
}

void FDADuelUI::BuildDuelFxDemo()
{
	// A deterministic presentation reel for screenshots and manual inspection.
	// It is only used with -DADuelFxDemo and never changes the rules state.
	auto Add = [this](EDuelVisualEventType Type, EDuelOwner Side, int32 CardId, int32 Amount,
		const FString& Text, int32 Zone = INDEX_NONE, int32 TargetCardId = 0,
		int32 TargetZone = INDEX_NONE, bool bFaceDown = false)
	{
		FDuelVisualEvent Event;
		Event.Type = Type;
		Event.Side = Side;
		Event.CardId = CardId;
		Event.TargetCardId = TargetCardId;
		Event.Amount = Amount;
		Event.Text = Text;
		Event.Zone = Zone;
		Event.TargetZone = TargetZone;
		Event.bFaceDown = bFaceDown;
		DuelIncomingEvents.Add(Event);
	};

	Add(EDuelVisualEventType::TurnStart, EDuelOwner::Player, 0, 3, TEXT("YOUR TURN"));
	Add(EDuelVisualEventType::Summon, EDuelOwner::Player, 1108, 0, TEXT("ELEMENTAL HERO CLAYMAN"), 0);
	Add(EDuelVisualEventType::Spell, EDuelOwner::Player, 387, 0, TEXT("POT OF GREED"), 0);
	Add(EDuelVisualEventType::Trap, EDuelOwner::Opponent, 421, 0, TEXT("MIRROR FORCE"), 1);
	Add(EDuelVisualEventType::Attack, EDuelOwner::Player, 1106, 0, TEXT("ELEMENTAL HERO AVIAN"), 0, 1107, 0);
	Add(EDuelVisualEventType::Damage, EDuelOwner::Opponent, 0, 1300, TEXT("BATTLE"));
	Add(EDuelVisualEventType::Destroy, EDuelOwner::Opponent, 1107, 0, TEXT("MIRROR FORCE"), 0);
	Add(EDuelVisualEventType::Fusion, EDuelOwner::Player, 1129, 0, TEXT("AVIAN + BURSTINATRIX"));
	Add(EDuelVisualEventType::Ritual, EDuelOwner::Player, 841, 0, TEXT("INCANDESCENT ORDEAL"));
	Add(EDuelVisualEventType::Counter, EDuelOwner::Player, 841, 3, TEXT("SPELL COUNTER"), 2);
	Add(EDuelVisualEventType::Draw, EDuelOwner::Player, 1106, 0, TEXT("DRAW"));
	Add(EDuelVisualEventType::Search, EDuelOwner::Player, 117, 0, TEXT("BLACK PENDANT"));
	Add(EDuelVisualEventType::Discard, EDuelOwner::Player, 148, 0, TEXT("SPARKS"));
	Add(EDuelVisualEventType::Banish, EDuelOwner::Opponent, 1161, 0, TEXT("WINGED KURIBOH LV10"));
	Add(EDuelVisualEventType::Mill, EDuelOwner::Opponent, 1107, 0, TEXT("BURSTINATRIX"), INDEX_NONE, 0, INDEX_NONE, true);
	Add(EDuelVisualEventType::Return, EDuelOwner::Player, 1108, 0, TEXT("CLAYMAN"));
	Add(EDuelVisualEventType::Position, EDuelOwner::Player, 1108, 0, TEXT("DEFENSE"), 0);
	Add(EDuelVisualEventType::Heal, EDuelOwner::Player, 0, 800, TEXT("SPIRIT OF THE BREEZE"));
	Add(EDuelVisualEventType::Cost, EDuelOwner::Player, 0, 800, TEXT("PREMATURE BURIAL"));
	Add(EDuelVisualEventType::Effect, EDuelOwner::Player, 0, 0, TEXT("ELEMENTAL HERO"));
}

void FDADuelUI::SpawnDuelFx(const FDuelVisualEvent& Event)
{
	PlayDuelEventCue(OwnerHUD.Get(), Event);

	FDuelFx Fx;
	Fx.Type = Event.Type;
	Fx.Side = Event.Side;
	Fx.CardUid = Event.CardUid;
	Fx.CardId = Event.CardId;
	Fx.TargetUid = Event.TargetUid;
	Fx.TargetCardId = Event.TargetCardId;
	Fx.Amount = Event.Amount;
	Fx.Zone = Event.Zone;
	Fx.TargetZone = Event.TargetZone;
	Fx.bFaceDown = Event.bFaceDown;
	Fx.bDirect = Event.bDirect;
	Fx.Text = Event.Text;

	ResolveDuelFxPath(Fx, Event);
	SpawnDuelFxReaction(Event);
	DuelFx.Add(Fx);
}

void FDADuelUI::ResolveDuelFxPath(FDuelFx& Fx, const FDuelVisualEvent& Event)
{
	const bool bPlayer = Event.Side == EDuelOwner::Player;
	DuelEventBannerDuration = 1.0f;
	const FVector2D PlayerHand(800.0f, 818.0f);
	const FVector2D OpponentHand(800.0f, 130.0f);
	const FVector2D PlayerLp(1290.0f, 60.0f);
	const FVector2D OpponentLp(330.0f, 60.0f);
	// Life-point changes are shown over the affected side of the field rather
	// than on top of the scoreboard, where the big number hid the LP value.
	const FVector2D PlayerDamage(800.0f, 690.0f);
	const FVector2D OpponentDamage(800.0f, 230.0f);
	const FVector2D PlayerDeck(1103.0f, 647.0f);
	const FVector2D OpponentDeck(1103.0f, 201.0f);
	const FVector2D PlayerGrave(1103.0f, 730.0f);
	const FVector2D OpponentGrave(1103.0f, 284.0f);
	const FVector2D PlayerBanish(1103.0f, 772.0f);
	const FVector2D OpponentBanish(1103.0f, 326.0f);
	const FVector2D Center(800.0f, 450.0f);

	auto IsMonsterCard = [this](int32 CardId)
	{
		UCardDatabaseSubsystem* Cards = GetGameInstance() ? GetGameInstance()->GetSubsystem<UCardDatabaseSubsystem>() : nullptr;
		const FCardRecord* Record = Cards ? Cards->FindCard(CardId) : nullptr;
		return !Record || Record->IsMonster();
	};

	switch (Event.Type)
	{
	case EDuelVisualEventType::Draw:
		Fx.Source = bPlayer ? PlayerDeck : OpponentDeck;
		Fx.Target = Event.CardUid != 0
			? DuelCardCenter(Event.CardUid, Event.Side, false)
			: (bPlayer ? PlayerHand : OpponentHand);
		Fx.Duration = 0.55f;
		break;
	case EDuelVisualEventType::Summon:
	case EDuelVisualEventType::SetCard:
		Fx.Source = bPlayer ? PlayerHand : OpponentHand;
		Fx.Target = Event.Zone != INDEX_NONE
			? DuelZoneCenter(Event.Side, Event.Zone, true)
			: DuelCardCenter(Event.CardUid, Event.Side, true);
		Fx.Duration = 0.68f;
		break;
	case EDuelVisualEventType::Spell:
	case EDuelVisualEventType::Trap:
		Fx.Source = bPlayer ? PlayerHand : OpponentHand;
		Fx.Target = Event.Zone != INDEX_NONE
			? DuelZoneCenter(Event.Side, Event.Zone, false)
			: DuelCardCenter(Event.CardUid, Event.Side, false);
		Fx.Duration = 0.62f;
		break;
	case EDuelVisualEventType::Attack:
		Fx.Source = Event.Zone != INDEX_NONE
			? DuelZoneCenter(Event.Side, Event.Zone, true)
			: DuelCardCenter(Event.CardUid, Event.Side, true);
		Fx.Target = Event.TargetUid != 0
			? (Event.TargetZone != INDEX_NONE
				? DuelZoneCenter(Event.Side == EDuelOwner::Player ? EDuelOwner::Opponent : EDuelOwner::Player,
					Event.TargetZone, true)
				: DuelCardCenter(Event.TargetUid, Event.Side == EDuelOwner::Player ? EDuelOwner::Opponent : EDuelOwner::Player, true))
			: (Event.Side == EDuelOwner::Player ? OpponentLp : PlayerLp);
		Fx.Duration = 0.52f;
		DuelPlayerPortraitPulse = FMath::Max(DuelPlayerPortraitPulse, bPlayer ? 1.0f : 0.0f);
		DuelOpponentPortraitPulse = FMath::Max(DuelOpponentPortraitPulse, bPlayer ? 0.0f : 1.0f);
		break;
	case EDuelVisualEventType::Damage:
		Fx.Source = bPlayer ? PlayerDamage : OpponentDamage;
		Fx.Target = Fx.Source;
		Fx.Duration = 1.05f;
		if (bPlayer)
		{
			DuelPlayerLpHit = 1.0f;
			DuelPlayerPortraitPulse = 1.0f;
		}
		else
		{
			DuelOpponentLpHit = 1.0f;
			DuelOpponentPortraitPulse = 1.0f;
		}
		DuelShakeTime = 0.34f;
		DuelShakeStrength = FMath::Clamp(3.0f + Event.Amount * 0.006f, 3.0f, 16.0f);
		DuelFlashColor = FLinearColor(0.58f, 0.04f, 0.03f, 0.20f);
		DuelFlashTime = 0.30f;
		break;
	case EDuelVisualEventType::Heal:
		Fx.Source = bPlayer ? PlayerDamage : OpponentDamage;
		Fx.Target = Fx.Source;
		Fx.Duration = 1.0f;
		if (bPlayer) DuelPlayerPortraitPulse = 0.8f; else DuelOpponentPortraitPulse = 0.8f;
		DuelFlashColor = FLinearColor(0.18f, 0.54f, 0.28f, 0.14f);
		DuelFlashTime = 0.32f;
		break;
	case EDuelVisualEventType::Destroy:
	{
		const bool bMonster = IsMonsterCard(Event.CardId);
		Fx.Source = Event.Zone != INDEX_NONE
			? DuelZoneCenter(Event.Side, Event.Zone, bMonster)
			: DuelCardCenter(Event.CardUid, Event.Side, bMonster);
		Fx.Target = Fx.Source;
		Fx.Duration = 0.72f;
		break;
	}
	case EDuelVisualEventType::Discard:
		Fx.Source = bPlayer ? PlayerHand : OpponentHand;
		Fx.Target = bPlayer ? PlayerGrave : OpponentGrave;
		Fx.Duration = 0.58f;
		break;
	case EDuelVisualEventType::Banish:
		Fx.Source = bPlayer ? PlayerGrave : OpponentGrave;
		Fx.Target = bPlayer ? PlayerBanish : OpponentBanish;
		Fx.Duration = 0.62f;
		break;
	case EDuelVisualEventType::Search:
		Fx.Source = bPlayer ? PlayerDeck : OpponentDeck;
		Fx.Target = Event.CardUid != 0
			? DuelCardCenter(Event.CardUid, Event.Side, false)
			: (bPlayer ? PlayerHand : OpponentHand);
		Fx.Duration = 0.62f;
		break;
	case EDuelVisualEventType::Mill:
		Fx.Source = bPlayer ? PlayerDeck : OpponentDeck;
		Fx.Target = bPlayer ? PlayerGrave : OpponentGrave;
		Fx.Duration = 0.58f;
		break;
	case EDuelVisualEventType::Return:
		Fx.Source = Center;
		Fx.Target = Event.CardUid != 0
			? DuelCardCenter(Event.CardUid, Event.Side, false)
			: (bPlayer ? PlayerHand : OpponentHand);
		Fx.Duration = 0.62f;
		break;
	case EDuelVisualEventType::Position:
		Fx.Source = Event.Zone != INDEX_NONE
			? DuelZoneCenter(Event.Side, Event.Zone, true)
			: DuelCardCenter(Event.CardUid, Event.Side, true);
		Fx.Target = Fx.Source;
		Fx.Duration = 0.7f;
		break;
	case EDuelVisualEventType::Fusion:
		Fx.Source = FVector2D(800.0f, 560.0f);
		Fx.Target = Fx.Source;
		Fx.Duration = 1.15f;
		DuelEventBannerTitle = TEXT("FUSION SUMMON");
		DuelEventBannerSubtitle = Event.Text.IsEmpty() ? TEXT("POLYMERIZATION") : Event.Text.ToUpper();
		DuelEventBannerColor = FLinearColor(0.86f, 0.68f, 0.28f);
		DuelEventBannerTime = 1.25f;
		DuelEventBannerDuration = 1.25f;
		break;
	case EDuelVisualEventType::Ritual:
		Fx.Source = FVector2D(800.0f, 560.0f);
		Fx.Target = Fx.Source;
		Fx.Duration = 1.15f;
		DuelEventBannerTitle = TEXT("RITUAL SUMMON");
		DuelEventBannerSubtitle = Event.Text.IsEmpty() ? TEXT("INCANDESCENT ORDEAL") : Event.Text.ToUpper();
		DuelEventBannerColor = FLinearColor(0.92f, 0.46f, 0.26f);
		DuelEventBannerTime = 1.25f;
		DuelEventBannerDuration = 1.25f;
		break;
	case EDuelVisualEventType::Cost:
		Fx.Source = bPlayer ? PlayerDamage : OpponentDamage;
		Fx.Target = Fx.Source;
		Fx.Duration = 0.9f;
		break;
	case EDuelVisualEventType::Counter:
		Fx.Source = Event.Zone != INDEX_NONE
			? DuelZoneCenter(Event.Side, Event.Zone, true)
			: DuelCardCenter(Event.CardUid, Event.Side, true);
		Fx.Target = Fx.Source;
		Fx.Duration = 0.9f;
		break;
	case EDuelVisualEventType::TurnStart:
		Fx.Duration = 0.4f;
		// Do not stack a full-width turn banner on top of a character cut-in
		// from the previous beat; the persistent phase strip still names the turn.
		if (DuelCutInTime <= 0.0f)
		{
			Fx.Duration = 1.15f;
			DuelEventBannerTitle = bPlayer ? TEXT("YOUR TURN") : FString::Printf(TEXT("%s'S TURN"), *DuelOpponentName.ToUpper());
			DuelEventBannerSubtitle = FString::Printf(TEXT("TURN %d"), Event.Amount);
			DuelEventBannerColor = bPlayer ? FLinearColor(0.38f, 0.70f, 0.92f) : FLinearColor(0.86f, 0.64f, 0.28f);
			DuelEventBannerTime = 1.55f;
			DuelEventBannerDuration = 1.55f;
		}
		if (bPlayer) DuelPlayerPortraitPulse = 1.0f; else DuelOpponentPortraitPulse = 1.0f;
		break;
	case EDuelVisualEventType::PhaseChange:
		Fx.Duration = 1.0f;
		if (DuelCutInTime <= 0.0f)
		{
			DuelEventBannerTitle = Event.Text.IsEmpty() ? TEXT("PHASE") : Event.Text;
			DuelEventBannerSubtitle = bPlayer ? TEXT("YOUR MOVE") : FString::Printf(TEXT("%s'S MOVE"), *DuelOpponentName.ToUpper());
			DuelEventBannerColor = Event.Text.Contains(TEXT("BATTLE"))
				? FLinearColor(0.94f, 0.52f, 0.28f) : FLinearColor(0.44f, 0.72f, 0.88f);
			DuelEventBannerTime = 1.15f;
			DuelEventBannerDuration = 1.15f;
		}
		break;
	case EDuelVisualEventType::Effect:
		Fx.Source = Center;
		Fx.Target = Fx.Source;
		Fx.Duration = 0.9f;
		break;
	case EDuelVisualEventType::Win:
		Fx.Duration = 1.3f;
		{
			const bool bDraw = DuelEngine && DuelEngine->GetResultStats().bDraw;
			DuelEventBannerTitle = bDraw ? TEXT("DUEL DRAW")
				: (bPlayer ? TEXT("DUEL WON") : TEXT("DUEL LOST"));
			DuelEventBannerSubtitle = bDraw ? TEXT("BOTH DUELISTS AT 0 LP") : TEXT("THE DUEL IS OVER");
			DuelEventBannerColor = bDraw ? FLinearColor(0.72f, 0.72f, 0.80f)
				: (bPlayer ? Gold : FLinearColor(0.86f, 0.38f, 0.32f));
			DuelEventBannerTime = 1.8f;
			DuelEventBannerDuration = 1.8f;
			if (bPlayer) DuelPlayerPortraitPulse = 1.0f; else DuelOpponentPortraitPulse = 1.0f;
			DuelFlashColor = bDraw ? FLinearColor(0.06f, 0.06f, 0.08f, 0.16f)
				: (bPlayer ? FLinearColor(0.16f, 0.12f, 0.04f, 0.18f) : FLinearColor(0.18f, 0.02f, 0.02f, 0.2f));
			DuelFlashTime = 0.5f;
		}
		break;
	default:
		Fx.Duration = 0.5f;
		break;
	}
}

void FDADuelUI::SpawnDuelFxReaction(const FDuelVisualEvent& Event)
{
	const bool bPlayer = Event.Side == EDuelOwner::Player;

	// Pick the dramatic reaction beats.  These are presentation-only; they
	// never change the rules state or block the player's input.
	UCardDatabaseSubsystem* CardDb = GetGameInstance()
		? GetGameInstance()->GetSubsystem<UCardDatabaseSubsystem>() : nullptr;
	const FCardRecord* EventCard = CardDb ? CardDb->FindCard(Event.CardId) : nullptr;
	const FString EventCardName = EventCard ? EventCard->Name
		: (Event.Text.IsEmpty() ? FString() : Event.Text);
	const auto CutIn = [this, &Event](const TCHAR* Expression, const TCHAR* Title,
		const FString& Subtitle, int32 Priority, float Duration)
	{
		TriggerDuelCutIn(Event.Side, Expression, Title, Subtitle, Priority, Duration);
	};

	switch (Event.Type)
	{
	case EDuelVisualEventType::TurnStart:
		// Turn changes already get a banner and a scoreboard pulse; reserve the
		// large portrait cut-in for the action beats that need a reaction.
		break;
	case EDuelVisualEventType::Summon:
		if (EventCard && !EventCard->IsSpell() && !EventCard->IsTrap()
			&& (EventCard->Atk >= 2000 || EventCard->Level >= 5
				|| EventCard->CardType.Contains(TEXT("Fusion"))))
		{
			CutIn(TEXT("determined"), TEXT("SUMMON"), EventCardName, 55, 1.9f);
		}
		break;
	case EDuelVisualEventType::Fusion:
		CutIn(TEXT("determined"), TEXT("FUSION SUMMON"),
			Event.Text.IsEmpty() ? TEXT("POLYMERIZATION") : Event.Text, 90, 2.5f);
		break;
	case EDuelVisualEventType::Ritual:
		CutIn(TEXT("determined"), TEXT("RITUAL SUMMON"),
			Event.Text.IsEmpty() ? TEXT("INCANDESCENT ORDEAL") : Event.Text, 90, 2.5f);
		break;
	case EDuelVisualEventType::Trap:
		CutIn(TEXT("determined"), TEXT("TRAP CARD"),
			Event.Text.IsEmpty() ? TEXT("FACE-DOWN CARD") : Event.Text, 42, 1.7f);
		break;
	case EDuelVisualEventType::Attack:
		CutIn(TEXT("determined"), TEXT("ATTACK"),
			Event.Text.IsEmpty() ? TEXT("DIRECT ATTACK") : Event.Text, 60, 1.75f);
		break;
	case EDuelVisualEventType::Damage:
		CutIn(Event.Amount >= 1500 ? TEXT("shocked") : TEXT("sad"), TEXT("DAMAGE"),
			FString::Printf(TEXT("-%d LP"), Event.Amount), Event.Amount >= 1500 ? 74 : 52, 1.9f);
		break;
	case EDuelVisualEventType::Destroy:
		if (EventCard && EventCard->IsMonster())
		{
			CutIn(TEXT("sad"), TEXT("MONSTER DESTROYED"), EventCardName, 64, 1.85f);
		}
		break;
	case EDuelVisualEventType::Heal:
		if (Event.Amount >= 500)
		{
			CutIn(TEXT("happy"), TEXT("LIFE POINT RECOVERY"),
				FString::Printf(TEXT("+%d LP"), Event.Amount), 44, 1.7f);
		}
		break;
	case EDuelVisualEventType::Cost:
		if (Event.Amount >= 800)
		{
			CutIn(TEXT("angry"), TEXT("LIFE POINT COST"),
				FString::Printf(TEXT("-%d LP"), Event.Amount), 38, 1.7f);
		}
		break;
	case EDuelVisualEventType::Win:
		if (DuelEngine && DuelEngine->GetResultStats().bDraw)
		{
			CutIn(TEXT("determined"), TEXT("DUEL DRAW"), TEXT("BOTH DUELISTS AT 0 LP"), 100, 3.0f);
		}
		else
		{
			CutIn(bPlayer ? TEXT("laugh") : TEXT("sad"),
				bPlayer ? TEXT("DUEL WON") : TEXT("DUEL LOST"),
				bPlayer ? FString::Printf(TEXT("%s DEFEATED"), *DuelOpponentName.ToUpper()) : FString::Printf(TEXT("%s WINS"), *DuelOpponentName.ToUpper()), 100, 3.0f);
		}
		break;
	default:
		break;
	}
}

FVector2D FDADuelUI::DuelCardCenter(int32 Uid, EDuelOwner FallbackSide, bool bMonsterFallback) const
{
	if (DuelEngine && Uid != 0)
	{
		for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
		{
			const FDuelSide& State = DuelEngine->GetSide(Side);
			const float MonsterY = Side == EDuelOwner::Player ? 558.0f : 384.0f;
			const float SpellY = Side == EDuelOwner::Player ? 694.0f : 248.0f;
			for (int32 I = 0; I < State.Monsters.Num(); ++I)
			{
				if (State.Monsters[I].IsValid() && State.Monsters[I].Uid == Uid)
				{
					return FVector2D(584.0f + I * 98.0f, MonsterY);
				}
			}
			for (int32 I = 0; I < State.Spells.Num(); ++I)
			{
				if (State.Spells[I].IsValid() && State.Spells[I].Uid == Uid)
				{
					return FVector2D(584.0f + I * 98.0f, SpellY);
				}
			}
			if (State.Field.IsValid() && State.Field.Uid == Uid)
			{
				return FVector2D(474.0f, SpellY);
			}
			for (int32 I = 0; I < State.Hand.Num(); ++I)
			{
				if (State.Hand[I].Uid == Uid)
				{
					// Must match the hand layout in DrawDuelActive so card
					// flights land on the actual card at every hand size.
					const int32 Count = State.Hand.Num();
					const float CardW = Side == EDuelOwner::Player ? 72.0f : 52.0f;
					const float Spacing = Side == EDuelOwner::Player
						? FMath::Min(80.0f, (480.0f - CardW) / FMath::Max(1, Count - 1))
						: FMath::Min(58.0f, 360.0f / FMath::Max(1, Count));
					const float TotalWidth = (Count - 1) * Spacing + CardW;
					return FVector2D(800.0f - TotalWidth * 0.5f + I * Spacing + CardW * 0.5f,
						Side == EDuelOwner::Player ? 818.0f : 130.0f);
				}
			}
		}
	}

	const float Y = bMonsterFallback
		? (FallbackSide == EDuelOwner::Player ? 558.0f : 384.0f)
		: (FallbackSide == EDuelOwner::Player ? 694.0f : 248.0f);
	return FVector2D(780.0f, Y);
}

FVector2D FDADuelUI::DuelZoneCenter(EDuelOwner Side, int32 Zone, bool bMonster) const
{
	if (Zone == INDEX_NONE)
	{
		return DuelCardCenter(0, Side, bMonster);
	}
	if (bMonster)
	{
		const float Y = Side == EDuelOwner::Player ? 558.0f : 384.0f;
		return FVector2D(584.0f + Zone * 98.0f, Y);
	}
	const float Y = Side == EDuelOwner::Player ? 694.0f : 248.0f;
	return FVector2D(584.0f + Zone * 98.0f, Y);
}

const FDuelFx* FDADuelUI::FindDuelFx(EDuelVisualEventType Type, int32 Uid) const
{
	for (int32 I = DuelFx.Num() - 1; I >= 0; --I)
	{
		if (DuelFx[I].Type == Type && (Uid == 0 || DuelFx[I].CardUid == Uid))
		{
			return &DuelFx[I];
		}
	}
	return nullptr;
}

bool FDADuelUI::GetDuelCardFx(int32 Uid, float& OutOffsetX, float& OutOffsetY, float& OutScale, float& OutAlpha) const
{
	OutOffsetX = 0.0f;
	OutOffsetY = 0.0f;
	OutScale = 1.0f;
	OutAlpha = 1.0f;
	if (Uid == 0)
	{
		return false;
	}

	bool bHasFx = false;
	for (const FDuelFx& Fx : DuelFx)
	{
		const float Local = Fx.Elapsed - Fx.Delay;
		if (Local < 0.0f || Local > Fx.Duration)
		{
			continue;
		}
		const float T = FMath::Clamp(Local / Fx.Duration, 0.0f, 1.0f);
		const float Ease = 1.0f - FMath::Pow(1.0f - T, 3.0f);

		if (Fx.Type == EDuelVisualEventType::Summon || Fx.Type == EDuelVisualEventType::SetCard)
		{
			if (Fx.CardUid == Uid)
			{
				OutScale *= 0.58f + 0.42f * Ease;
				OutOffsetY += (1.0f - Ease) * 42.0f;
				OutAlpha *= FMath::Clamp(T * 4.0f, 0.0f, 1.0f);
				bHasFx = true;
			}
		}
		else if (Fx.Type == EDuelVisualEventType::Attack)
		{
			if (Fx.CardUid == Uid)
			{
				// The attack effects draw a full card flight; hide the board
				// copy while it is airborne so the card does not appear twice.
				const float Lunge = FMath::Sin(T * PI);
				OutOffsetY += (Fx.Side == EDuelOwner::Player ? -44.0f : 44.0f) * Lunge;
				OutScale *= 1.0f + 0.045f * Lunge;
				OutAlpha *= FMath::Clamp(1.0f - Lunge * 1.4f, 0.0f, 1.0f);
				bHasFx = true;
			}
			else if (Fx.TargetUid == Uid)
			{
				OutOffsetX += FMath::Sin(Local * 90.0f) * 5.0f * (1.0f - T);
				OutScale *= 1.0f + 0.03f * (1.0f - T);
				bHasFx = true;
			}
		}
		else if (Fx.Type == EDuelVisualEventType::Spell || Fx.Type == EDuelVisualEventType::Trap)
		{
			if (Fx.CardUid == Uid)
			{
				OutScale *= 1.0f + 0.035f * FMath::Sin(T * PI);
				bHasFx = true;
			}
		}
		else if (Fx.Type == EDuelVisualEventType::Position || Fx.Type == EDuelVisualEventType::Counter)
		{
			if (Fx.CardUid == Uid)
			{
				OutScale *= 1.0f + 0.06f * FMath::Sin(T * PI);
				OutOffsetY += FMath::Sin(T * PI * 2.0f) * 3.0f;
				bHasFx = true;
			}
		}
	}
	return bHasFx;
}

void FDADuelUI::DuelBeginTribute(int32 HandUid, bool bSet)
{
	if (!DuelEngine)
	{
		return;
	}
	DuelTributeHandUid = HandUid;
	bDuelTributeSet = bSet;
	DuelTributeUids.Reset();
	DuelSelectedUid = 0;
	DuelShowMessage(FString::Printf(TEXT("Select %d tribute(s), then confirm."), DuelEngine->GetRequiredTributes(HandUid)),
		FLinearColor(0.95f, 0.82f, 0.42f));
}

void FDADuelUI::DuelConfirmTribute()
{
	if (!DuelEngine || !IsDuelTributeMode())
	{
		return;
	}
	const int32 Required = DuelEngine->GetRequiredTributes(DuelTributeHandUid);
	if (DuelTributeUids.Num() != Required)
	{
		DuelShowMessage(FString::Printf(TEXT("Select exactly %d tribute(s)."), Required));
		return;
	}
	TArray<int32> Tributes = DuelTributeUids.Array();
	FString Error;
	const bool bOk = DuelEngine->NormalSummon(DuelTributeHandUid, Tributes, bDuelTributeSet, Error);
	if (!bOk)
	{
		DuelShowMessage(Error);
		return;
	}
	DuelCancelTribute();
	DuelSelectedUid = 0;
}

void FDADuelUI::DuelCancelTribute()
{
	bDuelTributeSet = false;
	DuelTributeHandUid = 0;
	DuelTributeUids.Reset();
	DuelMessage.Empty();
	DuelMessageTimer = 0.0f;
}

void FDADuelUI::DuelShowMessage(const FString& Message, const FLinearColor& Color)
{
	PlayCue(OwnerHUD.Get(), EDASfx::Deny, 0.5f);
	DuelMessage = Message;
	DuelMessageTurn = DuelEngine ? DuelEngine->GetTurnNumber() : 0;
	DuelMessageColor = Color;
	DuelMessageTimer = 4.0f;
}

FDuelCard* FDADuelUI::GetDuelSelectedCard()
{
	if (!DuelEngine || DuelSelectedUid == 0)
	{
		return nullptr;
	}
	const auto IsSelected = [this](const FDuelCard& Card) { return Card.Uid == DuelSelectedUid; };
	for (const EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
	{
		// A card that went into a Deck or the opponent's hidden hand is out of sight, and stays so when it is played again.
		const FDuelSide& State = DuelEngine->GetSide(Side);
		if (State.Deck.ContainsByPredicate(IsSelected)
			|| (Side == EDuelOwner::Opponent && !DuelEngine->IsHandRevealed(Side) && State.Hand.ContainsByPredicate(IsSelected)))
		{
			DuelSelectedUid = 0;
			return nullptr;
		}
	}
	return DuelEngine->FindCard(DuelSelectedUid);
}

FString FDADuelUI::DuelFit(const FString& Text, float Width, float Scale, bool bLarge) const
{
	const FString Clean = CleanDuelText(Text);
	UFont* Font = GetFont(bLarge);
	const float MaxWidth = DS(Width);
	const float Size = DuelTextScale(Scale * DuelScale);
	float TextW = 0.0f;
	float TextH = 0.0f;
	GetTextSize(Clean, TextW, TextH, Font, Size);
	if (!Font || TextW <= MaxWidth)
	{
		return Clean;
	}
	int32 Fits = 0;
	int32 TooLong = Clean.Len();
	while (TooLong - Fits > 1)
	{
		const int32 Middle = (Fits + TooLong) / 2;
		GetTextSize(Clean.Left(Middle).TrimEnd() + TEXT("..."), TextW, TextH, Font, Size);
		(TextW <= MaxWidth ? Fits : TooLong) = Middle;
	}
	return Clean.Left(Fits).TrimEnd() + TEXT("...");
}

void FDADuelUI::AddDuelHit(const FString& Action, int32 Value, float X, float Y, float W, float H, const FString& Payload)
{
	FDuelHitTarget Hit;
	Hit.Action = Action;
	Hit.Payload = Payload;
	Hit.Value = Value;
	Hit.X = X;
	Hit.Y = Y;
	Hit.W = W;
	Hit.H = H;
	DuelHitTargets.Add(Hit);
}

void FDADuelUI::RefreshDuelChoiceState()
{
	if (!DuelEngine || DuelMode != EDuelUiMode::Duel)
	{
		DuelChoiceRequestId = 0;
		DuelChoicePage = 0;
		DuelChoiceSelected.Reset();
		DuelChoiceCardUids.Reset();
		return;
	}

	const FDuelChoiceRequest* Request = DuelEngine->GetPendingChoice();
	if (!Request || Request->Side != EDuelOwner::Player)
	{
		DuelChoiceRequestId = 0;
		DuelChoicePage = 0;
		DuelChoiceSelected.Reset();
		DuelChoiceCardUids.Reset();
		return;
	}

	if (Request->RequestId != DuelChoiceRequestId)
	{
		DuelChoiceRequestId = Request->RequestId;
		DuelChoicePage = 0;
		DuelChoiceSelected.Reset();
		// The choice is the focus now.  Clear presentation beats that would
		// otherwise draw large labels and lines across the target cards, and
		// drop stale action errors from before the prompt appeared.  A
		// response window instead lets the beat it answers finish first.
		DuelResponseHoldTime = 0.0f;
		if (Request->Type != EDuelChoiceType::ChainResponse)
		{
			SkipDuelPresentation();
		}
		DuelMessage.Empty();
		DuelMessageTimer = 0.0f;
	}

	DuelChoiceCardUids.Reset();
	for (const FDuelChoiceOption& Option : Request->Options)
	{
		if (Option.bEnabled && Option.CardUid != 0)
		{
			DuelChoiceCardUids.Add(Option.CardUid);
		}
	}

	for (auto It = DuelChoiceSelected.CreateIterator(); It; ++It)
	{
		const bool bStillValid = Request->Options.ContainsByPredicate(
			[Id = *It](const FDuelChoiceOption& Option) { return Option.Id == Id; });
		if (!bStillValid)
		{
			It.RemoveCurrent();
		}
	}

	const int32 PageSize = 8;
	const int32 PageCount = FMath::Max(1, FMath::DivideAndRoundUp(Request->Options.Num(), PageSize));
	DuelChoicePage = FMath::Clamp(DuelChoicePage, 0, PageCount - 1);
}

void FDADuelUI::SubmitDuelChoice()
{
	if (!DuelEngine)
	{
		return;
	}
	const FDuelChoiceRequest* Request = DuelEngine->GetPendingChoice();
	if (!Request || Request->Side != EDuelOwner::Player)
	{
		return;
	}
	if (DuelChoiceSelected.Num() < Request->MinSelections)
	{
		DuelShowMessage(FString::Printf(TEXT("Select %d card(s) first."), Request->MinSelections),
			FLinearColor(0.95f, 0.78f, 0.40f));
		return;
	}
	if (DuelChoiceSelected.Num() > Request->MaxSelections)
	{
		DuelShowMessage(FString::Printf(TEXT("Select at most %d card(s)."), Request->MaxSelections),
			FLinearColor(0.95f, 0.78f, 0.40f));
		return;
	}

	TArray<int32> OptionIds = DuelChoiceSelected.Array();
	OptionIds.Sort();
	int32 HighlightUid = 0;
	for (int32 OptionId : OptionIds)
	{
		const FDuelChoiceOption* Option = Request->Options.FindByPredicate(
			[OptionId](const FDuelChoiceOption& Candidate) { return Candidate.Id == OptionId; });
		if (Option && Option->CardUid != 0)
		{
			HighlightUid = Option->CardUid;
			break;
		}
	}

	FString Error;
	if (!DuelEngine->AnswerChoice(Request->RequestId, OptionIds, Error))
	{
		DuelShowMessage(Error);
		return;
	}

	PlayCue(OwnerHUD.Get(), EDASfx::CardPlace, 0.55f, 1.02f);
	DuelSelectedUid = OptionIds.Num() == 1 ? HighlightUid : 0;
	DuelChoiceRequestId = 0;
	DuelChoicePage = 0;
	DuelChoiceSelected.Reset();
	DuelChoiceCardUids.Reset();
	DuelEventPumpTimer = 0.0f;
}

void FDADuelUI::HandleDuelChoiceOption(int32 OptionId)
{
	if (!DuelEngine)
	{
		return;
	}
	const FDuelChoiceRequest* Request = DuelEngine->GetPendingChoice();
	if (!Request || Request->Side != EDuelOwner::Player)
	{
		return;
	}
	const FDuelChoiceOption* Option = Request->Options.FindByPredicate(
		[OptionId](const FDuelChoiceOption& Candidate) { return Candidate.Id == OptionId; });
	if (!Option)
	{
		return;
	}
	if (!Option->bEnabled)
	{
		DuelShowMessage(Option->DisabledReason.IsEmpty() ? TEXT("That option is not legal.") : Option->DisabledReason);
		return;
	}

	if (Request->MaxSelections <= 1)
	{
		DuelChoiceSelected.Reset();
		DuelChoiceSelected.Add(OptionId);
		SubmitDuelChoice();
		return;
	}

	if (DuelChoiceSelected.Contains(OptionId))
	{
		DuelChoiceSelected.Remove(OptionId);
	}
	else if (DuelChoiceSelected.Num() < Request->MaxSelections)
	{
		DuelChoiceSelected.Add(OptionId);
	}
	else
	{
		DuelShowMessage(FString::Printf(TEXT("You can select at most %d card(s)."), Request->MaxSelections),
			FLinearColor(0.95f, 0.78f, 0.40f));
	}
}

void FDADuelUI::SkipDuelPresentation()
{
	DuelIncomingEvents.Reset();
	DuelFx.Reset();
	DuelEventPumpTimer = 0.0f;
	DuelEventBannerTime = 0.0f;
	DuelEventBannerTitle.Empty();
	DuelEventBannerSubtitle.Empty();
	DuelCutInTime = 0.0f;
	DuelCutInPriority = 0;
	DuelFlashTime = 0.0f;
	DuelShakeTime = 0.0f;
	if (bDuelResultPending)
	{
		DuelResultDelay = FMath::Min(DuelResultDelay, 0.6f);
	}
}

FString FDADuelUI::GetOpponentPortraitId() const
{
	// A timed duel is recorded under its own id, but somebody sits across the table.
	const FString Seat = bDuelScenarioActive && DuelEngine ? DuelEngine->GetActiveScenario().OpponentId : FString();
	return Seat.IsEmpty() ? DuelOpponentId : Seat;
}

bool FDADuelUI::IsTimedDuel() const
{
	return bDuelScenarioActive && DuelEngine && DuelEngine->GetActiveScenario().Objective == TEXT("win_this_turn");
}

void FDADuelUI::RequestDuelEndTurn()
{
	if (!DuelEngine)
	{
		return;
	}
	if (IsTimedDuel() && DuelEngine->GetScenarioTurnsRemaining() <= 0 && DuelGiveUpTimer <= 0.0f
		&& !DuelEngine->HasPendingChoice())
	{
		DuelShowMessage(TEXT("This is your only turn: ending it loses the duel. End it again to give up."));
		DuelGiveUpTimer = 4.0f;
		return;
	}
	DuelEngine->EndTurn();
	if (DuelEngine->IsAwaitingDiscard())
	{
		DuelShowMessage(TEXT("Discard down to six cards before ending the turn."), FLinearColor(0.95f, 0.8f, 0.4f));
	}
}

void FDADuelUI::HandleDuelChoiceHit(const FString& Action, int32 Value)
{
	if (!DuelEngine)
	{
		return;
	}
	const FDuelChoiceRequest* Request = DuelEngine->GetPendingChoice();
	if (!Request || Request->Side != EDuelOwner::Player)
	{
		return;
	}
	if (Action == TEXT("choiceoption"))
	{
		HandleDuelChoiceOption(Value);
		return;
	}
	if (Action == TEXT("select") && Value != 0)
	{
		// Prefer an enabled option if the same card appears more than once
		// (for example, different modes of the same target).  Fall back to
		// a disabled one so its reason is shown instead of swallowing the
		// click.
		const FDuelChoiceOption* Option = Request->Options.FindByPredicate(
			[Value](const FDuelChoiceOption& Candidate)
			{
				return Candidate.CardUid == Value && Candidate.bEnabled;
			});
		if (!Option)
		{
			Option = Request->Options.FindByPredicate(
				[Value](const FDuelChoiceOption& Candidate) { return Candidate.CardUid == Value; });
		}
		if (Option)
		{
			HandleDuelChoiceOption(Option->Id);
		}
		return;
	}
	if (Action == TEXT("choiceconfirm"))
	{
		SubmitDuelChoice();
		return;
	}
	if (Action == TEXT("choicecancel"))
	{
		FString Error;
		const int32 RequestId = Request->RequestId;
		if (DuelEngine->CancelChoice(RequestId, Error))
		{
			DuelChoiceRequestId = 0;
			DuelChoicePage = 0;
			DuelChoiceSelected.Reset();
			DuelChoiceCardUids.Reset();
			DuelEventPumpTimer = 0.0f;
		}
		else if (!Error.IsEmpty())
		{
			DuelShowMessage(Error);
		}
		return;
	}
	if (Action == TEXT("choiceprev"))
	{
		DuelChoicePage = FMath::Max(0, DuelChoicePage - 1);
		return;
	}
	if (Action == TEXT("choicenext"))
	{
		DuelChoicePage = FMath::Min(
			FMath::Max(0, FMath::DivideAndRoundUp(Request->Options.Num(), 8) - 1),
			DuelChoicePage + 1);
	}
}

void FDADuelUI::HandleDuelHit(const FString& Action, int32 Value, const FString& Payload)
{
	UE_LOG(LogDuelAcademyIsland, Verbose, TEXT("DUELHIT action=%s value=%d payload=%s"), *Action, Value, *Payload);

	// Card handling gets a paper tick instead of the generic UI click so
	// selecting, opening a pile, and closing it feel physical.
	EDASfx ClickCue = EDASfx::UiClick;
	float ClickVolume = 0.5f;
	if (Action == TEXT("select") || Action == TEXT("inspect") || Action == TEXT("tribute"))
	{
		ClickCue = EDASfx::CardFlip;
		ClickVolume = 0.55f;
	}
	else if (Action == TEXT("pile"))
	{
		ClickCue = EDASfx::CardFlip;
		ClickVolume = 0.75f;
	}
	else if (Action == TEXT("closepile"))
	{
		ClickCue = EDASfx::CardPlace;
		ClickVolume = 0.45f;
	}
	PlayCue(OwnerHUD.Get(), ClickCue, ClickVolume, 1.0f + 0.05f * FMath::FRand());

	if (DuelMode == EDuelUiMode::DeckSelect)
	{
		if (Action == TEXT("deck"))
		{
			ChooseDuelDeck(Value);
		}
		else if (Action == TEXT("back"))
		{
			CloseDuel();
		}
		else if (Action == TEXT("deckprev"))
		{
			// U4: the same page buttons DrawDuelChoice uses for its options.
			DeckSelectPage = FMath::Max(0, DeckSelectPage - 1);
		}
		else if (Action == TEXT("decknext"))
		{
			++DeckSelectPage;
		}
		return;
	}
	if (DuelMode == EDuelUiMode::Result)
	{
		if (Action == TEXT("rematch") && !bDuelScenarioActive)
		{
			OpenDeckSelect(DuelOpponentId, DuelOpponentName, DuelOpponentDeckId, DuelModeString, bDuelAwardDP);
		}
		else if (Action == TEXT("return") || (Action == TEXT("rematch") && bDuelScenarioActive))
		{
			CloseDuel();
		}
		return;
	}
	if (DuelMode != EDuelUiMode::Duel || !DuelEngine)
	{
		return;
	}
	if (Action == TEXT("skipfx"))
	{
		SkipDuelPresentation();
		return;
	}

	// While the rules engine is waiting for an answer, the choice panel owns
	// input.  Clicking a highlighted card on the board is a shortcut for the
	// matching option, so equips and searches can be aimed directly.
	if (DuelEngine->HasPendingChoice())
	{
		if (!IsDuelResponseHoldActive())
		{
			HandleDuelChoiceHit(Action, Value);
		}
		return;
	}

	if (Action == TEXT("closepile"))
	{
		DuelPileType = EDuelPileType::None;
		return;
	}
	if (Action == TEXT("pile"))
	{
		const int32 PileType = Value % 10;
		if (PileType < static_cast<int32>(EDuelPileType::Deck)
			|| PileType > static_cast<int32>(EDuelPileType::Banished))
		{
			return;
		}
		DuelPileOwner = (Value / 10) == 0 ? EDuelOwner::Player : EDuelOwner::Opponent;
		DuelPileType = static_cast<EDuelPileType>(PileType);
		return;
	}
	if (Action == TEXT("inspect"))
	{
		// Reading a card from a pile closes the pile and shows the card beside the board.
		if (!IsDuelTributeMode())
		{
			DuelPileType = EDuelPileType::None;
			DuelSelectedUid = Value;
		}
		return;
	}
	if (Action == TEXT("select"))
	{
		if (IsDuelTributeMode())
		{
			return;
		}
		// In the Battle Phase, selecting a second monster attacks it directly.
		// This mirrors the physical game: choose the attacker, then its target.
		if (DuelSelectedUid != 0 && DuelSelectedUid != Value
			&& DuelEngine->GetPhase() == EDuelPhase::Battle
			&& DuelEngine->IsPlayerTurn() && !DuelEngine->IsAwaitingAi())
		{
			const FDuelCard* Attacker = DuelEngine->FindMonster(DuelSelectedUid);
			const FDuelCard* Clicked = DuelEngine->FindMonster(Value);
			if (Attacker && Clicked && Attacker->Controller == EDuelOwner::Player
				&& Clicked->Controller != EDuelOwner::Player)
			{
				const TArray<FDuelAttackTarget> Targets = DuelEngine->GetAttackTargets(DuelSelectedUid);
				const bool bLegalTarget = Targets.ContainsByPredicate(
					[Value](const FDuelAttackTarget& Target) { return Target.Uid == Value; });
				if (bLegalTarget)
				{
					FString AttackError;
					if (DuelEngine->Attack(DuelSelectedUid, Value, AttackError))
					{
						DuelSelectedUid = 0;
						return;
					}
					DuelShowMessage(AttackError);
					return;
				}
			}
		}
		DuelSelectedUid = (DuelSelectedUid == Value) ? 0 : Value;
		return;
	}
	if (Action == TEXT("tribute"))
	{
		if (DuelTributeUids.Contains(Value))
		{
			DuelTributeUids.Remove(Value);
		}
		else
		{
			const int32 Required = DuelEngine->GetRequiredTributes(DuelTributeHandUid);
			const FDuelCard* Offered = DuelEngine->FindMonster(Value);
			if (Offered && Offered->bNoTributeSummon)
			{
				DuelShowMessage(TEXT("That Token cannot be Tributed for a Summon."));
			}
			else if (DuelTributeUids.Num() < Required)
			{
				DuelTributeUids.Add(Value);
			}
		}
		return;
	}
	if (Action == TEXT("confirmtribute"))
	{
		DuelConfirmTribute();
		return;
	}
	if (Action == TEXT("canceltribute"))
	{
		DuelCancelTribute();
		return;
	}
	if (Action == TEXT("discard"))
	{
		FString Error;
		if (!DuelEngine->DiscardFromHand(Value, Error))
		{
			DuelShowMessage(Error);
		}
		else if (!DuelEngine->IsAwaitingDiscard())
		{
			DuelShowMessage(FString::Printf(TEXT("Hand limit met. %s is taking their turn."), *DuelOpponentName), FLinearColor(0.55f, 0.82f, 0.95f));
		}
		return;
	}

	FString Error;
	bool bOk = false;
	if (Action == TEXT("summon"))
	{
		const int32 Required = DuelEngine->GetRequiredTributes(Value);
		if (Required > 0)
		{
			DuelBeginTribute(Value, false);
			return;
		}
		bOk = DuelEngine->NormalSummon(Value, {}, false, Error);
	}
	else if (Action == TEXT("setmonster"))
	{
		const int32 Required = DuelEngine->GetRequiredTributes(Value);
		if (Required > 0)
		{
			DuelBeginTribute(Value, true);
			return;
		}
		bOk = DuelEngine->NormalSummon(Value, {}, true, Error);
	}
	else if (Action == TEXT("special"))
	{
		bOk = DuelEngine->SpecialSummon(Value, Error);
	}
	else if (Action == TEXT("activatespell"))
	{
		bOk = DuelEngine->ActivateSpell(Value, Error);
	}
	else if (Action == TEXT("settrap"))
	{
		bOk = DuelEngine->SetSpellTrap(Value, Error);
	}
	else if (Action == TEXT("activatetrap"))
	{
		bOk = DuelEngine->ActivateSetTrap(Value, Error);
	}
	else if (Action == TEXT("flip"))
	{
		bOk = DuelEngine->FlipSummon(Value, Error);
	}
	else if (Action == TEXT("position"))
	{
		bOk = DuelEngine->ChangePosition(Value, Error);
	}
	else if (Action == TEXT("effect"))
	{
		bOk = DuelEngine->ActivateMonsterEffect(Value, Error);
	}
	else if (Action == TEXT("fieldeffect"))
	{
		bOk = DuelEngine->ActivateFieldEffect(Value, Error);
	}
	else if (Action == TEXT("contactfusion"))
	{
		bOk = DuelEngine->ContactFusion(Value, Error);
	}
	else if (Action == TEXT("attack"))
	{
		if (DuelSelectedUid == 0)
		{
			DuelShowMessage(TEXT("Select an attacking monster first."));
			return;
		}
		bOk = DuelEngine->Attack(DuelSelectedUid, Value, Error);
	}
	else if (Action == TEXT("battle"))
	{
		RequestDuelBattlePhase();
		return;
	}
	else if (Action == TEXT("endbattle"))
	{
		DuelEngine->EndBattlePhase();
		return;
	}
	else if (Action == TEXT("endturn"))
	{
		RequestDuelEndTurn();
		return;
	}

	if (!bOk)
	{
		if (!Error.IsEmpty())
		{
			DuelShowMessage(Error);
		}
		return;
	}
	DuelSelectedUid = 0;
}

// ---------------------------------------------------------------------------
// Duel presentation
// ---------------------------------------------------------------------------

void FDADuelUI::DrawDuel()
{
	if (!Canvas)
	{
		return;
	}

	DuelScale = FMath::Min(Canvas->ClipX / 1600.0f, Canvas->ClipY / 900.0f);
	DuelOffsetX = (Canvas->ClipX - 1600.0f * DuelScale) * 0.5f;
	DuelOffsetY = (Canvas->ClipY - 900.0f * DuelScale) * 0.5f;
	DuelHitTargets.Reset();

	DrawRect(FLinearColor(0.005f, 0.010f, 0.020f, 0.99f), 0.0f, 0.0f, Canvas->ClipX, Canvas->ClipY);
	// Subtle vertical bands keep the board readable without a flat backdrop.
	for (int32 I = 0; I < 5; ++I)
	{
		const float BandAlpha = 0.015f + I * 0.008f;
		DrawRect(FLinearColor(0.08f, 0.18f, 0.26f, BandAlpha), DX(350.0f + I * 200.0f), 0.0f,
			DS(200.0f), Canvas->ClipY);
	}

	if (DuelMode == EDuelUiMode::DeckSelect)
	{
		DrawDuelDeckSelect();
	}
	else if (DuelMode == EDuelUiMode::Duel)
	{
		DrawDuelActive();
	}
	else if (DuelMode == EDuelUiMode::Result)
	{
		DrawDuelResult();
	}

	if (DuelMode == EDuelUiMode::Duel)
	{
		// The old VS portrait sweep covered the whole board for over two
		// seconds.  The scoreboards and the turn banner already introduce the
		// duel, so presentation starts directly on the playable board.
		RefreshDuelChoiceState();
		const FDuelChoiceRequest* Pending = DuelEngine ? DuelEngine->GetPendingChoice() : nullptr;
		const bool bChoicePending = Pending != nullptr && Pending->Side == EDuelOwner::Player
			&& !IsDuelResponseHoldActive();
		if (!bChoicePending)
		{
			DrawDuelFx();
			DrawDuelEventBanner();
			DrawDuelCutIn();
		}
		else
		{
			DrawDuelChoice();
		}
	}

	if (DuelMode == EDuelUiMode::Duel && DuelPileType != EDuelPileType::None
		&& !(DuelEngine && DuelEngine->HasPendingChoice()))
	{
		DrawDuelPile();
	}

	if (DuelFlashTime > 0.0f)
	{
		const float FlashAlpha = DuelFlashColor.A * FMath::Clamp(DuelFlashTime / 0.30f, 0.0f, 1.0f);
		DrawRect(FLinearColor(DuelFlashColor.R, DuelFlashColor.G, DuelFlashColor.B, FlashAlpha),
			0.0f, 0.0f, Canvas->ClipX, Canvas->ClipY);
	}
}

void FDADuelUI::DrawDuelDeckSelect()
{
	UCardDatabaseSubsystem* Cards = GetGameInstance() ? GetGameInstance()->GetSubsystem<UCardDatabaseSubsystem>() : nullptr;
	UCardArtSubsystem* Art = GetCardArt();

	DrawDuelPortrait(TEXT("player"), DX(70.0f), DY(26.0f), DS(72.0f), DS(72.0f), AccentCyan, 1.0f, true);
	DrawShadowText(TEXT("DUEL ACADEMY ISLAND"), Gold, DX(158.0f), DY(34.0f), GetFont(false), 0.82f * DuelScale, false);
	DrawShadowText(TEXT("CHOOSE YOUR DECK"), Paper, DX(158.0f), DY(60.0f), GetFont(true), 1.32f * DuelScale, false);
	if (Cards && Cards->IsLoaded())
	{
		const FString DeckCountLine = DeckSelectPageCount(DeckSelectOptions.Num()) > 1
			? FString::Printf(TEXT("%s is waiting for a duel. %d Decks spread over %d pages."),
				*DuelOpponentName, DeckSelectOptions.Num(), DeckSelectPageCount(DeckSelectOptions.Num()))
			: FString::Printf(TEXT("%s is waiting for a duel. Choose one of %d Decks."),
				*DuelOpponentName, DeckSelectOptions.Num());
		DrawShadowText(DuelFit(DeckCountLine, 950.0f, 0.8f), Muted, DX(158.0f), DY(104.0f), GetFont(false), 0.8f * DuelScale, false);
	}

	DrawPanel(DX(1130.0f), DY(26.0f), DS(430.0f), DS(98.0f),
		FLinearColor(0.035f, 0.055f, 0.075f, 0.95f), DuelLine);
	DrawDuelPortrait(DuelOpponentId, DX(1142.0f), DY(35.0f), DS(80.0f), DS(80.0f),
		FLinearColor(0.88f, 0.58f, 0.26f), 1.0f, true);
	DrawShadowText(DuelOpponentName.ToUpper(), Gold, DX(1238.0f), DY(38.0f), GetFont(false), 0.95f * DuelScale, false);
	const FStarterDeckDef* OpponentDeck = Cards ? Cards->FindDeck(DuelOpponentDeckId) : nullptr;
	const FString OpponentDeckName = OpponentDeck && !OpponentDeck->Name.IsEmpty() ? OpponentDeck->Name : DuelOpponentDeckId;
	DrawShadowText(DuelFit(OpponentDeckName.ToUpper(), 200.0f, 0.68f) + TEXT("  /  8000 LP"), Paper, DX(1238.0f), DY(64.0f), GetFont(false), 0.68f * DuelScale, false);
	if (!Cards || !Cards->IsLoaded() || DeckSelectOptions.Num() == 0)
	{
		DrawShadowText(TEXT("Card database not loaded (Content/Data/cards.json is missing or invalid)."),
			FLinearColor(0.95f, 0.5f, 0.4f), DX(1238.0f), DY(88.0f), GetFont(false), 0.58f * DuelScale, false);
	}
	else
	{
		const int32 PageFirst = DeckSelectPageFirstDeck(FMath::Clamp(DeckSelectPage, 0, DeckSelectPageCount(DeckSelectOptions.Num()) - 1));
		const int32 PageSlots = FMath::Min(DeckSelectPageSize, DeckSelectOptions.Num() - PageFirst);
		DrawShadowText(FString::Printf(TEXT("Click a deck or press 1-%d. Esc returns."), PageSlots),
			Muted, DX(1238.0f), DY(88.0f), GetFont(false), 0.58f * DuelScale, false);
	}
	DrawDuelButton(TEXT("BACK"), TEXT("back"), 0, 70.0f, 128.0f, 120.0f, 26.0f,
		true, FLinearColor(0.42f, 0.68f, 0.86f));

	if (!Cards || !Cards->IsLoaded())
	{
		DrawShadowText(TEXT("Card database not loaded (Content/Data/cards.json is missing or invalid)."),
			FLinearColor(0.95f, 0.5f, 0.4f), DX(70.0f), DY(160.0f), GetFont(false), 0.9f * DuelScale, false);
		return;
	}

	const TArray<FDADuelDeckOption>& Decks = DeckSelectOptions;
	if (Decks.Num() == 0)
	{
		DrawShadowText(TEXT("No Decks are available (Content/Data/decks.json is missing or invalid)."),
			FLinearColor(0.95f, 0.5f, 0.4f), DX(70.0f), DY(160.0f), GetFont(false), 0.9f * DuelScale, false);
		return;
	}

	// U4: the row renders up to DeckSelectPageSize panels (4 today; the hard
	// cap for a future layout bump is 6 - see the header). Everything is
	// measured on the 1600x900 duel board and mapped through DX/DY/DS, so the
	// row letterboxes correctly onto every HD/HD2 resolution.
	const int32 PageCount = DeckSelectPageCount(Decks.Num());
	DeckSelectPage = FMath::Clamp(DeckSelectPage, 0, PageCount - 1);
	const int32 FirstDeck = DeckSelectPageFirstDeck(DeckSelectPage);
	const int32 RowCount = FMath::Min(DeckSelectPageSize, Decks.Num() - FirstDeck);

	// Row geometry: the shipped 3-deck look (460-wide panels, 40 gaps) stays
	// pixel-identical; a wider row (4 decks today) shrinks panels and tightens
	// the gap to fit between the 70-unit margins.
	const float RowW = 1600.0f - 2.0f * 70.0f;
	const float PanelW = RowCount <= 3 ? 460.0f : FMath::Min(460.0f, (RowW - (RowCount - 1) * 20.0f) / RowCount);
	const float Stride = RowCount <= 3 ? 500.0f : PanelW + 20.0f;

	// The inner content scales down with the narrower panels: card art slots
	// and the KEY CARDS text width track the panel, so 4 decks fit without
	// anything spilling past its frame.
	const float ArtSlotW = FMath::Min(98.0f, (PanelW - 40.0f - 3.0f * 8.0f) / 4.0f);
	const float ArtCardW = ArtSlotW;
	const float ArtCardH = ArtCardW * 142.0f / 98.0f;
	const float ArtStride = ArtSlotW + 8.0f;

	for (int32 Row = 0; Row < RowCount; ++Row)
	{
		const int32 DeckIndex = FirstDeck + Row;
		if (!Decks.IsValidIndex(DeckIndex))
		{
			continue;
		}
		const FDADuelDeckOption& Option = Decks[DeckIndex];
		const FStarterDeckDef& Deck = Option.Deck;
		const bool bLegal = Option.Problem.IsEmpty();
		const float PX = 70.0f + Row * Stride;
		const float PY = 160.0f;
		const float PW = PanelW;
		const float PH = 650.0f;
		const float AX = DX(PX);
		const float AY = DY(PY);
		const float AW = DS(PW);
		const float AH = DS(PH);
		const bool bHover = DuelMousePosition.X >= AX && DuelMousePosition.X <= AX + AW
			&& DuelMousePosition.Y >= AY && DuelMousePosition.Y <= AY + AH;

		FLinearColor Accent = FLinearColor::FromSRGBColor(FColor::FromHex(Deck.Accent.Replace(TEXT("#"), TEXT(""))));
		Accent.A = 1.0f;
		FLinearColor PanelFill = bHover ? FLinearColor(0.055f, 0.09f, 0.125f, 0.98f) : FLinearColor(0.028f, 0.05f, 0.072f, 0.96f);
		DrawPanel(AX, AY, AW, AH, PanelFill, bHover ? Accent : DuelLine);
		if (bHover)
		{
			DrawRect(Accent, AX, AY, AW, 4.0f);
		}

		DrawShadowText(DuelFit(Deck.Name.ToUpper(), PW - 44.0f, 1.05f, true), Accent, DX(PX + 22.0f), DY(PY + 20.0f), GetFont(true), 1.05f * DuelScale, false);
		DrawShadowText(DuelFit(Deck.Subtitle.ToUpper(), PW - 44.0f, 0.7f), Muted, DX(PX + 22.0f), DY(PY + 52.0f), GetFont(false), 0.7f * DuelScale, false);
		DrawShadowText(FString::Printf(TEXT("%d MAIN  /  %d EXTRA"), Deck.Cards.Num(), Deck.Extra.Num()),
			Paper, DX(PX + 22.0f), DY(PY + 76.0f), GetFont(false), 0.62f * DuelScale, false);

		// A row of actual card scans makes the choice readable at a glance.
		TArray<const FCardRecord*> PreviewCards;
		TSet<int32> Shown;
		for (int32 CardId : Deck.Cards)
		{
			if (Shown.Contains(CardId)) continue;
			const FCardRecord* Record = Cards->FindCard(CardId);
			if (!Record || !Record->IsMonster()) continue;
			Shown.Add(CardId);
			PreviewCards.Add(Record);
		}
		PreviewCards.Sort([](const FCardRecord& A, const FCardRecord& B) { return A.Atk > B.Atk; });
		for (int32 ArtIndex = 0; ArtIndex < PreviewCards.Num() && ArtIndex < 4; ++ArtIndex)
		{
			FDuelCard Preview;
			Preview.Data = *PreviewCards[ArtIndex];
			DrawDuelCard(Preview, DX(PX + 20.0f + ArtIndex * ArtStride), DY(PY + 106.0f),
				DS(ArtCardW), DS(ArtCardH), false);
		}

		DrawWrappedText(Deck.Description, DX(PX + 22.0f), DY(PY + 258.0f), DS(PW - 44.0f),
			GetFont(false), 0.68f * DuelScale, Paper, 3.0f, 6);

		DrawPanel(DX(PX + 20.0f), DY(PY + 382.0f), DS(PW - 40.0f), DS(1.0f), FLinearColor(0.0f, 0.0f, 0.0f, 0.0f), DuelLine);
		DrawShadowText(TEXT("KEY CARDS"), Muted, DX(PX + 22.0f), DY(PY + 400.0f), GetFont(false), 0.62f * DuelScale, false);
		float NameY = PY + 426.0f;
		for (int32 NameIndex = 0; NameIndex < PreviewCards.Num() && NameIndex < 5; ++NameIndex)
		{
			const FCardRecord* Record = PreviewCards[NameIndex];
			// The preview holds monsters only: name on the left, ATK/DEF in a column on the right.
			DrawShadowText(DuelFit(Record->Name, PW - 144.0f, 0.63f), Paper,
				DX(PX + 22.0f), DY(NameY), GetFont(false), 0.63f * DuelScale, false);
			DrawShadowText(FString::Printf(TEXT("%d/%d"), Record->Atk, Record->Def), Muted,
				DX(PX + PW - 66.0f), DY(NameY), GetFont(false), 0.63f * DuelScale, true);
			NameY += 23.0f;
		}

		const float ButtonY = PY + PH - 64.0f;
		const bool bHoverButton = DuelMousePosition.X >= DX(PX + 20.0f) && DuelMousePosition.X <= DX(PX + PW - 20.0f)
			&& DuelMousePosition.Y >= DY(ButtonY) && DuelMousePosition.Y <= DY(ButtonY + 44.0f);
		DrawPanel(DX(PX + 20.0f), DY(ButtonY), DS(PW - 40.0f), DS(44.0f),
			bHoverButton && bLegal ? Accent * 0.9f : FLinearColor(0.03f, 0.06f, 0.09f, 0.98f), bLegal ? Accent : Muted);
		if (!bLegal)
		{
			DrawWrappedText(Option.Problem, DX(PX + 22.0f), DY(ButtonY - 44.0f), DS(PW - 44.0f),
				GetFont(false), 0.6f * DuelScale, FLinearColor(0.95f, 0.5f, 0.4f), 2.0f, 2);
		}
		DrawShadowText(DuelFit(bLegal ? FString::Printf(TEXT("DUEL %s   [%d]"), *DuelOpponentName.ToUpper(), Row + 1)
			: FString(TEXT("NOT READY TO DUEL")), PW - 56.0f, 0.88f),
			bLegal ? Accent : Muted, DX(PX + PW * 0.5f), DY(ButtonY + 12.0f), GetFont(false), 0.88f * DuelScale, true);
		AddDuelHit(TEXT("deck"), DeckIndex, DX(PX), DY(PY), DS(PW), DS(PH), Deck.Id);
	}

	// Pagination footer, mirroring the duel choice panel's PREV/NEXT buttons.
	if (PageCount > 1)
	{
		DrawDuelButton(TEXT("< PREV"), TEXT("deckprev"), 0, 645.0f, 822.0f, 150.0f, 30.0f,
			DeckSelectPage > 0, FLinearColor(0.38f, 0.58f, 0.74f));
		DrawDuelButton(TEXT("NEXT >"), TEXT("decknext"), 0, 805.0f, 822.0f, 150.0f, 30.0f,
			DeckSelectPage < PageCount - 1, FLinearColor(0.38f, 0.58f, 0.74f));
		DrawShadowText(FString::Printf(TEXT("PAGE %d / %d"), DeckSelectPage + 1, PageCount), Muted,
			DX(800.0f), DY(862.0f), GetFont(false), 0.55f * DuelScale, true);
	}

	if (Art)
	{
		DrawShadowText(TEXT("Card scans: YGOPRODeck  /  Fan project - not affiliated with Konami"),
			FLinearColor(0.35f, 0.45f, 0.52f, 1.0f), DX(70.0f), DY(842.0f), GetFont(false), 0.55f * DuelScale, false);
	}
}

void FDADuelUI::DrawDuelPortrait(const FString& CharacterId, float X, float Y, float W, float H,
	const FLinearColor& Accent, float Alpha, bool bFaceCrop, const FString& Expression)
{
	const float A = FMath::Clamp(Alpha, 0.0f, 1.0f);
	// The portraits are flattened onto this exact panel colour so their square
	// texture edges disappear into the frame after sRGB import.
	DrawPanel(X, Y, W, H, FLinearColor::FromSRGBColor(FColor(38, 53, 65)) * FLinearColor(1.0f, 1.0f, 1.0f, A),
		FLinearColor(Accent.R, Accent.G, Accent.B, 0.85f * A));
	UTexture2D* Portrait = nullptr;
	if (!Expression.IsEmpty() && !bFaceCrop && GetPortraitArt())
	{
		Portrait = GetPortraitArt()->GetExpression(CharacterId, Expression);
	}
	if (!Portrait && GetPortraitArt())
	{
		Portrait = GetPortraitArt()->GetPortrait(CharacterId, bFaceCrop);
	}
	if (Portrait)
	{
		DrawTexture(Portrait, X + 2.0f, Y + 2.0f, W - 4.0f, H - 4.0f, 0.0f, 0.0f, 1.0f, 1.0f,
			FLinearColor(1.0f, 1.0f, 1.0f, A));
	}
	else
	{
		DrawShadowText(CharacterId.Left(1).ToUpper(), Accent, X + W * 0.5f, Y + H * 0.5f - 14.0f,
			GetFont(true), 1.4f, true);
	}
	DrawRect(FLinearColor(Accent.R, Accent.G, Accent.B, 0.9f * A), X, Y, W, 2.0f);
	DrawRect(FLinearColor(Accent.R, Accent.G, Accent.B, 0.55f * A), X, Y + H - 2.0f, W, 2.0f);
}

void FDADuelUI::DrawDuelCardFace(int32 CardId, bool bFaceDown, float X, float Y, float W, float H, float Alpha)
{
	const float A = FMath::Clamp(Alpha, 0.0f, 1.0f);
	FLinearColor Border = FLinearColor(0.30f, 0.38f, 0.44f, 0.75f * A);
	FLinearColor Fill = FLinearColor(0.02f, 0.035f, 0.05f, A);
	UCardDatabaseSubsystem* Cards = GetGameInstance() ? GetGameInstance()->GetSubsystem<UCardDatabaseSubsystem>() : nullptr;
	const FCardRecord* Record = Cards ? Cards->FindCard(CardId) : nullptr;
	if (Record && !bFaceDown)
	{
		if (Record->IsSpell()) Border = FLinearColor(0.22f, 0.62f, 0.52f, 0.9f * A);
		else if (Record->IsTrap()) Border = FLinearColor(0.52f, 0.34f, 0.74f, 0.9f * A);
		else if (Record->CardType.Contains(TEXT("Fusion"))) Border = FLinearColor(0.84f, 0.62f, 0.26f, 0.95f * A);
	}
	DrawRect(FLinearColor(0.0f, 0.0f, 0.0f, 0.5f * A), X + 3.0f, Y + 4.0f, W, H);
	DrawRect(Border, X, Y, W, H);
	DrawRect(Fill, X + 1.0f, Y + 1.0f, W - 2.0f, H - 2.0f);
	UCardArtSubsystem* Art = GetCardArt();
	UTexture2D* Texture = bFaceDown ? (Art ? Art->GetCardBack() : nullptr) : (Art ? Art->GetCardArt(CardId) : nullptr);
	if (Texture)
	{
		DrawTexture(Texture, X + 1.5f, Y + 1.5f, W - 3.0f, H - 3.0f, 0.0f, 0.0f, 1.0f, 1.0f,
			FLinearColor(1.0f, 1.0f, 1.0f, A));
	}
	else if (Record && !bFaceDown)
	{
		DrawWrappedText(Record->Name, X + 4.0f, Y + 8.0f, W - 8.0f, GetFont(false),
			FMath::Max(0.36f, 0.44f * DuelScale), FLinearColor(Paper.R, Paper.G, Paper.B, A), 1.0f);
	}
}

void FDADuelUI::DrawDuelHudBar(const FDuelSide& Side, const FString& CharacterId, float X, float Y,
	const FLinearColor& Accent, bool bRight, float LpDisplay)
{
	const float W = 420.0f;
	const float H = 88.0f;
	DrawPanel(DX(X), DY(Y), DS(W), DS(H), FLinearColor(0.022f, 0.042f, 0.062f, 0.96f), Accent);
	DrawRect(Accent, DX(X), DY(Y), DS(W), 3.0f);
	const float PortraitX = bRight ? X + W - 78.0f : X + 12.0f;
	const float Pulse = Side.Owner == EDuelOwner::Player ? DuelPlayerPortraitPulse : DuelOpponentPortraitPulse;
	const float PortraitSize = 64.0f + Pulse * 6.0f;
	DrawDuelPortrait(CharacterId, DX(PortraitX - (PortraitSize - 64.0f) * 0.5f),
		DY(Y + 12.0f - (PortraitSize - 64.0f) * 0.5f), DS(PortraitSize), DS(PortraitSize), Accent, 1.0f, true);

	const float TextX = bRight ? X + 18.0f : X + 88.0f;
	DrawShadowText(DuelFit(Side.Name.ToUpper(), 310.0f, 0.86f), Accent, DX(TextX), DY(Y + 9.0f), GetFont(false), 0.86f * DuelScale, false);
	const bool bLow = LpDisplay <= 2000.0f;
	const FString LpText = FString::Printf(TEXT("%d LP"), FMath::RoundToInt(LpDisplay));
	DrawShadowText(LpText,
		bLow ? FLinearColor(0.98f, 0.38f, 0.32f) : Paper, DX(TextX), DY(Y + 31.0f),
		GetFont(true), 1.18f * DuelScale, false);
	DrawShadowText(FString::Printf(TEXT("HAND %d    DECK %d    GRAVE %d"),
		Side.Hand.Num(), Side.Deck.Num(), Side.Graveyard.Num()), Muted, DX(TextX), DY(Y + 70.0f),
		GetFont(false), 0.58f * DuelScale, false);

	// The bar starts after the number, however many digits it has.
	float LpW = 0.0f;
	float LpH = 0.0f;
	GetTextSize(LpText, LpW, LpH, GetFont(true), DuelTextScale(1.18f * DuelScale));
	const float BarX = TextX + FMath::Max(138.0f, LpW / FMath::Max(DuelScale, 0.01f) + 12.0f);
	const float BarW = FMath::Min(150.0f, (bRight ? PortraitX : X + W) - 16.0f - BarX);
	const float BarY = Y + 48.0f;
	DrawRect(FLinearColor(0.02f, 0.03f, 0.04f, 0.9f), DX(BarX), DY(BarY), DS(BarW), DS(7.0f));
	const float Ratio = FMath::Clamp(LpDisplay / 8000.0f, 0.0f, 1.0f);
	DrawRect(bLow ? FLinearColor(0.9f, 0.28f, 0.24f) : Accent, DX(BarX), DY(BarY), DS(BarW * Ratio), DS(7.0f));

	const float Hit = Side.Owner == EDuelOwner::Player ? DuelPlayerLpHit : DuelOpponentLpHit;
	if (Hit > 0.0f)
	{
		DrawRect(FLinearColor(1.0f, 0.15f, 0.08f, 0.18f * Hit), DX(X), DY(Y), DS(W), DS(H));
	}

	const float PulseGlow = Side.Owner == EDuelOwner::Player ? DuelPlayerPortraitPulse : DuelOpponentPortraitPulse;
	if (PulseGlow > 0.0f)
	{
		DrawRect(FLinearColor(Accent.R, Accent.G, Accent.B, 0.12f * PulseGlow), DX(PortraitX) - 3.0f,
			DY(Y + 12.0f) - 3.0f, DS(70.0f), DS(70.0f));
	}
}

void FDADuelUI::DrawDuelFxFrame(const FLinearColor& Color, float X, float Y, float W, float H, float Thickness)
{
	DrawRect(Color, X, Y, W, Thickness);
	DrawRect(Color, X, Y + H - Thickness, W, Thickness);
	DrawRect(Color, X, Y, Thickness, H);
	DrawRect(Color, X + W - Thickness, Y, Thickness, H);
}

void FDADuelUI::DrawDuelFxDraw(const FDuelFx& Fx, float T, float Ease, const FLinearColor& SideColor)
{
	const float Arc = FMath::Sin(T * PI) * (Fx.Side == EDuelOwner::Player ? -42.0f : 42.0f);
	const float CX = FMath::Lerp(Fx.Source.X, Fx.Target.X, Ease);
	const float CY = FMath::Lerp(Fx.Source.Y, Fx.Target.Y, Ease) + Arc;
	const float W = FMath::Lerp(44.0f, 72.0f, Ease);
	const float H = W * 1.45f;
	for (int32 Ghost = 2; Ghost >= 1; --Ghost)
	{
		const float GhostEase = FMath::Clamp(Ease - Ghost * 0.07f, 0.0f, 1.0f);
		const float GX = FMath::Lerp(Fx.Source.X, Fx.Target.X, GhostEase);
		const float GY = FMath::Lerp(Fx.Source.Y, Fx.Target.Y, GhostEase) + Arc;
		DrawDuelCardFace(Fx.CardId, Fx.bFaceDown, DX(GX) - DS(W * 0.5f),
			DY(GY) - DS(H * 0.5f) - DS(Ghost * 5.0f), DS(W), DS(H),
			0.16f * (1.0f - T) / Ghost);
	}
	DrawDuelCardFace(Fx.CardId, Fx.bFaceDown, DX(CX) - DS(W) * 0.5f, DY(CY) - DS(H) * 0.5f,
		DS(W), DS(H), FMath::Clamp(T * 4.0f, 0.0f, 1.0f) * (1.0f - FMath::Pow(T, 8.0f)));
	DrawRect(FLinearColor(SideColor.R, SideColor.G, SideColor.B, 0.16f * (1.0f - T)),
		DX(CX) - DS(W) * 0.7f, DY(CY) - DS(H) * 0.7f, DS(W) * 1.4f, DS(H) * 1.4f);
	// A small glint at the card's destination.
	const float Glint = FMath::Clamp((T - 0.7f) / 0.3f, 0.0f, 1.0f);
	if (Glint > 0.0f)
	{
		DrawLine(DX(Fx.Target.X - 20.0f), DY(Fx.Target.Y), DX(Fx.Target.X + 20.0f),
			DY(Fx.Target.Y), FLinearColor(1.0f, 0.94f, 0.72f, 0.55f * (1.0f - Glint)), 2.0f);
		DrawLine(DX(Fx.Target.X), DY(Fx.Target.Y - 24.0f), DX(Fx.Target.X),
			DY(Fx.Target.Y + 24.0f), FLinearColor(1.0f, 0.94f, 0.72f, 0.55f * (1.0f - Glint)), 2.0f);
	}
}

void FDADuelUI::DrawDuelFxSummon(const FDuelFx& Fx, float T)
{
	const bool bSummon = Fx.Type == EDuelVisualEventType::Summon;
	const FLinearColor RingColor = bSummon
		? FLinearColor(0.94f, 0.78f, 0.34f) : FLinearColor(0.38f, 0.62f, 0.88f);
	const float Ring = 1.0f + T * 1.5f;
	const float RingAlpha = (1.0f - T) * 0.5f;

	// A soft column of light sells the card arriving on the field.
	for (int32 I = 0; I < 4; ++I)
	{
		const float Spread = 42.0f + I * 18.0f;
		const float ColumnAlpha = (1.0f - T) * (0.10f - I * 0.018f);
		DrawRect(FLinearColor(RingColor.R, RingColor.G, RingColor.B, FMath::Max(0.0f, ColumnAlpha)),
			DX(Fx.Target.X - Spread), DY(Fx.Target.Y - 130.0f - I * 8.0f),
			DS(Spread * 2.0f), DS(210.0f + I * 12.0f));
	}

	DrawDuelFxFrame(FLinearColor(RingColor.R, RingColor.G, RingColor.B, RingAlpha),
		DX(Fx.Target.X) - DS(58.0f * Ring), DY(Fx.Target.Y) - DS(78.0f * Ring),
		DS(116.0f * Ring), DS(156.0f * Ring), FMath::Max(1.0f, DS(2.0f)));

	// The card itself drops from the hand and settles into the zone.
	const float CardT = FMath::Clamp(T / 0.62f, 0.0f, 1.0f);
	if (CardT < 1.0f)
	{
		const float CardEase = FMath::InterpEaseOut(0.0f, 1.0f, CardT, 2.0f);
		const float CX = FMath::Lerp(Fx.Source.X, Fx.Target.X, CardEase);
		const float CY = FMath::Lerp(Fx.Source.Y, Fx.Target.Y, CardEase)
			+ FMath::Sin(CardT * PI) * -20.0f;
		const float CardW = FMath::Lerp(62.0f, 86.0f, CardEase);
		const float CardH = CardW * 1.45f;
		DrawDuelCardFace(Fx.CardId, Fx.bFaceDown || !bSummon, DX(CX) - DS(CardW) * 0.5f,
			DY(CY) - DS(CardH) * 0.5f, DS(CardW), DS(CardH),
			FMath::Clamp(CardT * 4.0f, 0.0f, 1.0f) * (1.0f - FMath::Pow(CardT, 5.0f)));
	}

	if (!Fx.Text.IsEmpty())
	{
		DrawShadowText(Fx.Text.ToUpper(), RingColor, DX(Fx.Target.X), DY(Fx.Target.Y - 108.0f),
			GetFont(false), 0.62f * DuelScale, true);
	}
}

void FDADuelUI::DrawDuelFxSpellTrap(const FDuelFx& Fx, float T)
{
	const bool bSpell = Fx.Type == EDuelVisualEventType::Spell;
	const FLinearColor Color = bSpell
		? FLinearColor(0.26f, 0.86f, 0.64f) : FLinearColor(0.76f, 0.48f, 0.98f);
	const float Pulse = 1.0f + FMath::Sin(T * PI) * 0.7f;
	const float Aura = (1.0f - T);

	// Rotating rune ring at the card's destination.
	DrawDuelFxFrame(FLinearColor(Color.R, Color.G, Color.B, 0.36f * Aura),
		DX(Fx.Target.X) - DS(58.0f * Pulse), DY(Fx.Target.Y) - DS(80.0f * Pulse),
		DS(116.0f * Pulse), DS(160.0f * Pulse), FMath::Max(1.0f, DS(2.0f)));
	for (int32 Rune = 0; Rune < 8; ++Rune)
	{
		const float Angle = Rune * PI * 0.25f + T * 1.6f;
		const float Inner = 68.0f;
		const float Outer = 84.0f;
		DrawLine(DX(Fx.Target.X + FMath::Cos(Angle) * Inner),
			DY(Fx.Target.Y + FMath::Sin(Angle) * Inner * 1.32f),
			DX(Fx.Target.X + FMath::Cos(Angle) * Outer),
			DY(Fx.Target.Y + FMath::Sin(Angle) * Outer * 1.32f),
			FLinearColor(Color.R, Color.G, Color.B, 0.42f * Aura), 2.0f);
	}

	// Casting flash at the hand.
	const float Cast = FMath::Clamp(T / 0.22f, 0.0f, 1.0f);
	DrawRect(FLinearColor(Color.R, Color.G, Color.B, 0.22f * (1.0f - Cast)),
		DX(Fx.Source.X) - DS(40.0f + Cast * 28.0f), DY(Fx.Source.Y) - DS(54.0f + Cast * 38.0f),
		DS(80.0f + Cast * 56.0f), DS(108.0f + Cast * 76.0f));

	DrawLine(DX(Fx.Source.X), DY(Fx.Source.Y), DX(Fx.Target.X), DY(Fx.Target.Y),
		FLinearColor(Color.R, Color.G, Color.B, 0.52f * Aura), 3.0f);
	const float CardT = FMath::Clamp(T / 0.55f, 0.0f, 1.0f);
	if (CardT < 1.0f)
	{
		const float CX = FMath::Lerp(Fx.Source.X, Fx.Target.X, FMath::InterpEaseOut(0.0f, 1.0f, CardT, 2.0f));
		const float CY = FMath::Lerp(Fx.Source.Y, Fx.Target.Y, FMath::InterpEaseOut(0.0f, 1.0f, CardT, 2.0f));
		const float Spin = FMath::Sin(CardT * PI) * 10.0f;
		DrawDuelCardFace(Fx.CardId, false, DX(CX) - DS(36.0f), DY(CY) - DS(52.0f) - DS(Spin),
			DS(72.0f), DS(104.0f), (1.0f - CardT * 0.5f));
	}
	// The card itself already carries its name; a large floating label
	// here covered the row above the Spell & Trap Zone.
}

void FDADuelUI::DrawDuelFxAttack(const FDuelFx& Fx, float T)
{
	const float Charge = FMath::Clamp(T / 0.24f, 0.0f, 1.0f);
	const float StrikeT = FMath::Clamp((T - 0.20f) / 0.40f, 0.0f, 1.0f);
	const float ReturnT = FMath::Clamp((T - 0.66f) / 0.34f, 0.0f, 1.0f);
	const float Travel = StrikeT < 1.0f
		? FMath::InterpEaseOut(0.0f, 1.0f, StrikeT, 2.0f)
		: 1.0f - FMath::InterpEaseIn(0.0f, 1.0f, ReturnT, 2.0f);
	const float Arc = FMath::Sin(T * PI) * -14.0f;
	const FVector2D CardPos = FVector2D(
		FMath::Lerp(Fx.Source.X, Fx.Target.X, Travel * 0.76f),
		FMath::Lerp(Fx.Source.Y, Fx.Target.Y, Travel * 0.76f) + Arc * Travel);
	const float CardW = 80.0f;
	const float CardH = 116.0f;

	// Anticipation: a tightening ring at the attacker's zone.
	if (T < 0.28f)
	{
		const float R = 44.0f + Charge * 26.0f;
		const float A = (1.0f - Charge) * 0.55f;
		DrawDuelFxFrame(FLinearColor(1.0f, 0.82f, 0.38f, A), DX(Fx.Source.X) - DS(R),
			DY(Fx.Source.Y) - DS(R * 1.35f), DS(R * 2.0f), DS(R * 2.7f),
			FMath::Max(1.0f, DS(2.0f)));
	}

	// Motion ghosts behind the attacking card.
	for (int32 Ghost = 3; Ghost >= 1; --Ghost)
	{
		const float GhostTravel = FMath::Clamp(Travel - Ghost * 0.055f, 0.0f, 1.0f);
		const float GhostX = FMath::Lerp(Fx.Source.X, Fx.Target.X, GhostTravel * 0.76f);
		const float GhostY = FMath::Lerp(Fx.Source.Y, Fx.Target.Y, GhostTravel * 0.76f)
			+ Arc * GhostTravel;
		DrawDuelCardFace(Fx.CardId, false, DX(GhostX) - DS(CardW) * 0.5f,
			DY(GhostY) - DS(CardH) * 0.5f, DS(CardW), DS(CardH),
			0.10f * (1.0f - T) * (4 - Ghost) * 0.33f);
	}

	// Speed lines between the card and the target.
	const float SpeedAlpha = FMath::Sin(T * PI) * 0.75f;
	for (int32 LineOffset = -1; LineOffset <= 1; ++LineOffset)
	{
		const float Offset = LineOffset * 11.0f;
		DrawLine(DX(CardPos.X + Offset), DY(CardPos.Y + Offset * 0.35f),
			DX(Fx.Target.X + Offset * 0.6f), DY(Fx.Target.Y + Offset * 0.35f),
			FLinearColor(1.0f, 0.82f, 0.40f, 0.55f * SpeedAlpha), 2.0f);
	}

	DrawDuelCardFace(Fx.CardId, false, DX(CardPos.X) - DS(CardW) * 0.5f,
		DY(CardPos.Y) - DS(CardH) * 0.5f, DS(CardW), DS(CardH),
		FMath::Clamp(0.35f + Travel * 0.9f, 0.0f, 1.0f));

	// Impact starburst and a short white flash at contact.
	const float Impact = FMath::Clamp((T - 0.55f) / 0.18f, 0.0f, 1.0f);
	if (Impact > 0.0f)
	{
		const float R = 24.0f + Impact * 46.0f;
		const float A = 1.0f - Impact;
		DrawDuelFxFrame(FLinearColor(1.0f, 0.88f, 0.55f, 0.55f * A),
			DX(Fx.Target.X) - DS(R), DY(Fx.Target.Y) - DS(R), DS(R * 2.0f), DS(R * 2.0f),
			FMath::Max(1.0f, DS(2.0f)));
		for (int32 Ray = 0; Ray < 8; ++Ray)
		{
			const float Angle = Ray * PI * 0.25f + 0.2f;
			DrawLine(DX(Fx.Target.X + FMath::Cos(Angle) * R * 0.45f),
				DY(Fx.Target.Y + FMath::Sin(Angle) * R * 0.45f),
				DX(Fx.Target.X + FMath::Cos(Angle) * R * 1.35f),
				DY(Fx.Target.Y + FMath::Sin(Angle) * R * 1.35f),
				FLinearColor(1.0f, 0.76f, 0.34f, 0.55f * A), 2.0f);
		}
		DrawRect(FLinearColor(1.0f, 0.96f, 0.86f, 0.22f * A), DX(Fx.Target.X) - DS(R * 0.7f),
			DY(Fx.Target.Y) - DS(R * 0.7f), DS(R * 1.4f), DS(R * 1.4f));
	}
}

void FDADuelUI::DrawDuelFxDamage(const FDuelFx& Fx, float T, float OffsetX)
{
	const bool bDamage = Fx.Type == EDuelVisualEventType::Damage;
	const FLinearColor Color = bDamage ? FLinearColor(1.0f, 0.40f, 0.32f) : FLinearColor(0.50f, 0.94f, 0.60f);
	const float Rise = T * 58.0f;
	const FString Number = FString::Printf(TEXT("%s%d"), bDamage ? TEXT("-") : TEXT("+"), Fx.Amount);
	const float Pop = 1.0f + (1.0f - T) * 0.55f;

	// Impact/support burst behind the floating number.
	const float Burst = FMath::Clamp(T / 0.4f, 0.0f, 1.0f);
	const float Radius = 28.0f + Burst * 58.0f;
	DrawDuelFxFrame(FLinearColor(Color.R, Color.G, Color.B, 0.34f * (1.0f - Burst)),
		DX(Fx.Source.X) - DS(Radius), DY(Fx.Source.Y) - DS(Radius),
		DS(Radius * 2.0f), DS(Radius * 2.0f), FMath::Max(1.0f, DS(2.0f)));
	for (int32 Ray = 0; Ray < 8; ++Ray)
	{
		const float Angle = Ray * PI * 0.25f + (bDamage ? 0.15f : 0.35f);
		DrawLine(DX(Fx.Source.X + FMath::Cos(Angle) * Radius * 0.55f),
			DY(Fx.Source.Y + FMath::Sin(Angle) * Radius * 0.55f),
			DX(Fx.Source.X + FMath::Cos(Angle) * Radius * 1.2f),
			DY(Fx.Source.Y + FMath::Sin(Angle) * Radius * 1.2f),
			FLinearColor(Color.R, Color.G, Color.B, 0.42f * (1.0f - Burst)), 2.0f);
	}

	if (bDamage)
	{
		DrawRect(FLinearColor(1.0f, 0.20f, 0.14f, 0.10f * (1.0f - T)), 0.0f, 0.0f,
			Canvas->ClipX, Canvas->ClipY);
	}
	else
	{
		for (int32 Spark = 0; Spark < 6; ++Spark)
		{
			const float Angle = Spark * PI / 3.0f + Fx.Elapsed * 1.2f;
			const float SparkR = 26.0f + Spark * 13.0f;
			const float SparkY = FMath::Sin(T * PI + Spark) * 10.0f - T * 40.0f;
			DrawRect(FLinearColor(0.55f, 1.0f, 0.62f, 0.6f * (1.0f - T)),
				DX(Fx.Source.X + FMath::Cos(Angle) * SparkR),
				DY(Fx.Source.Y + SparkY + FMath::Sin(Angle) * 10.0f),
				DS(5.0f), DS(9.0f));
		}
	}

	DrawShadowText(Number, Color, DX(Fx.Source.X + OffsetX), DY(Fx.Source.Y + 18.0f - Rise),
		GetFont(true), (1.2f * Pop) * DuelScale, true);
	if (bDamage && Fx.Amount >= 2000)
	{
		DrawShadowText(TEXT("CRITICAL"), FLinearColor(1.0f, 0.78f, 0.38f), DX(Fx.Source.X + OffsetX),
			DY(Fx.Source.Y - 14.0f - Rise * 0.35f), GetFont(false), 0.62f * DuelScale, true);
	}
	if (!Fx.Text.IsEmpty())
	{
		DrawShadowText(Fx.Text, Color, DX(Fx.Source.X + OffsetX), DY(Fx.Source.Y + 42.0f - Rise * 0.65f),
			GetFont(false), 0.5f * DuelScale, true);
	}
}

void FDADuelUI::DrawDuelFxDestroy(const FDuelFx& Fx, float T, float Ease)
{
	const float GhostAlpha = (1.0f - T) * 0.9f;
	const float W = FMath::Lerp(88.0f, 22.0f, Ease);
	const float H = W * 1.45f;
	DrawDuelCardFace(Fx.CardId, false, DX(Fx.Source.X) - DS(W) * 0.5f,
		DY(Fx.Source.Y) - DS(H) * 0.5f, DS(W), DS(H), GhostAlpha);

	// Implosion ring, then card shards flying outward.
	const float Ring = 34.0f + T * 74.0f;
	DrawDuelFxFrame(FLinearColor(1.0f, 0.72f, 0.32f, 0.45f * (1.0f - T)),
		DX(Fx.Source.X) - DS(Ring), DY(Fx.Source.Y) - DS(Ring * 1.35f),
		DS(Ring * 2.0f), DS(Ring * 2.7f), FMath::Max(1.0f, DS(2.0f)));
	for (int32 Shard = 0; Shard < 10; ++Shard)
	{
		const float Angle = Shard * PI * 0.2f + 0.3f;
		const float Distance = 16.0f + T * (48.0f + (Shard % 3) * 18.0f);
		const float SX = Fx.Source.X + FMath::Cos(Angle) * Distance;
		const float SY = Fx.Source.Y + FMath::Sin(Angle) * Distance * 1.25f - T * 16.0f;
		const float Size = 7.0f - T * 4.0f;
		DrawRect(FLinearColor(1.0f, 0.78f, 0.42f, 0.55f * (1.0f - T)),
			DX(SX), DY(SY), DS(Size), DS(Size * 1.8f));
	}
	for (int32 Slash = 0; Slash < 4; ++Slash)
	{
		const float Offset = (Slash - 1.5f) * 22.0f;
		DrawLine(DX(Fx.Source.X - 42.0f + Offset), DY(Fx.Source.Y - 60.0f),
			DX(Fx.Source.X + 42.0f + Offset), DY(Fx.Source.Y + 60.0f),
			FLinearColor(1.0f, 0.80f, 0.44f, 0.55f * (1.0f - T)), 2.0f);
	}
}

void FDADuelUI::DrawDuelFxTransfer(const FDuelFx& Fx, float T, float Ease, const FLinearColor& SideColor)
{
	FLinearColor Color = SideColor;
	if (Fx.Type == EDuelVisualEventType::Discard) Color = FLinearColor(0.88f, 0.48f, 0.38f);
	else if (Fx.Type == EDuelVisualEventType::Banish) Color = FLinearColor(0.72f, 0.46f, 0.96f);
	else if (Fx.Type == EDuelVisualEventType::Search) Color = FLinearColor(0.42f, 0.88f, 0.78f);
	else if (Fx.Type == EDuelVisualEventType::Mill) Color = FLinearColor(0.62f, 0.58f, 0.48f);
	else if (Fx.Type == EDuelVisualEventType::Return) Color = FLinearColor(0.46f, 0.82f, 0.52f);

	const float Arc = FMath::Sin(T * PI) * (Fx.Type == EDuelVisualEventType::Search ? -26.0f : 26.0f);
	const float CX = FMath::Lerp(Fx.Source.X, Fx.Target.X, Ease);
	const float CY = FMath::Lerp(Fx.Source.Y, Fx.Target.Y, Ease) + Arc;
	const float W = FMath::Lerp(52.0f, 40.0f, Ease);
	const float H = W * 1.45f;
	DrawDuelCardFace(Fx.CardId, Fx.bFaceDown, DX(CX) - DS(W) * 0.5f, DY(CY) - DS(H) * 0.5f,
		DS(W), DS(H), FMath::Clamp(T * 5.0f, 0.0f, 1.0f) * (1.0f - FMath::Pow(T, 6.0f)));
	DrawRect(FLinearColor(Color.R, Color.G, Color.B, 0.14f * (1.0f - T)),
		DX(CX) - DS(W) * 0.75f, DY(CY) - DS(H) * 0.75f, DS(W) * 1.5f, DS(H) * 1.5f);
	if (!Fx.Text.IsEmpty())
	{
		DrawShadowText(Fx.Text.ToUpper(), Color, DX(CX), DY(CY - 78.0f),
			GetFont(false), 0.52f * DuelScale, true);
	}
}

void FDADuelUI::DrawDuelFxPosition(const FDuelFx& Fx, float T)
{
	const float Ring = 1.0f + T * 1.2f;
	const float RingAlpha = (1.0f - T) * 0.7f;
	const FLinearColor Color(0.54f, 0.78f, 0.98f, RingAlpha);
	DrawDuelFxFrame(Color, DX(Fx.Target.X) - DS(50.0f * Ring), DY(Fx.Target.Y) - DS(68.0f * Ring),
		DS(100.0f * Ring), DS(136.0f * Ring), FMath::Max(1.0f, DS(2.0f)));
	DrawRect(FLinearColor(0.08f, 0.16f, 0.24f, 0.06f * (1.0f - T)),
		DX(Fx.Target.X) - DS(45.0f * Ring), DY(Fx.Target.Y) - DS(63.0f * Ring),
		DS(90.0f * Ring), DS(126.0f * Ring));
	if (!Fx.Text.IsEmpty())
	{
		DrawShadowText(Fx.Text.ToUpper(), Color, DX(Fx.Target.X), DY(Fx.Target.Y - 84.0f),
			GetFont(false), 0.55f * DuelScale, true);
	}
}

void FDADuelUI::DrawDuelFxFusion(const FDuelFx& Fx, float T)
{
	const bool bFusion = Fx.Type == EDuelVisualEventType::Fusion;
	const FLinearColor Color = bFusion ? FLinearColor(0.94f, 0.72f, 0.28f) : FLinearColor(0.94f, 0.48f, 0.28f);
	DrawRect(FLinearColor(0.0f, 0.0f, 0.0f, 0.30f * (1.0f - T)), 0.0f, 0.0f,
		Canvas->ClipX, Canvas->ClipY);
	const float Inflate = FMath::Clamp(T / 0.28f, 0.0f, 1.0f);
	const float CardW = FMath::Lerp(40.0f, 132.0f, FMath::InterpEaseOut(0.0f, 1.0f, Inflate, 2.0f));
	const float CardH = CardW * 1.45f;
	const float Spin = T * 260.0f;
	for (int32 I = 0; I < 2; ++I)
	{
		const float R = 80.0f + I * 28.0f + FMath::Sin(T * PI * 2.0f + I) * 8.0f;
		DrawDuelFxFrame(FLinearColor(Color.R, Color.G, Color.B, 0.22f * (1.0f - T)),
			DX(Fx.Target.X) - DS(R), DY(Fx.Target.Y) - DS(R), DS(R * 2.0f), DS(R * 2.0f),
			FMath::Max(1.0f, DS(2.0f)));
	}
	DrawRect(FLinearColor(Color.R, Color.G, Color.B, 0.06f * (1.0f - T)),
		DX(Fx.Target.X) - DS(86.0f), DY(Fx.Target.Y) - DS(86.0f), DS(172.0f), DS(172.0f));
	DrawDuelCardFace(Fx.CardId, false, DX(Fx.Target.X) - DS(CardW) * 0.5f,
		DY(Fx.Target.Y) - DS(CardH) * 0.5f, DS(CardW), DS(CardH), Inflate);
	const float RayLength = 170.0f + 12.0f * FMath::Sin(Spin);
	for (int32 Ray = 0; Ray < 12; ++Ray)
	{
		const float Angle = Spin * PI / 180.0f + Ray * PI / 6.0f;
		const float Inner = 92.0f;
		DrawLine(DX(Fx.Target.X + FMath::Cos(Angle) * Inner),
			DY(Fx.Target.Y + FMath::Sin(Angle) * Inner),
			DX(Fx.Target.X + FMath::Cos(Angle) * RayLength),
			DY(Fx.Target.Y + FMath::Sin(Angle) * RayLength),
			FLinearColor(Color.R, Color.G, Color.B, 0.26f * (1.0f - T)), 2.0f);
	}
	const float Seal = 118.0f;
	for (int32 Tick = 0; Tick < 16; ++Tick)
	{
		const float Angle = -Spin * PI / 220.0f + Tick * PI / 8.0f;
		DrawLine(DX(Fx.Target.X + FMath::Cos(Angle) * Seal),
			DY(Fx.Target.Y + FMath::Sin(Angle) * Seal * 1.16f),
			DX(Fx.Target.X + FMath::Cos(Angle) * (Seal + 14.0f)),
			DY(Fx.Target.Y + FMath::Sin(Angle) * (Seal + 14.0f) * 1.16f),
			FLinearColor(Color.R, Color.G, Color.B, 0.36f * (1.0f - T)), 2.0f);
	}
	if (!Fx.Text.IsEmpty())
	{
		DrawShadowText(Fx.Text.ToUpper(), Paper, DX(Fx.Target.X), DY(Fx.Target.Y + 118.0f),
			GetFont(false), 0.52f * DuelScale, true);
	}
}

void FDADuelUI::DrawDuelFxCost(const FDuelFx& Fx, float T, float Alpha)
{
	const FLinearColor Color(0.98f, 0.78f, 0.34f, Alpha);
	const float Rise = T * 48.0f;
	DrawShadowText(FString::Printf(TEXT("-%d LP"), Fx.Amount), Color,
		DX(Fx.Source.X), DY(Fx.Source.Y + 12.0f - Rise), GetFont(false),
		(0.88f + (1.0f - T) * 0.25f) * DuelScale, true);
	if (!Fx.Text.IsEmpty())
	{
		DrawShadowText(Fx.Text.ToUpper(), Color, DX(Fx.Source.X), DY(Fx.Source.Y + 36.0f - Rise * 0.6f),
			GetFont(false), 0.44f * DuelScale, true);
	}
}

void FDADuelUI::DrawDuelFxCounter(const FDuelFx& Fx, float T)
{
	const float Ring = 1.0f + T * 0.9f;
	const FLinearColor Color(0.98f, 0.80f, 0.30f, (1.0f - T) * 0.85f);
	DrawDuelFxFrame(Color, DX(Fx.Target.X) - DS(42.0f * Ring), DY(Fx.Target.Y) - DS(58.0f * Ring),
		DS(84.0f * Ring), DS(116.0f * Ring), FMath::Max(1.0f, DS(2.0f)));
	for (int32 I = 0; I < 6; ++I)
	{
		const float Angle = I * PI / 3.0f + T * 2.0f;
		DrawRect(Color, DX(Fx.Target.X + FMath::Cos(Angle) * 54.0f * Ring),
			DY(Fx.Target.Y + FMath::Sin(Angle) * 70.0f * Ring), DS(5.0f), DS(5.0f));
	}
	DrawShadowText(FString::Printf(TEXT("%s +1"), *Fx.Text.ToUpper()), Color,
		DX(Fx.Target.X), DY(Fx.Target.Y - 88.0f), GetFont(false), 0.52f * DuelScale, true);
	if (Fx.Amount > 1)
	{
		DrawShadowText(FString::Printf(TEXT("x%d"), Fx.Amount), Color,
			DX(Fx.Target.X), DY(Fx.Target.Y - 66.0f), GetFont(false), 0.46f * DuelScale, true);
	}
}

void FDADuelUI::DrawDuelFxEffect(const FDuelFx& Fx, float T, float Alpha)
{
	DrawShadowText(Fx.Text.ToUpper(), FLinearColor(0.80f, 0.90f, 1.0f, Alpha),
		DX(Fx.Target.X), DY(Fx.Target.Y - 20.0f * T), GetFont(false), 0.58f * DuelScale, true);
}

void FDADuelUI::DrawDuelFx()
{
	for (const FDuelFx& Fx : DuelFx)
	{
		const float Local = Fx.Elapsed - Fx.Delay;
		if (Local < 0.0f || Local > Fx.Duration + 0.001f)
		{
			continue;
		}
		const float T = FMath::Clamp(Local / Fx.Duration, 0.0f, 1.0f);
		const float Ease = 1.0f - FMath::Pow(1.0f - T, 3.0f);
		const float Alpha = Fx.Alpha();
		const FLinearColor SideColor = Fx.Side == EDuelOwner::Player
			? FLinearColor(0.38f, 0.70f, 0.92f) : FLinearColor(0.94f, 0.68f, 0.30f);

		if (Fx.Type == EDuelVisualEventType::Draw)
		{
			DrawDuelFxDraw(Fx, T, Ease, SideColor);
		}
		else if (Fx.Type == EDuelVisualEventType::Summon || Fx.Type == EDuelVisualEventType::SetCard)
		{
			DrawDuelFxSummon(Fx, T);
		}
		else if (Fx.Type == EDuelVisualEventType::Spell || Fx.Type == EDuelVisualEventType::Trap)
		{
			DrawDuelFxSpellTrap(Fx, T);
		}
		else if (Fx.Type == EDuelVisualEventType::Attack)
		{
			DrawDuelFxAttack(Fx, T);
		}
		else if (Fx.Type == EDuelVisualEventType::Damage || Fx.Type == EDuelVisualEventType::Heal)
		{
			// Two hits on the same spot at once stand side by side: middle, right, left.
			int32 Earlier = 0;
			for (const FDuelFx* Other = DuelFx.GetData(); Other != &Fx; ++Other)
			{
				const float OtherLocal = Other->Elapsed - Other->Delay;
				if ((Other->Type == EDuelVisualEventType::Damage || Other->Type == EDuelVisualEventType::Heal)
					&& Other->Side == Fx.Side && OtherLocal >= 0.0f && OtherLocal <= Other->Duration)
				{
					++Earlier;
				}
			}
			DrawDuelFxDamage(Fx, T, ((Earlier + 1) / 2) * (Earlier % 2 == 1 ? 130.0f : -130.0f));
		}
		else if (Fx.Type == EDuelVisualEventType::Destroy)
		{
			DrawDuelFxDestroy(Fx, T, Ease);
		}
		else if (Fx.Type == EDuelVisualEventType::Discard ||
			Fx.Type == EDuelVisualEventType::Banish ||
			Fx.Type == EDuelVisualEventType::Search ||
			Fx.Type == EDuelVisualEventType::Mill ||
			Fx.Type == EDuelVisualEventType::Return)
		{
			DrawDuelFxTransfer(Fx, T, Ease, SideColor);
		}
		else if (Fx.Type == EDuelVisualEventType::Position)
		{
			DrawDuelFxPosition(Fx, T);
		}
		else if (Fx.Type == EDuelVisualEventType::Fusion || Fx.Type == EDuelVisualEventType::Ritual)
		{
			DrawDuelFxFusion(Fx, T);
		}
		else if (Fx.Type == EDuelVisualEventType::Cost)
		{
			DrawDuelFxCost(Fx, T, Alpha);
		}
		else if (Fx.Type == EDuelVisualEventType::Counter)
		{
			DrawDuelFxCounter(Fx, T);
		}
		else if (Fx.Type == EDuelVisualEventType::Effect && !Fx.Text.IsEmpty())
		{
			DrawDuelFxEffect(Fx, T, Alpha);
		}
	}
}


void FDADuelUI::DrawDuelEventBanner()
{
	if (DuelEventBannerTime <= 0.0f || DuelEventBannerTitle.IsEmpty())
	{
		return;
	}
	const float T = 1.0f - DuelEventBannerTime / FMath::Max(0.01f, DuelEventBannerDuration);
	const float Ease = 1.0f - FMath::Pow(1.0f - FMath::Clamp(T / 0.18f, 0.0f, 1.0f), 3.0f);
	const float Fade = FMath::Min(
		FMath::Clamp(T / 0.12f, 0.0f, 1.0f),
		FMath::Clamp(DuelEventBannerTime / 0.26f, 0.0f, 1.0f));
	const float Slide = (1.0f - Ease) * 14.0f;
	// Keep the banner in the lane between the two monster rows so it never
	// covers cards.  It replaces the phase strip for its short lifetime.
	const float X = 520.0f;
	const float Y = 452.0f + Slide;
	const float W = 560.0f;
	const float H = 36.0f;
	const FLinearColor Accent = FLinearColor(DuelEventBannerColor.R, DuelEventBannerColor.G,
		DuelEventBannerColor.B, Fade);
	DrawPanel(DX(X), DY(Y), DS(W), DS(H), FLinearColor(0.012f, 0.026f, 0.040f, 0.97f * Fade), Accent);
	DrawRect(Accent, DX(X), DY(Y), DS(W), 2.0f);
	DrawRect(Accent, DX(X), DY(Y + H - 1.0f), DS(W), 1.0f);
	DrawShadowText(DuelEventBannerTitle, FLinearColor(Paper.R, Paper.G, Paper.B, Fade),
		DX(X + W * 0.5f), DY(Y + 1.0f), GetFont(false), 0.66f * DuelScale, true);
	DrawShadowText(DuelEventBannerSubtitle, Accent, DX(X + W * 0.5f), DY(Y + 19.0f),
		GetFont(false), 0.44f * DuelScale, true);
	AddDuelHit(TEXT("skipfx"), 0, DX(X), DY(Y), DS(W), DS(H));
}

void FDADuelUI::TriggerDuelCutIn(EDuelOwner Side, const FString& Expression, const FString& Title,
	const FString& Subtitle, int32 Priority, float Duration)
{
	if (DuelMode != EDuelUiMode::Duel || Expression.IsEmpty())
	{
		return;
	}

	if (DuelCutInTime > 0.0f)
	{
		const bool bOtherSide = Side != DuelCutInSide;
		const bool bHigher = Priority > DuelCutInPriority;
		const bool bCounterBeat = bOtherSide && Priority >= 50 && DuelCutInAge > 0.32f;
		const bool bSameBeat = Priority == DuelCutInPriority && DuelCutInAge > 0.45f;
		if (!bHigher && !bCounterBeat && !bSameBeat)
		{
			return;
		}
	}

	DuelCutInSide = Side;
	DuelCutInCharacter = Side == EDuelOwner::Player ? TEXT("player") : GetOpponentPortraitId();
	DuelCutInExpression = Expression;
	DuelCutInTitle = Title;
	DuelCutInSubtitle = Subtitle;
	DuelCutInAccent = Side == EDuelOwner::Player
		? FLinearColor(0.38f, 0.72f, 0.96f)
		: FLinearColor(0.94f, 0.66f, 0.28f);
	DuelCutInTime = Duration;
	DuelCutInDuration = FMath::Max(0.5f, Duration);
	DuelCutInAge = 0.0f;
	DuelCutInPriority = Priority;
}

void FDADuelUI::DrawDuelCutIn()
{
	if (DuelCutInTime <= 0.0f || DuelCutInCharacter.IsEmpty())
	{
		return;
	}

	const float T = 1.0f - DuelCutInTime / FMath::Max(0.01f, DuelCutInDuration);
	const float In = FMath::Clamp(T / 0.2f, 0.0f, 1.0f);
	const float Out = FMath::Clamp(DuelCutInTime / 0.28f, 0.0f, 1.0f);
	const float A = FMath::Min(In, Out);
	const float Ease = 1.0f - FMath::Pow(1.0f - In, 3.0f);
	const float Slide = (1.0f - Ease) * 460.0f;
	const float W = 400.0f;
	const float H = 400.0f;
	const float TopH = 86.0f;
	// Keep cut-ins over the log column.  They used to cover the entire command
	// panel on the player's side, which hid the buttons the player needed.
	const float BaseX = 16.0f;
	const float X = BaseX - Slide;
	const float Y = 258.0f + (1.0f - Ease) * 26.0f;
	const FLinearColor Accent = FLinearColor(DuelCutInAccent.R, DuelCutInAccent.G,
		DuelCutInAccent.B, A);
	const FLinearColor PaperA(Paper.R, Paper.G, Paper.B, A);
	const FLinearColor MutedA(Muted.R, Muted.G, Muted.B, A);
	const FLinearColor Dark(0.008f, 0.016f, 0.026f, 0.94f * A);
	const FLinearColor PanelBg = FLinearColor::FromSRGBColor(FColor(38, 53, 65));

	// Speed lines and a dark wedge make the cut-in feel like a camera insert,
	// not another static panel.
	for (int32 I = 0; I < 6; ++I)
	{
		const float LineY = Y - 12.0f + I * 94.0f;
		const float Width = W + 24.0f + FMath::Sin(DuelCutInAge * 8.0f + I) * 22.0f;
		DrawRect(FLinearColor(Accent.R, Accent.G, Accent.B, (0.08f + I * 0.014f) * (1.0f - Ease * 0.55f) * A),
			DX(X - 18.0f - (1.0f - Ease) * 80.0f), DY(LineY), DS(Width), DS(2.0f));
	}

	DrawPanel(DX(X - 10.0f), DY(Y - 10.0f), DS(W + 20.0f), DS(TopH + H + 20.0f), Dark, Accent);
	DrawRect(Accent, DX(X - 10.0f), DY(Y - 10.0f), DS(W + 20.0f), DS(4.0f));
	DrawRect(FLinearColor(Accent.R, Accent.G, Accent.B, 0.55f * A),
		DX(X - 10.0f), DY(Y + TopH + H + 6.0f), DS(W + 20.0f), DS(2.0f));

	// Corner brackets.
	const float Bracket = 22.0f;
	const float Thick = 3.0f;
	DrawRect(Accent, DX(X - 4.0f), DY(Y - 4.0f), DS(Bracket), DS(Thick));
	DrawRect(Accent, DX(X - 4.0f), DY(Y - 4.0f), DS(Thick), DS(Bracket));
	DrawRect(Accent, DX(X + W + 4.0f - Bracket), DY(Y - 4.0f), DS(Bracket), DS(Thick));
	DrawRect(Accent, DX(X + W + 4.0f - Thick), DY(Y - 4.0f), DS(Thick), DS(Bracket));
	DrawRect(Accent, DX(X - 4.0f), DY(Y + TopH + H + 4.0f - Thick), DS(Bracket), DS(Thick));
	DrawRect(Accent, DX(X - 4.0f), DY(Y + TopH + H + 4.0f - Bracket), DS(Thick), DS(Bracket));
	DrawRect(Accent, DX(X + W + 4.0f - Bracket), DY(Y + TopH + H + 4.0f - Thick), DS(Bracket), DS(Thick));
	DrawRect(Accent, DX(X + W + 4.0f - Thick), DY(Y + TopH + H + 4.0f - Bracket), DS(Thick), DS(Bracket));

	// Header: name, event, detail.
	DrawRect(FLinearColor(Accent.R, Accent.G, Accent.B, 0.10f * A),
		DX(X + 6.0f), DY(Y + 6.0f), DS(W - 12.0f), DS(TopH - 12.0f));
	DrawShadowText(DuelCutInCharacter == TEXT("player") ? TEXT("YOU") : DuelOpponentName.ToUpper(), Accent,
		DX(X + 20.0f), DY(Y + 8.0f), GetFont(true), 1.25f * DuelScale, false);
	DrawShadowText(DuelFit(DuelCutInTitle.ToUpper(), W - 40.0f, 0.82f), PaperA, DX(X + 20.0f), DY(Y + 42.0f),
		GetFont(false), 0.82f * DuelScale, false);
	if (!DuelCutInSubtitle.IsEmpty())
	{
		DrawShadowText(DuelFit(DuelCutInSubtitle.ToUpper(), W - 40.0f, 0.58f), MutedA, DX(X + 20.0f),
			DY(Y + 64.0f), GetFont(false), 0.58f * DuelScale, false);
	}

	// Portrait.
	DrawRect(PanelBg, DX(X + 4.0f), DY(Y + TopH + 4.0f), DS(W - 8.0f), DS(H - 8.0f));
	UTexture2D* Portrait = GetPortraitArt()
		? GetPortraitArt()->GetExpression(DuelCutInCharacter, DuelCutInExpression) : nullptr;
	if (Portrait)
	{
		DrawTexture(Portrait, DX(X + 6.0f), DY(Y + TopH + 6.0f), DS(W - 12.0f), DS(H - 12.0f),
			0.0f, 0.0f, 1.0f, 1.0f, FLinearColor(1.0f, 1.0f, 1.0f, A));
	}
	else
	{
		DrawShadowText(DuelCutInExpression.Left(1).ToUpper(), Accent,
			DX(X + W * 0.5f), DY(Y + TopH + H * 0.4f), GetFont(true), 2.2f * DuelScale, true);
	}

	// Expression line across the lower chest.
	const float QuoteH = 68.0f;
	DrawRect(FLinearColor(0.006f, 0.012f, 0.020f, 0.78f * A), DX(X + 6.0f),
		DY(Y + TopH + H - QuoteH - 6.0f), DS(W - 12.0f), DS(QuoteH));
	DrawRect(FLinearColor(Accent.R, Accent.G, Accent.B, 0.85f * A), DX(X + 6.0f),
		DY(Y + TopH + H - QuoteH - 6.0f), DS(W - 12.0f), DS(2.0f));
	DrawWrappedText(CutInQuote(DuelCutInCharacter, DuelCutInExpression), DX(X + 24.0f),
		DY(Y + TopH + H - QuoteH + 20.0f), DS(W - 48.0f), GetFont(false), 0.84f * DuelScale, PaperA, 2.0f);

	// A hot rim is reserved for the low-LP warning; high-priority story beats
	// keep the character accent so Fusion/Ritual/Win do not look like danger.
	if (DuelCutInTitle == TEXT("LOW LIFE POINTS"))
	{
		const float Glow = 0.25f + 0.25f * FMath::Sin(DuelCutInAge * 14.0f);
		DrawRect(FLinearColor(1.0f, 0.22f, 0.16f, Glow * A), DX(X + 4.0f), DY(Y + TopH + 4.0f),
			DS(W - 8.0f), DS(3.0f));
		DrawRect(FLinearColor(1.0f, 0.22f, 0.16f, Glow * A), DX(X + 4.0f), DY(Y + TopH + H - 7.0f),
			DS(W - 8.0f), DS(3.0f));
	}
	else if (DuelCutInPriority >= 100)
	{
		const float Glow = 0.30f + 0.18f * FMath::Sin(DuelCutInAge * 9.0f);
		DrawRect(FLinearColor(0.98f, 0.78f, 0.30f, Glow * A), DX(X + 4.0f), DY(Y + TopH + 4.0f),
			DS(W - 8.0f), DS(3.0f));
		DrawRect(FLinearColor(0.98f, 0.78f, 0.30f, Glow * A), DX(X + 4.0f), DY(Y + TopH + H - 7.0f),
			DS(W - 8.0f), DS(3.0f));
	}

	// A click on the insert dismisses it without touching the board.
	AddDuelHit(TEXT("skipfx"), 0, DX(X - 10.0f), DY(Y - 10.0f), DS(W + 20.0f), DS(TopH + H + 20.0f));
}

void FDADuelUI::DrawDuelActive()
{
	if (!DuelEngine)
	{
		return;
	}

	const FDuelSide& PlayerSide = DuelEngine->GetSide(EDuelOwner::Player);
	const FDuelSide& OpponentSide = DuelEngine->GetSide(EDuelOwner::Opponent);
	const bool bPlayerTurn = DuelEngine->IsPlayerTurn();
	const bool bAiTurn = DuelEngine->IsAwaitingAi() || !bPlayerTurn;
	const bool bChoicePending = DuelEngine->HasPendingChoice();
	FDuelCard* Selected = GetDuelSelectedCard();
	const int32 EquipTargetHighlightUid = Selected ? Selected->EquippedToUid : 0;

	// Top scoreboards.
	const FLinearColor JadenAccent(0.88f, 0.58f, 0.26f);
	const FLinearColor PlayerAccent(0.38f, 0.70f, 0.92f);
	DrawDuelHudBar(OpponentSide, GetOpponentPortraitId(), 24.0f, 14.0f, JadenAccent, false, DuelOpponentLpDisplay);
	DrawDuelHudBar(PlayerSide, TEXT("player"), 1156.0f, 14.0f, PlayerAccent, true, DuelPlayerLpDisplay);

	// Central playmat.  It gives the board a clear silhouette and separates
	// the field from the very dark page background.
	DrawPanel(DX(414.0f), DY(168.0f), DS(760.0f), DS(598.0f),
		FLinearColor(0.010f, 0.020f, 0.034f, 0.94f), FLinearColor(0.16f, 0.28f, 0.36f, 0.75f));
	DrawRect(FLinearColor(0.22f, 0.42f, 0.52f, 0.55f), DX(414.0f), DY(168.0f), DS(760.0f), DS(2.0f));
	DrawRect(FLinearColor(0.22f, 0.42f, 0.52f, 0.35f), DX(414.0f), DY(764.0f), DS(760.0f), DS(1.0f));
	DrawRect(FLinearColor(0.22f, 0.42f, 0.52f, 0.22f), DX(414.0f), DY(168.0f), DS(2.0f), DS(596.0f));
	DrawRect(FLinearColor(0.22f, 0.42f, 0.52f, 0.22f), DX(1172.0f), DY(168.0f), DS(2.0f), DS(596.0f));
	// Lane separators behind the cards.
	for (float LaneY : { 312.0f, 448.0f, 494.0f, 622.0f, 758.0f })
	{
		DrawRect(FLinearColor(0.30f, 0.44f, 0.52f, 0.12f), DX(430.0f), DY(LaneY), DS(730.0f), DS(1.0f));
	}

	DrawDuelLog();
	DrawDuelExamBar();

	// Board helper lambdas.
	auto IsHoverRect = [this](float X, float Y, float W, float H)
	{
		return IsDuelHoverRect(X, Y, W, H);
	};
	auto DrawEmptyZone = [this](float X, float Y, float W, float H, const FString& Label)
	{
		DrawPanel(DX(X), DY(Y), DS(W), DS(H), FLinearColor(0.015f, 0.03f, 0.048f, 0.7f),
			FLinearColor(0.2f, 0.3f, 0.38f, 0.45f));
		DrawShadowText(Label, FLinearColor(0.26f, 0.38f, 0.46f, 0.85f), DX(X + W * 0.5f), DY(Y + H * 0.5f - 8.0f),
			GetFont(false), 0.62f * DuelScale, true);
	};
	auto DrawFieldSlot = [this, &DrawEmptyZone](EDuelOwner SlotOwner, float X, float Y)
	{
		const FDuelSide& Side = DuelEngine->GetSide(SlotOwner);
		if (Side.Field.IsValid())
		{
			DrawDuelCard(Side.Field, DX(X), DY(Y), DS(88.0f), DS(128.0f), !Side.Field.bFaceUp,
				DuelSelectedUid == Side.Field.Uid || IsDuelChoiceSelected(Side.Field.Uid),
				IsDuelChoiceTarget(Side.Field.Uid), false, IsDuelChoiceTarget(Side.Field.Uid));
			AddDuelHit(TEXT("select"), Side.Field.Uid, DX(X), DY(Y), DS(88.0f), DS(128.0f));
		}
		else
		{
			DrawEmptyZone(X, Y, 88.0f, 128.0f, TEXT("FIELD"));
		}
	};
	auto DrawPile = [this](const FString& Label, int32 Count, int32 Type, EDuelOwner PileOwner, float X, float Y)
	{
		const float W = 126.0f;
		const float H = 29.0f;
		const bool bHover = DuelMousePosition.X >= DX(X) && DuelMousePosition.X <= DX(X + W)
			&& DuelMousePosition.Y >= DY(Y) && DuelMousePosition.Y <= DY(Y + H);
		DrawPanel(DX(X), DY(Y), DS(W), DS(H), bHover ? FLinearColor(0.06f, 0.1f, 0.14f, 0.98f)
			: FLinearColor(0.02f, 0.04f, 0.06f, 0.92f), bHover ? GoldSoft : DuelLine);
		DrawShadowText(FString::Printf(TEXT("%s %d"), *Label, Count), Paper, DX(X + 10.0f), DY(Y + 6.0f),
			GetFont(false), 0.6f * DuelScale, false);
		AddDuelHit(TEXT("pile"), (PileOwner == EDuelOwner::Player ? 0 : 10) + Type, DX(X), DY(Y), DS(W), DS(H));
	};

	auto DrawMonsterStats = [this](const FDuelCard& Card, float X, float Y)
	{
		if (!Card.bFaceUp)
		{
			return;
		}
		// The numbers on the scan are too small to read here, and effects change them.
		const auto StatColor = [](int32 Now, int32 Printed)
		{
			return Now > Printed ? FLinearColor(0.55f, 0.94f, 0.62f) : (Now < Printed ? FLinearColor(1.0f, 0.50f, 0.42f) : Paper);
		};
		const int32 Atk = DuelEngine->GetAtk(Card);
		const int32 Def = DuelEngine->GetDef(Card);
		DrawRect(FLinearColor(0.0f, 0.01f, 0.02f, 0.82f), DX(X + 2.0f), DY(Y + 110.0f), DS(84.0f), DS(16.0f));
		DrawShadowText(FString::Printf(TEXT("%d"), Atk), StatColor(Atk, Card.Data.Atk), DX(X + 23.0f), DY(Y + 111.0f),
			GetFont(false), 0.5f * DuelScale, true);
		DrawShadowText(TEXT("/"), Muted, DX(X + 44.0f), DY(Y + 111.0f), GetFont(false), 0.5f * DuelScale, true);
		DrawShadowText(FString::Printf(TEXT("%d"), Def), StatColor(Def, Card.Data.Def), DX(X + 65.0f), DY(Y + 111.0f),
			GetFont(false), 0.5f * DuelScale, true);
	};

	// Opponent hand.
	const int32 OppHandCount = OpponentSide.Hand.Num();
	if (OppHandCount > 0)
	{
		const bool bHandOpen = DuelEngine->IsHandRevealed(EDuelOwner::Opponent);
		const float CardW = 52.0f;
		const float CardH = 76.0f;
		const float Spacing = FMath::Min(58.0f, 360.0f / OppHandCount);
		const float StartX = 800.0f - (OppHandCount - 1) * Spacing * 0.5f;
		for (int32 I = 0; I < OppHandCount; ++I)
		{
			const float CardX = StartX + I * Spacing - CardW * 0.5f;
			DrawDuelCard(OpponentSide.Hand[I], DX(CardX), DY(92.0f), DS(CardW), DS(CardH), !bHandOpen,
				DuelSelectedUid == OpponentSide.Hand[I].Uid, bHandOpen && IsHoverRect(CardX, 92.0f, CardW, CardH));
			// A hand played face-up can be read like any other card.
			if (bHandOpen) AddDuelHit(TEXT("select"), OpponentSide.Hand[I].Uid, DX(CardX), DY(92.0f), DS(CardW), DS(CardH));
		}
		DrawShadowText(FString::Printf(TEXT("%s'S HAND  %d"), *DuelOpponentName.ToUpper(), OppHandCount), Muted, DX(800.0f), DY(172.0f),
			GetFont(false), 0.52f * DuelScale, true);
	}

	// Opponent field.
	DrawFieldSlot(EDuelOwner::Opponent, 430.0f, 184.0f);
	for (int32 I = 0; I < OpponentSide.Spells.Num(); ++I)
	{
		const float X = 540.0f + I * 98.0f;
		const FDuelCard& Card = OpponentSide.Spells[I];
		if (Card.IsValid())
		{
			DrawDuelCard(Card, DX(X), DY(184.0f), DS(88.0f), DS(128.0f), !Card.bFaceUp,
				DuelSelectedUid == Card.Uid || IsDuelChoiceSelected(Card.Uid),
				IsHoverRect(X, 184.0f, 88.0f, 128.0f) || IsDuelChoiceTarget(Card.Uid),
				false, IsDuelChoiceTarget(Card.Uid));
			AddDuelHit(TEXT("select"), Card.Uid, DX(X), DY(184.0f), DS(88.0f), DS(128.0f));
		}
		else
		{
			DrawEmptyZone(X, 184.0f, 88.0f, 128.0f, TEXT("S/T"));
		}
	}
	for (int32 I = 0; I < OpponentSide.Monsters.Num(); ++I)
	{
		const float X = 540.0f + I * 98.0f;
		const FDuelCard& Card = OpponentSide.Monsters[I];
		if (Card.IsValid())
		{
			DrawDuelCard(Card, DX(X), DY(320.0f), DS(88.0f), DS(128.0f), !Card.bFaceUp,
				DuelSelectedUid == Card.Uid || IsDuelChoiceSelected(Card.Uid) || EquipTargetHighlightUid == Card.Uid,
				IsHoverRect(X, 320.0f, 88.0f, 128.0f) || IsDuelChoiceTarget(Card.Uid),
				Card.Position == EDuelPosition::Defense, IsDuelChoiceTarget(Card.Uid));
			DrawMonsterStats(Card, X, 320.0f);
			AddDuelHit(TEXT("select"), Card.Uid, DX(X), DY(320.0f), DS(88.0f), DS(128.0f));
		}
		else
		{
			DrawEmptyZone(X, 320.0f, 88.0f, 128.0f, DuelEngine->IsZoneLocked(EDuelOwner::Opponent, I) ? TEXT("CLOSED") : TEXT("MONSTER"));
		}
	}

	// Phase banner.
	{
		const float BX = 540.0f;
		const float BY = 456.0f;
		FLinearColor BannerColor = bPlayerTurn ? FLinearColor(0.38f, 0.70f, 0.92f) : FLinearColor(0.82f, 0.57f, 0.31f);
		DrawPanel(DX(BX), DY(BY), DS(480.0f), DS(32.0f), FLinearColor(0.018f, 0.035f, 0.052f, 0.96f), BannerColor);
		FString BannerText = bAiTurn
			? (DuelEngine->HasPendingChoiceFor(EDuelOwner::Player)
				? FString::Printf(TEXT("%s'S TURN  -  YOUR RESPONSE"), *DuelOpponentName.ToUpper())
				: (DuelEngine->IsAwaitingAi() ? FString::Printf(TEXT("%s'S TURN  -  THINKING"), *DuelOpponentName.ToUpper()) : FString::Printf(TEXT("%s'S TURN"), *DuelOpponentName.ToUpper())))
			: FString::Printf(TEXT("YOUR TURN  -  %s"), *DuelEngine->GetPhaseLabel());
		DrawShadowText(BannerText, BannerColor, DX(BX + 240.0f), DY(BY + 8.0f), GetFont(false), 0.7f * DuelScale, true);
	}

	// Player field.
	for (int32 I = 0; I < PlayerSide.Monsters.Num(); ++I)
	{
		const float X = 540.0f + I * 98.0f;
		const FDuelCard& Card = PlayerSide.Monsters[I];
		if (Card.IsValid())
		{
			const bool bTributeSelected = DuelTributeUids.Contains(Card.Uid);
			DrawDuelCard(Card, DX(X), DY(494.0f), DS(88.0f), DS(128.0f), !Card.bFaceUp,
				bTributeSelected || DuelSelectedUid == Card.Uid || IsDuelChoiceSelected(Card.Uid)
					|| EquipTargetHighlightUid == Card.Uid,
				IsHoverRect(X, 494.0f, 88.0f, 128.0f) || IsDuelChoiceTarget(Card.Uid),
				Card.Position == EDuelPosition::Defense, IsDuelChoiceTarget(Card.Uid));
			DrawMonsterStats(Card, X, 494.0f);
			AddDuelHit(IsDuelTributeMode() ? TEXT("tribute") : TEXT("select"), Card.Uid,
				DX(X), DY(494.0f), DS(88.0f), DS(128.0f));
		}
		else
		{
			DrawEmptyZone(X, 494.0f, 88.0f, 128.0f, DuelEngine->IsZoneLocked(EDuelOwner::Player, I) ? TEXT("CLOSED") : TEXT("MONSTER"));
		}
	}
	for (int32 I = 0; I < PlayerSide.Spells.Num(); ++I)
	{
		const float X = 540.0f + I * 98.0f;
		const FDuelCard& Card = PlayerSide.Spells[I];
		if (Card.IsValid())
		{
			DrawDuelCard(Card, DX(X), DY(630.0f), DS(88.0f), DS(128.0f), !Card.bFaceUp,
				DuelSelectedUid == Card.Uid || IsDuelChoiceSelected(Card.Uid),
				IsHoverRect(X, 630.0f, 88.0f, 128.0f) || IsDuelChoiceTarget(Card.Uid),
				false, IsDuelChoiceTarget(Card.Uid));
			AddDuelHit(TEXT("select"), Card.Uid, DX(X), DY(630.0f), DS(88.0f), DS(128.0f));
		}
		else
		{
			DrawEmptyZone(X, 630.0f, 88.0f, 128.0f, TEXT("S/T"));
		}
	}
	DrawFieldSlot(EDuelOwner::Player, 430.0f, 630.0f);

	// Piles.
	DrawPile(TEXT("DECK"), OpponentSide.Deck.Num(), 1, EDuelOwner::Opponent, 1040.0f, 184.0f);
	DrawPile(TEXT("EXTRA"), OpponentSide.Extra.Num(), 2, EDuelOwner::Opponent, 1040.0f, 217.0f);
	DrawPile(TEXT("GRAVE"), OpponentSide.Graveyard.Num(), 3, EDuelOwner::Opponent, 1040.0f, 250.0f);
	DrawPile(TEXT("BANISH"), OpponentSide.Banished.Num(), 4, EDuelOwner::Opponent, 1040.0f, 283.0f);
	DrawPile(TEXT("DECK"), PlayerSide.Deck.Num(), 1, EDuelOwner::Player, 1040.0f, 630.0f);
	DrawPile(TEXT("EXTRA"), PlayerSide.Extra.Num(), 2, EDuelOwner::Player, 1040.0f, 663.0f);
	DrawPile(TEXT("GRAVE"), PlayerSide.Graveyard.Num(), 3, EDuelOwner::Player, 1040.0f, 696.0f);
	DrawPile(TEXT("BANISH"), PlayerSide.Banished.Num(), 4, EDuelOwner::Player, 1040.0f, 729.0f);

	DrawDuelHand(PlayerSide);
	DrawDuelCommandPanel(PlayerSide, Selected, bPlayerTurn, bAiTurn, bChoicePending);

	// Message / hint strip.
	FString Hint = TEXT("Click a card to inspect it. B enters Battle. N ends the turn. Esc deselects.");
	if (bChoicePending)
	{
		Hint = TEXT("ANSWER THE CHOICE. CLICK A HIGHLIGHTED CARD OR AN OPTION.");
	}
	else if (DuelEngine->HasWinner())
	{
		Hint = IsDuelPresentationActive()
			? TEXT("SPACE / RIGHT-CLICK OR CLICK A CUT-IN TO SKIP.")
			: TEXT("THE DUEL IS OVER.");
	}
	else if (DuelEngine->IsAwaitingDiscard())
	{
		Hint = FString::Printf(TEXT("DISCARD %d CARD(S) TO THE 6-CARD HAND LIMIT"), DuelEngine->GetDiscardCount());
	}
	else if (IsDuelPresentationActive())
	{
		Hint = TEXT("SPACE / RIGHT-CLICK OR CLICK A CUT-IN TO SKIP.");
	}
	if (DuelMessageTimer > 0.0f && !DuelMessage.IsEmpty())
	{
		Hint = DuelMessage;
	}
	DrawPanel(DX(540.0f), DY(872.0f), DS(480.0f), DS(22.0f), FLinearColor(0.018f, 0.035f, 0.05f, 0.95f), DuelLine);
	DrawShadowText(DuelFit(Hint, 464.0f, 0.52f), DuelMessageTimer > 0.0f ? DuelMessageColor : Muted,
		DX(780.0f), DY(876.0f), GetFont(false), 0.52f * DuelScale, true);

	// Low-LP heartbeat vignette.  It is deliberately subtle so it never
	// competes with the board text.
	const bool bPlayerLow = DuelPlayerLpDisplay <= 2000.0f;
	const bool bOpponentLow = DuelOpponentLpDisplay <= 2000.0f;
	if (bPlayerLow || bOpponentLow)
	{
		const float Now = GetWorld() ? GetWorld()->GetTimeSeconds() : 0.0f;
		const float Pulse = 0.5f + 0.5f * FMath::Sin(Now * 4.6f);
		const FLinearColor LowColor(0.86f, 0.10f, 0.08f, (0.08f + Pulse * 0.06f));
		const float Edge = FMath::Max(3.0f, DS(7.0f));
		DrawRect(LowColor, 0.0f, 0.0f, Canvas->ClipX, Edge);
		DrawRect(LowColor, 0.0f, Canvas->ClipY - Edge, Canvas->ClipX, Edge);
		DrawRect(LowColor, 0.0f, 0.0f, Edge, Canvas->ClipY);
		DrawRect(LowColor, Canvas->ClipX - Edge, 0.0f, Edge, Canvas->ClipY);
	}
}

void FDADuelUI::DrawDuelLog()
{
	// Left duel log.
	DrawPanel(DX(24.0f), DY(110.0f), DS(340.0f), DS(760.0f), FLinearColor(0.018f, 0.032f, 0.05f, 0.94f), DuelLine);
	DrawShadowText(TEXT("DUEL LOG"), Gold, DX(42.0f), DY(126.0f), GetFont(false), 0.78f * DuelScale, false);
	DrawRect(DuelLine, DX(42.0f), DY(150.0f), DS(304.0f), 1.0f);
	const TArray<FDuelLogEntry>& Entries = DuelEngine->GetLog();
	float LogY = 162.0f;
	for (int32 I = Entries.Num() - 1; I >= 0 && LogY < 796.0f; --I)
	{
		const FDuelLogEntry& Entry = Entries[I];
		// Bookkeeping of the rules engine, for tests and the output log only.
		if (Entry.Tone == TEXT("debug")) continue;
		FLinearColor LogColor = Paper;
		if (Entry.Tone == TEXT("turn")) LogColor = Gold;
		else if (Entry.Tone == TEXT("phase")) LogColor = Muted;
		else if (Entry.Tone == TEXT("battle")) LogColor = FLinearColor(0.96f, 0.58f, 0.36f);
		else if (Entry.Tone == TEXT("damage") || Entry.Tone == TEXT("destroy")) LogColor = FLinearColor(0.95f, 0.42f, 0.38f);
		else if (Entry.Tone == TEXT("heal")) LogColor = FLinearColor(0.55f, 0.9f, 0.62f);
		else if (Entry.Tone == TEXT("spell")) LogColor = AccentCyan;
		else if (Entry.Tone == TEXT("trap")) LogColor = FLinearColor(0.80f, 0.62f, 0.96f);
		else if (Entry.Tone == TEXT("summon")) LogColor = FLinearColor(0.62f, 0.9f, 0.66f);
		else if (Entry.Tone == TEXT("effect")) LogColor = FLinearColor(0.72f, 0.82f, 0.96f);
		else if (Entry.Tone == TEXT("draw")) LogColor = FLinearColor(0.82f, 0.82f, 0.74f);
		const float EndY = DrawWrappedText(CleanDuelText(Entry.Message), DX(42.0f), DY(LogY), DS(304.0f), GetFont(false),
			0.58f * DuelScale, LogColor, 0.0f, 2);
		LogY = (EndY - DuelOffsetY - DuelShakeY) / FMath::Max(DuelScale, 0.01f) + 8.0f;
	}
	const int32 TurnLimit = DuelEngine->GetTurnLimit();
	const FString LimitLabel = TurnLimit > 0
		? FString::Printf(TEXT("   YOUR TURNS %d / %d"), FMath::Min(DuelEngine->GetScenarioPlayerTurnsTaken(), TurnLimit), TurnLimit)
		: FString();
	DrawShadowText(FString::Printf(TEXT("TURN %d   %s%s"), DuelEngine->GetTurnNumber(), *DuelEngine->GetPhaseLabel(), *LimitLabel),
		Muted, DX(42.0f), DY(842.0f), GetFont(false), 0.6f * DuelScale, false);
}

void FDADuelUI::DrawDuelExamBar()
{
	if (!DuelEngine || !bDuelScenarioActive)
	{
		return;
	}
	const float X = 456.0f;
	const float Y = 14.0f;
	const float W = 688.0f;
	const float H = 70.0f;
	const float TimeLimit = DuelEngine->GetTimeLimit();
	const float Left = FMath::Max(0.0f, TimeLimit - DuelScenarioElapsed);
	const bool bHurry = TimeLimit > 0.0f && Left <= FMath::Min(15.0f, TimeLimit * 0.25f);
	const FLinearColor Accent = bHurry ? FLinearColor(0.98f, 0.38f, 0.32f) : Gold;
	DrawPanel(DX(X), DY(Y), DS(W), DS(H), FLinearColor(0.022f, 0.042f, 0.062f, 0.96f), Accent);
	DrawRect(Accent, DX(X), DY(Y), DS(W), 3.0f);

	const bool bTimed = IsTimedDuel();
	const FDuelScenario& Scenario = DuelEngine->GetActiveScenario();
	const float TextW = W - 190.0f;
	const FString Heading = bTimed ? FString::Printf(TEXT("TIMED DUEL  -  %s"), *Scenario.Name.ToUpper()) : FString(TEXT("PRACTICAL EXAM"));
	DrawShadowText(DuelFit(Heading, TextW, 0.62f), Gold, DX(X + 18.0f), DY(Y + 10.0f), GetFont(false), 0.62f * DuelScale, false);
	int32 GoalsDone = 0;
	for (const FDADuelGoal& Objective : DuelGoals)
	{
		if (GetDuelGoalCount(Objective) >= Objective.Target) ++GoalsDone;
	}
	const FString Goal = bTimed
		? FString::Printf(TEXT("Win this turn: take %s's Life Points to 0."), *DuelOpponentName)
		: FString::Printf(TEXT("Objectives complete: %d of %d. They score, win or lose."), GoalsDone, DuelGoals.Num());
	DrawShadowText(DuelFit(Goal, TextW, 0.72f), Paper, DX(X + 18.0f), DY(Y + 34.0f), GetFont(false), 0.72f * DuelScale, false);

	if (TimeLimit > 0.0f)
	{
		const int32 Seconds = FMath::CeilToInt(Left);
		DrawShadowText(FString::Printf(TEXT("%d:%02d"), Seconds / 60, Seconds % 60), bHurry ? Accent : Paper,
			DX(X + W - 86.0f), DY(Y + 12.0f), GetFont(true), 1.18f * DuelScale, true);
		DrawRect(FLinearColor(0.02f, 0.03f, 0.04f, 0.9f), DX(X + W - 156.0f), DY(Y + 54.0f), DS(140.0f), DS(6.0f));
		DrawRect(Accent, DX(X + W - 156.0f), DY(Y + 54.0f), DS(140.0f * Left / TimeLimit), DS(6.0f));
	}
}

int32 FDADuelUI::GetDuelGoalCount(const FDADuelGoal& Goal) const
{
	const FDuelResultStats& Stats = DuelEngine->GetResultStats();
	const TMap<FString, int32> Done = {
		{ TEXT("battle"), Stats.MonstersDestroyedByBattle }, { TEXT("spells"), Stats.SpellsActivated },
		{ TEXT("traps"), Stats.TrapsActivated }, { TEXT("damage"), Stats.BattleDamageDealt },
		{ TEXT("fusion"), Stats.FusionSummons }, { TEXT("ritual"), Stats.RitualSummons },
		{ TEXT("special_summon"), Stats.SpecialSummons } };
	return FMath::Min(Done.FindRef(Goal.Id), Goal.Target);
}

void FDADuelUI::DrawDuelGoals(float X, float Y, float W)
{
	for (const FDADuelGoal& Goal : DuelGoals)
	{
		const int32 Count = GetDuelGoalCount(Goal);
		const FLinearColor Color = Count >= Goal.Target ? FLinearColor(0.55f, 0.88f, 0.62f) : Paper;
		DrawShadowText(DuelFit(Goal.Label, W - 96.0f, 0.6f), Color, DX(X), DY(Y), GetFont(false), 0.6f * DuelScale, false);
		DrawShadowText(FString::Printf(TEXT("%d / %d"), Count, Goal.Target), Color, DX(X + W - 84.0f), DY(Y),
			GetFont(false), 0.6f * DuelScale, false);
		Y += 21.0f;
	}
}

void FDADuelUI::DrawDuelHand(const FDuelSide& PlayerSide)
{
	if (!DuelEngine)
	{
		return;
	}
	const int32 HandCount = PlayerSide.Hand.Num();
	if (HandCount <= 0)
	{
		return;
	}
	const float CardW = 72.0f;
	const float CardH = 104.0f;
	// Keep the hand inside the playmat and clear of the right-hand pile
	// column, even at the 7-8 card hand limit.
	const float Spacing = FMath::Min(80.0f,
		(480.0f - CardW) / FMath::Max(1, HandCount - 1));
	const float TotalWidth = (HandCount - 1) * Spacing + CardW;
	const float StartX = 800.0f - TotalWidth * 0.5f;
	for (int32 I = 0; I < HandCount; ++I)
	{
		const FDuelCard& Card = PlayerSide.Hand[I];
		const bool bSelectedCard = DuelSelectedUid == Card.Uid || IsDuelChoiceSelected(Card.Uid);
		const float CardY = 766.0f - (bSelectedCard ? 8.0f : 0.0f);
		DrawDuelCard(Card, DX(StartX + I * Spacing), DY(CardY), DS(CardW), DS(CardH), !Card.bFaceUp,
			bSelectedCard, IsDuelHoverRect(StartX + I * Spacing, CardY, CardW, CardH) || IsDuelChoiceTarget(Card.Uid),
			false, IsDuelChoiceTarget(Card.Uid));
		AddDuelHit(DuelEngine->IsAwaitingDiscard() ? TEXT("discard") : TEXT("select"), Card.Uid,
			DX(StartX + I * Spacing), DY(CardY), DS(CardW), DS(CardH));
	}
}

void FDADuelUI::DrawDuelCommandPanel(const FDuelSide& PlayerSide, const FDuelCard* Selected,
	bool bPlayerTurn, bool bAiTurn, bool bChoicePending)
{
	// Right detail/action panel.
	const float RX = 1216.0f;
	const float RY = 110.0f;
	const float RW = 360.0f;
	const float RH = 760.0f;
	DrawPanel(DX(RX), DY(RY), DS(RW), DS(RH), FLinearColor(0.022f, 0.04f, 0.058f, 0.96f), DuelLine);

	DrawShadowText(Selected ? TEXT("CARD DETAIL") : TEXT("DUEL COMMAND"), Gold,
		DX(RX + 20.0f), DY(RY + 14.0f), GetFont(false), 0.68f * DuelScale, false);

	if (!Selected && !DuelEngine->IsAwaitingDiscard() && !IsDuelTributeMode())
	{
		int32 PlayerMonsterCount = 0;
		int32 OppMonsterCount = 0;
		for (const FDuelCard& Monster : PlayerSide.Monsters) if (Monster.IsValid()) ++PlayerMonsterCount;
		for (const FDuelCard& Monster : DuelEngine->GetSide(EDuelOwner::Opponent).Monsters)
		{
			if (Monster.IsValid()) ++OppMonsterCount;
		}
		if (DuelGoals.Num() > 0)
		{
			DrawShadowText(TEXT("OBJECTIVES"), Muted, DX(RX + 20.0f), DY(RY + 40.0f), GetFont(false), 0.62f * DuelScale, false);
			DrawDuelGoals(RX + 20.0f, RY + 60.0f, RW - 40.0f);
		}
		else
		{
			DrawShadowText(TEXT("HOW TO PLAY"), Muted, DX(RX + 20.0f), DY(RY + 48.0f), GetFont(false), 0.62f * DuelScale, false);
			DrawWrappedText(
				TEXT("Click a hand card to inspect it. Summon or Set it from the action list. Select a monster in the Battle Phase to see its attack targets."),
				DX(RX + 20.0f), DY(RY + 72.0f), DS(RW - 40.0f), GetFont(false), 0.64f * DuelScale, Paper, 3.0f);
		}
		DrawRect(DuelLine, DX(RX + 20.0f), DY(RY + 206.0f), DS(RW - 40.0f), 1.0f);
		DrawShadowText(TEXT("SHORTCUTS"), Muted, DX(RX + 20.0f), DY(RY + 222.0f), GetFont(false), 0.62f * DuelScale, false);
		DrawShadowText(TEXT("B   Battle Phase"), Paper, DX(RX + 20.0f), DY(RY + 248.0f), GetFont(false), 0.64f * DuelScale, false);
		DrawShadowText(TEXT("N   End Turn"), Paper, DX(RX + 20.0f), DY(RY + 274.0f), GetFont(false), 0.64f * DuelScale, false);
		DrawShadowText(TEXT("Esc  Deselect / close pile"), Paper, DX(RX + 20.0f), DY(RY + 300.0f), GetFont(false), 0.64f * DuelScale, false);
		DrawRect(DuelLine, DX(RX + 20.0f), DY(RY + 338.0f), DS(RW - 40.0f), 1.0f);
		DrawShadowText(TEXT("FIELD STATUS"), Muted, DX(RX + 20.0f), DY(RY + 354.0f), GetFont(false), 0.62f * DuelScale, false);
		DrawShadowText(FString::Printf(TEXT("Your monsters: %d / 5"), PlayerMonsterCount), Paper,
			DX(RX + 20.0f), DY(RY + 380.0f), GetFont(false), 0.62f * DuelScale, false);
		DrawShadowText(FString::Printf(TEXT("%s's monsters: %d / 5"), *DuelOpponentName, OppMonsterCount), Paper,
			DX(RX + 20.0f), DY(RY + 404.0f), GetFont(false), 0.62f * DuelScale, false);
		const int32 HandLimit = DuelEngine->GetHandLimit(EDuelOwner::Player);
		DrawShadowText(HandLimit > 60 ? FString::Printf(TEXT("Your hand: %d (no limit)"), PlayerSide.Hand.Num())
				: FString::Printf(TEXT("Your hand: %d / %d"), PlayerSide.Hand.Num(), HandLimit),
			PlayerSide.Hand.Num() > HandLimit ? FLinearColor(0.98f, 0.46f, 0.34f) : Paper,
			DX(RX + 20.0f), DY(RY + 428.0f), GetFont(false), 0.62f * DuelScale, false);
		DrawShadowText(PlayerSide.bNormalSummoned ? TEXT("Normal Summon: used this turn")
			: TEXT("Normal Summon: available"),
			PlayerSide.bNormalSummoned ? Muted : FLinearColor(0.55f, 0.88f, 0.62f),
			DX(RX + 20.0f), DY(RY + 452.0f), GetFont(false), 0.58f * DuelScale, false);
		DrawShadowText(TEXT("Click Deck / Extra / Grave / Banish to inspect."), Muted,
			DX(RX + 20.0f), DY(RY + 478.0f), GetFont(false), 0.56f * DuelScale, false);
	}

	if (DuelEngine->IsAwaitingDiscard())
	{
		DrawShadowText(TEXT("HAND LIMIT"), FLinearColor(0.95f, 0.78f, 0.38f), DX(RX + 20.0f), DY(RY + 46.0f),
			GetFont(false), 0.8f * DuelScale, false);
		DrawWrappedText(FString::Printf(TEXT("Discard %d card(s) from your hand. Click a card below."),
			DuelEngine->GetDiscardCount()), DX(RX + 20.0f), DY(RY + 70.0f), DS(RW - 40.0f),
			GetFont(false), 0.72f * DuelScale, Paper, 3.0f);
	}
	else if (IsDuelTributeMode())
	{
		const int32 Required = DuelEngine->GetRequiredTributes(DuelTributeHandUid);
		DrawShadowText(bDuelTributeSet ? TEXT("TRIBUTE SET") : TEXT("TRIBUTE SUMMON"), FLinearColor(0.55f, 0.9f, 0.64f), DX(RX + 20.0f), DY(RY + 46.0f),
			GetFont(false), 0.8f * DuelScale, false);
		DrawWrappedText(FString::Printf(TEXT("Select %d tribute(s) on your field. Selected: %d / %d"),
			Required, DuelTributeUids.Num(), Required), DX(RX + 20.0f), DY(RY + 70.0f), DS(RW - 40.0f),
			GetFont(false), 0.72f * DuelScale, Paper, 3.0f);
		DrawDuelButton(TEXT("CONFIRM TRIBUTE"), TEXT("confirmtribute"), 0, RX + 20.0f, RY + 690.0f, 150.0f, 38.0f,
			DuelTributeUids.Num() == Required, FLinearColor(0.44f, 0.78f, 0.54f));
		DrawDuelButton(TEXT("CANCEL"), TEXT("canceltribute"), 0, RX + 182.0f, RY + 690.0f, 150.0f, 38.0f);
	}
	else if (Selected)
	{
		const bool bInOpenHand = DuelEngine->IsHandRevealed(EDuelOwner::Opponent)
			&& DuelEngine->GetSide(EDuelOwner::Opponent).Hand.ContainsByPredicate([Selected](const FDuelCard& C) { return C.Uid == Selected->Uid; });
		const bool bCardHidden = !Selected->bFaceUp && Selected->Controller != EDuelOwner::Player && !bInOpenHand;
		const bool bMain = DuelEngine->GetPhase() == EDuelPhase::Main1 || DuelEngine->GetPhase() == EDuelPhase::Main2;
		const bool bBattlePhase = DuelEngine->GetPhase() == EDuelPhase::Battle;
		const bool bCanAct = bPlayerTurn && !bAiTurn && !bChoicePending;
		// Field monsters show attack targets in the Battle Phase (below); hand
		// cards and Set cards keep their actions so Quick-Play Spells and Traps
		// can be used mid-battle.
		const bool bSelectedFieldMonster = DuelEngine->FindMonster(DuelSelectedUid) != nullptr;
		// The opponent's face-up Fusion Gate serves both duelists.
		const FDuelCard* SharedCard = Selected->bFaceUp ? DuelEngine->FindSpellTrap(DuelSelectedUid) : nullptr;
		const bool bInHand = Selected->Controller == EDuelOwner::Player && PlayerSide.Hand.ContainsByPredicate(
			[this](const FDuelCard& C) { return C.Uid == DuelSelectedUid; });
		const bool bShowActions = (Selected->Controller == EDuelOwner::Player || SharedCard) && bCanAct
			&& (bMain || (bBattlePhase && !bSelectedFieldMonster));
		TArray<FDuelActionInfo> Actions;
		if (bShowActions)
		{
			Actions = bInHand ? DuelEngine->GetHandActions(DuelSelectedUid)
				: bSelectedFieldMonster ? DuelEngine->GetMonsterActions(DuelSelectedUid)
				: DuelEngine->GetSpellTrapActions(DuelSelectedUid);
		}
		TArray<FDuelAttackTarget> Targets;
		if (Selected->Controller == EDuelOwner::Player && Selected->IsMonster() && bBattlePhase && bCanAct)
		{
			Targets = DuelEngine->GetAttackTargets(DuelSelectedUid);
		}

		// The card text gets every line the buttons below it do not need.
		const float ButtonsBottom = RY + 696.0f;
		float ButtonsH = bShowActions ? 62.0f : 0.0f;
		if (Actions.Num() > 0) ButtonsH = Actions.Num() * 42.0f;
		if (Targets.Num() > 0) ButtonsH = 24.0f + Targets.Num() * 34.0f;
		const float TextTop = RY + 376.0f;
		const float ButtonsTop = FMath::Max(TextTop + 56.0f, ButtonsBottom - ButtonsH);
		float DetailTextEndY = DY(TextTop);
		if (!bCardHidden)
		{
			DrawDuelCard(*Selected, DX(RX + (RW - 170.0f) * 0.5f), DY(RY + 42.0f), DS(170.0f), DS(246.0f),
				false, false, false, Selected->Position == EDuelPosition::Defense);
			DrawShadowText(DuelFit(Selected->Data.Name, RW - 40.0f, 0.78f), Paper, DX(RX + 20.0f), DY(RY + 300.0f),
				GetFont(false), 0.78f * DuelScale, false);
			FString TypeLine = Selected->Data.CardType;
			if (!Selected->Data.MonsterType.IsEmpty() && Selected->Data.MonsterType != TEXT("Spell") && Selected->Data.MonsterType != TEXT("Trap"))
			{
				TypeLine += FString::Printf(TEXT(" / %s"), *Selected->Data.MonsterType);
			}
			if (Selected->EquippedToUid != 0)
			{
				if (const FDuelCard* EquipTarget = DuelEngine->FindMonster(Selected->EquippedToUid))
				{
					TypeLine += FString::Printf(TEXT(" / EQUIPPED TO %s"), *EquipTarget->Data.Name.ToUpper());
				}
			}
			DrawShadowText(DuelFit(TypeLine, RW - 40.0f, 0.6f), AccentCyan, DX(RX + 20.0f), DY(RY + 326.0f), GetFont(false), 0.6f * DuelScale, false);
			if (Selected->IsMonster())
			{
				DrawShadowText(FString::Printf(TEXT("ATK %d   DEF %d   LV %d"), DuelEngine->GetAtk(*Selected),
					DuelEngine->GetDef(*Selected), Selected->Data.Level), Paper, DX(RX + 20.0f), DY(RY + 348.0f),
					GetFont(false), 0.66f * DuelScale, false);
				if (Selected->Counters > 0)
				{
					DrawShadowText(FString::Printf(TEXT("SPELL COUNTERS %d"), Selected->Counters), Gold,
						DX(RX + 200.0f), DY(RY + 348.0f), GetFont(false), 0.58f * DuelScale, false);
				}
			}
			// The largest size at which the whole text fits; the smallest one ends in dots if even that is too long.
			const FString RulesText = CleanDuelText(Selected->Data.Description.Replace(TEXT("ð"), TEXT(" ")));
			float TextScale = 0.0f;
			int32 TextLines = 1;
			for (const float Candidate : { 0.68f, 0.61f, 0.54f })
			{
				float TextW = 0.0f;
				float LineH = 0.0f;
				GetTextSize(RulesText, TextW, LineH, GetFont(false), DuelTextScale(Candidate * DuelScale));
				TextScale = Candidate;
				TextLines = FMath::Max(1, FMath::FloorToInt(DS(ButtonsTop - 6.0f - TextTop) / FMath::Max(1.0f, LineH + 1.0f)));
				// Word wrap leaves about a tenth of each line empty.
				if (TextW / DS(RW - 40.0f) * 1.1f + 1.0f <= TextLines) break;
			}
			DetailTextEndY = DrawWrappedText(RulesText,
				DX(RX + 20.0f), DY(TextTop), DS(RW - 40.0f), GetFont(false), TextScale * DuelScale,
				FLinearColor(0.72f, 0.78f, 0.8f), 1.0f, TextLines);
		}
		else
		{
			DrawShadowText(TEXT("SET CARD"), Muted, DX(RX + 20.0f), DY(RY + 60.0f), GetFont(false), 1.0f * DuelScale, false);
			DrawWrappedText(FString::Printf(TEXT("%s's face-down card. Its identity stays hidden until it is activated or flipped."), *DuelOpponentName),
				DX(RX + 20.0f), DY(RY + 92.0f), DS(RW - 40.0f), GetFont(false), 0.66f * DuelScale, Muted, 3.0f);
		}

		// Buttons follow the text, but never start so low that one falls off.
		const float ActionsY = FMath::Min(ButtonsTop, FMath::Max(RY + 520.0f, (DetailTextEndY - DuelOffsetY - DuelShakeY) / DuelScale + 8.0f));
		if (bShowActions)
		{
			float ActionY = ActionsY;
			auto DrawAction = [this, &ActionY, RX](const FString& Label, const FString& Action, int32 Value)
			{
				DrawDuelButton(Label, Action, Value, RX + 20.0f, ActionY, 320.0f, 34.0f);
				ActionY += 42.0f;
			};

			if (bInHand)
			{
				if (Actions.Num() == 0)
				{
					FString Reason = TEXT("No legal action for this card right now.");
					if (Selected->IsMonster() && PlayerSide.bNormalSummoned)
					{
						Reason = TEXT("You already Normal Summoned or Set a monster this turn.");
					}
					else if (Selected->IsSpell())
					{
						Reason = TEXT("This Spell cannot be activated right now.");
					}
					else if (Selected->IsTrap())
					{
						Reason = TEXT("Set this Trap to use it on a later turn.");
					}
					if (bBattlePhase)
					{
						Reason = TEXT("Only Quick-Play Spells can be played from the hand during the Battle Phase.");
					}
					DrawWrappedText(Reason, DX(RX + 20.0f), DY(ActionY), DS(RW - 40.0f),
						GetFont(false), 0.56f * DuelScale, FLinearColor(0.72f, 0.72f, 0.62f), 2.0f);
				}
				for (const FDuelActionInfo& Action : Actions)
				{
					FString Hit = TEXT("select");
					if (Action.Action == EDuelAction::NormalSummon || Action.Action == EDuelAction::TributeSummon) Hit = TEXT("summon");
					else if (Action.Action == EDuelAction::SetMonster) Hit = TEXT("setmonster");
					else if (Action.Action == EDuelAction::SpecialSummon) Hit = TEXT("special");
					else if (Action.Action == EDuelAction::ActivateSpell) Hit = TEXT("activatespell");
					else if (Action.Action == EDuelAction::SetSpellTrap) Hit = TEXT("settrap");
					else if (Action.Action == EDuelAction::ActivateEffect) Hit = TEXT("effect");
					DrawAction(Action.Label, Hit, DuelSelectedUid);
				}
			}
			else if (bSelectedFieldMonster)
			{
				for (const FDuelActionInfo& Action : Actions)
				{
					if (Action.Action == EDuelAction::FlipSummon) DrawAction(Action.Label, TEXT("flip"), DuelSelectedUid);
					else if (Action.Action == EDuelAction::ChangePosition) DrawAction(Action.Label, TEXT("position"), DuelSelectedUid);
					else if (Action.Action == EDuelAction::ActivateEffect) DrawAction(Action.Label, TEXT("effect"), DuelSelectedUid);
					else if (Action.Action == EDuelAction::ContactFusion) DrawAction(Action.Label, TEXT("contactfusion"), DuelSelectedUid);
				}
			}
			else if (DuelEngine->FindSpellTrap(DuelSelectedUid))
			{
				// One action covers Set Traps and Set Quick-Play Spells.
				for (const FDuelActionInfo& Action : Actions)
				{
					DrawAction(Action.Label, Action.Action == EDuelAction::ActivateEffect ? TEXT("fieldeffect") : TEXT("activatetrap"), DuelSelectedUid);
				}
				if (Actions.Num() == 0 && !Selected->bFaceUp)
				{
					const FString SetHint = DuelEngine->IsSetTooRecently(*Selected)
						? FString(TEXT("Set this turn. It can be activated from your opponent's next turn."))
						: FString(TEXT("Not activatable right now. You will be asked to respond when its timing comes up."));
					DrawWrappedText(SetHint, DX(RX + 20.0f), DY(ActionY), DS(RW - 40.0f),
						GetFont(false), 0.56f * DuelScale, FLinearColor(0.72f, 0.72f, 0.62f), 2.0f);
				}
			}
		}

		// Battle targets replace the generic action list while a monster is selected.
		if (Targets.Num() > 0)
		{
			DrawShadowText(TEXT("ATTACK TARGETS"), FLinearColor(0.96f, 0.62f, 0.38f),
				DX(RX + 20.0f), DY(ActionsY), GetFont(false), 0.66f * DuelScale, false);
			float TargetY = ActionsY + 24.0f;
			for (const FDuelAttackTarget& Target : Targets)
			{
				DrawDuelButton(Target.Label, TEXT("attack"), Target.Uid,
					RX + 20.0f, TargetY, 320.0f, 30.0f, true, FLinearColor(0.72f, 0.34f, 0.24f));
				TargetY += 34.0f;
			}
		}
	}

	// Primary command buttons.
	if (bPlayerTurn && !bAiTurn && !DuelEngine->IsAwaitingDiscard() && !IsDuelTributeMode() && !bChoicePending)
	{
		if (DuelEngine->GetPhase() == EDuelPhase::Battle)
		{
			DrawDuelButton(TEXT("END BATTLE PHASE"), TEXT("endbattle"), 0, RX + 20.0f, RY + 704.0f, 150.0f, 36.0f,
				true, FLinearColor(0.82f, 0.48f, 0.28f));
		}
		else
		{
			const bool bCanBattle = DuelEngine->GetPhase() == EDuelPhase::Main1 && DuelEngine->IsBattlePhaseAllowed();
			DrawDuelButton(TEXT("BATTLE PHASE"), TEXT("battle"), 0, RX + 20.0f, RY + 704.0f, 150.0f, 36.0f,
				bCanBattle, FLinearColor(0.82f, 0.48f, 0.28f));
		}
		DrawDuelButton(DuelGiveUpTimer > 0.0f ? TEXT("GIVE UP") : TEXT("END TURN"), TEXT("endturn"), 0, RX + 182.0f, RY + 704.0f, 150.0f, 36.0f,
			true, DuelGiveUpTimer > 0.0f ? FLinearColor(0.80f, 0.42f, 0.34f) : FLinearColor(0.42f, 0.68f, 0.86f));
	}
	else if (bAiTurn)
	{
		DrawWrappedText(DuelEngine->GetLastAiMessage(),
			DX(RX + 20.0f), DY(RY + 704.0f), DS(RW - 40.0f), GetFont(false), 0.7f * DuelScale, GoldSoft, 3.0f, 2);
	}
}

void FDADuelUI::DrawDuelChoice()
{
	if (!DuelEngine || !Canvas)
	{
		return;
	}
	const FDuelChoiceRequest* Request = DuelEngine->GetPendingChoice();
	if (!Request || Request->Side != EDuelOwner::Player)
	{
		return;
	}

	// Dim the board slightly, but leave the cards visible and clickable so the
	// player can answer target choices by clicking the monster itself.
	DrawRect(FLinearColor(0.0f, 0.0f, 0.0f, 0.42f), 0.0f, 0.0f, Canvas->ClipX, Canvas->ClipY);

	// Keep these rects in sync with the card layout in DrawDuelActive; the
	// frames must sit directly on the cards the player can click.
	auto FindBoardCardRect = [this](int32 Uid, float& OutX, float& OutY, float& OutW, float& OutH) -> bool
	{
		if (Uid == 0)
		{
			return false;
		}
		for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
		{
			const bool bPlayer = Side == EDuelOwner::Player;
			const FDuelSide& State = DuelEngine->GetSide(Side);
			for (int32 I = 0; I < State.Monsters.Num(); ++I)
			{
				if (State.Monsters[I].IsValid() && State.Monsters[I].Uid == Uid)
				{
					OutX = 540.0f + I * 98.0f;
					OutY = bPlayer ? 494.0f : 320.0f;
					OutW = 88.0f;
					OutH = 128.0f;
					return true;
				}
			}
			for (int32 I = 0; I < State.Spells.Num(); ++I)
			{
				if (State.Spells[I].IsValid() && State.Spells[I].Uid == Uid)
				{
					OutX = 540.0f + I * 98.0f;
					OutY = bPlayer ? 630.0f : 184.0f;
					OutW = 88.0f;
					OutH = 128.0f;
					return true;
				}
			}
			if (State.Field.IsValid() && State.Field.Uid == Uid)
			{
				OutX = 430.0f;
				OutY = bPlayer ? 630.0f : 184.0f;
				OutW = 88.0f;
				OutH = 128.0f;
				return true;
			}
			for (int32 I = 0; I < State.Hand.Num(); ++I)
			{
				if (State.Hand[I].Uid != Uid)
				{
					continue;
				}
				const int32 Count = State.Hand.Num();
				const float CardW = bPlayer ? 72.0f : 52.0f;
				const float CardH = bPlayer ? 104.0f : 76.0f;
				const float Spacing = bPlayer
					? FMath::Min(80.0f, (480.0f - CardW) / FMath::Max(1, Count - 1))
					: FMath::Min(58.0f, 360.0f / FMath::Max(1, Count));
				const float StartX = bPlayer ? 800.0f - ((Count - 1) * Spacing + CardW) * 0.5f
					: 800.0f - (Count - 1) * Spacing * 0.5f;
				OutX = bPlayer ? StartX + I * Spacing : StartX + I * Spacing - CardW * 0.5f;
				OutY = bPlayer ? 766.0f - (DuelChoiceSelected.Contains(Uid) ? 8.0f : 0.0f) : 92.0f;
				OutW = CardW;
				OutH = CardH;
				return true;
			}
		}
		return false;
	};

	auto DrawTargetFrame = [this](const FLinearColor& Color, float FX, float FY, float FW, float FH)
	{
		const float Thickness = FMath::Max(2.0f, DS(3.0f));
		DrawRect(Color, DX(FX), DY(FY), DS(FW), Thickness);
		DrawRect(Color, DX(FX), DY(FY + FH) - Thickness, DS(FW), Thickness);
		DrawRect(Color, DX(FX), DY(FY), Thickness, DS(FH));
		DrawRect(Color, DX(FX + FW) - Thickness, DY(FY), Thickness, DS(FH));
	};

	const float TargetPulse = 0.65f + 0.30f * FMath::Sin((GetWorld() ? GetWorld()->GetTimeSeconds() : 0.0f) * 5.0f);
	for (const FDuelChoiceOption& Option : Request->Options)
	{
		if (!Option.bEnabled || Option.CardUid == 0)
		{
			continue;
		}
		float CardX = 0.0f;
		float CardY = 0.0f;
		float CardW = 0.0f;
		float CardH = 0.0f;
		if (FindBoardCardRect(Option.CardUid, CardX, CardY, CardW, CardH))
		{
			const bool bSelected = DuelChoiceSelected.Contains(Option.Id);
			const FLinearColor FrameColor = bSelected ? Gold
				: FLinearColor(AccentCyan.R, AccentCyan.G, AccentCyan.B, TargetPulse);
			DrawTargetFrame(FrameColor, CardX - 4.0f, CardY - 4.0f, CardW + 8.0f, CardH + 8.0f);
		}
	}

	const float X = 1216.0f;
	const float Y = 110.0f;
	const float W = 360.0f;
	const float H = 760.0f;
	DrawPanel(DX(X), DY(Y), DS(W), DS(H), FLinearColor(0.014f, 0.028f, 0.044f, 0.99f), Gold);
	DrawRect(Gold, DX(X), DY(Y), DS(W), DS(3.0f));
	AddDuelHit(TEXT("choiceblank"), 0, DX(X), DY(Y), DS(W), DS(H));

	FString Title = TEXT("MAKE A CHOICE");
	switch (Request->Type)
	{
	case EDuelChoiceType::SelectCard: Title = TEXT("SELECT A CARD"); break;
	case EDuelChoiceType::SelectCards: Title = TEXT("SELECT CARDS"); break;
	case EDuelChoiceType::SelectZone: Title = TEXT("SELECT A ZONE"); break;
	case EDuelChoiceType::YesNo: Title = TEXT("ACTIVATE EFFECT?"); break;
	case EDuelChoiceType::ChainResponse: Title = TEXT("YOUR RESPONSE"); break;
	case EDuelChoiceType::ActivationOrder: Title = TEXT("ACTIVATION ORDER"); break;
	case EDuelChoiceType::Ante: Title = TEXT("CHOOSE ANTE CARD"); break;
	default: break;
	}
	DrawShadowText(Title, Gold, DX(X + 20.0f), DY(Y + 12.0f), GetFont(false), 0.74f * DuelScale, false);

	const FDuelCard* Source = Request->SourceCardUid != 0 ? DuelEngine->FindCard(Request->SourceCardUid) : nullptr;
	if (Source && (Source->bFaceUp || Source->Controller == EDuelOwner::Player))
	{
		DrawShadowText(DuelFit(FString::Printf(TEXT("FROM %s"), *Source->Data.Name.ToUpper()), W - 40.0f, 0.48f),
			Muted, DX(X + 20.0f), DY(Y + 38.0f), GetFont(false), 0.48f * DuelScale, false);
	}

	const float PromptEndY = (DrawWrappedText(CleanDuelText(Request->Prompt), DX(X + 20.0f), DY(Y + 60.0f),
		DS(W - 40.0f), GetFont(false), 0.58f * DuelScale,
		FLinearColor(0.86f, 0.90f, 0.92f), 2.0f, 5) - DuelOffsetY - DuelShakeY) / DuelScale;

	if (Request->MaxSelections > 1 || Request->MinSelections > 1)
	{
		const FString Amount = Request->MinSelections == Request->MaxSelections
			? FString::Printf(TEXT("SELECT %d"), Request->MaxSelections)
			: FString::Printf(TEXT("SELECT %d TO %d"), Request->MinSelections, Request->MaxSelections);
		DrawShadowText(FString::Printf(TEXT("%s   CHOSEN %d"), *Amount, DuelChoiceSelected.Num()),
			AccentCyan, DX(X + 20.0f), DY(FMath::Max(Y + 132.0f, PromptEndY + 2.0f)),
			GetFont(false), 0.50f * DuelScale, false);
	}

	const int32 PageSize = 8;
	const int32 PageCount = FMath::Max(1, FMath::DivideAndRoundUp(Request->Options.Num(), PageSize));
	DuelChoicePage = FMath::Clamp(DuelChoicePage, 0, PageCount - 1);
	const int32 FirstOption = DuelChoicePage * PageSize;
	const int32 LastOption = FMath::Min(FirstOption + PageSize, Request->Options.Num());
	const float OptionsTop = FMath::Max(Y + 152.0f, PromptEndY + 18.0f);
	const float RowH = 46.0f;
	const float RowGap = 4.0f;

	for (int32 Index = FirstOption; Index < LastOption; ++Index)
	{
		const FDuelChoiceOption& Option = Request->Options[Index];
		const float RowY = OptionsTop + (Index - FirstOption) * (RowH + RowGap);
		const bool bSelected = DuelChoiceSelected.Contains(Option.Id);
		const bool bEnabled = Option.bEnabled;
		const FLinearColor Border = !bEnabled ? FLinearColor(0.24f, 0.28f, 0.30f, 0.7f)
			: (bSelected ? Gold : DuelLine);
		const FLinearColor Fill = bSelected
			? FLinearColor(0.12f, 0.10f, 0.035f, 0.98f)
			: (bEnabled ? FLinearColor(0.025f, 0.048f, 0.068f, 0.96f)
				: FLinearColor(0.018f, 0.028f, 0.034f, 0.92f));
		DrawPanel(DX(X + 20.0f), DY(RowY), DS(W - 40.0f), DS(RowH), Fill, Border);
		if (bSelected)
		{
			DrawRect(Gold, DX(X + 20.0f), DY(RowY), DS(4.0f), DS(RowH));
		}
		DrawRect(FLinearColor(0.04f, 0.07f, 0.09f, 0.9f), DX(X + 28.0f), DY(RowY + 13.0f),
			DS(16.0f), DS(18.0f));
		DrawShadowText(FString::Printf(TEXT("%d"), Index - FirstOption + 1), Muted,
			DX(X + 36.0f), DY(RowY + 13.0f), GetFont(false), 0.42f * DuelScale, true);
		const float LabelY = Option.DisabledReason.IsEmpty() ? RowY + 13.0f : RowY + 5.0f;
		const FLinearColor LabelColor = bEnabled ? Paper : FLinearColor(0.42f, 0.46f, 0.48f);
		const FString Label = CleanDuelText(Option.Label);
		const FString ShortLabel = DuelFit(Label, W - 76.0f, 0.53f);
		if (ShortLabel == Label || !Option.DisabledReason.IsEmpty())
		{
			DrawShadowText(ShortLabel, LabelColor, DX(X + 50.0f), DY(LabelY), GetFont(false), 0.53f * DuelScale, false);
		}
		else
		{
			DrawWrappedText(Label, DX(X + 50.0f), DY(RowY + 6.0f), DS(W - 76.0f), GetFont(false), 0.53f * DuelScale,
				LabelColor, 0.0f, 2);
		}
		if (!Option.DisabledReason.IsEmpty())
		{
			DrawShadowText(DuelFit(Option.DisabledReason, W - 76.0f, 0.40f), FLinearColor(0.66f, 0.48f, 0.40f),
				DX(X + 50.0f), DY(RowY + 25.0f), GetFont(false), 0.40f * DuelScale, false);
		}
		if (bEnabled)
		{
			AddDuelHit(TEXT("choiceoption"), Option.Id, DX(X + 20.0f), DY(RowY), DS(W - 40.0f), DS(RowH));
		}
	}

	float FooterY = OptionsTop + (LastOption - FirstOption) * (RowH + RowGap) + 4.0f;
	if (PageCount > 1)
	{
		DrawDuelButton(TEXT("< PREV"), TEXT("choiceprev"), 0, X + 20.0f, FooterY, 150.0f, 30.0f,
			DuelChoicePage > 0, FLinearColor(0.38f, 0.58f, 0.74f));
		DrawDuelButton(TEXT("NEXT >"), TEXT("choicenext"), 0, X + 182.0f, FooterY, 150.0f, 30.0f,
			DuelChoicePage < PageCount - 1, FLinearColor(0.38f, 0.58f, 0.74f));
		DrawShadowText(FString::Printf(TEXT("PAGE %d / %d"), DuelChoicePage + 1, PageCount), Muted,
			DX(X + W * 0.5f), DY(FooterY + 34.0f), GetFont(false), 0.44f * DuelScale, true);
		FooterY += 48.0f;
	}

	if (Request->MaxSelections > 1)
	{
		const bool bCanConfirm = DuelChoiceSelected.Num() >= Request->MinSelections
			&& DuelChoiceSelected.Num() <= Request->MaxSelections;
		DrawDuelButton(TEXT("CONFIRM"), TEXT("choiceconfirm"), 0, X + 20.0f, FooterY + 8.0f, 320.0f, 38.0f,
			bCanConfirm, FLinearColor(0.42f, 0.72f, 0.52f));
		FooterY += 48.0f;
	}
	const bool bResponseWindow = Request->Type == EDuelChoiceType::ChainResponse;
	if (Request->bCancellable && !bResponseWindow)
	{
		// A response window lists "Don't respond" as an option instead.
		DrawDuelButton(TEXT("CANCEL"), TEXT("choicecancel"), 0, X + 20.0f, FooterY + 8.0f, 320.0f, 34.0f,
			true, FLinearColor(0.72f, 0.42f, 0.38f));
	}

	FString KeyHint = TEXT("1-8  SELECT");
	if (Request->MaxSelections > 1)
	{
		KeyHint += TEXT("     ENTER  CONFIRM");
	}
	if (Request->bCancellable)
	{
		KeyHint += bResponseWindow ? TEXT("     ESC  PASS") : TEXT("     ESC  CANCEL");
	}
	DrawShadowText(KeyHint, Muted, DX(X + W * 0.5f), DY(Y + H - 46.0f),
		GetFont(false), 0.42f * DuelScale, true);

	const bool bCanClickCards = DuelChoiceCardUids.Num() > 0;
	FString ChoiceHint = bCanClickCards ? TEXT("Click a highlighted card or an option.")
		: TEXT("Choose an option to continue.");
	FLinearColor ChoiceHintColor = Muted;
	if (DuelMessageTimer > 0.0f && !DuelMessage.IsEmpty())
	{
		ChoiceHint = DuelMessage;
		ChoiceHintColor = DuelMessageColor;
	}
	DrawShadowText(DuelFit(ChoiceHint, W - 24.0f, 0.46f), ChoiceHintColor,
		DX(X + W * 0.5f), DY(Y + H - 26.0f), GetFont(false), 0.46f * DuelScale, true);
}

void FDADuelUI::DrawDuelResult()
{
	if (!DuelEngine)
	{
		return;
	}
	const float Now = GetWorld() ? GetWorld()->GetTimeSeconds() : 0.0f;
	const float Elapsed = FMath::Max(0.0f, Now - DuelResultEnterTime);
	const float Ease = 1.0f - FMath::Pow(1.0f - FMath::Clamp(Elapsed / 0.52f, 0.0f, 1.0f), 3.0f);
	const float ResultFade = FMath::Clamp(Elapsed / 0.34f, 0.0f, 1.0f);
	const bool bDraw = bDuelResultDraw;
	DrawRect(FLinearColor(0.0f, 0.0f, 0.0f, 0.68f), 0.0f, 0.0f, Canvas->ClipX, Canvas->ClipY);
	for (int32 Band = 0; Band < 7; ++Band)
	{
		DrawRect(FLinearColor(0.16f, 0.30f, 0.40f, 0.018f + Band * 0.004f),
			DX(0.0f), DY(120.0f + Band * 96.0f), Canvas->ClipX, DS(38.0f));
	}
	if (!bDuelResultWon && !bDraw)
	{
		DrawRect(FLinearColor(0.22f, 0.01f, 0.01f, 0.12f), 0.0f, 0.0f, Canvas->ClipX, Canvas->ClipY);
	}

	const float X = 340.0f;
	const float Y = 160.0f;
	const float W = 920.0f;
	const float H = 560.0f;
	const FLinearColor Accent = bDraw
		? FLinearColor(0.72f, 0.72f, 0.80f)
		: (bDuelResultWon ? FLinearColor(0.90f, 0.70f, 0.28f) : FLinearColor(0.80f, 0.42f, 0.34f));
	DrawPanel(DX(X), DY(Y), DS(W), DS(H), FLinearColor(0.018f, 0.034f, 0.052f, 0.99f), Accent);
	DrawRect(Accent, DX(X), DY(Y), DS(W), DS(4.0f));
	DrawRect(FLinearColor(Accent.R, Accent.G, Accent.B, 0.28f), DX(X), DY(Y + 4.0f), DS(W), DS(1.0f));

	if (bDuelResultWon)
	{
		for (int32 I = 0; I < 26; ++I)
		{
			const float Seed = I * 37.71f;
			const float Fall = FMath::Fmod(Elapsed * (42.0f + FMath::Fmod(Seed, 55.0f)) + Seed * 3.0f, 620.0f);
			const float ConfettiX = X + 30.0f + FMath::Fmod(Seed * 23.7f, W - 60.0f)
				+ FMath::Sin(Elapsed * 1.4f + I) * 18.0f;
			const float ConfettiY = Y + Fall;
			const FLinearColor Color = (I % 3 == 0) ? Accent : ((I % 3 == 1)
				? FLinearColor(0.38f, 0.70f, 0.92f) : FLinearColor(0.92f, 0.42f, 0.32f));
			DrawRect(FLinearColor(Color.R, Color.G, Color.B, 0.58f * ResultFade), DX(ConfettiX), DY(ConfettiY),
				DS(3.0f + (I % 2) * 2.0f), DS(9.0f));
		}
	}

	const bool bTimed = IsTimedDuel();
	const FString ResultTitle = bTimed ? (bDuelResultWon ? TEXT("SOLVED") : TEXT("NOT SOLVED"))
		: bDraw ? TEXT("DUEL DRAW") : (bDuelResultWon ? TEXT("DUEL WON") : TEXT("DUEL LOST"));
	DrawShadowText(bTimed ? TEXT("TIMED DUEL") : TEXT("DUEL RESULT"), Muted, DX(X + W * 0.5f), DY(Y - 30.0f),
		GetFont(false), 0.72f * DuelScale, true);
	DrawShadowText(ResultTitle, Accent,
		DX(X + W * 0.5f), DY(Y + 24.0f), GetFont(true), 1.9f * DuelScale, true);
	const FString ResultSubtitle = bDraw
		? FString::Printf(TEXT("%s  -  DRAW"), *DuelOpponentName.ToUpper())
		: (bDuelResultWon
			? FString::Printf(TEXT("%s DEFEATED"), *DuelOpponentName.ToUpper())
			: FString::Printf(TEXT("%s WINS THE DUEL"), *DuelOpponentName.ToUpper()));
	DrawShadowText(ResultSubtitle, Paper,
		DX(X + W * 0.5f), DY(Y + 82.0f), GetFont(false), 0.84f * DuelScale, true);
	// Why it is over: a limit, an empty Deck or Exodia does not show in the Life Points.
	DrawShadowText(DuelFit(DuelEngine->GetResultStats().EndReason, W - 80.0f, 0.62f), Muted,
		DX(X + W * 0.5f), DY(Y + 104.0f), GetFont(false), 0.62f * DuelScale, true);

	const float PortraitW = 228.0f;
	const float PortraitH = 248.0f;
	const float PortraitY = Y + 128.0f;
	const float LeftSlide = (1.0f - Ease) * -260.0f;
	const float RightSlide = (1.0f - Ease) * 260.0f;
	const float JadenAlpha = bDraw ? 1.0f : (bDuelResultWon ? 0.56f : 1.0f);
	const float PlayerAlpha = bDraw ? 1.0f : (bDuelResultWon ? 1.0f : 0.56f);
	DrawDuelPortrait(GetOpponentPortraitId(), DX(X + 44.0f + LeftSlide), DY(PortraitY), DS(PortraitW), DS(PortraitH),
		bDraw ? FLinearColor(0.56f, 0.54f, 0.48f) : (bDuelResultWon ? FLinearColor(0.52f, 0.38f, 0.22f) : Accent),
		JadenAlpha, false, bDraw ? FString() : (bDuelResultWon ? TEXT("sad") : TEXT("laugh")));
	DrawDuelPortrait(TEXT("player"), DX(X + W - 44.0f - PortraitW + RightSlide), DY(PortraitY),
		DS(PortraitW), DS(PortraitH),
		bDraw ? FLinearColor(0.52f, 0.54f, 0.62f) : (bDuelResultWon ? Accent : FLinearColor(0.52f, 0.34f, 0.30f)),
		PlayerAlpha, false, bDraw ? FString() : (bDuelResultWon ? TEXT("laugh") : TEXT("sad")));

	DrawShadowText(DuelOpponentName.ToUpper(), Gold, DX(X + 44.0f + PortraitW * 0.5f), DY(PortraitY + PortraitH + 8.0f),
		GetFont(false), 0.68f * DuelScale, true);
	DrawShadowText(TEXT("YOU"), AccentCyan, DX(X + W - 44.0f - PortraitW * 0.5f),
		DY(PortraitY + PortraitH + 8.0f), GetFont(false), 0.68f * DuelScale, true);
	DrawShadowText(TEXT("VS"), Muted, DX(X + W * 0.5f), DY(PortraitY + 104.0f),
		GetFont(true), 1.25f * DuelScale, true);

	DrawShadowText(FString::Printf(TEXT("YOU  %d LP        %s  %d LP        TURN %d"),
		DuelEngine->GetSide(EDuelOwner::Player).LP, *DuelOpponentName.ToUpper(),
		DuelEngine->GetSide(EDuelOwner::Opponent).LP, DuelEngine->GetTurnNumber()),
		FLinearColor(0.7f, 0.78f, 0.8f), DX(X + W * 0.5f), DY(Y + 418.0f), GetFont(false), 0.68f * DuelScale, true);
	const FString ResultQuote = bTimed
		? (bDuelResultWon ? TEXT("Every step in the right order. The timed section is cleared.")
			: TEXT("There was a way to win this turn. Read every card on the board, your Graveyard and Extra Deck too."))
		: bDraw
		? TEXT("\"A draw. Neither of us could break through - we settle this another time.\"")
		: (bDuelResultWon
			? TEXT("\"Good duel. You read the field better than I did - come back for a rematch whenever you want.\"")
			: TEXT("\"That was a solid attempt. Shuffle up, rethink your plays, and challenge me again.\""));
	DrawWrappedText(ResultQuote,
		DX(X + W * 0.5f), DY(Y + 444.0f), DS(W - 220.0f), GetFont(false), 0.70f * DuelScale, Paper, 3.0f, 2, true);

	if (bDuelScenarioActive)
	{
		DrawDuelButton(TEXT("CONTINUE"), TEXT("return"), 0, X + (W - 220.0f) * 0.5f, Y + 492.0f,
			220.0f, 44.0f, true, FLinearColor(0.42f, 0.68f, 0.86f));
		DrawShadowText(TEXT("Enter / Esc: continue the exam"), Muted,
			DX(X + W * 0.5f), DY(Y + 544.0f), GetFont(false), 0.55f * DuelScale, true);
	}
	else
	{
		DrawDuelButton(TEXT("REMATCH"), TEXT("rematch"), 0, X + 226.0f, Y + 492.0f, 220.0f, 44.0f,
			true, Accent);
		DrawDuelButton(TEXT("RETURN TO ISLAND"), TEXT("return"), 0, X + 474.0f, Y + 492.0f, 220.0f, 44.0f,
			true, FLinearColor(0.42f, 0.68f, 0.86f));
		DrawShadowText(TEXT("Enter: rematch     Esc: return to the island"), Muted,
			DX(X + W * 0.5f), DY(Y + 544.0f), GetFont(false), 0.55f * DuelScale, true);
	}
}

void FDADuelUI::DrawDuelPile()
{
	if (!DuelEngine)
	{
		return;
	}
	DuelHitTargets.Reset();
	DrawRect(FLinearColor(0.0f, 0.0f, 0.0f, 0.66f), 0.0f, 0.0f, Canvas->ClipX, Canvas->ClipY);

	const FDuelSide& Side = DuelEngine->GetSide(DuelPileOwner);
	const TArray<FDuelCard>* Cards = nullptr;
	FString Title;
	bool bContentsHidden = false;
	switch (DuelPileType)
	{
	case EDuelPileType::Deck:
		Cards = &Side.Deck;
		Title = TEXT("DECK");
		bContentsHidden = true;
		break;
	case EDuelPileType::Extra:
		Cards = &Side.Extra;
		Title = TEXT("EXTRA DECK");
		bContentsHidden = DuelPileOwner == EDuelOwner::Opponent;
		break;
	case EDuelPileType::Graveyard:
		Cards = &Side.Graveyard;
		Title = TEXT("GRAVEYARD");
		break;
	case EDuelPileType::Banished:
		Cards = &Side.Banished;
		Title = TEXT("BANISHED");
		break;
	default:
		return;
	}

	const float X = 260.0f;
	const float Y = 90.0f;
	const float W = 1080.0f;
	const float H = 720.0f;
	DrawPanel(DX(X), DY(Y), DS(W), DS(H), FLinearColor(0.02f, 0.038f, 0.058f, 0.99f), DuelLine);
	DrawShadowText(FString::Printf(TEXT("%s  -  %s  (%d)"),
		*Side.Name.ToUpper(), *Title, Cards->Num()), Gold, DX(X + 26.0f), DY(Y + 20.0f), GetFont(false), 0.9f * DuelScale, false);
	DrawShadowText(bContentsHidden ? TEXT("The cards are face-down.")
		: Cards->Num() == 0 ? TEXT("No cards here.") : TEXT("Click a card to read it. Esc closes."),
		Muted, DX(X + 26.0f), DY(Y + 48.0f), GetFont(false), 0.62f * DuelScale, false);
	DrawDuelButton(TEXT("CLOSE"), TEXT("closepile"), 0, X + W - 140.0f, Y + 16.0f, 110.0f, 34.0f);

	if (bContentsHidden)
	{
		if (Cards->Num() > 0)
		{
			DrawDuelCard((*Cards)[0], DX(X + W * 0.5f - 90.0f), DY(Y + 210.0f), DS(180.0f), DS(261.0f), true);
		}
		return;
	}

	// The largest cards with which the whole pile fits.
	const float Gap = 14.0f;
	const float NameH = 18.0f;
	const float GridMaxW = W - 40.0f;
	const float GridMaxH = H - 106.0f;
	float CardW = 104.0f;
	int32 Columns = 1;
	do
	{
		CardW -= 4.0f;
		Columns = FMath::FloorToInt((GridMaxW + Gap) / (CardW + Gap));
	}
	while (CardW > 44.0f && Columns * FMath::FloorToInt(GridMaxH / (CardW * 1.45f + NameH)) < Cards->Num());
	const float CardH = CardW * 1.45f;
	const float StartX = X + (W - Columns * (CardW + Gap) + Gap) * 0.5f;
	const float StartY = Y + 88.0f;
	for (int32 I = 0; I < Cards->Num(); ++I)
	{
		const FDuelCard& Card = (*Cards)[I];
		const float CX = StartX + (I % Columns) * (CardW + Gap);
		const float CY = StartY + (I / Columns) * (CardH + NameH);
		DrawDuelCard(Card, DX(CX), DY(CY), DS(CardW), DS(CardH), false, false, IsDuelHoverRect(CX, CY, CardW, CardH));
		DrawShadowText(DuelFit(Card.Data.Name, CardW + Gap - 4.0f, 0.44f), Paper, DX(CX + CardW * 0.5f), DY(CY + CardH + 2.0f),
			GetFont(false), 0.44f * DuelScale, true);
		AddDuelHit(TEXT("inspect"), Card.Uid, DX(CX), DY(CY), DS(CardW), DS(CardH));
	}
}

void FDADuelUI::DrawDuelCard(const FDuelCard& Card, float X, float Y, float W, float H,
	bool bFaceDown, bool bSelected, bool bHovered, bool bDefense, bool bChoiceTarget)
{
	if (!Canvas)
	{
		return;
	}
	float FxOffsetX = 0.0f;
	float FxOffsetY = 0.0f;
	float FxScale = 1.0f;
	float FxAlpha = 1.0f;
	GetDuelCardFx(Card.Uid, FxOffsetX, FxOffsetY, FxScale, FxAlpha);
	X += DS(FxOffsetX);
	Y += DS(FxOffsetY);
	W *= FxScale;
	H *= FxScale;
	UCardArtSubsystem* Art = GetCardArt();
	float BorderWidth = 1.0f;
	FLinearColor Border = FLinearColor(0.30f, 0.38f, 0.44f, 0.7f);
	if (bDefense) Border = FLinearColor(0.32f, 0.62f, 0.86f, 0.9f);
	if (bHovered || bSelected)
	{
		Border = bSelected ? Gold : Paper;
		BorderWidth = bSelected ? 3.0f : 2.0f;
	}
	if (bChoiceTarget)
	{
		Border = bSelected ? Gold : AccentCyan;
		BorderWidth = FMath::Max(BorderWidth, bSelected ? 3.0f : 2.0f);
		const float Now = GetWorld() ? GetWorld()->GetTimeSeconds() : 0.0f;
		const float Pulse = 0.55f + 0.35f * FMath::Sin(Now * 5.0f);
		DrawRect(FLinearColor(AccentCyan.R, AccentCyan.G, AccentCyan.B, 0.20f * Pulse),
			X - DS(5.0f), Y - DS(5.0f), W + DS(10.0f), H + DS(10.0f));
	}

	DrawRect(FLinearColor(0.0f, 0.0f, 0.0f, 0.55f), X + DS(3.0f), Y + DS(4.0f), W, H);
	DrawRect(Border, X, Y, W, H);
	DrawRect(FLinearColor(0.01f, 0.02f, 0.03f, 1.0f), X + BorderWidth, Y + BorderWidth,
		W - BorderWidth * 2.0f, H - BorderWidth * 2.0f);

	if (bFaceDown)
	{
		UTexture2D* Back = Art ? Art->GetCardBack() : nullptr;
		if (Back)
		{
			DrawTexture(Back, X + BorderWidth, Y + BorderWidth, W - BorderWidth * 2.0f, H - BorderWidth * 2.0f,
				0.0f, 0.0f, 1.0f, 1.0f, FLinearColor(0.72f, 0.8f, 0.92f, FxAlpha));
		}
		else
		{
			DrawRect(FLinearColor(0.08f, 0.18f, 0.36f, 1.0f), X + BorderWidth, Y + BorderWidth,
				W - BorderWidth * 2.0f, H - BorderWidth * 2.0f);
			DrawPanel(X + W * 0.18f, Y + H * 0.18f, W * 0.64f, H * 0.64f,
				FLinearColor(0.03f, 0.08f, 0.18f, 1.0f), FLinearColor(0.3f, 0.5f, 0.8f, 0.8f));
		}
		if (bDefense)
		{
			DrawRect(FLinearColor(0.1f, 0.35f, 0.6f, 0.75f), X + W - DS(28.0f), Y + DS(4.0f), DS(24.0f), DS(14.0f));
			DrawShadowText(TEXT("DEF"), Paper, X + W - DS(16.0f), Y + DS(5.0f), GetFont(false), 0.38f * DuelScale, true);
		}
		return;
	}

	UTexture2D* Texture = Art ? Art->GetCardArt(Card.Data.Id) : nullptr;
	if (Texture)
	{
		DrawTexture(Texture, X + BorderWidth, Y + BorderWidth, W - BorderWidth * 2.0f, H - BorderWidth * 2.0f,
			0.0f, 0.0f, 1.0f, 1.0f, FLinearColor(1.0f, 1.0f, 1.0f, FxAlpha));
	}
	else
	{
		FLinearColor Fill = FLinearColor(0.19f, 0.16f, 0.1f, 1.0f);
		if (Card.IsSpell()) Fill = FLinearColor(0.07f, 0.22f, 0.24f, 1.0f);
		else if (Card.IsTrap()) Fill = FLinearColor(0.22f, 0.09f, 0.24f, 1.0f);
		else if (Card.IsFusion()) Fill = FLinearColor(0.26f, 0.16f, 0.06f, 1.0f);
		DrawRect(Fill, X + BorderWidth, Y + BorderWidth, W - BorderWidth * 2.0f, H - BorderWidth * 2.0f);
		DrawWrappedText(Card.Data.Name, X + DS(6.0f), Y + DS(Card.Counters > 0 ? 27.0f : 10.0f), W - DS(12.0f),
			GetFont(false), 0.44f * DuelScale, Paper, 1.0f);
		if (Card.IsMonster())
		{
			DrawShadowText(FString::Printf(TEXT("%d/%d"), Card.Data.Atk, Card.Data.Def), Paper,
				X + W * 0.5f, Y + H - DS(20.0f), GetFont(false), 0.4f * DuelScale, true);
		}
	}

	if (bDefense)
	{
		DrawRect(FLinearColor(0.1f, 0.35f, 0.6f, 0.8f), X + W - DS(30.0f), Y + DS(6.0f), DS(25.0f), DS(14.0f));
		DrawShadowText(TEXT("DEF"), Paper, X + W - DS(17.5f), Y + DS(6.0f), GetFont(false), 0.4f * DuelScale, true);
	}

	if (Card.Counters > 0)
	{
		const float Badge = DS(22.0f);
		DrawRect(FLinearColor(0.06f, 0.04f, 0.01f, 0.92f), X + DS(3.0f), Y + DS(3.0f), Badge, Badge);
		DrawRect(Gold, X + DS(3.0f), Y + DS(3.0f), Badge, 1.0f);
		DrawShadowText(FString::Printf(TEXT("%d"), Card.Counters), Gold, X + DS(3.0f) + Badge * 0.5f,
			Y + DS(6.0f), GetFont(false), 0.46f * DuelScale, true);
	}

	if (Card.EquippedToUid != 0)
	{
		const float BadgeW = DS(24.0f);
		const float BadgeH = DS(14.0f);
		const float BadgeX = X + DS(3.0f);
		const float BadgeY = Y + H - BadgeH - DS(3.0f);
		DrawRect(FLinearColor(0.04f, 0.16f, 0.18f, 0.94f), BadgeX, BadgeY, BadgeW, BadgeH);
		DrawRect(AccentCyan, BadgeX, BadgeY, BadgeW, 1.0f);
		DrawShadowText(TEXT("EQ"), AccentCyan, BadgeX + BadgeW * 0.5f, BadgeY + DS(1.0f),
			GetFont(false), 0.38f * DuelScale, true);
	}
}

void FDADuelUI::DrawDuelButton(const FString& Label, const FString& Action, int32 Value,
	float X, float Y, float W, float H, bool bEnabled, FLinearColor Accent)
{
	const bool bHover = bEnabled && DuelMousePosition.X >= DX(X) && DuelMousePosition.X <= DX(X + W)
		&& DuelMousePosition.Y >= DY(Y) && DuelMousePosition.Y <= DY(Y + H);
	FLinearColor Border = bEnabled ? Accent : FLinearColor(0.25f, 0.3f, 0.34f, 0.6f);
	if (bHover) Border = Paper;
	DrawPanel(DX(X), DY(Y), DS(W), DS(H),
		bHover ? FLinearColor(0.06f, 0.11f, 0.16f, 0.98f) : FLinearColor(0.025f, 0.045f, 0.065f, 0.96f), Border);
	DrawShadowText(DuelFit(Label, W - 10.0f, 0.62f), bEnabled ? Paper : FLinearColor(0.42f, 0.48f, 0.52f),
		DX(X + W * 0.5f), DY(Y + H * 0.5f - 8.0f), GetFont(false), 0.62f * DuelScale, true);
	if (bEnabled)
	{
		AddDuelHit(Action, Value, DX(X), DY(Y), DS(W), DS(H));
	}
}

