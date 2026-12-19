"""Verify externally supplied frozen QA inputs without a parent checkout."""
from hashlib import sha256
import json
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
CRATE = Path('crates/taverngym')


def read(path):
    return path.read_bytes().replace(b'\r\n', b'\n')


def sources(root):
    files = {name: read(root / name) for name in ('Cargo.toml', 'LICENSE', 'NOTICE')}
    for path in sorted((root / CRATE).rglob('*')):
        if path.is_file():
            files[path.relative_to(root).as_posix()] = read(path)
    return files


def digest(files):
    h = sha256()
    for name, content in sorted(files.items()):
        h.update(name.encode('utf-8') + b'\0' + sha256(content).digest())
    return h.hexdigest()


def check(label, files, expected):
    actual = digest(files)
    if actual != expected:
        raise SystemExit(f'{label} differs from the frozen baseline ({actual}). '
                         'Check the source revision and the input files.')


def verify(root, library=None):
    """Check existing inputs only. Never stage or rebuild the reference."""
    lock = json.loads(read(HERE / 'baseline.json'))
    keys = ('Cargo.toml', 'Cargo.lock', 'preset.json', 'bridge.rs', 'policy.inc')
    check('Reference build', {name: read(root / name) for name in keys}, lock['build_sha256'])
    check('Prepared dependency', sources(root / 'observed'), lock['prepared_sha256'])
    if library is not None and os.name == 'nt':
        if sha256(library.read_bytes()).hexdigest() != lock['windows_dll_sha256']:
            raise ValueError('Reference DLL differs from the frozen Windows artifact')
    return lock
