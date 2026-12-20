# M26 local build

Keep the four payload files together and open TavernPractice.exe. The launcher checks the offline host and the
external catalog before it can play a game. The seed picker is optional.

## Starting with a recorded seed

1. Choose **Import BG seeds** and open a local Power.log or Power_old.log under the game's
   Logs folder. The picker reads the selected file locally. There is no need to share the log.
2. Select the match by its start time and seed. The latest valid match in that file is
   selected first. Choose **Random seed** to cancel.
3. Start offline practice. The selected number is consumed by the first lobby. The profile
   treats it as a practice game. The next game has a fresh seed.

The reader uses the game entity's GAME_SEED and the GT_BATTLEGROUNDS mode from the same
GameState block. It ignores ranked matches, duplicate PowerTaskList events and incomplete
records. It sends only the seed to the offline host. A seed starts the local simulator.
Reproducing a run also depends on the rules, card pool, random number generator, player
choices and opponents. It does not restore a live match.

## Buff details

Hover a minion to read the native enchantment banner. Contributions from the same source
are combined. A stat reset replaces older contributions. Unattributed changes are listed
as adjustments. Current damage is excluded. Existing enchantments such as Blood Gems
remain separate native attachments. Their totals can describe the same change as a source
entry, so do not add the two lists together.

## Local checks

Build with check_local.py using a verified M26 source payload and the corresponding
locally built session executable. The build runs synthetic log import and launcher recovery
tests. Run TavernPractice.exe --check with the local catalog to verify the offline host and
draft without starting the game. The packet tests in native/check_table.ps1 check the
banner keys, expiry, replacement and combat snapshots. Check long lists and positioning
visually in the native game before release.
