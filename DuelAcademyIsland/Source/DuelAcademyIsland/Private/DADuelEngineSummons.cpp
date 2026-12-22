// Duel Academy Island - Fusion and Ritual Summons.
//
// Recipes come from Content/Data/fusions.json and rituals.json.  Both summons
// work the same way: list what can be summoned, let the summoning side pick
// (the player is asked, the AI takes its cheapest option), move the materials
// and place the monster.

#include "DADuelEngine.h"

#include "DAEffectRuntime.h"
#include "DuelAcademyIsland.h"

namespace
{
	const TCHAR* const FusionGateName = TEXT("Fusion Gate");
	const TCHAR* const ContactFusionName = TEXT("Contact Fusion");
	const TCHAR* const PowerBondName = TEXT("Power Bond");
	const TCHAR* const UFOroidFighterName = TEXT("UFOroid Fighter");
	/** The Attribute a Ritual Spell serves when it is not tied to one monster. */
	const TCHAR* RitualSpellAttribute(const FString& Name)
	{
		if (Name == TEXT("Contract with the Abyss")) return TEXT("DARK");
		return Name == TEXT("Earth Chant") ? TEXT("EARTH") : nullptr;
	}

	bool FusionUsesHand(const FString& Type)
	{
		return Type == TEXT("Polymerization") || Type == PowerBondName || Type == FusionGateName;
	}

	bool FusionUsesGraveyard(const FString& Type)
	{
		return Type == TEXT("Miracle Fusion") || Type == TEXT("Dragon's Mirror");
	}

	bool FusionBanishesMaterials(const FString& Type)
	{
		return Type != TEXT("Polymerization") && Type != PowerBondName;
	}

	/** One line of a recipe: "2 x Cyber Dragon" or "5 Dragon monsters". */
	struct FMaterialSlot
	{
		int32 CardId = 0;
		FString MonsterType;
		int32 Count = 0;

		bool Accepts(const FDuelCard& Card) const
		{
			return CardId > 0 ? Card.Data.Id == CardId : (MonsterType.IsEmpty() || Card.Data.MonsterType == MonsterType);
		}
	};

	TArray<FMaterialSlot> SlotsOf(const FFusionRecipeDef& Recipe)
	{
		TArray<FMaterialSlot> Slots;
		for (int32 MaterialId : Recipe.Materials)
		{
			FMaterialSlot* Same = Slots.FindByPredicate([MaterialId](const FMaterialSlot& Slot) { return Slot.CardId == MaterialId; });
			if (Same)
			{
				++Same->Count;
				continue;
			}
			FMaterialSlot Slot;
			Slot.CardId = MaterialId;
			Slot.Count = 1;
			Slots.Add(Slot);
		}
		if (Recipe.AnyCount > 0)
		{
			FMaterialSlot Slot;
			Slot.MonsterType = Recipe.MaterialsType;
			Slot.Count = Recipe.AnyCount;
			Slots.Add(Slot);
		}
		return Slots;
	}
}

// ---------------------------------------------------------------------------
// Fusion
// ---------------------------------------------------------------------------

bool FDuelEngine::IsFusionSpellName(const FString& Name)
{
	return Name == TEXT("Polymerization") || Name == PowerBondName || FusionUsesGraveyard(Name);
}

int32 FDuelEngine::MaterialCost(const FDuelCard& Card, EDuelOwner Side) const
{
	if (FindMonster(Card.Uid))
	{
		// A monster that can still attack this turn is worth its damage as well.
		const bool bWillAttack = Side == ActiveSide && Phase == EDuelPhase::Main1 && IsBattlePhaseAllowed()
			&& Card.bFaceUp && Card.Position == EDuelPosition::Attack;
		return FMath::Max(1, AiFieldValue(Card, Side) + (bWillAttack ? GetAtk(Card) / 20 : 0));
	}
	if (SideRef(Side).Hand.ContainsByPredicate([&Card](const FDuelCard& C) { return C.Uid == Card.Uid; }))
	{
		return FMath::Max(1, AiCardValue(Card));
	}
	return 15 + Card.Data.Atk / 200;
}

void FDuelEngine::CollectSlotCandidates(EDuelOwner Side, const FString& FusionType, int32 RecipeIndex, int32 SlotIndex,
	const TArray<int32>& Picked, TArray<int32>& OutUids, int32& OutCount) const
{
	OutUids.Reset();
	OutCount = 0;
	const FMaterialSlot Slot = SlotsOf(Database->GetFusions()[RecipeIndex])[SlotIndex];
	const FDuelSide& State = SideRef(Side);
	const bool bContact = FusionType == ContactFusionName;

	TArray<const FDuelCard*> OnField;
	TArray<const FDuelCard*> Elsewhere;
	auto Consider = [&Slot, &Picked](const FDuelCard& Card, TArray<const FDuelCard*>& Out)
	{
		if (Card.IsValid() && Card.IsMonster() && !Picked.Contains(Card.Uid) && Slot.Accepts(Card)) Out.Add(&Card);
	};
	for (const FDuelCard& Card : State.Monsters)
	{
		// The original's own puzzle 68 fuses an X-Head Cannon that The Shallow
		// Grave has just brought back face-down, so face-down monsters count.
		Consider(Card, OnField);
	}
	if (FusionUsesHand(FusionType)) for (const FDuelCard& Card : State.Hand) Consider(Card, Elsewhere);
	const bool bGraveOpen = !FusionBanishesMaterials(FusionType) || !EffectRuntime || !EffectRuntime->IsGraveBanishLocked(Side);
	if (bGraveOpen && FusionUsesGraveyard(FusionType)) for (const FDuelCard& Card : State.Graveyard) Consider(Card, Elsewhere);

	// On a full board one material has to make room for the Fusion Monster.
	bool bRoomMade = EmptyMonsterZone(Side) != INDEX_NONE;
	for (int32 Uid : Picked) bRoomMade |= FindMonster(Uid) != nullptr;

	auto Cheapest = [this, Side](const FDuelCard& A, const FDuelCard& B) { return MaterialCost(A, Side) < MaterialCost(B, Side); };
	OnField.Sort(Cheapest);
	Elsewhere.Sort(Cheapest);
	OutCount = Slot.Count;
	if (!bRoomMade && OnField.Num() > 0)
	{
		// Decide the one that makes room first; the slot is asked again for the rest.
		OutCount = 1;
		for (const FDuelCard* Card : OnField) OutUids.Add(Card->Uid);
		return;
	}
	TArray<const FDuelCard*> All = OnField;
	All.Append(Elsewhere);
	All.Sort(Cheapest);
	for (const FDuelCard* Card : All) OutUids.Add(Card->Uid);
}

bool FDuelEngine::FindFusionMaterials(EDuelOwner Side, const FString& FusionType, int32 RecipeIndex, TArray<int32>& OutUids) const
{
	OutUids.Reset();
	const TArray<FMaterialSlot> Slots = SlotsOf(Database->GetFusions()[RecipeIndex]);
	for (int32 SlotIndex = 0; SlotIndex < Slots.Num(); ++SlotIndex)
	{
		int32 Missing = Slots[SlotIndex].Count;
		while (Missing > 0)
		{
			TArray<int32> Candidates;
			int32 Count = 0;
			CollectSlotCandidates(Side, FusionType, RecipeIndex, SlotIndex, OutUids, Candidates, Count);
			Count = FMath::Min(Count, Missing);
			if (Candidates.Num() < Count) return false;
			for (int32 I = 0; I < Count; ++I) OutUids.Add(Candidates[I]);
			Missing -= Count;
		}
	}
	if (OutUids.Num() == 0) return false;
	return EmptyMonsterZone(Side) != INDEX_NONE
		|| OutUids.ContainsByPredicate([this](int32 Uid) { return FindMonster(Uid) != nullptr; });
}

TArray<FDuelEngine::FFusionOption> FDuelEngine::CollectFusionOptions(EDuelOwner Side, const FString& FusionType) const
{
	TArray<FFusionOption> Options;
	if (!Database || (FusionType == FusionGateName && EffectRuntime && !EffectRuntime->IsFusionAllowed(FusionType)))
	{
		return Options;
	}
	const TArray<FFusionRecipeDef>& Recipes = Database->GetFusions();
	for (int32 RecipeIndex = 0; RecipeIndex < Recipes.Num(); ++RecipeIndex)
	{
		const FFusionRecipeDef& Recipe = Recipes[RecipeIndex];
		if (!Recipe.FusionTypes.Contains(FusionType)) continue;
		const FDuelCard* Result = SideRef(Side).Extra.FindByPredicate([&Recipe](const FDuelCard& C) { return C.Data.Id == Recipe.Result; });
		FFusionOption Option;
		if (!Result || !FindFusionMaterials(Side, FusionType, RecipeIndex, Option.Materials)) continue;
		Option.RecipeIndex = RecipeIndex;
		Option.ResultUid = Result->Uid;
		Option.ResultId = Recipe.Result;
		int32 Atk = Result->Data.Atk;
		int32 Cost = 0;
		const bool bSumsMaterials = IsName(*Result, UFOroidFighterName);
		for (int32 Uid : Option.Materials)
		{
			if (const FDuelCard* Material = FindCard(Uid))
			{
				Cost += MaterialCost(*Material, Side);
				if (bSumsMaterials) Atk += Material->Data.Atk;
			}
		}
		if (FusionType == PowerBondName) Atk *= 2;
		Option.Score = 80 + Atk / 9 - Cost / 2;
		Options.Add(Option);
	}
	Options.Sort([](const FFusionOption& A, const FFusionOption& B) { return A.Score > B.Score; });
	return Options;
}

bool FDuelEngine::FindFusionOption(EDuelOwner Side, const FString& FusionType, int32* OutResult, TArray<int32>* OutMaterialUids) const
{
	const TArray<FFusionOption> Options = CollectFusionOptions(Side, FusionType);
	if (Options.Num() == 0)
	{
		return false;
	}
	if (OutResult) *OutResult = Options[0].ResultId;
	if (OutMaterialUids) *OutMaterialUids = Options[0].Materials;
	return true;
}

bool FDuelEngine::PerformFusion(const FString& FusionType)
{
	return PerformFusionFor(ActiveSide, FDuelCard(), FusionType);
}

bool FDuelEngine::PerformFusionFor(EDuelOwner Side, const FDuelCard& Source, const FString& FusionType)
{
	const TArray<FFusionOption> Options = CollectFusionOptions(Side, FusionType);
	if (Options.Num() == 0)
	{
		return false;
	}
	TArray<int32> ResultUids;
	for (const FFusionOption& Option : Options) ResultUids.Add(Option.ResultUid);
	const FDuelCard SourceCopy = Source;
	ChooseCardsFor(Side, Source, FString::Printf(TEXT("Choose the monster to Fusion Summon with %s."), *FusionType), ResultUids, 1,
		{ Options[0].ResultUid }, [this, Side, SourceCopy, FusionType, Options](const TArray<int32>& Picked)
		{
			const FFusionOption* Option = Picked.Num() > 0
				? Options.FindByPredicate([&Picked](const FFusionOption& O) { return O.ResultUid == Picked[0]; }) : nullptr;
			if (Option) ChooseFusionMaterials(Side, SourceCopy, FusionType, *Option, TArray<int32>());
		});
	return true;
}

void FDuelEngine::ChooseFusionMaterials(EDuelOwner Side, const FDuelCard& Source, const FString& FusionType,
	const FFusionOption& Option, const TArray<int32>& Picked)
{
	const TArray<FMaterialSlot> Slots = SlotsOf(Database->GetFusions()[Option.RecipeIndex]);
	int32 Filled = Picked.Num();
	int32 SlotIndex = 0;
	while (SlotIndex < Slots.Num() && Filled >= Slots[SlotIndex].Count)
	{
		Filled -= Slots[SlotIndex].Count;
		++SlotIndex;
	}
	if (SlotIndex >= Slots.Num())
	{
		CompleteFusion(Side, FusionType, Option.ResultUid, Picked);
		return;
	}
	TArray<int32> Candidates;
	int32 Count = 0;
	CollectSlotCandidates(Side, FusionType, Option.RecipeIndex, SlotIndex, Picked, Candidates, Count);
	Count = FMath::Min(Count, Slots[SlotIndex].Count - Filled);
	if (Candidates.Num() < Count || Count <= 0)
	{
		Log(TEXT("The Fusion Materials are no longer available."), TEXT("effect"));
		return;
	}
	const FDuelCard* Result = FindCard(Option.ResultUid);
	const FDuelCard SourceCopy = Source;
	ChooseCardsFor(Side, Source, FString::Printf(TEXT("Choose %d Fusion Material monster(s) for %s."), Count,
		Result ? *CardName(*Result) : TEXT("the Fusion Summon")), Candidates, Count, Candidates,
		[this, Side, SourceCopy, FusionType, Option, Picked](const TArray<int32>& Chosen)
		{
			if (Chosen.Num() == 0) return;
			TArray<int32> Next = Picked;
			Next.Append(Chosen);
			ChooseFusionMaterials(Side, SourceCopy, FusionType, Option, Next);
		});
}

void FDuelEngine::CompleteFusion(EDuelOwner Side, const FString& FusionType, int32 ResultUid, const TArray<int32>& MaterialUids)
{
	TArray<FString> MaterialNames;
	int32 MaterialAtk = 0;
	for (int32 Uid : MaterialUids)
	{
		const FDuelCard* Material = FindCard(Uid);
		if (!Material) continue;
		MaterialNames.Add(CardName(*Material));
		const bool bOnField = FindMonster(Uid) != nullptr;
		FDuelCard Copy;
		if (!RemoveFromZone(Copy, Uid)) continue;
		if (bOnField) CleanupEquips(Copy);
		MaterialAtk += Copy.Data.Atk;
		Copy.bFusionMaterial = true;
		if (FusionBanishesMaterials(FusionType)) MoveToBanished(Copy);
		else MoveToGrave(Copy, TEXT("fusion material"), bOnField);
	}
	const int32 Index = SideRef(Side).Extra.IndexOfByPredicate([ResultUid](const FDuelCard& C) { return C.Uid == ResultUid; });
	if (bWinnerSet || Index == INDEX_NONE)
	{
		return;
	}
	FDuelCard ResultCard = SideRef(Side).Extra[Index];
	SideRef(Side).Extra.RemoveAt(Index);
	if (IsName(ResultCard, UFOroidFighterName))
	{
		// Its original stats are whatever went into it, until it leaves the field.
		ResultCard.Data.Atk = MaterialAtk;
		ResultCard.Data.Def = MaterialAtk;
		ResultCard.bAlteredData = true;
	}
	const FString Materials = FString::Join(MaterialNames, TEXT(", "));
	EmitVisual(EDuelVisualEventType::Fusion, Side, &ResultCard, 0, Materials);
	Log(FString::Printf(TEXT("%s %s using %s."), *SideDoes(Side, TEXT("Fusion Summon")), *CardName(ResultCard), *Materials), TEXT("summon"));
	if (FusionType == PowerBondName)
	{
		ResultCard.AtkBonus = ResultCard.Data.Atk;
		SideRef(Side).EndPhaseDamage += ResultCard.Data.Atk;
		Log(FString::Printf(TEXT("Power Bond doubles the ATK of %s."), *CardName(ResultCard)), TEXT("effect"));
	}
	PlaceFromSpecialProcedure(Side, ResultCard, false);
}

void FDuelEngine::PlaceFromSpecialProcedure(EDuelOwner Side, const FDuelCard& Card, bool bRitual)
{
	const int32 Uid = Card.Uid;
	if (!PlaceMonster(Side, Card, true, EDuelPosition::Attack))
	{
		MoveToGrave(Card, TEXT("no monster zone"), false);
		return;
	}
	ChooseSummonPosition(Side, Uid, [this, Side, Uid, bRitual](FDuelCard&) { FinishSpecialProcedure(Side, Uid, bRitual); });
}

void FDuelEngine::ChooseSummonPosition(EDuelOwner Side, int32 Uid, TFunction<void(FDuelCard&)> OnChosen)
{
	FDuelCard* Placed = FindMonster(Uid);
	if (!Placed) return;
	const EDuelPosition Suggested = PreferredSummonPosition(*Placed, Side);
	Placed->Position = Suggested;
	Placed->bSpecialSummoned = true;
	RequestOption(Side, *Placed, FString::Printf(TEXT("Special Summon %s in which position?"), *CardName(*Placed)),
		{ TEXT("Attack Position"), TEXT("Defense Position") }, Suggested == EDuelPosition::Attack ? 0 : 1,
		[this, Uid, OnChosen](int32 Index)
		{
			FDuelCard* Chosen = FindMonster(Uid);
			if (!Chosen || bWinnerSet) return;
			Chosen->Position = Index == 0 ? EDuelPosition::Attack : EDuelPosition::Defense;
			if (EffectRuntime) EffectRuntime->RecomputeContinuous();
			OnChosen(*Chosen);
		});
}

void FDuelEngine::FinishSpecialProcedure(EDuelOwner Side, int32 Uid, bool bRitual)
{
	FDuelCard* Placed = FindMonster(Uid);
	Placed->bSpecialSummoned = true;
	if (Side == EDuelOwner::Player)
	{
		++(bRitual ? ResultStats.RitualSummons : ResultStats.FusionSummons);
	}
	OnSummon(*Placed, true);
	FDuelCard* Live = bWinnerSet ? nullptr : FindMonster(Uid);
	if (!Live)
	{
		return;
	}
	TriggerSummonTraps(*Live, false);
	// A summon Trap may have removed it again.
	Live = bWinnerSet ? nullptr : FindMonster(Uid);
	if (Live && EffectRuntime)
	{
		if (bRitual) EffectRuntime->OnRitualSummon(*Live);
		else EffectRuntime->OnFusionSummon(*Live);
	}
}

bool FDuelEngine::CanUseFusionGate(const FDuelCard& Card, EDuelOwner Side) const
{
	return Card.bFaceUp && Card.Data.Name == FusionGateName && SideRef(Card.Controller).Field.Uid == Card.Uid
		&& FindFusionOption(Side, FusionGateName, nullptr, nullptr);
}

bool FDuelEngine::UseFusionGateFor(EDuelOwner Side, int32 Uid, FString& OutError)
{
	const FDuelCard* Gate = FindSpellTrap(Uid);
	if (!Gate || !CanUseFusionGate(*Gate, Side))
	{
		OutError = TEXT("You do not have the Fusion Materials for a monster in your Fusion Deck.");
		return false;
	}
	const FDuelCard Copy = *Gate;
	return PerformFusionFor(Side, Copy, FusionGateName);
}

bool FDuelEngine::ActivateFieldEffect(int32 Uid, FString& OutError)
{
	if (!CanPlayerAct() || !IsMainPhase())
	{
		OutError = TEXT("You can only do that during your Main Phase.");
		return false;
	}
	const FDuelCard* Card = FindSpellTrap(Uid);
	return Card && CanUseFusionGate(*Card, EDuelOwner::Player)
		? UseFusionGateFor(EDuelOwner::Player, Uid, OutError) : ActivateMonsterEffect(Uid, OutError);
}

bool FDuelEngine::CanContactFuseWith(const FDuelCard& Card, EDuelOwner Side) const
{
	if (!Database || !Card.bFaceUp || Card.Controller != Side) return false;
	const TArray<FFusionRecipeDef>& Recipes = Database->GetFusions();
	return CollectFusionOptions(Side, ContactFusionName).ContainsByPredicate([&Recipes, &Card](const FFusionOption& Option)
	{
		return Recipes[Option.RecipeIndex].Materials.Contains(Card.Data.Id);
	});
}

bool FDuelEngine::ContactFusion(int32 MaterialUid, FString& OutError)
{
	const FDuelCard* Material = FindMonster(MaterialUid);
	if (!CanPlayerAct() || !IsMainPhase() || !Material || !CanContactFuseWith(*Material, EDuelOwner::Player))
	{
		OutError = TEXT("The monsters for this Fusion Summon are not on your field.");
		return false;
	}
	const FDuelCard Copy = *Material;
	return PerformFusionFor(EDuelOwner::Player, Copy, ContactFusionName);
}

// ---------------------------------------------------------------------------
// Ritual
// ---------------------------------------------------------------------------

bool FDuelEngine::IsRitualSpell(const FDuelCard& Card) const
{
	if (!Card.IsSpell() || !Database) return false;
	return RitualSpellAttribute(Card.Data.Name) != nullptr
		|| Database->GetRituals().ContainsByPredicate([&Card](const FRitualRecipeDef& R) { return R.RitualSpell == Card.Data.Id; });
}

bool FDuelEngine::PlanRitualTributes(EDuelOwner Side, const FRitualOption& Option, const TArray<int32>& Picked, TArray<int32>& OutUids) const
{
	OutUids.Reset();
	const FDuelSide& State = SideRef(Side);
	bool bRoomMade = EmptyMonsterZone(Side) != INDEX_NONE;
	int32 Missing = Option.Levels;
	for (int32 Uid : Picked)
	{
		const FDuelCard* Card = FindCard(Uid);
		if (!Card) return false;
		Missing -= GetEffectiveLevel(*Card);
		bRoomMade |= FindMonster(Uid) != nullptr;
	}
	if (Option.bExact && Missing < 0) return false;
	Missing = FMath::Max(0, Missing);

	struct FPlan
	{
		int32 Cost = -1;
		TArray<int32> Uids;
	};
	// Cheapest set of Tributes per Level total, without [0] and with [1] a field monster.
	TArray<FPlan> Plans;
	Plans.SetNum((Missing + 1) * 2);
	Plans[bRoomMade ? 1 : 0].Cost = 0;
	auto Offer = [this, Side, Missing, &Option, &Picked, &Plans](const FDuelCard& Card, bool bOnField)
	{
		if (!Card.IsValid() || !Card.IsMonster() || Card.Uid == Option.MonsterUid || Picked.Contains(Card.Uid)) return;
		const int32 Level = GetEffectiveLevel(Card);
		if (Level <= 0) return;
		const int32 Cost = MaterialCost(Card, Side);
		const TArray<FPlan> Before = Plans;
		for (int32 State = 0; State < Before.Num(); ++State)
		{
			if (Before[State].Cost < 0) continue;
			int32 Total = State / 2 + Level;
			if (Total > Missing)
			{
				if (Option.bExact) continue;
				Total = Missing;
			}
			FPlan& Target = Plans[Total * 2 + ((State % 2) != 0 || bOnField ? 1 : 0)];
			if (Target.Cost < 0 || Before[State].Cost + Cost < Target.Cost)
			{
				Target.Cost = Before[State].Cost + Cost;
				Target.Uids = Before[State].Uids;
				Target.Uids.Add(Card.Uid);
			}
		}
	};
	for (const FDuelCard& Card : State.Hand) Offer(Card, false);
	for (const FDuelCard& Card : State.Monsters) Offer(Card, true);
	if (Plans[Missing * 2 + 1].Cost < 0) return false;
	OutUids = Plans[Missing * 2 + 1].Uids;
	return true;
}

TArray<FDuelEngine::FRitualOption> FDuelEngine::CollectRitualOptions(EDuelOwner Side, const FDuelCard& Spell) const
{
	TArray<FRitualOption> Options;
	if (!Database || IsTributeLocked()) return Options;
	const TCHAR* const AnyOfAttribute = RitualSpellAttribute(Spell.Data.Name);
	for (const FDuelCard& Card : SideRef(Side).Hand)
	{
		if (!Card.IsRitual()) continue;
		FRitualOption Option;
		Option.MonsterUid = Card.Uid;
		if (AnyOfAttribute)
		{
			if (!Card.HasAttribute(AnyOfAttribute)) continue;
			Option.Levels = Card.Data.Level;
			Option.bExact = true;
		}
		else
		{
			const FRitualRecipeDef* Recipe = Database->GetRituals().FindByPredicate([&Card, &Spell](const FRitualRecipeDef& R)
			{
				return R.Monster == Card.Data.Id && R.RitualSpell == Spell.Data.Id;
			});
			if (!Recipe) continue;
			Option.Levels = Recipe->LevelRequirement;
		}
		TArray<int32> Tributes;
		if (!PlanRitualTributes(Side, Option, TArray<int32>(), Tributes)) continue;
		// Two copies of the same monster are one option.
		if (Options.ContainsByPredicate([this, &Card](const FRitualOption& O)
			{
				const FDuelCard* Listed = FindCard(O.MonsterUid);
				return Listed && Listed->Data.Id == Card.Data.Id;
			})) continue;
		int32 Cost = 0;
		for (int32 Uid : Tributes)
		{
			if (const FDuelCard* Tribute = FindCard(Uid)) Cost += MaterialCost(*Tribute, Side);
		}
		Option.Score = 80 + Card.Data.Atk / 9 - Cost / 2;
		Options.Add(Option);
	}
	Options.Sort([](const FRitualOption& A, const FRitualOption& B) { return A.Score > B.Score; });
	return Options;
}

bool FDuelEngine::PerformRitualFor(EDuelOwner Side, const FDuelCard& Spell)
{
	const TArray<FRitualOption> Options = CollectRitualOptions(Side, Spell);
	if (Options.Num() == 0)
	{
		return false;
	}
	TArray<int32> MonsterUids;
	for (const FRitualOption& Option : Options) MonsterUids.Add(Option.MonsterUid);
	const FDuelCard SpellCopy = Spell;
	ChooseCardsFor(Side, Spell, FString::Printf(TEXT("Choose the monster to Ritual Summon with %s."), *CardName(Spell)), MonsterUids, 1,
		{ Options[0].MonsterUid }, [this, Side, SpellCopy, Options](const TArray<int32>& Picked)
		{
			const FRitualOption* Option = Picked.Num() > 0
				? Options.FindByPredicate([&Picked](const FRitualOption& O) { return O.MonsterUid == Picked[0]; }) : nullptr;
			if (Option) ChooseRitualTributes(Side, SpellCopy, *Option, TArray<int32>());
		});
	return true;
}

void FDuelEngine::ChooseRitualTributes(EDuelOwner Side, const FDuelCard& Spell, const FRitualOption& Option, const TArray<int32>& Picked)
{
	int32 Total = 0;
	for (int32 Uid : Picked)
	{
		if (const FDuelCard* Card = FindCard(Uid)) Total += GetEffectiveLevel(*Card);
	}
	TArray<int32> Plan;
	const FDuelCard* Monster = FindCard(Option.MonsterUid);
	if (!Monster || !PlanRitualTributes(Side, Option, Picked, Plan))
	{
		Log(TEXT("The Tributes for the Ritual Summon are no longer available."), TEXT("effect"));
		return;
	}
	if (Plan.Num() == 0)
	{
		CompleteRitual(Side, Option.MonsterUid, Picked);
		return;
	}
	// Offer every monster that still leads to a legal set of Tributes.
	TArray<int32> Candidates;
	int32 Available = 0;
	int32 Smallest = TNumericLimits<int32>::Max();
	auto Consider = [this, Side, &Option, &Picked, &Candidates, &Available, &Smallest](const FDuelCard& Card)
	{
		if (!Card.IsValid() || !Card.IsMonster() || Card.Uid == Option.MonsterUid || Picked.Contains(Card.Uid)
			|| GetEffectiveLevel(Card) <= 0) return;
		TArray<int32> With = Picked;
		With.Add(Card.Uid);
		TArray<int32> Rest;
		if (!PlanRitualTributes(Side, Option, With, Rest)) return;
		Candidates.Add(Card.Uid);
		Available += GetEffectiveLevel(Card);
		Smallest = FMath::Min(Smallest, GetEffectiveLevel(Card));
	};
	for (const FDuelCard& Card : SideRef(Side).Hand) Consider(Card);
	for (const FDuelCard& Card : SideRef(Side).Monsters) Consider(Card);
	if (Total + Available - Smallest < Option.Levels)
	{
		// Every one of them is needed, so there is nothing to ask.
		TArray<int32> All = Picked;
		All.Append(Candidates);
		CompleteRitual(Side, Option.MonsterUid, All);
		return;
	}
	const FDuelCard SpellCopy = Spell;
	ChooseCardsFor(Side, Spell, FString::Printf(TEXT("Choose a monster to Tribute for %s (Levels %d/%d)."),
		*CardName(*Monster), Total, Option.Levels), Candidates, 1, Plan,
		[this, Side, SpellCopy, Option, Picked](const TArray<int32>& Chosen)
		{
			if (Chosen.Num() == 0) return;
			TArray<int32> Next = Picked;
			Next.Append(Chosen);
			ChooseRitualTributes(Side, SpellCopy, Option, Next);
		});
}

void FDuelEngine::CompleteRitual(EDuelOwner Side, int32 MonsterUid, const TArray<int32>& TributeUids)
{
	int32 TotalLevel = 0;
	for (int32 Uid : TributeUids)
	{
		const FDuelCard* Tribute = FindCard(Uid);
		if (!Tribute) continue;
		TotalLevel += GetEffectiveLevel(*Tribute);
		const bool bOnField = FindMonster(Uid) != nullptr;
		FDuelCard Copy;
		if (!RemoveFromZone(Copy, Uid)) continue;
		if (bOnField) CleanupEquips(Copy);
		Log(FString::Printf(TEXT("%s is tributed for the Ritual Summon."), *CardName(Copy)), TEXT("summon"));
		MoveToGrave(Copy, TEXT("ritual tribute"), bOnField);
		if (bWinnerSet)
		{
			return;
		}
	}
	FDuelCard Monster;
	if (!RemoveFromZone(Monster, MonsterUid))
	{
		return;
	}
	EmitVisual(EDuelVisualEventType::Ritual, Side, &Monster, TotalLevel, CardName(Monster).ToUpper());
	Log(FString::Printf(TEXT("%s %s."), *SideDoes(Side, TEXT("Ritual Summon")), *CardName(Monster)), TEXT("summon"));
	PlaceFromSpecialProcedure(Side, Monster, true);
}
