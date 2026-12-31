// Stand-ins for the HUD, player controller and canvas that FDADuelUI draws on: input is scripted, and every
// draw call is recorded so a test can check it and render_frame.py can turn it into a picture.
#pragma once

#include "UnrealShim.h"

#include <set>

struct FTextureResource {};
typedef FTextureResource FTexture;
enum { TF_Bilinear, TEXTUREGROUP_UI };
class UTexture : public UObject
{
public:
	FTextureResource Resource;
	std::string Path;
	bool SRGB = false, NeverStream = false;
	int Filter = 0, LODGroup = 0;
	FTextureResource* GetResource() { return &Resource; }
	void UpdateResource() { ByResource()[&Resource] = Path; }
	static std::unordered_map<const FTextureResource*, std::string>& ByResource() { static std::unordered_map<const FTextureResource*, std::string> M; return M; }
};
class UTexture2D : public UTexture {};
struct FImageUtils
{
	static UTexture2D* ImportFileAsTexture2D(const FString& Path) { UTexture2D* T = NewObject<UTexture2D>(); T->Path = Path.S; return T; }
};
inline FTextureResource* GWhiteTexture = new FTextureResource;

/** Liberation Sans advance widths: close to the engine's Roboto, but not equal, so text widths are approximate. */
class UFont : public UObject
{
public:
	float Em;
	explicit UFont(float InEm) : Em(InEm) {}
	int32 GetStringSize(const TCHAR* Text) const { return GetStringSize(Text, std::strlen(Text)); }
	int32 GetStringSize(const TCHAR* Text, size_t Length) const
	{
		static const uint16 Widths[95] = { 278,278,355,556,556,889,667,191,333,333,389,584,278,333,278,278,556,556,556,556,556,556,556,556,556,556,278,278,584,584,584,556,1015,667,667,722,722,667,611,778,722,278,500,667,556,833,722,778,667,778,722,667,611,722,667,944,667,667,611,278,278,278,469,556,333,556,556,500,556,556,278,556,556,222,222,500,222,833,556,556,556,556,333,500,278,556,500,722,500,500,500,334,260,334,584 };
		int32 Sum = 0;
		for (size_t I = 0; I < Length; ++I)
		{
			const uint32 Letter = (uint8)Text[I] - 32u;
			Sum += Letter < 95 ? Widths[Letter] : 556;
		}
		return (int32)std::ceil(Sum * Em / 1000.f);
	}
	int32 GetStringHeightSize(const TCHAR*) const { return (int32)std::ceil(Em * 1.17f); }
};
class UEngine : public UObject { public: UFont* GetLargeFont() { return nullptr; } UFont* GetMediumFont() { return nullptr; } };
inline UEngine* GEngine = nullptr;

enum ESimpleElementBlendMode { SE_BLEND_Opaque, SE_BLEND_Translucent, SE_BLEND_Additive };
struct FCanvasItem
{
	FVector2D Position;
	FLinearColor Color;
	ESimpleElementBlendMode BlendMode = SE_BLEND_Opaque;
	void SetColor(const FLinearColor& C) { Color = C; }
};
struct FCanvasTileItem : FCanvasItem
{
	const FTextureResource* Texture;
	FVector2D Size, UV0{ 0, 0 }, UV1{ 1, 1 };
	FCanvasTileItem(const FVector2D& P, const FTextureResource* T, const FVector2D& S, const FLinearColor& C) : Texture(T), Size(S) { Position = P; Color = C; }
	FCanvasTileItem(const FVector2D& P, const FTextureResource* T, const FVector2D& S, const FVector2D& A, const FVector2D& B, const FLinearColor& C)
		: Texture(T), Size(S), UV0(A), UV1(B) { Position = P; Color = C; }
};
struct FCanvasTextItem : FCanvasItem
{
	FText Text;
	const UFont* Font;
	FVector2D Scale{ 1, 1 };
	FCanvasTextItem(const FVector2D& P, FText T, const UFont* F, const FLinearColor& C) : Text(MoveTemp(T)), Font(F) { Position = P; Color = C; }
	void EnableShadow(const FLinearColor&) {}
};
struct FCanvasLineItem : FCanvasItem
{
	FVector2D End;
	float LineThickness = 0;
	FCanvasLineItem(const FVector2D& A, const FVector2D& B) : End(B) { Position = A; }
};

struct FDrawCommand
{
	enum EKind { Tile, Text, Line } Kind;
	/** Lines keep their end point in W/H. */
	double X, Y, W, H;
	FLinearColor Color;
	std::string Label;
	double Size = 0, U0 = 0, V0 = 0, U1 = 1, V1 = 1;
};
class UCanvas : public UObject
{
public:
	float ClipX = 1600, ClipY = 900;
	std::vector<FDrawCommand> Commands;
	const UFont* LastFont = nullptr;
	int32 LastWidth = 0;
	void DrawItem(const FCanvasTileItem& I)
	{
		const auto It = UTexture::ByResource().find(I.Texture);
		Commands.push_back({ FDrawCommand::Tile, I.Position.X, I.Position.Y, I.Size.X, I.Size.Y, I.Color,
			It == UTexture::ByResource().end() ? "" : It->second, 0, I.UV0.X, I.UV0.Y, I.UV1.X, I.UV1.Y });
	}
	void DrawItem(const FCanvasTextItem& I)
	{
		const FString& T = I.Text.ToString();
		// An outline is the same line several times over: measured once.
		if (I.Font != LastFont || Commands.empty() || Commands.back().Kind != FDrawCommand::Text || Commands.back().Label != T.S)
		{
			LastFont = I.Font;
			LastWidth = I.Font->GetStringSize(*T, T.S.size());
		}
		Commands.push_back({ FDrawCommand::Text, I.Position.X, I.Position.Y, LastWidth * I.Scale.X,
			I.Font->GetStringHeightSize(*T) * I.Scale.Y, I.Color, T.S, I.Font->Em * I.Scale.Y });
	}
	void DrawItem(const FCanvasLineItem& I)
	{
		Commands.push_back({ FDrawCommand::Line, I.Position.X, I.Position.Y, I.End.X, I.End.Y, I.Color, "", I.LineThickness });
	}
};

struct FKey { const char* Name; bool operator==(const FKey& O) const { return !std::strcmp(Name, O.Name); } };
namespace EKeys
{
#define SHIM_KEY(K) inline const FKey K{ #K };
	SHIM_KEY(LeftMouseButton) SHIM_KEY(RightMouseButton) SHIM_KEY(SpaceBar) SHIM_KEY(Enter) SHIM_KEY(Escape) SHIM_KEY(End)
	SHIM_KEY(One) SHIM_KEY(Two) SHIM_KEY(Three) SHIM_KEY(Four) SHIM_KEY(Five) SHIM_KEY(Six) SHIM_KEY(Seven) SHIM_KEY(Eight)
	SHIM_KEY(B) SHIM_KEY(N)
#undef SHIM_KEY
}
struct FInputModeGameAndUI {};
struct FInputModeGameOnly {};
class APawn : public UObject {};
class ADAStudentCharacter : public APawn { public: void SetDuelPose(bool) {} };
class APlayerController : public UObject
{
public:
	bool bShowMouseCursor = false;
	FVector2D Mouse;
	std::set<std::string> Pressed;
	template <class M> void SetInputMode(const M&) {}
	APawn* GetPawn() const { return nullptr; }
	bool WasInputKeyJustPressed(const FKey& K) const { return Pressed.count(K.Name) != 0; }
	bool GetMousePosition(float& X, float& Y) const { X = (float)Mouse.X; Y = (float)Mouse.Y; return true; }
};
class ADAHUD : public UObject
{
public:
	APlayerController Controller;
	mutable UWorld World;
	mutable UFont Small{ 13.33f }, Big{ 18.f };
	APlayerController* GetOwningPlayerController() { return &Controller; }
	UWorld* GetWorld() const { return &World; }
	UGameInstance* GetGameInstance() const { return UGameInstance::Get(); }
	UFont* GetSmallFont() const { return &Small; }
	UFont* GetBigFont() const { return &Big; }
};
