"""Build an isolated Windows test payload. Does not touch the installed game."""
import argparse
import hashlib
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'compat'))
from check import ARCHIVE, digest, require


def build(payload, session, expected, target, release_commit=None):
    raw = (payload / 'Source.zip').read_bytes()
    require(digest(raw) == ARCHIVE, 'M26 source mismatch')
    require(hashlib.sha256(session.read_bytes()).hexdigest() == expected, 'session build mismatch')
    target.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp)
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            for name in ('build.py', 'Player.cs', 'Slot.cs', 'Portable.cs.in', 'SlotTests.cs'):
                (src / name).write_bytes(archive.read('packaging/' + name))
        if release_commit:
            # Use the same reviewed sources as the previous installer. Keep recovery
            # state shared, but never repair over the previous version's files.
            head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
            require(head == release_commit, 'reviewed release commit required')
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                for name in ('Setup.cs', 'Readme.md', 'Views.cs'):
                    original = archive.read('packaging/' + name).decode('utf-8-sig')
                    if name == 'Setup.cs':
                        require(original.count('Path.Combine(product, "M26")') == 1, 'unexpected install path')
                    original = original.replace('fd63b6c75b8441cc31894faeab9db8b47494424f', head)
                    (src / name).write_text(original.replace('M26', 'M26.2'), encoding='utf-8-sig')
        shutil.copyfile(Path(__file__).with_name('PlayerForm.cs'), src/'PlayerForm.cs')
        # Use the adapter's existing, one-shot lobby seed input. Pass no log path.
        player = src/'Player.cs'
        text = player.read_text(encoding='utf-8-sig')
        signature = 'void Play(string path,Action<string> progress)'
        marker = 'start.EnvironmentVariables["TAVERN_SESSION_ROOT"]=host.Root;'
        require(text.count(signature) == text.count(marker) == 1, 'unexpected launcher layout')
        text = text.replace(signature, signature[:-1] + ',uint? seed)')
        player.write_text(text.replace(marker, marker + '\n                if(seed.HasValue) '
            'start.EnvironmentVariables["SOLOSTONE_LOBBY_SEED"]=seed.Value.ToString(System.Globalization.CultureInfo.InvariantCulture);'),
            encoding='utf-8-sig')
        script = src/'build.py'
        text = script.read_text(encoding='utf-8-sig')
        old = 'C104472A09A7BFB5D5C75B9680B67E126B559029A516A0024D18A0929A0D9F1C'
        require(text.count(old) == 1, 'unexpected session pin')
        if release_commit:
            previous = 'fd63b6c75b8441cc31894faeab9db8b47494424f'
            require(text.count(previous) == text.count('TavernPractice-M26-Setup-x64.exe') == 1,
                    'unexpected release layout')
            text = text.replace(previous, release_commit).replace('TavernPractice-M26-Setup-x64.exe',
                                                                  'TavernPractice-M26.2-Setup-x64.exe')
        script.write_text(text.replace(old, expected.upper()), encoding='utf-8-sig')
        tests = src/'SlotTests.cs'
        text = tests.read_text(encoding='utf-8-sig')
        marker = '        Reject(delegate { Player.VerifyCatalog(Path.Combine(home, "cards.json"));'
        require(text.count(marker) == 1, 'unexpected test layout')
        cases = r'''        const string power = "D 12:30:05.123 GameState.DebugPrintPower() - ";
        const string mode = "D 12:30:05.123 GameState.DebugPrintGame() - GameType=";
        const string start = power + "CREATE_GAME\n" + power + "    GameEntity EntityID=1\n";
        const string tag = power + "        tag=GAME_SEED value=";
        const string bg = mode + "GT_BATTLEGROUNDS\n";
        var games = PlayerForm.ReadSeeds(new StringReader(
            start + tag + "11\n" + mode + "GT_RANKED\n" +
            start + tag + "12\n" + bg + "D 12:30:05.123 PowerTaskList.DebugPrintPower() - CREATE_GAME\n" +
            start + tag + "13\n" + start + bg + start + tag + "4294967296\n" + bg +
            start + tag + "14\n" + tag + "15\n" + bg + start + tag + "16\n" + bg +
            start + power + "Player EntityID=2\n" + tag + "17\n" + bg + start + tag + "18\n"));
        Check(games.Count==2 && games[0].Value==16 && games[1].Value==12 && games[0].ToString().StartsWith("12:30:05"),"Power log seed selection");
        Check(!PlayerForm.LastSeed().HasValue,"No saved local match yet");
        var seedRecord = Path.Combine(home, "TavernStandalone", "Seeds", "last.txt");
        Directory.CreateDirectory(Path.GetDirectoryName(seedRecord));
        foreach(string invalid in new[]{"","-1"," 1","1\n2","4294967296","12345678901"}){
            File.WriteAllText(seedRecord,invalid,System.Text.Encoding.ASCII);
            Check(!PlayerForm.LastSeed().HasValue,"Invalid seed record");
        }
        File.WriteAllText(seedRecord,"0",System.Text.Encoding.ASCII);
        Check(PlayerForm.LastSeed()==0,"Local seed zero");
        File.WriteAllText(seedRecord,"4294967295",System.Text.Encoding.ASCII);
        Check(PlayerForm.LastSeed()==uint.MaxValue,"Local seed upper bound");
        var local = Path.Combine(home,"cards.json");
        Check(PlayerForm.ResolveCatalog(" \"" + local + "\" ") == local,"Quoted paste");
        Check(PlayerForm.ResolveCatalog(home) == Path.Combine(home,"crates","taverngym","data","cards.json"),"Project drop");
        var direct=Path.Combine(home,"direct");
        Put(Path.Combine(direct,"cards.json"),"bad");
        Check(PlayerForm.ResolveCatalog(direct)==Path.Combine(direct,"cards.json"),"Data folder drop");
        Reject(delegate { Player.VerifyCatalog(PlayerForm.ResolveCatalog(direct)); },"Invalid dropped catalog");
'''
        tests.write_text(text.replace(marker, cases + marker), encoding='utf-8-sig')
        subprocess.run([sys.executable, '-I', script, '--source', ROOT, '--session', session,
                        '--output', target, *([] if release_commit else ['--check-only'])], check=True)
        checks = target/'checks'
        subprocess.run([checks/'SlotTests.exe'], cwd=checks, timeout=120, check=True,
                       env=dict(os.environ, TAVERN_TEST_HOME=str(checks)))
        if not release_commit:
            shutil.copyfile(payload/'Notices.txt', target/'payload/Notices.txt')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('payload', type=Path)
    parser.add_argument('session', type=Path)
    parser.add_argument('sha256', help='digest printed by engine/host/build_host.py')
    parser.add_argument('output', type=Path)
    parser.add_argument('--release-commit', help='full reviewed Git SHA for the M26.2 installer')
    args = parser.parse_args()
    build(args.payload.resolve(), args.session.resolve(), args.sha256, args.output.resolve(), args.release_commit)
