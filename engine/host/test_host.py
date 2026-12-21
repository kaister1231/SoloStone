"""Test a private executable in a clean directory with only a verified external catalog stream."""
from contextlib import contextmanager
from hashlib import sha256
import argparse
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Timer


def check(ok, label):
    if not ok:
        raise RuntimeError(label)


class Host:
    def __init__(self, process):
        self.process = process
        self.calls = 0

    def request(self, text):
        p = self.process
        p.stdin.write(text.encode("utf8") + b"\n")
        p.stdin.flush()
        status, count = map(int, p.stdout.readline(65).split())
        check(0 <= count <= 16 << 20, "invalid reply length")
        data = p.stdout.read(count)
        check(len(data) == count, "short host reply")
        self.calls += 1
        return status, data

    def run(self, call):
        status, data = self.request(" ".join(map(str, (call.cap,call.op,*call.args))))
        check(not data or len(data) == status <= call.cap, "capacity mismatch")
        return status, data


@contextmanager
def session(command, env, cwd, initial=b""):
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          cwd=cwd, env=env) as p:
        timer = Timer(90, p.kill)
        timer.start()
        try:
            p.stdin.write(initial)
            p.stdin.flush()
            check(p.stdout.readline(65) == b"TAVERN/1\n", "bad handshake")
            yield Host(p)
            p.stdin.write(b"quit\n")
            p.stdin.close()
            check(p.wait(timeout=8) == 0, "unclean close")
        finally:
            timer.cancel()
            if p.poll() is None:
                p.kill()


def smoke(binary, catalog, repo, *, season_preview=False, experimental_bots=False):
    sys.path.insert(0,str(repo / "native"))
    from check_playable import exercise
    from abi import Call
    import release_audit
    raw = binary.read_bytes()
    check(set(release_audit.inspect(binary.name,raw)) <= {"qa_provider"}, "audit failed")
    data = catalog.read_bytes()
    check(data not in raw, "embedded catalog")
    from check_catalog_origin import UPSTREAM
    upstream = sha256(data).hexdigest() == UPSTREAM
    check(upstream or release_audit.has_baseline(data), "test setup requires a reviewed input")
    size = struct.pack("<I",len(data))
    env = {k:v for k,v in os.environ.items() if k.upper() in
           ("SYSTEMROOT","WINDIR","SYSTEMDRIVE","COMSPEC","LANG","LC_ALL")}
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        exe = root / binary.name
        shutil.copyfile(binary,exe)
        shutil.copymode(binary,exe)
        env["PATH"] = str(root)
        env["TEMP"] = env["TMP"] = env["USERPROFILE"] = str(root)
        env["LOCALAPPDATA"] = env["APPDATA"] = str(root)
        stream = [exe,"--catalog-stream"]
        invalid = [
            ([exe],b""),
            ([exe,"--catalog",root/"missing.json"],b""),
            (stream,size + data[:12]),
            (stream,struct.pack("<I",len(data)+1)+data+b"!"),
            (stream,size + data[:-1] + bytes([data[-1]^1])),
        ]
        for cmd,payload in invalid:
            result = subprocess.run(cmd, input=payload, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE,cwd=root,env=env,timeout=12)
            check(result.returncode == 2 and not result.stdout and
                  str(root).encode() not in result.stderr, "bad input accepted or path leaked")
        with session(stream,env,root,size+data) as server:
            games = exercise(server)
            check(len(games)==2,"missing consecutive game")
            for bad in ("16777217 lobby_step 722 -4","123 no_method","0 lobby_pool x","0 lobby_activation_cost"):
                check(server.request(bad)==(-1,b""),"malformed command accepted")
            draft = server.run(Call("lobby_step",(722,-4)))
            check(draft[0]>0,"draft missing")
            check(server.run(Call("lobby_step",(722,0),cap=1))[0]<1,"short write accepted")
            check(server.run(Call("lobby_step",(722,-2))) == draft,"short write changed position")
            check(server.run(Call("lobby_pool"))[0]>0,"missing pool")
            check(server.run(Call("lobby_custom",(722,0)))[0]>0,"custom failed")
            check(server.run(Call("lobby_targets",(0,))) == (-1,b""),"draft action offered a target")
            check(server.run(Call("lobby_time_ns",(0,)))[0] >= 0,"clock failed")
            check(server.run(Call("lobby_activation_cost",("missing",)))[0] < 0,"invalid key")
            check(server.run(Call("board_step",(722,-1)))[0]>0,"table failed")
            # The larger pool draws the same gem + open shop fixture on a different seed.
            seed = 791 if season_preview else 780
            if season_preview:
                for key in ("BG37_052", "BG37_052_G", "BG37_512", "BG37_512_G"):
                    check(server.run(Call("lobby_activation_cost", (key,)))[0] == 0, "missing S15 activation")
            for action in (-1,30,10,46,0):
                check(server.run(Call("lobby_step",(seed,action)))[0]>0,"target fixture failed")
            expected = b"B|0|0\nS|0|1\nS|1|2\nS|2|3\n"
            check(server.run(Call("lobby_targets",(46,),len(expected))) ==
                  (len(expected),expected),"mixed targets lost")
            check(server.run(Call("lobby_targets",(46,),len(expected)-1)) ==
                  (-1,b""),"undersized target buffer accepted")
            # Seed 31 separates the stable policy from both the frozen and adaptive policies.
            openings = [(14, {0}), (31, {0, 4}), (32, {0, 4, 5})] if experimental_bots else [(31, {0})]
            for seed, stay in openings:
                for move in (-4, 30, 0, 0):
                    status, reply = server.run(Call("lobby_step", (seed, move)))
                    check(status > 0, f"bot opening failed for {seed}")
                tiers = {int(r[1]): int(r[3]) for r in
                         (line.split(b"|") for line in reply.splitlines()) if r[0] == b"R"}
                check(tiers == {seat: (1 if seat in stay else 2) for seat in range(8)},
                      f"unexpected second-turn levels for {seed} {tiers}")
            if season_preview:
                # The launcher's optional demo must work on both native entry paths.
                for start in (Call("lobby_step", (73001, -4)), Call("lobby_custom", (73001, 1))):
                    check(server.run(start)[0] > 0, "preview draft failed")
                    shop = server.run(Call("lobby_step", (73001, 30)))[1]
                    check(shop.startswith(b"M|1|3|") and b"\nS|2|BG37_238|" in shop
                          and b"\nA|10|buy|2|" in shop, "preview first shop changed")
                    bought = server.run(Call("lobby_step", (73001, 10)))[1]
                    check(bought.startswith(b"M|1|1|") and b"\nH|0|BG37_238|" in bought,
                          "preview purchase did not cost two gold")
            calls=server.calls
        check(list(root.iterdir())==[exe],"host wrote files")
        with session([exe,"--catalog",catalog],env,root) as server:
            check(server.run(Call("lobby_step",(722,-4)))==draft,"catalog mode mismatch")
        return dict(sha256=sha256(raw).hexdigest(),only_executable=True,no_installation_config=True,
                    inputs_rejected=len(invalid),stream_calls=calls,second_process=True,
                    games=[dict(seed=s,combats=n,frames=f,placement=r) for s,n,f,r in games],
                    external_catalog=True,profile="upstream" if upstream else "local",native_ui="not connected")


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary",type=Path,required=True)
    parser.add_argument("--catalog",type=Path,required=True)
    parser.add_argument("--repo",type=Path,default=Path(__file__).resolve().parents[2])
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--season-preview",action="store_true")
    mode.add_argument("--experimental-bots",action="store_true")
    args=parser.parse_args()
    print(json.dumps(smoke(args.binary.resolve(),args.catalog.resolve(),args.repo.resolve(),
                           season_preview=args.season_preview,experimental_bots=args.experimental_bots),indent=2))
