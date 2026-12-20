"""Synthetic controls and faults. No DLL, installed game or private oracle needed."""
from contextlib import nullcontext, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from abi import Call, COST
from compare import Difference
import oracle
from managed_sessions import Sessions
import candidate
import code_stage


COST_CALL = Call(COST, ("activation-name",))
STEP = Call("lobby_step", (42, 0))
REPLAY = Call("lobby_replay")
BATCH = [STEP, REPLAY]


def answer(data):
    return len(data), data


HEADER = b"M|7|4|3|20|0|2|1|0|2|1|1\n"
FRAME = b"F\nX|private-player\n"
ANSWERS = {COST_CALL: (-2, b""), STEP: answer(HEADER), REPLAY: answer(FRAME)}


def scenario(driver, seed, count):
    driver.begin("synthetic", 42)
    driver.batch([COST_CALL])
    driver.batch(BATCH)
    driver.games += 1


def transport(answers, control=False):
    def send(calls):
        replies = [answers[c] for c in calls]
        return (replies, [ANSWERS[c] for c in calls]) if control else (replies,)
    return send


class OracleTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.control = self.folder / "synthetic"
        self.control.write_bytes(b"control")
        self.lock = dict(version="test", solostone="fixture",
                         windows_dll_sha256=sha256(b"control").hexdigest())
        self.enterContext(patch.object(oracle, "COVERAGE", (1, 3, 1)))
        self.enterContext(patch.object(oracle, "exercise", scenario))
        self.verify = self.enterContext(patch.object(oracle, "verify_reference", return_value=self.lock))
        self.engines = self.enterContext(patch.object(oracle, "engines"))
        self.engines.return_value = nullcontext(transport(ANSWERS, control=True))
        self.data, _ = oracle.collect(self.control, 10)
        self.enterContext(patch.object(oracle, "ORACLE_SHA256", sha256(self.data).hexdigest()))
        self.frozen = oracle.validate(self.data, self.lock)

    def test_capture_checks_control_and_omits_names(self):
        self.verify.assert_called_once_with(self.control)
        self.engines.assert_called_once_with(self.control, self.control, 10)
        for text in (b"private-player", b"activation-name", HEADER, str(self.folder).encode()):
            self.assertNotIn(text, self.data)
        changed = {**ANSWERS, COST_CALL: (-1, b"")}
        self.engines.return_value = nullcontext(transport(changed, control=True))
        with self.assertRaises(Difference):
            oracle.collect(self.control, 10)
        self.control.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            oracle.collect(self.control, 10)

    def test_replay_entry_preserves_the_pair_and_never_recaptures(self):
        root = self.folder / "isolated"
        frozen = self.folder / "frozen"
        catalog = self.folder / "cards.json"
        catalog.write_bytes(b"synthetic")
        binary = root / "replay/qa-target/release/candidate"
        self.enterContext(patch.object(sys, "platform", "win32"))
        self.enterContext(patch.dict(os.environ, {"TAVERN_REFERENCE_ROOT": "unavailable"}))
        self.enterContext(patch.multiple(candidate, ROOT=root, ORACLE=frozen))
        prepare = self.enterContext(patch.object(code_stage, "prepare"))
        build = self.enterContext(patch.object(candidate, "run_cargo", return_value=binary))
        run = self.enterContext(patch.object(candidate.subprocess, "run"))
        with self.assertRaisesRegex(SystemExit, "Missing private oracle"):
            candidate.replay(catalog)
        prepare.assert_not_called()
        build.assert_not_called()
        run.assert_not_called()
        frozen.write_bytes(self.data)
        candidate.replay(catalog)
        prepare.assert_called_once_with(None)
        build.assert_called_once()
        self.assertEqual(build.call_args.args[0], "build")
        self.assertEqual(build.call_args.kwargs, {"qa": True, "output": root / "replay"})
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0][-4:], [candidate.ORACLE_SCRIPT, "check", frozen, binary])
        env = run.call_args.kwargs["env"]
        self.assertEqual(env[candidate.CATALOG], str(catalog))
        self.assertNotIn("TAVERN_REFERENCE_ROOT", env)

    def test_only_checked_full_game_batches_reach_the_channel(self):
        calls = [STEP] + [Call(op) for op in ("lobby_history", "lobby_end_steps", "lobby_replay")]
        answers = {**ANSWERS, calls[1]: answer(b"history"), calls[2]: (0, b"")}
        expected = [oracle.fingerprint(answers[c]) for c in calls]
        def run(case, sent):
            channel = Sessions()
            driver = oracle.FrozenDriver(transport(sent), self.frozen, channel)
            driver.begin(case, 42)
            driver.batches = iter([[oracle.request_id(driver, calls), expected]])
            if sent == answers:
                driver.batch(calls)
            else:
                with self.assertRaises(Difference):
                    driver.batch(calls)
            return channel.inputs
        for case in ("explicit", "policy"):
            self.assertEqual(run(case, answers), ["lobby_step 42 0 " + " ".join(expected)])
        self.assertEqual(run("cold", answers), [])
        self.assertEqual(run("explicit", {**answers, REPLAY: answer(b"wrong")}), [])
        with self.assertRaises(ValueError):
            Sessions()(42, [COST_CALL, *calls[1:]], expected)
        with self.assertRaises(ValueError):
            Sessions()(42, list(reversed(calls)), expected)

    def test_repository_alias_preserves_private_output_boundary(self):
        child = self.folder / "nested"
        child.mkdir()
        with patch.object(oracle.stage, "REPO", child / ".."):
            with self.assertRaises(oracle.OracleError):
                oracle.write_private(self.folder / "tracked", self.data)
            self.assertFalse((self.folder / "tracked").exists())
            allowed = self.folder / "private" / "report"
            oracle.write_private(allowed, self.data)
            self.assertEqual(allowed.read_bytes(), self.data)

    def test_no_overwrite_or_alternate_baseline(self):
        with self.assertRaises(FileExistsError):
            oracle.write_private(self.control, b"x")
        with patch.object(oracle.stage, "REPO", self.folder), self.assertRaises(oracle.OracleError):
            oracle.write_private(self.folder / "tracked", self.data)
        with self.assertRaises(ValueError):
            oracle.validate(self.data + b" ", self.lock)
        with self.assertRaises(ValueError):
            oracle.validate(self.data, dict(self.lock, version="wrong"))

    def test_check_uses_single_candidate_and_rejects_tampering_before_load(self):
        self.verify.reset_mock()
        self.engines.reset_mock()
        self.engines.return_value = nullcontext(transport(ANSWERS))
        self.control.unlink()
        frozen, candidate = self.folder / "hashes", self.folder / "qa"
        frozen.write_bytes(self.data)
        candidate.write_bytes(b"candidate")
        (self.folder / "baseline.json").write_text(json.dumps(self.lock))
        args = ["oracle.py", "check", str(frozen), str(candidate)]
        out = StringIO()
        with patch.object(oracle.stage, "HERE", self.folder), patch.object(sys, "argv", args):
            with redirect_stdout(out):
                self.assertEqual(oracle.main(), 0)
            self.assertEqual(json.loads(out.getvalue())["status"], "match")
            frozen.write_bytes(self.data[:-1])
            with redirect_stdout(StringIO()):
                self.assertEqual(oracle.main(), 2)
        self.verify.assert_not_called()
        self.engines.assert_called_once_with(None, candidate.resolve(), 30)

    def test_invalid_control_stops_before_workers_and_redacts_error(self):
        self.verify.side_effect = ValueError("private-player")
        self.engines.reset_mock()
        out = StringIO()
        path = self.folder / "invalid"
        args = ["oracle.py", "capture", str(self.control), str(path)]
        with patch.object(sys, "argv", args), redirect_stdout(out):
            self.assertEqual(oracle.main(), 2)
        self.engines.assert_not_called()
        self.assertFalse(path.exists())
        self.assertNotIn("private", out.getvalue())

    def test_first_difference_is_precise_and_redacted(self):
        for call, value, expected in (
            (COST_CALL, (-1, b""), dict(call=1, reference_code=-2, candidate_code=-1)),
            (STEP, answer(HEADER.replace(b"|2|1|1\n", b"|4|1|1\n")), dict(call=2, row=1, field=10, name="place")),
            (REPLAY, answer(b"F\n" + FRAME), dict(call=3, row=2, field=1, prior_turn=7)),
            (REPLAY, answer(FRAME.replace(b"player", b"other")), dict(call=3, row=2, field=2)),
            (REPLAY, answer(FRAME[:-1]), dict(call=3, row=3)),
        ):
            with self.subTest(expected=expected):
                driver = oracle.FrozenDriver(transport({**ANSWERS, call: value}), self.frozen)
                with self.assertRaises(Difference):
                    scenario(driver, 0, 0)
                issue = driver.report["first_difference"]
                self.assertEqual(issue["op"], call.op)
                for key, value in expected.items():
                    self.assertEqual(issue[key], value)
                self.assertNotIn("private", json.dumps(issue))
                self.assertNotIn("activation-name", json.dumps(issue))

    def test_input_drift_missing_batch_and_incomplete_answer(self):
        send = Mock(return_value=([],))
        driver = oracle.FrozenDriver(send, self.frozen)
        driver.begin("synthetic", 42)
        with self.assertRaisesRegex(ValueError, "Scenario input"):
            driver.batch([Call(COST, ("other",))])
        send.assert_not_called()
        with self.assertRaisesRegex(ValueError, "Unconsumed"):
            driver.finish()
        with self.assertRaisesRegex(RuntimeError, "Incomplete"):
            scenario(oracle.FrozenDriver(send, self.frozen), 0, 0)


if __name__ == "__main__":
    unittest.main()
