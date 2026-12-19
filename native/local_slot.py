"""Reversible swap of one offline adapter. This module never starts a game."""
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
from tempfile import NamedTemporaryFile


def regular(path, *, directory=False):
    for p in (*reversed(path.parents), path):
        info = p.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024:
            raise ValueError("Redirected local session path")
    if directory:
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError("Expected a session directory")
    elif not stat.S_ISREG(info.st_mode) or info.st_size == 0 or info.st_nlink != 1:
        raise ValueError("Expected one nonempty local file")
    return path


def digest(data):
    return sha256(data).hexdigest()


def replace(path, data, expected):
    # Keep temp files on the same volume as the target, outside plugin discovery.
    with NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        if digest(regular(path).read_bytes()) != expected:
            raise ValueError("Adapter changed during preparation")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


class Slot:
    def __init__(self, plugin, store):
        self.plugin = Path(plugin).absolute()
        self.store = regular(Path(store).absolute(), directory=True)
        self.ticket = self.store / "pending.json"
        if self.plugin.name != "LocalLobby.dll":
            raise ValueError("Only the existing offline lobby may be swapped")

    @property
    def pending(self):
        return os.path.lexists(self.ticket)

    def _record(self):
        rec = json.loads(regular(self.ticket).read_bytes())
        if rec["target"] != digest(os.fsencode(self.plugin)):
            raise ValueError("Different offline installation")
        for field in ("original", "session"):
            value = rec[field]
            if len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
                raise ValueError("Invalid recovery record")
        return rec

    @property
    def backup(self):
        return self.store / (self._record()["original"] + ".bak")

    def install(self, adapter):
        if self.pending:
            raise RuntimeError("A previous local session needs recovery")
        original = regular(self.plugin).read_bytes()
        new = regular(Path(adapter).absolute()).read_bytes()
        if original == new:
            raise ValueError("Session adapter already installed")
        record = dict(original=digest(original), session=digest(new),
                      target=digest(os.fsencode(self.plugin)))
        backup = self.store / (record["original"] + ".bak")
        if not backup.exists():
            with backup.open("xb") as out:
                out.write(original)
                out.flush()
                os.fsync(out.fileno())
        if regular(backup).read_bytes() != original:
            raise ValueError("Recovery copy does not match the existing lobby")
        # The record is durable before the only write to the plugin directory.
        with self.ticket.open("x", encoding="ascii") as out:
            json.dump(record, out)
            out.flush()
            os.fsync(out.fileno())
        replace(self.plugin, new, record["original"])

    def restore(self):
        if not self.pending:
            return
        record = self._record()
        data = regular(self.backup).read_bytes()
        if digest(data) != record["original"]:
            raise ValueError("Damaged recovery copy")
        current = digest(regular(self.plugin).read_bytes())
        if current != record["original"]:
            if current != record["session"]:
                raise ValueError("The lobby was modified externally. Recovery left it untouched.")
            replace(self.plugin, data, current)
        if digest(regular(self.plugin).read_bytes()) != record["original"]:
            raise ValueError("Restored lobby failed validation")
        self.ticket.unlink()
