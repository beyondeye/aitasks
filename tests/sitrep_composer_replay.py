"""Regenerate ``TMUX_REPLAY_FIXTURES`` in ``sitrep_request_fixtures.py`` (t2405).

Replays the live 159-column sitrep composer (``opencode_novariant_sitrep_short``)
through a PRIVATE tmux server with other text typed into its composer row, and
captures what tmux lays out. The text is written at the composer's text column
with an absolute cursor move, so every cell position in the capture is tmux's
own: no width function of the framework is involved, which is the point -- the
fixtures test the box-edge clip against tmux, not against itself.

Self-check first: replaying the capture unmodified must give the same plain
text and the same gray hint-span positions (byte equality is not expected:
tmux re-emits colour state at line boundaries differently from the live pane's
history, which the reader never consumes).

    python3 tests/sitrep_composer_replay.py > /path/to/replay_fixtures.py

Run from the repository root. Each run starts its own tmux server on a socket
in a fresh temporary directory and kills only that server, so concurrent runs
never touch each other, and the live ``-L ait`` server is never touched. Not a
test module: neither runner collects it.
"""
from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sitrep_request_fixtures as f  # noqa: E402

BASE = f.FIXTURES['opencode_novariant_sitrep_short'][4]
LINES = BASE.split("\n")[:-1]
ROW = re.compile(r"\x1b\[38;2;238;238;238m>n\x1b\[38;2;255;255;255m( +)")
TEXT_IDX = [i for i, line in enumerate(LINES) if ROW.search(line)]
TEXT_COL = 6          # 1-based column of '>' in "  ┃  >n"
BOX_BG = "\x1b[48;2;30;30;30m"
TEXT_FG = "\x1b[38;2;238;238;238m"
SGR = re.compile(r"\x1b\[[0-9;]*m")

P = ">q c1 "
FILLER = "\uffa0"   # HALFWIDTH HANGUL FILLER: a letter tmux draws in no cell
TONE = "\U0001f44d\U0001f3fb"   # thumbs up + skin tone
# name: (typed, request, expected delivery)
CASES = {
    # The review's case: real cells 5+6+51+1+2 -> ends at column 65. A model
    # counting U+FE0E as 1 puts the space in the last padding cell and the wide
    # character across the edge.
    "vs15_space_wide": (P + "\u263a\ufe0e" * 51 + " \u6f22", P + "\u263a\ufe0e" * 51, "typed"),
    "vs15_suffix": (P + "\u263a\ufe0e" * 55 + "\u6f22", P + "\u263a\ufe0e" * 55, "typed"),
    "vs15_exact": (P + "\u263a\ufe0e" * 55, P + "\u263a\ufe0e" * 55, "submitted"),
    "combining_long": (P + "e\u0301" * 60, P + "e\u0301" * 60, "submitted"),
    "vs16_exact": (P + "\u263a\ufe0f" * 20, P + "\u263a\ufe0f" * 20, "submitted"),
    "vs16_suffix": (P + "\u263a\ufe0f" * 20 + " zz", P + "\u263a\ufe0f" * 20, "typed"),
    # A NEIGHBOUR-dependent width: a per-character model counts each
    # skin-toned emoji 4 cells (tmux: 2), so 5+6+2+4*25 = 113 puts the two
    # spaces in the padding (blank) and the wide character wholly past the
    # edge -- a clean-looking cut only the uncertainty rule refuses. Real end:
    # column 66. (Not a ZWJ sequence: a request may not carry U+200D at all.)
    "tone_space_wide": (P + "xx" + TONE * 25 + "  \u6f22", P + "xx" + TONE * 25, "typed"),
    "tone_suffix": (P + TONE * 10 + "\u6f22", P + TONE * 10, "typed"),
    # The third review's case: a model counting U+FFA0 as a cell (tmux: none)
    # puts 5+6+2*51 = 113, so the two spaces in the padding and the wide
    # character wholly past the edge. Real end: column 66.
    "hfiller_space_wide": (P + ("a" + FILLER) * 51 + "  \u6f22", P + ("a" + FILLER) * 51,
                           "typed"),
    "hfiller_exact": (P + ("a" + FILLER) * 51, P + ("a" + FILLER) * 51, "submitted"),
}


_SOCKET = ""          # this run's own socket path, set by main()


def tm(*args, check=True):
    return subprocess.run(["tmux", "-S", _SOCKET, *args], capture_output=True,
                          text=True, check=check).stdout


def replay(text, stream_path):
    lines = list(LINES)
    if text is not None:
        i = TEXT_IDX[0]
        # The original row (">n" and its blanks) first, then the text over it.
        lines[i] = lines[i] + f"\x1b[{TEXT_COL}G" + BOX_BG + TEXT_FG + text
    with open(stream_path, "w", encoding="utf-8") as fh:
        fh.write("\r\n".join(lines))
    tm("respawn-pane", "-k", "-t", "r", f"cat {shlex.quote(stream_path)}; sleep 3600")
    time.sleep(0.6)
    return tm("capture-pane", "-p", "-e", "-t", "r", "-S", f"-{len(LINES)}")


def gray_starts(text):
    out, col = [], 0
    for m in re.finditer(r"(\x1b\[[0-9;]*m)|([^\x1b]+)", text):
        if m.group(1):
            if "38;2;128;128;128" in m.group(1):
                out.append(col)
        else:
            col += len(m.group(2))
    return out


def main() -> int:
    global _SOCKET
    if len(TEXT_IDX) != 1:
        sys.exit("the base capture needs exactly one '>n' composer row")
    workdir = tempfile.mkdtemp(prefix="t2405_replay_")
    _SOCKET = os.path.join(workdir, "tmux.sock")
    stream_path = os.path.join(workdir, "stream.bin")
    try:
        tm("-f", "/dev/null", "new-session", "-d", "-s", "r", "-x", "159",
           "-y", str(len(LINES)), "sleep 3600")
        version = subprocess.run(["tmux", "-V"], capture_output=True,
                                 text=True).stdout.strip()
        same = replay(None, stream_path)
        if SGR.sub("", same) != SGR.sub("", BASE) or any(
                gray_starts(a) != gray_starts(b)
                for a, b in zip(same.split("\n"), BASE.split("\n"))):
            sys.exit("self-check FAILED: the unmodified replay differs from the capture")
        print(f"# {version}, private socket, 159x{len(LINES)}; self-check passed")
        print("TMUX_REPLAY_FIXTURES = {")
        for name, (typed, request, expect) in CASES.items():
            raw = replay(typed, stream_path)
            print(f"    {name!r}: ('opencode', 159, {expect!r}, {request!r}, {typed!r},")
            print(f"        {raw!r}),")
        print("}")
    finally:
        if os.path.exists(_SOCKET):
            tm("kill-server", check=False)
        shutil.rmtree(workdir, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
