"""Local QA build receipt. It contains no executable paths or catalog content."""
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
from tempfile import NamedTemporaryFile

from candidate import HERE, ROOT, LIBRARY
from legacy import stage

LAB = stage.REPO / "private/tavern"
RECEIPT = ROOT / "verified-pair.json"
BASE = json.loads((HERE / "legacy/baseline.json").read_bytes())
REFERENCE_ROOT = "TAVERN_REFERENCE_ROOT"


def _plain_mode(path):
    """Reject redirected inputs, including junctions on Windows Python 3.11."""
    # Check ancestors first, before descending into a redirected directory.
    for item in (*reversed(path.parents), path):
        info = item.lstat()
        if (stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError("Redirected QA input")
    return info.st_mode


def plain_file(path):
    if not stat.S_ISREG(_plain_mode(path)):
        raise ValueError("Expected a regular QA file")
    return path


def reference_root(stage_name):
    """Only the frozen input may live outside LAB. Never relocate reports or outputs."""
    value = os.environ.get(REFERENCE_ROOT)
    source = LAB / stage_name if value is None else Path(value)
    if (not source.is_absolute() or source.name != stage_name
            or any(part.endswith((".", " ")) for part in source.parts)
            or (os.name == "nt" and not re.fullmatch("[A-Za-z]:", source.drive))):
        raise ValueError("Expected an absolute local reference directory matching the QA stage")
    if not stat.S_ISDIR(_plain_mode(source)):
        raise ValueError("Expected a QA stage directory")
    return source


def digest(path):
    return sha256(plain_file(path).read_bytes()).hexdigest()


@dataclass(frozen=True)
class Pair:
    baseline: str
    stage_name: str
    old: str
    new: str
    run: str
    compared: int

    def __post_init__(self):
        if (self.baseline != BASE["solostone"]
                or not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", self.stage_name)
                or self.stage_name.endswith(".") or self.old == self.new
                or any(not re.fullmatch("[0-9a-f]{64}", key) for key in (self.old, self.new))
                or not re.fullmatch("[0-9a-f]{12}", self.run)
                or type(self.compared) is not int or self.compared <= 0):
            raise ValueError("Invalid QA pair receipt")

    def resolve(self, role):
        """The old role must still work when the candidate or its fixture is absent."""
        source = reference_root(self.stage_name)
        reference = source / "target/release" / LIBRARY
        if role == "old":
            path, expected, catalog = reference, self.old, None
        elif role == "new":
            if digest(reference) != self.old:
                raise ValueError("Reference changed since candidate verification")
            path, expected = ROOT / "qa-target/release" / LIBRARY, self.new
            catalog = plain_file(source / "observed/crates/taverngym/data/cards.json")
        else:
            raise ValueError("Unknown role")
        if digest(path) != expected:
            raise ValueError(f"{role} library differs from the last successful verification")
        return path, expected, catalog


def from_reports(source, run, old_hash, new_hash):
    """Use only the fresh control/pair reports from the current full verification."""
    if not re.fullmatch("[a-f0-9]{12}", run) or source != reference_root(source.name):
        raise ValueError("Verification source does not match the configured QA stage")
    reports = []
    for key, control, expected in (("control", True, old_hash), ("pair", False, new_hash)):
        path = LAB / "checks" / f"{key}-{run}.json"
        report = json.loads(plain_file(path).read_bytes())
        if (report.get("schema") != 1 or report.get("version") != BASE["version"]
                or report.get("baseline") != BASE["solostone"] or report.get("control") is not control
                or report.get("status") != "match" or report.get("reference_sha256") != old_hash
                or report.get("candidate_sha256") != expected
                or report.get("completed_games", 0) < 36 or not report.get("trace")
                or report.get("nonempty_replay_reads", 0) < 1
                or sum(report.get("calls", {}).values()) != report.get("compared")):
            raise ValueError(f"Incomplete {key} verification")
        reports.append(report)
    if any(reports[0][k] != reports[1][k] for k in ("trace", "calls", "completed_games")):
        raise ValueError("Control and candidate exercised different inputs or replies")
    result = Pair(BASE["solostone"], source.name, old_hash, new_hash, run, reports[1]["compared"])
    for role in ("old", "new"):
        result.resolve(role)
    return result


def save(pair):
    # Do not overwrite the previous receipt if any check or the atomic rename fails.
    with NamedTemporaryFile(dir=ROOT, delete=False) as out:
        tmp = Path(out.name)
        try:
            out.write(json.dumps(asdict(pair), sort_keys=True).encode("ascii"))
            out.flush()
            os.fsync(out.fileno())
        except BaseException:
            out.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        tmp.replace(RECEIPT)
    finally:
        tmp.unlink(missing_ok=True)


def load():
    if not RECEIPT.is_file():
        raise ValueError("No verified pair. Run candidate.py --from-stage <M0> --verify first.")
    return Pair(**json.loads(plain_file(RECEIPT).read_bytes()))
