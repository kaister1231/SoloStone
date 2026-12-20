"""Offline audit of two caller-supplied test inputs. No exports, downloads or content logs."""
from hashlib import sha256
import json
from pathlib import Path
import sys

UPSTREAM = "7a02d10794cf80c56fa77b1dd235d49b892c8d3e31c2cf56887f696e2cf922a6"
LOCAL = "01e6574ba69dbb75f5d2a1ce767dbe5c4fc71dcc19f39fc321853975a490aac0"


def audit(upstream, local):
    def read(path, fingerprint):
        if not path.is_file() or path.is_symlink() or path.stat().st_size > 2_000_000:
            raise ValueError("Expected an existing reviewed catalog")
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != fingerprint:
            raise ValueError("Unknown catalog revision")
        return json.loads(raw)

    a, b = read(upstream, UPSTREAM), read(local, LOCAL)
    if a["meta"] != b["meta"] or len(a['cards']) != 3983:
        raise ValueError("Review catalog metadata")
    changes = []
    for before, after in zip(a["cards"], b["cards"], strict=True):
        if before == after:
            continue
        fields = sorted(k for k in before.keys() | after.keys()
                        if k not in before or k not in after or before[k] != after[k])
        if fields != ["keywords", "text", "text_zh"]:
            raise ValueError("Review changed fields")
        changes.append(fields)
    if len(changes) != 2:
        raise ValueError("Review change count")
    return dict(entries=len(a['cards']), identical=len(a['cards'])-len(changes),
                changed=len(changes), fields=changes[0], identifiers_and_order_preserved=True)


if __name__ == "__main__":
    print(json.dumps(audit(*(Path(p) for p in sys.argv[1:])), indent=2))
