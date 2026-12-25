"""No external downloads, real processes, client files or system installation."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("setup_tavern", Path(__file__).with_name("setup_tavern.py"))
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


class SetupTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        self.source = self.home/"original"
        self.source.mkdir()
        self.root = self.home/"install"
        self.client = self.root/"client"
        self.client.mkdir(parents=True)
        self.stage = self.home/"bundle"
        self.stage.mkdir()
        for name in setup.FILES:
            (self.stage/name).write_text("local test only")
        (self.client/"Hearthstone.exe").touch()
        (self.client/".solostone-client").write_text("fixture")
        self.record = dict(schema=2, installId="fixture", releaseVersion="0.7.0",
                           clientPath=str(self.client), root=str(self.root), source=str(self.source))
        self.save()
        files = {}
        for name in ("client.config", "BepInEx/plugins/SoloStone.Plugin.dll",
                     "BepInEx/core/BepInEx.dll", "BepInEx/core/0Harmony.dll"):
            file = self.client/name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(b"local fixture")
            files[name] = setup.digest(file)
        (self.home/"payload.json").write_text(json.dumps(dict(files=files)))
        self.args = (self.source, self.root, self.home)
        self.plugins = self.client/"BepInEx/plugins"

    def save(self):
        (self.root/"install.json").write_text(json.dumps(self.record), encoding="utf8")

    def test_roundtrip_without_overwrite(self):
        with patch.object(setup, "idle"):
            path = setup.deploy(*self.args, self.stage)
            self.assertEqual(set(p.name for p in path.iterdir()), set(setup.FILES))
            self.assertRaises(RuntimeError, setup.deploy, *self.args, self.stage)
            self.assertEqual(list(self.source.iterdir()), [])

    def test_bad_install(self):
        for key, value in (("clientPath", str(self.source)), ("installId", "wrong"),
                           ("releaseVersion", "other"), ("sandbox", "test"), ("schema", 1)):
            with self.subTest(key=key):
                original = self.record.copy()
                self.record[key] = value
                self.save()
                self.assertRaises(RuntimeError, setup.destination, *self.args)
                self.record = original

    def test_existing_plugin_and_bad_config(self):
        old = self.plugins/"LocalLobby.dll"
        old.write_bytes(b"old")
        self.assertRaises(RuntimeError, setup.destination, *self.args)
        self.assertEqual(old.read_bytes(), b"old")
        old.unlink()
        (self.client/"client.config").write_text("changed")
        self.assertRaises(RuntimeError, setup.destination, *self.args)

    def test_busy(self):
        with patch.object(setup.subprocess, "check_output", return_value=b'"Hearthstone.exe","1"'):
            self.assertRaises(RuntimeError, setup.deploy, *self.args, self.stage)
        self.assertFalse((self.plugins/"LocalTavern").exists())

    def test_tracker_detection(self):
        self.assertEqual(setup.detect_trackers(b'"HearthstoneDeckTracker.exe","123"'),
                         ["HearthstoneDeckTracker.exe"])
        self.assertEqual(setup.detect_trackers(b'"OtherAgent.exe","1"'), [])

    def test_guard_allows_read_denies_write_and_replace_then_releases(self):
        cfg = self.client/"client.config"
        other = self.home/"replacement"
        other.write_bytes(b"replace")
        with setup.open_config(cfg):
            self.assertEqual(cfg.read_bytes(), b"local fixture")
            self.assertRaises(PermissionError, cfg.write_bytes, b"bad")
            self.assertRaises(PermissionError, other.replace, cfg)
        other.replace(cfg)
        self.assertEqual(cfg.read_bytes(), b"replace")

    def test_no_linked_config(self):
        cfg = self.client/"client.config"
        (self.home/"linked").hardlink_to(cfg)
        with self.assertRaises(RuntimeError):
            with setup.open_config(cfg, repair=True):
                self.fail("hard link was accepted")

    def test_protected_launch_repairs_only_known_tracker_output(self):
        app = self.home/"launcher"
        (app/"payload").mkdir(parents=True)
        exe = app/"SoloStone.exe"
        exe.touch()
        good = app/"payload/client.config"
        good.write_bytes(b"local fixture")
        cfg = self.client/"client.config"
        previous = b"[Log]\nFileSizeLimit.Int=-1"
        with patch.object(setup, "TOOLS", self.home), \
             patch.object(setup, "EXE_HASH", setup.digest(exe)), \
             patch.object(setup, "CONFIG_HASH", setup.digest(good)), \
             patch.object(setup.subprocess, "Popen") as run:
            def while_running():
                self.assertEqual(cfg.read_bytes(), good.read_bytes())
                self.assertRaises(PermissionError, cfg.write_bytes, previous)
                return 0
            run.return_value.wait.side_effect = while_running
            for modded in (True, False):
                cfg.write_bytes(previous)
                setup.protected_launch(self.client, app, modded)
                self.assertEqual(run.call_args.args[0], [exe, "launch"] + (["--modded"] if modded else []))
                self.assertEqual(len(run.call_args.kwargs["startupinfo"].lpAttributeList["handle_list"]), 1)
            backups = list((self.home/"config-backups").glob("*.bak"))
            self.assertEqual(len(backups), 2)
            self.assertTrue(all(f.read_bytes() == previous for f in backups))
            run.reset_mock()
            for raw in (b"unrecognized", previous + b"\nlocal", previous + b"\n"*5000 + b"user"):
                cfg.write_bytes(raw)
                self.assertRaises(RuntimeError, setup.protected_launch, self.client, app, False)
                self.assertEqual(cfg.read_bytes(), raw)
            cfg.write_bytes(previous)
            good.write_bytes(b"wrong payload")
            self.assertRaises(RuntimeError, setup.protected_launch, self.client, app, False)
            self.assertEqual(cfg.read_bytes(), previous)
            run.assert_not_called()

    def test_child_inherits_guard_after_parent_closes(self):
        import sys
        import msvcrt
        import os
        import subprocess
        cfg = self.client/"client.config"
        with setup.open_config(cfg) as f:
            handle = msvcrt.get_osfhandle(f.fileno())
            startup = subprocess.STARTUPINFO(lpAttributeList={"handle_list": [handle]})
            os.set_handle_inheritable(handle, True)
            try:
                proc = subprocess.Popen([sys.executable, "-I", "-c", "import sys; sys.stdin.read()"],
                                        stdin=subprocess.PIPE, startupinfo=startup, close_fds=True)
            finally:
                os.set_handle_inheritable(handle, False)
        with proc:
            try:
                self.assertRaises(PermissionError, cfg.write_bytes, b"bad")
            finally:
                proc.communicate(timeout=10)
        cfg.write_bytes(b"released")

    def test_cancel(self):
        with patch.object(setup, "BASE", self.root), patch("builtins.input", return_value=""), \
             patch.object(setup.subprocess, "run") as run:
            setup.install(self.source, self.home, self.stage)
            run.assert_not_called()
            self.assertFalse((self.plugins/"LocalTavern").exists())

    def test_fresh_uses_upstream_setup_only(self):
        fresh = self.home/"fresh"
        tools = self.home/"tools"
        tools.mkdir()
        app = self.home/"app"
        app.mkdir()
        with patch.object(setup, "BASE", fresh), patch.object(setup, "TOOLS", tools), \
             patch("builtins.input", return_value="INSTALL"), patch.object(setup, "idle"), \
             patch.object(setup, "check_client"), patch.object(setup, "deploy"), \
             patch.object(setup.subprocess, "run") as run:
            setup.install(self.source, app, self.stage)
            self.assertEqual(run.call_count, 1)
            self.assertEqual(run.call_args.args[0][1:], ["setup", "--quiet", "--source", self.source])


if __name__ == "__main__":
    unittest.main()
