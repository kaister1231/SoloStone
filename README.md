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
```

The first command runs old against old as a control, then old against the candidate. It also runs query, replay, input isolation and failure tests. A successful Windows run writes a local pairing receipt. Only verified builds can participate in the switch and recovery checks. No native board launches. Re-run verification after changing either artifact.

## Inspect a recruit effect

`Session::set_tracing(true)` enables an in-memory log for the current revision. Use the snapshot immediately after a successful command. A read can advance the table, while the previous publication remains available until another command replaces it. A rejected publication changes neither.

`trace_buffs.py` runs a seeded table with automatic decisions for all seats. It saves a numeric CSV under `private/tavern/checks` only with `--report`. Sort by step and event offset. Group by owner and target within a run. Turn is captured at the write. Entity identifies the underlying minion and target identifies its current zone handle. Source is a provider-local card index and may be blank. Compare attack, current health and maximum health before and after each write. Separate writes can cancel out.

The first M4 probe observes effective changes through the recruit buff operation, before nested listeners. It omits preview clones, no-ops and combat. It cannot establish that a visual effect played. Direct assignments, aura recomputation and other independent mutation paths still need separate coverage. Seed 722 has a regression fingerprint for this local implementation. A matching fingerprint confirms repeatability only.

## Migration order

1. Keep the 0.6.26 reference immutable and keep old/new switching available.
2. Extend write coverage and correlate committed events with independent presentation observations. Keep new rules out of the compatibility oracle.
3. Replace remaining host services one at a time, preserving an optional native adapter. Test every replacement without launching a client first.
4. Evaluate season changes in a separately versioned provider after the refactor. Keep rules, data provenance and visual checks separate.

See [release notes and attribution](engine/RELEASE.md) for the origin of this work and the limits of the current build.
