"""Check unpacked, trusted local build outputs for known data and path markers.

No library is executed. Exit 1 on a hit, 2 on an incomplete check. A clean
result does not establish provenance, licensing or portable runtime behavior.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

# Signature of the normalized rule dependency locked for 0.6.26. No local
# checkout, reference catalog or client installation is needed to run this.
# Locate candidates by the first field offset, then verify the entire blob.
BASELINE = (
    323, 1912576,
    "a19f010f724e8fe96255d1858375cd32ed700a5c37fef398d5a588c2cff91662",
    "01e6574ba69dbb75f5d2a1ce767dbe5c4fc71dcc19f39fc321853975a490aac0",
)
# A drive plus a directory component avoids treating "https://" or isolated
# machine code bytes as paths. Scan wide strings even at odd byte offsets.
PATHS = {
    "ascii": re.compile(rb"(?:[a-z]:[\\/][a-z0-9._ \x80-\xff-]{1,128}[\\/]|/(?:users|home)/[^/\x00\r\n]{1,128}/)", re.I),
    "utf-16le": re.compile(rb"(?:[a-z]\0:\0[\\/]\0(?:[a-z0-9._ \x80-\xff-]\0|.[^\0]){1,128}[\\/]\0"
                          rb"|/\0(?:u\0s\0e\0r\0s\0|h\0o\0m\0e\0)/\0(?:[^/\x00]\0){1,128}/\0)", re.I),
}
ARCHIVES = (b"PK\x03\x04", b"7z\xbc\xaf\x27\x1c", b"Rar!\x1a\x07", b"\x1f\x8b")


def has_baseline(data, signature=BASELINE):
    offset, length, header, digest = signature
    if len(data) < length:
        return False
    view = memoryview(data)
    for match in re.finditer(b'"dbf"', data):
        start = match.start() - offset
        if start < 0 or start + length > len(data):
            continue
        # Limit full-size hashes to likely matches, even on multi-row data.
        sample = view[start:start + length]
        if sha256(sample[:128]).hexdigest() == header and sha256(sample).hexdigest() == digest:
            return True
    return False


PRIVATE_SUFFIXES = (".log", ".bak", ".pdb", ".dmp", ".tmp", ".trace", ".tsv", ".env", ".jsonl")
COMPONENTS = ("LocalLobby.dll", "PracticeBoard.dll", "practice_board.dll")
CARD_ID = re.compile(rb"BG[0-9]{2}_[A-Za-z0-9_]{3,}")
WIDE_ID = re.compile(rb"B\0G\0[0-9]\0[0-9]\0_\0(?:[A-Za-z0-9_]\0){3,}")


def reviewed_resources(path):
    """Trust the maintained review list only, never a manifest in the payload."""
    review = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(review, dict) or review.get("version") != 1 or not isinstance(review.get("approved"), list):
        raise ValueError("Invalid resource review")
    result = {}
    for row in review["approved"]:
        keys = ("name", "sha256", "creator", "source", "evidence", "license", "attribution")
        if not isinstance(row, dict) or not all(isinstance(row.get(k), str) and row[k].strip() for k in keys):
            raise ValueError("Missing source or rights information")
        if (row.get("origin") not in ("original", "independent-third-party") or
                row.get("client_derived") is not False or row.get("redistribution") is not True or
                not re.fullmatch("[a-f0-9]{64}", row["sha256"]) or row["name"] in result):
            raise ValueError("Unapproved or ambiguous resource provenance")
        result[row["name"]] = row["sha256"]
    return result


def inspect(name, data, prefixes=(), public=False, reviewed=None):
    if not data:
        raise ValueError("Empty input")
    if data.startswith(ARCHIVES):
        raise ValueError("Unpack archives before scanning")
    hits = {}
    leaf = name.casefold()
    if leaf == "cards.json":
        hits["cards_file"] = 1
    if leaf.startswith(("local_players.", ".env.")) or leaf.endswith(PRIVATE_SUFFIXES):
        hits["private_file"] = 1
    if public:
        # No approved player build or game-content provider. This also
        # rejects a renamed Windows plugin and known upstream data files.
        if data.startswith((b"MZ", b"\x7fELF")) or leaf.endswith((".dll", ".exe", ".so", ".dylib", ".cs.in")):
            hits["withheld_component"] = 1
        if not reviewed or reviewed.get(name) != sha256(data).hexdigest():
            hits["unreviewed_file"] = 1
        if CARD_ID.search(data) or WIDE_ID.search(data):
            hits["game_identifier"] = 1
    if has_baseline(data):
        hits["exact_table"] = 1
    for encoding, regex in PATHS.items():
        if data.startswith("TABLE1|".encode(encoding)):
            hits["player_profile"] = 1
        if "SOLOSTONE_TAVERN_TEST_CATALOG".encode(encoding) in data:
            hits["qa_provider"] = 1
        count = sum(1 for _ in regex.finditer(data))
        if count:
            hits["paths_" + encoding] = count
        # Also catch re-indented, reordered and partial multi-row tables.
        counts = [data.count(f'"{field}"'.encode(encoding)) for field in ("dbf", "name_zh", "text_zh")]
        if min(counts) >= 2:
            hits["catalog_keys_" + encoding] = min(counts)
    if prefixes:
        folded = data.lower().replace(b"\\", b"/")
        for encoding in ("utf8", "utf-16le"):
            needles = {prefix.encode(encoding).lower().replace(b"\\", b"/") for prefix in prefixes}
            matches = sum(folded.count(x) for x in needles)
            if matches:
                hits["private_prefix_" + encoding] = matches
    return hits


def files(inputs):
    for path in inputs:
        if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
            raise ValueError("Symlinks require a separate check")
        if path.is_dir():
            children = sorted(path.iterdir())
            if not children:
                raise ValueError("Empty input directory")
            yield from files(children)
        elif path.is_file():
            yield path
        else:
            raise ValueError("Missing or unsupported input")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", type=Path, help="Loose files or an unpacked staging directory")
    parser.add_argument("--prefix", action="append", default=[], help="Extra private path prefix, repeatable")
    parser.add_argument("--public", action="store_true", help="Check reviewed resource payloads only")
    args = parser.parse_args()
    if any(not p.strip() for p in args.prefix):
        parser.error("Empty path prefix")
    blocked = False
    try:
        approved = reviewed_resources(Path(__file__).with_name("reviewed_resources.json")) if args.public else None
        seen = set()
        for index, file in enumerate(files(args.inputs), start=1):
            data = file.read_bytes()
            hits = inspect(file.name, data, args.prefix, args.public, approved)
            if args.public and file.name.casefold() in seen:
                hits["duplicate_name"] = 1
            seen.add(file.name.casefold())
            blocked |= bool(hits)
            # Keep paths, source fragments and matched text out of the report.
            label = file.name if file.name in COMPONENTS else f"input-{index}"
            print(json.dumps(dict(file=label, sha256=sha256(data).hexdigest(), hits=hits)))
    except (ValueError, KeyError, OSError) as exc:
        detail = str(exc) if type(exc) is ValueError else type(exc).__name__
        print("INCOMPLETE", detail, file=sys.stderr)
        return 2
    print("BLOCKED" if blocked else "NO CONFIGURED MARKERS", file=sys.stderr)
    return int(blocked)


if __name__ == "__main__":
    sys.exit(main())
