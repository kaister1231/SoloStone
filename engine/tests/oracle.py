"""Private M0 oracle. Capture once with the verified control pair, check with one QA DLL."""
import argparse
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import sys

from abi import engines
from compare import Difference, Driver, FIELDS, fingerprint, stage, verify_reference
from scenarios import exercise

# Pinned independently of the local file. Changing the corpus requires reviewing
# a new control run. Do not learn the expected digest from a candidate or a CLI flag.
ORACLE_SHA256 = "88edc723fde7586e4340879960f5fae83eca172536d1a51e44db8efd10614ff3"
COVERAGE = (36, 15228, 317)


class OracleError(ValueError):
    """Message contains no paths, names or raw content and can be reported."""


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("ascii")


def metadata(lock):
    return dict(schema=1, version=lock["version"], baseline=lock["solostone"],
                reference_sha256=lock["windows_dll_sha256"], excluded=["lobby_time_ns indices 0..6"])


def request_id(driver, calls):
    # In particular, activation cost queries can contain names. Never persist their args.
    return sha256(encode([driver.case, driver.seed, [call.wire() for call in calls]])).hexdigest()


@lru_cache(maxsize=16384)
def field_hint(field):
    return sha256(field).hexdigest()[:16]


def row_hint(row):
    # Short hashes are only for fault localization. Pass/fail always uses SHA-256
    # over the whole reply including status code, delimiters and line endings.
    return "".join(field_hint(field) for field in row.split(b"|"))


def locate(hints, expected, reply):
    code, row_ids = expected
    result = dict(reference_code=code, candidate_code=reply[0])
    rows = reply[1].split(b"\n")
    for i in range(max(len(rows), len(row_ids))):
        if i >= len(rows) or i >= len(row_ids):
            return dict(result, row=i + 1, field=1)
        old, new = hints[row_ids[i]], row_hint(rows[i])
        if old == new:
            continue
        pos = next(j for j in range(0, max(len(old), len(new)), 16)
                   if old[j:j + 16] != new[j:j + 16]) // 16
        result.update(row=i + 1, field=pos + 1)
        break
    return result


def coverage(driver):
    counts = (driver.games, driver.total, driver.fights)
    if counts != COVERAGE:
        raise OracleError(f"Incomplete or changed coverage {counts}")


def collect(reference, timeout):
    lock = verify_reference(reference)
    if sha256(reference.read_bytes()).hexdigest() != lock["windows_dll_sha256"]:
        raise OracleError("Expected the pinned Windows control")
    batches, replies, rows = [], {}, {}
    with engines(reference, reference, timeout) as pair:
        def observe(calls):
            left, right = pair(calls)
            digests = []
            for reply in left:
                digest = fingerprint(reply)
                if digest not in replies:
                    ids = [rows.setdefault(row, len(rows)) for row in reply[1].split(b"\n")]
                    replies[digest] = [reply[0], ids]
                digests.append(digest)
            batches.append([request_id(driver, calls), digests])
            return left, right

        # The ordinary control driver must first agree byte for byte, including
        # snapshots, placement, history, end steps, replay and short reads.
        driver = Driver(observe, {})
        exercise(driver, 722, 30)
        coverage(driver)
    data = dict(metadata(lock), batches=batches, replies=replies,
                rows=[row_hint(row) for row in rows])
    return encode(data), driver


def validate(data, lock):
    if sha256(data).hexdigest() != ORACLE_SHA256:
        raise OracleError("Untrusted or incomplete oracle")
    oracle = json.loads(data)
    if any(oracle.get(k) != v for k, v in metadata(lock).items()):
        raise OracleError("Wrong oracle baseline")
    return oracle


class FrozenDriver(Driver):
    """Recompute each input only after checking all replies to the preceding input."""

    def __init__(self, exchange, oracle, observer=None):
        super().__init__(exchange, {})
        self.oracle = oracle
        self.batches = iter(oracle["batches"])
        self.observer = observer

    def batch(self, calls):
        entry = next(self.batches, None)
        if not entry or entry[0] != request_id(self, calls) or len(entry[1]) != len(calls):
            raise OracleError(f"Scenario input changed at call {self.total + 1}")
        (answers,) = self.exchange(calls)
        if len(answers) != len(calls):
            raise RuntimeError("Incomplete worker response")
        for call, digest, reply in zip(calls, entry[1], answers):
            self.total += 1
            self.calls[call.op] += 1
            if digest != fingerprint(reply):
                issue = locate(self.oracle["rows"], self.oracle["replies"][digest], reply)
                issue.update(case=self.case, seed=self.seed, prior_turn=self.turn,
                             call=self.total, op=call.op, cap=call.cap)
                if all(type(arg) is int for arg in call.args):
                    issue["args"] = list(call.args)
                if call.op in ("lobby_step", "lobby_custom", "lobby_grant", "board_step") and "row" in issue:
                    row = reply[1].split(b"\n")[issue["row"] - 1:issue["row"]]
                    if row and issue["field"] > 1:
                        tag = row[0].partition(b"|")[0].decode("ascii", "replace")
                        names = FIELDS.get(tag, "").split()
                        if issue["field"] <= len(names):
                            issue.update(tag=tag, name=names[issue["field"] - 1])
                self.report["first_difference"] = issue
                raise Difference
            if call.op == "lobby_replay" and reply[1]:
                self.fights += 1
            if call.op in ("lobby_step", "lobby_custom", "lobby_grant") and reply[1].startswith(b"M|"):
                self.turn = int(reply[1].split(b"|", 2)[1])
        if self.observer is not None and self.case in ("policy", "explicit"):
            self.observer(self.seed, calls, entry[1])
        return answers[0]

    def finish(self):
        if next(self.batches, None) is not None:
            raise OracleError("Unconsumed oracle batches")
        coverage(self)


def write_private(path, data):
    path = path.resolve()
    repo = stage.REPO.resolve(strict=True)
    if path.is_relative_to(repo) and not path.is_relative_to(repo / "private"):
        raise OracleError("Use the private tree or a path outside this checkout")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as out:
        out.write(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    capture = commands.add_parser("capture")
    capture.add_argument("reference", type=Path)
    capture.add_argument("oracle", type=Path)
    check = commands.add_parser("check")
    check.add_argument("oracle", type=Path)
    check.add_argument("candidate", type=Path)
    check.add_argument("--managed", action="store_true",
                       help="Also replay completed games through the C# channel on Windows")
    for command in (capture, check):
        command.add_argument("--timeout", type=float, default=30)
        command.add_argument("--report", type=Path)
    args = parser.parse_args()
    if not 0 < args.timeout <= 600:
        parser.error("Invalid timeout")
    lock = json.loads((stage.HERE / "baseline.json").read_bytes())
    report = dict(metadata(lock), oracle_sha256=ORACLE_SHA256, status="error", mode=args.mode)
    driver = None
    try:
        if args.mode == "capture":
            data, driver = collect(args.reference.resolve(strict=True), args.timeout)
            validate(data, lock)
            write_private(args.oracle, data)
            report["status"] = "captured"
        else:
            oracle = validate(args.oracle.read_bytes(), lock)
            library = args.candidate.resolve(strict=True)
            report["candidate_sha256"] = sha256(library.read_bytes()).hexdigest()
            if report["candidate_sha256"] == report["reference_sha256"]:
                raise OracleError("Candidate must differ from the control DLL")
            channel = None
            if args.managed:
                from managed_sessions import Sessions
                channel = Sessions()
            with engines(None, library, args.timeout) as send:
                driver = FrozenDriver(send, oracle, channel)
                exercise(driver, 722, 30)
                driver.finish()
            if channel is not None:
                report["managed"] = channel.check(library, report["candidate_sha256"], driver.games)
            report["status"] = "match"
    except Difference:
        if isinstance(driver, FrozenDriver):
            report.update(status="different", first_difference=driver.report["first_difference"])
        else:
            report["error"] = "Control pair disagreed"
    except (Exception, SystemExit) as exc:
        # Worker, file system and scenario errors can contain names and paths.
        report["error"] = str(exc) if isinstance(exc, OracleError) else type(exc).__name__
    if driver:
        report.update(compared=driver.total, nonempty_replay_reads=driver.fights,
                      completed_games=driver.games, calls=driver.calls)
    if args.report:
        try:
            write_private(args.report, encode(report))
        except (OSError, ValueError) as exc:
            report.update(status="error", error=f"Cannot save report ({type(exc).__name__})")
    print(encode(report).decode("ascii"))
    return {"captured": 0, "match": 0, "different": 1, "error": 2}[report["status"]]


if __name__ == "__main__":
    sys.exit(main())
