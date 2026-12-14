# Real-tmux soft-wrap captures (t2526)

Goldens for `concern_parser.read_raw_concerns`, which reads minimonitor's
**raw** tick capture (`capture-pane -p -e`, not wrap-joined) and rebuilds
tmux soft wraps from the pane width (`rejoin_soft_wraps`).

- `fixtures/*.txt` — the printed text: `mixed` (blocking + informational +
  follow-up), `clean` (header-only round), `followup`, `stray` (a header
  followed by stray prose, the false-clean regression), and `wide`
  (double-width text, for the wide-character push).
- `<fixture>_<W>_<written|reflowed>.raw` — `capture-pane -p -e` of the pane
  at width `W` ∈ {80, 40, 32, 31, 30}. `written`: the pane was `W` wide when
  the text was printed. `reflowed`: printed at 80, then resized to `W`.
- `….joined` — `capture-pane -p -J` of the same pane: the reference shape the
  forgiving parser reads.

Measured with **tmux 3.8a**. What the captures confirm, and the rejoin relies
on: a soft-wrapped row fills exactly `W` cells; trailing spaces are trimmed
(no `-N`), so a wrap on a space leaves `W-1`; a double-width character that
does not fit moves to the next row, also leaving `W-1`; and a reflowed capture
is identical to one written at that width.

Regenerate (private `-L` socket, scratch `TMUX_TMPDIR`, never the user's
server):

```bash
bash tests/data/concern_wrap/generate.sh
```

Consumers: `RawTallyWrapDifferentialTests` and `ConcernRowRecordTests`
(`tests/test_concern_parser.py`, `tests/test_monitor_shadow_status.py`).
