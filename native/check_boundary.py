"""Check adapter source contracts without starting a host or loading binaries."""
import argparse
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parent / "engine"
HOST_FILE = Path("BepInEx/plugins/SoloStone.Plugin.dll")
HOST_TYPES = {
    "NativeHomeUI", "NativeUIProbe", "NativeCollectionStatus",
    "NativeHiddenEntries", "NativeHelpUI",
}


def source_check():
    build = (HERE / "build.ps1").read_text(encoding="utf-8-sig")
    if "/define:TAVERN_COMPILE_CHECK" not in build or str(HOST_FILE).replace("/", "\\") not in build:
        raise ValueError("build.ps1 must guard registration and require the external host")
    if r"..\engine\release_audit.py" not in build or not (ENGINE / "release_audit.py").is_file():
        raise ValueError("missing engine release audit")
    sources = {p.name: p.read_text(encoding="utf-8-sig") for p in HERE.glob("*.cs.in")}
    players = sources["Players.cs.in"]
    if ('Path.Combine(home,"TavernStandalone",category)' not in players
            or 'LocalDataPath("Profiles")' not in players
            or 'LocalDataPath("GiftReadback")' not in sources["LobbySession.cs.in"]):
        raise ValueError("review native profile and diagnostic boundaries")
    for name in ("LocalLobby.cs.in", "PracticeBoard.cs.in"):
        text = sources[name]
        gated = re.search(r"#if\s+!TAVERN_COMPILE_CHECK\s+\[BepInPlugin\([^\n]+\]\s+"
                          r'\[BepInDependency\("solostone\.plugin"\)\]\s+#endif', text)
        if not gated or text.count("[BepInPlugin(") != 1:
            raise ValueError(f"{name} must exclude plugin registration in compile checks")
    refs = set(re.findall(r'TypeByName\("(Native\w+)"\)', sources["LegacyHost.cs.in"]))
    if refs != HOST_TYPES:
        raise ValueError(f"review changed host references: {sorted(refs ^ HOST_TYPES)}")
    for name, body in sources.items():
        if name != "LegacyHost.cs.in" and any(t in body for t in HOST_TYPES):
            raise ValueError(f"host reflection escaped the legacy adapter in {name}")
    for name in ("TableState.cs.in", "Combat.cs.in"):
        if "SessionChannel." not in sources[name] or re.search(
                r"EngineBinding\.Api\.lobby_(step|custom|grant|pool|targets|replay|end_steps)\b",
                sources[name]):
            raise ValueError(f"review shared session transport in {name}")
    if "'LegacyHost'" not in build or "'SessionChannel'" not in build:
        raise ValueError("missing adapter or shared session transport in build")
    packets = (HERE / "check_table.ps1").read_text(encoding="utf-8-sig")
    if "SessionChannel.cs.in" not in packets or "LegacyHost.cs.in" in packets:
        raise ValueError("packet tests must use the shared transport without the host")
    bindings = re.findall(r'(\w+)\s*=\s*Bind<\w+>\("(\w+)"\)', sources["EngineBinding.cs.in"])
    rust = (ENGINE / "src" / "exports.rs").read_text(encoding="utf-8")
    exports = set(re.findall(r'pub (?:unsafe )?extern "C" fn (\w+)\(', rust))
    if (len(bindings) != 11 or {symbol for _, symbol in bindings} != exports
            or any(field != symbol for field, symbol in bindings)):
        raise ValueError("engine entry point mismatch; compare EngineBinding.cs.in and exports.rs")
    print(f"Source checks only: {len(refs)} host types, {len(bindings)} engine symbol names.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-host", type=Path, metavar="ROOT",
                        help="also check for a nonempty host file under ROOT; never load it")
    args = parser.parse_args()
    print("Native play requires SoloStone.Plugin.dll. This check does not run the client.")
    try:
        source_check()
        if args.check_host is not None:
            host = args.check_host / HOST_FILE
            if not host.is_file() or host.stat().st_size == 0:
                print(f"Missing or empty external host: {HOST_FILE.as_posix()}", file=sys.stderr)
                return 2
            print("Host file present. Compatibility and runtime were not checked.")
    except (OSError, KeyError, ValueError) as error:
        print(f"Source or dependency check failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
