// Duel Academy Island - what the cast import needs from the engine and Unreal's Python cannot reach.

#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "DACastTools.generated.h"

class USkeletalMesh;

/** Editor-time helpers of Content/Python/duel_academy/importer.py. Outside the editor they do nothing. */
UCLASS()
class DUELACADEMYISLAND_API UDACastTools : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/**
	 * Sets the reduction of the levels of detail from FirstLod up: keep the morph targets (off by default, a face would
	 * freeze from LOD 1 on), and for LOD 1 + i a share of the triangles and the screen size below which it takes over.
	 * Returns how many levels changed; they have to be regenerated.
	 */
	UFUNCTION(BlueprintCallable, Category = "Duel Academy|Editor")
	static int32 TuneLods(USkeletalMesh* Mesh, const TArray<float>& TriangleShares, const TArray<float>& ScreenSizes, int32 FirstLod);

	/** How many morph targets move something in a level of detail. */
	UFUNCTION(BlueprintCallable, Category = "Duel Academy|Editor")
	static int32 CountMorphs(USkeletalMesh* Mesh, int32 Lod);
};
