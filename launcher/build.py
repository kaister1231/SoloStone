"""Build the Windows front end against an existing trusted local session script."""
from pathlib import Path
import argparse
import hashlib
import os
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--script", type=Path, required=True, help="Reviewed offline session script")
    parser.add_argument("--output", type=Path, required=True, help="Local output EXE")
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("The launcher needs Windows and the .NET Framework compiler")
    script = args.script.resolve(strict=True)
    output = args.output.resolve()
    if script.suffix.lower() != ".py" or not script.is_file() or output.suffix.lower() != ".exe":
        parser.error("Expected a Python session script and an EXE output")
    if script.drive != output.drive or script.drive.startswith("\\\\"):
        parser.error("Choose a session script and output on the same local drive")
    relative = os.path.relpath(script, output.parent)
    digest = hashlib.sha256(script.read_bytes()).hexdigest()
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    source = (HERE / "Launcher.cs").read_text(encoding="utf-8-sig")
    markers = {"__RUN_SCRIPT_SHA256__": digest, "__SCRIPT_RELATIVE_PATH__": relative}
    for key, value in markers.items():
        if source.count(key) != 1:
            raise ValueError("Expected one script marker for " + key)
        source = source.replace(key, value)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        prepared = Path(tmp) / "Launcher.cs"
        prepared.write_text(source, encoding="utf-8-sig")
        subprocess.run([str(compiler), "/nologo", "/target:winexe", "/platform:x64",
                        "/langversion:5", "/optimize+", "/reference:System.Windows.Forms.dll",
                        "/reference:System.Drawing.dll", "/out:" + str(output), str(prepared)],
                       check=True)


if __name__ == "__main__":
    main()
