"""Offline 4v4 policy experiment. Each seed is repeated with every seat reversed."""
import argparse
import csv
import io
import math
from collections import defaultdict
from pathlib import Path
from statistics import mean, stdev
import subprocess

MODES = {1: "升本", 2: "站位", 3: "升本＋站位"}
LOBBIES = {0: "普通", 1: "七星"}
MASKS = (85, 170)


def read(text, seven, mode):
    groups = defaultdict(dict)
    for raw in csv.DictReader(io.StringIO(text.lstrip("\ufeff"))):
        times = list(map(int, raw.pop("search_us").split()))
        r = {k: int(v) for k, v in raw.items()}
        seat, mask = r["seat"], r["mask"]
        active = bool(mask & (1 << seat))
        group = groups[r["seed"]]
        if ((r["seven"], r["mode"]) != (seven, mode) or seat not in range(8)
                or mask not in MASKS or (mask, seat) in group
                or not 0 <= r["changed"] <= len(times)
                or any(t < 0 for t in times) or (times and not (active and mode & 2))):
            raise ValueError("unexpected seat, trial or sample")
        group[mask, seat] = dict(r, active=active, times=times)
    if len(groups) < 2:
        raise ValueError("at least two seed pairs required")
    for seed, group in groups.items():
        for mask in MASKS:
            rows = [r for (m, _), r in group.items() if m == mask]
            if (sorted(r["rank"] for r in rows) != list(range(1, 9))
                    or len({(r["lobby_us"], r["steps"]) for r in rows}) != 1):
                raise ValueError(f"incomplete or inconsistent lobby {seed}/{mask}")
    return groups


def interval(values):
    center = mean(values)
    radius = 1.96 * stdev(values) / math.sqrt(len(values))
    return f"{center:+.2f} [{center-radius:+.2f}, {center+radius:+.2f}]"


def report(folder):
    lines = ["# 升本节奏与站位实测", "",
             "每局四家实验策略对四家现有人机，第二局对调全部座位。八个座位都由人机控制。",
             "对照组沿用第 2 回合升本和现有启发式站位。两边共享初始种子，决策分叉后商店与对手可能变化。",
             "下表均为实验组 / 对照组。前四率差按每个种子的两局合并计算，单位为百分点，括号内为近似 95% 区间。",
             "区间跨过零时，这批对局无法确认前四率有提升。各组复用种子，不能当成独立样本相加。",
             "", "|模式|策略|局数|平均名次|前四率|前四率差|第一率|",
             "|---|---|---:|---|---|---|---|"]
    details = ["", "## 升本与存活", "",
               "星级只统计仍能在该回合结束招募的席位。血甲为战斗后数值，淘汰按零计。",
               "", "|模式|策略|第 2 回合升本率|第 5 回合平均星级|第 7 回合平均星级|第 9 回合平均星级|第 4 回合血甲|第 8 回合血甲|",
               "|---|---|---|---|---|---|---|---|"]
    perf = ["", "## 站位开销", "", "用时包括站位决策和模拟线程开销。只统计触发搜索的决策。",
            "", "|模式|策略|搜索次数|实际移动次数|均值 ms|P95 ms|",
            "|---|---|---:|---:|---:|---:|"]
    total = 0
    for seven, label in LOBBIES.items():
        expected = None
        for mode, name in MODES.items():
            path = folder / f"duel-{seven}-{mode}.csv"
            groups = read(path.read_text("utf-8-sig"), seven, mode)
            if expected is None:
                expected = set(groups)
                lines.insert(2, f"{label}局有 {len(expected)} 个种子，范围 {min(expected)}–{max(expected)}。")
            if expected != set(groups):
                raise ValueError("different seeds across arms")
            total += 2 * len(groups)
            rows = [r for group in groups.values() for r in group.values()]
            arms = [[r for r in rows if r["active"] == a] for a in (True, False)]

            def both(fn, fmt=".2f"):
                return " / ".join(format(fn(side), fmt) for side in arms)

            def win_rate(side, n):
                return mean(r["rank"] <= n for r in side)

            deltas = [100 * sum((1 if r["active"] else -1) * (r["rank"] <= 4)
                                 for r in group.values()) / 8 for group in groups.values()]
            summary = [label, name, str(len(groups)*2),
                       both(lambda side: mean(r["rank"] for r in side), ".3f"),
                       both(lambda side: win_rate(side, 4), ".2%"), interval(deltas),
                       both(lambda side: win_rate(side, 1), ".2%")]
            lines.append("|" + "|".join(summary) + "|")
            tempo = [label, name, both(lambda side: mean(r["t2"] > 1 for r in side if r["t2"]), ".2%")]
            for key in ("t5", "t7", "t9", "hp4", "hp8"):
                tempo.append(both(lambda side: mean(r[key] for r in side if key.startswith("hp") or r[key])))
            details.append("|" + "|".join(tempo) + "|")
            samples = sorted(t for r in arms[0] for t in r["times"])
            if samples:
                changed = sum(r["changed"] for r in arms[0])
                p95 = samples[math.ceil(len(samples)*.95)-1]
                perf.append(f"|{label}|{name}|{len(samples)}|{changed}|{mean(samples)/1000:.2f}|{p95/1000:.2f}|")
    lines.insert(2, f"共 {total:,} 局。已核验每个种子的两局座位和完整的 1–8 名。")
    return "\n".join(lines + details + perf) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    build = actions.add_parser("build")
    build.add_argument("stage", type=Path)
    build.add_argument("output", type=Path)
    run = actions.add_parser("run")
    run.add_argument("binary", type=Path)
    run.add_argument("catalog", type=Path)
    run.add_argument("folder", type=Path)
    run.add_argument("--threads", type=int, default=4)
    run.add_argument("--regular", type=int, default=256)
    run.add_argument("--seven", type=int, default=128)
    run.add_argument("--start", type=int, default=91000)
    actions.add_parser("report").add_argument("folder", type=Path)
    args = parser.parse_args()
    if args.action == "build":
        import build_arena
        return build_arena.build(args.stage.resolve(), None, args.output.resolve())
    if args.action == "run":
        if (not 1 <= args.threads <= 32 or not 2 <= args.regular <= 2500
                or not 2 <= args.seven <= 5000 or not 0 <= args.start <= 2**32-2500-args.seven):
            parser.error("invalid seed range, sample size or thread count")
        args.folder.mkdir(parents=True, exist_ok=False)
        for seven, count in enumerate((args.regular, args.seven)):
            first = args.start + 2500 * seven
            for mode in MODES:
                cmd = [str(args.binary.resolve()), str(args.catalog.resolve()), str(first), str(count),
                       str(args.threads), str(seven), str(mode)]
                text = subprocess.check_output(cmd, encoding="utf8")
                if set(read(text, seven, mode)) != set(range(first, first + count)):
                    raise ValueError("missing seed")
                (args.folder / f"duel-{seven}-{mode}.csv").write_text(text, "utf8", newline="\n")
    doc = report(args.folder)
    (args.folder / "对照报告.md").write_text(doc, "utf8")
    print(doc)


if __name__ == "__main__":
    main()
