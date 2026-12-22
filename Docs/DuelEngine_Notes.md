# Duel Engine Notes — Rules Architecture Pass (A04)

Status: implemented and used by every duel in the game. The engine also builds
without Unreal: `python -m unittest Tools.tests.test_duel_engine` compiles the
shipped sources against small stand-ins and runs every self-test below.

## Files

| File | Purpose |
| --- | --- |
| `Public/DADuelRules.h` | Plain value types: choices, chain links, timing rules, deck validation, scenarios, ante, result stats. No UObject dependency. |
| `Public/DADuelEngine.h` / `Private/DADuelEngine.cpp` | Engine integration and public API. |
| `Public/DADuelRulesSelfTest.h` / `Private/DADuelRulesSelfTest.cpp` | `-DADuelRulesSelfTest` / `da.DuelRulesSelfTest`. |
| `Docs/DuelEngine_Notes.md` | This document. |

## Choice / targeting model

`FDuelChoiceRequest` describes one rules question:

- `Type` (`EDuelChoiceType`): card/cards/zone/yes-no/chain response/ante/generic.
- `Prompt`, `Options` (`FDuelChoiceOption`), `MinSelections`, `MaxSelections`.
- `SourceCardUid` / `SourceCardId` — the effect asking.
- `Side` — who must answer.
- `TargetZone` — hint for targeting UI.
- `DefaultOptionIds` — sensible AI/default answer.
- `bCancellable` — whether `CancelChoice` is legal.

`FDuelChoiceOption` carries `Id`, `Label`, `CardUid`, `CardId`, `Zone`,
`ZoneIndex`, `bEnabled` and `DisabledReason`. Disabled options are visible to
the UI but cannot be submitted.

### Flow

1. An effect calls `RequestChoice(Request, OnResolved)`.
2. If `Request.Side == Opponent` (and `bAutoAnswerAiChoices`, default true), the
   engine answers immediately with `DefaultOptionIds` (or the first enabled
   option up to `MinSelections`) and invokes the callback. The choice never
   reaches the queue.
3. Otherwise the request is queued. `GetPendingChoice()` / `GetPendingChoices()`
   expose it. While a choice is pending, `CanPlayerAct()` is false and
   `GetHandActions`/`GetMonsterActions`/`GetSpellTrapActions` return empty; the
   UI should present the prompt instead of the board actions.
4. The UI calls `AnswerChoice(RequestId, OptionIds, Error)` (or
   `AutoAnswerPendingChoice`). The callback runs, the queue advances, and the
   duel continues.
5. `CancelChoice` is only legal for `bCancellable` requests; the callback
   receives an empty option list to signal cancellation.

Request ids are engine-assigned when `RequestId <= 0`. Only the head of the
queue can be answered. `ClearPendingChoices()` is a debug/reset helper; the
queue is also cleared when the duel ends.

Player-side targeting is player-chosen. Data-script targets already route
through `FDuelChoiceRequest`; the legacy name handlers now do too, through
`ChooseCardsFor` / `DiscardChosen`: Book of Moon, Snatch Steal, Tribute to the
Doomed (discard and target), Premature Burial, Autonomous Action Unit, Call of
the Haunted, Monster Reincarnation, Salvage, Nobleman of Extermination,
Graceful Charity / Special Hurricane / Transcendent Wings discards, Magic
Jammer's discard, the Spiritual Arts' Tribute (and Aoi's / Miyabi's target),
Man-Eater Bug and Hane-Hane / Gale Lizard. A choice with exactly as many
candidates as picks needs no question. The AI answers with the legacy
heuristic, which is also every request's `DefaultOptionIds`, so auto-answered
duels (self-tests, puzzle replays) resolve exactly as before.

`RequestOptionalTrigger(Card, Prompt, bDefaultYes, Callback)` is a convenience
wrapper that queues a Yes/No prompt (`Activate` / `Do not activate`) for the
player. A05 should use it for "you may" player triggers; for opponent-side
optional triggers, build an `FDuelChoiceRequest` with `Side = Opponent`.

### Duel-board choice UI

`FDADuelUI` now presents the head of the player choice queue as an in-duel
panel. Single-card choices submit on click; multi-card choices toggle and use
`CONFIRM`. Disabled options are visible with their reason, and long option
lists page eight at a time. The panel is drawn above the board and every board
action/keyboard shortcut is suspended while a choice is pending.

When an option carries a `CardUid`, the matching card on the board (or in hand)
gets a cyan target border and can be clicked directly. This is the primary way
to resolve Equip Spell targets and other card choices; clicking the card is
equivalent to clicking its row in the panel. Option rows include the monster /
Spell & Trap zone number (`Z1`-`Z5`), so duplicate names remain distinguishable.
Press `Esc` to cancel when the request is cancellable, `Enter` to confirm a
multi-select, and `1`-`8` to pick the visible options. The presentation reel is
held while a choice is open, so card flights and banners cannot drift under the
target frames; queued beats resume after the answer. A response window
(`ChainResponse`, titled "YOUR RESPONSE") is the exception: the attack, summon
or activation it answers plays first and the panel appears once the reel is
idle (at most ~3 s; `Space` skips). `Esc` passes a response window.

Legacy Equip Spells (Black Pendant, United We Stand, etc.) now queue an engine
choice instead of auto-equipping the strongest monster. Both legacy and
data-script Equip Spells may equip any face-up monster on the field (either
side); the option labels say `Your` / `Opp.` and the default answer (and the
AI's pick) is the caster's own strongest monster. `CanActivateSpellCard`
rejects an Equip Spell when no face-up target exists. The equip card shows an `EQ` badge while attached and the
card-detail panel names its target. If the chosen monster leaves the field
before the choice resolves, the Equip Spell is destroyed instead of lingering
face-up without a target.

One-shot Spells and Traps that queue a target choice stay face-up until the
choice is answered. `CleanupResolvedChainCard` and the trap activation path
defer their Graveyard move through `FlushPendingActivationCleanup`, which runs
after `AnswerChoice` / `CancelChoice` drains the queue. This prevents the
source card from disappearing while its target is still being chosen.

## Chain stack

`FDuelChainLink` fields: `LinkIndex` (1-based, engine-assigned), `CardUid`,
`CardId`, `Controller`, `Speed`, `EffectId`, `LinkType`, `Label`,
`TargetUids`, `bNegated`, `bResolved`, `bCardEffect`.

- `StartChain(Link, Error)` creates link 1. Returns `0` on failure.
- `AddChainLink(Link, Error)` appends a response. With
  `bEnforceChainSpellSpeeds` (default true), a new link must be at least as fast
  as the current top link; only Spell Speed 3 can respond to a Speed 3 link.
- `NegateChainLink(LinkIndex, Error)` flags a link. A negated link still counts
  for chain order but does not execute.
- `ResolveChain(Error)` resolves **last link first**, appends each link to
  `GetLastResolvedChain()` in resolution order, appends card uids to
  `GetResolvedChainOrder()`, then empties the open chain.
- Link resolution:
  - `bCardEffect == true` and `EffectId == 0`: look up the card and call the
    legacy `ResolveSpell` / `ResolveTrap`.
  - `EffectId != 0`: call the optional `SetChainEffectResolver` callback
    (A05 hook). Without a callback the engine only logs that the effect id
    resolved. Set `bCardEffect = false` for script-only links so the legacy
    card resolver does not also run.
  - `bCardEffect == true` non-continuous Spells/Traps are moved to the
    Graveyard after resolution. Continuous/Equip/Field cards stay.
  - A negated link is skipped but is not automatically moved to the Graveyard;
    the negating effect (A05/A09) owns that cleanup.
- `ActivateCounterTrapResponse(TrapUid, TargetLinkNumber, Error)` is the
  scaffolding entry point for a Counter Trap response: validates a set Counter
  Trap, adds a Speed 3 link and negates the target link. It does not yet run the
  counter card's own effect; A05 supplies that via `EffectId`.
- Callers must place a Spell/Trap in its zone before adding a card-effect chain
  link; `ResolveChain` resolves the printed effect but does not move a card from
  the hand to the field.

The legacy automatic Trap flow does not create chain links; with player
response windows on (below) it only runs for the AI's own Traps.
`SetChainEffectResolver` is cleared when a new duel starts; install it after
`Start`/`StartScenario`.

## Activation windows and timing

Public queries:

- `GetCurrentTimingWindow()` — `Main1`, `Main2`, `Battle`, or `None` (duel over).
- `GetActivationRule(Card)` / `GetActivationMode(Card)` — per-card override or
  inferred default.
- `IsActivationLegal(Card, Window, Reason)` — pure timing/type check.
- `GetSpellSpeed(Card)` — Speed 1 normal, 2 Quick-Play/Trap, 3 Counter Trap.
- `SetActivationRule(CardId, Rule)` — override mode, source zones, quick effect,
  counter-trap flag, speed and allowed windows.
- `SetEnforceActivationTiming(bool)` — default **false**. When false, the old
  activation paths do not consult the timing layer. When true,
  `CanActivateSpellCard`, `ActivateSpell`, `ActivateSetTrap`,
  `ActivateQuickPlayFromHand`, `ActivateSetSpell` and `ActivateMonsterEffect`
  consult it.
- `SetLegacyAutomaticTraps(bool)` — default **true**. Automatic trap selection
  (`PickAttackTrap`, `TriggerSummonTraps`) still resolves immediately; when the
  timing layer is enforced and this flag is false, those picks are filtered
  through `IsActivationLegal` for the response window and manual-mode cards are
  skipped.

Default timing rules:

- Normal Spell: Main 1 / Main 2 only.
- Quick-Play Spell: Main 1 / Main 2 / Battle, Standby / End Phase (Set only on
  the opponent's turn), or as a chain response.
- Normal/Continuous Trap: Main phases, Battle Phase, Standby / End Phase, or
  response windows.
- Counter Trap: response windows only.
- Monster effect: Main phases; a rule with `bQuickEffect` may also use Battle
  and response windows.
- Damage Step: Counter Traps in a chain, cards whose effect only changes ATK or
  DEF (`FDAEffectRuntime::IsBattleTrick`), and rules that list `DamageStep` or
  `Any`.

The existing activation functions still perform their own zone/legality checks
(hand vs Set, empty Spell & Trap Zone, Trap set turn). The timing layer is
additive and does not replace those checks.

Quick-Play support added in this pass:

- `SetSpellTrap` accepts Traps and every Spell except Field Spells, and `GetHandActions` offers it. A Set Normal,
  Continuous, Equip or Ritual Spell can be activated in a Main Phase of its controller's turn, also in the turn it was
  Set (`ActivateSetSpell`); a Set Quick-Play Spell and a Trap wait until the next turn.
- `ActivateQuickPlayFromHand(Uid, Error)` activates a Quick-Play Spell from the
  hand during Main 1, Main 2 or Battle (timing check applies).
- `ActivateSetSpell(Uid, Error)` activates a face-down Quick-Play Spell on the
  player's field.
- `GetSpellTrapActions` returns an activation action for a Set Quick-Play.
- The board's Set-card button covers both kinds: `ActivateSetTrap` forwards a
  Set Quick-Play to `ActivateSetSpell`, and `ActivateSpell` forwards a hand
  Quick-Play during the Battle Phase to `ActivateQuickPlayFromHand`.
- Set cards and hand Quick-Plays are usable in the player's Battle Phase as well
  as the Main Phases (`GetSpellTrapActions` / `GetHandActions`).
- `HasActivationRequirements` re-runs card conditions before a Set card is
  offered or activated: the legacy names (Call of the Haunted, Spiritual Arts,
  Book of Moon) and, for scripted cards, `FDAEffectRuntime::CanActivateScriptNow`
  (condition, target candidates and payable costs of an `on_activate` script).
- Normal Traps whose script runs `on_activate` (Compulsory Evacuation Device,
  Raigeki Break, Jar of Greed, ...) are manual Traps (`IsManualTrapCard`), so
  their controller can activate them; previously nothing activated them.

## Player response windows

Interactive duels never resolve the player's Set Traps / Quick-Play Spells on an
AI heuristic. `SetPlayerResponseWindows(bool)` (default **true**) turns this on;
`UsesPlayerResponseWindows()` is true while it is on and
`bAutoAnswerAllChoices` is off, so self-tests and puzzle replays keep the legacy
automatic flow unchanged.

Whenever the player holds a card that could legally respond, the engine queues
an `EDuelChoiceType::ChainResponse` request (`Context = "response_window"`):

| Moment | Offered |
| --- | --- |
| Opponent declares an attack | Mirror Force, Magic Cylinder, Negate Attack, A Hero Emerges, event Traps (Sakuretsu Armor, Dark Mirror Force, ...), Winged Kuriboh LV10, any legal Set card |
| Opponent summons | Trap Hole (Normal/Flip, 1000+ ATK), Torrential Tribute, event Traps (Bottomless Trap Hole, ...), any legal Set card |
| Opponent activates a Spell | Magic Jammer (the player picks the discard), any legal Set card |
| Opponent activates a Trap (also when it answers the player's attack or summon) | Seven Tools of the Bandit, any legal Set card |
| Opponent enters the Battle Phase / reaches the End Phase | any legal Set card (the window reopens after each activation) |

Each option carries the card's `CardUid` (so it is framed on the board), plus
`ResponsePassOptionId` ("Don't respond") and, on the opponent's turn,
`ResponsePassTurnOptionId` ("Don't respond this turn", which suppresses every
window until the turn ends). The request is cancellable; cancelling passes. One
response is taken per attack / summon; chained cards resolve first, and a
one-shot Spell/Trap destroyed in the chain still resolves while a card that must
stay on the field fizzles. If a response changes the battle, an attacker that
is no longer face-up in Attack Position stops, and a vanished target or a new
defender during a direct attack replays the attack (the AI chooses again).

Event-triggered player Traps from data scripts are deferred instead of fired:
`FDAEffectRuntime` records the legal activation (`GetDeferredResponseCount`,
`IsDeferredResponseLegal`, `RunDeferredResponse`, `ClearDeferredResponses`) and
the engine lists it in the matching window. Leftovers raised by a nested effect
are offered at the next opponent-turn checkpoint; declined ones are dropped.

The opponent's turn is resumable. `RunOpponentTurn` walks stages (`Begin`,
`Main` steps, `BattleStart`, `Battle`, `BattleEnd`, `EndPhase`, `EndWindow`,
`Handoff`) and returns as soon as a player question is pending, keeping
`IsAwaitingAi()` true; `IsOpponentTurnSuspended()` reports the pause. Calling
`RunOpponentTurn` again (the HUD does so every 0.9 s) is a no-op until the
question is answered, then the turn continues where it stopped. Work that
belongs after an answer (the rest of an attack, the opponent's Spell
resolution) is queued with `ContinueAfterPlayerChoices` and runs from
`AnswerChoice` / `CancelChoice` once no player question remains.

## Deck validation and banned/limited list

`ValidateDeck(Main, Extra)` returns `FDuelDeckValidationResult`:

- Main Deck 40–60; Extra Deck ≤15 (2006 Fusion Deck cap; `MinMain`, `MaxMain`,
  `MaxExtra` and `MaxCopies` are part of the ruleset, but `LoadBannedListFromJson`
  clamps `max_extra` to 15 even when an older A06 file advertises 20).
- At most 3 copies per card id in each deck and ≤3 across both (or
  `MaxCopies` if the ruleset changes it).
- Extra Deck entries must be Fusion Monsters when the card database is present.
- Unknown/invalid card ids are errors.
- Banned/limited/semi-limited limits come from `FDuelBannedListRuleset`.
  Default ruleset is `default_2006_empty` (no restrictions) until A01 delivers
  the canonical list.
- `SetBannedList`, `LoadBannedListFromJson`, `LoadBannedListFromFile` inject or
  load a ruleset. Suggested future path:
  `Content/Data/Rules/banned_list.json`. A06 already ships a provisional
  `Content/Data/Rules/banned_limited.json`; pass
  `FPaths::ProjectContentDir() / TEXT("Data/Rules/banned_limited.json")` to
  `LoadBannedListFromFile` (or use `LoadDefaultBannedList`).

Supported JSON shapes:

```json
{ "ruleset_id": "gba_2006", "cards": [ { "id": 1, "limit": 0, "reason": "..." } ] }
```

```json
{ "ruleset_id": "gba_2006", "banned": [1], "limited": [2], "semi_limited": [3] }
```

Limit meaning: `0` banned, `1` limited, `2` semi-limited, `3` unlimited.

## Scenario / puzzle / exam setup

`StartScenario(FDuelScenario, Error)` resets the engine and builds both sides
from fixed data:

- LP, hand, deck, graveyard, banished (`PlayerBanished`, `OpponentBanished`), Extra Deck.
- Field entries via `FDuelScenarioCard` (`Zone`, `ZoneIndex`, `bFaceDown`,
  `bDefense`).
- Deck order: **index 0 is the top card**; the loader inserts in reverse so the
  legacy `Deck.Pop()` draw order matches the authored order.
- `bPlayerGoesFirst`, `bDrawOnFirstTurn` (default false; the fixed hand is not
  disturbed by a draw), `Seed`.
- `SetDuelLimits(MaxPlayerTurns, MaxSeconds)` gives an ordinary duel the same
  limits (practical exams). When they run out the higher Life Points win.
- `TurnLimit` counts **player turns**; `GetScenarioPlayerTurnsTaken()` and
  `GetScenarioTurnsRemaining()` expose it. Exceeding it loses the scenario.
- `TimeLimitSeconds` is host-driven: call `CheckScenarioTimeout(Elapsed)`; the
  engine has no wall-clock dependency.
- Objective counters: battle damage, battle-destroyed monsters, Fusion/Ritual/
  Special Summons, Spells/Traps activated. `CheckWinner` also calls
  `IsScenarioObjectiveComplete`; completing the objective wins the scenario.
- Objective `win_this_turn` (timed duels) is lost the moment the last allowed player turn ends. Before, the
  opponent's next draw from an empty Deck ended the duel, and passing the turn "won" every timed duel.
- `bStartInMainPhase` opens the scenario in Main Phase 1 without a Draw or Standby Phase, so nothing changes the
  board first. `FDuelScenarioCard` also takes `bStolen` (owned by the other duelist), `bSpecialSummoned` and
  `AttachedTo` (the monster zone an Equip Spell or Snatch Steal is attached to).
- `Surrender()` ends the duel with the opponent as the winner (player-facing
  surrender).

## Ante

- `ConfigureAnte(true)` enables ante for the duel.
- `SelectAnteCard(Side, CardId, Error)` validates the card and, once the duel is
  started, requires it to be in that side's Deck.
- `FinalizeAnteSelection(Error)` requires both sides to have selected.
- On `EndDuel`, `ResolveAnteOnDuelEnd` fills `FDuelAnteState`:
  `bTransferred`, `bPlayerWon`, `WinnerCardId`, `LoserCardId`, `Note`. Draws do
  not transfer.
- `SetAnteResultHook` receives the final state. Inventory removal/insertion is
  **A06's job**; the engine only reports the transfer.

## Result statistics

`GetResultStats()` exposes `FDuelResultStats`: winner/draw, opponent id, mode,
end reason, turns, final LP, battle damage dealt/taken, effect damage dealt,
monsters destroyed/lost by battle, Fusion/Ritual/Special Summon counts,
Spells/Traps activated, cards drawn and discarded. These counters are updated
during play and finalized in `EndDuel`. `SetDuelMode` lets A07 mark story/exam/
ante modes before the result is consumed. A02 can map the stats to DP/titles
(copy `OpponentId`, `Mode`, `bWentSecond`, LP and damage fields into
`FDAProfileDuelResult`); A07 can map them to exam objectives.

## Data-driven effect runtime (A04)

`DAEffectRuntime.h/.cpp` loads `Content/Data/Effects/scripts/*.json` and executes
the A05 schema. The engine owns one runtime (`FDuelEngine::GetEffectRuntime()`);
the legacy name handlers remain the fallback.

### Loading and validation

- `LoadDefaultScripts`, `LoadScriptsFromDirectory`, `LoadScriptJsonText`.
- Triggers, operations, cost ops, selector zones, condition keys and custom
  predicates are validated while loading. Unknown data is rejected instead of
  resolving as a no-op.
- `ResetForNewDuel()` clears once-per-turn/duel counters, typed counters,
  lingering modifiers and continuous registries without reloading scripts.
- `GetLoadedCardCount`, `GetLoadedScriptCount`, `HasScript`, `GetScriptCount`,
  `GetScriptId`, `GetScriptTrigger`.

### Event mapping

The engine calls the runtime at these points; each maps to the matching schema
trigger:

| Engine point | Runtime trigger(s) |
| --- | --- |
| `Start` / `StartScenario` | `OnDuelStart` |
| `StartTurn` | `OnTurnStart`, `OnStandby`, `OnMain` |
| `Draw` | `OnDraw` |
| `OnSummon` | `OnSummon`, then `OnNormalSummon` / `OnSpecialSummon` / `OnFlipSummon` |
| `TriggerFlipEffect` | `OnFlip` |
| `PerformFusion` | `OnFusionSummon` |
| `ActivateRitual` | `OnRitualSummon` |
| Spell/Trap resolution | `OnActivate` |
| `AddChainLink` | `OnChain` |
| `ExecuteAttack` | `OnAttackDeclared` |
| battle calculation | `OnDamageCalculated` |
| monster destruction | `OnDestroy`, `OnBattleDestroy`, `OnSentToGraveyard` |
| discard / mill | `OnSentToGraveyard` |
| return to hand/deck/banished | `OnRemovedFromField` |
| `FinishPlayerTurn` / AI end phase | `OnEnd` |

Continuous/equip/field scripts are recomputed after zone, position, face-up,
counter and controller changes through `RecomputeContinuous()`. Jinzo-style
activation locks, Breaker-style ATK modifiers, Fusion Gate procedures and
Amazoness battle-damage redirection are exposed through the runtime queries.

### Supported operations

Script target selectors resolve deterministically (side, zone order, uid) and
route target/cost/optional choices through `FDuelChoiceRequest`; AI default
answers use `DefaultOptionIds`. Implemented primitives include:

- draw, discard, search, mill, banish, destroy, send-to-grave, summon,
  special-summon, set, change-position, return-to-hand/deck/extra, reveal,
  shuffle, excavate.
- ATK/DEF modifiers (including per-counter), damage/heal, add/remove counters,
  equip, take-control, fusion, ritual, negate, lock-activation, allow-fusion,
  redirect-battle-damage, prevent-battle-damage, battle-damage-zero,
  skip-phase/draw, extra-attack.
- Once-per-turn and once-per-duel guards; optional prompts; atomic cost
  validation before payment.

Every card is covered (`Docs/Effects/COVERAGE_BY_DECK.md`). Effects that change
a rule or follow a procedure of their own are in `DAEffectRuntimeSpecials.cpp`.
The Gate 3 follow-up covers generic equip/field/team stats,
dynamic stat/damage counts, Standby gating, summon positions, attack locks,
battle-damage triggers, seeded coin/die branches, top-of-Deck placement,
destruction replacement, Spirit/Union and inherent Special Summon.

### Self-test

- `-DAEffectRuntimeSelfTest` loads all 724 shipped scripts, runs fixed duel
  states and exits.
- `da.EffectRuntimeSelfTest` runs the same checks from the console.
- Checks: all-script load regression, source-UID trigger isolation, Sangan
  search, Morphing Jar discard/draw, Breaker counters, Exiled Force,
  MST/Bottomless/Sakuretsu timing, Jinzo lock, Fusion Gate, Amazoness damage
  redirection, the Gate 3 primitives above and one test per hand-written card (194 checks).

## Compatibility flags

| Flag | Default | Effect |
| --- | --- | --- |
| `bEnforceActivationTiming` | false | Old activation paths ignore the timing layer. |
| `bLegacyAutomaticTraps` | true | Keeps automatic Trap resolution exactly as shipped. Set false together with `bEnforceActivationTiming` to filter auto traps through the timing layer. |
| `bEnforceChainSpellSpeeds` | true | New chain API enforces 2006 spell-speed ordering. |
| `bAutoAnswerAiChoices` | true | Opponent choices are answered synchronously. |
| `bAutoAnswerAllChoices` | false | Test/debug: all choices answer immediately (and disables player response windows). |
| `bPlayerResponseWindows` | true | The player answers response windows; off (or auto-answer-all) restores the legacy automatic player Traps. |

Response windows off (or auto-answer-all) + no pending choice + timing off +
legacy traps on is the old 137-card behaviour.

## Self-test

- `-DADuelRulesSelfTest` — boots the game, waits for the card database, runs all
  checks, logs `PASS:`/`FAIL:` lines and exits.
- `da.DuelRulesSelfTest` — same checks from the console without exiting.
- `-DADuelSelfTest` — legacy 24-duel AI-vs-AI smoke, still handled by the HUD.
- `-DADuelSelfTest=N` — release-gate batch (1–10,000; default 24). The counted
  form is owned by `UDADuelRulesSelfTestSubsystem` because the legacy HUD switch
  only matches a bare token; no UI change is required.
- `da.DuelSelfTest [N]` — same batch from the console (1–10,000; default 24).

Checks cover: choice queue/targeting/disabled options/AI auto-answer, chain link
ordering and speed rejection, Quick-Play/Counter Trap timing, banned/limited/
copy/40–60/main-extra validation, banned-list JSON, ante selection/transfer/hook,
fixed scenario setup/turn limit/timeout, result stats, the scripted
response-window duels in `DADuelResponseSelfTest.cpp` (Mirror Force / Trap Hole /
Sakuretsu / Bottomless / Magic Jammer / Seven Tools windows, pass and
pass-for-the-turn, the suspended opponent turn, MST in the Battle Phase,
Compulsory Evacuation Device, player-chosen Book of Moon / Graceful Charity /
Equip targets, End-Phase Jar of Greed, Book of Moon on an attacker, attack
replay after a new defender, legacy auto mode), a 12-game
`FDuelEngine::RunInteractiveSelfTest` (random player actions and random answers
to every prompt with windows on; must report RESULT PASS), and a 2-duel smoke run
of the existing AI-vs-AI harness (must report 0 stalls).

## Release gate (Gate 3 / A04)

Command (no editor build required for the code change; run once a build exists):

```text
UnrealEditor-Cmd.exe DuelAcademyIsland/DuelAcademyIsland.uproject -game -nullrhi -nosound -unattended -nop4 -DADuelSelfTest=1000 -log -stdout -FullStdOutLogOutput
```

`Tools/integration/run_smoke.py --duel-selftest --iterations 1000` now emits the
same `-DADuelSelfTest=1000` command.

### Determinism

- Game `i` uses seed `1200 + i * 37` (0-based, same seed for every run).
- Player deck rotates `fire` → `water` → `wind`; the opponent is always the
  `jaden` database deck.
- Shuffles use `FRandomStream`; no wall clock or HUD input participates.
- Each game installs the default `Content/Data/Rules/banned_limited.json` list.

### Per-game invariants

Every step of every duel is checked (and again at the final state):

- No stall: the duel must finish before 120 turns / 240 harness steps.
- No negative Life Points (damage and costs clamp at 0).
- Zone shape: five Monster slots and five Spell & Trap slots per side; no
  invalid entries; monsters in Monster Zones, Spells/Traps in Spell & Trap
  Zones, Field Zone holds a Spell.
- Conservation: every card owned by a duelist still exists in exactly one zone
  (deck/hand/field/graveyard/banished/extra); zone control changes do not lose
  or duplicate cards.
- No duplicate card instance uids across both sides, and no dangling equipment
  or tie targets.
- Card turn stamps (`SummonedTurn`, `SetTurn`, `PositionChangedTurn`,
  `EffectUsedTurn`) are not in the future; counters/attack counters are not
  negative.
- Legal phase transitions: Main 1 → Battle → Main 2, or a new turn starting in
  Main 1; the Over phase is only reachable after a winner exists.
- No unanswered choice and no open chain after a step; any open chain is logged
  and resolved so the rest of the batch can continue.
- Banlist/copy limits are re-validated for both gate decks before each game.
- Result statistics finalize the turn count and final Life Points exactly.

### Deck legality pass

Constructed decks (starter/shop decks in `Data/decks.json`, A06 player decks in
`Data/Decks/player_decks.json`, and every `Data/Opponents/decks/*.json`) are
checked for 40–60 main, 0–15 Extra, at most three copies, the loaded banlist,
known card ids, Fusion-only Extra entries, and at least one legal win condition
(attack-capable monster, Exodia/alternate-win card, or a damage Spell/Trap).

Puzzle files are fixed scenarios, so the 40–60 construction rule does not apply.
Each `Data/Puzzles/P*.json` is checked for known ids, three copies per duelist and
Extra size, then actually constructed through `StartScenario` and checked with the
same state invariants. The banned list does not apply: the original's solutions use
forbidden cards such as Dark Hole. A failed deck or puzzle fails the self-test.

The report is one `[DeckLegality] PASS|FAIL <id> ...` line per constructed deck
and one `[PuzzleLegality] PASS|FAIL <file>` line per puzzle. A06/A07 data is
read-only for this gate: failures are reported, never repaired in place.

Current data status: 37 of 37 constructed decks and 100 of 100 puzzle boards pass.

### Expected output

Legacy/default run:

```text
Duel self-test: 24 iterations, ... 0 stalls, average turns ..., invariant failures 0, gate deck failures 0, deck audit 37/37, puzzle audit 100/100, elapsed ...s, RESULT PASS
```

Release gate:

```text
Duel self-test: 1000 iterations, ... 0 stalls, average turns ..., invariant failures 0, gate deck failures 0, deck audit 37/37, puzzle audit 100/100, elapsed ...s, RESULT PASS
```

`RESULT PASS` means the engine and invariants passed. It does not mean the
A06/A07 deck data is legal; the separate deck-audit count is the data sign-off.
A stall or any invariant failure prints `[DuelSelfTest] ...` details and returns
`RESULT FAIL`.

### Runtime budget

Target: under 10 minutes for 1,000 duels with `-nullrhi` on a desktop CPU; the
legacy 24-duel smoke should stay under 30 seconds. The summary prints elapsed
seconds so the orchestrator can gate on it. The 100-game puzzle probe constructs
one scenario per file and does not simulate puzzle solutions.

### Remaining coverage / risks

- The AI-vs-AI batch rarely builds long chains. Chains and timing are covered by
  `-DADuelRulesSelfTest`, card scripts by `-DAEffectRuntimeSelfTest`.
- The counted switch boots the normal GameInstance for `UCardDatabaseSubsystem`;
  the simulation itself has no world or HUD dependency.
- Opponent decks come from `Tools/opponents/import_canon_decks.py`; the engine
  only reads deck JSON.

## Integration hooks and gaps

For A05:

- Use `EffectId` on chain links and install `SetChainEffectResolver` after
  `Start`. `ResolveChain` is LIFO and calls the resolver after the card's legacy
  effect when both are requested.
- Use `RequestChoice` for target selection; put the sensible AI answer in
  `DefaultOptionIds`.
- Add per-card `FDuelActivationRule` overrides for Quick Effects, Counter Traps,
  optional triggers and Damage Step exceptions.

For A07:

- Populate `FDuelScenario` from `Puzzles/` and `Exams/`; use fixed deck order
  (index 0 = top), `TurnLimit`, `TimeLimitSeconds` and objective counters.
- Use `SelectAnteCard` / `GetAnteState` for ante duels; transfer inventory via
  the hook.
- AI profiles should answer choices via `DefaultOptionIds`; the base AI does so
  automatically for opponent-side requests.

For A09:

- `FDADuelUI` already checks `HasPendingChoice()`, renders the choice panel and
  submits `AnswerChoice`; future UI shells should do the same rather than
  accepting board input while a question is queued.
- `GetChainLinks()` / `GetLastResolvedChain()` drive chain visuals.
- `GetResultStats()` drives the result screen; ante state drives ante UI.
- For a Set Quick-Play action returned by `GetSpellTrapActions`, call
  `ActivateSetSpell`. For a Quick-Play hand card in Main/Battle, call
  `ActivateQuickPlayFromHand`; `ActivateSpell` still only handles Main Phase
  hand activation.

Known gaps:

- The Damage Step has one response window, between turning a Set monster
  face-up and calculating damage. Triggers before it, at damage calculation and
  at the end of the step fire on their own.
- No side deck, no replay recording.

## Damage Step

`RunDamageStepWindow` (`DADuelEngineDamageStep.cpp`) asks both duelists, turn
player first, until both pass in a row. The player is offered Set cards and, on
their own turn, Quick-Play Spells from the hand; "Don't respond this turn"
silences it. The AI compares the battle with and without each card
(`AiBestBattleTrick`) and spends one only when the difference is worth it. It
keeps such cards for this step, and attacks a stronger monster when one of them
wins the battle.

## Opponent AI

The engine plays every AI turn itself (`DADuelEngineAI.cpp`). `SetAiProfile`
takes the opponent's profile from `Content/Data/Opponents/ai` through
`UDAOpponentSubsystem::MakeDuelAiProfile`: difficulty, aggression, taste per kind
of action, and thresholds for attacking Set monsters, Tribute Summons, saving
removal and holding Traps. In free duels `ResolveDeckFor` picks the duelist's
strongest deck unlocked by the player's wins.

Before its first attack the AI plans the whole Battle Phase (`AiPlanAttacks`, off for difficulty 1): it tries the orders
in which its monsters can attack and keeps the one that wins or leaves the best board, so it trades a monster when the
next attack then wins. Set monsters are attacked with an ATK of `attack_into_set_atk` or more.

`duel_runner ... arena [N] [trait=value]` measures such a choice: both sides play the shipped decks with the shipped AI,
one side with the changed trait, each deal twice with the sides swapped, and it prints the win rate with its error. A
change that does not beat 50% there is not an improvement. Measured: refusing to attack Set monsters below 1900 ATK
wins 47.6% (+/- 1.0) against the shipped 1200, difficulty 1 wins 46.6%. Planning alone is worth nothing measurable in
the average duel (49.8% without it); it is there for the turns in which the win is on the board.

## Gate 3 effect-runtime follow-up (A04)

Additive runtime primitives now cover generic Equip/Field/team stat scripts,
dynamic stat and damage counts, per-player Standby gating, Special Summon
positions, attack/direct/max-attacker locks, battle-damage and
attacker-destroy triggers, seeded coin/die branches, top-of-Deck placement,
destruction replacement, Spirit return, Union equip/unequip, inherent Special
Summon, position locks, summon locks and Counter Trap activation negation.

Engine integration points:

- `CanAttack`/`ExecuteAttack` consult `CanCardAttack`/`CanDeclareAttack`;
  `on_attack_target` is emitted before legacy attack traps.
- `ResolveBattle` emits `on_damage_step` and `on_battle_damage`, applies
  runtime battle-damage multipliers and runtime piercing.
- `DestroyMonster` asks the runtime for destruction replacement / banish
  destination and emits `on_battle_destroy_by_attacker` after the destroyed
  card's own triggers.
- `ChangePosition` emits `on_position_change` and honours position locks.
- `ActivateSpell`, `ActivateTrapInternal`, `ActivateQuickPlayFromHand`,
  `ActivateSetSpell`, `AiActivateSpellCard` and `CleanupResolvedChainCard`
  decide persistence from the printed `Equip`/`Field`/`Continuous` subtype and
  from `ShouldStayOnFieldAfterActivation()` (loaded `equip_continuous` /
  `field_continuous` / persistent script triggers).  Legacy name lists remain
  only as fallbacks.
- Field/Continuous cards call `RecomputeContinuous()` when they become
  face-up; Equip Spells register through `AttachEquip`.  Destruction,
  target-loss and counter-negation still remove the card and clear its state.
- `EquipAtkBonus`/`EquipDefBonus` and the hardcoded Field Spell stat block are
  skipped when the corresponding card has a data stat script, preventing
  double counting while preserving the shipped hardcoded cards.
- `FireEvent` enforces self-only source binding for battle-destroy,
  sent-to-graveyard, tribute-summon, position-change, attacker-destroy and
  battle-damage triggers, and for Monster summon triggers.  `field_scan:true`
  or `event_source_is_self:false` opts a script into other-card events;
  Spell/Trap summon responses keep their field-wide scan.  Zone conditions use
  the event-time source-zone snapshot.

Verification:

```text
python Tools/effects/validate_effects.py
UnrealEditor-Cmd.exe <project>.uproject -game -unattended -nullrhi -DAEffectRuntimeSelfTest -ExecCmds="quit"
UnrealEditor-Cmd.exe <project>.uproject -game -unattended -nullrhi -DADuelRulesSelfTest -ExecCmds="quit"
UnrealEditor-Cmd.exe <project>.uproject -game -unattended -nullrhi -DADuelSelfTest=1000 -ExecCmds="quit"
```

Expected: effect runtime **194/194**, rules **886/886**, duel smoke **1,000
iterations / 0 stalls**.

The effect suite also covers five Equip-Spell target regressions: a
data-script equip with two legal own monsters and an opponent decoy (the choice
offers exactly the two own monsters and applies the bonus only to the chosen
one), a legacy Equip Spell (Black Pendant) that must ask for its target and
attach to the answer, an equip activation with no legal target that must be
rejected without leaving the hand, and both legacy and data-script equips whose
chosen monster leaves the field before the choice resolves (the equip must be
destroyed rather than left face-up).  Screenshot harnesses are available with
`-DADuelScreenshot` and `-DADuelChoiceScreenshot` (the latter captures
`DADuelChoice.png` with a live pending target choice).

## Duel screen: hidden information, fitting text, headless play

What the player may know about the opponent's cards is decided in the engine, not on the screen:

- `IsSecretCard(Card)` is a face-down card of the opponent. `PublicCardName(Card)` names every other card and says
  "a Set monster" / "a Set card" for these. Log lines and visual events about a card that may still be face-down
  (attack declared on it, returned to the hand or Deck) use it; `MoveToHand` / `MoveToDeck*` fly such a card face-down.
- The opponent's draws are logged as "draws a card" unless their hand is played revealed.
- `DescribeChoiceCard(Card)` writes every card option in a question ("Opponent's zone 2: Set monster"). New prompts
  must use it instead of `CardName`.
- Log tone `debug` is engine bookkeeping ("Choice pending: ..."). The duel log skips it.

Text on the screen is cut by measured width: `DuelFit(Text, Width, Scale)` for one line, the `MaxLines` argument of
`DrawWrappedText` for more. Card text uses the largest of three sizes at which all of it fits above the buttons.

The result behind a REMATCH stays pending until the board closes: backing out of the picker still spends the duel's
time and answers the story. A rematch keeps the first duel's mode, DP rule and (in the story) the opponent's deck. A
rematch can turn a story loss into a win; a win stands.

`duel_runner ... ui N [DIR]` (in `test_duel_engine`) plays N duels and N/2 puzzles and practical exams through the shipped
`FDADuelUI` on a recording canvas, in six window sizes. It fails when text or buttons leave the window, a label is wider
than its button, a duel stops moving, a result is recorded other than once, or a secret card is named or shown. With
DIR it writes frames, and `Tools/tests/duel/render_frame.py` draws them as PNGs. Fonts are a stand-in for the engine's
Roboto, so spacing is close but not exact.

Exam duels show their goal and clock between the scoreboards (`DrawDuelExamBar`); a practical also lists its objectives
with the count so far. The clock is the player's: it rests during animations and the opponent's turn. In a timed duel
END TURN asks once before it gives the duel up. Every result screen says why the duel ended (`EndReason`). `FDuelScenario`
names the opponent (`OpponentId`, `OpponentName`), so a timed duel shows a face, while it is still recorded under its own id.

The `ui` suite also plays the documented solution of every timed duel with clicks on the board (`ui 40` or more plays all
100, a smaller run every tenth). A step without a button fails it, so what the rules allow and what the screen offers stay
the same.

### Last full pass (2026-12-22, headless, without Unreal)

| Suite | Result |
| --- | --- |
| `rules` / `effects` / `puzzles` / `exams` / `economy` | 886 / 194 / 105 / 104 / 512 checks, 0 failed |
| `coverage 1500` | 784 effects of 609 cards, 0 never ran, 0 batches with a broken rule |
| `stress 5000`, `interactive 1500`, `selftest 2000` | 0 stalls, 0 broken rules, decks 37/37, timed duels 100/100 |
| `replay` | 100 of 100 timed duels won by their documented solution |
| `ui 200` | 200 duels and 100 exam duels finished; 100 of 100 timed duels solved with clicks |
| address and undefined-behaviour sanitizer, shorter runs of the same suites | no report |

## Costs of negated cards, and what counts as a monster

- A cost is paid for the activation. When a Spell or Trap is negated, `FDuelEngine::PayNegatedCosts` charges it anyway
  and asks the player what to discard or Tribute. Costs of cards written in the engine are in its table; every other
  cost comes from the card's `on_activate` script. A new engine-written card with a cost needs a row there.
- The opponent pays a scripted cost when the player gets the chance to answer (`PayActivationCosts(Card, true)`), so an
  answer cannot save them the cost. The player's own cards pay on resolution or on negation; nothing else can come in
  between, so the result is the same.
- A card's cost must be payable on top of Chain Energy's fee, which is taken first.
- Level, ATK and DEF filters never match a Spell or Trap, and `special_summon` skips cards that are not monsters
  ("Gravekeeper's" also names a Spell).
- Anything that moves a monster between the two sides goes through `TakeControl` / `ReturnControl`: they keep a Trap
  Monster a monster, its Equip Cards, and what it already did this turn.
- `duel_runner ... stress N` with `DUEL_SHIM_VERBOSE=1` prints the last log lines before a broken rule. Rare faults need
  thousands of duels: use `stress 6000` or more after a change to how cards move.
- The card detail follows the selected card only while the player can see it: `FDADuelUI::GetDuelSelectedCard` drops a
  selection that went into a Deck or the opponent's hidden hand. Read the selection through it, never with `FindCard`.

## Does every card effect run?

`duel_runner ... coverage N [card id]` (Tools/tests/duel/duel_coverage.cpp) deals each scripted card together with the
cards and Types its text names and plays up to N random duels until each of its effects has run. A card that can never
be activated breaks no rule, so no other test notices it: this one found that no cost could take Spell Counters from the
whole field (Mega Ton Magical Cannon, Miracle Restoring). `coverage 1500` demands that every effect runs and takes some
minutes; the test suite uses a small N, which only looks for broken rules. An effect whose condition is too steep to be
dealt needs a test in `DADuelCardScriptSelfTest.cpp` and a place in the `ByHand` list. Continuous effects are not counted.

- Cost `remove_counter` with `"mode": "side_total"` pays from every face-up card on that side.
- Conditions `hand_min` / `hand_max` count the hand **without** the card itself, whether it is played from the hand, was
  Set before or is already resolving.
- A continuous `attack_lock` covers a whole side only when it names one (`player` or `side_wide`). One with a target
  reaches nobody when there is no such monster: Swords of Revealing Light used to bind its own side then.
- The filter subtype `Ritual` matches every Spell with a ritual recipe; the card data files them under "Normal".
- A Union monster is destroyed when its bearer becomes a Union itself, and it is not offered a move without a free zone.

## Cards the engine knows without a script

`DADuelEngineCardSelfTest.cpp` asks one question per card that is written in the engine itself (rules suite). What it settled:

- `ChooseCardsFor(..., bUpTo = true)` is "you can" / "up to": the player may pick fewer cards or cancel. The AI takes the defaults.
- A choice from the Deck is listed by name (`SortByName`), never in deck order, and the Deck is shuffled afterwards.
- `AfterBattleKill` holds what a monster does to the one it beat (Flame Wingman, Inferno, Fenrir) and Yomi Ship; it runs
  whichever of the two attacked.
- A Trap that has resolved leaves with `SendResolvedTrap`. `DestroySpellTrap` is for real destruction and triggers effects.
- `IsFromHiddenHand`: a card the opponent puts from the hand into the Deck is shown face-down.

## The fine print of card texts

All scripts, and the cards that are written in the engine itself, were read against the card text; `DADuelCardRulingSelfTest.cpp` (rules
suite) holds what that settled:

- A count range in a script is the player's decision ("up to 3", "any number"). The AI takes the maximum. A text that
  says "as many as possible" uses `count: "all"`.
- A text that names no battle position uses `position: choose`; several monsters are placed one after the other.
- A Deck is shuffled as soon as a script took a monster from it.
- Goblin Attack Force and its kind rest only after they attacked. The lock binds their player, not card effects.
- Toon Monsters: a face-up Toon on the other side has to be attacked (`must_target`), but only by the five cards whose
  text says so. Manga Ryu-Ran is a Toon Monster too.
- `IsSpellTrapReason` tells Spell and Trap effects from monster effects by the name given as the reason of a destruction.
- `bDiscardIsCost` is set while a card is discarded as a cost or to the hand limit (Magical Thorn does not count those).
- `bBanishOnLeave` is decided when the card leaves its zone, so a return to the hand or Deck is caught as well.
- A bonus "during the Battle Phase" is a continuous script with `phase: battle`, not a modifier that outlives its card.
- An Equip Spell works for its bearer, whoever controls it; only the AI's choice of bearer looks at the side.
- Every Special Summon whose text names no position goes through `ChooseSummonPosition`. The monster already stands on the
  field while the question is open; `OnSummon` runs after the answer. Cyber Jar has its own (face-up Attack or face-down Defense).
- A Summon lock and a Set lock are different things (`CanPlaceFromHand(Side, bSet)`): Scapegoat forbids every Summon of the
  turn, before and after, but not a Set. `FDuelSide::LastSummonTurn` remembers who summoned.
- An effect that starts in the Graveyard belongs to the owner of the card. A borrowed Mystic Tomato serves its owner.
- "Sent to the Graveyard" is not true for a card that was banished instead, nor for a Token.
- "Send" is not "destroy" (Neo-Daedalus): protections do not help and destruction effects do not answer.
- A direct attack is replayed when A Hero Emerges puts a monster in its way; the attacker is not forced onto it.
