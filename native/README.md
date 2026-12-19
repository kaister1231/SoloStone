# Native adapter

**The engine can be checked independently. The native UI still needs an external SoloStone host.** This directory contains source and offline QA tools. It supplies no host, client, card catalog or installable plugin.

## Source checks

From the repository root, with Python 3.10 or later, run

```sh
python -B native/check_boundary.py
python -B -X utf8 native/test_qa.py
```

The first command checks the registration guards, reflected host type names and engine entry point names. It does not load DLLs or validate signatures. Add `--check-host ROOT` to check for a nonempty `BepInEx/plugins/SoloStone.Plugin.dll` under an explicit root. Missing or empty files give exit 2. A successful file check says nothing about compatibility. The second command tests log analysis with synthetic inputs.

## Host dependencies

Both `LocalLobby` and `PracticeBoard` declare `solostone.plugin`. The lobby also resolves these members at runtime.

| Source | Required interface |
| --- | --- |
| LocalLobby | `NativeUIProbe.Active` and `NativeHomeUI` methods `ShowModeTooltip`, `HideModeTooltip`, `LabelFanModes`, `DisableMode` |
| LobbySession | `NativeUIProbe.Profile`, its `PendingRewardPresentation` and `Pending` properties, and `NativeUIProbe.RouteFinishedMatchToPicker` |
| CustomRules | `NativeCollectionStatus.BarVisible`, `NativeHiddenEntries.Hide` and `Applies` (guide handling also uses the first parameter's `Id` field), `NativeHelpUI.Create` and `ScreenRect(GameObject, bool)` |

## Compile and packet checks

The default Rust build does not run these Windows scripts. `build.ps1` requires a host, BepInEx, Harmony, managed client references and a trusted local board library. It defines `TAVERN_COMPILE_CHECK`, excluding plugin registration from both DLLs, and runs [the release audit](../engine/release_audit.py). It never deploys the outputs. Compilation cannot test reflected host members or a playable match.

`check_table.ps1` uses managed references and the board library for packet tests. It does not need the host plugin. Without `-Definitions` its coverage is synthetic. Optional `-Admission -AdmissionRoot PATH` requires .NET 10 and an explicit external SoloStone source checkout for the R7 validator. See [QA notes](QA.md) for scope and limitations.

## Local storage

This adapter uses separate per-user directories under `%LOCALAPPDATA%\TavernStandalone`. The profile book lives in `Profiles`. Opt-in gift diagnostics go to `GiftReadback`. The adapter does not import, modify or delete older SoloStone profiles. Missing local application data disables persistence instead of writing relative to the process directory.
