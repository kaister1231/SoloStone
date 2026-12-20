# Native adapter

**The session channel can run independently. The native UI still needs an external SoloStone host.** This directory contains source and offline QA tools. It supplies no game client, catalog or installable plugin.

The [M13 check](../README.md#m13-managed-host-and-engine-boundary) compiles a console diagnostic with the same `EngineBinding` and `SessionChannel` used by the lobby. It needs no Unity or game assemblies. The interactive check uses synthetic rows. The private harness in `ChannelCheck.cs` separately verifies full-session rows in memory. Neither check installs a plugin or touches player profiles.

## Source checks

From the repository root, with Python 3.10 or later, run

```sh
python -B native/check_boundary.py
python -B native/check_boundary.py --json
python -B native/test_boundary.py
python -B -X utf8 native/test_qa.py
```

The source check lists registration guards, reflected host types and engine entry point names. JSON mode is source-only. The boundary tests change in-memory copies to check for accidental host dependencies and missing launch guards. Add `--check-host ROOT` to the plain source check to look for a nonempty `BepInEx/plugins/SoloStone.Plugin.dll` under an explicit root. Missing or empty files give exit 2. A successful file check says nothing about compatibility. The final command tests log analysis with synthetic inputs.

## Host dependencies

The ordinary reference build omits [LegacyHost.cs.in](LegacyHost.cs.in) entirely.
The lobby has no plugin registration or startup path in this configuration. The
installed-host build adds that file for registration, offline state, pending profile
checks, the results route and guide/token visibility. Its launch guards remain mandatory.
The historical PracticeBoard diagnostic is excluded from play builds.
TAVERN_LOBBY_* settings take priority. Only the compatibility entry reads the old
SOLOSTONE_LOBBY_* names. The packet checks compile without either host or client startup.

| Compatibility adapter responsibility | Required interface |
| --- | --- |
| Offline state | `NativeUIProbe.Active` |
| Pending state and return route | `NativeUIProbe.Profile`, its `PendingRewardPresentation` and `Pending` properties, and `NativeUIProbe.RouteFinishedMatchToPicker` |
| Visibility | `NativeHiddenEntries.Hide` and `Applies` (guide handling also uses the first parameter's `Id` field) |

The [home button](LocalLobby.cs.in) uses the client's Box and scroll hover events. In a settled offline hub it restores the local caption and its original layout after drawer refreshes and rebinds the release listener when the event list changes. Other buttons retain their original handlers and route guards. On Windows, `test_boundary.py` exercises the production callbacks with UI doubles. Check the actual caption position, hover and click after returning to the hub in a private session.

The [lobby settings control](CustomRules.cs.in) uses the client bar directly. During a settled local lobby it activates a dormant bar and refreshes its currency layout once. The adapter releases this layout on transition, replacement, offline shutdown or teardown and leaves an already owned bar alone. On Windows, `test_boundary.py` compiles these methods with UI doubles and checks late loading, cleanup, direct scene handoff and failure recovery. The actual gear position, menu clicks and return from gameplay still require visual confirmation.

[GalleryControl](GalleryControl.cs.in) keeps a disabled copy of a custom settings row for the local gallery test option. Its button adds a selected item to the simulated hand for the current session only. It has no account or collection write path. Each session gets a separate button with bounds projected by the active bar camera. The Windows check `python -B -X utf8 native/test_gallery_control.py` compiles the production helper and grant methods with test doubles. It covers event isolation, repeat clicks, cleanup and geometry. Live rendering and input hit testing still require observation.

## Compile and packet checks

The default Rust build does not run these Windows scripts. `build.ps1` accepts BepInEx and Harmony references, managed client references and a trusted local board library independently of the host plugin.

```powershell
pwsh -NoProfile -File native/build.ps1 -ManagedDirectory $managed -LoaderDirectory $core -BoardLibrary $library -OutputDirectory $out
```

This mode defines `TAVERN_COMPILE_CHECK`, excludes registration, refuses every launch root and runs [the release audit](../engine/release_audit.py). The existing `-OfflineRoot` form also defaults to compile-only. Only a verified installed host supports `-LocalSession`. Reference directories and local play are mutually exclusive. Compilation cannot test reflected host members or a playable match.

`check_table.ps1` uses managed references and the board library for packet tests. It does not need the host plugin. Without `-Definitions` its coverage is synthetic. Optional `-Admission -AdmissionRoot PATH` requires .NET 10 and an explicit external SoloStone source checkout for the R7 validator. See [QA notes](QA.md) for scope and limitations.

## M7 private native session

Use Windows x64, PowerShell 7 (`pwsh.exe`), the [verified engine pair](../README.md#compare-against-0626) and an existing registered SoloStone offline installation with its launcher, host plugin and `LocalLobby.dll`. Close the game and launcher. From the repository root, use the same reference directory as the verification run.

```powershell
python -B -X utf8 native/play_local.py --from-stage "$env:TAVERN_REFERENCE_ROOT" --prepare &&
python -B -X utf8 native/play_local.py --from-stage "$env:TAVERN_REFERENCE_ROOT" --play
```

1. `--prepare` rechecks the pairing receipt and frozen inputs, builds only the lobby with `TAVERN_LOCAL_PLAY` and checks two consecutive games through the candidate ABI. This step does not launch the client or verify rendering.
2. `--play` checks the SHA-256 hashes of the candidate, prepared lobby, host plugin and original lobby. It backs up and temporarily replaces only `LocalLobby.dll`, then starts the installed offline launcher. Select **Play** there and start a match from the Battlegrounds lobby. F9 belongs to a separate practice board plugin. The lobby verifies the engine hash again when loading it. Only the launched session receives the local engine and catalog paths. No test seed or scripted moves are set.
3. Keep the terminal open. Close both the game and launcher and wait for confirmation that the previous lobby was restored and verified. If the controller was interrupted, close both before running recovery.

```powershell
python -B -X utf8 native/play_local.py --restore
```

Keep `private/tavern/native/local` intact until restoration succeeds. It holds the backup and pending recovery record. The next `--play` attempts recovery first. A pending record blocks `--prepare` until recovery. Recovery refuses to overwrite a lobby changed by another program.

### Verify an ordinary opening

Use a fresh adapter log from the matching build. Pick a hero with a normal three-gold opening. Buy one minion for three gold, play it without extra summons or other actions, and end the turn. Wait for the four-gold recruit phase. Run the following from the repository root.

```powershell
python -B -X utf8 native/check_playable.py --readback "$log"
```

This checks the logged engine identifier and four successive actionable board readbacks in the first match. Each must agree on gold and visible entity counts. Intermediate animation frames can be incomplete. The check cannot identify individual cards from counts, prove combat outcomes, or verify rendering. The detailed handoff check in [QA notes](QA.md) needs additional traces that ordinary sessions do not emit.

## Compare state and client tasks

Use one completed offline Power.log and its matching adapter log. Set the first two variables to the file paths. Generate a fresh private report directory from the repository root.

```powershell
$out = Join-Path 'private/tavern/checks' ('review-' + [guid]::NewGuid().ToString('N'))
python -B -X utf8 native/lint_match.py "$power" --adapter "$adapter" --out "$out" --strict
python -B -X utf8 native/effect_review.py "$power" --lint "$out/验收明细.json" --out "$out/tasks.json" --strict
```

Check both exit codes. The second pass validates the original findings and writes a new summary. It pairs state and later tasks once per occurrence within a game, phase, turn and nested block. It checks target, stat, delta, absolute value and relative order even when several stat updates share one lint entry. Named effects also require the same source, resource and ordered targets. A missing stream stays unknown. Strict mode fails on an incomplete stream, high findings, missing or extra pairs, or reordering. It does not measure elapsed playback time.

Open the review rows by local line and task line. A matching task confirms that the log recorded processing. A change without separate presentation evidence stays on the review list even after a successful task match. All such reports keep rendering marked unobserved. Do not infer the buff source solely from the enclosing attacker.

## Local storage

This adapter uses separate per-user directories under `%LOCALAPPDATA%\TavernStandalone`. The profile book lives in `Profiles`. Opt-in gift diagnostics go to `GiftReadback`. The adapter does not import, modify or delete older SoloStone profiles. Missing local application data disables persistence instead of writing relative to the process directory.
