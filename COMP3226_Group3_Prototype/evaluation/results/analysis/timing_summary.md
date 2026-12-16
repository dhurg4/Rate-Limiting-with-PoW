# Timing summary (PoW runs)

Generation and verification are measured inside the gateway. Solve times come from the harness's Python solver, not a browser. Values are per transaction.

| Operation | Difficulty | n | Median (ms) | p95 (ms) | Max (ms) |
| --- | --- | --- | --- | --- | --- |
| Challenge generation (gateway) | - | 993 | 0.010 | 0.036 | 0.160 |
| Proof verification (gateway) | - | 63 | 0.031 | 0.051 | 0.060 |
| Solve time (harness Python solver) | D=15 | 24 | 19.666 | 64.873 | 71.578 |
| Solve time (harness Python solver) | D=16 | 18 | 54.142 | 138.306 | 138.306 |
