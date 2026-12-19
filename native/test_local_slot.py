"""Exercise the adapter slot with inert files in a temporary directory."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

if __package__:
    from .local_slot import Slot
else:
    from local_slot import Slot


class SlotTests(unittest.TestCase):
    original = b"\x00original\r\n\xff" + bytes(range(256))
    candidate = b"\xffcandidate\x00\n" + bytes(reversed(range(256)))

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.plugin = root / "plugins" / "LocalLobby.dll"
        self.adapter = root / "build" / "LocalLobby.dll"
        self.store = root / "private"
        for folder in (self.plugin.parent, self.adapter.parent, self.store):
            folder.mkdir()
        self.plugin.write_bytes(self.original)
        self.adapter.write_bytes(self.candidate)
        self.slot = Slot(self.plugin, self.store)

    def test_restore_preserves_exact_bytes(self):
        self.assertFalse(self.slot.pending)
        self.slot.install(self.adapter)
        self.assertTrue(self.slot.pending)
        self.assertEqual(self.plugin.read_bytes(), self.candidate)
        self.assertEqual(self.slot.backup.read_bytes(), self.original)
        self.slot.restore()
        self.assertFalse(self.slot.pending)
        self.assertEqual(self.plugin.read_bytes(), self.original)

    def test_restore_is_idempotent(self):
        self.slot.install(self.adapter)
        self.slot.restore()
        self.slot.restore()
        self.assertFalse(self.slot.pending)
        self.assertEqual(self.plugin.read_bytes(), self.original)

    def test_second_install_cannot_replace_original_backup(self):
        self.slot.install(self.adapter)
        with self.assertRaises((ValueError, RuntimeError)):
            self.slot.install(self.adapter)
        self.assertTrue(self.slot.pending)
        self.assertEqual(self.plugin.read_bytes(), self.candidate)
        self.assertEqual(self.slot.backup.read_bytes(), self.original)
        self.slot.restore()
        self.assertEqual(self.plugin.read_bytes(), self.original)

    def test_restore_refuses_third_party_change(self):
        self.slot.install(self.adapter)
        changed = self.candidate[:-1] + b"\x01"
        self.plugin.write_bytes(changed)
        with self.assertRaises((ValueError, RuntimeError)):
            self.slot.restore()
        self.assertTrue(self.slot.pending)
        self.assertEqual(self.plugin.read_bytes(), changed)
        self.assertEqual(self.slot.backup.read_bytes(), self.original)

    def test_new_instance_recovers_interrupted_install(self):
        self.slot.install(self.adapter)
        recovered = Slot(self.plugin, self.store)
        self.assertTrue(recovered.pending)
        recovered.restore()
        self.assertEqual(self.plugin.read_bytes(), self.original)
        self.assertFalse(Slot(self.plugin, self.store).pending)

    def test_corrupt_backup_cannot_overwrite_current_plugin(self):
        self.slot.install(self.adapter)
        self.slot.backup.write_bytes(self.original[:-1] + b"\xfe")
        with self.assertRaises((ValueError, RuntimeError)):
            self.slot.restore()
        self.assertTrue(self.slot.pending)
        self.assertEqual(self.plugin.read_bytes(), self.candidate)


if __name__ == "__main__":
    unittest.main()
