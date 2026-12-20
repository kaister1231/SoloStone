"""Verify a player export against this build. Optionally emit local decision examples."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import sys
from tempfile import TemporaryDirectory

from check_engine import CATALOG, ROOT, SESSION

sys.path.insert(0, str(ROOT / "engine/host"))
from test_host import session


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate key")
    return obj


def load_record(path):
    with path.open("rb") as f:
        data = f.read((16 << 20) + 1)
    require(len(data) <= 16 << 20, "oversized match")
    game = json.loads(data.decode("utf-8"), object_pairs_hook=unique)
    fields = "format engine catalog seed rules start hero status turn placement actions"
    require(type(game) is dict and set(game) == set(fields.split()), "unexpected match fields")
    require(game["format"] == "tavern-match-v1", "unsupported format")
    require((game["engine"], game["catalog"]) == (SESSION, CATALOG), "different engine or catalog build")
    require(all(type(game[k]) is int for k in ("seed", "rules", "start", "turn", "placement")), "invalid match numbers")
    require(0 <= game["seed"] < 2**32 and 0 <= game["rules"] <= 15, "invalid seed or rule flags")
    require(game["start"] == -4 or (game["start"] == -1 and not game["rules"]), "invalid opening")
    require(game["status"] in ("completed", "left", "in_progress"), "invalid match status")
    require(type(game["actions"]) is list and isinstance(game["hero"], str), "invalid actions or hero")
    for n, a in enumerate(game["actions"], 1):
        error = f"invalid action {n}"
        require(type(a) is dict, error)
        key = "grant" if "grant" in a else "move"
        require(set(a) == {"turn", "gold", "tier", "kind", key} and type(a["kind"]) is str, error)
        require(all(type(a[k]) is int and -(2**31) <= a[k] < 2**31 for k in a if k != "kind"), error)
        if key == "grant":
            require(a[key] > 0 and game["rules"] & 4 and a["kind"] == key, error)
        else:
            require(a[key] not in (-1, -2, -3, -4), error)
    return game


def command(host, op, *args):
    status, data = host.request(" ".join(map(str, (65536, op, *args))))
    require(0 < status == len(data) <= 65536, f"engine rejected {op}")
    groups = {}
    for line in data.decode().splitlines():
        row = line.split("|")
        groups.setdefault(row[0], []).append(row)
    return groups


def visible_slot(row):
    slot = {"index": int(row[1]), "id": row[2]}
    if row[0] in ("H", "S", "B"):
        slot["tier"] = int(row[4])
        if "/" in row[5]:
            slot["attack"], slot["health"] = map(int, row[5].split("/"))
        if row[0] == "B":
            slot.update(activation_cost=int(row[7]), used=int(row[8]) > 0)
    return slot


def replay(host, game, examples=None):
    seed, rules = game["seed"], game["rules"]
    op = ("lobby_custom", seed, rules) if rules else ("lobby_step", seed, game["start"])
    state = command(host, *op)
    for n, action in enumerate(game["actions"], 1):
        m = state["M"][0]
        error = f"diverged at action {n}, turn {m[1]}"
        require(m[11] == "0" and list(map(int, m[1:4])) ==
                [action[k] for k in ("turn", "gold", "tier")], error)
        legal = {int(r[1]): r[2:5] for r in state.get("A", [])}
        if "grant" in action:
            op = ("lobby_grant", action["grant"])
        else:
            move = action["move"]
            if -13 <= move <= -10:
                require(m[1] == "0" and action["kind"] == "reroll_hero" and
                        any(int(r[1]) == -10-move for r in state.get("Q", [])), error)
            elif move < 0:
                slots = state.get("SLOT", [])
                require(action["kind"] == "shop_move" and "T" not in state and
                        any(0 <= int(r[3]) - move < len(slots) for r in slots), error)
            else:
                require(move in legal and legal[move][0] == action["kind"], error)
            op = ("lobby_step", seed, move)
        if examples is not None and action.get("move") in legal:
            # Only pre-action, player-visible slots. No future state or placement as features.
            slots = {k: [visible_slot(r) for r in state.get(k, [])] for k in ("I", "B", "H", "S", "C")}
            sample = dict(seed=seed, rules=rules, index=n, turn=int(m[1]), gold=int(m[2]),
                          tier=int(m[3]), health=int(m[4]), armor=int(m[5]),
                          upgrade_cost=int(m[6]), refresh_cost=int(m[7]), slots=slots,
                          legal=legal, selected=action["move"])
            examples.write(json.dumps(sample, separators=(",", ":")) + "\n")
        state = command(host, *op)
    m = state["M"][0]
    done = m[11] == "1"
    hero = state["I"][0][2] if "I" in state and int(m[1]) > 0 else ""
    require(game["hero"] == hero and game["turn"] == int(m[1]), "final hero or turn mismatch")
    require(done == (game["status"] == "completed") and game["placement"] == (int(m[9]) if done else 0),
            "final result mismatch")


def verify(path, engine, catalog, decisions=None):
    game = load_record(path)
    if decisions:
        require(game["status"] == "completed" and game["rules"] == 0,
                "decision export requires a completed standard game")
    # A feedback file never selects an executable, a catalog, or a destination.
    with TemporaryDirectory(prefix="tavern-replay-") as temp:
        root = Path(temp)
        exe = root / "TavernSession.exe"
        shutil.copyfile(engine, exe)
        require(hashlib.sha256(exe.read_bytes()).hexdigest().upper() == SESSION, "untrusted session")
        raw = catalog.read_bytes()
        require(hashlib.sha256(raw).hexdigest().upper() == CATALOG, "wrong catalog")
        staged = root / "samples.jsonl"
        env = {"SystemRoot": os.environ["SystemRoot"]} if os.name == "nt" else {}
        with session([exe, "--catalog-stream"], env, root, struct.pack("<I", len(raw)) + raw) as host:
            with staged.open("w", encoding="utf-8") as out:
                replay(host, game, out if decisions else None)
        if decisions:
            with staged.open("rb") as src, decisions.open("xb") as dst:
                shutil.copyfileobj(src, dst)
    return game


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("match", type=Path)
    parser.add_argument("engine", type=Path)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("--decisions", type=Path, help="new JSONL for completed standard matches only")
    args = parser.parse_args()
    try:
        result = verify(args.match, args.engine, args.catalog, args.decisions)
    except (ValueError, RuntimeError, OSError, RecursionError) as error:
        parser.error(str(error))
    print(f"OK seed={result['seed']} turns={result['turn']} actions={len(result['actions'])} "
          f"status={result['status']} placement={result['placement']}")
