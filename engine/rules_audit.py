"""Inventory the pinned historical Rust dependency. No game data, snippets or approvals."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from uuid import uuid4

import code_stage
from legacy import stage
from release_audit import CARD_ID

# Code-only subset of the M0 upstream archive. The full archive hash in
# legacy/baseline.json also covers data, which this check must never read.
UPSTREAM_CODE = "399afd1e408b9aced46d5b2208987479a40d40425040ee138a89d834b9334def"
MARKERS = {
    "game_id": CARD_ID,
    "include": re.compile(rb"\binclude(?:_str|_bytes)?\s*!"),
    "test": re.compile(rb"#\s*\[\s*test\s*\]"),
    "host_access": re.compile(rb"\bstd::(?:fs|env|net|process)\b"),
    "non_ascii": re.compile(rb"[\x80-\xff]"),
}


def markers(data):
    # Hints only. Literals can be assembled or hidden behind macros. Comments
    # can match as well. Report line numbers without recording source text.
    hits = {}
    for number, line in enumerate(data.split(b"\n"), start=1):
        for key, regex in MARKERS.items():
            if regex.search(line):
                hits.setdefault(key, []).append(number)
    return hits


def inventory(m0, qa, upstream=None):
    layers = {"m0": m0, "qa": qa}
    if upstream is not None:
        layers["upstream"] = upstream
    if any(set(files) != set(m0) for files in layers.values()):
        raise ValueError("Source file sets differ")
    rows = []
    for path in sorted(name for name in m0 if name.endswith(".rs")):
        rows.append({
            "path": path,
            "sha256": {key: sha256(files[path]).hexdigest() for key, files in layers.items()},
            "qa_markers": markers(qa[path]),
            "review": "pending",
        })
    changes = {"m0_to_qa": sum(m0[r["path"]] != qa[r["path"]] for r in rows)}
    if upstream is not None:
        changes["upstream_to_m0"] = sum(upstream[r["path"]] != m0[r["path"]] for r in rows)
    counts = Counter(key for row in rows for key in row["qa_markers"])
    return {"schema": 1, "files": len(rows), "changes": changes, "marked_files": dict(counts),
            "inputs": {key: stage.digest(files) for key, files in layers.items()}, "rows": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-stage", required=True, type=Path)
    parser.add_argument("--upstream", type=Path, help="Optional pinned source archive directory")
    parser.add_argument("--report", action="store_true", help="Write a new ignored local inventory")
    args = parser.parse_args()
    m0 = code_stage.code_inputs(args.from_stage / "observed")
    upstream = None
    if args.upstream:
        upstream = code_stage.read_code(args.upstream)
        stage.check("Upstream code", upstream, UPSTREAM_CODE)
    qa = code_stage.check_code(code_stage.CODE)
    result = inventory(m0, qa, upstream)
    # Reproduce the slot map from the exact inputs used by the tested provider.
    rebuilt = code_stage.adapt(m0, audit=result)
    stage.check("Rule audit", rebuilt, code_stage.PREPARED)
    print("Declarative callbacks:", json.dumps(
        {k: v for k, v in result["declarative"].items() if k != "bindings"}))
    print("Historical code, all files pending review:",
          json.dumps({k: result[k] for k in ("files", "changes", "marked_files")}))
    if args.report:
        root = stage.REPO / "private/tavern/checks"
        root.mkdir(parents=True, exist_ok=True)
        path = root / f"rules-{uuid4().hex[:12]}.json"
        with path.open("x", encoding="utf-8") as out:
            json.dump(result, out, indent=2)
        print("Local inventory:", path.name)


if __name__ == "__main__":
    main()
