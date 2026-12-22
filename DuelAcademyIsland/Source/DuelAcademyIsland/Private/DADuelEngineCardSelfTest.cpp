// Duel Academy Island - one question per card whose effect is written in the engine itself.
//
// Companion of DADuelCardScriptSelfTest.cpp: these cards have no script, so they do not show up in the
// script coverage either.  Run with the other duel system checks (DADuelSystemsSelfTest::Run).

#include "DADuelTestBoard.h"
#include "DuelAcademyIsland.h"

namespace DADuelSystemsSelfTest
{
	namespace
	{
		using FNames = std::initializer_list<const TCHAR*>;
		using FCheck = TFunctionRef<void(bool, const FString&)>;

		/** A board that is written down in one line. */
		struct FCase : FBoard
		{
			explicit FCase(UCardDatabaseSubsystem* InDb) : FBoard(InDb, TEXT("ENGINE_CARD")) {}

			FCase& Mine(FNames Names) { for (const TCHAR* N : Names) Put(EDuelOwner::Player, N); return *this; }
			FCase& MineDown(FNames Names) { for (const TCHAR* N : Names) Put(EDuelOwner::Player, N, EDuelZone::Monster, true, true); return *this; }
			FCase& MineSet(FNames Names) { for (const TCHAR* N : Names) Put(EDuelOwner::Player, N, EDuelZone::SpellTrap, true); return *this; }
			FCase& Theirs(FNames Names) { for (const TCHAR* N : Names) Put(EDuelOwner::Opponent, N); return *this; }
			FCase& TheirsUp(FNames Names) { for (const TCHAR* N : Names) Put(EDuelOwner::Opponent, N, EDuelZone::Monster, false, true); return *this; }
			FCase& TheirsDown(FNames Names) { for (const TCHAR* N : Names) Put(EDuelOwner::Opponent, N, EDuelZone::Monster, true, true); return *this; }
			FCase& TheirsSet(FNames Names) { for (const TCHAR* N : Names) Put(EDuelOwner::Opponent, N, EDuelZone::SpellTrap, true); return *this; }
			FCase& Hand(FNames Names) { for (const TCHAR* N : Names) Setup.PlayerHand.Add(Card(N)); return *this; }
			FCase& TheirHand(FNames Names) { for (const TCHAR* N : Names) Setup.OpponentHand.Add(Card(N)); return *this; }
			FCase& Grave(FNames Names) { for (const TCHAR* N : Names) Setup.PlayerGraveyard.Add(Card(N)); return *this; }
			FCase& TheirGrave(FNames Names) { for (const TCHAR* N : Names) Setup.OpponentGraveyard.Add(Card(N)); return *this; }
			/** At the bottom of the Deck, so that it is not simply drawn. */
			FCase& Deck(FNames Names) { for (const TCHAR* N : Names) Setup.PlayerDeck.Add(Card(N)); return *this; }
			FCase& Extra(FNames Names) { for (const TCHAR* N : Names) Setup.PlayerExtra.Add(Card(N)); return *this; }
			FCase& Go() { Start(); Settle(); return *this; }

			int32 My(const TCHAR* Name) const { return Find(Me().Monsters, Name); }
			int32 Their(const TCHAR* Name) const { return Find(Foe().Monsters, Name); }
			int32 Def(const TCHAR* Name) const { const FDuelCard* C = Duel.FindMonster(My(Name)); return C ? Duel.GetDef(*C) : -1; }
			bool Is(const TCHAR* Name, int32 WantAtk, int32 WantDef) const { return Atk(Me(), Name) == WantAtk && Def(Name) == WantDef; }

			bool Flip(const TCHAR* Name) { FString E; return Duel.FlipSummon(My(Name), E); }
			bool Use(const TCHAR* Name) { FString E; return Duel.ActivateMonsterEffect(My(Name), E); }
			bool Special(const TCHAR* Name) { FString E; const bool b = Duel.SpecialSummon(Find(Me().Hand, Name), E); Settle(); return b; }
			bool Normal(const TCHAR* Name, FNames Tributes = {})
			{
				TArray<int32> Uids;
				for (const TCHAR* T : Tributes) Uids.Add(My(T));
				FString E;
				const bool b = Duel.NormalSummon(Find(Me().Hand, Name), Uids, false, E);
				Settle();
				return b;
			}
			/** Plays a card and points at these cards when it asks. */
			bool CastAt(const TCHAR* Name, const TArray<int32>& Uids)
			{
				FString E;
				const bool b = Duel.ActivateSpell(Find(Me().Hand, Name), E);
				Pick(Uids);
				Settle();
				return b;
			}
			/** The opponent takes their turn; the first time this card may answer, it does. */
			bool Answer(const TCHAR* Name)
			{
				Duel.EndTurn();
				bool bDone = false;
				for (int32 Guard = 0; Guard < 80 && !Duel.IsOver() && (Duel.HasPendingChoice() || Duel.IsAwaitingAi()); ++Guard)
				{
					const FDuelChoiceRequest* R = Duel.GetPendingChoice();
					if (!R) { Duel.RunOpponentTurn(); continue; }
					if (R->Type != EDuelChoiceType::ChainResponse) { Duel.AutoAnswerPendingChoice(); continue; }
					int32 Uid = Find(Me().Spells, Name);
					if (!Uid) Uid = My(Name);
					if (!Uid) Uid = Find(Me().Hand, Name);
					if (!bDone && Uid && Offers(Uid)) bDone = Pick({ Uid });
					else Choose(FDuelEngine::ResponsePassOptionId);
				}
				return bDone;
			}
			int32 MyCount() const { return Count(Me().Monsters); }
			int32 TheirCount() const { return Count(Foe().Monsters); }
			int32 MySpells() const { return Count(Me().Spells); }
			int32 TheirSpells() const { return Count(Foe().Spells); }
		};

		void TestStats(UCardDatabaseSubsystem* Db, FCheck Check)
		{
			struct FEquip { const TCHAR* Name; const TCHAR* Bearer; int32 Atk; int32 Def; };
			for (const FEquip& E : {
				FEquip { TEXT("Steel Shell"), TEXT("7 Colored Fish"), 2200, 600 }, FEquip { TEXT("Cyber Shield"), TEXT("Harpie Lady"), 1800, 1400 },
				FEquip { TEXT("Power of Kaishin"), TEXT("Water Magician"), 1700, 1300 }, FEquip { TEXT("Salamandra"), TEXT("Fireyarou"), 2000, 1000 },
				FEquip { TEXT("Burning Spear"), TEXT("Fireyarou"), 1700, 800 }, FEquip { TEXT("Gust Fan"), TEXT("Faith Bird"), 1900, 900 },
				FEquip { TEXT("Fusion Weapon"), TEXT("Elemental Hero Flame Wingman"), 3600, 2700 },
				FEquip { TEXT("United We Stand"), TEXT("Fireyarou"), 2900, 2600 }, FEquip { TEXT("Mage Power"), TEXT("Fireyarou"), 1800, 1500 } })
			{
				FCase B(Db);
				B.Mine({ E.Bearer, TEXT("Gemini Elf") }).Hand({ E.Name }).Go();
				B.CastAt(E.Name, { B.My(E.Bearer) });
				Check(B.Is(E.Bearer, E.Atk, E.Def), FString(E.Name) + TEXT(" changes its bearer as printed"));
				if (E.Atk == 2900 || E.Atk == 1800 && E.Def == 1500) continue;
				FCase Wrong(Db);
				Wrong.Mine({ TEXT("Gemini Elf") }).Hand({ E.Name }).Go();
				Check(!Wrong.Cast(E.Name) && Wrong.Is(TEXT("Gemini Elf"), 1900, 900), FString(E.Name) + TEXT(" refuses any other monster"));
			}
			struct FArea { const TCHAR* Name; bool bField; const TCHAR* Up; int32 UpAtk; int32 UpDef; const TCHAR* Down; int32 DownAtk; int32 DownDef; };
			for (const FArea& E : {
				FArea { TEXT("Umi"), true, TEXT("7 Colored Fish"), 2000, 1000, TEXT("Fireyarou"), 1100, 800 },
				FArea { TEXT("Umiiruka"), true, TEXT("7 Colored Fish"), 2300, 400, TEXT("Fireyarou"), 1300, 1000 },
				FArea { TEXT("Rising Air Current"), true, TEXT("Faith Bird"), 2000, 700, TEXT("Fireyarou"), 1300, 1000 },
				FArea { TEXT("A Legendary Ocean"), true, TEXT("7 Colored Fish"), 2000, 1000, TEXT("Fireyarou"), 1300, 1000 },
				FArea { TEXT("Harpies' Hunting Ground"), true, TEXT("Faith Bird"), 1700, 1300, TEXT("Fireyarou"), 1300, 1000 },
				FArea { TEXT("Star Boy"), false, TEXT("7 Colored Fish"), 2300, 800, TEXT("Fireyarou"), 900, 1000 },
				FArea { TEXT("Little Chimera"), false, TEXT("Fireyarou"), 1800, 1000, TEXT("7 Colored Fish"), 1400, 800 },
				FArea { TEXT("Bladefly"), false, TEXT("Faith Bird"), 2000, 1100, TEXT("Gemini Elf"), 1500, 900 } })
			{
				FCase B(Db);
				B.Mine({ E.Up, E.Down }).Hand({ E.Name }).Go();
				if (E.bField) B.Cast(E.Name); else B.Normal(E.Name);
				Check(B.Is(E.Up, E.UpAtk, E.UpDef) && B.Is(E.Down, E.DownAtk, E.DownDef), FString(E.Name) + TEXT(" changes the field as printed"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Harpie's Pet Dragon"), TEXT("Harpie Lady") }).Theirs({ TEXT("Harpie Lady") }).Hand({ TEXT("Cyber Harpie Lady") }).Go();
				const bool bTwo = B.Is(TEXT("Harpie's Pet Dragon"), 2600, 3100);
				B.Normal(TEXT("Cyber Harpie Lady"));
				Check(bTwo && B.Is(TEXT("Harpie's Pet Dragon"), 2900, 3400), TEXT("Harpie's Pet Dragon counts every Harpie Lady, Cyber Harpie Lady included"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Elemental Hero Sparkman"), TEXT("Elemental Hero Flame Wingman") }).Extra({ TEXT("Elemental Hero Shining Flare Wingman") })
					.Grave({ TEXT("Elemental Hero Avian"), TEXT("Elemental Hero Clayman") }).Theirs({ TEXT("Gemini Elf") })
					.Hand({ TEXT("Polymerization") }).Go();
				B.Cast(TEXT("Polymerization"));
				const int32 Atk = B.Atk(B.Me(), TEXT("Elemental Hero Shining Flare Wingman"));
				B.Hit(TEXT("Elemental Hero Shining Flare Wingman"), TEXT("Gemini Elf"));
				Check(Atk == 3700 && B.Foe().LP == 8000 - 1800 - 1900, TEXT("Shining Flare Wingman grows per Elemental Hero and burns for its victim's ATK"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("7 Colored Fish") }).Hand({ TEXT("A Legendary Ocean"), TEXT("Bottom Dweller") }).Go();
				B.Cast(TEXT("A Legendary Ocean"));
				Check(B.Normal(TEXT("Bottom Dweller")) && B.My(TEXT("7 Colored Fish")) != 0, TEXT("A Legendary Ocean lets a Level 5 WATER monster be summoned without a Tribute"));
			}
		}

		void TestFlips(UCardDatabaseSubsystem* Db, FCheck Check)
		{
			{
				FCase B(Db);
				B.MineDown({ TEXT("Princess of Tsurugi") }).TheirsSet({ TEXT("Mirror Force"), TEXT("Mirror Force") }).Go();
				B.Flip(TEXT("Princess of Tsurugi")); B.Settle();
				Check(B.Foe().LP == 7000, TEXT("Princess of Tsurugi burns 500 per Spell and Trap"));
			}
			{
				FCase B(Db);
				B.MineDown({ TEXT("Magician of Faith") }).Grave({ TEXT("Dark Hole"), TEXT("Gemini Elf") }).Go();
				B.Flip(TEXT("Magician of Faith")); B.Settle();
				Check(B.Has(B.Me().Hand, TEXT("Dark Hole")), TEXT("Magician of Faith returns a Spell"));
			}
			for (const TCHAR* Name : { TEXT("Hane-Hane"), TEXT("Gale Lizard") })
			{
				FCase B(Db);
				B.MineDown({ Name }).Theirs({ TEXT("Gemini Elf"), TEXT("Summoned Skull") }).Go();
				B.Flip(Name); B.Pick({ B.Their(TEXT("Gemini Elf")) }); B.Settle();
				Check(B.Has(B.Foe().Hand, TEXT("Gemini Elf")) && B.TheirCount() == 1, FString(Name) + TEXT(" returns the chosen monster"));
			}
			{
				FCase B(Db);
				B.MineDown({ TEXT("Penguin Soldier") }).Theirs({ TEXT("Gemini Elf"), TEXT("Summoned Skull"), TEXT("Battle Ox") }).Go();
				B.Flip(TEXT("Penguin Soldier")); B.Pick({ B.Their(TEXT("Gemini Elf")), B.Their(TEXT("Battle Ox")) }); B.Settle();
				Check(B.Foe().Hand.Num() == 2 && B.Their(TEXT("Summoned Skull")) && B.My(TEXT("Penguin Soldier")), TEXT("Penguin Soldier returns the two chosen monsters"));
			}
			{
				FCase B(Db);
				B.MineDown({ TEXT("Needle Worm") }).Go();
				B.Flip(TEXT("Needle Worm")); B.Settle();
				Check(B.Foe().Graveyard.Num() == 5 && B.Foe().Deck.Num() == 1, TEXT("Needle Worm mills five cards"));
			}
			{
				FCase B(Db);
				B.MineDown({ TEXT("Lady Assailant of Flames") }).Go();
				B.Flip(TEXT("Lady Assailant of Flames")); B.Settle();
				Check(B.Me().Banished.Num() == 3 && B.Me().Deck.Num() == 3 && B.Foe().LP == 7200, TEXT("Lady Assailant of Flames banishes three cards for 800 damage"));
			}
			{
				FCase B(Db);
				B.MineDown({ TEXT("Cyber Jar") }).Theirs({ TEXT("Blue-Eyes White Dragon") });
				B.Setup.PlayerDeck = { B.Card(TEXT("Dark Hole")), B.Card(TEXT("Gemini Elf")), B.Card(TEXT("Summoned Skull")), B.Card(TEXT("Battle Ox")), B.Card(TEXT("Raigeki")), B.Card(TEXT("Silver Fang")) };
				B.Go();
				B.Flip(TEXT("Cyber Jar")); B.Settle();
				Check(B.MyCount() == 2 && B.Me().Hand.Num() == 3 && B.Me().Deck.Num() == 1 && B.TheirCount() == 5 && B.Has(B.Foe().Graveyard, TEXT("Blue-Eyes White Dragon")),
					TEXT("Cyber Jar clears the field and deals five cards to both duelists"));
			}
		}

		void TestSpells(UCardDatabaseSubsystem* Db, FCheck Check)
		{
			{
				FCase B(Db);
				B.Mine({ TEXT("Harpie Lady") }).Hand({ TEXT("Elegant Egotist"), TEXT("Harpie Lady Sisters") }).Go();
				const bool bBefore = B.Special(TEXT("Harpie Lady Sisters")) || B.Normal(TEXT("Harpie Lady Sisters"), { TEXT("Harpie Lady") });
				B.Cast(TEXT("Elegant Egotist"));
				Check(!bBefore && B.My(TEXT("Harpie Lady Sisters")), TEXT("Harpie Lady Sisters only come with Elegant Egotist"));
				FCase None(Db);
				None.Mine({ TEXT("Gemini Elf") }).Hand({ TEXT("Elegant Egotist"), TEXT("Harpie Lady") }).Go();
				Check(!None.Cast(TEXT("Elegant Egotist")), TEXT("Elegant Egotist needs a Harpie Lady on the field"));
			}
			{
				FCase B(Db);
				B.Hand({ TEXT("Graceful Charity"), TEXT("Gemini Elf") }).Go();
				B.Cast(TEXT("Graceful Charity"));
				Check(B.Me().Hand.Num() == 2 && B.Me().Deck.Num() == 3 && B.Me().Graveyard.Num() == 3, TEXT("Graceful Charity draws three and discards two"));
			}
			{
				FCase B(Db);
				B.Theirs({ TEXT("Summoned Skull"), TEXT("Battle Ox") }).TheirsDown({ TEXT("Skull Servant") }).Hand({ TEXT("Fissure") }).Go();
				B.Cast(TEXT("Fissure"));
				Check(!B.Their(TEXT("Battle Ox")) && B.TheirCount() == 2, TEXT("Fissure destroys the weakest face-up monster"));
			}
			{
				FCase B(Db);
				B.Hand({ TEXT("Upstart Goblin") }).Go();
				B.Cast(TEXT("Upstart Goblin"));
				Check(B.Me().Hand.Num() == 1 && B.Foe().LP == 9000, TEXT("Upstart Goblin draws one and heals the opponent"));
			}
			{
				FCase B(Db);
				B.MineSet({ TEXT("Mirror Force") }).TheirsSet({ TEXT("Trap Hole"), TEXT("Dark Hole") }).Hand({ TEXT("Giant Trunade") }).Go();
				B.Cast(TEXT("Giant Trunade"));
				Check(B.MySpells() == 0 && B.TheirSpells() == 0 && B.Me().Hand.Num() == 1 && B.Foe().Hand.Num() == 2 && B.Has(B.Me().Graveyard, TEXT("Giant Trunade")), TEXT("Giant Trunade returns every Spell and Trap"));
			}
			{
				FCase B(Db);
				B.TheirsSet({ TEXT("Trap Hole") }).Hand({ TEXT("Nobleman of Extermination") }).Deck({ TEXT("Trap Hole") });
				B.Setup.OpponentDeck.Add(B.Card(TEXT("Trap Hole")));
				B.Go();
				B.Cast(TEXT("Nobleman of Extermination"));
				Check(B.TheirSpells() == 0 && B.Foe().Banished.Num() == 2 && B.Me().Banished.Num() == 1 && !B.Has(B.Me().Deck, TEXT("Trap Hole")), TEXT("Nobleman of Extermination banishes every copy of the Trap"));
			}
			{
				FCase B(Db);
				B.TheirGrave({ TEXT("Summoned Skull") }).TheirsSet({ TEXT("Trap Hole") }).Hand({ TEXT("Autonomous Action Unit"), TEXT("Giant Trunade") }).Go();
				B.Cast(TEXT("Autonomous Action Unit"));
				const bool bTaken = B.My(TEXT("Summoned Skull")) && B.Me().LP == 6500 && B.Has(B.Me().Spells, TEXT("Autonomous Action Unit"));
				B.Cast(TEXT("Giant Trunade"));
				Check(bTaken && !B.My(TEXT("Summoned Skull")) && B.Has(B.Foe().Graveyard, TEXT("Summoned Skull")), TEXT("Autonomous Action Unit borrows a monster for as long as it stays"));
			}
			{
				FCase B(Db);
				B.Hand({ TEXT("Scapegoat"), TEXT("Token Thanksgiving") }).Mine({ TEXT("Gemini Elf") }).Go();
				B.Cast(TEXT("Scapegoat"));
				const int32 Tokens = B.MyCount() - 1;
				B.Cast(TEXT("Token Thanksgiving"));
				Check(Tokens == 4 && B.MyCount() == 1 && B.Me().LP == 8000 + 3200, TEXT("Token Thanksgiving turns tokens into Life Points"));
			}
			{
				FCase B(Db);
				B.Hand({ TEXT("Salvage") }).Grave({ TEXT("Hyosube"), TEXT("Water Magician"), TEXT("7 Colored Fish"), TEXT("Fireyarou") }).Go();
				B.Cast(TEXT("Salvage"));
				Check(B.Me().Hand.Num() == 2 && B.Has(B.Me().Hand, TEXT("Hyosube")) && B.Has(B.Me().Hand, TEXT("Water Magician")), TEXT("Salvage returns two weak WATER monsters"));
				FCase One(Db);
				One.Hand({ TEXT("Salvage") }).Grave({ TEXT("Hyosube") }).Go();
				Check(!One.Cast(TEXT("Salvage")), TEXT("Salvage needs two targets"));
			}
			{
				FCase B(Db);
				B.Hand({ TEXT("Special Hurricane"), TEXT("Gemini Elf"), TEXT("Garuda the Wind Spirit") }).Mine({ TEXT("Battle Ox") }).Grave({ TEXT("Faith Bird") }).Go();
				const bool bCame = B.Special(TEXT("Garuda the Wind Spirit")) && B.Has(B.Me().Banished, TEXT("Faith Bird"));
				B.Cast(TEXT("Special Hurricane"));
				Check(bCame && !B.My(TEXT("Garuda the Wind Spirit")) && B.My(TEXT("Battle Ox")) && B.Me().Hand.Num() == 0, TEXT("Special Hurricane destroys only Special Summoned monsters"));
			}
			{
				FCase B(Db);
				B.Hand({ TEXT("Monster Reincarnation"), TEXT("Dark Hole") }).Grave({ TEXT("Summoned Skull") }).Go();
				B.Cast(TEXT("Monster Reincarnation"));
				Check(B.Me().Hand.Num() == 1 && B.Has(B.Me().Hand, TEXT("Summoned Skull")) && B.Has(B.Me().Graveyard, TEXT("Dark Hole")), TEXT("Monster Reincarnation trades a card for a monster"));
			}
			{
				FCase B(Db);
				B.Hand({ TEXT("Miracle Fusion") }).Mine({ TEXT("Elemental Hero Avian") }).Grave({ TEXT("Elemental Hero Burstinatrix") }).Extra({ TEXT("Elemental Hero Flame Wingman") }).Go();
				B.Cast(TEXT("Miracle Fusion"));
				Check(B.My(TEXT("Elemental Hero Flame Wingman")) && B.Me().Banished.Num() == 2, TEXT("Miracle Fusion banishes its materials from field and Graveyard"));
			}
			{
				FCase B(Db);
				B.Hand({ TEXT("Dragon's Mirror") }).Mine({ TEXT("Curse of Dragon"), TEXT("Baby Dragon") }).Grave({ TEXT("Petit Dragon"), TEXT("Lesser Dragon"), TEXT("Red-Eyes B. Dragon") }).Extra({ TEXT("F.G.D.") })
					.Theirs({ TEXT("Blue-Eyes White Dragon") }).Go();
				B.Cast(TEXT("Dragon's Mirror"));
				Check(B.Is(TEXT("F.G.D."), 5000, 5000) && B.Me().Banished.Num() == 5, TEXT("Dragon's Mirror makes F.G.D. from five Dragons"));
			}
			for (const TCHAR* Attacker : { TEXT("Gemini Elf"), TEXT("Blue-Eyes White Dragon") })
			{
				FCase B(Db);
				B.Hand({ TEXT("Dragon's Mirror") }).Grave({ TEXT("Curse of Dragon"), TEXT("Baby Dragon"), TEXT("Petit Dragon"), TEXT("Lesser Dragon"), TEXT("Red-Eyes B. Dragon") }).Extra({ TEXT("F.G.D.") }).Theirs({ Attacker }).Go();
				B.Cast(TEXT("Dragon's Mirror"));
				FDuelCard* Big = B.Duel.FindMonster(B.Their(Attacker));
				Big->AtkBonus = 6000;
				B.Hit(TEXT("F.G.D."), Attacker);
				Check((B.Me().LP == 8000) == (Attacker[0] == 'G'), TEXT("F.G.D. takes battle damage from LIGHT monsters only"));
			}
			{
				FCase B(Db);
				B.Hand({ TEXT("Transcendent Wings"), TEXT("Gemini Elf"), TEXT("Battle Ox") }).Mine({ TEXT("Winged Kuriboh") }).Deck({ TEXT("Winged Kuriboh LV10") }).Theirs({ TEXT("Summoned Skull"), TEXT("Battle Ox") }).Go();
				B.Cast(TEXT("Transcendent Wings"));
				const bool bGrown = B.My(TEXT("Winged Kuriboh LV10")) && B.Me().Hand.Num() == 0 && !B.Use(TEXT("Winged Kuriboh LV10"));
				B.Answer(TEXT("Winged Kuriboh LV10"));
				Check(bGrown && !B.Their(TEXT("Summoned Skull")) && !B.Their(TEXT("Battle Ox")) && B.Foe().LP == 8000 - 2500 - 1700, TEXT("Winged Kuriboh LV10 turns the opponent's Battle Phase against them"));
			}
			{
				FCase B(Db);
				B.Hand({ TEXT("Harpies' Hunting Ground"), TEXT("Harpie Lady") }).TheirsSet({ TEXT("Mirror Force") }).Go();
				B.Cast(TEXT("Harpies' Hunting Ground"));
				B.Normal(TEXT("Harpie Lady"));
				Check(B.TheirSpells() == 0 && B.Is(TEXT("Harpie Lady"), 1500, 1600), TEXT("Harpies' Hunting Ground destroys a card when a Harpie Lady arrives"));
			}
			{
				FCase B(Db);
				B.Hand({ TEXT("Skyscraper") }).Mine({ TEXT("Elemental Hero Sparkman") }).Theirs({ TEXT("Summoned Skull") }).Go();
				B.Cast(TEXT("Skyscraper"));
				const int32 Atk = B.Atk(B.Me(), TEXT("Elemental Hero Sparkman"));
				B.Hit(TEXT("Elemental Hero Sparkman"), TEXT("Summoned Skull"));
				Check(Atk == 1600 && !B.Their(TEXT("Summoned Skull")) && B.Foe().LP == 7900, TEXT("Skyscraper lifts an attacking Elemental Hero"));
			}
		}

		void TestMonsters(UCardDatabaseSubsystem* Db, FCheck Check)
		{
			{
				FCase B(Db);
				B.Grave({ TEXT("Sinister Serpent") }).Go();
				B.PassTurn();
				Check(B.Has(B.Me().Hand, TEXT("Sinister Serpent")), TEXT("Sinister Serpent returns in the Standby Phase"));
			}
			struct FFloat { const TCHAR* Name; const TCHAR* Good; const TCHAR* Bad; };
			for (const FFloat& E : { FFloat { TEXT("UFO Turtle"), TEXT("Fireyarou"), TEXT("Garoozis") }, FFloat { TEXT("Mother Grizzly"), TEXT("Hyosube"), TEXT("7 Colored Fish") },
				FFloat { TEXT("Flying Kamakiri #1"), TEXT("Faith Bird"), TEXT("Skull Red Bird") } })
			{
				FCase B(Db);
				B.Mine({ E.Name }).Theirs({ TEXT("Summoned Skull") }).Deck({ E.Bad, E.Good }).Go();
				B.Hit(E.Name, TEXT("Summoned Skull"));
				const FDuelCard* New = B.Duel.FindMonster(B.My(E.Good));
				Check(New && New->Position == EDuelPosition::Attack && B.Has(B.Me().Deck, E.Bad), FString(E.Name) + TEXT(" calls a weak monster of its Attribute"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Birdface") }).Theirs({ TEXT("Summoned Skull") }).Deck({ TEXT("Harpie Lady") }).Go();
				B.Hit(TEXT("Birdface"), TEXT("Summoned Skull"));
				Check(B.Has(B.Me().Hand, TEXT("Harpie Lady")), TEXT("Birdface fetches a Harpie Lady"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("T.A.D.P.O.L.E.") }).Theirs({ TEXT("Silver Fang") }).Deck({ TEXT("T.A.D.P.O.L.E."), TEXT("T.A.D.P.O.L.E.") }).Go();
				B.Hit(TEXT("T.A.D.P.O.L.E."), TEXT("Silver Fang"));
				Check(B.Me().Hand.Num() == 2, TEXT("T.A.D.P.O.L.E. fetches its copies"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Poison Draw Frog") }).Hand({ TEXT("Dark Hole") }).Go();
				B.Cast(TEXT("Dark Hole"));
				Check(B.Me().Hand.Num() == 1, TEXT("Poison Draw Frog draws a card when it leaves"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Yomi Ship") }).Theirs({ TEXT("Blue-Eyes White Dragon") }).Go();
				B.Hit(TEXT("Yomi Ship"), TEXT("Blue-Eyes White Dragon"));
				Check(B.TheirCount() == 0 && B.MyCount() == 0, TEXT("Yomi Ship takes its destroyer along"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Maiden of the Aqua"), TEXT("Amphibious Bugroth MK-3"), TEXT("7 Colored Fish"), TEXT("Mermaid Knight") }).Theirs({ TEXT("Silver Fang"), TEXT("Battle Ox") }).Go();
				const bool bPlain = B.Atk(B.Me(), TEXT("7 Colored Fish")) == 1800;
				B.Hit(TEXT("Amphibious Bugroth MK-3"));
				const int32 Lp = B.Foe().LP;
				B.Hit(TEXT("Mermaid Knight"), TEXT("Silver Fang"));
				const bool bAgain = B.Duel.GetAttackTargets(B.My(TEXT("Mermaid Knight"))).Num() > 0;
				Check(bPlain && Lp == 6500 && bAgain, TEXT("Maiden of the Aqua counts as Umi for Bugroth MK-3 and Mermaid Knight"));
				FCase Dry(Db);
				Dry.Mine({ TEXT("Amphibious Bugroth MK-3"), TEXT("Mermaid Knight") }).Theirs({ TEXT("Silver Fang"), TEXT("Skull Servant") }).Go();
				const bool bDirect = Dry.Hit(TEXT("Amphibious Bugroth MK-3"));
				Dry.Hit(TEXT("Mermaid Knight"), TEXT("Silver Fang"));
				Check(!bDirect && Dry.Duel.GetAttackTargets(Dry.My(TEXT("Mermaid Knight"))).Num() == 0, TEXT("without Umi they fight like any other monster"));
			}
			for (const TCHAR* Sea : { TEXT("Umi"), TEXT("A Legendary Ocean") })
			{
				FCase B(Db);
				B.Mine({ TEXT("Levia-Dragon - Daedalus"), TEXT("Gemini Elf") }).Theirs({ TEXT("Summoned Skull") }).TheirsSet({ TEXT("Mirror Force") })
					.Hand({ Sea, TEXT("Ocean Dragon Lord - Neo-Daedalus"), TEXT("Silver Fang") }).TheirHand({ TEXT("Battle Ox") }).Go();
				const bool bEarly = B.Use(TEXT("Levia-Dragon - Daedalus"));
				B.Cast(Sea);
				B.Use(TEXT("Levia-Dragon - Daedalus")); B.Settle();
				Check(!bEarly && B.MyCount() == 1 && B.TheirCount() == 0 && B.TheirSpells() == 0 && B.My(TEXT("Levia-Dragon - Daedalus")), TEXT("Levia-Dragon - Daedalus sends Umi and clears the field"));
				const bool bTribute = B.Special(TEXT("Ocean Dragon Lord - Neo-Daedalus")) && B.Has(B.Me().Graveyard, TEXT("Levia-Dragon - Daedalus"));
				Check(bTribute && B.My(TEXT("Ocean Dragon Lord - Neo-Daedalus")), TEXT("Neo-Daedalus comes by Tributing Daedalus"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Ocean Dragon Lord - Neo-Daedalus"), TEXT("Gemini Elf") }).Theirs({ TEXT("Summoned Skull") }).TheirsSet({ TEXT("Mirror Force") })
					.Hand({ TEXT("Umi"), TEXT("Silver Fang") }).TheirHand({ TEXT("Battle Ox") }).Go();
				B.Cast(TEXT("Umi"));
				B.Use(TEXT("Ocean Dragon Lord - Neo-Daedalus")); B.Settle();
				Check(B.MyCount() == 1 && B.TheirCount() == 0 && B.TheirSpells() == 0 && B.Me().Hand.Num() == 0 && B.Foe().Hand.Num() == 0, TEXT("Neo-Daedalus empties field and hands"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Spirit of the Breeze") }).Go();
				B.PassTurn();
				Check(B.Me().LP == 10000, TEXT("Spirit of the Breeze heals in the Standby Phase"));
			}
			struct FSpirit { const TCHAR* Name; const TCHAR* Fuel; };
			for (const FSpirit& E : { FSpirit { TEXT("Spirit of Flames"), TEXT("Fireyarou") }, FSpirit { TEXT("Aqua Spirit"), TEXT("Hyosube") }, FSpirit { TEXT("Garuda the Wind Spirit"), TEXT("Faith Bird") },
				FSpirit { TEXT("Inferno"), TEXT("Fireyarou") }, FSpirit { TEXT("Silpheed"), TEXT("Faith Bird") }, FSpirit { TEXT("Fenrir"), TEXT("Hyosube") } })
			{
				const bool bTwo = FString(E.Name) == TEXT("Fenrir");
				FCase Poor(Db);
				Poor.Hand({ E.Name }).Grave({ TEXT("Gemini Elf"), TEXT("Gemini Elf") }).Go();
				const bool bWrong = Poor.Special(E.Name) || Poor.Normal(E.Name);
				FCase B(Db);
				B.Hand({ E.Name }).Grave({ E.Fuel, TEXT("Gemini Elf") });
				if (bTwo) B.Grave({ E.Fuel });
				B.Go();
				Check(!bWrong && B.Special(E.Name) && B.My(E.Name) && B.Me().Banished.Num() == (bTwo ? 2 : 1) && B.Has(B.Me().Graveyard, TEXT("Gemini Elf")), FString(E.Name) + TEXT(" comes by banishing its Attribute"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Spirit of Flames") }).Theirs({ TEXT("Gemini Elf") }).Go();
				const int32 Before = B.Atk(B.Me(), TEXT("Spirit of Flames"));
				B.Hit(TEXT("Spirit of Flames"), TEXT("Gemini Elf"));
				Check(Before == 1700 && B.Foe().LP == 7900, TEXT("Spirit of Flames gains 300 ATK in the Battle Phase"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Inferno") }).Theirs({ TEXT("Skull Servant") }).Go();
				B.Hit(TEXT("Inferno"), TEXT("Skull Servant"));
				Check(B.Foe().LP == 8000 - 800 - 1500, TEXT("Inferno burns for 1500 after a battle"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Fenrir") }).Theirs({ TEXT("Skull Servant") }).Go();
				B.Hit(TEXT("Fenrir"), TEXT("Skull Servant"));
				B.PassTurn();
				Check(B.Foe().Deck.Num() == 6, TEXT("Fenrir makes the opponent skip a draw"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Silpheed") }).Theirs({ TEXT("Summoned Skull") }).TheirHand({ TEXT("Battle Ox"), TEXT("Battle Ox") }).Go();
				B.Hit(TEXT("Silpheed"), TEXT("Summoned Skull"));
				Check(B.Foe().Hand.Num() == 1, TEXT("Silpheed costs the opponent a card"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Spear Dragon") }).TheirsUp({ TEXT("Giant Rat") }).Go();
				B.Hit(TEXT("Spear Dragon"), TEXT("Giant Rat"));
				const FDuelCard* Self = B.Duel.FindMonster(B.My(TEXT("Spear Dragon")));
				Check(B.Foe().LP == 8000 - 450 && Self && Self->Position == EDuelPosition::Defense, TEXT("Spear Dragon pierces and then defends"));
			}
			{
				FCase Alone(Db);
				Alone.Hand({ TEXT("Cave Dragon") }).Go();
				const bool bAlone = Alone.Normal(TEXT("Cave Dragon")) && Alone.Duel.GetAttackTargets(Alone.My(TEXT("Cave Dragon"))).Num() == 0 && !Alone.Hit(TEXT("Cave Dragon"));
				FCase B(Db);
				B.Hand({ TEXT("Cave Dragon") }).Mine({ TEXT("Gemini Elf") }).Go();
				const bool bCrowded = B.Normal(TEXT("Cave Dragon"));
				FCase Kin(Db);
				Kin.Mine({ TEXT("Cave Dragon"), TEXT("Baby Dragon") }).Go();
				Check(bAlone && !bCrowded && Kin.Hit(TEXT("Cave Dragon")) && Kin.Foe().LP == 6000, TEXT("Cave Dragon needs an empty field to come and a Dragon to fight"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Gray Wing") }).Hand({ TEXT("Gemini Elf") }).Go();
				B.Use(TEXT("Gray Wing")); B.Settle();
				B.Hit(TEXT("Gray Wing")); B.Hit(TEXT("Gray Wing"));
				Check(B.Me().Hand.Num() == 0 && B.Foe().LP == 5400 && !B.Hit(TEXT("Gray Wing")), TEXT("Gray Wing discards a card to attack twice"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Kaiser Glider") }).Theirs({ TEXT("Red-Eyes B. Dragon"), TEXT("Gemini Elf") }).Hand({ TEXT("Dark Hole") }).Go();
				B.Hit(TEXT("Kaiser Glider"), TEXT("Red-Eyes B. Dragon"));
				Check(B.My(TEXT("Kaiser Glider")) && !B.Their(TEXT("Red-Eyes B. Dragon")), TEXT("Kaiser Glider survives a draw in battle"));
				FCase C(Db);
				C.Mine({ TEXT("Kaiser Glider") }).Theirs({ TEXT("Blue-Eyes White Dragon"), TEXT("Gemini Elf") }).Go();
				C.Hit(TEXT("Kaiser Glider"), TEXT("Blue-Eyes White Dragon"));
				Check(C.Has(C.Me().Graveyard, TEXT("Kaiser Glider")) && C.TheirCount() == 1 && C.Foe().Hand.Num() == 1, TEXT("Kaiser Glider returns a monster when it falls"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Gora Turtle"), TEXT("Gemini Elf"), TEXT("7 Colored Fish") }).Go();
				B.Duel.EnterBattlePhase(); B.Settle();
				Check(B.Duel.GetAttackTargets(B.My(TEXT("Gemini Elf"))).Num() == 0 && B.Hit(TEXT("7 Colored Fish")), TEXT("Gora Turtle stops monsters with 1900 ATK or more"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Sasuke Samurai") }).TheirsDown({ TEXT("Giant Soldier of Stone") }).Go();
				B.Hit(TEXT("Sasuke Samurai"), TEXT("Giant Soldier of Stone"));
				Check(B.TheirCount() == 0 && B.Me().LP == 8000, TEXT("Sasuke Samurai cuts down a hidden monster"));
			}
			{
				FCase B(Db);
				B.Hand({ TEXT("Granadora"), TEXT("Dark Hole") }).Go();
				B.Normal(TEXT("Granadora"));
				const int32 Lp = B.Me().LP;
				B.Cast(TEXT("Dark Hole"));
				Check(Lp == 9000 && B.Me().LP == 7000, TEXT("Granadora gives 1000 and later takes 2000 Life Points"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("The Thing in the Crater") }).Hand({ TEXT("Dark Hole"), TEXT("Flame Cerebrus") }).Go();
				B.Cast(TEXT("Dark Hole"));
				Check(B.My(TEXT("Flame Cerebrus")), TEXT("The Thing in the Crater makes way for a Pyro monster"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Lady Ninja Yae") }).Hand({ TEXT("Faith Bird"), TEXT("Gemini Elf") }).TheirsSet({ TEXT("Mirror Force"), TEXT("Trap Hole") }).Go();
				B.Use(TEXT("Lady Ninja Yae")); B.Settle();
				Check(B.Has(B.Me().Graveyard, TEXT("Faith Bird")) && B.TheirSpells() == 0 && B.Foe().Hand.Num() == 2, TEXT("Lady Ninja Yae discards a WIND monster to clear Spells and Traps"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Winged Kuriboh"), TEXT("Gemini Elf") }).Theirs({ TEXT("Silver Fang"), TEXT("Summoned Skull") }).Go();
				B.Hit(TEXT("Winged Kuriboh"), TEXT("Silver Fang"));
				const int32 Lp = B.Me().LP;
				B.Hit(TEXT("Gemini Elf"), TEXT("Summoned Skull"));
				Check(Lp == 7100 && B.Me().LP == 7100, TEXT("Winged Kuriboh stops battle damage for the rest of the turn"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Aqua Spirit") }).TheirsUp({ TEXT("Gemini Elf") }).Go();
				B.PassTurn();
				const FDuelCard* Elf = B.Duel.FindMonster(B.Their(TEXT("Gemini Elf")));
				Check(Elf && Elf->Position == EDuelPosition::Attack, TEXT("Aqua Spirit turns a monster in the opponent's Standby Phase"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Garuda the Wind Spirit") }).TheirsUp({ TEXT("Giant Soldier of Stone") }).Go();
				B.PassTurn();
				const FDuelCard* Stone = B.Duel.FindMonster(B.Their(TEXT("Giant Soldier of Stone")));
				Check(Stone && Stone->Position == EDuelPosition::Attack, TEXT("Garuda the Wind Spirit turns a monster in the opponent's End Phase"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Maryokutai") }).TheirHand({ TEXT("Raigeki") }).Go();
				const bool bDone = B.Answer(TEXT("Maryokutai"));
				Check(bDone && B.Has(B.Foe().Graveyard, TEXT("Raigeki")) && B.Has(B.Me().Graveyard, TEXT("Maryokutai")), TEXT("Maryokutai is Tributed to stop a Spell"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("A-Team: Trap Disposal Unit"), TEXT("Gemini Elf") }).Theirs({ TEXT("Silver Fang") }).TheirsSet({ TEXT("Mirror Force") }).Go();
				FString E;
				B.Duel.EnterBattlePhase(); B.Settle();
				B.Duel.Attack(B.My(TEXT("Gemini Elf")), B.Their(TEXT("Silver Fang")), E);
				B.Pick({ B.My(TEXT("A-Team: Trap Disposal Unit")) }); B.Settle();
				Check(B.My(TEXT("Gemini Elf")) && !B.Their(TEXT("Silver Fang")) && B.Has(B.Me().Graveyard, TEXT("A-Team: Trap Disposal Unit")), TEXT("A-Team: Trap Disposal Unit is Tributed to stop a Trap"));
			}
		}

		/** Where the card says "select" or "you can", the player decides. */
		void TestChoices(UCardDatabaseSubsystem* Db, FCheck Check)
		{
			const auto Decline = [](FCase& B)
			{
				FString E;
				const FDuelChoiceRequest* R = B.Duel.GetPendingChoice();
				const bool b = R && B.Duel.CancelChoice(R->RequestId, E);
				B.Settle();
				return b;
			};
			for (const bool bTake : { true, false })
			{
				FCase B(Db);
				B.Mine({ TEXT("UFO Turtle") }).Theirs({ TEXT("Summoned Skull") }).Deck({ TEXT("Fireyarou"), TEXT("Fire Eye") }).Go();
				FString E;
				B.Duel.EnterBattlePhase(); B.Settle();
				B.Duel.Attack(B.My(TEXT("UFO Turtle")), B.Their(TEXT("Summoned Skull")), E);
				const bool bAsked = bTake ? B.Pick({ B.Find(B.Me().Deck, TEXT("Fire Eye")) }) : Decline(B);
				B.Settle();
				Check(bAsked && (B.My(TEXT("Fire Eye")) != 0) == bTake && B.MyCount() == (bTake ? 1 : 0), TEXT("UFO Turtle lets the player choose, or decline"));
			}
			{
				FCase B(Db);
				B.MineDown({ TEXT("Magician of Faith") }).Grave({ TEXT("Raigeki"), TEXT("Upstart Goblin") }).Go();
				B.Flip(TEXT("Magician of Faith"));
				Check(B.Pick({ B.Find(B.Me().Graveyard, TEXT("Upstart Goblin")) }) && B.Has(B.Me().Hand, TEXT("Upstart Goblin")), TEXT("Magician of Faith returns the chosen Spell"));
			}
			{
				FCase B(Db);
				B.MineDown({ TEXT("Penguin Soldier") }).Theirs({ TEXT("Gemini Elf"), TEXT("Battle Ox") }).Go();
				B.Flip(TEXT("Penguin Soldier"));
				Check(B.Pick({ B.Their(TEXT("Gemini Elf")) }) && B.TheirCount() == 1, TEXT("Penguin Soldier may return a single monster"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Kaiser Glider") }).Theirs({ TEXT("Blue-Eyes White Dragon"), TEXT("Gemini Elf") }).Go();
				FString E;
				B.Duel.EnterBattlePhase(); B.Settle();
				B.Duel.Attack(B.My(TEXT("Kaiser Glider")), B.Their(TEXT("Blue-Eyes White Dragon")), E);
				Check(B.Pick({ B.Their(TEXT("Gemini Elf")) }) && B.Has(B.Foe().Hand, TEXT("Gemini Elf")), TEXT("Kaiser Glider returns the chosen monster"));
			}
			for (const bool bUse : { true, false })
			{
				FCase B(Db);
				B.MineSet({ TEXT("Hero Signal") }).Mine({ TEXT("Skull Servant") }).Theirs({ TEXT("Summoned Skull") }).Hand({ TEXT("Elemental Hero Avian") }).Deck({ TEXT("Elemental Hero Clayman") }).Go();
				FString E;
				B.Duel.EnterBattlePhase(); B.Settle();
				B.Duel.Attack(B.My(TEXT("Skull Servant")), B.Their(TEXT("Summoned Skull")), E);
				const bool bAsked = bUse ? B.Pick({ B.Find(B.Me().Hand, TEXT("Elemental Hero Avian")) }) : Decline(B);
				Check(bAsked && (bUse ? B.My(TEXT("Elemental Hero Avian")) && B.MySpells() == 0 : B.MyCount() == 0 && B.MySpells() == 1), TEXT("Hero Signal asks before it is activated"));
			}
			{
				FCase B(Db);
				B.MineSet({ TEXT("Hero Signal") }).Mine({ TEXT("Skull Servant") }).Theirs({ TEXT("Jinzo") }).Deck({ TEXT("Elemental Hero Clayman") }).Go();
				B.Hit(TEXT("Skull Servant"), TEXT("Jinzo"));
				Check(B.MyCount() == 0 && B.MySpells() == 1, TEXT("Hero Signal stays silent while Jinzo is on the field"));
			}
			{
				FCase B(Db);
				B.Put(EDuelOwner::Player, TEXT("Backfire"), EDuelZone::SpellTrap);
				B.Mine({ TEXT("Fireyarou") }).Theirs({ TEXT("Jinzo") }).Go();
				B.Hit(TEXT("Fireyarou"), TEXT("Jinzo"));
				Check(B.Foe().LP == 8000, TEXT("Backfire does nothing while Jinzo is on the field"));
			}
			{
				FCase B(Db);
				B.MineSet({ TEXT("Hero Signal") }).Mine({ TEXT("Skull Servant") }).Theirs({ TEXT("Ancient Gear Beast") }).Deck({ TEXT("Elemental Hero Clayman") }).Go();
				B.Hit(TEXT("Skull Servant"), TEXT("Ancient Gear Beast"));
				Check(B.My(TEXT("Elemental Hero Clayman")), TEXT("Ancient Gear Beast negates its victim, not Hero Signal"));
			}
			{
				FCase B(Db);
				B.Mine({ TEXT("Harpie Lady") }).Hand({ TEXT("Elegant Egotist") }).Deck({ TEXT("Harpie Lady"), TEXT("Harpie Lady Sisters") }).Go();
				FString E;
				B.Duel.ActivateSpell(B.Find(B.Me().Hand, TEXT("Elegant Egotist")), E);
				Check(B.Pick({ B.Find(B.Me().Deck, TEXT("Harpie Lady")) }) && B.Find(B.Me().Monsters, TEXT("Harpie Lady"), 1), TEXT("Elegant Egotist lets the player choose"));
			}
			{
				FCase B(Db);
				B.Put(EDuelOwner::Player, TEXT("Harpies' Hunting Ground"), EDuelZone::Field);
				B.Hand({ TEXT("Harpie Lady") }).TheirsSet({ TEXT("Mirror Force"), TEXT("Dark Hole") }).Go();
				FString E;
				B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Harpie Lady")), {}, false, E);
				Check(B.Pick({ B.Find(B.Foe().Spells, TEXT("Dark Hole")) }) && B.Has(B.Foe().Spells, TEXT("Mirror Force")) && B.TheirSpells() == 1, TEXT("Harpies' Hunting Ground destroys the chosen card"));
			}
			{
				FCase B(Db);
				B.Put(EDuelOwner::Player, TEXT("Harpies' Hunting Ground"), EDuelZone::Field);
				B.Hand({ TEXT("Harpie Lady") }).Go();
				B.Normal(TEXT("Harpie Lady"));
				Check(!B.Me().Field.IsValid(), TEXT("Harpies' Hunting Ground destroys itself when there is nothing else"));
			}
			// The same effects when the monster is the one that was attacked.
			struct FGuard { const TCHAR* Name; int32 Burn; };
			for (const FGuard& G : { FGuard { TEXT("Inferno"), 1500 }, FGuard { TEXT("Elemental Hero Flame Wingman"), 300 }, FGuard { TEXT("Fenrir"), 0 } })
			{
				FCase B(Db);
				B.Mine({ TEXT("Skull Servant") }).Theirs({ G.Name }).Go();
				const int32 Battle = B.Atk(B.Foe(), G.Name) - 300;
				B.Hit(TEXT("Skull Servant"), G.Name);
				Check(B.Me().LP == 8000 - Battle - G.Burn && B.Me().SkipDraws == (G.Burn == 0 ? 1 : 0), FString(G.Name) + TEXT(" also has its effect when it was attacked"));
			}
		}

		void TestTraps(UCardDatabaseSubsystem* Db, FCheck Check)
		{
			{
				FCase B(Db);
				B.TheirsSet({ TEXT("Good Goblin Housekeeping") }).TheirHand({ TEXT("Magic Jammer"), TEXT("Trap Hole") }).Go();
				B.PassTurn(); B.PassTurn();
				int32 Shown = 0, Returned = 0;
				for (const FDuelVisualEvent& Event : B.Duel.GetVisualEvents())
				{
					if (Event.Type != EDuelVisualEventType::Return || Event.Text != TEXT("DECK BOTTOM")) continue;
					++Returned;
					if (!Event.bFaceDown) ++Shown;
				}
				Check(Returned > 0 && Shown == 0, TEXT("a card the opponent puts back from the hand stays secret"));
			}
			{
				FCase B(Db);
				B.MineSet({ TEXT("Negate Attack") }).Theirs({ TEXT("Summoned Skull"), TEXT("Battle Ox") }).Go();
				Check(B.Answer(TEXT("Negate Attack")) && B.Me().LP == 8000 && B.TheirCount() >= 2, TEXT("Negate Attack ends the Battle Phase"));
			}
			{
				FCase B(Db);
				B.MineSet({ TEXT("Magic Cylinder") }).Theirs({ TEXT("Summoned Skull") }).Go();
				Check(B.Answer(TEXT("Magic Cylinder")) && B.Me().LP == 8000 && B.Foe().LP == 5500 && B.Their(TEXT("Summoned Skull")), TEXT("Magic Cylinder returns the attack as damage"));
			}
			{
				FCase B(Db);
				B.MineSet({ TEXT("Trap Hole") }).TheirHand({ TEXT("Gemini Elf") }).Go();
				Check(B.Answer(TEXT("Trap Hole")) && B.Has(B.Foe().Graveyard, TEXT("Gemini Elf")), TEXT("Trap Hole swallows a summoned monster"));
			}
			{
				FCase B(Db);
				B.MineSet({ TEXT("White Hole") }).Mine({ TEXT("Blue-Eyes White Dragon"), TEXT("Summoned Skull") }).Theirs({ TEXT("Skull Servant") }).TheirHand({ TEXT("Dark Hole") }).Go();
				Check(B.Answer(TEXT("White Hole")) && B.MyCount() == 2 && !B.Their(TEXT("Skull Servant")), TEXT("White Hole saves your monsters from Dark Hole"));
			}
			{
				FCase B(Db);
				B.MineSet({ TEXT("Anti Raigeki") }).Mine({ TEXT("Blue-Eyes White Dragon"), TEXT("Summoned Skull") }).Theirs({ TEXT("Skull Servant") }).TheirHand({ TEXT("Raigeki") }).Go();
				Check(B.Answer(TEXT("Anti Raigeki")) && B.MyCount() == 2 && !B.Their(TEXT("Skull Servant")), TEXT("Anti Raigeki turns Raigeki around"));
			}
			{
				FCase B(Db);
				B.MineSet({ TEXT("Gryphon Wing"), TEXT("Trap Hole") }).TheirsSet({ TEXT("Mirror Force") }).TheirHand({ TEXT("Harpie's Feather Duster") }).Go();
				Check(B.Answer(TEXT("Gryphon Wing")) && B.Has(B.Me().Spells, TEXT("Trap Hole")) && B.TheirSpells() == 0, TEXT("Gryphon Wing turns Harpie's Feather Duster around"));
			}
			{
				FCase B(Db);
				B.MineSet({ TEXT("Call of the Grave") }).Grave({ TEXT("Blue-Eyes White Dragon") }).TheirHand({ TEXT("Monster Reborn") }).Go();
				Check(B.Answer(TEXT("Call of the Grave")) && B.Has(B.Me().Graveyard, TEXT("Blue-Eyes White Dragon")) && B.Has(B.Foe().Graveyard, TEXT("Monster Reborn")), TEXT("Call of the Grave stops Monster Reborn"));
			}
			for (const bool bSet : { true, false })
			{
				FCase B(Db);
				if (bSet) B.MineSet({ TEXT("Jar Robber") }); else B.Hand({ TEXT("Jar Robber") });
				B.TheirHand({ TEXT("Pot of Greed") }).Go();
				const bool bDone = B.Answer(TEXT("Jar Robber"));
				Check(bSet ? bDone && B.Foe().Deck.Num() == 5 && B.Has(B.Me().Graveyard, TEXT("Jar Robber")) : !bDone, TEXT("Jar Robber steals Pot of Greed, but only when it was Set"));
			}
			{
				FCase B(Db);
				B.MineSet({ TEXT("Anti-Spell") }).Mine({ TEXT("Blast Magician") }).TheirHand({ TEXT("Raigeki") }).Go();
				B.Duel.GetEffectRuntime()->AddCounter(B.My(TEXT("Blast Magician")), TEXT("spell"), 2, 20);
				Check(B.Answer(TEXT("Anti-Spell")) && B.My(TEXT("Blast Magician")) && B.Has(B.Foe().Graveyard, TEXT("Raigeki"))
					&& B.Duel.GetEffectRuntime()->CountSideCounters(EDuelOwner::Player, TEXT("spell")) < 2, TEXT("Anti-Spell spends two Spell Counters to stop a Spell"));
				FCase None(Db);
				None.MineSet({ TEXT("Anti-Spell") }).Mine({ TEXT("Gemini Elf") }).TheirHand({ TEXT("Raigeki") }).Go();
				Check(!None.Answer(TEXT("Anti-Spell")), TEXT("Anti-Spell needs its Spell Counters"));
			}
			{
				FCase B(Db);
				B.MineSet({ TEXT("Armor Break") }).Mine({ TEXT("Battle Ox") }).Theirs({ TEXT("Gemini Elf") }).TheirHand({ TEXT("Axe of Despair") }).Go();
				Check(B.Answer(TEXT("Armor Break")) && B.Has(B.Foe().Graveyard, TEXT("Axe of Despair")), TEXT("Armor Break stops an Equip Spell"));
			}
			{
				FCase B(Db);
				B.MineSet({ TEXT("Spell-Stopping Statute") }).Mine({ TEXT("Blue-Eyes White Dragon") }).TheirHand({ TEXT("Messenger of Peace") }).Go();
				Check(B.Answer(TEXT("Spell-Stopping Statute")) && B.Has(B.Foe().Graveyard, TEXT("Messenger of Peace")), TEXT("Spell-Stopping Statute stops a Continuous Spell"));
			}
			{
				FCase B(Db);
				B.MineSet({ TEXT("Trap Jammer") }).Mine({ TEXT("Gemini Elf") }).Theirs({ TEXT("Silver Fang") }).TheirsSet({ TEXT("Mirror Force") }).Go();
				FString E;
				B.Duel.EnterBattlePhase(); B.Settle();
				B.Duel.Attack(B.My(TEXT("Gemini Elf")), B.Their(TEXT("Silver Fang")), E);
				const bool bOffered = B.Pick({ B.Find(B.Me().Spells, TEXT("Trap Jammer")) }); B.Settle();
				Check(bOffered && B.My(TEXT("Gemini Elf")) && !B.Their(TEXT("Silver Fang")) && B.TheirSpells() == 0, TEXT("Trap Jammer stops a Trap in the Battle Phase"));
			}
			for (const TCHAR* Drawn : { TEXT("Blue-Eyes White Dragon"), TEXT("Dark Hole") })
			{
				FCase B(Db);
				B.MineSet({ TEXT("A Hero Emerges") }).Hand({ Drawn }).Theirs({ TEXT("Summoned Skull") }).Go();
				const bool bDone = B.Answer(TEXT("A Hero Emerges"));
				Check(bDone && (Drawn[0] == 'B' ? B.My(Drawn) != 0 : B.Has(B.Me().Graveyard, Drawn)), TEXT("A Hero Emerges reveals a random card from the hand"));
			}
			{
				FCase B(Db);
				B.Put(EDuelOwner::Player, TEXT("Backfire"), EDuelZone::SpellTrap);
				B.Mine({ TEXT("Fireyarou"), TEXT("Gemini Elf") }).Hand({ TEXT("Dark Hole") }).Go();
				B.Cast(TEXT("Dark Hole"));
				Check(B.Foe().LP == 7500, TEXT("Backfire burns 500 per fallen FIRE monster"));
			}
			{
				FCase B(Db);
				B.MineSet({ TEXT("Hero Signal") }).Mine({ TEXT("Skull Servant") }).Theirs({ TEXT("Summoned Skull") }).Deck({ TEXT("Elemental Hero Clayman") }).Go();
				B.PassTurn();
				Check(B.Has(B.Me().Graveyard, TEXT("Hero Signal")) && B.Has(B.Me().Graveyard, TEXT("Skull Servant")) && !B.Has(B.Me().Deck, TEXT("Elemental Hero Clayman")), TEXT("Hero Signal calls an Elemental Hero"));
			}
			{
				FCase B(Db);
				B.MineSet({ TEXT("Spiritual Water Art - Aoi") }).Mine({ TEXT("Hyosube") }).TheirHand({ TEXT("Gemini Elf"), TEXT("Raigeki") }).Go();
				FString E;
				B.Duel.ActivateSetTrap(B.Find(B.Me().Spells, TEXT("Spiritual Water Art - Aoi")), E);
				for (int32 I = 0; I < 3 && B.Duel.HasPendingChoice(); ++I) if (!B.Pick({ B.Find(B.Foe().Hand, TEXT("Raigeki")) })) B.Duel.AutoAnswerPendingChoice();
				Check(B.MyCount() == 0 && B.Has(B.Foe().Graveyard, TEXT("Raigeki")) && B.Foe().Hand.Num() == 1, TEXT("Spiritual Water Art - Aoi picks a card from the opponent's hand"));
			}
			{
				FCase B(Db);
				B.MineSet({ TEXT("Spiritual Wind Art - Miyabi") }).Mine({ TEXT("Faith Bird") }).Theirs({ TEXT("Blue-Eyes White Dragon") }).Go();
				B.Spring(TEXT("Spiritual Wind Art - Miyabi"));
				Check(B.MyCount() == 0 && B.TheirCount() == 0 && B.Foe().Deck.Num() == 7 && B.Foe().Deck[0].Data.Name == TEXT("Blue-Eyes White Dragon"), TEXT("Spiritual Wind Art - Miyabi puts a card at the bottom of the Deck"));
			}
			{
				FCase B(Db);
				B.MineSet({ TEXT("Royal Surrender") }).Mine({ TEXT("Blue-Eyes White Dragon") }).TheirsSet({ TEXT("Gravity Bind") }).Go();
				FString E;
				B.Duel.EnterBattlePhase();
				bool bDone = B.Pick({ B.Find(B.Me().Spells, TEXT("Royal Surrender")) });
				B.Settle();
				if (!bDone) { B.Duel.Attack(B.My(TEXT("Blue-Eyes White Dragon")), 0, E); bDone = B.Pick({ B.Find(B.Me().Spells, TEXT("Royal Surrender")) }); B.Settle(); }
				if (!bDone) bDone = B.Answer(TEXT("Royal Surrender"));
				Check(bDone && B.Has(B.Foe().Graveyard, TEXT("Gravity Bind")), TEXT("Royal Surrender stops a Continuous Trap"));
			}
		}
	}

	void TestEngineCards(UCardDatabaseSubsystem* Db, TFunctionRef<void(bool, const FString&)> Check)
	{
		TestStats(Db, Check);
		TestFlips(Db, Check);
		TestSpells(Db, Check);
		TestMonsters(Db, Check);
		TestChoices(Db, Check);
		TestTraps(Db, Check);
	}
}
