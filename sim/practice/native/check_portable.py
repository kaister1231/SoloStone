"""Offline deployment checks. Never run an untrusted library as a test."""
from pathlib import Path
import ctypes
import shutil
import subprocess
import sys
import tempfile


def probe(library, expected):
    module = ctypes.CDLL(str(library))
    ready = module.lobby_cards_ready
    ready.argtypes = []
    ready.restype = ctypes.c_int
    if ready() != expected:
        raise RuntimeError("Unexpected result loading the local card table")


def verify(folder):
    lib = folder/"practice_shop.dll"
    cards = folder/"cards.json"
    data = cards.read_bytes()
    if not data or data in lib.read_bytes():
        raise RuntimeError("Empty or embedded table")
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        target = root/"本机 测试"
        target.mkdir()
        dll = target/lib.name
        shutil.copyfile(lib, dll)
        local = target/cards.name

        def check(expected):
            # New process per scenario so the OnceLock cannot hide a failed load.
            subprocess.run([sys.executable, "-B", Path(__file__).resolve(), "--probe",
                            dll, str(expected)], check=True, cwd=root)

        shutil.copyfile(cards, root/cards.name)
        check(0)  # A valid file in the working directory cannot substitute for a missing one.
        local.write_bytes(data[:-1])
        check(0)
        local.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
        check(0)
        (root/cards.name).write_bytes(b"invalid")
        shutil.copyfile(cards, local)
        check(1)
    print("Local table isolation, length, digest, Unicode relocation and non-embedding passed")


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--probe":
        probe(Path(sys.argv[2]), int(sys.argv[3]))
    elif len(sys.argv) == 2:
        verify(Path(sys.argv[1]).resolve())
    else:
        raise SystemExit("Pass the locally built pair directory")
