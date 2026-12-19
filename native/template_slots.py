"""Pure template check from scan_parity. Only examines supplied text."""
import re


def shape(text):
    # Keep @ delimiters, including bare substitutions and repeated slots.
    return ' '.join(re.findall(r'#|\{[0-5]\}|@[1-6](?!\d)|@|[0-9]+', text))
