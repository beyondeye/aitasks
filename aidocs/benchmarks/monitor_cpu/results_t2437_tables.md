# t2437 — generated tables

Output of `summarize.py --out <base>/out` for the run described in [results_t2437.md](results_t2437.md). All CPU figures are percent of one core. Arms named `smoke_*` are the harness validation runs (4 agents, 2 clients, one 30 s window).

Environment: `{"kernel": "7.2.15-2-omarchy", "python": "3.14.10", "tmux": "tmux 3.8", "cpus": 24, "head": "f4387a6f9e586230c407e0819284ea67a9f0b3fb", "started": "2026-12-07T15:43:44+0200"}`

### Controls, K=8 N=12 shared, quiet

| arm | total | clients_own | clients_child | control_clients | status_server | tmux | valid windows |
|---|---|---|---|---|---|---|---|
| ctl_q_plain_1 | 12.14 | 5.83 | 3.17 | 0.00 | 1.20 | 1.94 | 2 |
| ctl_q_plain_2 | 12.05 | 5.81 | 3.17 | 0.00 | 1.17 | 1.90 | 2 |
| ctl_q_plain_3 | 12.05 | 5.76 | 3.20 | 0.00 | 1.17 | 1.92 | 2 |
| ctl_q_probe0_1 | 12.04 | 5.78 | 3.17 | 0.00 | 1.18 | 1.92 | 2 |
| ctl_q_probe0_2 | 12.15 | 5.93 | 3.17 | 0.00 | 1.17 | 1.87 | 2 |
| ctl_q_probe0_3 | 12.06 | 5.80 | 3.19 | 0.00 | 1.16 | 1.92 | 2 |
| ctl_q_probe0_4 | 11.16 | 5.40 | 2.95 | 0.00 | 1.09 | 1.72 | 2 |
| ctl_q_probe0_5 | 11.16 | 5.39 | 2.93 | 0.00 | 1.08 | 1.76 | 2 |
| ctl_q_probe0_6 | 11.13 | 5.41 | 2.92 | 0.00 | 1.07 | 1.73 | 2 |
| ctl_q_probe1_1 | 11.30 | 5.47 | 2.98 | 0.00 | 1.10 | 1.74 | 2 |
| ctl_q_probe1_2 | 11.28 | 5.47 | 2.96 | 0.00 | 1.10 | 1.75 | 2 |
| ctl_q_probe1_3 | 11.29 | 5.48 | 2.94 | 0.00 | 1.07 | 1.79 | 2 |

| launch | arms | mean total | min | max | max − min | stdev |
|---|---|---|---|---|---|---|
| plain | 3 | 12.08 | 12.05 | 12.14 | 0.09 | 0.05 |
| probe0 | 6 | 11.62 | 11.13 | 12.15 | 1.02 | 0.51 |
| probe1 | 3 | 11.29 | 11.28 | 11.30 | 0.02 | 0.01 |

Same-round A/A spread (quiet) = **0.11**: the largest max − min among identical arms that ran side by side (0.11, 0.03, 0.09, 0.02 in the control rounds; 8 baseline pairs in the ablation rounds, largest 0.10). Across the two control rounds the counters-off arms span 1.02 (round means 12.09 and 11.15): ambient load moves every arm of a round together, so only same-round comparisons are used.

Wrapper cost (counters off − plain, same round) = 0.00; enabled counters cost (counters on − off, same round) = 0.14.

- clients_own: plain 5.80, probe0 5.62, probe1 5.48
- clients_child: plain 3.18, probe0 3.06, probe1 2.96
- control_clients: plain 0.00, probe0 0.00, probe1 0.00
- status_server: plain 1.18, probe0 1.13, probe1 1.09
- tmux: plain 1.92, probe0 1.82, probe1 1.76

### Controls, K=8 N=12 shared, changing

| arm | total | clients_own | clients_child | control_clients | status_server | tmux | valid windows |
|---|---|---|---|---|---|---|---|
| ctl_c_plain_1 | 8.58 | 3.07 | 3.15 | 0.00 | 0.71 | 1.65 | 2 |
| ctl_c_plain_2 | 8.52 | 3.07 | 3.12 | 0.00 | 0.72 | 1.61 | 2 |
| ctl_c_plain_3 | 8.54 | 3.08 | 3.12 | 0.00 | 0.71 | 1.63 | 2 |
| ctl_c_probe0_1 | 8.57 | 3.12 | 3.13 | 0.00 | 0.71 | 1.61 | 2 |
| ctl_c_probe0_2 | 8.62 | 3.15 | 3.12 | 0.00 | 0.72 | 1.63 | 2 |
| ctl_c_probe0_3 | 8.63 | 3.11 | 3.17 | 0.00 | 0.72 | 1.64 | 2 |
| ctl_c_probe0_4 | 8.55 | 3.10 | 3.12 | 0.00 | 0.70 | 1.64 | 2 |
| ctl_c_probe0_5 | 8.40 | 3.06 | 3.07 | 0.00 | 0.69 | 1.59 | 2 |
| ctl_c_probe0_6 | 8.48 | 3.07 | 3.08 | 0.00 | 0.72 | 1.61 | 2 |
| ctl_c_probe1_1 | 8.70 | 3.37 | 3.05 | 0.00 | 0.69 | 1.58 | 2 |
| ctl_c_probe1_2 | 8.86 | 3.42 | 3.10 | 0.00 | 0.71 | 1.63 | 2 |
| ctl_c_probe1_3 | 8.84 | 3.42 | 3.10 | 0.00 | 0.71 | 1.62 | 2 |

| launch | arms | mean total | min | max | max − min | stdev |
|---|---|---|---|---|---|---|
| plain | 3 | 8.55 | 8.52 | 8.58 | 0.06 | 0.03 |
| probe0 | 6 | 8.54 | 8.40 | 8.63 | 0.22 | 0.09 |
| probe1 | 3 | 8.80 | 8.70 | 8.86 | 0.17 | 0.09 |

Same-round A/A spread (changing) = **0.17**: the largest max − min among identical arms that ran side by side (0.06, 0.15, 0.06, 0.17 in the control rounds; 7 baseline pairs in the ablation rounds, largest 0.11). Across the two control rounds the counters-off arms span 0.22 (round means 8.61 and 8.48): ambient load moves every arm of a round together, so only same-round comparisons are used.

Wrapper cost (counters off − plain, same round) = 0.06; enabled counters cost (counters on − off, same round) = 0.32.

- clients_own: plain 3.08, probe0 3.10, probe1 3.40
- clients_child: plain 3.13, probe0 3.11, probe1 3.08
- control_clients: plain 0.00, probe0 0.00, probe1 0.00
- status_server: plain 0.71, probe0 0.71, probe1 0.70
- tmux: plain 1.63, probe0 1.62, probe1 1.61

### Ablations, K=8 N=12 shared, quiet (same-round A/A spread 0.11)

| switch | round | baselines | baseline max − min | ablated | saving | % of baseline | saving by bucket | activation | verdict |
|---|---|---|---|---|---|---|---|---|---|
| a1 | abl_q_r1g0 | discarded: RuntimeError: client preflight failed: [{'pid': 728333, 'ok' |  |  |  |  |  |  |  |
| a2 | abl_q_r1g0 | 10.23 / 10.15 | 0.08 | 9.95 | +0.24 | +2% | own +0.17, child +0.02, server +0.03, tmux +0.02 | ? | not worth it |
| a3f | abl_q_r1g0 | 10.23 / 10.15 | 0.08 | 9.49 | +0.70 | +7% | own +0.04, child +0.53, server +0.02, tmux +0.11 | ? | not worth it |
| a3k | abl_q_r1g0 | 10.23 / 10.15 | 0.08 | 9.45 | +0.73 | +7% | own +0.11, child +0.52, server +0.01, tmux +0.10 | ? | not worth it |
| a3w | abl_q_r1g0 | 10.23 / 10.15 | 0.08 | 9.38 | +0.81 | +8% | own +0.16, child +0.52, server +0.02, tmux +0.11 | ? | not worth it |
| a3 | abl_q_r1g1 | 10.85 / 10.75 | 0.10 | 6.04 | +4.76 | +44% | own +1.26, child +2.83, server -0.01, tmux +0.69 | ? | recommended |
| a3c | abl_q_r1g1 | 10.85 / 10.75 | 0.10 | 9.92 | +0.88 | +8% | own +0.22, child +0.53, server +0.00, tmux +0.14 | ? | not worth it |
| a3s | abl_q_r1g1 | 10.85 / 10.75 | 0.10 | 9.36 | +1.44 | +13% | own +0.63, child +0.57, server -0.00, tmux +0.24 | ? | recommended |
| a4 | abl_q_r1g1 | 10.85 / 10.75 | 0.10 | 10.76 | +0.04 | +0% | own +0.01, child +0.00, server +0.02, tmux +0.01 | 477 of 501 reseeds skipped | insufficient evidence (inside noise) |
| a5a | abl_q_r1g2 | 13.92 / 13.91 | 0.01 | 9.34 | +4.58 | +33% | own +4.39, child +0.00, server -0.03, tmux +0.22 | 463 of 520 ticks (463 eligible) | recommended |
| a5b | abl_q_r1g2 | 13.92 / 13.91 | 0.01 | 3.12 | +10.79 | +78% | own +6.11, child +3.43, server +0.05, tmux +1.20 | 506 of 572 ticks (506 eligible) | recommended |
| a8 | abl_q_r1g2 | discarded: RuntimeError: client preflight failed: [{'pid': 1287864, 'ok |  |  |  |  |  |  |  |
| a9 | abl_q_r1g2 | 13.92 / 13.91 | 0.01 | 8.30 | +5.61 | +40% | own +3.14, child +1.82, server +0.02, tmux +0.63 | always on | recommended |
| a3 | abl_q_r2g0 | 9.97 / 9.97 | 0.00 | 5.51 | +4.46 | +45% | own +1.15, child +2.63, server +0.02, tmux +0.66 | 511 of 519 ticks | recommended |
| a3c | abl_q_r2g0 | 9.97 / 9.97 | 0.00 | 9.10 | +0.87 | +9% | own +0.15, child +0.52, server +0.02, tmux +0.17 | 504 of 520 ticks | not worth it |
| a3k | abl_q_r2g0 | 9.97 / 9.97 | 0.00 | 9.25 | +0.72 | +7% | own +0.08, child +0.55, server +0.00, tmux +0.09 | 519 of 519 ticks | not worth it |
| a3s | abl_q_r2g0 | 9.97 / 9.97 | 0.00 | 8.64 | +1.33 | +13% | own +0.56, child +0.53, server +0.01, tmux +0.23 | 520 of 520 ticks | recommended |
| a3w | abl_q_r2g0 | 9.97 / 9.97 | 0.00 | 9.20 | +0.77 | +8% | own +0.12, child +0.51, server +0.02, tmux +0.12 | 512 of 520 ticks | not worth it |
| a4 | abl_q_r2g1 | 11.73 / 11.73 | 0.00 | 11.79 | -0.06 | -0% | own -0.05, child -0.02, server +0.02, tmux +0.00 | 476 of 500 reseeds skipped | insufficient evidence (inside noise) |
| a5a | abl_q_r2g1 | 11.73 / 11.73 | 0.00 | 7.89 | +3.84 | +33% | own +3.64, child +0.03, server +0.01, tmux +0.16 | 472 of 520 ticks (472 eligible) | recommended |
| a5b | abl_q_r2g1 | discarded: no valid window |  |  |  |  |  |  |  |
| a8 | abl_q_r2g1 | 11.73 / 11.73 | 0.00 | 11.65 | +0.08 | +1% | own +0.04, child -0.03, server +0.09, tmux -0.02 | always on | insufficient evidence (inside noise) |
| a1 | abl_q_r2g2 | 11.65 / 11.68 | 0.02 | 11.68 | -0.01 | -0% | own +0.00, child -0.01, server -0.00, tmux -0.00 | 520 of 520 ticks | insufficient evidence (inside noise) |
| a2 | abl_q_r2g2 | 11.65 / 11.68 | 0.02 | 11.52 | +0.15 | +1% | own +0.23, child -0.03, server -0.02, tmux -0.03 | 520 of 520 ticks | insufficient evidence (inside noise) |
| a3f | abl_q_r2g2 | 11.65 / 11.68 | 0.02 | 10.83 | +0.84 | +7% | own +0.20, child +0.60, server -0.03, tmux +0.07 | 520 of 520 ticks | not worth it |
| a9 | abl_q_r2g2 | 11.65 / 11.68 | 0.02 | 7.19 | +4.48 | +38% | own +2.62, child +1.52, server -0.08, tmux +0.41 | always on | recommended |
| a1 | abl_q_r3g0 | 11.01 / 11.04 | 0.03 | 11.10 | -0.07 | -1% | own -0.02, child -0.06, server -0.01, tmux +0.02 | 520 of 520 ticks | insufficient evidence (inside noise) |
| a10 | abl_q_r3g0 | 11.01 / 11.04 | 0.03 | 8.08 | +2.95 | +27% | own +2.78, child -0.00, server -0.00, tmux +0.18 | always on | recommended |
| a8 | abl_q_r3g0 | 11.01 / 11.04 | 0.03 | 10.96 | +0.07 | +1% | own -0.02, child +0.00, server +0.08, tmux +0.00 | always on | insufficient evidence (inside noise) |
| a10 | abl_q_r4g0 | 12.53 / 12.49 | 0.04 | 9.23 | +3.28 | +26% | own +3.09, child -0.02, server +0.01, tmux +0.20 | always on | recommended |
| a3 | abl_q_r4g0 | 12.53 / 12.49 | 0.04 | 6.81 | +5.70 | +46% | own +1.53, child +3.25, server +0.03, tmux +0.89 | 512 of 520 ticks | recommended |
| a8 | abl_q_r4g0 | 12.53 / 12.49 | 0.04 | 12.44 | +0.06 | +0% | own -0.03, child -0.03, server +0.09, tmux +0.02 | always on | insufficient evidence (inside noise) |

| switch | replicates | mean saving | mean % of baseline | combined verdict |
|---|---|---|---|---|
| a1 | 2 | -0.04 | -0% | insufficient evidence (inside noise) |
| a10 | 2 | +3.11 | +26% | recommended |
| a2 | 2 | +0.19 | +2% | insufficient evidence (inside noise) |
| a3 | 3 | +4.98 | +45% | recommended |
| a3c | 2 | +0.88 | +8% | not worth it |
| a3f | 2 | +0.77 | +7% | not worth it |
| a3k | 2 | +0.72 | +7% | not worth it |
| a3s | 2 | +1.39 | +13% | recommended |
| a3w | 2 | +0.79 | +8% | not worth it |
| a4 | 2 | -0.01 | -0% | insufficient evidence (inside noise) |
| a5a | 2 | +4.21 | +33% | recommended |
| a5b | 1 | +10.79 | +78% | recommended |
| a8 | 3 | +0.07 | +1% | insufficient evidence (inside noise) |
| a9 | 2 | +5.04 | +39% | recommended |

### Ablations at K=4 (growth check), N=12 shared, quiet (same-round A/A spread 0.13)

| switch | round | baselines | baseline max − min | ablated | saving | % of baseline | saving by bucket | activation | verdict |
|---|---|---|---|---|---|---|---|---|---|
| a10 | g4_q_r1 | 7.54 / 7.44 / 7.56 | 0.13 | 5.75 | +1.77 | +24% | own +1.62, child +0.01, server +0.01, tmux +0.13 | always on | recommended |
| a2 | g4_q_r1 | 7.54 / 7.44 / 7.56 | 0.13 | 7.38 | +0.13 | +2% | own +0.11, child +0.00, server +0.00, tmux +0.03 | 260 of 260 ticks | insufficient evidence (inside noise) |
| a3 | g4_q_r1 | 7.54 / 7.44 / 7.56 | 0.13 | 4.61 | +2.91 | +39% | own +0.78, child +1.68, server +0.01, tmux +0.44 | 256 of 260 ticks | recommended |
| a3s | g4_q_r1 | 7.54 / 7.44 / 7.56 | 0.13 | 6.61 | +0.90 | +12% | own +0.39, child +0.33, server +0.02, tmux +0.16 | 260 of 260 ticks | recommended |
| a5a | g4_q_r1 | 7.54 / 7.44 / 7.56 | 0.13 | 5.46 | +2.06 | +27% | own +1.93, child -0.00, server +0.02, tmux +0.11 | 235 of 260 ticks (235 eligible) | recommended |

| switch | replicates | mean saving | mean % of baseline | combined verdict |
|---|---|---|---|---|
| a10 | 1 | +1.77 | +24% | recommended |
| a2 | 1 | +0.13 | +2% | insufficient evidence (inside noise) |
| a3 | 1 | +2.91 | +39% | recommended |
| a3s | 1 | +0.90 | +12% | recommended |
| a5a | 1 | +2.06 | +27% | recommended |

### Ablations, K=8 N=12 shared, changing (same-round A/A spread 0.17)

| switch | round | baselines | baseline max − min | ablated | saving | % of baseline | saving by bucket | activation | verdict |
|---|---|---|---|---|---|---|---|---|---|
| a1 | abl_c_r1g0 | 7.19 / 7.21 | 0.02 | 7.18 | +0.02 | +0% | own -0.00, child +0.00, server +0.00, tmux +0.02 | 520 of 520 ticks | insufficient evidence (inside noise) |
| a2 | abl_c_r1g0 | 7.19 / 7.21 | 0.02 | 7.03 | +0.17 | +2% | own +0.14, child +0.01, server +0.02, tmux +0.00 | 520 of 520 ticks | insufficient evidence (inside noise) |
| a3f | abl_c_r1g0 | 7.19 / 7.21 | 0.02 | 6.56 | +0.63 | +9% | own +0.08, child +0.50, server -0.01, tmux +0.07 | 520 of 520 ticks | not worth it |
| a3k | abl_c_r1g0 | 7.19 / 7.21 | 0.02 | 6.50 | +0.70 | +10% | own +0.09, child +0.54, server -0.02, tmux +0.09 | 520 of 520 ticks | not worth it |
| a3w | abl_c_r1g0 | 7.19 / 7.21 | 0.02 | 6.44 | +0.76 | +11% | own +0.13, child +0.52, server +0.00, tmux +0.11 | 512 of 520 ticks | recommended |
| a3 | abl_c_r1g1 | 7.38 / 7.29 | 0.09 | 2.88 | +4.45 | +61% | own +1.10, child +2.69, server +0.00, tmux +0.67 | 512 of 520 ticks | recommended |
| a3c | abl_c_r1g1 | 7.38 / 7.29 | 0.09 | 6.50 | +0.84 | +11% | own +0.15, child +0.53, server +0.01, tmux +0.14 | 504 of 520 ticks | recommended |
| a3s | abl_c_r1g1 | 7.38 / 7.29 | 0.09 | 6.08 | +1.25 | +17% | own +0.51, child +0.55, server +0.00, tmux +0.19 | 516 of 520 ticks | recommended |
| a4 | abl_c_r1g1 | 7.38 / 7.29 | 0.09 | 7.36 | -0.03 | -0% | own -0.03, child +0.03, server -0.02, tmux -0.02 | 0 of 502 reseeds skipped | insufficient evidence (switch barely active) |
| a5a | abl_c_r1g2 | 7.91 / 7.93 | 0.02 | 7.91 | +0.01 | +0% | own -0.00, child -0.02, server +0.02, tmux +0.00 | 0 of 520 ticks (0 eligible) | insufficient evidence (switch barely active) |
| a5b | abl_c_r1g2 | 7.91 / 7.93 | 0.02 | 7.89 | +0.03 | +0% | own +0.01, child +0.00, server +0.01, tmux +0.01 | 0 of 520 ticks (0 eligible) | insufficient evidence (switch barely active) |
| a8 | abl_c_r1g2 | 7.91 / 7.93 | 0.02 | 7.85 | +0.07 | +1% | own -0.02, child -0.00, server +0.08, tmux +0.00 | always on | insufficient evidence (inside noise) |
| a9 | abl_c_r1g2 | 7.91 / 7.93 | 0.02 | 5.09 | +2.83 | +36% | own +0.98, child +1.45, server +0.01, tmux +0.39 | always on | recommended |
| a3 | abl_c_r2g0 | 7.16 / 7.06 | 0.11 | 2.80 | +4.31 | +61% | own +1.07, child +2.62, server -0.01, tmux +0.62 | 512 of 520 ticks | recommended |
| a3c | abl_c_r2g0 | 7.16 / 7.06 | 0.11 | 6.40 | +0.71 | +10% | own +0.12, child +0.50, server -0.01, tmux +0.10 | 504 of 520 ticks | recommended |
| a3k | abl_c_r2g0 | 7.16 / 7.06 | 0.11 | 6.46 | +0.65 | +9% | own +0.08, child +0.53, server +0.00, tmux +0.03 | 520 of 520 ticks | not worth it |
| a3s | abl_c_r2g0 | 7.16 / 7.06 | 0.11 | 5.94 | +1.17 | +16% | own +0.48, child +0.52, server -0.01, tmux +0.19 | 520 of 520 ticks | recommended |
| a3w | abl_c_r2g0 | 7.16 / 7.06 | 0.11 | 6.42 | +0.69 | +10% | own +0.12, child +0.51, server -0.02, tmux +0.09 | 512 of 520 ticks | not worth it |
| a4 | abl_c_r2g1 | 7.94 / 8.00 | 0.07 | 7.96 | +0.01 | +0% | own -0.02, child +0.00, server +0.02, tmux +0.00 | 0 of 503 reseeds skipped | insufficient evidence (switch barely active) |
| a5a | abl_c_r2g1 | 7.94 / 8.00 | 0.07 | 7.91 | +0.06 | +1% | own +0.04, child +0.00, server +0.01, tmux +0.00 | 0 of 520 ticks (0 eligible) | insufficient evidence (switch barely active) |
| a5b | abl_c_r2g1 | 7.94 / 8.00 | 0.07 | 7.95 | +0.02 | +0% | own +0.03, child +0.01, server -0.01, tmux -0.00 | 0 of 520 ticks (0 eligible) | insufficient evidence (switch barely active) |
| a8 | abl_c_r2g1 | 7.94 / 8.00 | 0.07 | 7.93 | +0.04 | +1% | own -0.00, child -0.01, server +0.07, tmux -0.01 | always on | insufficient evidence (inside noise) |
| a1 | abl_c_r2g2 | 9.07 / 9.01 | 0.06 | 8.87 | +0.17 | +2% | own +0.10, child +0.04, server +0.01, tmux +0.02 | 520 of 520 ticks | insufficient evidence (inside noise) |
| a2 | abl_c_r2g2 | 9.07 / 9.01 | 0.06 | 8.70 | +0.35 | +4% | own +0.30, child +0.03, server +0.00, tmux +0.02 | 520 of 520 ticks | not worth it |
| a3f | abl_c_r2g2 | 9.07 / 9.01 | 0.06 | 8.10 | +0.94 | +10% | own +0.18, child +0.64, server +0.00, tmux +0.12 | 520 of 520 ticks | recommended |
| a9 | abl_c_r2g2 | 9.07 / 9.01 | 0.06 | 5.74 | +3.30 | +37% | own +1.20, child +1.65, server -0.00, tmux +0.47 | always on | recommended |
| a10 | abl_c_r3g0 | 7.06 / 7.07 / 7.11 | 0.04 | 7.11 | -0.02 | -0% | own +0.01, child -0.02, server +0.01, tmux -0.03 | always on | insufficient evidence (inside noise) |

| switch | replicates | mean saving | mean % of baseline | combined verdict |
|---|---|---|---|---|
| a1 | 2 | +0.09 | +1% | insufficient evidence (inside noise) |
| a10 | 1 | -0.02 | -0% | insufficient evidence (inside noise) |
| a2 | 2 | +0.26 | +3% | insufficient evidence (inside noise) |
| a3 | 2 | +4.38 | +61% | recommended |
| a3c | 2 | +0.77 | +11% | recommended |
| a3f | 2 | +0.78 | +10% | insufficient evidence (replicates disagree) |
| a3k | 2 | +0.67 | +9% | not worth it |
| a3s | 2 | +1.21 | +17% | recommended |
| a3w | 2 | +0.72 | +10% | insufficient evidence (replicates disagree) |
| a4 | 2 | -0.01 | -0% | insufficient evidence (switch barely active) |
| a5a | 2 | +0.03 | +0% | insufficient evidence (switch barely active) |
| a5b | 2 | +0.03 | +0% | insufficient evidence (switch barely active) |
| a8 | 2 | +0.05 | +1% | insufficient evidence (inside noise) |
| a9 | 2 | +3.07 | +36% | recommended |

### Ablations at K=4 (growth check), N=12 shared, changing (same-round A/A spread 0.08)

| switch | round | baselines | baseline max − min | ablated | saving | % of baseline | saving by bucket | activation | verdict |
|---|---|---|---|---|---|---|---|---|---|
| a2 | g4_c_r1 | 5.58 / 5.56 / 5.65 | 0.08 | 5.51 | +0.08 | +1% | own +0.11, child +0.01, server -0.01, tmux -0.02 | 259 of 259 ticks | insufficient evidence (inside noise) |
| a3 | g4_c_r1 | 5.58 / 5.56 / 5.65 | 0.08 | 2.68 | +2.92 | +52% | own +0.75, child +1.74, server -0.01, tmux +0.43 | 256 of 260 ticks | recommended |
| a3s | g4_c_r1 | 5.58 / 5.56 / 5.65 | 0.08 | 4.74 | +0.86 | +15% | own +0.37, child +0.37, server -0.01, tmux +0.13 | 259 of 259 ticks | recommended |
| a9 | g4_c_r1 | 5.58 / 5.56 / 5.65 | 0.08 | 3.92 | +1.67 | +30% | own +0.60, child +0.88, server -0.01, tmux +0.21 | always on | recommended |

| switch | replicates | mean saving | mean % of baseline | combined verdict |
|---|---|---|---|---|
| a2 | 1 | +0.08 | +1% | insufficient evidence (inside noise) |
| a3 | 1 | +2.92 | +52% | recommended |
| a3s | 1 | +0.86 | +15% | recommended |
| a9 | 1 | +1.67 | +30% | recommended |

### Client scaling, N=12, plain launches, quiet

| arm | total | clients_own | clients_child | control_clients | status_server | tmux | valid windows |
|---|---|---|---|---|---|---|---|
| scale_q_inproc_k1_r1 | 2.40 | 1.21 | 0.28 | 0.00 | 0.00 | 0.91 | 2 |
| scale_q_inproc_k1_r2 | 2.87 | 1.47 | 0.32 | 0.00 | 0.00 | 1.07 | 2 |
| scale_q_inproc_k4_r1 | 9.25 | 4.67 | 1.10 | 0.00 | 0.00 | 3.48 | 2 |
| scale_q_inproc_k4_r2 | 11.39 | 5.90 | 1.31 | 0.00 | 0.00 | 4.19 | 2 |
| scale_q_inproc_k8_r1 | 18.37 | 9.46 | 2.19 | 0.00 | 0.00 | 6.71 | 2 |
| scale_q_inproc_k8_r2 | 22.25 | 11.70 | 2.60 | 0.00 | 0.00 | 7.95 | 2 |
| scale_q_k0_r1 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 2 |
| scale_q_k0_r2 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 2 |
| scale_q_shared_k1_r1 | 2.93 | 0.61 | 0.33 | 0.00 | 1.02 | 0.97 | 2 |
| scale_q_shared_k1_r2 | 3.52 | 0.76 | 0.41 | 0.00 | 1.21 | 1.15 | 2 |
| scale_q_shared_k4_r1 | 6.06 | 2.47 | 1.33 | 0.00 | 1.00 | 1.25 | 2 |
| scale_q_shared_k4_r2 | 7.31 | 3.00 | 1.62 | 0.00 | 1.20 | 1.49 | 2 |
| scale_q_shared_k8_r1 | 10.30 | 4.99 | 2.72 | 0.00 | 0.98 | 1.61 | 2 |
| scale_q_shared_k8_r2 | 12.38 | 5.96 | 3.27 | 0.00 | 1.20 | 1.96 | 2 |

| mode | bucket | K=0 | K=1 | K=4 | K=8 | per added client (K8−K1)/7 |
|---|---|---|---|---|---|---|
| shared | total | 0.00 | 3.23 | 6.68 | 11.34 | 1.158 |
| shared | clients_own | – | 0.68 | 2.74 | 5.47 | 0.684 |
| shared | clients_child | – | 0.37 | 1.48 | 2.99 | 0.374 |
| shared | control_clients | – | 0.00 | 0.00 | 0.00 | 0.000 |
| shared | status_server | – | 1.11 | 1.10 | 1.09 | -0.003 |
| shared | tmux | 0.00 | 1.06 | 1.37 | 1.78 | 0.103 |
| inproc | total | 0.00 | 2.63 | 10.32 | 20.31 | 2.525 |
| inproc | clients_own | – | 1.34 | 5.29 | 10.58 | 1.321 |
| inproc | clients_child | – | 0.30 | 1.20 | 2.39 | 0.299 |
| inproc | control_clients | – | 0.00 | 0.00 | 0.00 | 0.000 |
| inproc | status_server | – | 0.00 | 0.00 | 0.00 | 0.000 |
| inproc | tmux | 0.00 | 0.99 | 3.84 | 7.33 | 0.906 |

### Client scaling, N=12, plain launches, changing

| arm | total | clients_own | clients_child | control_clients | status_server | tmux | valid windows |
|---|---|---|---|---|---|---|---|
| scale_c_inproc_k1_r1 | 1.67 | 0.67 | 0.07 | 0.00 | 0.00 | 0.92 | 2 |
| scale_c_inproc_k1_r2 | 1.40 | 0.55 | 0.07 | 0.00 | 0.00 | 0.78 | 2 |
| scale_c_inproc_k4_r1 | 6.12 | 2.60 | 0.30 | 0.00 | 0.00 | 3.22 | 2 |
| scale_c_inproc_k4_r2 | 5.37 | 2.25 | 0.25 | 0.00 | 0.00 | 2.87 | 2 |
| scale_c_inproc_k8_r1 | 11.86 | 5.18 | 0.62 | 0.00 | 0.00 | 6.06 | 2 |
| scale_c_inproc_k8_r2 | 10.49 | 4.55 | 0.50 | 0.00 | 0.00 | 5.44 | 2 |
| scale_c_k0_r1 | 0.07 | 0.00 | 0.00 | 0.00 | 0.00 | 0.07 | 2 |
| scale_c_k0_r2 | 0.05 | 0.00 | 0.00 | 0.00 | 0.00 | 0.05 | 2 |
| scale_c_shared_k1_r1 | 2.40 | 0.37 | 0.38 | 0.00 | 0.71 | 0.94 | 2 |
| scale_c_shared_k1_r2 | 2.05 | 0.31 | 0.32 | 0.00 | 0.60 | 0.82 | 2 |
| scale_c_shared_k4_r1 | 4.81 | 1.44 | 1.52 | 0.00 | 0.67 | 1.17 | 2 |
| scale_c_shared_k4_r2 | 4.14 | 1.27 | 1.27 | 0.00 | 0.57 | 1.02 | 2 |
| scale_c_shared_k8_r1 | 8.09 | 2.89 | 2.98 | 0.00 | 0.67 | 1.54 | 2 |
| scale_c_shared_k8_r2 | 7.07 | 2.53 | 2.60 | 0.00 | 0.60 | 1.34 | 2 |

| mode | bucket | K=0 | K=1 | K=4 | K=8 | per added client (K8−K1)/7 |
|---|---|---|---|---|---|---|
| shared | total | 0.06 | 2.22 | 4.47 | 7.58 | 0.765 |
| shared | clients_own | – | 0.34 | 1.35 | 2.71 | 0.339 |
| shared | clients_child | – | 0.35 | 1.40 | 2.79 | 0.349 |
| shared | control_clients | – | 0.00 | 0.00 | 0.00 | 0.000 |
| shared | status_server | – | 0.65 | 0.62 | 0.64 | -0.002 |
| shared | tmux | 0.06 | 0.88 | 1.10 | 1.44 | 0.080 |
| inproc | total | 0.06 | 1.53 | 5.75 | 11.17 | 1.377 |
| inproc | clients_own | – | 0.61 | 2.42 | 4.86 | 0.608 |
| inproc | clients_child | – | 0.07 | 0.27 | 0.56 | 0.070 |
| inproc | control_clients | – | 0.00 | 0.00 | 0.00 | 0.000 |
| inproc | status_server | – | 0.00 | 0.00 | 0.00 | 0.000 |
| inproc | tmux | 0.06 | 0.85 | 3.05 | 5.75 | 0.700 |

### Agent scaling, shadow, frozen, checks

| arm | total | clients_own | clients_child | control_clients | status_server | tmux | valid windows |
|---|---|---|---|---|---|---|---|
| a5chk_a5a_poke | 4.36 | 0.97 | 1.32 | 0.00 | 0.97 | 1.10 | 2 |
| a5chk_a5a_swap | 6.31 | 2.52 | 1.51 | 0.00 | 0.99 | 1.29 | 2 |
| a5chk_a5b_poke | 2.10 | 0.27 | 0.05 | 0.00 | 0.98 | 0.80 | 1 |
| a5chk_base_poke | 5.94 | 2.49 | 1.32 | 0.00 | 0.96 | 1.17 | 2 |
| a5chk_base_swap | 6.40 | 2.59 | 1.49 | 0.00 | 1.03 | 1.28 | 2 |
| agents_n24_k4_r1 | 6.78 | 1.98 | 1.53 | 0.00 | 1.10 | 2.17 | 2 |
| agents_n24_k4_r2 | 7.20 | 2.14 | 1.60 | 0.00 | 1.21 | 2.25 | 2 |
| agents_n4_k4_r1 | 3.59 | 1.13 | 1.52 | 0.00 | 0.35 | 0.58 | 2 |
| agents_n4_k4_r2 | 3.80 | 1.18 | 1.61 | 0.00 | 0.37 | 0.63 | 2 |
| frozen_k4_r1 | 5.49 | 2.12 | 1.53 | 0.00 | 0.91 | 0.93 | 2 |
| frozen_k4_r2 | 5.81 | 2.24 | 1.63 | 0.00 | 0.98 | 0.96 | 2 |
| frozen_k8_r1 | 9.52 | 4.27 | 3.02 | 0.00 | 0.90 | 1.32 | 2 |
| frozen_k8_r2 | 10.13 | 4.52 | 3.21 | 0.00 | 0.96 | 1.43 | 2 |
| noshadow_k4_r1 | 4.94 | 1.60 | 1.52 | 0.00 | 0.67 | 1.16 | 2 |
| noshadow_k4_r2 | 5.32 | 1.72 | 1.62 | 0.00 | 0.72 | 1.27 | 2 |
| shadow_k4_r1 | 7.06 | 1.69 | 2.77 | 0.00 | 1.24 | 1.35 | 2 |
| shadow_k4_r2 | discarded |  |  |  |  |  |  |

### Counters: a5chk2_a5a_swap (K=4, N=12, quiet, a5a)

4 clients, 144 ticks in 432 client-seconds (one tick per 3.00 s).

| site | calls per tick | thread CPU ms per tick | % of a core per client |
|---|---|---|---|
| _refresh_data | 1.00 | 4.235 | 0.1412 |
| _update_own_window_info | 1.00 | 1.289 | 0.0430 |
| _check_auto_close | 1.00 | 0.685 | 0.0228 |
| _kick_shared_filter_read | 1.00 | 0.481 | 0.0160 |
| _dispatch_refresh_maintenance | 1.00 | 0.388 | 0.0129 |
| _rebuild_pane_list | 0.03 | 0.328 | 0.0109 |
| _plan_in_place_list_update | 1.00 | 0.153 | 0.0051 |
| _build_list_entries | 1.00 | 0.121 | 0.0040 |
| client._on_applied | 0.97 | 0.078 | 0.0026 |
| client._seed_cache | 0.97 | 0.071 | 0.0024 |
| _rebuild_session_bar | 1.00 | 0.068 | 0.0023 |
| _agent_card_text | 0.61 | 0.066 | 0.0022 |
| _maybe_build_own_agent_panel | 1.00 | 0.065 | 0.0022 |
| state.apply | 0.97 | 0.057 | 0.0019 |
| gate._entry_for | 1.06 | 0.055 | 0.0018 |
| _apply_list_updates | 0.97 | 0.048 | 0.0016 |
| _refresh_marks | 1.00 | 0.025 | 0.0008 |
| _publish_parked_agents | 1.00 | 0.025 | 0.0008 |
| _refresh_own_live_state | 1.00 | 0.023 | 0.0008 |
| client.capture_all_async | 1.00 | 0.017 | 0.0006 |
| _project_snapshots | 1.00 | 0.016 | 0.0005 |
| _compute_completed_panes | 1.00 | 0.015 | 0.0005 |
| task.get_task_info | 1.35 | 0.011 | 0.0004 |
| _find_own_agent_snapshot | 2.11 | 0.011 | 0.0004 |
| _kick_frozen_sitrep | 1.00 | 0.008 | 0.0003 |
| task._resolve | 0.06 | 0.004 | 0.0001 |

Forks per tick per client: `tmux list-panes` 3.00, `tmux show-options` 2.00

Counts per tick per client: a5a_reused_build_list_entries 0.944, a5a_reused_compute_completed_panes 0.944, a5a_reused_refresh_own_live_state 0.944, decode_cpu_s 0.000114, decoded_bytes 463, decoded_msgs 0.972, deltas 0.972, deltas_display_relevant 0.0278, deltas_idle_only 0.944, ticks 1, ticks_eligible 0.944, ticks_skipped_redraw 0.944, ticks_timer 1

Delta key-sets (whole run, all clients): `idle_seconds` 228, `idle_seconds,pane|discovery,removed` 4, `idle_seconds,is_idle` 4, `idle_seconds,pane|discovery` 4

Client mode at each tick (whole run): {'server': 260}

| server site | calls per commit | thread CPU ms per commit |
|---|---|---|
| worst_case_snapshot | 1.00 | 2.654 |
| _tick_locked | 1.00 | 14.658 |
| _build_frame | 1.00 | 0.195 |
| encoder.update | 1.00 | 0.374 |
| filter_message | 1.00 | 0.008 |
| _commit | 1.00 | 3.437 |

Server counts per commit: encode_delta_bytes 474.5, encode_delta_cpu_s 9.149e-05, encode_delta_n 1, encode_result_bytes 0, encode_result_cpu_s 0, encode_result_n 0, encode_snapshot_bytes 0, encode_snapshot_cpu_s 0, encode_snapshot_n 0, encode_welcome_bytes 0, encode_welcome_cpu_s 0, encode_welcome_n 0, enqueued_bytes 1898, enqueued_msgs 4, worst_case_snapshot_bytes 5.275e+05; subscribers 4, full-view 4

### Counters: a5chk2_base_swap (K=4, N=12, quiet)

4 clients, 144 ticks in 432 client-seconds (one tick per 3.00 s).

| site | calls per tick | thread CPU ms per tick | % of a core per client |
|---|---|---|---|
| _refresh_data | 1.00 | 11.391 | 0.3797 |
| _plan_in_place_list_update | 1.00 | 3.300 | 0.1100 |
| _build_list_entries | 1.00 | 2.095 | 0.0698 |
| _apply_list_updates | 0.97 | 1.573 | 0.0524 |
| _update_own_window_info | 1.00 | 1.321 | 0.0440 |
| _agent_card_text | 11.00 | 1.185 | 0.0395 |
| gate._entry_for | 19.01 | 0.904 | 0.0301 |
| _check_auto_close | 1.00 | 0.653 | 0.0218 |
| _kick_shared_filter_read | 1.00 | 0.485 | 0.0162 |
| _dispatch_refresh_maintenance | 1.00 | 0.435 | 0.0145 |
| _rebuild_pane_list | 0.03 | 0.402 | 0.0134 |
| _refresh_own_live_state | 1.00 | 0.305 | 0.0102 |
| task.get_task_info | 24.01 | 0.122 | 0.0041 |
| _compute_completed_panes | 1.00 | 0.085 | 0.0028 |
| client._on_applied | 0.97 | 0.078 | 0.0026 |
| client._seed_cache | 0.97 | 0.070 | 0.0023 |
| _maybe_build_own_agent_panel | 1.00 | 0.070 | 0.0023 |
| _rebuild_session_bar | 1.00 | 0.066 | 0.0022 |
| state.apply | 0.97 | 0.056 | 0.0019 |
| _publish_parked_agents | 1.00 | 0.031 | 0.0010 |
| _refresh_marks | 1.00 | 0.026 | 0.0009 |
| _find_own_agent_snapshot | 4.00 | 0.018 | 0.0006 |
| _project_snapshots | 1.00 | 0.017 | 0.0006 |
| client.capture_all_async | 1.00 | 0.017 | 0.0006 |
| _kick_frozen_sitrep | 1.00 | 0.007 | 0.0002 |
| task._resolve | 0.03 | 0.002 | 0.0001 |

Forks per tick per client: `tmux list-panes` 3.00, `tmux show-options` 2.00

Counts per tick per client: decode_cpu_s 0.000114, decoded_bytes 461, decoded_msgs 0.972, deltas 0.972, deltas_display_relevant 0.0278, deltas_idle_only 0.944, ticks 1, ticks_eligible 0.944, ticks_timer 1

Delta key-sets (whole run, all clients): `idle_seconds` 228, `idle_seconds,pane|discovery,removed` 4, `idle_seconds,is_idle` 4, `idle_seconds,pane|discovery` 4

Client mode at each tick (whole run): {'server': 260}

| server site | calls per commit | thread CPU ms per commit |
|---|---|---|
| worst_case_snapshot | 1.00 | 2.628 |
| _tick_locked | 1.00 | 14.499 |
| _build_frame | 1.00 | 0.186 |
| encoder.update | 1.00 | 0.362 |
| filter_message | 1.00 | 0.008 |
| _commit | 1.00 | 3.379 |

Server counts per commit: encode_delta_bytes 472.9, encode_delta_cpu_s 8.579e-05, encode_delta_n 1, encode_result_bytes 0, encode_result_cpu_s 0, encode_result_n 0, encode_snapshot_bytes 0, encode_snapshot_cpu_s 0, encode_snapshot_n 0, encode_welcome_bytes 0, encode_welcome_cpu_s 0, encode_welcome_n 0, enqueued_bytes 1892, enqueued_msgs 4, worst_case_snapshot_bytes 5.275e+05; subscribers 4, full-view 4

### Counters: a5chk_a5a_poke (K=4, N=12, quiet, a5a)

4 clients, 144 ticks in 432 client-seconds (one tick per 3.00 s).

| site | calls per tick | thread CPU ms per tick | % of a core per client |
|---|---|---|---|
| _refresh_data | 1.00 | 3.357 | 0.1119 |
| _update_own_window_info | 1.00 | 1.045 | 0.0348 |
| _check_auto_close | 1.00 | 0.526 | 0.0175 |
| _kick_shared_filter_read | 1.00 | 0.427 | 0.0142 |
| _dispatch_refresh_maintenance | 1.00 | 0.300 | 0.0100 |
| _plan_in_place_list_update | 1.00 | 0.254 | 0.0085 |
| _build_list_entries | 1.00 | 0.127 | 0.0042 |
| _apply_list_updates | 1.00 | 0.101 | 0.0034 |
| _agent_card_text | 0.84 | 0.068 | 0.0023 |
| client._on_applied | 0.98 | 0.066 | 0.0022 |
| _rebuild_session_bar | 1.00 | 0.064 | 0.0021 |
| client._seed_cache | 0.98 | 0.060 | 0.0020 |
| state.apply | 0.98 | 0.053 | 0.0018 |
| gate._entry_for | 1.45 | 0.052 | 0.0017 |
| _publish_parked_agents | 1.00 | 0.022 | 0.0007 |
| _refresh_marks | 1.00 | 0.020 | 0.0007 |
| _refresh_own_live_state | 1.00 | 0.019 | 0.0006 |
| client.capture_all_async | 1.00 | 0.014 | 0.0005 |
| _project_snapshots | 1.00 | 0.014 | 0.0005 |
| _maybe_build_own_agent_panel | 1.00 | 0.012 | 0.0004 |
| _compute_completed_panes | 1.00 | 0.012 | 0.0004 |
| task.get_task_info | 1.83 | 0.010 | 0.0003 |
| _find_own_agent_snapshot | 2.15 | 0.008 | 0.0003 |
| _kick_frozen_sitrep | 1.00 | 0.006 | 0.0002 |
| task._resolve | 0.06 | 0.003 | 0.0001 |

Forks per tick per client: `tmux list-panes` 3.00, `tmux show-options` 2.00

Counts per tick per client: a5a_reused_build_list_entries 0.924, a5a_reused_compute_completed_panes 0.924, a5a_reused_refresh_own_live_state 0.924, decode_cpu_s 9.72e-05, decoded_bytes 1.61e+03, decoded_msgs 0.979, deltas 0.979, deltas_display_relevant 0.0556, deltas_idle_only 0.924, ticks 1, ticks_eligible 0.924, ticks_skipped_redraw 0.924, ticks_timer 1

Delta key-sets (whole run, all clients): `idle_seconds` 229, `idle_seconds,is_idle` 8, `idle_seconds,pane|discovery,removed` 4, `content,idle_seconds,is_idle,last_change,pane` 4

Latency, emission → delta applied: mean 0.61 s, max 0.61 s; emission → end of the tick that shows it: mean 1.89 s, max 2.51 s.

Client mode at each tick (whole run): {'server': 260}

| server site | calls per commit | thread CPU ms per commit |
|---|---|---|
| worst_case_snapshot | 1.00 | 2.232 |
| _tick_locked | 1.00 | 11.590 |
| _build_frame | 1.00 | 0.150 |
| encoder.update | 1.00 | 0.290 |
| filter_message | 1.00 | 0.007 |
| _commit | 1.00 | 2.840 |

Server counts per commit: encode_delta_bytes 1621, encode_delta_cpu_s 7.187e-05, encode_delta_n 1, encode_result_bytes 0, encode_result_cpu_s 0, encode_result_n 0, encode_snapshot_bytes 0, encode_snapshot_cpu_s 0, encode_snapshot_n 0, encode_welcome_bytes 0, encode_welcome_cpu_s 0, encode_welcome_n 0, enqueued_bytes 6485, enqueued_msgs 4, worst_case_snapshot_bytes 5.274e+05; subscribers 4, full-view 4

### Counters: a5chk_a5a_swap (K=4, N=12, quiet, shadow, a5a)

4 clients, 144 ticks in 432 client-seconds (one tick per 3.00 s).

| site | calls per tick | thread CPU ms per tick | % of a core per client |
|---|---|---|---|
| _refresh_data | 1.00 | 9.318 | 0.3106 |
| _plan_in_place_list_update | 1.00 | 2.798 | 0.0933 |
| _build_list_entries | 1.00 | 1.739 | 0.0580 |
| _apply_list_updates | 0.97 | 1.348 | 0.0449 |
| _update_own_window_info | 1.00 | 1.020 | 0.0340 |
| _agent_card_text | 11.00 | 0.995 | 0.0332 |
| gate._entry_for | 19.04 | 0.739 | 0.0246 |
| _check_auto_close | 1.00 | 0.515 | 0.0172 |
| _kick_shared_filter_read | 1.00 | 0.414 | 0.0138 |
| _dispatch_refresh_maintenance | 1.00 | 0.353 | 0.0118 |
| _refresh_own_live_state | 1.00 | 0.258 | 0.0086 |
| _rebuild_pane_list | 0.03 | 0.223 | 0.0074 |
| task.get_task_info | 24.05 | 0.100 | 0.0033 |
| _compute_completed_panes | 1.00 | 0.072 | 0.0024 |
| client._on_applied | 0.97 | 0.068 | 0.0023 |
| _rebuild_session_bar | 1.00 | 0.066 | 0.0022 |
| client._seed_cache | 0.97 | 0.059 | 0.0020 |
| _maybe_build_own_agent_panel | 1.00 | 0.053 | 0.0018 |
| state.apply | 0.97 | 0.052 | 0.0017 |
| _publish_parked_agents | 1.00 | 0.021 | 0.0007 |
| _refresh_marks | 1.00 | 0.021 | 0.0007 |
| _find_own_agent_snapshot | 4.00 | 0.016 | 0.0005 |
| client.capture_all_async | 1.00 | 0.014 | 0.0005 |
| _project_snapshots | 1.00 | 0.014 | 0.0005 |
| _kick_frozen_sitrep | 1.00 | 0.007 | 0.0002 |
| task._resolve | 0.01 | 0.001 | 0.0000 |

Forks per tick per client: `tmux list-panes` 3.00, `tmux show-options` 2.02, `tmux set-option` 0.03, `aitask_shadow_capture.sh %17` 0.03, `tmux display-message` 0.02

Counts per tick per client: decode_cpu_s 0.000106, decoded_bytes 2.86e+03, decoded_msgs 0.972, deltas 0.972, deltas_display_relevant 0.972, ticks 1, ticks_timer 1

Delta key-sets (whole run, all clients): `idle_seconds|shadows` 224, `idle_seconds,is_idle|shadows` 12, `content,idle_seconds,last_change,pane|discovery,removed,shadows` 4, `content,idle_seconds,is_idle,last_change,pane|discovery,shadows` 4

Client mode at each tick (whole run): {'server': 260}

| server site | calls per commit | thread CPU ms per commit |
|---|---|---|
| worst_case_snapshot | 1.00 | 2.326 |
| _tick_locked | 1.00 | 11.808 |
| _build_frame | 1.00 | 0.153 |
| encoder.update | 1.00 | 0.303 |
| filter_message | 1.00 | 0.007 |
| _commit | 1.00 | 2.959 |

Server counts per commit: encode_delta_bytes 2874, encode_delta_cpu_s 7.953e-05, encode_delta_n 1, encode_result_bytes 0, encode_result_cpu_s 0, encode_result_n 0, encode_snapshot_bytes 0, encode_snapshot_cpu_s 0, encode_snapshot_n 0, encode_welcome_bytes 0, encode_welcome_cpu_s 0, encode_welcome_n 0, enqueued_bytes 1.15e+04, enqueued_msgs 4, worst_case_snapshot_bytes 5.625e+05; subscribers 4, full-view 4

### Counters: a5chk_base_poke (K=4, N=12, quiet)

4 clients, 144 ticks in 432 client-seconds (one tick per 3.00 s).

| site | calls per tick | thread CPU ms per tick | % of a core per client |
|---|---|---|---|
| _refresh_data | 1.00 | 9.237 | 0.3079 |
| _plan_in_place_list_update | 1.00 | 2.890 | 0.0963 |
| _build_list_entries | 1.00 | 1.792 | 0.0597 |
| _apply_list_updates | 1.00 | 1.387 | 0.0462 |
| _update_own_window_info | 1.00 | 1.039 | 0.0346 |
| _agent_card_text | 11.00 | 0.989 | 0.0330 |
| gate._entry_for | 19.00 | 0.746 | 0.0249 |
| _check_auto_close | 1.00 | 0.533 | 0.0178 |
| _kick_shared_filter_read | 1.00 | 0.416 | 0.0139 |
| _dispatch_refresh_maintenance | 1.00 | 0.363 | 0.0121 |
| _refresh_own_live_state | 1.00 | 0.205 | 0.0068 |
| task.get_task_info | 24.00 | 0.101 | 0.0034 |
| _compute_completed_panes | 1.00 | 0.070 | 0.0023 |
| client._on_applied | 0.97 | 0.067 | 0.0022 |
| _rebuild_session_bar | 1.00 | 0.066 | 0.0022 |
| client._seed_cache | 0.97 | 0.060 | 0.0020 |
| state.apply | 0.97 | 0.053 | 0.0018 |
| _publish_parked_agents | 1.00 | 0.021 | 0.0007 |
| _refresh_marks | 1.00 | 0.021 | 0.0007 |
| _find_own_agent_snapshot | 4.00 | 0.015 | 0.0005 |
| _project_snapshots | 1.00 | 0.015 | 0.0005 |
| client.capture_all_async | 1.00 | 0.014 | 0.0005 |
| _maybe_build_own_agent_panel | 1.00 | 0.013 | 0.0004 |
| _kick_frozen_sitrep | 1.00 | 0.006 | 0.0002 |

Forks per tick per client: `tmux list-panes` 3.00, `tmux show-options` 2.00

Counts per tick per client: decode_cpu_s 9.74e-05, decoded_bytes 1.61e+03, decoded_msgs 0.972, deltas 0.972, deltas_display_relevant 0.0556, deltas_idle_only 0.917, ticks 1, ticks_eligible 0.903, ticks_timer 1

Delta key-sets (whole run, all clients): `idle_seconds` 228, `idle_seconds,is_idle` 8, `idle_seconds,pane|discovery,removed` 4, `content,idle_seconds,is_idle,last_change,pane` 4

Latency, emission → delta applied: mean 0.72 s, max 0.72 s; emission → end of the tick that shows it: mean 1.87 s, max 2.47 s.

Client mode at each tick (whole run): {'server': 260}

| server site | calls per commit | thread CPU ms per commit |
|---|---|---|
| worst_case_snapshot | 1.00 | 2.130 |
| _tick_locked | 1.00 | 11.490 |
| _build_frame | 1.00 | 0.149 |
| encoder.update | 1.00 | 0.295 |
| filter_message | 1.00 | 0.007 |
| _commit | 1.00 | 2.746 |

Server counts per commit: encode_delta_bytes 1622, encode_delta_cpu_s 7.228e-05, encode_delta_n 1, encode_result_bytes 0, encode_result_cpu_s 0, encode_result_n 0, encode_snapshot_bytes 0, encode_snapshot_cpu_s 0, encode_snapshot_n 0, encode_welcome_bytes 0, encode_welcome_cpu_s 0, encode_welcome_n 0, enqueued_bytes 6486, enqueued_msgs 4, worst_case_snapshot_bytes 5.274e+05; subscribers 4, full-view 4

### Counters: a5chk_base_swap (K=4, N=12, quiet, shadow)

4 clients, 144 ticks in 432 client-seconds (one tick per 3.00 s).

| site | calls per tick | thread CPU ms per tick | % of a core per client |
|---|---|---|---|
| _refresh_data | 1.00 | 9.516 | 0.3172 |
| _plan_in_place_list_update | 1.00 | 2.854 | 0.0951 |
| _build_list_entries | 1.00 | 1.775 | 0.0592 |
| _apply_list_updates | 0.97 | 1.380 | 0.0460 |
| _update_own_window_info | 1.00 | 1.049 | 0.0350 |
| _agent_card_text | 11.00 | 1.014 | 0.0338 |
| gate._entry_for | 19.04 | 0.755 | 0.0252 |
| _check_auto_close | 1.00 | 0.533 | 0.0178 |
| _kick_shared_filter_read | 1.00 | 0.425 | 0.0142 |
| _dispatch_refresh_maintenance | 1.00 | 0.366 | 0.0122 |
| _refresh_own_live_state | 1.00 | 0.256 | 0.0085 |
| _rebuild_pane_list | 0.03 | 0.195 | 0.0065 |
| task.get_task_info | 24.05 | 0.102 | 0.0034 |
| _compute_completed_panes | 1.00 | 0.071 | 0.0024 |
| client._on_applied | 0.97 | 0.071 | 0.0024 |
| _maybe_build_own_agent_panel | 1.00 | 0.068 | 0.0023 |
| _rebuild_session_bar | 1.00 | 0.067 | 0.0022 |
| client._seed_cache | 0.97 | 0.062 | 0.0021 |
| state.apply | 0.97 | 0.055 | 0.0018 |
| _publish_parked_agents | 1.00 | 0.022 | 0.0007 |
| _refresh_marks | 1.00 | 0.021 | 0.0007 |
| _find_own_agent_snapshot | 4.00 | 0.016 | 0.0005 |
| _project_snapshots | 1.00 | 0.015 | 0.0005 |
| client.capture_all_async | 1.00 | 0.014 | 0.0005 |
| _kick_frozen_sitrep | 1.00 | 0.006 | 0.0002 |

Forks per tick per client: `tmux list-panes` 3.00, `tmux show-options` 2.02, `tmux set-option` 0.03, `aitask_shadow_capture.sh %17` 0.03, `tmux display-message` 0.02

Counts per tick per client: decode_cpu_s 0.000113, decoded_bytes 2.86e+03, decoded_msgs 0.972, deltas 0.972, deltas_display_relevant 0.972, ticks 1, ticks_timer 1

Delta key-sets (whole run, all clients): `idle_seconds|shadows` 224, `idle_seconds,is_idle|shadows` 12, `content,idle_seconds,last_change,pane|discovery,removed,shadows` 4, `content,idle_seconds,is_idle,last_change,pane|discovery,shadows` 4

Client mode at each tick (whole run): {'server': 260}

| server site | calls per commit | thread CPU ms per commit |
|---|---|---|
| worst_case_snapshot | 1.00 | 2.441 |
| _tick_locked | 1.00 | 12.264 |
| _build_frame | 1.00 | 0.164 |
| encoder.update | 1.00 | 0.328 |
| filter_message | 1.00 | 0.007 |
| _commit | 1.00 | 3.125 |

Server counts per commit: encode_delta_bytes 2875, encode_delta_cpu_s 8.641e-05, encode_delta_n 1, encode_result_bytes 0, encode_result_cpu_s 0, encode_result_n 0, encode_snapshot_bytes 0, encode_snapshot_cpu_s 0, encode_snapshot_n 0, encode_welcome_bytes 0, encode_welcome_cpu_s 0, encode_welcome_n 0, enqueued_bytes 1.15e+04, enqueued_msgs 4, worst_case_snapshot_bytes 5.625e+05; subscribers 4, full-view 4

### Counters: ctl_c_probe1_1 (K=8, N=12, changing)

8 clients, 288 ticks in 864 client-seconds (one tick per 3.00 s).

| site | calls per tick | thread CPU ms per tick | % of a core per client |
|---|---|---|---|
| _refresh_data | 1.00 | 5.971 | 0.1990 |
| _build_list_entries | 1.00 | 2.094 | 0.0698 |
| _update_own_window_info | 1.00 | 1.293 | 0.0431 |
| _agent_card_text | 11.00 | 1.146 | 0.0382 |
| gate._entry_for | 19.12 | 0.868 | 0.0289 |
| state.apply | 0.99 | 0.835 | 0.0278 |
| _check_auto_close | 1.00 | 0.638 | 0.0213 |
| _kick_shared_filter_read | 1.00 | 0.491 | 0.0163 |
| _dispatch_refresh_maintenance | 1.00 | 0.388 | 0.0129 |
| _refresh_own_live_state | 1.00 | 0.226 | 0.0075 |
| task.get_task_info | 24.00 | 0.121 | 0.0040 |
| _compute_completed_panes | 1.00 | 0.083 | 0.0028 |
| client._on_applied | 0.99 | 0.077 | 0.0026 |
| _plan_in_place_list_update | 1.00 | 0.066 | 0.0022 |
| client._seed_cache | 0.99 | 0.065 | 0.0022 |
| _rebuild_session_bar | 1.00 | 0.062 | 0.0021 |
| _publish_parked_agents | 1.00 | 0.024 | 0.0008 |
| _refresh_marks | 1.00 | 0.024 | 0.0008 |
| _find_own_agent_snapshot | 4.00 | 0.017 | 0.0006 |
| _project_snapshots | 1.00 | 0.017 | 0.0006 |
| client.capture_all_async | 1.00 | 0.015 | 0.0005 |
| _maybe_build_own_agent_panel | 1.00 | 0.015 | 0.0005 |
| _kick_frozen_sitrep | 1.00 | 0.007 | 0.0002 |
| _apply_list_updates | 1.00 | 0.002 | 0.0001 |
| task._resolve | 0.01 | 0.000 | 0.0000 |

Forks per tick per client: `tmux list-panes` 3.00, `tmux show-options` 2.00

Counts per tick per client: decode_cpu_s 0.0016, decoded_bytes 4.37e+05, decoded_msgs 0.986, deltas 0.986, deltas_display_relevant 0.986, ticks 1, ticks_timer 1

Delta key-sets (whole run, all clients): `content,last_change,pane` 486, `content,last_change,pane|discovery,removed` 8

Latency, emission → delta applied: mean 1.15 s, max 2.83 s; emission → end of the tick that shows it: mean 2.66 s, max 5.64 s.

Client mode at each tick (whole run): {'server': 520}

| server site | calls per commit | thread CPU ms per commit |
|---|---|---|
| worst_case_snapshot | 1.00 | 2.151 |
| _tick_locked | 1.00 | 7.092 |
| _build_frame | 1.00 | 0.178 |
| encoder.update | 1.00 | 0.250 |
| filter_message | 1.00 | 0.009 |
| _commit | 1.00 | 4.529 |

Server counts per commit: encode_delta_bytes 4.411e+05, encode_delta_cpu_s 0.001833, encode_delta_n 1, encode_result_bytes 0, encode_result_cpu_s 0, encode_result_n 0, encode_snapshot_bytes 0, encode_snapshot_cpu_s 0, encode_snapshot_n 0, encode_welcome_bytes 0, encode_welcome_cpu_s 0, encode_welcome_n 0, enqueued_bytes 3.529e+06, enqueued_msgs 8, worst_case_snapshot_bytes 4.462e+05; subscribers 8, full-view 8

### Counters: ctl_c_probe1_2 (K=8, N=12, changing)

8 clients, 288 ticks in 864 client-seconds (one tick per 3.00 s).

| site | calls per tick | thread CPU ms per tick | % of a core per client |
|---|---|---|---|
| _refresh_data | 1.00 | 6.112 | 0.2037 |
| _build_list_entries | 1.00 | 2.134 | 0.0711 |
| _update_own_window_info | 1.00 | 1.310 | 0.0437 |
| _agent_card_text | 11.00 | 1.163 | 0.0388 |
| gate._entry_for | 19.12 | 0.889 | 0.0296 |
| state.apply | 0.99 | 0.829 | 0.0276 |
| _check_auto_close | 1.00 | 0.671 | 0.0224 |
| _kick_shared_filter_read | 1.00 | 0.504 | 0.0168 |
| _dispatch_refresh_maintenance | 1.00 | 0.405 | 0.0135 |
| _refresh_own_live_state | 1.00 | 0.229 | 0.0076 |
| task.get_task_info | 24.00 | 0.122 | 0.0041 |
| _compute_completed_panes | 1.00 | 0.084 | 0.0028 |
| client._on_applied | 0.99 | 0.077 | 0.0026 |
| _plan_in_place_list_update | 1.00 | 0.066 | 0.0022 |
| client._seed_cache | 0.99 | 0.065 | 0.0022 |
| _rebuild_session_bar | 1.00 | 0.063 | 0.0021 |
| _publish_parked_agents | 1.00 | 0.025 | 0.0008 |
| _refresh_marks | 1.00 | 0.024 | 0.0008 |
| _project_snapshots | 1.00 | 0.017 | 0.0006 |
| _find_own_agent_snapshot | 4.00 | 0.017 | 0.0006 |
| client.capture_all_async | 1.00 | 0.016 | 0.0005 |
| _maybe_build_own_agent_panel | 1.00 | 0.015 | 0.0005 |
| _kick_frozen_sitrep | 1.00 | 0.007 | 0.0002 |
| _apply_list_updates | 1.00 | 0.002 | 0.0001 |

Forks per tick per client: `tmux list-panes` 3.00, `tmux show-options` 2.00

Counts per tick per client: decode_cpu_s 0.00156, decoded_bytes 4.37e+05, decoded_msgs 0.986, deltas 0.986, deltas_display_relevant 0.986, ticks 1, ticks_timer 1

Delta key-sets (whole run, all clients): `content,last_change,pane` 485, `content,last_change,pane|discovery,removed` 8

Latency, emission → delta applied: mean 1.13 s, max 2.86 s; emission → end of the tick that shows it: mean 2.60 s, max 5.76 s.

Client mode at each tick (whole run): {'server': 520}

| server site | calls per commit | thread CPU ms per commit |
|---|---|---|
| worst_case_snapshot | 1.00 | 2.286 |
| _tick_locked | 1.00 | 7.300 |
| _build_frame | 1.00 | 0.173 |
| encoder.update | 1.00 | 0.249 |
| filter_message | 1.00 | 0.008 |
| _commit | 1.00 | 4.748 |

Server counts per commit: encode_delta_bytes 4.41e+05, encode_delta_cpu_s 0.001922, encode_delta_n 1, encode_result_bytes 0, encode_result_cpu_s 0, encode_result_n 0, encode_snapshot_bytes 0, encode_snapshot_cpu_s 0, encode_snapshot_n 0, encode_welcome_bytes 0, encode_welcome_cpu_s 0, encode_welcome_n 0, enqueued_bytes 3.528e+06, enqueued_msgs 8, worst_case_snapshot_bytes 4.461e+05; subscribers 8, full-view 8

### Counters: ctl_c_probe1_3 (K=8, N=12, changing)

8 clients, 288 ticks in 864 client-seconds (one tick per 3.00 s).

| site | calls per tick | thread CPU ms per tick | % of a core per client |
|---|---|---|---|
| _refresh_data | 1.00 | 6.022 | 0.2007 |
| _build_list_entries | 1.00 | 2.095 | 0.0698 |
| _update_own_window_info | 1.00 | 1.300 | 0.0433 |
| _agent_card_text | 11.00 | 1.144 | 0.0381 |
| gate._entry_for | 19.12 | 0.870 | 0.0290 |
| state.apply | 0.98 | 0.835 | 0.0278 |
| _check_auto_close | 1.00 | 0.647 | 0.0216 |
| _kick_shared_filter_read | 1.00 | 0.476 | 0.0159 |
| _dispatch_refresh_maintenance | 1.00 | 0.394 | 0.0131 |
| _refresh_own_live_state | 1.00 | 0.225 | 0.0075 |
| task.get_task_info | 24.00 | 0.120 | 0.0040 |
| _compute_completed_panes | 1.00 | 0.083 | 0.0028 |
| client._on_applied | 0.98 | 0.078 | 0.0026 |
| client._seed_cache | 0.98 | 0.066 | 0.0022 |
| _plan_in_place_list_update | 1.00 | 0.065 | 0.0022 |
| _rebuild_session_bar | 1.00 | 0.061 | 0.0020 |
| _publish_parked_agents | 1.00 | 0.025 | 0.0008 |
| _refresh_marks | 1.00 | 0.024 | 0.0008 |
| _find_own_agent_snapshot | 4.00 | 0.017 | 0.0006 |
| _project_snapshots | 1.00 | 0.017 | 0.0006 |
| client.capture_all_async | 1.00 | 0.016 | 0.0005 |
| _maybe_build_own_agent_panel | 1.00 | 0.015 | 0.0005 |
| _kick_frozen_sitrep | 1.00 | 0.007 | 0.0002 |
| _apply_list_updates | 1.00 | 0.001 | 0.0000 |

Forks per tick per client: `tmux list-panes` 3.00, `tmux show-options` 2.00

Counts per tick per client: decode_cpu_s 0.00159, decoded_bytes 4.35e+05, decoded_msgs 0.983, deltas 0.983, deltas_display_relevant 0.983, ticks 1, ticks_timer 1

Delta key-sets (whole run, all clients): `content,last_change,pane` 484, `content,last_change,pane|discovery,removed` 8

Latency, emission → delta applied: mean 1.13 s, max 2.95 s; emission → end of the tick that shows it: mean 2.63 s, max 5.82 s.

Client mode at each tick (whole run): {'server': 520}

| server site | calls per commit | thread CPU ms per commit |
|---|---|---|
| worst_case_snapshot | 1.00 | 2.181 |
| _tick_locked | 1.00 | 7.098 |
| _build_frame | 1.00 | 0.180 |
| encoder.update | 1.00 | 0.256 |
| filter_message | 1.00 | 0.008 |
| _commit | 1.00 | 4.560 |

Server counts per commit: encode_delta_bytes 4.41e+05, encode_delta_cpu_s 0.001821, encode_delta_n 1, encode_result_bytes 0, encode_result_cpu_s 0, encode_result_n 0, encode_snapshot_bytes 0, encode_snapshot_cpu_s 0, encode_snapshot_n 0, encode_welcome_bytes 0, encode_welcome_cpu_s 0, encode_welcome_n 0, enqueued_bytes 3.528e+06, enqueued_msgs 8, worst_case_snapshot_bytes 4.461e+05; subscribers 8, full-view 8

### Counters: ctl_q_probe1_1 (K=8, N=12, quiet)

8 clients, 288 ticks in 864 client-seconds (one tick per 3.00 s).

| site | calls per tick | thread CPU ms per tick | % of a core per client |
|---|---|---|---|
| _refresh_data | 1.00 | 10.310 | 0.3436 |
| _plan_in_place_list_update | 1.00 | 3.266 | 0.1089 |
| _build_list_entries | 1.00 | 2.009 | 0.0670 |
| _apply_list_updates | 1.00 | 1.554 | 0.0518 |
| _update_own_window_info | 1.00 | 1.181 | 0.0394 |
| _agent_card_text | 11.00 | 1.105 | 0.0368 |
| gate._entry_for | 19.12 | 0.831 | 0.0277 |
| _check_auto_close | 1.00 | 0.587 | 0.0196 |
| _kick_shared_filter_read | 1.00 | 0.449 | 0.0150 |
| _dispatch_refresh_maintenance | 1.00 | 0.383 | 0.0128 |
| _refresh_own_live_state | 1.00 | 0.216 | 0.0072 |
| task.get_task_info | 24.00 | 0.112 | 0.0037 |
| _compute_completed_panes | 1.00 | 0.079 | 0.0026 |
| client._on_applied | 0.98 | 0.074 | 0.0025 |
| client._seed_cache | 0.98 | 0.066 | 0.0022 |
| _rebuild_session_bar | 1.00 | 0.061 | 0.0020 |
| state.apply | 0.98 | 0.054 | 0.0018 |
| _publish_parked_agents | 1.00 | 0.024 | 0.0008 |
| _refresh_marks | 1.00 | 0.024 | 0.0008 |
| _find_own_agent_snapshot | 4.00 | 0.017 | 0.0006 |
| client.capture_all_async | 1.00 | 0.015 | 0.0005 |
| _project_snapshots | 1.00 | 0.015 | 0.0005 |
| _maybe_build_own_agent_panel | 1.00 | 0.014 | 0.0005 |
| _kick_frozen_sitrep | 1.00 | 0.007 | 0.0002 |
| task._resolve | 0.01 | 0.000 | 0.0000 |

Forks per tick per client: `tmux list-panes` 3.00, `tmux show-options` 2.00

Counts per tick per client: decode_cpu_s 0.000106, decoded_bytes 404, decoded_msgs 0.979, deltas 0.979, deltas_display_relevant 0, deltas_idle_only 0.979, ticks 1, ticks_eligible 0.979, ticks_timer 1

Delta key-sets (whole run, all clients): `idle_seconds` 471, `idle_seconds,pane|discovery,removed` 8, `idle_seconds,is_idle` 8

Client mode at each tick (whole run): {'server': 520}

| server site | calls per commit | thread CPU ms per commit |
|---|---|---|
| worst_case_snapshot | 1.00 | 3.041 |
| _tick_locked | 1.00 | 13.618 |
| _build_frame | 1.00 | 0.171 |
| encoder.update | 1.00 | 0.332 |
| filter_message | 1.00 | 0.008 |
| _commit | 1.00 | 3.741 |

Server counts per commit: encode_delta_bytes 412.9, encode_delta_cpu_s 7.78e-05, encode_delta_n 1, encode_result_bytes 0, encode_result_cpu_s 0, encode_result_n 0, encode_snapshot_bytes 0, encode_snapshot_cpu_s 0, encode_snapshot_n 0, encode_welcome_bytes 0, encode_welcome_cpu_s 0, encode_welcome_n 0, enqueued_bytes 3304, enqueued_msgs 8, worst_case_snapshot_bytes 5.275e+05; subscribers 8, full-view 8

### Counters: ctl_q_probe1_2 (K=8, N=12, quiet)

8 clients, 288 ticks in 864 client-seconds (one tick per 3.00 s).

| site | calls per tick | thread CPU ms per tick | % of a core per client |
|---|---|---|---|
| _refresh_data | 1.00 | 10.319 | 0.3440 |
| _plan_in_place_list_update | 1.00 | 3.252 | 0.1084 |
| _build_list_entries | 1.00 | 2.012 | 0.0671 |
| _apply_list_updates | 1.00 | 1.545 | 0.0515 |
| _update_own_window_info | 1.00 | 1.198 | 0.0399 |
| _agent_card_text | 11.00 | 1.104 | 0.0368 |
| gate._entry_for | 19.12 | 0.835 | 0.0278 |
| _check_auto_close | 1.00 | 0.587 | 0.0196 |
| _kick_shared_filter_read | 1.00 | 0.448 | 0.0149 |
| _dispatch_refresh_maintenance | 1.00 | 0.387 | 0.0129 |
| _refresh_own_live_state | 1.00 | 0.218 | 0.0073 |
| task.get_task_info | 24.00 | 0.114 | 0.0038 |
| _compute_completed_panes | 1.00 | 0.080 | 0.0027 |
| client._on_applied | 0.98 | 0.075 | 0.0025 |
| client._seed_cache | 0.98 | 0.067 | 0.0022 |
| _rebuild_session_bar | 1.00 | 0.061 | 0.0020 |
| state.apply | 0.98 | 0.053 | 0.0018 |
| _publish_parked_agents | 1.00 | 0.025 | 0.0008 |
| _refresh_marks | 1.00 | 0.023 | 0.0008 |
| _find_own_agent_snapshot | 4.00 | 0.017 | 0.0006 |
| _project_snapshots | 1.00 | 0.016 | 0.0005 |
| client.capture_all_async | 1.00 | 0.015 | 0.0005 |
| _maybe_build_own_agent_panel | 1.00 | 0.013 | 0.0004 |
| _kick_frozen_sitrep | 1.00 | 0.007 | 0.0002 |
| task._resolve | 0.02 | 0.001 | 0.0000 |

Forks per tick per client: `tmux list-panes` 3.00, `tmux show-options` 2.00

Counts per tick per client: decode_cpu_s 0.000106, decoded_bytes 406, decoded_msgs 0.976, deltas 0.976, deltas_display_relevant 0, deltas_idle_only 0.976, ticks 1, ticks_eligible 0.972, ticks_timer 1

Delta key-sets (whole run, all clients): `idle_seconds` 470, `idle_seconds,pane|discovery,removed` 8, `idle_seconds,is_idle` 8

Client mode at each tick (whole run): {'server': 520}

| server site | calls per commit | thread CPU ms per commit |
|---|---|---|
| worst_case_snapshot | 1.00 | 3.055 |
| _tick_locked | 1.00 | 13.879 |
| _build_frame | 1.00 | 0.175 |
| encoder.update | 1.00 | 0.336 |
| filter_message | 1.00 | 0.008 |
| _commit | 1.00 | 3.764 |

Server counts per commit: encode_delta_bytes 415.9, encode_delta_cpu_s 7.732e-05, encode_delta_n 1, encode_result_bytes 0, encode_result_cpu_s 0, encode_result_n 0, encode_snapshot_bytes 0, encode_snapshot_cpu_s 0, encode_snapshot_n 0, encode_welcome_bytes 0, encode_welcome_cpu_s 0, encode_welcome_n 0, enqueued_bytes 3328, enqueued_msgs 8, worst_case_snapshot_bytes 5.275e+05; subscribers 8, full-view 8

### Counters: ctl_q_probe1_3 (K=8, N=12, quiet)

8 clients, 288 ticks in 864 client-seconds (one tick per 3.00 s).

| site | calls per tick | thread CPU ms per tick | % of a core per client |
|---|---|---|---|
| _refresh_data | 1.00 | 10.370 | 0.3456 |
| _plan_in_place_list_update | 1.00 | 3.282 | 0.1094 |
| _build_list_entries | 1.00 | 2.026 | 0.0675 |
| _apply_list_updates | 1.00 | 1.564 | 0.0521 |
| _update_own_window_info | 1.00 | 1.187 | 0.0396 |
| _agent_card_text | 11.00 | 1.116 | 0.0372 |
| gate._entry_for | 19.12 | 0.836 | 0.0279 |
| _check_auto_close | 1.00 | 0.585 | 0.0195 |
| _kick_shared_filter_read | 1.00 | 0.448 | 0.0149 |
| _dispatch_refresh_maintenance | 1.00 | 0.393 | 0.0131 |
| _refresh_own_live_state | 1.00 | 0.219 | 0.0073 |
| task.get_task_info | 24.00 | 0.115 | 0.0038 |
| _compute_completed_panes | 1.00 | 0.080 | 0.0027 |
| client._on_applied | 0.98 | 0.074 | 0.0025 |
| client._seed_cache | 0.98 | 0.066 | 0.0022 |
| _rebuild_session_bar | 1.00 | 0.062 | 0.0021 |
| state.apply | 0.98 | 0.053 | 0.0018 |
| _publish_parked_agents | 1.00 | 0.024 | 0.0008 |
| _refresh_marks | 1.00 | 0.023 | 0.0008 |
| _find_own_agent_snapshot | 4.00 | 0.017 | 0.0006 |
| _project_snapshots | 1.00 | 0.015 | 0.0005 |
| client.capture_all_async | 1.00 | 0.015 | 0.0005 |
| _maybe_build_own_agent_panel | 1.00 | 0.014 | 0.0005 |
| _kick_frozen_sitrep | 1.00 | 0.006 | 0.0002 |
| task._resolve | 0.02 | 0.001 | 0.0000 |

Forks per tick per client: `tmux list-panes` 3.00, `tmux show-options` 2.00

Counts per tick per client: decode_cpu_s 0.000104, decoded_bytes 407, decoded_msgs 0.979, deltas 0.979, deltas_display_relevant 0, deltas_idle_only 0.979, ticks 1, ticks_eligible 0.979, ticks_timer 1

Delta key-sets (whole run, all clients): `idle_seconds` 470, `idle_seconds,pane|discovery,removed` 8, `idle_seconds,is_idle` 8

Client mode at each tick (whole run): {'server': 520}

| server site | calls per commit | thread CPU ms per commit |
|---|---|---|
| worst_case_snapshot | 1.00 | 2.482 |
| _tick_locked | 1.00 | 13.105 |
| _build_frame | 1.00 | 0.167 |
| encoder.update | 1.00 | 0.316 |
| filter_message | 1.00 | 0.008 |
| _commit | 1.00 | 3.154 |

Server counts per commit: encode_delta_bytes 415.9, encode_delta_cpu_s 7.364e-05, encode_delta_n 1, encode_result_bytes 0, encode_result_cpu_s 0, encode_result_n 0, encode_snapshot_bytes 0, encode_snapshot_cpu_s 0, encode_snapshot_n 0, encode_welcome_bytes 0, encode_welcome_cpu_s 0, encode_welcome_n 0, enqueued_bytes 3327, enqueued_msgs 8, worst_case_snapshot_bytes 5.275e+05; subscribers 8, full-view 8

### Counters: noshadow_k4_r1 (K=4, N=12, changing)

4 clients, 144 ticks in 432 client-seconds (one tick per 3.00 s).

| site | calls per tick | thread CPU ms per tick | % of a core per client |
|---|---|---|---|
| _refresh_data | 1.00 | 5.840 | 0.1947 |
| _build_list_entries | 1.00 | 2.033 | 0.0678 |
| _update_own_window_info | 1.00 | 1.271 | 0.0424 |
| _agent_card_text | 11.00 | 1.115 | 0.0372 |
| gate._entry_for | 19.00 | 0.850 | 0.0283 |
| state.apply | 0.99 | 0.807 | 0.0269 |
| _check_auto_close | 1.00 | 0.624 | 0.0208 |
| _kick_shared_filter_read | 1.00 | 0.465 | 0.0155 |
| _dispatch_refresh_maintenance | 1.00 | 0.383 | 0.0128 |
| _refresh_own_live_state | 1.00 | 0.232 | 0.0077 |
| task.get_task_info | 24.00 | 0.118 | 0.0039 |
| _compute_completed_panes | 1.00 | 0.082 | 0.0027 |
| client._on_applied | 0.99 | 0.076 | 0.0025 |
| client._seed_cache | 0.99 | 0.065 | 0.0022 |
| _plan_in_place_list_update | 1.00 | 0.062 | 0.0021 |
| _rebuild_session_bar | 1.00 | 0.061 | 0.0020 |
| _publish_parked_agents | 1.00 | 0.024 | 0.0008 |
| _refresh_marks | 1.00 | 0.024 | 0.0008 |
| _project_snapshots | 1.00 | 0.017 | 0.0006 |
| client.capture_all_async | 1.00 | 0.015 | 0.0005 |
| _find_own_agent_snapshot | 4.00 | 0.014 | 0.0005 |
| _maybe_build_own_agent_panel | 1.00 | 0.014 | 0.0005 |
| _kick_frozen_sitrep | 1.00 | 0.007 | 0.0002 |
| _apply_list_updates | 1.00 | 0.001 | 0.0000 |
| task._resolve | 0.01 | 0.001 | 0.0000 |

Forks per tick per client: `tmux list-panes` 3.00, `tmux show-options` 2.00

Counts per tick per client: decode_cpu_s 0.00155, decoded_bytes 4.37e+05, decoded_msgs 0.986, deltas 0.986, deltas_display_relevant 0.986, ticks 1, ticks_timer 1

Delta key-sets (whole run, all clients): `content,last_change,pane` 242, `content,last_change,pane|discovery,removed` 4

Latency, emission → delta applied: mean 1.14 s, max 2.88 s; emission → end of the tick that shows it: mean 2.52 s, max 5.70 s.

Client mode at each tick (whole run): {'server': 260}

| server site | calls per commit | thread CPU ms per commit |
|---|---|---|
| worst_case_snapshot | 1.00 | 2.163 |
| _tick_locked | 1.00 | 7.030 |
| _build_frame | 1.00 | 0.175 |
| encoder.update | 1.00 | 0.243 |
| filter_message | 1.00 | 0.008 |
| _commit | 1.00 | 4.581 |

Server counts per commit: encode_delta_bytes 4.428e+05, encode_delta_cpu_s 0.001895, encode_delta_n 1, encode_result_bytes 0, encode_result_cpu_s 0, encode_result_n 0, encode_snapshot_bytes 0, encode_snapshot_cpu_s 0, encode_snapshot_n 0, encode_welcome_bytes 0, encode_welcome_cpu_s 0, encode_welcome_n 0, enqueued_bytes 1.771e+06, enqueued_msgs 4, worst_case_snapshot_bytes 4.48e+05; subscribers 4, full-view 4

### Counters: noshadow_k4_r2 (K=4, N=12, changing)

4 clients, 144 ticks in 432 client-seconds (one tick per 3.00 s).

| site | calls per tick | thread CPU ms per tick | % of a core per client |
|---|---|---|---|
| _refresh_data | 1.00 | 6.263 | 0.2088 |
| _build_list_entries | 1.00 | 2.210 | 0.0737 |
| _update_own_window_info | 1.00 | 1.344 | 0.0448 |
| _agent_card_text | 11.00 | 1.204 | 0.0401 |
| gate._entry_for | 19.00 | 0.930 | 0.0310 |
| state.apply | 0.98 | 0.847 | 0.0282 |
| _check_auto_close | 1.00 | 0.669 | 0.0223 |
| _kick_shared_filter_read | 1.00 | 0.484 | 0.0161 |
| _dispatch_refresh_maintenance | 1.00 | 0.412 | 0.0137 |
| _refresh_own_live_state | 1.00 | 0.249 | 0.0083 |
| task.get_task_info | 24.00 | 0.127 | 0.0042 |
| _compute_completed_panes | 1.00 | 0.088 | 0.0029 |
| client._on_applied | 0.98 | 0.078 | 0.0026 |
| client._seed_cache | 0.98 | 0.067 | 0.0022 |
| _plan_in_place_list_update | 1.00 | 0.066 | 0.0022 |
| _rebuild_session_bar | 1.00 | 0.065 | 0.0022 |
| _publish_parked_agents | 1.00 | 0.025 | 0.0008 |
| _refresh_marks | 1.00 | 0.024 | 0.0008 |
| _project_snapshots | 1.00 | 0.018 | 0.0006 |
| client.capture_all_async | 1.00 | 0.017 | 0.0006 |
| _find_own_agent_snapshot | 4.00 | 0.016 | 0.0005 |
| _maybe_build_own_agent_panel | 1.00 | 0.015 | 0.0005 |
| _kick_frozen_sitrep | 1.00 | 0.007 | 0.0002 |
| _apply_list_updates | 1.00 | 0.001 | 0.0000 |
| task._resolve | 0.01 | 0.001 | 0.0000 |

Forks per tick per client: `tmux list-panes` 3.00, `tmux show-options` 2.00

Counts per tick per client: decode_cpu_s 0.00158, decoded_bytes 4.34e+05, decoded_msgs 0.979, deltas 0.979, deltas_display_relevant 0.979, ticks 1, ticks_timer 1

Delta key-sets (whole run, all clients): `content,last_change,pane` 240, `content,last_change,pane|completed,discovery,removed` 4

Latency, emission → delta applied: mean 1.14 s, max 2.79 s; emission → end of the tick that shows it: mean 2.64 s, max 5.35 s.

Client mode at each tick (whole run): {'server': 260}

| server site | calls per commit | thread CPU ms per commit |
|---|---|---|
| worst_case_snapshot | 1.00 | 2.314 |
| _tick_locked | 1.00 | 7.541 |
| _build_frame | 1.00 | 0.184 |
| encoder.update | 1.00 | 0.267 |
| filter_message | 1.00 | 0.008 |
| _commit | 1.00 | 4.880 |

Server counts per commit: encode_delta_bytes 4.406e+05, encode_delta_cpu_s 0.002001, encode_delta_n 1, encode_result_bytes 0, encode_result_cpu_s 0, encode_result_n 0, encode_snapshot_bytes 0, encode_snapshot_cpu_s 0, encode_snapshot_n 0, encode_welcome_bytes 0, encode_welcome_cpu_s 0, encode_welcome_n 0, enqueued_bytes 1.762e+06, enqueued_msgs 4, worst_case_snapshot_bytes 4.457e+05; subscribers 4, full-view 4

### Counters: shadow_k4_r1 (K=4, N=12, changing, shadow)

4 clients, 144 ticks in 432 client-seconds (one tick per 3.00 s).

| site | calls per tick | thread CPU ms per tick | % of a core per client |
|---|---|---|---|
| _refresh_data | 1.00 | 5.910 | 0.1970 |
| _build_list_entries | 1.00 | 2.082 | 0.0694 |
| _update_own_window_info | 1.00 | 1.280 | 0.0427 |
| _agent_card_text | 11.00 | 1.149 | 0.0383 |
| gate._entry_for | 19.25 | 0.867 | 0.0289 |
| state.apply | 0.98 | 0.800 | 0.0267 |
| _check_auto_close | 1.00 | 0.633 | 0.0211 |
| _kick_shared_filter_read | 1.00 | 0.502 | 0.0167 |
| _dispatch_refresh_maintenance | 1.00 | 0.386 | 0.0129 |
| _refresh_own_live_state | 1.00 | 0.237 | 0.0079 |
| task.get_task_info | 24.25 | 0.122 | 0.0041 |
| _compute_completed_panes | 1.00 | 0.083 | 0.0028 |
| client._on_applied | 0.98 | 0.076 | 0.0025 |
| _plan_in_place_list_update | 1.00 | 0.065 | 0.0022 |
| client._seed_cache | 0.98 | 0.063 | 0.0021 |
| _rebuild_session_bar | 1.00 | 0.063 | 0.0021 |
| _publish_parked_agents | 1.00 | 0.024 | 0.0008 |
| _refresh_marks | 1.00 | 0.023 | 0.0008 |
| _project_snapshots | 1.00 | 0.017 | 0.0006 |
| client.capture_all_async | 1.00 | 0.015 | 0.0005 |
| _find_own_agent_snapshot | 4.00 | 0.015 | 0.0005 |
| _maybe_build_own_agent_panel | 1.00 | 0.014 | 0.0005 |
| _kick_frozen_sitrep | 1.00 | 0.007 | 0.0002 |
| _apply_list_updates | 1.00 | 0.001 | 0.0000 |
| task._resolve | 0.01 | 0.001 | 0.0000 |

Forks per tick per client: `tmux list-panes` 3.00, `tmux show-options` 2.12, `tmux set-option` 0.25, `aitask_shadow_capture.sh %17` 0.25, `tmux display-message` 0.12

Counts per tick per client: decode_cpu_s 0.00151, decoded_bytes 4.32e+05, decoded_msgs 0.979, deltas 0.979, deltas_display_relevant 0.979, ticks 1, ticks_timer 1

Delta key-sets (whole run, all clients): `content,last_change,pane|shadows` 240, `content,last_change,pane|discovery,removed,shadows` 4

Latency, emission → delta applied: mean 1.10 s, max 2.81 s; emission → end of the tick that shows it: mean 2.56 s, max 5.57 s.

Client mode at each tick (whole run): {'server': 260}

| server site | calls per commit | thread CPU ms per commit |
|---|---|---|
| worst_case_snapshot | 1.00 | 2.743 |
| _tick_locked | 1.00 | 16.147 |
| _build_frame | 1.00 | 0.193 |
| encoder.update | 1.00 | 0.287 |
| filter_message | 1.00 | 0.009 |
| _commit | 1.00 | 5.431 |

Server counts per commit: encode_delta_bytes 4.406e+05, encode_delta_cpu_s 0.002086, encode_delta_n 1, encode_result_bytes 0, encode_result_cpu_s 0, encode_result_n 0, encode_snapshot_bytes 0, encode_snapshot_cpu_s 0, encode_snapshot_n 0, encode_welcome_bytes 0, encode_welcome_cpu_s 0, encode_welcome_n 0, enqueued_bytes 1.762e+06, enqueued_msgs 4, worst_case_snapshot_bytes 4.822e+05; subscribers 4, full-view 4

### Counters: smoke_probe_inproc (K=2, N=4, changing)

2 clients, 8 ticks in 24 client-seconds (one tick per 3.00 s).

| site | calls per tick | thread CPU ms per tick | % of a core per client |
|---|---|---|---|
| _refresh_data | 1.00 | 4.041 | 0.1346 |
| client.capture_all_async | 1.00 | 0.849 | 0.0283 |
| _build_list_entries | 1.00 | 0.706 | 0.0235 |
| _agent_card_text | 3.00 | 0.409 | 0.0136 |
| gate._entry_for | 7.00 | 0.403 | 0.0134 |
| _update_own_window_info | 1.00 | 0.362 | 0.0121 |
| _refresh_own_live_state | 1.00 | 0.300 | 0.0100 |
| _kick_shared_filter_read | 1.00 | 0.191 | 0.0064 |
| _dispatch_refresh_maintenance | 1.00 | 0.151 | 0.0050 |
| _check_auto_close | 1.00 | 0.142 | 0.0047 |
| task.get_task_info | 8.00 | 0.064 | 0.0021 |
| _compute_completed_panes | 1.00 | 0.056 | 0.0019 |
| _rebuild_session_bar | 1.00 | 0.049 | 0.0016 |
| _plan_in_place_list_update | 1.00 | 0.044 | 0.0015 |
| _refresh_marks | 1.00 | 0.030 | 0.0010 |
| _publish_parked_agents | 1.00 | 0.025 | 0.0008 |
| _project_snapshots | 1.00 | 0.020 | 0.0007 |
| _maybe_build_own_agent_panel | 1.00 | 0.014 | 0.0005 |
| _find_own_agent_snapshot | 4.00 | 0.013 | 0.0004 |
| _kick_frozen_sitrep | 1.00 | 0.010 | 0.0003 |
| _apply_list_updates | 1.00 | 0.003 | 0.0001 |

Forks per tick per client: `tmux list-panes` 0.50, `tmux list-sessions` 0.25, `tmux show-environment` 0.25

Counts per tick per client: ticks 1, ticks_timer 1

Delta key-sets (whole run, all clients): 

Client mode at each tick (whole run): {'fallback': 66}

### Counters: smoke_probe_shared (K=2, N=4, changing)

2 clients, 8 ticks in 24 client-seconds (one tick per 3.00 s).

| site | calls per tick | thread CPU ms per tick | % of a core per client |
|---|---|---|---|
| _refresh_data | 1.00 | 4.333 | 0.1444 |
| _update_own_window_info | 1.00 | 1.170 | 0.0390 |
| _build_list_entries | 1.00 | 0.724 | 0.0241 |
| _check_auto_close | 1.00 | 0.666 | 0.0222 |
| _kick_shared_filter_read | 1.00 | 0.442 | 0.0147 |
| _agent_card_text | 3.00 | 0.429 | 0.0143 |
| gate._entry_for | 7.00 | 0.396 | 0.0132 |
| _dispatch_refresh_maintenance | 1.00 | 0.386 | 0.0129 |
| state.apply | 1.00 | 0.304 | 0.0101 |
| _refresh_own_live_state | 1.00 | 0.304 | 0.0101 |
| _rebuild_session_bar | 1.00 | 0.055 | 0.0018 |
| task.get_task_info | 8.00 | 0.055 | 0.0018 |
| client._on_applied | 1.00 | 0.050 | 0.0017 |
| _plan_in_place_list_update | 1.00 | 0.046 | 0.0015 |
| _compute_completed_panes | 1.00 | 0.045 | 0.0015 |
| client._seed_cache | 1.00 | 0.040 | 0.0013 |
| _publish_parked_agents | 1.00 | 0.024 | 0.0008 |
| _refresh_marks | 1.00 | 0.021 | 0.0007 |
| client.capture_all_async | 1.00 | 0.016 | 0.0005 |
| _find_own_agent_snapshot | 4.00 | 0.014 | 0.0005 |
| _maybe_build_own_agent_panel | 1.00 | 0.012 | 0.0004 |
| _project_snapshots | 1.00 | 0.011 | 0.0004 |
| _kick_frozen_sitrep | 1.00 | 0.007 | 0.0002 |
| _apply_list_updates | 1.00 | 0.003 | 0.0001 |

Forks per tick per client: `tmux list-panes` 3.00, `tmux show-options` 2.00

Counts per tick per client: decode_cpu_s 0.000578, decoded_bytes 1.57e+05, decoded_msgs 1, deltas 1, deltas_display_relevant 1, ticks 1, ticks_timer 1

Delta key-sets (whole run, all clients): `content,last_change,pane` 60, `content,last_change,pane|discovery,removed` 2

Latency, emission → delta applied: mean 1.11 s, max 2.15 s; emission → end of the tick that shows it: mean 2.88 s, max 4.53 s.

Client mode at each tick (whole run): {'server': 66}

| server site | calls per commit | thread CPU ms per commit |
|---|---|---|
| worst_case_snapshot | 1.00 | 0.888 |
| _tick_locked | 1.00 | 3.795 |
| _build_frame | 1.00 | 0.120 |
| encoder.update | 1.00 | 0.137 |
| filter_message | 1.00 | 0.005 |
| _commit | 1.00 | 2.038 |

Server counts per commit: encode_delta_bytes 1.564e+05, encode_delta_cpu_s 0.0008064, encode_delta_n 1, encode_result_bytes 0, encode_result_cpu_s 0, encode_result_n 0, encode_snapshot_bytes 0, encode_snapshot_cpu_s 0, encode_snapshot_n 0, encode_welcome_bytes 0, encode_welcome_cpu_s 0, encode_welcome_n 0, enqueued_bytes 3.128e+05, enqueued_msgs 2, worst_case_snapshot_bytes 1.588e+05; subscribers 2, full-view 2

### Counters: smoke_quiet_shared (K=2, N=4, quiet)

2 clients, 8 ticks in 24 client-seconds (one tick per 3.00 s).

| site | calls per tick | thread CPU ms per tick | % of a core per client |
|---|---|---|---|
| _refresh_data | 1.00 | 5.087 | 0.1696 |
| _plan_in_place_list_update | 1.00 | 1.025 | 0.0342 |
| _update_own_window_info | 1.00 | 0.981 | 0.0327 |
| _build_list_entries | 1.00 | 0.617 | 0.0206 |
| _check_auto_close | 1.00 | 0.537 | 0.0179 |
| _apply_list_updates | 1.00 | 0.455 | 0.0152 |
| _kick_shared_filter_read | 1.00 | 0.391 | 0.0130 |
| _agent_card_text | 3.00 | 0.367 | 0.0122 |
| gate._entry_for | 7.00 | 0.342 | 0.0114 |
| _dispatch_refresh_maintenance | 1.00 | 0.310 | 0.0103 |
| _refresh_own_live_state | 1.00 | 0.255 | 0.0085 |
| state.apply | 1.00 | 0.071 | 0.0024 |
| _rebuild_session_bar | 1.00 | 0.049 | 0.0016 |
| task.get_task_info | 8.00 | 0.045 | 0.0015 |
| client._on_applied | 1.00 | 0.041 | 0.0014 |
| _compute_completed_panes | 1.00 | 0.036 | 0.0012 |
| client._seed_cache | 1.00 | 0.036 | 0.0012 |
| _publish_parked_agents | 1.00 | 0.021 | 0.0007 |
| _refresh_marks | 1.00 | 0.021 | 0.0007 |
| _find_own_agent_snapshot | 4.00 | 0.013 | 0.0004 |
| client.capture_all_async | 1.00 | 0.013 | 0.0004 |
| _maybe_build_own_agent_panel | 1.00 | 0.012 | 0.0004 |
| _project_snapshots | 1.00 | 0.010 | 0.0003 |
| _kick_frozen_sitrep | 1.00 | 0.005 | 0.0002 |

Forks per tick per client: `tmux list-panes` 3.00, `tmux show-options` 2.00

Counts per tick per client: decode_cpu_s 9.75e-05, decoded_bytes 1.1e+04, decoded_msgs 1, deltas 1, deltas_display_relevant 0.5, deltas_idle_only 0.5, ticks 1, ticks_eligible 0.5, ticks_timer 1

Delta key-sets (whole run, all clients): `idle_seconds` 54, `idle_seconds,is_idle` 4, `idle_seconds|discovery,removed` 2, `content,idle_seconds,is_idle,last_change,pane` 2

Latency, emission → delta applied: mean 2.38 s, max 2.38 s; emission → end of the tick that shows it: mean 3.29 s, max 3.59 s.

Client mode at each tick (whole run): {'server': 66}

| server site | calls per commit | thread CPU ms per commit |
|---|---|---|
| worst_case_snapshot | 1.00 | 1.035 |
| _tick_locked | 1.00 | 9.483 |
| _build_frame | 1.00 | 0.095 |
| encoder.update | 1.00 | 0.150 |
| filter_message | 1.00 | 0.005 |
| _commit | 1.00 | 1.430 |

Server counts per commit: encode_delta_bytes 1.103e+04, encode_delta_cpu_s 8.028e-05, encode_delta_n 1, encode_result_bytes 0, encode_result_cpu_s 0, encode_result_n 0, encode_snapshot_bytes 0, encode_snapshot_cpu_s 0, encode_snapshot_n 0, encode_welcome_bytes 0, encode_welcome_cpu_s 0, encode_welcome_n 0, enqueued_bytes 2.207e+04, enqueued_msgs 2, worst_case_snapshot_bytes 1.765e+05; subscribers 2, full-view 2

### Startup window (launch → ready), control arms: CPU seconds, all clients

| arm | clients | seconds | own CPU s | child CPU s | of which polled maintenance s | maintenance children seen |
|---|---|---|---|---|---|---|
| ctl_c_plain_1 | 8 | 73.00 | 2.18 | 10.12 | 3.45 | {"aitask_agent_marks.sh purge": 8, "aitask_agent_sessions.sh purge": 8, "aitask_frozen.sh reconcile": 5, "aitask_sitrep_harvest.sh all": 8, "agent_freeze.py reconcile": 3} |
| ctl_c_plain_2 | 8 | 73.00 | 2.14 | 9.75 | 3.18 | {"aitask_agent_marks.sh purge": 8, "aitask_agent_sessions.sh purge": 8, "agent_freeze.py reconcile": 6, "aitask_sitrep_harvest.sh all": 8, "aitask_frozen.sh reconcile": 2} |
| ctl_c_plain_3 | 8 | 72.60 | 2.15 | 10.07 | 3.70 | {"aitask_agent_marks.sh purge": 8, "aitask_agent_sessions.sh purge": 8, "agent_freeze.py reconcile": 3, "aitask_sitrep_harvest.sh all": 8, "aitask_frozen.sh reconcile": 5} |
| ctl_c_probe0_1 | 8 | 72.50 | 2.30 | 9.68 | 3.17 | {"aitask_agent_marks.sh purge": 8, "aitask_agent_sessions.sh purge": 8, "aitask_frozen.sh reconcile": 5, "aitask_sitrep_harvest.sh all": 8, "agent_freeze.py reconcile": 3} |
| ctl_c_probe0_2 | 8 | 73.00 | 2.35 | 10.01 | 3.31 | {"aitask_agent_marks.sh purge": 8, "aitask_agent_sessions.sh purge": 8, "agent_freeze.py reconcile": 5, "aitask_sitrep_harvest.sh all": 8, "aitask_frozen.sh reconcile": 3} |
| ctl_c_probe0_3 | 8 | 73.00 | 2.31 | 9.85 | 3.01 | {"aitask_agent_marks.sh purge": 8, "aitask_agent_sessions.sh purge": 8, "agent_freeze.py reconcile": 4, "aitask_sitrep_harvest.sh all": 8, "aitask_frozen.sh reconcile": 4} |
| ctl_c_probe0_4 | 8 | 74.00 | 2.48 | 10.99 | 4.93 | {"aitask_agent_marks.sh purge": 8, "aitask_agent_sessions.sh purge": 8, "aitask_frozen.sh reconcile": 4, "aitask_sitrep_harvest.sh all": 8, "agent_freeze.py reconcile": 4} |
| ctl_c_probe0_5 | 8 | 74.60 | 2.54 | 11.68 | 5.53 | {"aitask_agent_marks.sh purge": 8, "aitask_agent_sessions.sh purge": 8, "agent_freeze.py reconcile": 3, "aitask_sitrep_harvest.sh all": 8, "aitask_frozen.sh reconcile": 5} |
| ctl_c_probe0_6 | 8 | 74.00 | 2.47 | 11.22 | 4.77 | {"aitask_agent_marks.sh purge": 8, "aitask_agent_sessions.sh purge": 8, "agent_freeze.py reconcile": 2, "aitask_sitrep_harvest.sh all": 8, "aitask_frozen.sh reconcile": 6} |
| ctl_c_probe1_1 | 8 | 74.10 | 2.65 | 10.94 | 5.22 | {"aitask_agent_marks.sh purge": 8, "aitask_agent_sessions.sh purge": 8, "agent_freeze.py reconcile": 4, "aitask_sitrep_harvest.sh all": 8, "aitask_frozen.sh reconcile": 4} |
| ctl_c_probe1_2 | 8 | 74.10 | 2.69 | 10.82 | 4.02 | {"aitask_agent_marks.sh purge": 8, "aitask_agent_sessions.sh purge": 8, "aitask_frozen.sh reconcile": 5, "aitask_sitrep_harvest.sh all": 8, "agent_freeze.py reconcile": 3} |
| ctl_c_probe1_3 | 8 | 73.50 | 2.62 | 10.36 | 4.70 | {"aitask_agent_marks.sh purge": 8, "aitask_agent_sessions.sh purge": 8, "aitask_frozen.sh reconcile": 2, "aitask_sitrep_harvest.sh all": 8, "agent_freeze.py reconcile": 6} |
| ctl_q_plain_1 | 8 | 74.60 | 4.65 | 11.54 | 4.44 | {"aitask_agent_marks.sh purge": 8, "aitask_agent_sessions.sh purge": 8, "agent_freeze.py reconcile": 5, "aitask_sitrep_harvest.sh all": 8, "aitask_frozen.sh reconcile": 3} |
| ctl_q_plain_2 | 8 | 74.10 | 4.65 | 11.27 | 4.87 | {"aitask_agent_marks.sh purge": 8, "aitask_agent_sessions.sh purge": 8, "agent_freeze.py reconcile": 4, "aitask_sitrep_harvest.sh all": 8, "aitask_frozen.sh reconcile": 4} |
| ctl_q_plain_3 | 8 | 74.60 | 4.62 | 11.25 | 3.94 | {"aitask_agent_marks.sh purge": 8, "aitask_agent_sessions.sh purge": 8, "aitask_frozen.sh reconcile": 5, "aitask_sitrep_harvest.sh all": 8, "agent_freeze.py reconcile": 3} |
| ctl_q_probe0_1 | 8 | 74.10 | 4.95 | 11.14 | 4.39 | {"aitask_agent_marks.sh purge": 8, "aitask_agent_sessions.sh purge": 8, "agent_freeze.py reconcile": 4, "aitask_sitrep_harvest.sh all": 8, "aitask_frozen.sh reconcile": 4} |
| ctl_q_probe0_2 | 8 | 74.10 | 4.93 | 11.29 | 4.63 | {"aitask_agent_marks.sh purge": 8, "aitask_agent_sessions.sh purge": 8, "aitask_frozen.sh reconcile": 4, "aitask_sitrep_harvest.sh all": 8, "agent_freeze.py reconcile": 4} |
| ctl_q_probe0_3 | 8 | 74.10 | 4.98 | 11.19 | 3.92 | {"aitask_agent_marks.sh purge": 8, "aitask_agent_sessions.sh purge": 8, "agent_freeze.py reconcile": 2, "aitask_sitrep_harvest.sh all": 8, "aitask_frozen.sh reconcile": 6} |
| ctl_q_probe0_4 | 8 | 74.10 | 4.45 | 11.18 | 4.24 | {"aitask_agent_marks.sh purge": 8, "aitask_agent_sessions.sh purge": 8, "agent_freeze.py reconcile": 4, "aitask_sitrep_harvest.sh all": 8, "aitask_frozen.sh reconcile": 4} |
| ctl_q_probe0_5 | 8 | 74.10 | 4.45 | 11.26 | 5.14 | {"aitask_agent_marks.sh purge": 8, "aitask_agent_sessions.sh purge": 8, "aitask_frozen.sh reconcile": 5, "aitask_sitrep_harvest.sh all": 8, "agent_freeze.py reconcile": 3} |
| ctl_q_probe0_6 | 8 | 74.60 | 4.40 | 11.05 | 3.83 | {"aitask_agent_marks.sh purge": 8, "aitask_agent_sessions.sh purge": 8, "aitask_frozen.sh reconcile": 3, "aitask_sitrep_harvest.sh all": 8, "agent_freeze.py reconcile": 5} |
| ctl_q_probe1_1 | 8 | 74.60 | 4.50 | 11.53 | 5.15 | {"aitask_agent_marks.sh purge": 8, "aitask_agent_sessions.sh purge": 8, "agent_freeze.py reconcile": 3, "aitask_sitrep_harvest.sh all": 8, "aitask_frozen.sh reconcile": 5} |
| ctl_q_probe1_2 | 8 | 74.10 | 4.45 | 11.32 | 5.06 | {"aitask_agent_marks.sh purge": 8, "aitask_agent_sessions.sh purge": 8, "agent_freeze.py reconcile": 3, "aitask_sitrep_harvest.sh all": 8, "aitask_frozen.sh reconcile": 5} |
| ctl_q_probe1_3 | 8 | 74.60 | 4.58 | 11.48 | 4.28 | {"aitask_agent_marks.sh purge": 8, "aitask_agent_sessions.sh purge": 8, "agent_freeze.py reconcile": 4, "aitask_sitrep_harvest.sh all": 8, "aitask_frozen.sh reconcile": 4} |

### Discarded windows and arms

| arm | window | reason |
|---|---|---|
| a5chk_a5b_poke | 0 | maintenance child alive in window (client 2347296); maintenance child alive in window (client 2348070); maintenance child alive in window (client 2348837); maintenance child alive in window (client 2349626) |
| abl_q_r1g0_a1 | arm | RuntimeError: client preflight failed: [{'pid': 728333, 'ok': True, 'cwd': '/tmp/claude-1000/s/671752967536/scratchpad/c1/arms/abl_q_r1g0_a1/proj', 'socket': 'ait_t2437_725585_abl_q_r1g0_a1'}, {'pid': 728807, 'ok': False, 'cwd': '', 'socket': None}, {'pid': 729218, 'ok': False, 'cwd': '', 'socket': None}, {'pid': 729670, 'ok': False, 'cwd': '', 'socket': None}, {'pid': 730065, 'ok': False, 'cwd': '', 'socket': None}, {'pid': 730487, 'ok': False, 'cwd': '', 'socket': None}, {'pid': 730885, 'ok': False, 'cwd': '', 'socket': None}, {'pid': 731244, 'ok': True, 'cwd': '/tmp/claude-1000/s/671752967536/scratchpad/c1/arms/abl_q_r1g0_a1/proj', 'socket': 'ait_t2437_725585_abl_q_r1g0_a1'}] |
| abl_q_r1g2_a8 | arm | RuntimeError: client preflight failed: [{'pid': 1287864, 'ok': False, 'cwd': '', 'socket': None}, {'pid': 1288251, 'ok': False, 'cwd': '', 'socket': None}, {'pid': 1288659, 'ok': False, 'cwd': '', 'socket': None}, {'pid': 1289134, 'ok': False, 'cwd': '', 'socket': None}, {'pid': 1289633, 'ok': False, 'cwd': '', 'socket': None}, {'pid': 1289992, 'ok': False, 'cwd': '', 'socket': None}, {'pid': 1290501, 'ok': False, 'cwd': '', 'socket': None}, {'pid': 1290974, 'ok': False, 'cwd': '', 'socket': None}] |
| abl_q_r2g1_a5b | 0 | maintenance child alive in window (client 2878585); maintenance child alive in window (client 2879166); maintenance child alive in window (client 2879819) |
| abl_q_r2g1_a5b | 1 | maintenance child alive in window (client 2880451) |
| shadow_k4_r2 | 0 | client 1980683: boundary-spanning child had live descendants |
| shadow_k4_r2 | 1 | client 1980683: boundary-spanning child had live descendants |
| smoke_kill_server | 0 | mode switch: client 3122020 control-child count != 0 in 4/300 samples; mode switch: client 3122639 control-child count != 0 in 5/300 samples; mode switch: 1/29 socket-peer samples did not show every client connected; mode switch: the status server exited or was replaced; process 3122773 gone |
| smoke_kill_server | 1 | mode switch: the status server exited or was replaced; process 3122773 gone |
| smoke_plain_shared_1 | 0 | client 2565467: boundary-spanning child had live descendants |

Boundary reads: 4608, retried 0 (max 0 retries for one read).

Boundary corrections in valid windows (clock ticks, per client-window): pre-window subtracted mean 0.00, max 0; alive-at-end added (incl. persistent children) mean 7.39.

