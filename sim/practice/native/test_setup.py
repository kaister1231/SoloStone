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
