"""Run directly for unit tests. Pass a staged reference library for live fault injection."""
from pathlib import Path
import sys
import unittest

from abi import Call, engines
from compare import Difference, Driver, diff, verify_reference


class CompareTests(unittest.TestCase):
    def test_legal_menu_order_matters(self):
        a, b = b"A|8|buy|0|0\n", b"A|9|buy|1|0\n"
        problem = diff(Call("lobby_step", (722, 30)), (24, a + b), (24, b + a))
        self.assertEqual((problem["row"], problem["name"]), (1, "id"))

    def test_status_and_raw_bytes(self):
        call = Call("lobby_targets", (4,))
        self.assertIsNotNone(diff(call, (-1, b""), (0, b"")))
        self.assertIsNotNone(diff(call, (4, b"H|0\n"), (4, b"H|0\r")))
        self.assertIsNone(diff(call, (0, b""), (0, b"")))

    def test_prefix_keeps_cross_session_inputs(self):
        commands = [Call("lobby_step", (722, -4)), Call("lobby_history"), Call("lobby_replay")]
        def inject(calls):
            a = [(0, b"")] * len(calls)
            b = a.copy()
            if len(calls) > 1:
                b[1] = (2, b"X\n")
            return a, b
        d = Driver(inject, {})
        d.begin("first", 720)
        d.batch([Call("board_step", (720, -1))])
        d.begin("second", 722)
        with self.assertRaises(Difference):
            d.batch(commands)
        self.assertEqual(d.report["first_difference"]["call"], 3)
        self.assertEqual([len(batch) for _, _, batch, _ in d.trace], [1, 2])
        # A changed reference invalidates replay even if the new pair agrees.
        with self.assertRaisesRegex(RuntimeError, "Reference output changed"):
            Driver(lambda calls: ([(1, b"x")],) * 2, {}).replay(d.trace)

    def test_invalid_replay(self):
        for bad in (["other", [], 1], ["lobby_step", [-1, 0], 1],
                    ["board_step", [1, 2**31], 1], ["lobby_grant", [1], -1],
                    ["lobby_history", [], 2**31], ["lobby_pool", [1], 1]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                Call.parse(bad)


def live_faults(path):
    """Perturb only this test's second worker or its returned bytes, never the DLL."""
    verify_reference(path)
    for fault, op, tag in [("wrong-choice", "lobby_step", None),
                           ("missing-hand", "lobby_step", b"H|"),
                           ("extra-frame", "lobby_replay", b"F\n")]:
        with engines(path, path, 30) as send:
            def exchange(calls):
                # Compare replies to two different legal choices from the same
                # opening. This test discards both workers at the first fault.
                if tag is None and calls[0].args == (720, 30):
                    expected, _ = send(calls)
                    send([Call("lobby_step", (720, -1))])
                    _, wrong = send([Call("lobby_step", (720, 31)), *calls[1:]])
                    return expected, wrong
                a, b = send(calls)
                for i, (call, (_, raw)) in enumerate(zip(calls, b)):
                    if call.op == op and tag:
                        lines = raw.splitlines(keepends=True)
                        for j, line in enumerate(lines):
                            if line.startswith(tag):
                                lines[j:j+1] = [] if fault == "missing-hand" else [line, line]
                                changed = b"".join(lines)
                                b[i] = len(changed), changed
                                break
                return a, b

            d = Driver(exchange, {})
            d.begin(fault, 720)
            try:
                for move in (-1, 30, 9, 46, 0):
                    d.step(move)
            except Difference:
                issue = d.report["first_difference"]
                if issue["input"][0] != op or issue["input"][1][-1:] != (
                        {"wrong-choice": [30], "missing-hand": [9], "extra-frame": []}[fault]):
                    raise AssertionError(issue)
                print(f"{fault} detected at call {issue['call']} ({op}, row {issue['row']})")
                continue
            raise AssertionError(f"Undetected fault: {fault}")


if __name__ == "__main__":
    library = Path(sys.argv.pop(1)).resolve() if len(sys.argv) == 2 and not sys.argv[1].startswith("-") else None
    result = unittest.main(exit=False)
    if not result.result.wasSuccessful():
        sys.exit(1)
    if library:
        live_faults(library)
