"""Exercise the private controller with fake files and a simulated launcher only."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock

import play_local as local
from local_slot import Slot


class ControllerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        store = Path(tmp.name).resolve()
        self.root = store / "host"
        self.launcher = self.root / "launcher.exe"
        plugins = self.root / "BepInEx/plugins"
        plugins.mkdir(parents=True)
        host = plugins / "SoloStone.Plugin.dll"
        host.write_bytes(b"host")
        self.slot = Slot(plugins / local.ADAPTER, store)
        self.slot.plugin.write_bytes(b"previous")
        build = store / "build-test"
        build.mkdir()
        self.adapter = build / local.ADAPTER
        self.adapter.write_bytes(b"temporary")
        stamp = dict(build=build.name, host=local.pair.digest(host), engine="engine-id",
                     original=local.pair.digest(self.slot.plugin), adapter=local.pair.digest(self.adapter))
        (store / "ready.json").write_text(json.dumps(stamp), encoding="ascii")
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(local, "WORK", store))
        stack.enter_context(patch.object(local, "installed", return_value=(self.root, self.launcher)))
        stack.enter_context(patch.object(local, "verified", return_value=("local-lib", "engine-id", "local-fixture")))
        self.launch = stack.enter_context(patch.object(local.subprocess, "Popen"))
        self.busy = stack.enter_context(patch.object(local, "busy", return_value=False))

    def run_action(self, action):
        with patch.object(local.sys, "argv", ["play_local.py", action]):
            return local.main()

    def test_child_only_and_wait_for_host(self):
        def start(argv, cwd, env):
            self.assertEqual(argv, [self.launcher])
            self.assertEqual(cwd, self.launcher.parent)
            self.assertEqual(env[local.BINDING], "local-lib")
            self.assertEqual(env[local.candidate.CATALOG], "local-fixture")
            self.assertEqual(env["TAVERN_LOBBY_PREVIEW_ONCE"], "1")
            self.assertNotIn("SOLOSTONE_TAVERN_TEST_SEED", env)
            self.assertNotIn("TAVERN_LOBBY_SEED", env)
            self.assertNotIn(local.pair.REFERENCE_ROOT, env)
            self.assertTrue(self.slot.pending)
            self.assertEqual(self.slot.plugin.read_bytes(), b"temporary")
            return Mock(wait=Mock(return_value=7))

        self.launch.side_effect = start
        self.busy.side_effect = [False, True, False]
        with patch.dict(os.environ, {"SOLOSTONE_TAVERN_TEST_SEED": "9", "TAVERN_LOBBY_SEED": "5",
                                     local.pair.REFERENCE_ROOT: "private", local.BINDING: "old"}), \
                patch.object(local.time, "sleep") as pause:
            self.assertEqual(self.run_action("--play"), 7)
            pause.assert_called_once_with(2)
            self.assertEqual(os.environ[local.BINDING], "old")
            self.assertEqual(os.environ["SOLOSTONE_TAVERN_TEST_SEED"], "9")
        self.assertFalse(self.slot.pending)
        self.assertEqual(self.slot.plugin.read_bytes(), b"previous")

    def test_spawn_error_restores_original(self):
        self.launch.side_effect = OSError("launcher unavailable")
        with self.assertRaises(OSError):
            self.run_action("--play")
        self.assertFalse(self.slot.pending)
        self.assertEqual(self.slot.plugin.read_bytes(), b"previous")

    def test_concurrent_operations_refused(self):
        with local.controller():
            for action in ("--play", "--restore", "--prepare"):
                with self.subTest(action=action), self.assertRaises(RuntimeError):
                    self.run_action(action)
        self.launch.assert_not_called()
        self.assertFalse(self.slot.pending)
        self.assertEqual(self.run_action("--restore"), 0)

    def test_preparation_and_busy_recovery_do_not_touch_live_plugin(self):
        self.slot.install(self.adapter)
        with self.assertRaises(RuntimeError):
            self.run_action("--prepare")
        self.busy.return_value = True
        for action in ("--play", "--restore"):
            with self.assertRaises(RuntimeError):
                self.run_action(action)
        self.assertTrue(self.slot.pending)
        self.assertEqual(self.slot.plugin.read_bytes(), b"temporary")
        self.busy.return_value = False
        self.assertEqual(self.run_action("--restore"), 0)
        self.assertEqual(self.slot.plugin.read_bytes(), b"previous")

    def test_modified_build_rejected_before_swap(self):
        self.adapter.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.run_action("--play")
        self.launch.assert_not_called()
        self.assertFalse(self.slot.pending)
        self.assertEqual(self.slot.plugin.read_bytes(), b"previous")


class ProcessListTests(unittest.TestCase):
    def test_unavailable_process_list_blocks_swaps(self):
        with patch.dict(os.environ, {"WINDIR": "unused"}), \
                patch.object(local.subprocess, "check_output") as query:
            for result in (b"", b"tasklist error"):
                query.return_value = result
                with self.assertRaises(RuntimeError):
                    local.idle()
            for image in (b"Hearthstone.exe", b"SOLOSTONE.EXE"):
                query.return_value = b'"' + image + b'","1234","Console","1","88 K"\r\n'
                self.assertTrue(local.busy())
            query.return_value = b'"Other.exe","1234","Console","1","88 K"\r\n'
            self.assertFalse(local.busy())


if __name__ == "__main__":
    unittest.main()
