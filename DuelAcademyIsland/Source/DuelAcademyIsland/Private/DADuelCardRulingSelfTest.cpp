// Duel Academy Island - the fine print of card texts.
//
// How many cards an effect takes and who picks them, in which position a monster arrives, how long a
// bonus lasts, what a protection does not cover.  Run with the other duel system checks.

#include "DADuelTestBoard.h"
#include "DuelAcademyIsland.h"

namespace DADuelSystemsSelfTest
{
	namespace
	{
		/** The numbers the open question allows, as Min * 100 + Max; -1 without a question. */
		int32 Range(const FBoard& B)
		{
			const FDuelChoiceRequest* R = B.Duel.GetPendingChoice();
			return R ? R->MinSelections * 100 + R->MaxSelections : -1;
		}

		bool InPosition(const FBoard& B, const FDuelSide& Side, const TCHAR* Name, EDuelPosition Position)
		{
			const FDuelCard* C = B.Duel.FindMonster(B.Find(Side.Monsters, Name));
			return C && C->Position == Position;
		}

		/** Answers "in which position?"; false when something else is asked. */
		bool Position(FBoard& B, bool bDefense)
		{
			const FDuelChoiceRequest* R = B.Duel.GetPendingChoice();
			if (!R || R->Options.Num() != 2 || !R->Prompt.Contains(TEXT("in which position"))) return false;
			return B.Choose(R->Options[bDefense ? 1 : 0].Id);
		}

		void TestAmounts(UCardDatabaseSubsystem* Db, FCheck Check)
		{
			{
				FCase B(Db);
				B.Mine({ TEXT("Bazoo the Soul-Eater") }).Grave({ TEXT("Gemini Elf"), TEXT("Silver Fang"), TEXT("Battle Ox") }).Go();
				B.Use(TEXT("Bazoo the Soul-Eater"));
				const bool bAsked = Range(B) == 103;
				B.Pick({ B.Find(B.Me().Graveyard, TEXT("Silver Fang")) });
				B.Settle();
				Check(bAsked && B.Me().Banished.Num() == 1 && B.Atk(B.Me(), TEXT("Bazoo the Soul-Eater")) == 1900, TEXT("Bazoo removes as many monsters as the player wants"));
			}
			{
				FCase B(Db);
				B.Hand({ TEXT("Megarock Dragon") }).Grave({ TEXT("Giant Soldier of Stone"), TEXT("Giant Soldier of Stone"), TEXT("Giant Soldier of Stone") }).Go();
				FString E;
				B.Duel.SpecialSummon(B.Find(B.Me().Hand, TEXT("Megarock Dragon")), E);
				const bool bAsked = Range(B) == 103;
				B.Pick({ B.Find(B.Me().Graveyard, TEXT("Giant Soldier of Stone")), B.Find(B.Me().Graveyard, TEXT("Giant Soldier of Stone"), 1) });
				B.Settle();
				Check(bAsked && B.Is(TEXT("Megarock Dragon"), 1400, 1400), TEXT("Megarock Dragon is as strong as the number of Rocks the player gives up"));
			}
			{
				FCase B(Db);
				B.Hand({ TEXT("Emergency Provisions") }).MineSet({ TEXT("Mirror Force"), TEXT("Gravity Bind") }).Go();
				FString E;
				B.Duel.ActivateSpell(B.Find(B.Me().Hand, TEXT("Emergency Provisions")), E);
				const bool bAsked = Range(B) == 102;
				B.Pick({ B.Find(B.Me().Spells, TEXT("Gravity Bind")) });
				B.Settle();
				Check(bAsked && B.Me().LP == 9000 && B.Has(B.Me().Spells, TEXT("Mirror Force")), TEXT("Emergency Provisions leaves the cards the player keeps"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Kycoo the Ghost Destroyer") }).TheirGrave({ TEXT("Gemini Elf"), TEXT("Silver Fang") }).Go();
				FString E;
				B.Duel.EnterBattlePhase();
				B.Duel.Attack(B.My(TEXT("Kycoo the Ghost Destroyer")), 0, E);
				for (int32 I = 0; I < 4 && B.Duel.HasPendingChoice() && Range(B) != 102; ++I) B.Duel.AutoAnswerPendingChoice();
				const bool bAsked = Range(B) == 102;
				B.Pick({ B.Find(B.Foe().Graveyard, TEXT("Gemini Elf")) });
				B.Settle();
				Check(bAsked && B.Has(B.Foe().Banished, TEXT("Gemini Elf")) && B.Has(B.Foe().Graveyard, TEXT("Silver Fang")), TEXT("Kycoo may remove a single monster"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Giant Germ") }).Theirs({ TEXT("Blue-Eyes White Dragon") }).Deck({ TEXT("Giant Germ"), TEXT("Giant Germ") }).Go();
				FString E;
				B.Duel.EnterBattlePhase();
				B.Duel.Attack(B.My(TEXT("Giant Germ")), B.Their(TEXT("Blue-Eyes White Dragon")), E);
				int32 Seen = -1;
				for (int32 I = 0; I < 8 && B.Duel.HasPendingChoice(); ++I)
				{
					const int32 Copy = B.Find(B.Me().Deck, TEXT("Giant Germ"));
					if (Copy && B.Offers(Copy)) { Seen = Range(B); B.Pick({ Copy }); }
					else B.Duel.AutoAnswerPendingChoice();
				}
				Check(Seen == 2 && B.MyCount() == 1 && B.Foe().LP == 7500 && B.Has(B.Me().Deck, TEXT("Giant Germ")), TEXT("Giant Germ brings as many copies as the player wants"));
			}
		}

		void TestPositions(UCardDatabaseSubsystem* Db, FCheck Check)
		{
			{
				FCase B(Db);
				B.Hand({ TEXT("Kaibaman"), TEXT("Blue-Eyes White Dragon") }).Go();
				B.Normal(TEXT("Kaibaman"));
				B.Use(TEXT("Kaibaman"));
				for (int32 I = 0; I < 3 && B.Duel.HasPendingChoice() && !Position(B, true); ++I) B.Duel.AutoAnswerPendingChoice();
				B.Settle();
				Check(InPosition(B, B.Me(), TEXT("Blue-Eyes White Dragon"), EDuelPosition::Defense), TEXT("Kaibaman lets the player choose the battle position"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Valkyrion the Magna Warrior") }).Grave({ TEXT("Alpha The Magnet Warrior"), TEXT("Beta The Magnet Warrior"), TEXT("Gamma The Magnet Warrior") }).Go();
				B.Use(TEXT("Valkyrion the Magna Warrior"));
				int32 Asked = 0;
				for (int32 I = 0; I < 6 && B.Duel.HasPendingChoice(); ++I)
				{
					if (Position(B, Asked != 1)) ++Asked;
					else B.Duel.AutoAnswerPendingChoice();
				}
				Check(Asked == 3 && B.MyCount() == 3 && InPosition(B, B.Me(), TEXT("Alpha The Magnet Warrior"), EDuelPosition::Defense)
					&& InPosition(B, B.Me(), TEXT("Beta The Magnet Warrior"), EDuelPosition::Attack), TEXT("Valkyrion asks for the position of each Magnet Warrior"));
			}
			{
				FCase B(Db);
				B.Hand({ TEXT("Don Turtle"), TEXT("Don Turtle"), TEXT("Don Turtle") }).Go();
				FString E;
				B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Don Turtle")), {}, false, E);
				int32 Asked = 0;
				for (int32 I = 0; I < 8 && B.Duel.HasPendingChoice(); ++I)
				{
					if (B.Offers(B.Find(B.Me().Hand, TEXT("Don Turtle")))) B.Pick({ B.Find(B.Me().Hand, TEXT("Don Turtle")), B.Find(B.Me().Hand, TEXT("Don Turtle"), 1) });
					else if (Position(B, Asked == 0)) ++Asked;
					else B.Duel.AutoAnswerPendingChoice();
				}
				int32 Defenders = 0;
				for (const FDuelCard& C : B.Me().Monsters) if (C.IsValid() && C.Position == EDuelPosition::Defense) ++Defenders;
				Check(Asked == 2 && B.MyCount() == 3 && Defenders == 1, TEXT("two monsters at once each get their own position"));
			}
			{
				FCase B(Db);
				B.MineDown({ TEXT("Cobra Jar") }).Theirs({ TEXT("Summoned Skull") }).Go();
				B.Flip(TEXT("Cobra Jar"));
				for (int32 I = 0; I < 3 && B.Duel.HasPendingChoice() && !Position(B, false); ++I) B.Duel.AutoAnswerPendingChoice();
				B.Settle();
				const bool bAttack = InPosition(B, B.Me(), TEXT("Poisonous Snake Token"), EDuelPosition::Attack);
				B.Hit(TEXT("Poisonous Snake Token"), TEXT("Summoned Skull"));
				Check(bAttack && B.Me().LP == 6700 && B.Foe().LP == 7500, TEXT("Cobra Jar's Token can attack, and its destruction by battle costs the opponent 500"));
			}
			for (const TCHAR* Goblins : { TEXT("Goblin Attack Force"), TEXT("Giant Orc"), TEXT("Goblin Elite Attack Force"), TEXT("Indomitable Fighter Lei Lei") })
			{
				FCase B(Db);
				B.Setup.OpponentDeck.Init(B.Card(TEXT("Polymerization")), 8);
				B.Mine({ Goblins }).Go();
				B.Duel.EnterBattlePhase();
				B.PassTurn();
				const bool bStood = InPosition(B, B.Me(), Goblins, EDuelPosition::Attack);
				B.Hit(Goblins);
				B.Duel.EndBattlePhase();
				const bool bRests = InPosition(B, B.Me(), Goblins, EDuelPosition::Defense);
				B.PassTurn();
				FString E;
				const bool bNextTurn = B.Duel.ChangePosition(B.My(Goblins), E);
				B.PassTurn();
				const bool bLater = B.Duel.ChangePosition(B.My(Goblins), E);
				Check(bStood && bRests && !bNextTurn && bLater, FString(Goblins) + TEXT(" rests only after an attack, and through its player's next turn"));
			}
		}

		void TestBattle(UCardDatabaseSubsystem* Db, FCheck Check)
		{
			for (const TCHAR* Toon : { TEXT("Manga Ryu-Ran"), TEXT("Toon Mermaid"), TEXT("Toon Summoned Skull"), TEXT("Blue-Eyes Toon Dragon"), TEXT("Toon Dark Magician Girl") })
			{
				FCase B(Db);
				B.Put(EDuelOwner::Player, TEXT("Toon World"), EDuelZone::SpellTrap);
				B.Mine({ Toon }).Theirs({ TEXT("Silver Fang"), TEXT("Toon Gemini Elf") }).Go();
				FString E;
				B.Duel.EnterBattlePhase();
				const int32 Fang = B.Their(TEXT("Silver Fang"));
				const bool bOffered = B.Duel.GetAttackTargets(B.My(Toon)).ContainsByPredicate([Fang](const FDuelAttackTarget& T) { return T.Uid == Fang; });
				const bool bOther = B.Duel.Attack(B.My(Toon), Fang, E);
				Check(Fang && B.Their(TEXT("Toon Gemini Elf")) && !bOther && !bOffered && B.Duel.Attack(B.My(Toon), B.Their(TEXT("Toon Gemini Elf")), E), FString(Toon) + TEXT(" has to attack a Toon Monster"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Relinquished") }).Theirs({ TEXT("Gemini Elf"), TEXT("Blue-Eyes White Dragon") }).Go();
				B.Use(TEXT("Relinquished"));
				B.Pick({ B.Their(TEXT("Gemini Elf")) });
				B.Settle();
				B.PassTurn();
				Check(B.Me().LP == 6900 && B.Foe().LP == 6900 && B.My(TEXT("Relinquished")), TEXT("Relinquished shares the battle damage from its attacker"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Airknight Parshath") }).Theirs({ TEXT("Blue-Eyes White Dragon") }).Go();
				const int32 Before = B.Me().Hand.Num();
				B.Hit(TEXT("Airknight Parshath"), TEXT("Blue-Eyes White Dragon"));
				Check(B.Me().LP == 6900 && B.Me().Hand.Num() == Before, TEXT("Airknight Parshath draws only for damage to the opponent"));
			}
			{
				FCase B(Db);
				B.Put(EDuelOwner::Player, TEXT("Banner of Courage"), EDuelZone::SpellTrap);
				B.Mine({ TEXT("Gemini Elf") }).Hand({ TEXT("Mystical Space Typhoon") }).Go();
				const int32 Main = B.Atk(B.Me(), TEXT("Gemini Elf"));
				B.Duel.EnterBattlePhase();
				const int32 Battle = B.Atk(B.Me(), TEXT("Gemini Elf"));
				B.CastAt(TEXT("Mystical Space Typhoon"), { B.Find(B.Me().Spells, TEXT("Banner of Courage")) });
				Check(Main == 1900 && Battle == 2100 && B.Atk(B.Me(), TEXT("Gemini Elf")) == 1900, TEXT("Banner of Courage works in the Battle Phase and only while it is there"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Insect Queen"), TEXT("Kuriboh") }).Theirs({ TEXT("Silver Fang") }).Go();
				B.Hit(TEXT("Insect Queen"), TEXT("Silver Fang"));
				const bool bEarly = B.My(TEXT("Insect Monster Token")) != 0;
				B.Duel.EndTurn();
				B.Settle();
				Check(!bEarly && InPosition(B, B.Me(), TEXT("Insect Monster Token"), EDuelPosition::Attack), TEXT("Insect Queen lays her Token at the end of the turn"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Magical Scientist") }).Extra({ TEXT("Flame Swordsman") }).Go();
				B.Use(TEXT("Magical Scientist"));
				B.Settle();
				B.Hit(TEXT("Flame Swordsman"));
				Check(B.My(TEXT("Flame Swordsman")) && B.Foe().LP == 8000 && B.Me().LP == 7000, TEXT("Magical Scientist's Fusion Monster cannot attack directly"));
			}
		}

		void TestScope(UCardDatabaseSubsystem* Db, FCheck Check)
		{
			{
				FCase B(Db);
				B.Theirs({ TEXT("Kycoo the Ghost Destroyer") }).Mine({ TEXT("Bazoo the Soul-Eater") }).Hand({ TEXT("Inferno"), TEXT("Soul Release"), TEXT("Soul of Purity and Light") })
					.Grave({ TEXT("Fireyarou"), TEXT("Mystical Elf"), TEXT("Mystical Elf") }).TheirGrave({ TEXT("Gemini Elf") }).Go();
				const bool bAny = B.Special(TEXT("Inferno")) || B.Special(TEXT("Soul of Purity and Light")) || B.Use(TEXT("Bazoo the Soul-Eater"));
				B.Settle();
				B.Cast(TEXT("Soul Release"));
				Check(!bAny && B.Me().Banished.Num() == 0 && B.Foe().Banished.Num() == 0, TEXT("Kycoo keeps the opponent from removing cards in a Graveyard from play"));
			}
			{
				const FNames Pieces = { TEXT("Exodia the Forbidden One"), TEXT("Right Arm of the Forbidden One"), TEXT("Left Arm of the Forbidden One"), TEXT("Right Leg of the Forbidden One"), TEXT("Left Leg of the Forbidden One") };
				FCase B(Db);
				B.Theirs({ TEXT("Exodia Necross") }).Hand({ TEXT("Dark Hole"), TEXT("Offerings to the Doomed"), TEXT("Silver Fang") }).MineDown({ TEXT("Man-Eater Bug") }).TheirGrave(Pieces).Go();
				B.Cast(TEXT("Offerings to the Doomed"));
				const bool bSpell = B.Their(TEXT("Exodia Necross")) != 0;
				B.Flip(TEXT("Man-Eater Bug"));
				B.Settle();
				Check(bSpell && !B.Their(TEXT("Exodia Necross")), TEXT("Exodia Necross withstands Spells but not the effect of a monster"));
			}
			{
				FCase B(Db);
				B.Put(EDuelOwner::Player, TEXT("Precious Cards from Beyond"), EDuelZone::SpellTrap);
				B.Mine({ TEXT("Gemini Elf"), TEXT("Silver Fang") }).Hand({ TEXT("Blue-Eyes White Dragon") }).Go();
				FString E;
				B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Blue-Eyes White Dragon")), { B.My(TEXT("Gemini Elf")), B.My(TEXT("Silver Fang")) }, true, E);
				B.Settle();
				Check(B.MyCount() == 1 && B.Me().Hand.Num() == 2, TEXT("Precious Cards from Beyond also rewards a Set with two Tributes"));
			}
			{
				FCase B(Db);
				B.Put(EDuelOwner::Player, TEXT("Magical Thorn"), EDuelZone::SpellTrap);
				B.Mine({ TEXT("Gemini Elf") }).TheirHand({ TEXT("Mystical Elf"), TEXT("Mystical Elf"), TEXT("Mystical Elf"), TEXT("Mystical Elf"), TEXT("Mystical Elf"), TEXT("Mystical Elf"), TEXT("Mystical Elf"), TEXT("Mystical Elf") })
					.Hand({ TEXT("Delinquent Duo") }).Go();
				B.Cast(TEXT("Delinquent Duo"));
				const int32 AfterEffect = B.Foe().LP;
				B.PassTurn();
				Check(AfterEffect == 7000 && B.Foe().LP == 7000 && B.Foe().Hand.Num() <= 6, TEXT("Magical Thorn counts effects, not the hand limit"));
			}
			{
				FCase B(Db);
				B.TheirsDown({ TEXT("Mystical Elf") }).Hand({ TEXT("Shield Crash") }).Go();
				B.Cast(TEXT("Shield Crash"));
				FCase N(Db);
				N.MineDown({ TEXT("White Ninja") }).TheirsDown({ TEXT("Mystical Elf") }).Go();
				N.Flip(TEXT("White Ninja"));
				N.Pick({ N.Their(TEXT("Mystical Elf")) });
				N.Settle();
				Check(B.TheirCount() == 0 && N.TheirCount() == 0, TEXT("Shield Crash and White Ninja reach face-down defenders"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Patroid") }).TheirsDown({ TEXT("Mystical Elf") }).Go();
				Check(B.Use(TEXT("Patroid")), TEXT("Patroid can look at a Set monster"));
			}
			{
				FCase B(Db);
				B.Hand({ TEXT("Fusion Recovery") }).Grave({ TEXT("Polymerization"), TEXT("Gemini Elf") }).Go();
				Check(!B.Cast(TEXT("Fusion Recovery")), TEXT("Fusion Recovery needs a monster that was a Fusion Material"));
				FCase F(Db);
				F.Hand({ TEXT("Polymerization"), TEXT("Elemental Hero Avian"), TEXT("Elemental Hero Burstinatrix"), TEXT("Fusion Recovery") }).Grave({ TEXT("Gemini Elf") }).Extra({ TEXT("Elemental Hero Flame Wingman") }).Go();
				F.Cast(TEXT("Polymerization"));
				F.Cast(TEXT("Fusion Recovery"));
				Check(F.Me().Hand.Num() == 2 && F.Has(F.Me().Hand, TEXT("Polymerization")) && !F.Has(F.Me().Hand, TEXT("Gemini Elf")), TEXT("Fusion Recovery returns a real Fusion Material"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Gearfried the Iron Knight") }).Hand({ TEXT("Release Restraint") }).Grave({ TEXT("Gearfried the Swordmaster") }).Go();
				Check(!B.Cast(TEXT("Release Restraint")) && B.My(TEXT("Gearfried the Iron Knight")), TEXT("Release Restraint does not search the Graveyard"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Throwstone Unit"), TEXT("Battle Warrior") }).Theirs({ TEXT("Harpie Lady") }).Hand({ TEXT("Axe of Despair") }).Go();
				const bool bWeak = B.Use(TEXT("Throwstone Unit"));
				B.Settle();
				B.CastAt(TEXT("Axe of Despair"), { B.My(TEXT("Throwstone Unit")) });
				const bool bStrong = B.Use(TEXT("Throwstone Unit"));
				for (int32 I = 0; I < 4 && B.Duel.HasPendingChoice(); ++I)
				{
					if (B.Offers(B.Their(TEXT("Harpie Lady")))) B.Pick({ B.Their(TEXT("Harpie Lady")) });
					else if (B.Offers(B.My(TEXT("Battle Warrior")))) B.Pick({ B.My(TEXT("Battle Warrior")) });
					else B.Duel.AutoAnswerPendingChoice();
				}
				Check(!bWeak && bStrong && B.TheirCount() == 0, TEXT("Throwstone Unit measures with its current ATK"));
			}
			{
				FCase B(Db);
				B.Theirs({ TEXT("Gemini Elf") }).Hand({ TEXT("Axe of Despair"), TEXT("Horn of the Unicorn") }).Go();
				B.CastAt(TEXT("Axe of Despair"), { B.Their(TEXT("Gemini Elf")) });
				Check(B.Atk(B.Foe(), TEXT("Gemini Elf")) == 2900, TEXT("an Equip Spell works on whichever side its bearer stands"));
			}
			{
				FCase B(Db);
				B.Hand({ TEXT("Dark Magician of Chaos") }).Mine({ TEXT("Gemini Elf"), TEXT("Silver Fang") }).Grave({ TEXT("Dark Hole") }).Go();
				B.Normal(TEXT("Dark Magician of Chaos"), { TEXT("Gemini Elf"), TEXT("Silver Fang") });
				const bool bSpell = B.Has(B.Me().Hand, TEXT("Dark Hole"));
				FCase C(Db);
				FString E;
				C.Mine({ TEXT("Dark Magician of Chaos") }).Theirs({ TEXT("Battle Ox") }).MineSet({ TEXT("Compulsory Evacuation Device") }).Go();
				C.Duel.ActivateSetTrap(C.Find(C.Me().Spells, TEXT("Compulsory Evacuation Device")), E);
				C.Pick({ C.My(TEXT("Dark Magician of Chaos")) });
				C.Settle();
				Check(bSpell && C.Has(C.Me().Banished, TEXT("Dark Magician of Chaos")) && C.Me().Hand.Num() == 0, TEXT("Dark Magician of Chaos is removed from play even when it is returned to the hand"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Maji-Gire Panda"), TEXT("Silver Fang") }).Theirs({ TEXT("Blue-Eyes White Dragon"), TEXT("Gemini Elf") }).Go();
				B.Hit(TEXT("Silver Fang"), TEXT("Blue-Eyes White Dragon"));
				Check(B.Atk(B.Me(), TEXT("Maji-Gire Panda")) == 1500, TEXT("Maji-Gire Panda grows when another Beast is destroyed"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Gemini Elf") }).Hand({ TEXT("Mask of the Accursed") }).Go();
				B.CastAt(TEXT("Mask of the Accursed"), { B.My(TEXT("Gemini Elf")) });
				B.PassTurn();
				Check(B.Me().LP == 7500 && B.Foe().LP == 8000, TEXT("Mask of the Accursed burns whoever controls its bearer"));
			}
			{
				FCase B(Db);
				B.Hand({ TEXT("The Shallow Grave") }).Grave({ TEXT("Gemini Elf"), TEXT("Silver Fang") }).TheirGrave({ TEXT("Kuriboh"), TEXT("Blue-Eyes White Dragon") }).Go();
				FString E;
				B.Duel.ActivateSpell(B.Find(B.Me().Hand, TEXT("The Shallow Grave")), E);
				const bool bMine = B.Offers(B.Find(B.Me().Graveyard, TEXT("Silver Fang")));
				B.Pick({ B.Find(B.Me().Graveyard, TEXT("Silver Fang")) });
				const bool bTheirs = B.Duel.HasPendingChoice();
				B.Settle();
				FCase Empty(Db);
				Empty.Hand({ TEXT("The Shallow Grave") }).Go();
				Check(bMine && !bTheirs && B.My(TEXT("Silver Fang")) && B.Their(TEXT("Blue-Eyes White Dragon")) && !Empty.Cast(TEXT("The Shallow Grave")),
					TEXT("The Shallow Grave lets each player choose from their own Graveyard"));
			}
			{
				FCase B(Db);
				B.Hand({ TEXT("Gigantes") }).Grave({ TEXT("Gemini Elf"), TEXT("Kuriboh") }).Go();
				Check(B.Special(TEXT("Gigantes")) && B.My(TEXT("Gigantes")) && B.Has(B.Me().Banished, TEXT("Gemini Elf")), TEXT("Gigantes comes for an EARTH monster in the Graveyard"));
			}
			for (const TCHAR* Name : { TEXT("The Creator"), TEXT("Andro Sphinx"), TEXT("Sphinx Teleia") })
			{
				FCase B(Db);
				B.Hand({ TEXT("Monster Reborn") }).Grave({ Name }).Go();
				B.Cast(TEXT("Monster Reborn"));
				Check(B.My(Name) == 0, FString(Name) + TEXT(" cannot be Special Summoned from the Graveyard"));
			}
			{
				bool bMoved = false;
				for (int32 Try = 0; Try < 3 && !bMoved; ++Try)
				{
					FCase B(Db);
					B.Setup.PlayerDeck = { B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Silver Fang")), B.Card(TEXT("Battle Ox")), B.Card(TEXT("Kuriboh")), B.Card(TEXT("Fireyarou")), B.Card(TEXT("Dark Hole")), B.Card(TEXT("Gemini Elf")), B.Card(TEXT("Pyramid Turtle")), B.Card(TEXT("Skull Servant")) };
					B.Mine({ TEXT("Pyramid Turtle") }).Theirs({ TEXT("Blue-Eyes White Dragon") }).Go();
					TArray<int32> Before;
					for (const FDuelCard& C : B.Me().Deck) Before.Add(C.Uid);
					B.Hit(TEXT("Pyramid Turtle"), TEXT("Blue-Eyes White Dragon"));
					for (int32 I = 0, K = 0; I < Before.Num(); ++I)
					{
						if (K < B.Me().Deck.Num() && B.Me().Deck[K].Uid == Before[I]) { ++K; continue; }
						bMoved |= B.MyCount() == 1 && B.Me().Deck.ContainsByPredicate([&Before, I](const FDuelCard& C) { return C.Uid == Before[I]; });
					}
				}
				Check(bMoved, TEXT("a Deck is shuffled after an effect took a monster from it"));
			}
		}

		/** Goes on until a monster's position is asked and answers that; the rest answers itself. */
		bool Arrive(FBoard& B, bool bDefense)
		{
			for (int32 I = 0; I < 8 && B.Duel.HasPendingChoice(); ++I)
			{
				if (Position(B, bDefense)) { B.Settle(); return true; }
				B.Duel.AutoAnswerPendingChoice();
			}
			return false;
		}

		void TestSummons(UCardDatabaseSubsystem* Db, FCheck Check)
		{
			// Monsters that Special Summon themselves, with a script and without one.
			struct FOwn { const TCHAR* Name; const TCHAR* First; const TCHAR* Second; };
			for (const FOwn& Own : { FOwn{ TEXT("Chaos Sorcerer"), TEXT("Mystical Elf"), TEXT("Kuriboh") }, FOwn{ TEXT("Inferno"), TEXT("Fireyarou"), nullptr },
				FOwn{ TEXT("Elemental Hero Bubbleman"), nullptr, nullptr } })
			{
				FCase B(Db);
				B.Hand({ Own.Name });
				for (const TCHAR* Dead : { Own.First, Own.Second }) if (Dead) B.Grave({ Dead });
				B.Go();
				FString E;
				B.Duel.SpecialSummon(B.Find(B.Me().Hand, Own.Name), E);
				Check(Arrive(B, true) && InPosition(B, B.Me(), Own.Name, EDuelPosition::Defense), FString(Own.Name) + TEXT(" may arrive in Defense Position"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Harpie Lady") }).Hand({ TEXT("Elegant Egotist"), TEXT("Harpie Lady Sisters") }).Go();
				FString E;
				B.Duel.ActivateSpell(B.Find(B.Me().Hand, TEXT("Elegant Egotist")), E);
				Check(Arrive(B, true) && InPosition(B, B.Me(), TEXT("Harpie Lady Sisters"), EDuelPosition::Defense), TEXT("Elegant Egotist lets the player choose the battle position"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Mystic Tomato") }).Theirs({ TEXT("Blue-Eyes White Dragon") }).Deck({ TEXT("Sangan") }).Go();
				FString E;
				B.Duel.EnterBattlePhase();
				B.Duel.Attack(B.My(TEXT("Mystic Tomato")), B.Their(TEXT("Blue-Eyes White Dragon")), E);
				Check(!Arrive(B, true) && InPosition(B, B.Me(), TEXT("Sangan"), EDuelPosition::Attack), TEXT("Mystic Tomato names Attack Position"));
			}
			{
				FCase B(Db);
				B.Setup.PlayerDeck = { B.Card(TEXT("Gemini Elf")), B.Card(TEXT("Dark Hole")), B.Card(TEXT("Dark Hole")), B.Card(TEXT("Dark Hole")), B.Card(TEXT("Kuriboh")), B.Card(TEXT("Dark Hole")) };
				B.MineDown({ TEXT("Cyber Jar") }).Go();
				B.Flip(TEXT("Cyber Jar"));
				int32 Asked = 0;
				for (int32 I = 0; I < 8 && B.Duel.HasPendingChoice(); ++I)
				{
					if (Position(B, Asked == 0)) ++Asked;
					else B.Duel.AutoAnswerPendingChoice();
				}
				const FDuelCard* Elf = B.Duel.FindMonster(B.My(TEXT("Gemini Elf")));
				const FDuelCard* Kuriboh = B.Duel.FindMonster(B.My(TEXT("Kuriboh")));
				Check(Asked == 2 && Elf && !Elf->bFaceUp && Elf->Position == EDuelPosition::Defense && Kuriboh && Kuriboh->bFaceUp && Kuriboh->Position == EDuelPosition::Attack,
					TEXT("Cyber Jar places monsters face-up in Attack or face-down in Defense Position"));
			}
			{
				// The direct attack is replayed; the attacker is not forced onto the new monster.
				FCase B(Db);
				B.Mine({ TEXT("Gemini Elf") }).TheirsSet({ TEXT("A Hero Emerges") }).TheirHand({ TEXT("Blue-Eyes White Dragon") }).Go();
				B.Hit(TEXT("Gemini Elf"));
				const FDuelCard* Elf = B.Duel.FindMonster(B.My(TEXT("Gemini Elf")));
				Check(B.Their(TEXT("Blue-Eyes White Dragon")) && Elf && !Elf->bHasAttacked && B.Me().LP == 8000, TEXT("A Hero Emerges makes a direct attack start over"));
			}
			// Scapegoat: nothing is summoned that turn, before or after, but a monster may be Set.
			{
				FCase B(Db);
				B.MineDown({ TEXT("Silver Fang") }).Grave({ TEXT("Fireyarou") }).Hand({ TEXT("Scapegoat"), TEXT("Gemini Elf"), TEXT("Inferno") }).Go();
				const bool bCast = B.Cast(TEXT("Scapegoat"));
				FString E;
				const bool bSummoned = B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Gemini Elf")), {}, false, E) || B.Flip(TEXT("Silver Fang")) || B.Special(TEXT("Inferno"));
				Check(bCast && !bSummoned, TEXT("Scapegoat stops every Summon of the turn"));
			}
			{
				FCase B(Db);
				B.Hand({ TEXT("Scapegoat"), TEXT("Gemini Elf") }).Go();
				B.Cast(TEXT("Scapegoat"));
				FString E;
				Check(B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Gemini Elf")), {}, true, E), TEXT("Scapegoat still lets a monster be Set"));
			}
			for (const bool bSet : { false, true })
			{
				FCase B(Db);
				B.Hand({ TEXT("Scapegoat"), TEXT("Gemini Elf") }).Go();
				FString E;
				B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Gemini Elf")), {}, bSet, E);
				B.Settle();
				Check(B.Cast(TEXT("Scapegoat")) == bSet, bSet ? TEXT("Scapegoat may follow a Set") : TEXT("Scapegoat cannot follow a Summon"));
			}
			for (const bool bFirst : { false, true })
			{
				FCase B(Db);
				B.Hand({ TEXT("Lava Golem"), TEXT("Gemini Elf") }).Theirs({ TEXT("Summoned Skull"), TEXT("Silver Fang") }).Go();
				if (bFirst) B.Normal(TEXT("Gemini Elf"));
				const bool bGolem = B.Special(TEXT("Lava Golem"));
				Check(bFirst ? !bGolem && B.TheirCount() == 2 : bGolem && B.Their(TEXT("Lava Golem")) && !B.Normal(TEXT("Gemini Elf")),
					bFirst ? TEXT("Lava Golem cannot follow a Normal Summon") : TEXT("Lava Golem takes the place of the Normal Summon"));
			}
			for (const bool bMine : { false, true })
			{
				// The Option copies the Gradius it was tied to, whatever that one is worth now.
				FCase B(Db);
				B.Mine({ TEXT("Gradius"), TEXT("Gradius") }).Hand({ TEXT("Gradius' Option"), TEXT("Malevolent Nuzzler"), TEXT("Smashing Ground") }).Go();
				const int32 First = B.Find(B.Me().Monsters, TEXT("Gradius"));
				const int32 Second = B.Find(B.Me().Monsters, TEXT("Gradius"), 1);
				FString E;
				B.Duel.SpecialSummon(B.Find(B.Me().Hand, TEXT("Gradius' Option")), E);
				for (int32 I = 0; I < 5 && B.Duel.HasPendingChoice(); ++I) if (!B.Pick({ Second })) B.Duel.AutoAnswerPendingChoice();
				const bool bPlain = B.Is(TEXT("Gradius' Option"), 1200, 800);
				B.CastAt(TEXT("Malevolent Nuzzler"), { bMine ? Second : First });
				Check(bPlain && B.Is(TEXT("Gradius' Option"), bMine ? 1900 : 1200, 800), bMine ? TEXT("Gradius' Option shares its Gradius' bonus") : TEXT("Gradius' Option ignores another Gradius' bonus"));
			}
			for (const bool bTied : { false, true })
			{
				FCase B(Db);
				B.Mine({ TEXT("Gradius"), TEXT("Gradius") }).Hand({ TEXT("Gradius' Option"), TEXT("Offerings to the Doomed"), TEXT("Kuriboh") }).Go();
				const int32 First = B.Find(B.Me().Monsters, TEXT("Gradius"));
				const int32 Second = B.Find(B.Me().Monsters, TEXT("Gradius"), 1);
				FString E;
				B.Duel.SpecialSummon(B.Find(B.Me().Hand, TEXT("Gradius' Option")), E);
				for (int32 I = 0; I < 5 && B.Duel.HasPendingChoice(); ++I) if (!B.Pick({ Second })) B.Duel.AutoAnswerPendingChoice();
				B.Duel.ActivateSpell(B.Find(B.Me().Hand, TEXT("Offerings to the Doomed")), E);
				for (int32 I = 0; I < 5 && B.Duel.HasPendingChoice(); ++I) if (!B.Pick({ bTied ? Second : First })) B.Duel.AutoAnswerPendingChoice();
				Check((B.My(TEXT("Gradius' Option")) != 0) != bTied && B.My(TEXT("Gradius")), bTied ? TEXT("Gradius' Option falls with its Gradius") : TEXT("Gradius' Option survives another Gradius"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Paladin of White Dragon") }).Grave({ TEXT("Blue-Eyes White Dragon") }).Go();
				Check(!B.Use(TEXT("Paladin of White Dragon")), TEXT("Paladin of White Dragon does not reach into the Graveyard"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Dark Flare Knight") }).Theirs({ TEXT("Blue-Eyes White Dragon") }).Grave({ TEXT("Mirage Knight") }).Go();
				B.Hit(TEXT("Dark Flare Knight"), TEXT("Blue-Eyes White Dragon"));
				Check(!B.My(TEXT("Dark Flare Knight")) && !B.My(TEXT("Mirage Knight")), TEXT("Dark Flare Knight does not reach into the Graveyard"));
			}
		}

		void TestTexts(UCardDatabaseSubsystem* Db, FCheck Check)
		{
			{
				FCase B(Db);
				// The opponent Sets the monster they draw and attacks with the other one.
				B.MineSet({ TEXT("Dark Mirror Force") }).Theirs({ TEXT("Summoned Skull") }).Go();
				Check(B.Answer(TEXT("Dark Mirror Force")) && B.Has(B.Foe().Banished, TEXT("Mystical Elf")) && B.Their(TEXT("Summoned Skull")), TEXT("Dark Mirror Force removes face-down monsters too"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Gemini Elf"), TEXT("Silver Fang") }).Theirs({ TEXT("Summoned Skull"), TEXT("Battle Ox") }).Hand({ TEXT("Order to Charge") }).Go();
				FString E;
				B.Duel.ActivateSpell(B.Find(B.Me().Hand, TEXT("Order to Charge")), E);
				const bool bFirst = B.Pick({ B.My(TEXT("Silver Fang")) });
				for (int32 I = 0; I < 5 && B.Duel.HasPendingChoice(); ++I) if (!B.Pick({ B.Their(TEXT("Summoned Skull")) })) B.Duel.AutoAnswerPendingChoice();
				Check(bFirst && B.Has(B.Me().Graveyard, TEXT("Silver Fang")) && B.My(TEXT("Gemini Elf")) && !B.Their(TEXT("Summoned Skull")) && B.Their(TEXT("Battle Ox")),
					TEXT("Order to Charge trades the selected monster for one of the opponent's"));
			}
			{
				FCase B(Db);
				B.MineDown({ TEXT("Fire Sorcerer") }).Hand({ TEXT("Gemini Elf"), TEXT("Silver Fang"), TEXT("Battle Ox") }).Go();
				B.Flip(TEXT("Fire Sorcerer"));
				bool bAskedCards = false;
				for (int32 I = 0; I < 6 && B.Duel.HasPendingChoice(); ++I)
				{
					bAskedCards |= B.Offers(B.Find(B.Me().Hand, TEXT("Gemini Elf")));
					B.Duel.AutoAnswerPendingChoice();
				}
				Check(!bAskedCards && B.Me().Banished.Num() == 2 && B.Foe().LP == 7200, TEXT("Fire Sorcerer takes two cards at random"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Elemental Hero Sparkman") }).Theirs({ TEXT("Gemini Elf") }).Hand({ TEXT("Spark Gun") }).Go();
				B.Cast(TEXT("Spark Gun"));
				int32 Shots = 0;
				for (int32 I = 0; I < 4; ++I)
				{
					FString E;
					if (!B.Duel.ActivateFieldEffect(B.Find(B.Me().Spells, TEXT("Spark Gun")), E)) break;
					B.Pick({ B.Their(TEXT("Gemini Elf")) });
					B.Settle();
					++Shots;
				}
				Check(Shots == 3 && B.MySpells() == 0 && InPosition(B, B.Foe(), TEXT("Gemini Elf"), EDuelPosition::Defense), TEXT("Spark Gun fires three times, in one turn if need be"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Gemini Elf") }).Theirs({ TEXT("Skull Servant") }).MineSet({ TEXT("Spellbinding Circle") }).Go();
				FString E;
				B.Duel.ActivateSetTrap(B.Find(B.Me().Spells, TEXT("Spellbinding Circle")), E);
				const bool bOwn = B.Pick({ B.My(TEXT("Gemini Elf")) });
				B.Settle();
				B.Duel.EnterBattlePhase();
				Check(bOwn && !B.Duel.Attack(B.My(TEXT("Gemini Elf")), B.Their(TEXT("Skull Servant")), E), TEXT("Spellbinding Circle holds any monster on the field"));
			}
			for (const TCHAR* Other : { TEXT("Gemini Elf"), TEXT("Blue-Eyes White Dragon") })
			{
				const bool bDragon = Other[0] == 'B';
				FCase B(Db);
				B.Mine({ TEXT("Blue-Eyes White Dragon"), TEXT("Gemini Elf") }).Theirs({ TEXT("Skull Servant"), TEXT("Mystical Elf") }).Hand({ TEXT("Burst Stream of Destruction") }).Go();
				B.Hit(Other, TEXT("Skull Servant"));
				B.Duel.EndBattlePhase();
				B.Settle();
				Check(B.Cast(TEXT("Burst Stream of Destruction")) != bDragon, bDragon ? TEXT("Burst Stream of Destruction needs a Blue-Eyes that has not attacked") : TEXT("Burst Stream of Destruction may follow another monster's attack"));
			}
			for (const bool bAttacked : { false, true })
			{
				FCase B(Db);
				B.Mine({ TEXT("Chaos Sorcerer") }).Theirs({ TEXT("Skull Servant"), TEXT("Mystical Elf") }).Go();
				if (bAttacked) { B.Hit(TEXT("Chaos Sorcerer"), TEXT("Skull Servant")); B.Duel.EndBattlePhase(); B.Settle(); }
				Check(B.Use(TEXT("Chaos Sorcerer")) != bAttacked, bAttacked ? TEXT("Chaos Sorcerer attacks or removes, not both") : TEXT("Chaos Sorcerer removes a face-up monster"));
			}
		}

		void TestEngineTexts(UCardDatabaseSubsystem* Db, FCheck Check)
		{
			for (const TCHAR* Name : { TEXT("Tribute to the Doomed"), TEXT("Book of Moon") })
			{
				FCase B(Db);
				B.Mine({ TEXT("Gemini Elf") }).Hand({ Name, TEXT("Kuriboh") }).Go();
				const bool bCast = B.Cast(Name);
				const FDuelCard* Elf = B.Duel.FindMonster(B.My(TEXT("Gemini Elf")));
				Check(bCast && (!Elf || !Elf->bFaceUp), FString(Name) + TEXT(" can be used on the player's own monster"));
			}
			{
				FCase B(Db);
				B.MineSet({ TEXT("Mirror Force") }).Hand({ TEXT("Nobleman of Extermination") }).Deck({ TEXT("Mirror Force") }).Go();
				Check(B.Cast(TEXT("Nobleman of Extermination")) && B.Me().Banished.Num() == 2, TEXT("Nobleman of Extermination takes any Set card on the field"));
			}
			{
				FCase B(Db);
				B.Theirs({ TEXT("Harpie Lady") }).Hand({ TEXT("Elegant Egotist"), TEXT("Harpie Lady Sisters") }).Go();
				Check(B.Cast(TEXT("Elegant Egotist")) && B.My(TEXT("Harpie Lady Sisters")), TEXT("Elegant Egotist looks for a Harpie Lady on either side"));
			}
			{
				FCase B(Db);
				B.Hand({ TEXT("Card Destruction") }).Go();
				Check(!B.Cast(TEXT("Card Destruction")), TEXT("Card Destruction needs a card to discard"));
			}
			{
				FCase B(Db);
				B.Theirs({ TEXT("Silver Fang"), TEXT("Battle Ox"), TEXT("Silver Fang") }).Hand({ TEXT("Fissure") }).Go();
				const int32 Second = B.Find(B.Foe().Monsters, TEXT("Silver Fang"), 1);
				FString E;
				B.Duel.ActivateSpell(B.Find(B.Me().Hand, TEXT("Fissure")), E);
				const bool bAsked = Range(B) == 101 && !B.Offers(B.Their(TEXT("Battle Ox")));
				B.Pick({ Second });
				B.Settle();
				Check(bAsked && B.TheirCount() == 2 && !B.Duel.FindMonster(Second), TEXT("Fissure asks which of the equally weak monsters falls"));
			}
			for (const bool bCompany : { false, true })
			{
				FCase B(Db);
				B.Hand({ TEXT("Elemental Hero Bubbleman") });
				if (bCompany) B.MineDown({ TEXT("Mystical Elf") });
				B.Go();
				B.Normal(TEXT("Elemental Hero Bubbleman"));
				Check(B.Me().Hand.Num() == (bCompany ? 0 : 2), bCompany ? TEXT("Bubbleman does not draw next to a face-down monster") : TEXT("Bubbleman draws when he is alone"));
			}
			{
				FCase B(Db);
				B.MineDown({ TEXT("Gale Lizard") }).Mine({ TEXT("Gemini Elf") }).Go();
				B.Flip(TEXT("Gale Lizard"));
				B.Settle();
				Check(B.MyCount() == 2, TEXT("Gale Lizard leaves the player's own monsters alone"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Poison Draw Frog") }).Hand({ TEXT("Summoned Skull") }).Go();
				B.Normal(TEXT("Summoned Skull"), { TEXT("Poison Draw Frog") });
				Check(B.My(TEXT("Summoned Skull")) && B.Me().Hand.Num() == 1, TEXT("Poison Draw Frog draws when it is Tributed"));
			}
			for (const bool bSealed : { false, true })
			{
				// Banished instead of sent to the Graveyard: nothing that waits for the Graveyard answers.
				FCase B(Db);
				B.Mine({ TEXT("UFO Turtle") }).Theirs({ TEXT("Blue-Eyes White Dragon") }).Deck({ TEXT("Fireyarou") });
				if (bSealed) B.Put(EDuelOwner::Opponent, TEXT("Banisher of the Light"), EDuelZone::Monster, false, true);
				B.Go();
				B.Hit(TEXT("UFO Turtle"), TEXT("Blue-Eyes White Dragon"));
				Check((B.My(TEXT("Fireyarou")) != 0) != bSealed, bSealed ? TEXT("UFO Turtle calls nobody when it is banished") : TEXT("UFO Turtle calls a FIRE monster"));
			}
			for (const TCHAR* Name : { TEXT("Mystic Tomato"), TEXT("UFO Turtle") })
			{
				// The effect starts in its owner's Graveyard, whoever used the monster.
				FCase B(Db);
				B.Theirs({ Name, TEXT("Blue-Eyes White Dragon") }).Hand({ TEXT("Snatch Steal") }).Deck({ TEXT("Sangan"), TEXT("Fireyarou") }).Go();
				B.CastAt(TEXT("Snatch Steal"), { B.Their(Name) });
				B.Hit(Name, TEXT("Blue-Eyes White Dragon"));
				Check(B.Has(B.Foe().Graveyard, Name) && B.MyCount() == 0, FString(Name) + TEXT(" does not serve a duelist who only borrowed it"));
			}
			{
				FCase B(Db);
				B.Put(EDuelOwner::Player, TEXT("Umi"), EDuelZone::Field);
				B.Mine({ TEXT("Ocean Dragon Lord - Neo-Daedalus"), TEXT("Giant Germ") }).Theirs({ TEXT("Gemini Elf") }).TheirHand({ TEXT("Kuriboh") }).Go();
				B.Use(TEXT("Ocean Dragon Lord - Neo-Daedalus"));
				B.Settle();
				bool bDestroyed = false;
				for (const FDuelLogEntry& Entry : B.Duel.GetLog()) bDestroyed |= Entry.Message.Contains(TEXT("is destroyed"));
				Check(!bDestroyed && B.MyCount() == 1 && B.TheirCount() == 0 && B.Foe().Hand.Num() == 0 && B.Has(B.Me().Graveyard, TEXT("Umi")), TEXT("Neo-Daedalus sends cards to the Graveyard without destroying them"));
			}
			{
				FCase B(Db);
				B.MineSet({ TEXT("Spiritual Wind Art - Miyabi"), TEXT("Spiritual Water Art - Aoi") }).Mine({ TEXT("Harpie Lady"), TEXT("Mermaid Knight") }).Go();
				Check(!B.Spring(TEXT("Spiritual Wind Art - Miyabi")) && !B.Spring(TEXT("Spiritual Water Art - Aoi")) && B.MyCount() == 2, TEXT("a Spiritual Art does not Tribute for nothing"));
			}
			struct FBlast { int32 Counters; const TCHAR* Target; };
			for (const FBlast& Blast : { FBlast{ 5, TEXT("Blue-Eyes White Dragon") }, FBlast{ 6, TEXT("Cyber End Dragon") }, FBlast{ 7, TEXT("Blue-Eyes Ultimate Dragon") } })
			{
				// One counter short, the monster is out of reach; with all of them it falls and every counter is spent.
				for (const int32 Held : { Blast.Counters - 1, Blast.Counters })
				{
					FCase B(Db);
					B.Mine({ TEXT("Blast Magician") }).Theirs({ Blast.Target }).Go();
					B.Duel.GetEffectRuntime()->AddCounter(B.My(TEXT("Blast Magician")), TEXT("spell"), Held, 20);
					B.Use(TEXT("Blast Magician"));
					for (int32 I = 0; I < 5 && B.Duel.HasPendingChoice(); ++I) if (!B.Pick({ B.Their(Blast.Target) })) B.Duel.AutoAnswerPendingChoice();
					const bool bEnough = Held == Blast.Counters;
					Check(B.TheirCount() == (bEnough ? 0 : 1) && (!bEnough || B.Duel.GetEffectRuntime()->CountSideCounters(EDuelOwner::Player, TEXT("spell")) == 0),
						*FString::Printf(TEXT("Blast Magician with %d counters against %s"), Held, Blast.Target));
				}
			}
			{
				FCase B(Db);
				B.MineSet({ TEXT("Chain Destruction") }).Hand({ TEXT("Kuriboh"), TEXT("Kuriboh") }).Deck({ TEXT("Kuriboh") }).Go();
				FString E;
				B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Kuriboh")), {}, false, E);
				const bool bOffered = B.Pick({ B.Find(B.Me().Spells, TEXT("Chain Destruction")) });
				B.Settle();
				Check(bOffered && B.My(TEXT("Kuriboh")) && B.Me().Graveyard.Num() == 3 && B.Me().Hand.Num() == 0, TEXT("Chain Destruction may answer the player's own Summon"));
			}
			for (const bool bRival : { false, true })
			{
				FCase B(Db);
				B.MineSet({ TEXT("Torrential Tribute") }).Hand({ TEXT("Kuriboh") });
				if (bRival) B.Theirs({ TEXT("Blue-Eyes White Dragon") });
				B.Go();
				FString E;
				B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Kuriboh")), {}, false, E);
				const bool bOffered = B.Pick({ B.Find(B.Me().Spells, TEXT("Torrential Tribute")) });
				B.Settle();
				Check(bOffered == bRival && B.MyCount() == (bRival ? 0 : 1) && B.TheirCount() == 0, bRival ? TEXT("Torrential Tribute may answer the player's own Summon")
					: TEXT("nobody is asked to destroy only their own monster"));
			}
			{
				FCase B(Db);
				B.MineSet({ TEXT("Torrential Tribute") }).TheirsSet({ TEXT("Trap Hole") }).Theirs({ TEXT("Kuriboh") }).Hand({ TEXT("Gemini Elf") }).Go();
				B.Normal(TEXT("Gemini Elf"));
				Check(!B.My(TEXT("Gemini Elf")) && B.TheirCount() == 1 && B.TheirSpells() == 0, TEXT("the opponent still answers a Summon the player let pass"));
			}
			{
				FCase B(Db);
				B.TheirsSet({ TEXT("Chain Destruction") }).TheirHand({ TEXT("Gemini Elf"), TEXT("Gemini Elf") }).Go();
				B.PassTurn();
				Check(B.Their(TEXT("Gemini Elf")) && B.Has(B.Foe().Hand, TEXT("Gemini Elf")), TEXT("the opponent does not aim Chain Destruction at their own hand"));
			}
		}
	}

	void TestCardRulings(UCardDatabaseSubsystem* Db, TFunctionRef<void(bool, const FString&)> Check)
	{
		TestAmounts(Db, Check);
		TestPositions(Db, Check);
		TestBattle(Db, Check);
		TestScope(Db, Check);
		TestSummons(Db, Check);
		TestTexts(Db, Check);
		TestEngineTexts(Db, Check);
		// The other card suites ran before this one.
		Check(FBoard::UnknownCards.Num() == 0, FString(TEXT("every card a test puts on the board exists: ")) + FString::Join(FBoard::UnknownCards, TEXT(", ")));
	}
}
