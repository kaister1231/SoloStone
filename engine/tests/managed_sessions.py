"""Drive the real C# transport with the validated full-game portion of the private oracle."""
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from abi import RECORDS
from test_session_probe import compile_channel


class Sessions:
    def __init__(self):
        self.inputs = []

    def __call__(self, seed, calls, digests):
        head = calls[0]
        if (head.op not in ("lobby_step", "lobby_targets")
                or tuple(c.op for c in calls[1:]) != RECORDS or len(digests) != 4
                or any(type(arg) is not int for arg in head.args)
                or (head.op == "lobby_step" and head.args[0] != seed)):
            raise ValueError("Unexpected full-game batch")
        # Only numeric commands and the already pinned expected response hashes
        # reach the second process. Do not save a copy of the state or script.
        self.inputs.append(" ".join((head.op, str(seed), str(head.args[-1]), *digests)))

    def check(self, library, digest, games):
        with TemporaryDirectory(prefix="managed-sessions-") as tmp:
            work = Path(tmp).resolve()
            exe = work / "ChannelCheck.exe"
            compile_channel("ChannelCheck.cs", work, exe, digest)
            env = {k: v for k, v in os.environ.items()
                   if k.upper() in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "SOLOSTONE_TAVERN_TEST_CATALOG")}
            env["PATH"] = str(Path(env["SYSTEMROOT"]) / "System32")
            result = subprocess.run([exe, library], input=("\n".join(self.inputs) + "\n").encode("ascii"),
                                    cwd=work, env=env, timeout=120, stdout=subprocess.PIPE)
            result.check_returncode()
            complete, requests, replies, replays = map(int, result.stdout.split())
        if (complete != games or requests != len(self.inputs)
                or replies != 4 * requests or replays <= 0):
            raise ValueError("Incomplete managed run")
        return dict(games=complete, requests=requests, replies=replies, nonempty_replays=replays)
