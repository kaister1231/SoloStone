"""Check adapter source contracts without starting a host or loading binaries."""
import argparse
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parent / "engine"
HOST_FILE = Path("BepInEx/plugins/SoloStone.Plugin.dll")
HOST_TYPES = {
    "NativeHiddenEntries",
    "NativeUIProbe",
}


def host_inventory(sources, build, player):
    """Count source-level edges, separately from the runtime compatibility check."""
    adapter = "LegacyHost.cs.in"
    refs = set()
    registrations = []
    for name, text in sources.items():
        for retired in ("NativeHelpUI", "NativeCollectionStatus", "NativeHomeUI"):
            if retired in text:
                raise ValueError(f"retired dependency {retired} in {name}")
        if name not in (adapter, "PracticeBoard.cs.in"):
            if re.search(r'LegacyHost\b|BepInPlugin\s*\(|BepInDependency\s*\(|SOLOSTONE_LOBBY_',text):
                raise ValueError(f"legacy host dependency outside the adapter in {name}")
        lookups = re.findall(r'\bTypeByName\s*\(\s*"([^"]+)"\s*\)', text)
        if len(lookups) != len(re.findall(r"\bTypeByName\s*\(", text)):
            raise ValueError(f"review nonliteral type lookup in {name}")
        if name == adapter:
            refs.update(lookups)
        elif (set(lookups) - {"BattlegroundsGuideButton"}
              or any(t in text for t in HOST_TYPES)):
            raise ValueError(f"host reflection escaped the legacy adapter in {name}")
        registrations.extend([name] * len(re.findall(
            r'\bBepInDependency\s*\(\s*"solostone\.plugin"', text)))
    if refs != HOST_TYPES:
        raise ValueError(f"review changed host references: {sorted(refs ^ HOST_TYPES)}")
    if sorted(registrations) != [adapter, "PracticeBoard.cs.in"]:
        raise ValueError("review plugin dependency declarations")
    if "LegacyHost." in sources["GalleryControl.cs.in"] or "'GalleryControl'" not in build:
        raise ValueError("gallery button must build without legacy UI helpers")
    host = str(HOST_FILE).replace("/", "\\")
    if (build.count(host) != 1 or
            'if ($LocalSession -and !(Test-Path -LiteralPath "$root\\' + host + '" -PathType Leaf))' not in build
            or "[Parameter(ParameterSetName='Installed')][switch]$LocalSession" not in build
            or "--validate-build" not in build):
        raise ValueError("restrict the host requirement to validated local play")
    checks = ["install.json", ".solostone-client", HOST_FILE.name, "app/SoloStone.exe"]
    if not all(item in player for item in checks):
        raise ValueError("review the registered offline launch checks")
    return dict(types=sorted(refs), plugins=sorted(registrations), launch_checks=checks,
                compile_requires_plugin=False, play_requires_plugin=True)


def check_data_root(sources):
    # Both the plugin and the launcher compile the same save-root declaration.
    roots = """#if SEASON15_PREVIEW
    internal const string DataRoot="TavernStandalone-S15-Preview";
#else
    internal const string DataRoot="TavernStandalone";
#endif"""
    if (roots not in sources["MatchRecord.cs.in"]
            or 'Path.Combine(home,MatchRecord.DataRoot,category)' not in sources["Players.cs.in"]):
        raise ValueError("review separate preview and stable profile roots")


def source_check():
    build = (HERE / "build.ps1").read_text(encoding="utf-8-sig")
    if "/define:TAVERN_COMPILE_CHECK" not in build:
        raise ValueError("build.ps1 must guard registration")
    if r"..\engine\release_audit.py" not in build or not (ENGINE / "release_audit.py").is_file():
        raise ValueError("missing engine release audit")
    sources = {p.name: p.read_text(encoding="utf-8-sig") for p in HERE.glob("*.cs.in")}
    players = sources["Players.cs.in"]
    check_data_root(sources)
    if ('LocalDataPath("Profiles")' not in players
            or 'LocalDataPath("GiftReadback")' not in sources["LobbySession.cs.in"]):
        raise ValueError("review native profile and diagnostic boundaries")
    for name in ("LegacyHost.cs.in", "PracticeBoard.cs.in"):
        text = sources[name]
        gated = re.search(r"#if\s+!TAVERN_COMPILE_CHECK\s+\[BepInPlugin\([^\n]+\]\s+"
                          r'\[BepInDependency\("solostone\.plugin"\)\]\s+#endif', text)
        if not gated or text.count("[BepInPlugin(") != 1:
            raise ValueError(f"{name} must exclude plugin registration in compile checks")
    report = host_inventory(sources, build, (HERE / "play_local.py").read_text(encoding="utf-8"))
    for name in ("TableState.cs.in", "Combat.cs.in"):
        if "SessionChannel." not in sources[name] or re.search(
                r"EngineBinding\.Api\.lobby_(step|custom|grant|pool|targets|replay|end_steps)\b",
                sources[name]):
            raise ValueError(f"review shared session transport in {name}")
    if ("'SessionChannel'" not in build or build.count("LegacyHost.cs.in") != 1 or "'LegacyHost'" in build or
            not re.search(r'if \(\$LocalSession\)\s*\{[^}]*LegacyHost\.cs\.in[^}]*\}', build)):
        raise ValueError("only a validated local session can include the legacy adapter")
    if ("StartOffline(LegacyHost.Bind,LegacyHost.Active,LegacyHost.ProfileBusy)" not in sources["LegacyHost.cs.in"]
            or "EngineBinding.MatchesRoot(Paths.GameRootPath)" not in sources["LocalLobby.cs.in"]):
        raise ValueError("offline startup and root checks must stay connected")
    packets = (HERE / "check_table.ps1").read_text(encoding="utf-8-sig")
    if "SessionChannel.cs.in" not in packets or "LegacyHost.cs.in" in packets:
        raise ValueError("packet tests must use the shared transport without the host")
    bindings = re.findall(r'(\w+)\s*=\s*Bind<\w+>\("(\w+)"\)', sources["EngineBinding.cs.in"])
    rust = (ENGINE / "src" / "exports.rs").read_text(encoding="utf-8")
    exports = set(re.findall(r'pub (?:unsafe )?extern "C" fn (\w+)\(', rust))
    if (len(bindings) != 11 or {symbol for _, symbol in bindings} != exports
            or any(field != symbol for field, symbol in bindings)):
        raise ValueError("engine entry point mismatch; compare EngineBinding.cs.in and exports.rs")
    report["engine_symbols"] = len(bindings)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print the source inventory as JSON")
    parser.add_argument("--check-host", type=Path, metavar="ROOT",
                        help="also check for a nonempty host file under ROOT; never load it")
    args = parser.parse_args()
    if args.json and args.check_host is not None:
        parser.error("--json is source-only")
    try:
        report = source_check()
        if args.json:
            print(json.dumps(report, sort_keys=True))
            return 0
        print("Native play requires SoloStone.Plugin.dll. This check does not run the client.")
        print(f"Source checks only: {len(report['types'])} host types, "
              f"{report['engine_symbols']} engine symbol names.")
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
