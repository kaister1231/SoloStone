"""Compare public card-table metadata only. No art, text or client files are emitted."""
import json
import re
import sys
from pathlib import Path


def table(path):
    rows = json.loads(Path(path).read_text(encoding="utf-8"))
    return {row["id"]: row for row in rows}


def measure(content, old, new):
    section = content.split("## Shop minions", 1)[1].split("## ", 1)[0]
    ids = set(re.findall(r"^\| [1-6] \| ([^ ]+) \|", section, re.MULTILINE))
    if len(ids) != 244 or not ids.issubset(old):
        raise ValueError("Expected the 37.0.2 reference set")
    pool = {key for key, row in new.items()
            if row.get("type") == "MINION" and row.get("isBattlegroundsPoolMinion")
            and 1 <= row.get("techLevel", 0) <= 6}
    overlap = ids & pool
    numeric = ("attack", "health", "techLevel")
    other = ("text", "mechanics", "races")

    def changed(fields):
        return sum(any(old[key].get(f) != new[key].get(f) for f in fields) for key in overlap)

    return {
        "catalog": len(ids),
        "ids_still_present": len(ids & new.keys()),
        "same_dbf_id": sum(old[key]["dbfId"] == new[key]["dbfId"] for key in ids & new.keys()),
        "pool_tag_intersection": len(overlap),
        "numeric_difference": changed(numeric),
        "text_or_tags_difference": changed(other),
        "any_difference": changed(numeric + other),
    }


if __name__ == "__main__":
    content_path, before, after = sys.argv[1:]
    print(json.dumps(measure(Path(content_path).read_text(encoding="utf-8"),
                             table(before), table(after)), indent=2))
