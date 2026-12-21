# Private session process

This test target links the local core, the compatibility adapter and the reviewed historical
provider in one process. The Windows executable accepts a verified external test input and
serves the eleven existing session operations over standard input and output. It has no
client renderer, game entry point, catalog generator, resource reader or downloader.
The native board still needs its existing host. This process is a development artifact.

The generic core owns session transactions and execution of registered control flow.
The historical provider supplies the game state, queries, mutations, downstream triggers and
unmigrated callbacks. The managed binding translates calls and checks the expected executable
digest. It does not supply game rules or establish permission to use third-party content.
See the [project notice](../../NOTICE) and [release boundaries](../RELEASE.md).

Use the existing private QA environment with its reviewed sources and offline build cache.
The scripts below run from this directory. Paths are supplied explicitly. Use the path to
the built executable for BINARY. Place all outputs in ignored, local scratch storage.

    python build_host.py --from-stage REFERENCE --output SCRATCH
    python test_host.py --binary BINARY --catalog LOCAL
    python test_channel.py BINARY LOCAL REPOSITORY
    python check_catalog_origin.py UPSTREAM LOCAL

The two test inputs for the origin check must already exist locally. It compares exact hashes,
metadata, record order and changed fields. It prints only counts and field names.
There is no fallback to an installed client's data, an environment variable or a network service.
Build inputs stay outside the source tree. No test here claims visual or native startup coverage.

The M26 launcher accepts only the original upstream file identified in
[section 9 of the project notice](../../NOTICE#L211). The user supplies the file locally.
The launcher does not download a catalog or run a generator.

The host accepts two exact fingerprints for local testing. One is the external upstream file
at the revision listed in the project notice. The other is the separate frozen QA fixture.
Both inputs remain external. The historical profile runs verbatim. For the upstream profile
only, the session process corrects two stale descriptions and a passive presentation tag in
memory. The rule already implements the active behavior in the historical provider. See the
[37.2 change](https://hearthstone.blizzard.com/en-us/news/24316976/) and the local compat module.
Neither input is rewritten. Two definitions differ between the
profiles, so smoke tests with one profile never substitute for comparisons against the other.
The existing comparison suite continues to require its original unmodified fixture.

## Local Season 15 mechanics preview

This opt-in build still requires the verified historical provider and the pinned local catalog. It appends numeric definitions in memory after input verification. The original file, indices and labels stay unchanged. The preview is a test host with its own filename. Normal builds ignore the season changes.

```powershell
python -B engine/host/build_host.py --from-stage $stage --output $output --check-preview
python -B engine/host/build_host.py --from-stage $stage --output $output --season-preview
python -B engine/host/test_host.py --season-preview --binary "$output/TavernSession-S15-preview.exe" --catalog $catalog
python -B engine/host/check_preview.py --binary "$output/TavernSession-S15-preview.exe" --catalog $catalog --seeds 256
```

The first command uses the existing verified QA fixture from `SOLOSTONE_TAVERN_TEST_CATALOG`. The last two exercise a real host process with the supplied external file. Each seed runs once per lobby mode, with explicit moves so combat frames are emitted. These checks cover the engine protocol, not rendered animations.

For a local Windows preview, use the verified preview binary with the registered offline installation. The launcher pins its digest separately. The preview flag requires `--check-only` and cannot produce an installer.

```powershell
python -B launcher/M26/build.py --check-only --season-preview --managed "$offline/Hearthstone_Data/Managed" --loader "$offline/BepInEx/core" --session "$output/TavernSession-S15-preview.exe" --output $preview
& "$preview/payload/TavernPractice.exe" --check $catalog
```

See the [local test steps](../../launcher/M26/SeasonPreview.md). Both parts use a separate profile and match history. The offline host and plugin recovery lock are shared with the regular launcher.

- [Season 15 rules](https://hearthstone.blizzard.com/en-us/news/24316976/) cover the Resilient damage rule, the bonus keyword rotation and the location where an existing Deity awakens. The tests include attacks from both sides, unrelated damage, keyword transfer and multiple positions.
- [37.2.2 changes](https://hearthstone.blizzard.com/en-us/news/24323167) cover the targeted keyword removal, existing Deity growth, a combat-wide aura, hero damage rewind, Dragon buffs and the refresh effect. Existing base stats change only in the isolated parser.
- `season15_cards.rs` adds 21 normal/golden pairs, five Elemental spells and one generated-only minion. Ordinary forms enter their eligible lobbies. The golden links and generated Ooze never add shop slots. New labels fall back to identifiers in the test host.
- The preview exercises selected Missions, Resilient, Elemental Invocations, bonus keyword triggers, the discounted Pirate, and Aberration discard, summon and Deity effects. It does not replace the entire pool or add the new Deity. Native descriptions, animations and unobserved interactions still require client checks.
- The mixed-target test uses the same actions and expected slots on two seeds. The historical pool uses 780 and this preview uses 791. A read after a combat must match the persistent rows exactly. The projection consumes its trailing animation events once.

### Local coverage audit

After a successful preview test run, `s15-verified-ids.txt` lists the IDs from the compiled additions. Use a private local folder containing the existing training and combat exports. Keep local reports out of releases.

```powershell
python -B engine/host/season15_coverage.py --catalog $catalog --verified "$output/s15-verified-ids.txt" --samples $samples --report "$output/gaps.csv"
```

The CSV ranks missing recruitment IDs by observed occurrences. An ID can appear in many successive snapshots. The report measures whether the engine recognizes all visible cards in a snapshot. It cannot establish action parity or recover server randomness. Combat coverage uses both boards at the start of the recorded fight.

### Evidence for the preview

Use the linked Blizzard changes above for balance deltas. The local observation set includes three full grants in water, air, earth, fire order and a water cast that moved the two Elementals from 62 and 6 Attack to 77 and 12. The tests cover those transitions, capped hands, duplicates and temporary grants. The regular Tentacle was observed at 1/1 without Taunt. Its 2/2 golden stats follow the normal doubling convention pending a direct observation.

Public identifier and mechanic cross-checks include [invocations](https://hearthstone.wiki.gg/wiki/Battlegrounds/Invocation_of_Water), [bonus gains](https://hearthstone.wiki.gg/wiki/Battlegrounds/Driftaway_Djinni), [missions](https://hearthstone.wiki.gg/wiki/Battlegrounds/Ambitious_Cannoneer), [hand targets](https://hearthstone.wiki.gg/wiki/Battlegrounds/Shambling_Shadowfiend), [Ooze](https://hearthstone.wiki.gg/wiki/Battlegrounds/Growing_Ooze) and [its growth](https://hsbg.cards/patch-notes/37.2). No localized card text or imagery is included.
