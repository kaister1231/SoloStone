# M26 local build

Keep the four payload files together and open TavernPractice.exe. The launcher checks the offline host and the
external catalog before it can play a game. The seed picker is optional.

## Repeating the most recent local game

Pick **Last local game** in the seed list to start again at hero selection. The default
is still random. After a successful hero pick the offline plugin replaces the previous
seed in %LOCALAPPDATA%/TavernStandalone/Seeds/last.txt. This local file holds only the
number. Use the same rules and make the same choices to try to repeat a run. Older
builds did not save random seeds. Opening the launcher or cancelling a draft does not
replace the saved number.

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

Hover a minion to see individual enchantments below its card. Each native panel uses the
effect or creator portrait, title and effect text. Repeated buffs from the same source
share a total. A Dark Gift can show its cumulative bonus below the original rule. Blood
Gems and magnetic attachments already show their own stats. Changes without a dedicated
effect use the source or host portrait and a short description, including the stats carried
over by a triple. A stat reset replaces older bonuses. Current damage is excluded.

## Local checks

Build with check_local.py using a verified M26 source payload and the corresponding
locally built session executable. The build runs synthetic log import and launcher recovery
tests. Run TavernPractice.exe --check with the local catalog to verify the offline host and
draft without starting the game. The packet tests in native/check_table.ps1 check the
effect definitions, portrait source IDs, stacking, expiry, replacement and combat snapshots.
For a full portrait lookup, set SOLOSTONE_TAVERN_TEST_CATALOG to the selected local catalog
and use a fresh private test directory. In diagnostic mode, check the hover panel asset
callbacks. Verify icons, long lists and positioning on the native board before release.
