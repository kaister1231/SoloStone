"""Build an isolated Windows test payload. Does not touch the installed game."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'compat'))
from check import ARCHIVE, digest, require


def build(payload, session, expected, target, release_commit=None):
    raw = (payload / 'Source.zip').read_bytes()
    require(digest(raw) == ARCHIVE, 'M26 source mismatch')
    require(hashlib.sha256(session.read_bytes()).hexdigest() == expected, 'session build mismatch')
    home = Path(os.environ['LOCALAPPDATA']) / 'SoloStone'
    profile = json.loads((home/'install.json').read_text(encoding='utf-8-sig'))
    require(profile['releaseVersion'] == '0.7.0' and profile['clientVersion'] == '37.2.0',
            'host profile mismatch')
    root = Path(profile['clientPath'])
    plugin = root/'BepInEx/plugins/SoloStone.Plugin.dll'
    require(digest(plugin.read_bytes()) == 'AFC1E55089857594E43622F069419BD0DA544AA5BE3EE65F16454BC57FF6E172',
            'host version')
    subprocess.run([sys.executable, '-I', Path(__file__).with_name('build.py'),
                    '--managed', root/'Hearthstone_Data/Managed', '--loader', root/'BepInEx/core',
                    '--session', session, '--output', target,
                    *(['--release-commit', release_commit] if release_commit else ['--check-only'])], check=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('payload', type=Path)
    parser.add_argument('session', type=Path)
    parser.add_argument('sha256', help='digest printed by engine/host/build_host.py')
    parser.add_argument('output', type=Path)
    parser.add_argument('--release-commit', help='full reviewed Git SHA for the M26.2 installer')
    args = parser.parse_args()
    build(args.payload.resolve(), args.session.resolve(), args.sha256, args.output.resolve(), args.release_commit)
