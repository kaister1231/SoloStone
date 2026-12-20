"""Offline tests for the player feedback reader. No catalog or executable required."""
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "launcher/M26"))
from replay_match import CATALOG, SESSION, load_record, replay, verify


class Replies:
    def __init__(self):
        self.requests = []

    def request(self, req):
        self.requests.append(req)
        draft = "M|0|0|1|30|0|6|1|3|0|8|0\nA|30|pick|0|0\nC|0|HeroA\nQ|0\n"
        active = "M|1|3|1|30|10|5|1|3|0|8|0\nI|0|HeroA\nA|0|end|0|0\nB|0|CardB|name|1|2 / 3||-1|0\n"
        end = "M|2|0|1|0|0|5|1|3|8|7|1\nI|0|HeroA\n"
        data = {"lobby_custom 0 4": draft, "lobby_step 0 -4": draft, "lobby_step 0 -10": draft,
                "lobby_step 0 30": active, "lobby_grant 123": active, "lobby_step 0 0": end}[req[6:]].encode()
        return len(data), data


class MatchFeedback(unittest.TestCase):
    def setUp(self):
        self.game = dict(format="tavern-match-v1", engine=SESSION, catalog=CATALOG, seed=0,
                         rules=4, start=-4, hero="HeroA", status="completed", turn=2, placement=8,
                         actions=[dict(turn=0, gold=0, tier=1, kind="reroll_hero", move=-10),
                                  dict(turn=0, gold=0, tier=1, kind="pick", move=30),
                                  dict(turn=1, gold=3, tier=1, kind="grant", grant=123),
                                  dict(turn=1, gold=3, tier=1, kind="end", move=0)])
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "feedback.json"
        self.path.write_text(json.dumps(self.game), encoding="utf-8")

    def test_custom_replay(self):
        host = Replies()
        replay(host, load_record(self.path))
        self.assertEqual([r[6:] for r in host.requests], [
            "lobby_custom 0 4", "lobby_step 0 -10", "lobby_step 0 30", "lobby_grant 123", "lobby_step 0 0"])
        with self.assertRaisesRegex(ValueError, "standard game"):
            verify(self.path, None, None, self.path.with_suffix(".jsonl"))

    def test_decisions_only_include_pre_move_information(self):
        self.game["rules"] = 0
        self.game["actions"].pop(2)
        host = Replies()
        output = io.StringIO()
        replay(host, self.game, output)
        pick, end = map(json.loads, output.getvalue().splitlines())
        self.assertEqual(pick["slots"]["I"], [])
        self.assertEqual(end["slots"]["B"][0]["attack"], 2)
        self.assertEqual(end["gold"], 3)
        self.assertNotIn("placement", end)
        self.assertIn(str(end["selected"]), end["legal"])

    def test_reject_untrusted_input(self):
        for obj in (dict(self.game, path="private"), dict(self.game, seed=True), dict(self.game, engine="other"),
                    dict(self.game, seed=2**32), dict(self.game, rules=0), dict(self.game, actions=[{"move": -4}])):
            self.path.write_text(json.dumps(obj), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_record(self.path)

    def test_divergence(self):
        with self.assertRaisesRegex(ValueError, "result"):
            replay(Replies(), dict(self.game, placement=1))
        for update in (dict(gold=1), dict(move=999), dict(kind="sell")):
            with self.assertRaisesRegex(ValueError, "action 4"):
                replay(Replies(), dict(self.game, actions=self.game["actions"][:3]+[dict(self.game["actions"][3], **update)]))
