// Duel Academy Island - graphics levels, see DAGraphics.h.

#include "DAGraphics.h"

#include "DuelAcademyIsland.h"

#include "Engine/Engine.h"
#include "Engine/GameViewportClient.h"
#include "GameFramework/GameUserSettings.h"
#include "Misc/App.h"
#include "Misc/CommandLine.h"
#include "Misc/ConfigCacheIni.h"
#include "Misc/Parse.h"
#include "UnrealClient.h"

// (a name of its own: Unreal builds many files as one, and a bare "Key" would hide behind the variables of the others)
namespace DAGraphicsPrivate
{
	const TCHAR* IniSection = TEXT("DuelAcademy.Graphics");
	const TCHAR* IniKey = TEXT("Level");

	/** 0 low, 1 medium, 2 high, 3 epic, by group. */
	struct FLevel
	{
		int32 Light;            // global illumination and reflections: the dearest by far, and hard to tell apart above 2
		int32 Shadow;
		int32 Post;
		int32 Effects;          // fog and clouds
		int32 Rest;             // textures, foliage, shading, view distance, anti-aliasing: they cost little here
		int32 Rows;             // rows of the picture that are drawn before upscaling, 0 = all
		float Least;            // but never less than this percentage
	};
	const FLevel Levels[] =
	{
		{ 1, 1, 1, 1, 2, 1080, 50.f },
		{ 2, 2, 2, 2, 3, 1300, 58.f },
		{ 3, 3, 3, 3, 3, 1440, 67.f },
		{ 3, 3, 3, 3, 3, 0, 100.f },
	};

	EDAGraphics FromName(const FString& Name)
	{
		const int32 Index = DAGraphics::Names().IndexOfByPredicate([&Name](const FString& Known) { return Known.Equals(Name, ESearchCase::IgnoreCase); });
		return Index == INDEX_NONE ? EDAGraphics::Balanced : static_cast<EDAGraphics>(Index);
	}

	bool HasPicture()
	{
		return GEngine && FApp::CanEverRender() && !IsRunningCommandlet();
	}

	int32 RowsOfScreen(UGameUserSettings& Settings)
	{
		if (GEngine->GameViewport && GEngine->GameViewport->Viewport)
		{
			const FIntPoint Size = GEngine->GameViewport->Viewport->GetSizeXY();
			if (Size.Y > 0)
			{
				return Size.Y;
			}
		}
		// Before there is a window. One without a border has the size of the desktop.
		return Settings.GetFullscreenMode() == EWindowMode::WindowedFullscreen ? Settings.GetDesktopResolution().Y : Settings.GetScreenResolution().Y;
	}

	void Apply()
	{
		UGameUserSettings* Settings = HasPicture() ? GEngine->GetGameUserSettings() : nullptr;
		if (!Settings)
		{
			return;
		}
		const EDAGraphics Level = DAGraphics::Get();
		const FLevel& Want = Levels[static_cast<int32>(Level)];
		Settings->SetGlobalIlluminationQuality(Want.Light);
		Settings->SetReflectionQuality(Want.Light);
		Settings->SetShadowQuality(Want.Shadow);
		Settings->SetPostProcessingQuality(Want.Post);
		Settings->SetVisualEffectQuality(Want.Effects);
		Settings->SetTextureQuality(Want.Rest);
		Settings->SetFoliageQuality(Want.Rest);
		Settings->SetShadingQuality(Want.Rest);
		Settings->SetViewDistanceQuality(Want.Rest);
		Settings->SetAntiAliasingQuality(Want.Rest);
		const int32 Rows = RowsOfScreen(*Settings);
		const float Percentage = DAGraphics::ScreenPercentage(Level, Rows);
		Settings->SetResolutionScaleValueEx(Percentage);
		Settings->ApplyNonResolutionSettings();
		UE_LOG(LogDuelAcademyIsland, Display, TEXT("Graphics: %s, %.0f%% of %d rows"),
			*DAGraphics::Names()[static_cast<int32>(Level)], Percentage, Rows);
	}

	void OnResized(FViewport* Viewport, uint32)
	{
		if (GEngine && GEngine->GameViewport && Viewport == GEngine->GameViewport->Viewport)
		{
			Apply();
		}
	}
}

const TArray<FString>& DAGraphics::Names()
{
	static const TArray<FString> All = { TEXT("Performance"), TEXT("Balanced"), TEXT("High"), TEXT("Native") };
	return All;
}

EDAGraphics DAGraphics::Get()
{
	FString Name;
	if (!FParse::Value(FCommandLine::Get(), TEXT("DAGraphics="), Name) && GConfig)
	{
		GConfig->GetString(DAGraphicsPrivate::IniSection, DAGraphicsPrivate::IniKey, Name, GGameUserSettingsIni);
	}
	return DAGraphicsPrivate::FromName(Name);
}

void DAGraphics::Set(EDAGraphics Level)
{
	if (GConfig)
	{
		GConfig->SetString(DAGraphicsPrivate::IniSection, DAGraphicsPrivate::IniKey, *Names()[static_cast<int32>(Level)], GGameUserSettingsIni);
		GConfig->Flush(false, GGameUserSettingsIni);
	}
	DAGraphicsPrivate::Apply();
}

void DAGraphics::Start()
{
	static bool bListening = false;
	if (!DAGraphicsPrivate::HasPicture())
	{
		return;
	}
	if (!bListening)
	{
		bListening = true;
		FViewport::ViewportResizedEvent.AddStatic(&DAGraphicsPrivate::OnResized);
	}
	DAGraphicsPrivate::Apply();
}

float DAGraphics::ScreenPercentage(EDAGraphics Level, int32 Rows)
{
	const DAGraphicsPrivate::FLevel& Want = DAGraphicsPrivate::Levels[static_cast<int32>(Level)];
	if (Want.Rows <= 0 || Rows <= 0)
	{
		return 100.f;
	}
	return FMath::Clamp(100.f * static_cast<float>(Want.Rows) / static_cast<float>(Rows), Want.Least, 100.f);
}
