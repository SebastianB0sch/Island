// Duel Academy Island - named scene anchor implementation.

#include "DASceneAnchor.h"

#include "Camera/CameraTypes.h"
#include "Components/SceneComponent.h"

#if WITH_EDITORONLY_DATA
#include "Components/BillboardComponent.h"
#include "Components/TextRenderComponent.h"
#endif

ADASceneAnchor::ADASceneAnchor()
{
	PrimaryActorTick.bCanEverTick = false;

	Root = CreateDefaultSubobject<USceneComponent>(TEXT("Root"));
	RootComponent = Root;

#if WITH_EDITORONLY_DATA
	EditorIcon = CreateEditorOnlyDefaultSubobject<UBillboardComponent>(TEXT("EditorIcon"));
	if (EditorIcon)
	{
		EditorIcon->SetupAttachment(Root);
		EditorIcon->bIsScreenSizeScaled = true;
	}

	EditorLabel = CreateEditorOnlyDefaultSubobject<UTextRenderComponent>(TEXT("EditorLabel"));
	if (EditorLabel)
	{
		EditorLabel->SetupAttachment(Root);
		EditorLabel->SetHorizontalAlignment(EHTA_Center);
		EditorLabel->SetWorldSize(45.f);
		EditorLabel->SetTextRenderColor(FColor(120, 220, 255));
		EditorLabel->SetRelativeLocation(FVector(0.f, 0.f, 90.f));
		EditorLabel->bIsEditorOnly = true;
	}
#endif
}

void ADASceneAnchor::OnConstruction(const FTransform& Transform)
{
	Super::OnConstruction(Transform);

#if WITH_EDITORONLY_DATA
	if (EditorLabel)
	{
		EditorLabel->SetText(FText::FromString(AnchorId));
		EditorLabel->SetWorldSize(FMath::Clamp(FOV, 20.f, 90.f) * 0.8f);
	}
#endif
}

FVector ADASceneAnchor::GetLookAtLocation() const
{
	return bUseLookAt ? LookAtTarget : GetActorLocation() + GetActorForwardVector() * 100.f;
}

FTransform ADASceneAnchor::GetViewTransform() const
{
	// Every other mark lies on the floor; a scene that looks from one looks from the eyes of who stands there.
	const FVector Eye = GetActorLocation() + FVector(0.f, 0.f, Kind == EDASceneAnchorKind::Camera ? 0.f : 160.f);
	const FRotator ViewRotation = bUseLookAt ? (LookAtTarget - Eye).Rotation() : GetActorRotation();
	return FTransform(ViewRotation, Eye);
}

void ADASceneAnchor::CalcCamera(float DeltaTime, FMinimalViewInfo& OutResult)
{
	// Without a camera component the engine would look along the actor's own yaw and leave LookAtTarget and FOV out.
	Super::CalcCamera(DeltaTime, OutResult);
	const FTransform View = GetViewTransform();
	OutResult.Location = View.GetLocation();
	OutResult.Rotation = View.Rotator();
	OutResult.FOV = FOV;
}

bool ADASceneAnchor::HasTag(const FString& Tag) const
{
	for (const FString& Existing : AnchorTags)
	{
		if (Existing.Equals(Tag, ESearchCase::IgnoreCase))
		{
			return true;
		}
	}
	return false;
}
