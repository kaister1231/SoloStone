# M26 client compatibility

Run `python compat/check.py` to compare US and EU Battle.net hsb metadata with the reviewed baseline. Exit 0 means no program review needed, 2 means review needed (the workflow deliberately fails), other errors mean unknown. Scheduled runs require the workflow on the default branch and Actions enabled. Cloud jobs never receive client files.

On a Windows test machine with a separately registered SoloStone offline copy, run

    python compat/check.py --payload "path/to/M26/payload" --patch candidate.diff

Supply the reviewed M26 Source.zip and TavernSession.exe in that directory. The probe builds only in a temporary directory against the registered offline references. The live installation stays untouched. A newer 37.2 patch with changed managed assembly can produce a local diff against the archived packaging sources after compilation and synthetic slot recovery tests. Use a new output filename each time. An unchanged baseline produces no diff. Same-version binary drift, host changes, other minor versions and major changes require manual review. No automatic downgrade or download.

The registration version is a candidate label. Compilation cannot validate runtime reflection, independent client identity, or all safety checks. Before promotion verify the actual build and SoloStone client policy, then test launch, recruitment, combat, return and plugin restore on a disposable offline copy. Only then review new pins and update the baseline. Keep gameplay, catalog and season changes on feature/content-updates. Never commit a client or local payload.

For 37.2.2.260747.258741 the data build is 260747 and the program build is 258741. The recorded session reported product 37.2.0.0 and data code 37202. Inspect a session locally with `python compat/check.py --session-log Hearthstone.log`. This diagnostic does not change trust decisions. A matching fifth field within 37.2 yields a nonblocking data notice. Exit 0 also covers these notices. Only the recorded tuple is labeled tested-data. Missing program identity outside the exact baseline requires review. Local file pins still apply.

## Independent adapter compile

    python compat/check.py --adapter Source.zip path/to/Managed path/to/core

This offline compile consumes the reviewed M26 adapter snapshot, local managed references and pinned BepInEx and Harmony DLLs. No SoloStone release lookup, registry or executable is used for this check. No DLLs are redistributed. This checks compile-time references only. The legacy M26 runtime still needs its launcher, registration, offline copy and plugin. Keep its checks intact until the independent host has passed startup, game and recovery tests.
