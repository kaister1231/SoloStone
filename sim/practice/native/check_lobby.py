"""Check the latest local preview request. No logs or identifiers are copied."""
import re
import sys
from pathlib import Path


def check(text):
    start = text.rfind("Offline lobby requested")
    if start < 0:
        raise ValueError("no lobby request")
    event = text[start:]
    loader = event.find("Lobby display loader completed")
    scene = event.find("Offline lobby scene loaded")
    if loader < 0 or scene < loader:
        raise ValueError("native loader has not completed")
    visible = re.findall(r"Renderers total/active/visible (\d+)/(\d+)/(\d+) waiting=finished",
                         event[scene:])
    if len(visible) < 2:
        raise ValueError("missing delayed render check")
    total, active, drawn = map(int, visible[-1])
    if not 0 < drawn <= active <= total:
        raise ValueError("invalid or empty render set")
    return drawn


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python check_lobby.py LogOutput.log")
    try:
        count = check(Path(sys.argv[1]).read_text(encoding="utf-8", errors="replace"))
    except ValueError as error:
        raise SystemExit(str(error))
    print(f"Native loader finished, {count} renderers visible to cameras. Check the screen separately.")
