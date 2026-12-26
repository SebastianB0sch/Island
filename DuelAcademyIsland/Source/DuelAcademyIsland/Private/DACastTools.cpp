#include "DACastTools.h"

#include "Animation/MorphTarget.h"
#include "Engine/SkeletalMesh.h"

int32 UDACastTools::TuneLods(USkeletalMesh* Mesh, const TArray<float>& TriangleShares, const TArray<float>& ScreenSizes, int32 FirstLod)
{
	int32 Changed = 0;
#if WITH_EDITOR
	if (!Mesh)
	{
		return 0;
	}
	for (int32 Lod = FMath::Max(FirstLod, 0); Lod < Mesh->GetLODNum(); ++Lod)
	{
		FSkeletalMeshLODInfo* Info = Mesh->GetLODInfo(Lod);
		if (!Info)
		{
			continue;
		}
		bool bChanged = !Info->ReductionSettings.bRemapMorphTargets;
		Info->ReductionSettings.bRemapMorphTargets = true;
		if (TriangleShares.IsValidIndex(Lod - 1) && !FMath::IsNearlyEqual(Info->ReductionSettings.NumOfTrianglesPercentage, TriangleShares[Lod - 1], 1.e-4f))
		{
			Info->ReductionSettings.NumOfTrianglesPercentage = TriangleShares[Lod - 1];
			bChanged = true;
		}
		if (ScreenSizes.IsValidIndex(Lod - 1))
		{
			Info->ScreenSize.Default = ScreenSizes[Lod - 1];
		}
		Changed += bChanged ? 1 : 0;
	}
#endif
	return Changed;
}

int32 UDACastTools::CountMorphs(USkeletalMesh* Mesh, int32 Lod)
{
	int32 Count = 0;
	if (Mesh)
	{
		for (const UMorphTarget* Morph : Mesh->GetMorphTargets())
		{
			Count += Morph && Morph->HasDataForLOD(Lod) ? 1 : 0;
		}
	}
	return Count;
}
