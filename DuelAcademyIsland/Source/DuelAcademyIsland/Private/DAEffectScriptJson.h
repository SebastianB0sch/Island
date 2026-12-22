// Small JSON readers shared by the effect runtime and the AI's card estimates.

#pragma once

#include "CoreMinimal.h"
#include "Dom/JsonObject.h"
#include "Dom/JsonValue.h"

namespace DAEffectJson
{
	inline FString ReadString(const TSharedPtr<FJsonObject>& Object, const TCHAR* Key, const FString& Default = FString())
	{
		FString Value;
		if (Object.IsValid() && Object->TryGetStringField(Key, Value))
		{
			return Value;
		}
		return Default;
	}

	inline int32 ReadInt(const TSharedPtr<FJsonObject>& Object, const TCHAR* Key, int32 Default = 0)
	{
		// D9: script-read ints are clamped well past any legal value (LP
		// amounts, draw counts, counters, card ids) so malformed JSON cannot
		// produce runaway or implementation-defined truncation values.
		double Number = 0.0;
		if (Object.IsValid() && Object->TryGetNumberField(Key, Number))
		{
			if (!FMath::IsFinite(Number))
			{
				return Default;
			}
			return static_cast<int32>(FMath::Clamp(Number, -1.0e9, 1.0e9));
		}
		return Default;
	}

	inline bool ReadBool(const TSharedPtr<FJsonObject>& Object, const TCHAR* Key, bool Default = false)
	{
		bool bValue = Default;
		if (Object.IsValid() && Object->TryGetBoolField(Key, bValue))
		{
			return bValue;
		}
		return Default;
	}
}
