# Tavern Standalone

This is a local engineering workspace for the Battlegrounds practice engine. It preserves the 0.6.26 interface for comparison. The standard build is a core and an ABI shell. A full policy simulation requires a separate historical QA fixture. The native board still needs an external SoloStone host.

This repository contains no ladder implementation, game client, card catalog, client extraction utility, installer or public game package. The optional M7 session temporarily swaps one plugin in an existing offline installation.

## Project layout

| Area | Responsibility |
| --- | --- |
| [Core](engine/core/src) | Command validation, transactional state, revisions, player and bot scheduling, typed events, queries |
| [Standard adapter](engine/src) | Stable ABI with explicit unavailable responses when a rules provider is absent |
| [Historical adapter](engine/crates/tavern-session) | Bind the shared driver to a pinned private rules provider for compatibility testing |
| [QA inputs](engine/legacy) | Check a separately prepared baseline by digest without a parent Git checkout |
| [Native adapter](native/README.md) | Optional C# source, host contract checks and offline log analysis |
| [Data and release boundary](engine/RELEASE.md) | Provenance, separation of builds, storage and distribution status |

## Regression suites

The [GitHub Actions workflow](.github/workflows/regression.yml) runs the independent suite on a hosted Windows worker for pushes, pull requests and manual dispatch. It checks out source with read-only permission and installs Python 3.11 and Rust 1.92.0 (Windows GNU). The tests run Cargo offline. There are no artifact uploads or self-hosted jobs.

Run the same suite from a fresh checkout with Python and the Rust toolchain on PATH.

```powershell
python -B -X utf8 engine/candidate.py --regression
```

| Entry point | Coverage | Additional inputs |
| --- | --- | --- |
| `--regression` | Clean builds, core, 252 frozen action checks, synthetic scenarios, negative controls, event and log checks, switch faults, Windows binding and two-session channel check | Windows C# compiler for the managed checks |
| `--replay <catalog>` | Rebuild the candidate separately and compare 36 policy games to saved responses | Windows, prepared rules, local QA catalog, offline dependencies and the saved private oracle |
| `--from-stage <root> --verify` | All the checks above plus the pinned catalog, migrated callbacks, policy games, real ABI comparisons and recovery | Trusted local Windows workspace, frozen provider, original DLL and offline dependencies |
| [Native checks](native/README.md) | Client task logs and direct visual observation | A local test session |

Keep private comparisons separate from pull request jobs. A hosted pass covers the independent suite only. To retire a historical comparison, first give the independent provider a reproducible input and an expected observable outcome that do not depend on the old implementation. Keep paired comparisons as local checks until that coverage exists.

## Verify the independent core

Use Python 3.11 or later and Rust 1.92 or later with Cargo on PATH. Run these commands from the repository root. The clean check uses a small allowlist, a fresh Cargo home and an offline dependency graph.

```powershell
python -B -X utf8 engine/candidate.py --verify-clean
python -B -X utf8 engine/tests/test_driver_faults.py
python -B -X utf8 engine/tests/test_rule_import.py
python -B -X utf8 engine/tests/test_oracle.py
python -B -X utf8 engine/tests/test_trace_buffs.py
python -B -X utf8 engine/tests/test_effect_stream.py
python -B -X utf8 native/check_boundary.py
python -B -X utf8 native/test_qa.py
python -B -X utf8 native/test_effect_review.py
```

The host check reports that the native UI is unavailable in isolation. A passing source check only validates the declared entry points and guards.

## Compare against 0.6.26

The optional Windows x64 suite needs the previously prepared, matching private reference, cached QA dependencies and a C# compiler. Supply its absolute directory in `TAVERN_REFERENCE_ROOT`. The directory must contain the frozen build inputs, observed fixture and original release DLL. The suite checks the original inputs and DLL before loading it. It never rebuilds that DLL.

```powershell
python -B -X utf8 engine/candidate.py --from-stage "$env:TAVERN_REFERENCE_ROOT" --verify
python -B -X utf8 engine/switch.py --check
python -B -X utf8 engine/trace_buffs.py --from-stage "$env:TAVERN_REFERENCE_ROOT" --seed 722 --verify --report
python -B -X utf8 engine/trace_buffs.py --from-stage "$env:TAVERN_REFERENCE_ROOT" --seed 722 --effects --verify --report
python -B -X utf8 engine/trace_buffs.py --from-stage "$env:TAVERN_REFERENCE_ROOT" --matrix
```

The first command runs old against old as a control, then old against the candidate. It also runs query, replay, input isolation and failure tests. A successful Windows run writes a local pairing receipt. Only verified builds can participate in the switch and recovery checks. No native board launches. Re-run verification after changing either artifact.

## M7 private native session

After verifying the Windows pair above, follow the [native session instructions](native/README.md#m7-private-native-session). This requires an installed SoloStone offline launcher and its registered client. The session uses the verified QA candidate and a separate profile. The standard build remains independent of this workflow.

## Inspect committed effects

`Session::set_tracing(true)` enables an in-memory log for the current revision. Use the snapshot immediately after a successful command. A read can advance the table, while the previous publication remains available until another command replaces it. A rejected publication changes neither.

`trace_buffs.py` runs a seeded table with automatic decisions for all seats. It saves a numeric CSV under `private/tavern/checks` only with `--report`. Sort by step and event offset. Group by owner and target within a run. Turn is captured at the write. Entity identifies the underlying minion and target identifies its current zone handle. Source is a provider-local card index and may be blank. Compare attack, current health and maximum health before and after each write. Separate writes can cancel out.

### M4 compatibility

The default CSV retains the M4 recruit buff operation and its original event offsets. The CSV excludes newly tracked kinds when counting offsets. Seed 722 retains its original fingerprint. A matching fingerprint confirms repeatability for this local implementation.

### M5 ordered event stream

Use `--effects` to select JSON Lines. It includes the M4 recruit writes in their actual position alongside new events. Each line carries the seed, command step, event offset, turn, phase and kind. Sort numerically by step and offset. Missing offsets can be driver events. Correlate a single game within one run. The CSV and JSONL offsets belong to different views.

| Kind | Meaning |
| --- | --- |
| Buff | Recruit stat addition. Before and after contain attack, current health and maximum health. |
| CombatBuff, TavernBuff, TempStats, SetStats, Aura | Combat gain, batch shop gain, temporary gain, replacement and player-bonus recomputation. |
| Keyword, TempKeyword | Permanent and temporary grants, including promotion when only the bonus and temporary masks change. |
| Shield, Damage, VenomSpent | Shield charge consumed, health changed, one-use venom removed. An immune or zero-damage attempt emits no damage write. |
| HeroDamage, Rewind | Separate health and armor writes. Rewinding damage can restore armor and is not a generic heal. |
| BattleStart, BattleEnd | Paired seats, including a null right seat for a ghost. The result records the winner side and capped nominal damage. Never add nominal damage to the actual hero writes. |

Minion snapshots other than Buff append the keyword mask, shield charges and destroyed flag to the three stats. Separate bonus and temporary masks retain keyword provenance. Actor is the source entity when available, or zero. During combat, Reserve designates the persistent board copy and Board designates the active copy. Both can have the same entity ID.

One regression case comes from seed 5, step 81, event 19. A recruit action temporarily puts a shop offer on the opposing board to resolve an attack. The event still belongs to seat 2, zone Shop, target 432. The stage-local shop mapping ends with that attack. A ghost in a later combat retains a null owner. The full-table check rejects an unowned recruit write.

The [stream checks](engine/effect_stream.py) validate ordering, health and armor changes, shield consumption, active seats and battle boundaries. The full verification includes a 36-seed regression matrix, a same-seed replay, a comparison with untraced combat records and deliberate faults. The matrix fingerprint is a local regression check. Update it only after explaining a change in the per-seed reports. The [provider tests](engine/crates/tavern-session/src/effect_tests.rs) check effective writes separately.

Instrumentation is confined to [specific methods](engine/observer_patch.py) in a separately prepared QA copy. The historical ABI, catalog and original reference remain unchanged.

## M6 lifecycle events and replay checks

The [replay audit](engine/trace_lifecycle.py) runs without a client. Full verification includes the first command. Use the second to explore additional seeds and the third to inspect one game. The upper end of a range is exclusive.

```powershell
python -B -X utf8 engine/trace_lifecycle.py --from-stage "$env:TAVERN_REFERENCE_ROOT" --matrix --report
python -B -X utf8 engine/trace_lifecycle.py --from-stage "$env:TAVERN_REFERENCE_ROOT" --range 32 68 --report
python -B -X utf8 engine/trace_lifecycle.py --from-stage "$env:TAVERN_REFERENCE_ROOT" --seed 30 --report
```

Reports stay under the ignored `private/tavern/checks` directory. Each report contains per-seed counts and hashes. A single-seed run also saves the numeric events and board snapshots in `trace.jsonl`. Use the seed, step, event and frame indices in a finding to locate the relevant interval. The same entity ID can occur in different games and on opposite sides.

The observer records successful summons, death removals, rebirths linked to their previous bodies, [in-place transformations](engine/transform_patch.py), magnetic attachments and temporary effects expiring on the board, in hand or in the shop. Selection can trigger a starting summon or a hand keyword before turn one. The previous CSV and effect streams retain their own event numbering. Each run compares historical effects with and without replay capture and repeats its first seed. The fixed matrix also pins the full lifecycle stream.

The [checker](engine/life_audit.py) validates event structure for the full table. In battles involving seat zero it compares writes against adjacent simulation frames in both directions. A missing frame, gap, contradictory write or unexplained entity or state change fails the check. Several writes can share a single interval. A unit can even arrive and leave within that interval. These cases remain available for review. Identity alone gives no evidence of a visible stat change.

The checker also walks changes between an arrival and a death, including explicit destruction without damage. Three useful regression cases are preserved in the matrix.

* Seed 4, turn 16, entity 222 lost stealth before losing a shield. Tracking only the shield left an unexplained change in the keyword mask.
* Seed 30, turn 8, step 99, entity 844 was summoned, took damage and died between frames 0 and 1. Events 429, 436 and 446 belong to the same unit. Neither endpoint contains it.
* Seed 30, turn 10, step 139, entity 1133 started at four health, was set to one, took three damage and died. Omitting the health change breaks the input state of the hit even though the final board still looks correct.

Frame checks cannot prove that a native animation played. Recruit writes, hero presentation and non-player battles have no visual verdict. A scripted change that reverses before the next frame can escape detection if it bypasses every instrumented method. Replacements that allocate new shop handles and unrelated golden upgrades are outside the in-place transformation checks.

## M8 replay and task evidence

The private Rust tests run seed 30 through turn 8 with a test observer. They parse the same combat rows as the native bridge, checking both sides, positions, entities, stats and attack records against each captured frame. The check for 844 above intentionally expects **no row in either frame** and three committed events between them. Dropping a committed event is a regression. Passing this test says nothing about a rendered summon.

Use the [ordinary log check](native/README.md#compare-state-and-client-tasks) for an existing client session. Its local game, block and line numbers are independent of synthetic seeds, commands and frame indices. Joining two different runs by entity number or turn would give misleading results. A future paired capture needs a shared session and command identifier.

## M9 rule inputs and presentation

The shared driver is tested with a [numeric provider](engine/core/tests/numeric_session.rs) in the clean workspace. The provider defines its own small two-seat test rules. It exercises choices, rejection, settlement, repeated reads and a second game without the historical catalog or a client.

For private comparisons, [the importer](engine/catalog_patch.py) adapts only a pinned copy. It moves the legacy English predicates into [catalog compilation](engine/catalog_facts.rs). Runtime decisions read flags, limits, trigger masks and ordered candidate IDs. Resolving which matching power has a script still happens after database initialization. Normalized and current card identities retain their previous roles. The display table shares the numeric row index and provides a per-field language fallback for the v1 projection.

The external QA input still contains English text. Changed wording can affect the derived fields if a new source version is admitted. Card-specific scripts, identifier checks and diagnostic formatting remain in the historical provider. A new data provider should supply explicit behavior fields independently of translations. No client discovery or extraction is involved.

The private tests compare all 3,983 rows against the pinned input, including activation, unlock tier and duplicate-name resolution. Hint tests pin candidate counts and ordered ID fingerprints so a change to the sample filter cannot silently remove cases. The independent control and paired ABI runs remain required.

## M10 declarative effects

The [v1 parser](engine/core/src/rule.rs) compiles a row into two typed actions, one for each grade. A single quantity applies to both. A pair such as `2/4` supplies different quantities. The provider binds the trigger, resolves the item and selects targets. It still handles limits, bonuses and observation when applying an action.

| Row | Meaning |
| --- | --- |
| `gold 1/2` | Gain one or two now |
| `next_gold 2` | Gain two next turn |
| `max_gold 1` | Raise capacity by one |
| `give 1/2` | Give copies of the bound item |
| `summon 2/4 normal` | Change the count and keep the summoned units normal |
| `summon 2 match` | Keep the count and match the source grade |
| `self 0 1/2` | Increase the source's health |
| `target 4 0` | Apply a targeted spell buff through the provider |
| `gem 1 2/4` | Increase the player's gem bonus |

Only `give` and `summon` require an item key. Each number is an unsigned byte. Counts and gold amounts must be positive. Missing keys, unexpected keys, invalid quantities and unsupported operations are errors. The [two-seat test](engine/core/tests/numeric_session.rs) tests a single row change against the same opponent and checks rejection of malformed tables. The integration test, command line example and opt-in session probe share the [synthetic offers](engine/core/tests/offers.rules).

For the compatibility build, the [importer](engine/rule_import.py) derives the rows from the frozen sources when preparing the private copy. It recognizes 126 single-expression callbacks in 34 modules. The historical table stays pinned. Changes to its recipe set require a new reviewed provider digest. Dynamic formulas, multi-step logic and macro parameters stay with their scripts. Three spell previews read the same base values as the corresponding effects.

The [callback checks](engine/crates/practice_board/src/rule_checks.rs) compare the previous expression with the replacement in a controlled context for both grades with available space and with a full board and hand. They compare serialized state and the ordered observed writes. The original expressions used by the probes are enabled only in the test build. These probes do not exercise every trigger condition in a game. The full ABI matrix remains a separate check.

Use the private inventory to map a failed slot to its module, hook and action. Slot numbers are local to one provider digest. The report omits item keys, descriptions and source snippets.

```powershell
python -B -X utf8 engine/rules_audit.py --from-stage "$env:TAVERN_REFERENCE_ROOT" --report
```

## M11 frozen regression cases

### Independent actions

The [action fixture](engine/core/tests/reference.rules) covers 126 slots from 0.6.26, with 40 distinct recipes. Each row contains an anonymous item number (zero means no item), a v1 input, the normal result and the golden result. Repeated keys share an alias. Slot numbers are zero-based.

The [private recorder](engine/rule_record.rs) evaluates each original expression with the original grade calculation. It records the requested operation before limits, bonuses or follow-up triggers. It checks the actual item binding before anonymizing it. Private tests recheck both sides against the saved rows and separately compare full state and ordered events for open and full positions.

The [core test](engine/core/src/rule_tests.rs) reads the saved rows without the private provider. It checks the production parser and resolver. Negative controls in disposable copies change count, destination, payment timing and summon grade. The import test pins the file digest so dropping or reordering distinct rows requires review. These checks cover action selection. They cannot prove that a hook fired in play or that an animation was visible.

### Private game replay

The first successful Windows comparison with `--from-stage <root> --verify` prepares the rules and saves a [private oracle](engine/tests/oracle.py) under `private/tavern/candidate/isolated/oracle-0626-v1.json`. Two independently loaded copies of the verified 0.6.26 DLL must agree. The capture stores hashes of requests and replies, short field hashes for diagnostics and structural metadata. Keep it private. The expected digest is pinned in source. Checks never overwrite the file or learn a baseline from the candidate.

For routine Windows checks, use the private QA toolchain and its offline Cargo cache. Point `SOLOSTONE_TAVERN_TEST_CATALOG` at the existing verified QA catalog. The reference DLL and `TAVERN_REFERENCE_ROOT` are unnecessary after preparation.

```powershell
python -B -X utf8 engine/candidate.py --replay "$env:SOLOSTONE_TAVERN_TEST_CATALOG"
```

This builds under `isolated/replay` and loads only that candidate. It leaves the playable pair and switch receipt untouched. The runner regenerates each request and checks its digest before sending it. It compares return codes and exact reply bytes by digest across 15,228 calls, including 317 nonempty replay reads. Timing values at indices 0 through 6 are excluded. A difference stops the run at the first mismatching call and reports the seed, operation and available row and field locations. A changed input, incomplete run or invalid file fails the check.

Run the full local comparison for release or switch validation. A saved trace only covers the actions exercised by its scenarios. The GitHub workflow tests replay logic with synthetic inputs and never reads the private oracle.

## M12 detached core

The [detached check](engine/tests/test_isolated_core.py) is part of `--regression`. It also runs directly with Python 3.11 and Rust 1.92. Omit `--out` to discard temporary files, or supply a new folder to keep a local test copy.

```powershell
python -B -X utf8 engine/tests/test_isolated_core.py --out private/detached-core
.\private\detached-core\bin\numeric_session.exe
```

The check builds an allowlisted source tree outside the repository using an empty Cargo home. It requires a single crate with no dependencies and runs the [example](engine/core/README.md) alone in a separate directory. Both choice orders, settlement, record publication and invalid input rejection are checked. The export keeps license and provenance files. No host, launcher, native plugins, legacy provider, catalog or personal files are copied.

The numeric example is an engine diagnostic. The default ABI still returns `-2` on a start request without a provider. The old native session remains available separately for local comparison.

## M13 managed host and engine boundary

The [session probe](engine/session-probe/src/lib.rs) is a separate workspace with one local dependency, `tavern-core`. It compiles the same 11 v1 exports as the default DLL. A numeric test provider exercises the production session driver through those entry points. Its row format is specific to the test. The default DLL still signals provider absence. Never substitute the probe for the installed engine.

With Windows x64, Python 3.11, Rust 1.92 and the .NET Framework C# compiler, run the following from the repository root. Choose an unused output folder.

```powershell
python -B -X utf8 engine/tests/test_session_probe.py --out private/session-probe
.\private\session-probe\SessionProbe.exe --verify
.\private\session-probe\SessionProbe.exe
```

The last command opens an interactive diagnostic. Press Enter, choose slot 0 or 2 and return to the menu. Slot 1 checks rejection at insufficient credits. Q exits. The check uses only a sibling executable and DLL, preserves the hash check and exercises two games in each order. On other platforms the script runs the Rust checks only.

Full Windows `--verify` separately checks the [shared managed channel](native/SessionChannel.cs.in) against the private candidate for the six policy games and 30 explicit-action games in the frozen corpus. It sends numeric commands and pinned response hashes to a fresh managed process after the ABI comparison passes. Each request checks state or targets, history, end steps and replay. Boundary and custom-setting cases remain in the broader ABI pass. The managed check needs the private candidate and verified catalog. It uses no installed launcher, native UI, reference DLL or game process. This pass checks data transport, not visible presentation.

## M14 registration inventory and final standings

Run the local registration scan with Python 3.11+, the frozen QA stage and its offline Rust toolchain. Choose an unused output directory. The full private `--verify` run also writes a per-run snapshot under `private/tavern/candidate/isolated/migration-<run>`.

```powershell
python -B -X utf8 engine/migration_report.py --from-stage "$env:TAVERN_REFERENCE_ROOT" --out private/tavern/checks/first
python -B -X utf8 engine/migration_report.py --from-stage "$env:TAVERN_REFERENCE_ROOT" --out private/tavern/checks/second --previous private/tavern/checks/first/inventory.json
```

`progress.md` ranks the remaining callbacks by field. `inventory.json` contains aggregate counts and the native source checks. A comparison requires matching populations. Preserve the reference and compare only snapshots of the same baseline.

The [counter](engine/rule_inventory.py) builds a temporary offline executable from the verified QA code and a subset of its locked dependencies. It reads the fixed local QA catalog for dynamic registrations. It registers twice, first normally and then with typed markers on recognized callbacks. Both passes must agree on the keys and populated fields. No callbacks are played. The output omits item identifiers, source code and local paths.

| 0.6.26 population | M14 observation |
|---|---|
| Registered scripts | 1,353 unique, including 98 without callback fields |
| Behavior fields | 128 of 1,511 bound to v1 actions, 1,383 remaining |
| Separate fields | 197 display and 4 filter bindings, including 3 linked display previews |
| Source slots | 126 bound, two of them bound to two fields each |

Counts measure binding coverage. In particular, a script with all its callbacks mapped to v1 can still need the historical provider to dispatch events, resolve targets or apply changes. Explicit block bodies are a syntactic category. The remaining unclassified callbacks include helpers and indirect registrations. The [synthetic controls](engine/tests/test_rule_inventory.py) run in CI without the stage, private catalog or compiler probe.

[Final standings](engine/core/src/placement.rs) now use the same core simulation loop in isolation and through the historical adapter. It works on an unrecorded copy after the local player's result, scans only other seats and preserves unknown ranks on an incomplete table. The provider still supplies actions, the bot strategy and game state.

## Migration order

1. **Host removal and engine independence in parallel.** Keep the detached target free of the host and isolate the remaining [native dependencies](native/README.md#host-dependencies). For the engine, require a complete headless session, a result, a readable replay and a second clean start without the private QA provider. Preserve 0.6.26 and the switch for comparisons. The two-seat check covers only the common session driver.
2. **Integration.** Verify startup, session exit, recovery and a second game on a clean machine without the former host or an existing developer checkout. Check presentation separately with matching commands, task observations and visual evidence. Keep the native adapter optional. Limit the product to Battlegrounds.
3. **Distribution review.** Inventory the exact files, dependencies, permissions and notices. Check installation and removal in a clean environment and confirm that the reviewed package contains no private QA inputs or personal data. Local test output stays private pending that review.

Keep season changes out of the compatibility baseline.

See [release notes and attribution](engine/RELEASE.md) for the origin of this work and the limits of the current build.
