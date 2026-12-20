"""Run the verified local development engine in an existing offline host only."""
import argparse
from contextlib import contextmanager
import csv
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import NamedTemporaryFile
import time
from uuid import uuid4

from local_slot import Slot, regular

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "engine"))
import candidate
import engine_pair as pair
import release_audit
from legacy import stage

WORK = pair.LAB / "native" / "local"
ADAPTER = "LocalLobby.dll"
BINDING = "TAVERN_LOCAL_LIBRARY"


def installed():
    home = Path.home() / "AppData/Local/SoloStone"
    config = json.loads(pair.plain_file(home / "install.json").read_text(encoding="utf-8-sig"))
    root = Path(config["clientPath"])
    if not root.is_absolute() or Path(config["root"]) != home:
        raise ValueError("Expected a registered offline copy")
    pair.plain_file(root / ".solostone-client")
    plugins = root / "BepInEx/plugins"
    for path in (root / "Hearthstone.exe", plugins / "SoloStone.Plugin.dll", plugins / ADAPTER):
        pair.plain_file(path)
    return root, pair.plain_file(home / "app/SoloStone.exe")


def verified():
    receipt = pair.load()
    source = pair.reference_root(receipt.stage_name)
    library, sha, fixture = receipt.resolve("new")
    stage.verify(source)
    if receipt != pair.from_reports(source, receipt.run, receipt.old, receipt.new):
        raise ValueError("Engine verification changed")
    if release_audit.inspect(library.name, library.read_bytes()) != {"qa_provider": 1}:
        raise ValueError("Unexpected private engine markers")
    return library, sha, fixture


def validate_build(args):
    root, output, lib, expected = args
    library, sha, _ = verified()
    folder = regular(Path(output).absolute(), directory=True)
    if (Path(root) != installed()[0] or folder.parent != WORK or not folder.name.startswith("build-")
            or any(folder.iterdir()) or Path(lib) != library or expected.lower() != sha):
        raise ValueError("Expected a new private folder and the matching local engine")


def prepare(root):
    library, sha, _ = verified()
    out = WORK / ("build-" + uuid4().hex)
    out.mkdir()
    subprocess.run(["pwsh.exe", "-NoProfile", "-NonInteractive", "-File", HERE / "build.ps1",
                    "-OfflineRoot", root, "-OutputDirectory", out, "-BoardLibrary", library,
                    "-LocalSession"], check=True)
    plugin = regular(out / ADAPTER)
    data = plugin.read_bytes()
    if (b"practice.native.lobby" not in data or sha.upper().encode("utf-16le") not in data
            or release_audit.inspect(plugin.name, data)):
        raise ValueError("Invalid lobby registration or binding")
    subprocess.run([sys.executable, "-B", "-X", "utf8", HERE / "check_playable.py"], check=True)
    stamp = dict(build=out.name, adapter=pair.digest(plugin), engine=sha,
                 host=pair.digest(root / "BepInEx/plugins/SoloStone.Plugin.dll"),
                 original=pair.digest(root / "BepInEx/plugins" / ADAPTER))
    with NamedTemporaryFile(dir=WORK, mode="w", encoding="ascii", delete=False) as file:
        json.dump(stamp, file)
    os.replace(file.name, WORK / "ready.json")
    print("Private lobby prepared", sha[:12], stamp["adapter"][:12])


def child_env(library, fixture):
    # No seeded match, scripted input, or system-wide environment overrides.
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("SOLOSTONE_", "TAVERN_LOBBY_")) and k.upper() != pair.REFERENCE_ROOT}
    env.update({candidate.CATALOG: str(fixture), BINDING: str(library),
                "TAVERN_LOBBY_PREVIEW_ONCE": "1"})
    return env


@contextmanager
def controller():
    """Serialize launch, recovery and preparation even before the host starts."""
    with (WORK / "session.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise RuntimeError("Another local session is already in progress") from error
        # Closing the handle releases the lock, including after process failure.
        yield


def busy():
    result = subprocess.check_output([str(Path(os.environ["WINDIR"]) / "System32/tasklist.exe"),
                                      "/FO", "CSV", "/NH"], timeout=20)
    rows = csv.reader(result.decode("latin-1").splitlines())
    names = {row[0].lower() for row in rows if len(row) >= 2 and row[1].isdigit()}
    if not names:
        raise RuntimeError("Could not verify the game and launcher state")
    return bool(names & {"hearthstone.exe", "solostone.exe"})


def idle():
    if busy():
        raise RuntimeError("Please close the active game and offline launcher first")


def play(root, launcher, slot):
    library, sha, fixture = verified()
    record = json.loads(regular(WORK / "ready.json").read_bytes())
    folder = WORK / record["build"]
    if folder.parent != WORK or not folder.name.startswith("build-"):
        raise ValueError("Invalid local build folder")
    plugin = regular(folder / ADAPTER)
    if (pair.digest(plugin) != record["adapter"] or sha != record["engine"]
            or pair.digest(root / "BepInEx/plugins/SoloStone.Plugin.dll") != record["host"]
            or pair.digest(slot.plugin) != record["original"]):
        raise ValueError("Local build changed. Prepare and verify the new pair first.")
    env = child_env(library, fixture)
    idle()
    slot.install(plugin)
    try:
        print("Launching offline lobby with verified engine", sha[:12], flush=True)
        # The installed launcher owns the offline checks and the client lifetime.
        # Keep the child's environment private to this launch.
        child = subprocess.Popen([launcher], cwd=launcher.parent, env=env)
        status = child.wait()
    finally:
        # Some launcher versions exit before the client closes its window.
        while busy():
            time.sleep(2)
        slot.restore()
        print("Restored and verified the previous lobby.", flush=True)
    return status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-stage", type=Path)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--validate-build", nargs=4, help=argparse.SUPPRESS)
    actions.add_argument("--prepare", action="store_true")
    actions.add_argument("--play", action="store_true")
    actions.add_argument("--restore", action="store_true")
    args = parser.parse_args()
    if args.from_stage:
        os.environ[pair.REFERENCE_ROOT] = str(args.from_stage.absolute())
    if args.validate_build:
        validate_build(args.validate_build)
        return 0
    root, launcher = installed()
    WORK.mkdir(parents=True, exist_ok=True)
    slot = Slot(root / "BepInEx/plugins" / ADAPTER, WORK)
    with controller():
        if args.prepare:
            if slot.pending:
                raise RuntimeError("Finish or restore the previous session before preparing a build")
            prepare(root)
        else:
            if slot.pending or args.restore:
                idle()
                slot.restore()
            if args.play:
                return play(root, launcher, slot)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, KeyError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        if os.name == "nt" and sys.stderr is None:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, str(error), "Tavern local session", 0x10)
        else:
            print("Local session:", error, file=sys.stderr)
        sys.exit(1)
