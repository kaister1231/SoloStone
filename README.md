# Tavern Standalone

This is a local engineering workspace for the Battlegrounds practice engine. It preserves the 0.6.26 interface for comparison. The standard build is a core and an ABI shell. A full policy simulation requires a separate historical QA fixture. The native board still needs an external SoloStone host.

This repository contains no ladder implementation, game client, card catalog, client extraction utility, installation flow or public game package. Nothing here changes an installed game.

## Project layout

| Area | Responsibility |
| --- | --- |
| [Core](engine/core/src) | Command validation, transactional state, revisions, player and bot scheduling, typed events, queries |
| [Standard adapter](engine/src) | Stable ABI with explicit unavailable responses when a rules provider is absent |
| [Historical adapter](engine/crates/tavern-session) | Bind the shared driver to a pinned private rules provider for compatibility testing |
| [QA inputs](engine/legacy) | Check a separately prepared baseline by digest without a parent Git checkout |
| [Native adapter](native/README.md) | Optional C# source, host contract checks and offline log analysis |
| [Data and release boundary](engine/RELEASE.md) | Provenance, separation of builds, storage and distribution status |

## Verify the independent core

Use Python 3.11 or later and a Rust 1.98 toolchain with Cargo on PATH. Run these commands from the repository root. The clean check uses a small allowlist, a fresh Cargo home and an offline dependency graph.

```powershell
python -B -X utf8 engine/candidate.py --verify-clean
python -B -X utf8 engine/tests/test_driver_faults.py
python -B -X utf8 engine/tests/test_trace_buffs.py
python -B -X utf8 engine/tests/test_effect_stream.py
python -B -X utf8 native/check_boundary.py
python -B -X utf8 native/test_qa.py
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

Instrumentation is confined to [specific methods](engine/observer_patch.py) in a separately prepared QA copy. It cannot see every direct assignment, expiry, transformation, scripted heal or keyword removal. No frame or rendering result is inferred. The historical ABI, catalog and original reference remain unchanged.

## Migration order

1. Keep the 0.6.26 reference immutable and keep old/new switching available.
2. Extend write coverage and correlate committed events with independent presentation observations. Keep new rules out of the compatibility oracle.
3. Replace remaining host services one at a time, preserving an optional native adapter. Test every replacement without launching a client first.
4. Evaluate season changes in a separately versioned provider after the refactor. Keep rules, data provenance and visual checks separate.

See [release notes and attribution](engine/RELEASE.md) for the origin of this work and the limits of the current build.
