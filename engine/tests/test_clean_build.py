"""Rebuild the standard library from an explicit source set, with no Git or QA tree."""
import ctypes as ct
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from abi import BUFFERED, CLOCK, COST, Library

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from candidate import build_env, check_graph, run_cargo

# Keep this small. New build inputs should require review and a test change.
INPUTS = (
    "Cargo.toml", "Cargo.lock", "build.rs", "src/lib.rs", "src/exports.rs",
    "core/Cargo.toml", "core/src/lib.rs", "core/src/tests.rs", "core/src/commit.rs", "core/src/effect.rs",
    "core/src/driver.rs", "core/src/driver_tests.rs",
    "core/src/lobby.rs", "core/src/lobby_tests.rs",
    "core/src/practice.rs", "core/src/query.rs",
    "core/src/rule.rs", "core/tests/rules.rs", "core/tests/numeric_session.rs",
    "core/tests/offers.rules", "core/src/rule_tests.rs", "core/tests/reference.rules",
)


def probe(path):
    """Exercise every v1 symbol and check that failed calls leave memory untouched."""
    lib = Library(path).lib
    cases = {
        "board_step": ((722, -1), -2),
        "lobby_step": ((723, -4), -2),
        "lobby_custom": ((724, 15), -2),
        "lobby_grant": ((42,), -2),
        "lobby_pool": ((), -1),
        "lobby_targets": ((1,), -1),
        "lobby_history": ((), 0),
        "lobby_replay": ((), 0),
        "lobby_end_steps": ((), 0),
    }
    if set(cases) != set(BUFFERED):
        raise AssertionError("Review new buffered ABI calls")
    sentinel = b"\xa5" * 64
    buf = ct.create_string_buffer(sentinel, len(sentinel))
    for name, (args, status) in cases.items():
        for pointer, cap in ((buf, 64), (buf, 1), (buf, 0), (None, 64), (None, 0)):
            expected = -1 if status and (pointer is None or not cap) else status
            actual = getattr(lib, name)(*args, pointer, cap)
            if actual != expected or buf.raw != sentinel:
                raise AssertionError(f"{name} returned {actual}, expected {expected} and no write")
    for flags in (16, 256, 257, 0xffffffff):
        if lib.lobby_custom(1, flags, buf, 64) != -1 or buf.raw != sentinel:
            raise AssertionError("Invalid custom flags must be rejected before dispatch")
    if any(getattr(lib, COST)(key) != -2 for key in (None, b"probe", b"\xff")):
        raise AssertionError("No lookup should be available")
    if any(getattr(lib, CLOCK)(index) for index in (*range(7), 0xffffffff)):
        raise AssertionError("No timings should be available")


def rebuild(root):
    source = root / "workspace"
    cargo = root / "empty cargo home"
    cargo.mkdir(parents=True)
    for name in INPUTS:
        dest = source / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(HERE / name, dest)
    env = build_env(source, cargo)
    for key in ("RUSTC_WRAPPER", "RUSTC_WORKSPACE_WRAPPER", "CARGO_TARGET_DIR", "CARGO_BUILD_TARGET_DIR"):
        env.pop(key, None)
    check_graph(source, env)
    run_cargo("test", env, workspace=source, output=root)
    library = run_cargo("build", env, workspace=source, output=root)
    # Drop the library handle before TemporaryDirectory cleans up on Windows.
    subprocess.run([sys.executable, "-B", "-X", "utf8", Path(__file__).resolve(), "--probe", library],
                   cwd=source, env=env, check=True)
    return library.read_bytes()


def check(reference=None):
    with TemporaryDirectory(prefix="tavern-build-") as tmp:
        first = rebuild(Path(tmp) / "one")
        # Catch PE timestamps even with a very fast linker.
        if sys.platform == "win32":
            time.sleep(1.05)
        second = rebuild(Path(tmp) / "a different root")
        if first != second:
            raise AssertionError("Clean builds differ between temporary roots")
        if reference is not None and first != reference.read_bytes():
            raise AssertionError("Clean builds agree but differ from the workspace library")
        print("Clean offline builds match, 11 ABI exports checked. SHA-256", sha256(first).hexdigest())


if __name__ == "__main__":
    if sys.argv[1:2] == ["--probe"]:
        probe(Path(sys.argv[2]))
    else:
        check(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
