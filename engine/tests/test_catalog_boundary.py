"""Exercise isolation with synthetic failures and the private historical fixture."""
from pathlib import Path
import os
import subprocess
import sys
from tempfile import TemporaryDirectory

KEY = "SOLOSTONE_TAVERN_TEST_CATALOG"


def probe(library, ready):
    from abi import Call, Library

    engine = Library(library)
    for call in (Call("board_step", (722, -1)), Call("lobby_step", (723, -4)),
                 Call("lobby_custom", (724, 0))):
        status, data = engine.run(call)
        if ready:
            if status <= 0 or not data:
                raise RuntimeError("Private QA catalog did not initialize")
        elif (status, data) != (-2, b""):
            raise RuntimeError("Unapproved input was accepted")
    if not ready and engine.run(Call("lobby_activation_cost", ("probe",)))[0] != -2:
        raise RuntimeError("Inactive catalog should reject queries")


def check(standard, private):
    approved = Path(os.environ[KEY])
    with TemporaryDirectory() as tmp:
        invalid = Path(tmp) / "cards.json"

        def run(lib, source, *, ready=False):
            env = os.environ.copy()
            env.pop(KEY, None)
            if source is not None:
                env[KEY] = str(source)
            subprocess.run([sys.executable, "-B", __file__, "--probe", lib, str(int(ready))],
                           check=True, cwd=tmp, env=env)

        run(standard, None)
        run(standard, approved)
        run(private, None)
        run(private, invalid)
        invalid.write_bytes(b"[]")
        run(private, invalid)
        invalid.write_bytes(b" " * approved.stat().st_size)
        run(private, invalid)
        run(private, invalid.name)
        run(private, approved, ready=True)
    print("Catalog isolation OK: 8 processes, including same-size invalid input")


if __name__ == "__main__":
    if sys.argv[1] == "--probe":
        probe(sys.argv[2], sys.argv[3] == "1")
    else:
        check(*(Path(v).resolve() for v in sys.argv[1:]))
