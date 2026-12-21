"""Measure identity coverage of local, already exported matches. No card text or input records in the output."""
import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path
import re

from check_catalog_origin import UPSTREAM

IDENTIFIER = re.compile(r"[A-Za-z0-9_]{1,90}")


def read_rows(path):
    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def coverage(catalog, verified, samples, report):
    if report.suffix.lower() != ".csv" or report.resolve() in (catalog.resolve(), verified.resolve()):
        raise ValueError("Specify a separate CSV report")
    raw = catalog.read_bytes()
    if sha256(raw).hexdigest() != UPSTREAM:
        raise ValueError("Expected the pinned external input")
    baseline = {c["id"] for c in json.loads(raw)["cards"]}
    rows = verified.read_text(encoding="utf8").splitlines()
    added = set(rows)
    if (not rows or len(added) != len(rows) or baseline & added
            or not all(map(IDENTIFIER.fullmatch, added)) or len(baseline | added) > 4096):
        raise ValueError("Invalid preview additions")
    counts = defaultdict(Counter)
    kinds = {}
    recruit, combat = [], []
    for path, zones, dest in [
        ("训练样本.jsonl", ("hand", "board", "shop"), recruit),
        ("战斗记录.jsonl", ("friendly", "enemy"), combat),
    ]:
        for row in read_rows(samples / path):
            if dest is recruit and row["kind"] != "option":
                continue
            view = row["pre"] if dest is recruit else row
            ids = set()
            for zone in zones:
                for card in view[zone]:
                    key = card["id"]
                    if not key:
                        continue
                    if not IDENTIFIER.fullmatch(key):
                        raise ValueError("Invalid sample ID")
                    ids.add(key)
                    counts[key][zone] += 1
                    if dest is recruit:
                        kinds[key] = "随从" if card["kind"] == "MINION" else "法术"
            dest.append(ids)
    if not recruit or not combat:
        raise ValueError("Need both recruit and combat records")
    result = {}
    for name, sets in [("recruit", recruit), ("combat", combat)]:
        all_ids = set().union(*sets)
        gaps = all_ids - baseline
        current = baseline | added
        result[name] = {
            "snapshots": len(sets), "unique": len(all_ids), "missing_before": len(gaps),
            "covered_by_preview": len(gaps & added), "missing_after": len(gaps - added),
            "complete_before": sum(s <= baseline for s in sets),
            "complete_after": sum(s <= current for s in sets),
        }
    gaps = set(kinds) - baseline
    report.parent.mkdir(exist_ok=True, parents=True)
    if report.is_symlink():
        raise ValueError("Refusing to overwrite a linked report")
    with report.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(["ID", "种类", "版本", "预览状态", "商店出现", "手牌出现", "场上出现", "战斗双方出现"])
        for key in sorted(gaps, key=lambda k: (k in added, -sum(counts[k].values()), k)):
            form = ("时空" if "_Giant_" in key else "金色" if key.endswith("_G") else
                    "衍生" if key == "BG36_305" else "常规或待核")
            c = counts[key]
            writer.writerow([key, kinds[key], form, "已接入" if key in added else "待补",
                             c["shop"], c["hand"], c["board"], c["friendly"] + c["enemy"]])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("catalog", "verified", "samples", "report"):
        parser.add_argument("--" + arg, type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(coverage(**vars(args)), indent=2))
