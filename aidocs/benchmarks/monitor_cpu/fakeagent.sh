#!/usr/bin/env bash
# fakeagent.sh <quiet|changing> — stand-in agent pane for the monitor CPU
# benchmark (t2437). Prints 300 lines of ANSI-coloured output, so a capture is
# realistic in size, then:
#   quiet    — nothing more. A line is printed only when this process gets
#              SIGUSR1 (the harness uses that for the "one real change on a
#              quiet view" latency check).
#   changing — one line every 2 s.
# Every line printed after the preamble carries its emission time as
# "E=<epoch seconds>", which the probe reads back to compute update latency.
# Foreground until killed.
mode="${1:-changing}"
i=0
while (( i < 300 )); do
  printf '\e[38;5;%dm[%04d]\e[0m \e[1mtool\e[0m: reading src/module_%d.py … \e[32m✓\e[0m %s\n' \
    $(( 16 + i % 200 )) "$i" "$i" "lorem ipsum dolor sit amet consectetur adipiscing elit sed do"
  i=$(( i + 1 ))
done
emit() { printf '\e[36mstep %d\e[0m \e[2mthinking…\e[0m E=%s\n' "$i" "$EPOCHREALTIME"; i=$(( i + 1 )); }
trap emit USR1
if [[ "$mode" == quiet ]]; then
  while :; do sleep 3600 & wait $!; done
else
  while :; do emit; sleep 2 & wait $!; done
fi
