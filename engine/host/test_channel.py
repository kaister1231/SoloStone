"""Use the project's native SessionChannel without a game, legacy plugin or installation."""
from pathlib import Path
import hashlib, json, os, shutil, subprocess, sys, tempfile
from test_host import check

HERE = Path(__file__).resolve().parent
PROBE = r'''
using System;
using System.IO;
using System.Runtime.InteropServices;
internal static class Probe {
    static string Move(int move) {
        long started,returned;
        int n;
        var text=SessionChannel.Step(780,move,0,0,out started,out returned,out n);
        if(n<=0 || text==null || returned<started)throw new InvalidDataException("Rejected step");
        return text;
    }
    static void Expect(bool ok){if(!ok)throw new InvalidDataException("Unexpected session data");}
    static int Main(string[] args) {
        try {
            using(var data=File.OpenRead(args[1])){
                EngineBinding.Start(args[0],data,checked((int)data.Length));
            }
            if(args.Length>2)throw new Exception("Tampered engine accepted");
            Move(-1);Move(30);Move(10);Move(46);
            var view=Move(0);
            var frames=SessionChannel.Replay();
            var history=SessionChannel.History();
            var closing=SessionChannel.EndSteps();
            Expect(!String.IsNullOrEmpty(frames) && !String.IsNullOrEmpty(history) && !String.IsNullOrEmpty(closing));
            Expect(!String.IsNullOrEmpty(SessionChannel.Pool()));
            Expect(SessionChannel.Targets(46)=="B|0|0\nS|0|1\nS|1|2\nS|2|3\n");
            Expect(EngineBinding.Api.lobby_activation_cost("unknown")<0);
            EngineBinding.Api.lobby_time_ns(0);
            Expect(Move(-2)==view);
            Expect(SessionChannel.History()==history && SessionChannel.EndSteps()==closing && SessionChannel.Replay()==frames);
            Expect(Move(-4).StartsWith("M|0|0|1|"));
            Expect(SessionChannel.Replay()==null && SessionChannel.EndSteps()==null && SessionChannel.History()==null);
            return 0;
        } catch (InvalidDataException ex) {
            if(args.Length==3 && ex.Message=="Session build mismatch")return 0;
            Console.Error.WriteLine(ex.Message);
            return 3;
        } finally {EngineBinding.Close();}
    }
}
'''


def run(binary,catalog,repo):
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        folder=root/"session"
        folder.mkdir()
        exe=folder/"TavernSession.exe"
        shutil.copyfile(binary,exe)
        digest=hashlib.sha256(exe.read_bytes()).hexdigest()
        text=PROBE+"\n"+(repo/"native/SessionChannel.cs.in").read_text("utf-8-sig")+"\n"
        text+=(HERE/"ProcessBinding.cs.in").read_text("utf8").replace("__HASH__",digest.upper())
        source=root/"Channel.cs"
        source.write_text(text,"utf-8-sig")
        probe=root/"Test.exe"
        csc=Path(os.environ["WINDIR"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"
        subprocess.run([csc,"/nologo","/platform:x64","/optimize+","/out:"+str(probe),source],
                       check=True,cwd=root)
        env={k:v for k,v in os.environ.items() if k.upper() in ("SYSTEMROOT","WINDIR","SYSTEMDRIVE")}
        env["PATH"]=str(folder)
        subprocess.run([probe,exe,catalog],cwd=root,check=True,timeout=30,env=env)
        check(list(folder.iterdir())==[exe],"unexpected session files")
        with exe.open("ab") as f:f.write(b"x")
        subprocess.run([probe,exe,catalog,"tampered"],cwd=root,check=True,timeout=10,env=env)
        print(json.dumps(dict(host=digest,session_channel=True,combat=True,
            mixed_targets=4,records=3,repeated_reads=True,next_lobby_clean=True,
            modified_host_rejected=True,native_ui="not connected"),indent=2))


if __name__=="__main__":
    run(*[Path(p).resolve() for p in sys.argv[1:]])
