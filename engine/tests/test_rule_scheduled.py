from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rule_import import FlowEmitter, NotProgram, TRIVIA, call_body, close_at, local_flows
from rule_scheduled import scheduled_sites


class ScheduledImportTests(unittest.TestCase):
    @staticmethod
    def scan(source):
        return list(scheduled_sites(
            source, FlowEmitter, close_at, TRIVIA, local_flows, call_body, NotProgram
        ))

    def test_only_the_supported_payload_field_is_admitted(self):
        source = "scheduled: Some(|c, me, entry| c.gain_gold(me.side, entry.a)),"
        [row] = self.scan(source)
        self.assertEqual(row[2:5], ("scheduled", None, "flow 0 read1_give 0"))
        self.assertIn("__plan.payload_value(0, [__scheduled.a, __scheduled.b])", row[5])
        self.assertEqual(self.scan(source.replace("entry.a", "entry.b")), [])

    def test_each_callback_gets_a_fresh_plan(self):
        source = """
scheduled: Some(|c, me, _| {
    if let Some(target) = c.leftmost(me.side) {
        c.buff(target, 1, 2);
    }
}),
scheduled: Some(|c, me, state| c.gain_gold(me.side, state.a)),
"""
        first, second = self.scan(source)
        self.assertEqual(first[4], "flow 0 with1_buff 1_2")
        self.assertEqual(second[4], "flow 0 read1_give 0")
