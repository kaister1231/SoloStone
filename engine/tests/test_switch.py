"""Fault tests for the local engine switch. No DLLs, fixtures or client required."""
import json
import os
from pathlib import Path
from contextlib import redirect_stdout
from io import StringIO
import stat
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import engine_pair as pair
from switch import Reply, Session


class TestSession(unittest.TestCase):
    def setUp(self):
        self.requests = []
        self.closed = []
        self.failure = None

        class Counter:
            def __init__(worker, _, role):
                worker.role = role
                worker.count = 0

            def request(worker, seed, action):
                worker.count += 1
                self.requests.append((worker.role, seed, action))
                hashes = [f"1:{worker.count}"] * 4
                if worker.role == "new" and self.failure is not None:
                    if self.failure == "timeout":
                        raise TimeoutError("timeout")
                    hashes[self.failure] += "wrong"
                return Reply(tuple(hashes), (worker.count,) * 7, ())

            def close(worker):
                self.closed.append(worker.role)

        self.session = self.enterContext(Session(None, 33, Counter))
        self.session.step(-4)

    def test_round_trip_never_restarts_or_double_steps_old(self):
        for role in ("new", "new", "old", "new", "old"):
            self.session.select(role)
            self.session.step(8)
        self.assertEqual(self.session.view.state[0], 6)
        self.assertEqual([a for r, _, a in self.requests if r == "old"], [-4] + [8]*5)
        self.assertEqual(self.closed, ["new", "new"])

    def test_failed_catchup_keeps_reference_live(self):
        for index in range(4):
            self.failure = index
            with self.assertRaises(ValueError):
                self.session.select("new")
            self.assertEqual(self.session.role, "old")
        self.assertEqual(self.session.step(30).state[0], 2)
        self.assertEqual(len(self.closed), 4)

    def test_unavailable_candidate_at_start_still_allows_reference_steps(self):
        log = StringIO()
        with patch.object(self.session, "worker", side_effect=FileNotFoundError("no candidate")):
            with redirect_stdout(log):
                self.session.try_select("new")
        self.assertIn("FileNotFoundError", log.getvalue())
        self.assertEqual(self.session.role, "old")
        self.assertEqual(self.session.step(30).state[0], 2)

    def test_candidate_timeout_and_side_record_drift_are_recoverable(self):
        for step, failure in enumerate(("timeout", 1, 2, 3), start=2):
            self.failure = None
            self.session.select("new")
            self.failure = failure
            self.assertEqual(self.session.step(1).state[0], step)
            self.assertEqual(self.session.role, "old")
            self.assertTrue(self.session.fallback)
        self.failure = None
        self.session.select("new")
        self.assertEqual(self.session.step(2).state[0], 6)
        self.assertIsNone(self.session.fallback)


class TestReceipt(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ))
        os.environ.pop(pair.REFERENCE_ROOT, None)
        lab = Path(self.enterContext(TemporaryDirectory())).resolve()
        root = lab / "candidate"
        source = lab / "reference"
        for name, value in (("LAB", lab), ("ROOT", root), ("RECEIPT", root / "receipt.json")):
            self.enterContext(patch.object(pair, name, value))
        self.old = source / "target/release" / pair.LIBRARY
        self.new = root / "qa-target/release" / pair.LIBRARY
        self.fixture = source / "observed/crates/taverngym/data/cards.json"
        for f in (self.old, self.new, self.fixture):
            f.parent.mkdir(parents=True)
            f.write_bytes(str(f.relative_to(lab)).encode())
        self.run = "0123456789ab"
        self.args = (source, self.run, pair.digest(self.old), pair.digest(self.new))
        (lab / "checks").mkdir()
        for role, control in (("control", True), ("pair", False)):
            data = dict(schema=1, status="match", baseline=pair.BASE["solostone"],
                        version=pair.BASE["version"], control=control,
                        reference_sha256=self.args[2], candidate_sha256=self.args[2 if control else 3],
                        completed_games=36, nonempty_replay_reads=1, calls={"test": 2},
                        compared=2, trace=[["step"]])
            (lab / "checks" / f"{role}-{self.run}.json").write_text(json.dumps(data))

    def external(self):
        source = Path(self.enterContext(TemporaryDirectory())).resolve() / self.args[0].name
        for file in (self.old, self.fixture):
            target = source / file.relative_to(self.args[0])
            target.parent.mkdir(parents=True)
            target.write_bytes(file.read_bytes())
        return source

    def test_external_stage_uses_local_receipt_reports_and_candidate(self):
        source = self.external()
        args = (source, *self.args[1:])
        with self.assertRaises(ValueError):
            pair.from_reports(*args)
        os.environ[pair.REFERENCE_ROOT] = str(source)
        with self.assertRaises(ValueError):
            pair.from_reports(*self.args)
        self.old.write_bytes(b"wrong local build")
        pair.save(pair.from_reports(*args))
        self.assertNotIn(str(source), pair.RECEIPT.read_text())
        receipt = pair.load()
        old = source / self.old.relative_to(self.args[0])
        fixture = source / self.fixture.relative_to(self.args[0])
        self.assertEqual(receipt.resolve("old"), (old, receipt.old, None))
        self.assertEqual(receipt.resolve("new"), (self.new, receipt.new, fixture))
        fixture.unlink()
        self.assertEqual(receipt.resolve("old")[0], old)
        with self.assertRaises(FileNotFoundError):
            receipt.resolve("new")
        del os.environ[pair.REFERENCE_ROOT]
        for role in ("old", "new"):
            with self.assertRaises(ValueError):
                receipt.resolve(role)

    def test_invalid_override_never_falls_back_to_local_stage(self):
        receipt = pair.from_reports(*self.args)
        source = self.args[0]
        for path in ("", source.name, str(source.parent / "other"),
                     str(source / ".." / source.name)):
            with self.subTest(path=path):
                os.environ[pair.REFERENCE_ROOT] = path
                with self.assertRaises(ValueError):
                    pair.from_reports(*self.args)
                for role in ("old", "new"):
                    with self.assertRaises(ValueError):
                        receipt.resolve(role)

    def test_redirected_stage_parent_is_rejected_before_descent(self):
        # Reparse points must also be rejected on hosts without symlink privileges.
        source = self.external()
        os.environ[pair.REFERENCE_ROOT] = str(source)
        args = (source, *self.args[1:])
        receipt = pair.from_reports(*args)
        lstat = Path.lstat
        for mode, attrs in [(stat.S_IFLNK, 0), (stat.S_IFDIR, stat.FILE_ATTRIBUTE_REPARSE_POINT)]:
            def metadata(path):
                if path == source.parent:
                    return SimpleNamespace(st_mode=mode, st_file_attributes=attrs)
                self.assertNotIn(source.parent, path.parents)
                return lstat(path)

            with patch.object(Path, "lstat", metadata):
                with self.assertRaisesRegex(ValueError, "Redirected"):
                    pair.from_reports(*args)
                for role in ("old", "new"):
                    with self.assertRaisesRegex(ValueError, "Redirected"):
                        receipt.resolve(role)

    def test_stale_candidate_or_missing_fixture_does_not_block_old(self):
        pair.save(pair.from_reports(*self.args))
        receipt = pair.load()
        self.assertEqual(receipt.resolve("new")[2], self.fixture)
        self.new.write_bytes(b"wrong build")
        with self.assertRaises(ValueError):
            receipt.resolve("new")
        self.fixture.unlink()
        self.assertEqual(receipt.resolve("old"), (self.old, self.args[2], None))
        self.old.write_bytes(b"wrong old")
        with self.assertRaises(ValueError):
            receipt.resolve("old")

    def test_invalid_reports_or_interrupted_write_preserve_receipt(self):
        receipt = pair.from_reports(*self.args)
        pair.save(receipt)
        report = pair.LAB / "checks" / f"pair-{self.run}.json"
        valid = json.loads(report.read_bytes())
        for change in ({"control": True}, {"status": "different"}, {"trace": [["other"]]},
                       {"candidate_sha256": receipt.old}, {"completed_games": 0}):
            report.write_text(json.dumps({**valid, **change}))
            with self.assertRaises(ValueError):
                pair.from_reports(*self.args)
        with patch.object(Path, "replace", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                pair.save(receipt)
        self.assertEqual(pair.load(), receipt)

    def test_receipt_rejects_arbitrary_stage_paths(self):
        data = vars(pair.from_reports(*self.args))
        for bad in ("..", "../unrelated", r"D:\tmp", "a/b", "."):
            with self.assertRaises(ValueError):
                pair.Pair(**{**data, "stage_name": bad})


if __name__ == "__main__":
    unittest.main()
