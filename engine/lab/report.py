"""Report paired 4-vs-4 results. One independent comparison per seed, not per seat."""
import argparse
import csv
from pathlib import Path
from statistics import mean


def summarize(rows):
    pairs = {}
    for row in rows:
        key = int(row["seven"]), int(row["curve"]), int(row["seed"])
        mask = int(row["mask"])
        ranks = [int(row[f"seat{i}"]) for i in range(8)]
        if sorted(ranks) != list(range(1, 9)):
            raise ValueError(f"Incomplete lobby {key}")
        if not 0 <= mask <= 255 or mask.bit_count() != 4:
            raise ValueError("Paired comparison requires four seats per policy")
        pair = pairs.setdefault(key, {})
        if mask in pair:
            raise ValueError(f"Duplicate seed/mask {key}/{mask}")
        pair[mask] = ranks
    if not pairs:
        raise ValueError("No results")
    for key, pair in pairs.items():
        if len(pair) != 2 or sum(pair) != 255:
            raise ValueError(f"Missing seat swap for {key}")
    for mode, curve in sorted({key[:2] for key in pairs}):
        group = [pair for key, pair in pairs.items() if key[:2] == (mode, curve)]
        totals = [[], []]
        wins = ties = 0
        for pair in group:
            current = [[], []]
            for mask, ranks in pair.items():
                for p, rank in enumerate(ranks):
                    current[(mask >> p) & 1].append(rank)
            diff = sum(current[0]) - sum(current[1])
            wins += diff > 0
            ties += diff == 0
            for all_ranks, ranks in zip(totals, current):
                all_ranks.extend(ranks)
        yield f"tier7={mode} curve={curve} seeds={len(group)} lobbies={2*len(group)} model_better={wins} tied={ties}"
        for name, ranks in zip(("current", "policy-0750"), totals):
            yield (f"{name:12} n={len(ranks)} mean={mean(ranks):.3f} "
                   f"top4={sum(r <= 4 for r in ranks) / len(ranks):.1%} wins={ranks.count(1)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", nargs="+", type=Path)
    rows = []
    for path in parser.parse_args().csv:
        with path.open(encoding="utf-8-sig", newline="") as file:
            rows.extend(csv.DictReader(file))
    print(*summarize(rows), sep="\n")
