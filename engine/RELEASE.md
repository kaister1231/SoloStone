# Local refactor checkpoint

This workspace is for development and regression testing. It has no public release, packaged client, client extractor or network service. Its standard library cannot start a match by itself. No client installation or player profile is required to run its independent checks.

## Origin

This tree derives from the Battlegrounds practice work at revision `96c08893469703c431af93e28b29ef04ef9c2fb4`. The previous paths were `sim/practice/tavern`, selected files from `sim/practice/native` and the separate policy preset. They now live in `engine`, `native` and `policies`. The original working tree and its 0.6.26 baseline remain outside this repository. See [baseline identifiers](legacy/baseline.json) for the original revisions and input digests.

The extraction changes the directory layout, build and audit roots, external reference selection, native storage locations, and the typed trace and tests for recruit and combat writes. It omits the general game host, menus outside the adapter, installer and ladder. The C# adapter retains explicit host dependencies.

[NOTICE](../NOTICE) and [the additional permission](../LICENSE-ADDITIONAL-PERMISSION.md) preserve the upstream text. Their paths and inventory refer to the original project. The upstream source notice identifies AGPL-3.0-or-later and states that the plugin and installer exception does not extend to the practice subtree. No broader permission is asserted here. See [LICENSE](../LICENSE), [the license texts](../LICENSES) and [third-party notices](THIRD_PARTY_NOTICES.txt). The QA simulator and registry licenses are recorded separately. This repository is unofficial and has no affiliation with or endorsement from Blizzard Entertainment. Hearthstone and the corresponding game assets belong to their respective rights holders.

## Inputs and outputs

- The standard graph contains only two local packages. Check clean rebuilds and paths with `candidate.py --verify-clean`.
- The QA graph uses an explicit external, frozen reference. The importer checks the source digest and prepares a separate code-only copy under ignored storage. The catalog stays external. There is no data discovery, fallback catalog or download. Only the QA graph enables the historical provider.
- The candidate graph and the reference DLL are local test artifacts. The comparison, trace reports, receipts and build directories belong under `private/`. Never add these files, the fixture or player data to a source commit.
- The [M7 native session](../native/README.md#m7-private-native-session) uses the verified private QA graph and an existing registered offline launcher. It leaves the standard graph unchanged. The session adapter, engine, external catalog, local receipts and recovery copies stay private. ABI checks alone cannot establish client behavior.
- The native adapter keeps its own per-user profiles and does not migrate old saves automatically. Restoring the previous lobby plugin leaves those profiles in place.
- A passing audit is evidence for the particular checks it ran. It grants no rights to third-party content or client integration. Distribution of a native build is outside this checkpoint.

## Season backlog

The frozen provider stays at 0.6.26. Keep the [37.2.2 patch notes](https://hearthstone.blizzard.com/en-gb/news/24323167/3722-patch-notes) as a separate comparison target. The [pinned simulator revision](https://github.com/MCG-NJU/AutoTavern/commit/1c2086a997afde46d68c6c5992cab194ddcfce88) and [community revision](https://github.com/PrentendYan/taverngym-37.2/commit/c4565f7ef1cf4fbc6344471eed8f63bb9d339d1f) are distinct. The community revision has not been imported or certified. Verify provenance, version metadata, keyword changes and separate expected results before considering a provider update.
