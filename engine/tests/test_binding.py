"""Test the Windows binding against the provider-free DLL, without a client."""
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parents[1]
HARNESS = r"""
class BindingCheck {
    static int Main(string[] args) {
        if(args[1]=="compile-only")return EngineBinding.MatchesRoot(args[0]) ? 13 : 0;
        if(!EngineBinding.MatchesRoot(args[0]) ||
           EngineBinding.MatchesRoot(Path.Combine(args[0],"other")))return 10;
        try {
            var dst=Marshal.AllocHGlobal(128);
            try {
                int n=EngineBinding.Api.lobby_step(1,-1,dst,(UIntPtr)128);
                return n==-2 && args[1]=="valid" ? 0 : 11;
            } finally { Marshal.FreeHGlobal(dst); }
        } catch(TypeInitializationException ex) {
            return args[1]=="wrong" && ex.InnerException is InvalidDataException ? 0 : 12;
        }
    }
}
"""


def test_binding(dll):
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    binder = (HERE.parent / "native/EngineBinding.cs.in").read_text(encoding="utf-8-sig")
    body = dll.read_bytes()
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve(strict=True) / "Example Root"
        folder = root / "binding"
        folder.mkdir(parents=True)
        digest = sha256(("test" + str(root).upper()).encode()).hexdigest().upper()
        src, exe = folder / "Check.cs", folder / "Check.exe"
        source = binder.replace("__ROOT_SALT__", "test").replace("__ROOT_HASH__", digest)
        source = source.replace("__HASH__", sha256(body).hexdigest().upper())
        src.write_text("using System;\nusing System.IO;\nusing System.Runtime.InteropServices;\n"
                       + source + HARNESS, encoding="utf-8-sig")
        subprocess.run([compiler, "/nologo", "/platform:x64", f"/out:{exe}", src], check=True, cwd=tmp)
        # Working directory has a different same-name file. It must be ignored.
        (Path(tmp) / "practice_board.dll").write_bytes(b"invalid")
        for part, mode in ((body, "valid"), (b"invalid", "wrong")):
            (folder / "practice_board.dll").write_bytes(part)
            subprocess.run([exe, root, mode], check=True, cwd=tmp)
        subprocess.run([compiler, "/nologo", "/platform:x64", "/define:TAVERN_COMPILE_CHECK",
                        f"/out:{exe}", src], check=True, cwd=tmp)
        subprocess.run([exe, root, "compile-only"], check=True, cwd=tmp)
    print("Binding OK: root isolation, sibling library, wrong-hash rejection, compile-only refusal")


if __name__ == "__main__":
    test_binding(Path(sys.argv[1]))
