# Offline model arena

Normal games retain the established second-turn leveling and priority formation.
To try adaptive leveling and Monte Carlo positioning in a separate QA process,
use the same stage and external catalog as the standard host and a new directory.

```powershell
python -B engine/host/build_host.py --from-stage $stage --output $build --experimental-bots
python -B engine/host/test_host.py --binary "$build/TavernSession-bot-lab.exe" --catalog $catalog --experimental-bots
```

The mode is selected at build time. It never changes a player's settings or the classic replay policy.

This experiment runs eight automated seats to completion. It uses the same practice preset, game rules, card loader, four hero choices and formation logic as the local session. The model arena keeps the earlier baseline for both sides. The separate paired experiment below exercises the new opponent policy. No live client, account, network service, GPU or client automation is involved.

## Local inputs

Keep the following files outside the repository. This tool does not fetch anything. The build checks source fingerprints, the runner checks the model fingerprint and the host validates the supplied catalog. Use unmodified LF files.

| Local input | Source |
|---|---|
| `pybind.rs` | [AutoTavern v1.0.0 Python binding](https://github.com/MCG-NJU/AutoTavern/blob/fb61201/crates/taverngym-py/src/lib.rs) for the numeric layout and static features |
| `autotavern-observe2.patch` | [asd-HS observation patch](https://github.com/asd-HS/hearthstone-bg-agent/blob/9b96cf0c8788d8f3f6caf65b1408b11f8fbee3b3/patches/autotavern-observe2.patch) |
| `model.py`, `recurrent.py` | [asd-HS inference code](https://github.com/asd-HS/hearthstone-bg-agent/tree/9b96cf0c8788d8f3f6caf65b1408b11f8fbee3b3/src/hearthstone_bg_agent) |
| `policy-0750.pt` | [Model card and SHA-256](https://huggingface.co/asd-HS/hearthstone-bg-agent) |

The upstream model card limits the checkpoint to non-commercial research and educational use. Keep the [asd-HS license](https://github.com/asd-HS/hearthstone-bg-agent/blob/9b96cf0c8788d8f3f6caf65b1408b11f8fbee3b3/LICENSE) and [AutoTavern license](https://github.com/MCG-NJU/AutoTavern/blob/fb61201/LICENSE) with the local sources. Keep all builds and inputs private, outside release packages.

The checkpoint targets AutoTavern `fb61201`. We use its observation extension against our pinned 37.0.2 provider. All 3,983 card IDs matched **in order** in the two input files checked during development. The two files had 145 differing card records. There is also a zero embedding for an empty slot. This is a cross-version experiment. Recheck the ordered vocabulary, action indices, public view and card features before changing either fingerprint.

## Run locally

Use the same Rust toolchain and offline Cargo cache as the session build. The stage argument points to the existing private source stage containing `observed`. The inputs directory contains the five files above. Use an isolated Python environment with NumPy and PyTorch (tested with Python 3.11, NumPy 2.4.6 and CPU PyTorch 2.16.0). The pinned model loader uses `weights_only=True`.

```powershell
python -B engine/lab/build_arena.py $stage $inputs $output
python -B engine/lab/demo.py "$output/arena.exe" $inputs $catalog
python -B -m unittest discover -s engine/lab
```

The demo accepts a seed or a local `tavern-match-v1` file. It reuses the recorded seed and standard or tier-seven rules. All seats make fresh decisions. A changed policy can change subsequent random draws. Sandbox economy rules and incompatible catalogs are rejected.

## Compare strategies

```powershell
$arena = "$output/arena.exe"
python -B engine/lab/compare.py $arena $catalog $inputs --match $record --threads 4 --seats 254
python -B engine/lab/compare.py $arena $catalog $inputs --start 54001 --count 6 --threads 4 --csv regular.csv
python -B engine/lab/compare.py $arena $catalog $inputs --start 54001 --count 6 --threads 4 --seven --csv seven.csv
python -B engine/lab/report.py regular.csv seven.csv
```

Repeat the two runs with `--curve 4` and new CSV paths to test handing off after four turns. The network observes the opening actions using its forced-action interface. Default masks 85 and 170 alternate four seats and then swap on each seed. Mask 254 puts models in seats 1–7 with seat 0 as the current-strategy control (zero-based CSV indices). Only complementary four-seat pairs belong in the paired report. Seed-level wins compare the sum of placements across both games. The two modes reuse seeds, so their results are correlated.

Each network seat has fresh recurrent state and shares only the read-only model. Decisions use the normal player observation and native legal mask for actions 0–195. Both policies use the existing legal positioning pass. A pending end-of-turn reorder does not ask the model for another end decision. The model has a safety stop at 36 actions when ending is legal. The arena fails on an invalid action, truncated combat or incomplete ranking. CSV timings cover complete simulated games after load, including the ordinary seats and combat.

Use placement, top-four rate and first places together. A higher first-place count alone can hide a higher early-elimination rate.

## Paired rule-policy experiment

Run these commands from the repository root with the local pinned source stage and an existing verified catalog. Choose a fresh results directory. The duel program does not require weights or a client.

```powershell
python -B engine/lab/duel.py build $stage $build
python -B engine/lab/duel.py run "$build/duel.exe" $catalog $results --threads 6
python -B engine/lab/duel.py report $results
```

The default schedule runs 256 regular and 128 seven-tier seeds with the same rules and four hero options for every seat. Each seed gets three paired comparisons, for a total of 2,304 complete lobbies. Seats alternate policies and reverse in the second game. All eight seats use the opponent policy, including seat zero. In normal play, the player seat and classic replay still use the original policy.

The control keeps the turn-two curve and priority sort. Mode 1 changes upgrade timing, mode 2 adds position search and mode 3 enables both. The timing prior uses aggregate upgrade opportunities observed in four games. Thin buckets abstain. Search uses the acting seat's observations from its last three turns. It compares single insertions to the front or back against holding the current formation. The first pass samples 12 battles per option, then up to two challengers and the control get 24 fresh paired trials. Scores include draws, damage and lethal risk. Combat samples use an isolated game with approximate tier, effects and historical opponents. They cannot predict this turn's shop or board.

The report groups results by seed and mode. Timing includes thread startup. To repeat the experiment with fresh seeds, set `--start`, `--regular` and `--seven`. The first seven-tier seed is the start plus 2,500. Keep seed files and reports local.
