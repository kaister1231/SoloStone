"""Check the latest local preview request. No logs or identifiers are copied."""
import re
import sys
from pathlib import Path


def check(text,returned=False,reopened=False):
    start = text.rfind("Offline lobby requested")
    if returned or reopened:
        start=text.rfind("Leaving local match for Battlegrounds lobby")
        dest=text.find("Table closed destination=",start)
        if start < 0 or dest < 0 or not text.startswith("Table closed destination=BACON",dest):
            raise ValueError("missing direct return to Battlegrounds")
    if start < 0:
        raise ValueError("no lobby request")
    event = text[start:]
    loader = event.find("Lobby display loader completed")
    scene = event.find("Offline lobby scene loaded")
    if loader < 0 or scene < loader:
        raise ValueError("native loader has not completed")
    visible = re.findall(r"Renderers total/active/visible (\d+)/(\d+)/(\d+) waiting=finished",
                         event[scene:])
    if returned and not reopened and ("Native table staged" in event[scene:] or re.search(r"Session \d+ action=-(?:1|4) ",event[scene:])):
        raise ValueError("A new table opened after the last lobby return")
    if reopened:
        launch=event.find("Native table staged",scene)
        if launch < scene or event.find("Mulligan id=",launch)<launch:
            raise ValueError("second game did not reach a new draft")
    if len(visible) < 2:
        raise ValueError("missing delayed render check")
    total, active, drawn = map(int, visible[-1])
    if not 0 < drawn <= active <= total:
        raise ValueError("invalid or empty render set")
    return drawn


if __name__ == "__main__":
    if len(sys.argv) not in (2,3) or (len(sys.argv)==3 and sys.argv[2] not in ("--returned","--reopened")):
        raise SystemExit("usage: python check_lobby.py LogOutput.log [--returned|--reopened]")
    try:
        count = check(Path(sys.argv[1]).read_text(encoding="utf-8", errors="replace"),"--returned" in sys.argv,"--reopened" in sys.argv)
    except ValueError as error:
        raise SystemExit(str(error))
    print(f"Native loader finished, {count} renderers visible to cameras. Check the screen separately.")
