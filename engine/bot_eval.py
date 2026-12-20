"""Run the offline bot comparison in a staged QA workspace with a verified test catalog.

One decimal uint32 per line in a UTF-8 text file. Never collects client logs or sends data.
Set SOLOSTONE_TAVERN_TEST_CATALOG as for the other historical-rule checks.
"""
import argparse
import csv
import os
from pathlib import Path
import statistics
import subprocess

CRATES = Path(__file__).resolve().parent / "crates"


def compare(crates, seeds, seven):
    for name in ("policy.rs", "intervene.rs", "bot_checks.rs"):
        rel = Path("tavern-session/src") / name
        if (crates / rel).read_text("utf8") != (CRATES / rel).read_text("utf8"):
            raise ValueError(f"Refresh the staged policy before running the comparison ({name})")
    env = dict(os.environ, TAVERN_BOT_SEEDS=str(seeds.resolve(strict=True)))
    env.pop("TAVERN_BOT_SEVEN", None)
    if seven:
        env["TAVERN_BOT_SEVEN"] = "1"
    proc = subprocess.run(
        ["cargo", "test", "--release", "--offline", "--locked", "--workspace",
         "--features", "tavern-catalog/qa-fixture", "--lib", "policy::bot_checks::compare_seeds",
         "--", "--exact", "--ignored", "--nocapture"],
        env=env, cwd=crates, stdout=subprocess.PIPE, text=True, encoding="utf8",
    )
    if proc.returncode:
        raise SystemExit(proc.stdout[-1500:])
    return [line[4:] for line in proc.stdout.splitlines() if line.startswith("BOT,")]


def summarize(lines):
    games = {"baseline": {}, "candidate": {}}
    for row in csv.DictReader(lines):
        policy = row.pop("policy")
        game = games[policy].setdefault(int(row["seed"]), {})
        turn = int(row["turn"])
        if turn in game:
            raise ValueError("Duplicate turn in output")
        game[turn] = {k: int(v) for k, v in row.items()}
    if not games["baseline"] or games["baseline"].keys() != games["candidate"].keys():
        raise ValueError("Missing or unpaired games")
    print(f'{len(games["baseline"])} paired seeds. Seat 0 uses the baseline on both sides.')
    for policy, group in games.items():
        ranks = [game[1]["reference_place"] for game in group.values()]
        print(f"{policy}  seat 0 mean place {statistics.mean(ranks):.3f}  "
              f"top four {sum(p <= 4 for p in ranks)}/{len(ranks)}")
    print("turn policy     games seats tier1% avg_tier board_atk+hp seat0_hp+armor")
    for t in (2, 3, 5, 7, 9, 11, 12, 13):
        # Only include a seed when both runs reached this turn with a measured opponent.
        paired = [seed for seed in games["baseline"]
                  if all(t in g[seed] and g[seed][t]["rivals"] for g in games.values())]
        if not paired:
            continue
        for policy, group in games.items():
            rows = [group[s][t] for s in paired]
            def total(k):
                return sum(r[k] for r in rows)
            n = total("rivals")
            print(f"{t:4} {policy:9} {len(rows):5} {n:5} {100*total('tier_one')/n:6.2f} "
                  f"{total('tier_sum')/n:8.2f} {total('board_stats')/n:12.2f} "
                  f"{total('reference_life')/len(rows):14.2f}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("seeds", type=Path)
    parser.add_argument("--crates", type=Path, default=CRATES, help="Staged engine/crates directory")
    parser.add_argument("--seven", action="store_true", help="Enable Tier 7 for all eight seats")
    parser.add_argument("--csv", type=Path, help="New file for the per-seed and per-turn measurements")
    args = parser.parse_args()
    data = compare(args.crates, args.seeds, args.seven)
    summarize(data)
    if args.csv:
        with args.csv.open("x", encoding="utf8", newline="\n") as output:
            output.write("\n".join(data) + "\n")
