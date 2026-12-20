"""M26 compatibility monitor. No game launch, installation or content updates."""
import difflib
import argparse, hashlib, io, json, os, re, subprocess, sys, tempfile, zipfile
from pathlib import Path
from urllib.request import urlopen

FEED = 'https://us.version.battle.net/v2/products/hsb/versions'
ARCHIVE = '0C477119E2261F4E2DCC45FBE6D755CD97504BD95987CE182511A601A6F94BB8'
BASE = '37.2.0'
BUILD = '258741'
NUMBER = r'(?:0|[1-9][0-9]{0,8})'


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def classify(version):
    require(re.fullmatch(NUMBER + r'(?:\.' + NUMBER + r'){2}', version), 'invalid version')
    a, b = [tuple(map(int, s.split('.'))) for s in (version, BASE)]
    if a == b:
        return 'baseline'
    if a < b or a[0] != b[0]:
        return 'blocked'
    return 'patch' if a[:2] == b[:2] else 'minor-review'


def parse(data):
    header, *rows = data.splitlines()
    names = [x.split('!')[0] for x in header.split('|')]
    found = {}
    for row in rows:
        cells = row.split('|')
        region = cells[0]
        if region not in ('us', 'eu'):
            continue
        require(region not in found and len(cells) == len(names), 'ambiguous region')
        fields = dict(zip(names, cells))
        parts = fields['VersionsName'].split('.')
        require(len(parts) in (4, 5) and all(re.fullmatch(NUMBER, p) for p in parts)
                and parts[3] == fields['BuildId'], 'invalid build')
        found[region] = ('.'.join(parts[:3]), parts[3], parts[4] if len(parts) == 5 else None)
    require(len(found) == 2, 'missing US/EU build')
    return found


def assess(version, data_build, program_build):
    state = classify(version)
    if state not in ('baseline', 'patch'):
        return state
    if program_build is None:
        return 'baseline' if state == 'baseline' and data_build == BUILD else 'unknown-program'
    if program_build != BUILD:
        return 'program-review'
    if (version, data_build) == ('37.2.2', '260747'):
        return 'tested-data'
    if state == 'baseline' and data_build == BUILD:
        return 'baseline'
    return 'data-only'


def log_versions(line):
    match = re.search(r'BattleNet version: Product = ([0-9.]+), Data = ([0-9]+)\b', line)
    require(match, 'missing session versions')
    return match.groups()


def watch():
    with urlopen(FEED, timeout=20) as response:
        regions = parse(response.read(65536).decode('utf-8-sig'))
    changed = False
    for region, (version, data, program) in sorted(regions.items()):
        state = assess(version, data, program)
        print(region, version, 'data', data, 'program', program or 'unspecified', state)
        changed |= state not in ('baseline', 'tested-data', 'data-only')
    return 2 if changed else 0


def digest(data):
    return hashlib.sha256(data).hexdigest().upper()


def inspect(pins):
    home = Path(os.environ['LOCALAPPDATA']) / 'SoloStone'
    cfg = json.loads((home / 'install.json').read_text(encoding='utf-8-sig'))
    version = cfg['clientVersion']
    require(cfg['releaseVersion'] == '0.7.0', 'legacy M26 host mismatch')
    state = classify(version)
    require(state in ('baseline', 'patch'), state)
    client = Path(cfg['clientPath'])
    require(Path(cfg['root']).resolve() == home.resolve() and client.is_absolute()
            and not str(client).startswith('\\\\'), 'unexpected registration')
    for marker in (home/'app/.solostone-app', client/'.solostone-client'):
        require(cfg['installId'] and marker.read_text(encoding='utf-8-sig').strip() == cfg['installId'],
                'installation identity mismatch')
    paths = {'Host': home/'app/SoloStone.exe', 'Fork': client/'BepInEx/plugins/SoloStone.Plugin.dll',
             'Framework': client/'BepInEx/core/BepInEx.dll', 'Client': client/'Hearthstone.exe',
             'Managed': client/'Hearthstone_Data/Managed/Assembly-CSharp.dll'}
    actual = {}
    for key, path in paths.items():
        require(path.stat().st_size > 0, 'empty ' + key)
        actual[key] = digest(path.read_bytes())
        if key not in ('Client', 'Managed') or state == 'baseline':
            require(actual[key] == pins[key], key + ' changed, review required')
    require(state == 'baseline' or actual['Managed'] != pins['Managed'], 'stale managed assembly')
    return version, actual


def probe(payload, work, patch):
    data = (payload/'Source.zip').read_bytes()
    require(digest(data) == ARCHIVE, 'unexpected M26 source archive')
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        z.extractall(work)
    src = work/'packaging'
    script = src/'build.py'
    pins = dict(re.findall(r"'(\w+)':'([A-F0-9]{64})'", script.read_text(encoding='utf-8-sig')))
    version, actual = inspect(pins)
    changes = []
    for file in sorted(src.iterdir()):
        if file.suffix not in ('.cs', '.py'):
            continue
        old = file.read_text(encoding='utf-8-sig')
        text = old.replace(BASE, version)
        if file == script:
            for key in ('Client', 'Managed'):
                text = text.replace(pins[key], actual[key])
        changes.extend(difflib.unified_diff(old.splitlines(True), text.splitlines(True),
                                            'a/packaging/'+file.name, 'b/packaging/'+file.name))
        file.write_text(text, encoding='utf-8-sig')
    target = work/'candidate'
    subprocess.run([sys.executable, '-I', script, '--source', work, '--output', target,
                    '--session', payload/'TavernSession.exe', '--check-only'], check=True)
    tests = target/'checks'
    subprocess.run([tests/'SlotTests.exe'], cwd=tests, check=True, timeout=90,
                   env=dict(os.environ, TAVERN_TEST_HOME=str(tests)))
    require(inspect(pins) == (version, actual), 'installation changed during probe')
    if patch and changes:
        with patch.open('x', encoding='utf-8', newline='') as output:
            output.writelines(changes)
    print(json.dumps(dict(version=version, pins=actual, compile_and_slots='passed',
                          gameplay='untested', promotion=False), indent=2))


def compile_adapter(archive, managed, core):
    """Read only pinned source and library references. No installed host required."""
    data = archive.read_bytes()
    require(digest(data) == ARCHIVE, 'unexpected M26 source archive')
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        source = z.read('packaging/generated/Lobby.cs')
        script = z.read('native/build.ps1').decode('utf-8-sig')
    names = re.findall("'([^']+)'", script.split('$refs = @(', 1)[1].split(') |', 1)[0])
    pins = {
        core/'BepInEx.dll': '8255B28902886085C578B9E427D3073C97002DB85176D2090CDEDA90EF14CE70',
        core/'0Harmony.dll': '1A21CC03424FC82C3DD1346905D16494536B9595AE4162228D99FB7C285C1031',
    }
    require('Assembly-CSharp' in names and all('solostone' not in name.lower() for name in names),
            'unexpected reference set')
    for path, expected in pins.items():
        require(digest(path.read_bytes()) == expected, 'changed library ' + path.name)
    refs = list(pins) + [managed/(name + '.dll') for name in names]
    require(all(p.is_file() for p in refs), 'incomplete reference set')
    csc = Path(os.environ['WINDIR'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/'Lobby.cs').write_bytes(source)
        subprocess.run([csc, '/nologo', '/platform:x64', '/target:library', '/langversion:5',
                        '/codepage:65001', '/define:TAVERN_LOCAL_PLAY', '/out:LocalLobby.dll',
                        *('/r:' + str(p.resolve()) for p in refs), 'Lobby.cs'], cwd=root, check=True)
    print('PASS: archived M26 adapter compiled against', len(refs), 'DLLs. Runtime untested.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--payload', type=Path, help='local M26 payload, disables network checks')
    parser.add_argument('--patch', type=Path, help='new local candidate diff, never applied')
    parser.add_argument('--session-log', type=Path, help='read only the runtime version pair')
    parser.add_argument('--adapter', nargs=3, type=Path, metavar=('SOURCE_ZIP','MANAGED','CORE'),
                        help='compile only, no host registration or network')
    args = parser.parse_args()
    if args.adapter:
        require(not (args.payload or args.patch or args.session_log), 'use --adapter alone')
        compile_adapter(*args.adapter)
        sys.exit(0)
    if args.session_log:
        with args.session_log.open(encoding='utf-8-sig', errors='replace') as stream:
            pair = log_versions(next((s for s in stream if 'BattleNet version:' in s), ''))
        print('Session product', pair[0], 'data code', pair[1])
        if not args.payload and not args.patch:
            sys.exit(0)
    if args.payload is None:
        require(not args.patch, 'patch requires local payload')
        sys.exit(watch())
    with tempfile.TemporaryDirectory() as tmp:
        probe(args.payload.resolve(), Path(tmp), args.patch)
