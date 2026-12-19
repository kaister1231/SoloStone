"""Reproduce the candidate's dependency notices offline. Requires Python 3.11+."""
import argparse
from collections import defaultdict
from hashlib import sha256
import io
import os
from pathlib import Path
import tarfile
import tomllib

from code_stage import CODE, check_code
from legacy.stage import read

HERE = Path(__file__).resolve().parent
OUT = HERE / "THIRD_PARTY_NOTICES.txt"
CARGO = Path(os.environ.get("CARGO_HOME", Path.home() / ".cargo"))


def registry_license(package):
    key = f"{package['name']}-{package['version']}"
    for file in (CARGO / "registry/cache").glob(f"*/{key}.crate"):
        data = file.read_bytes()
        if sha256(data).hexdigest() == package["checksum"]:
            break
    else:
        raise ValueError(f"No checksum-matched local crate for {key}")
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        def text(name):
            entry = archive.getmember(f"{key}/{name}")
            if not entry.isfile() or entry.size > 1_000_000:
                raise ValueError(f"Unexpected notice input in {key}")
            return archive.extractfile(entry).read().decode("utf-8").replace("\r\n", "\n")
        license_id = tomllib.loads(text("Cargo.toml"))["package"]["license"]
        if license_id not in {"MIT", "MIT OR Apache-2.0", "MIT/Apache-2.0", "Unlicense OR MIT",
                              "(MIT OR Apache-2.0) AND Unicode-3.0"}:
            raise ValueError(f"Review {key} license before updating")
        body = text("LICENSE" if package["name"] == "generic-array" else "LICENSE-MIT")
        if "Unicode-3.0" in license_id:
            body = body.rstrip() + "\n\n" + text("LICENSE-UNICODE")
    return f"{key} ({license_id})", body.rstrip()


def render():
    check_code(CODE)
    packages = tomllib.loads(read(HERE / "crates/Cargo.lock").decode())["package"]
    groups = defaultdict(list)
    for package in packages:
        if "source" not in package:
            if package["name"] not in {"practice_board", "tavern-core", "tavern-session", "tavern-catalog", "taverngym"}:
                raise ValueError("Review new path dependency")
            continue
        name, body = registry_license(package)
        groups[body].append(name)
    intro = """SoloStone practice engine | Third-party notices
Generated offline by notices.py. See RELEASE.md and the repository NOTICE.
Only the historical comparison build uses the external simulator and registry packages.
The simulator license does not grant rights to game content.

AutoTavern / TavernGym
https://github.com/MCG-NJU/AutoTavern
"""
    sections = [intro.rstrip(), read(CODE / "LICENSE").decode().rstrip(), read(CODE / "NOTICE").decode().rstrip(),
                "crates/Cargo.lock dependencies, including build and platform-specific dependencies\n"
                "The MIT option is used where available. Additional Unicode terms follow where applicable."]
    for body, names in groups.items():
        sections.append("\n".join(sorted(names)) + "\n\n" + body)
    return "\n\n".join(sections) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Update the checked-in notices")
    args = parser.parse_args()
    content = render().encode("utf-8")
    if args.write:
        OUT.write_bytes(content)
    if read(OUT) != content:
        raise SystemExit("Third-party notices are stale")
    print("Dependency notices verified.")
