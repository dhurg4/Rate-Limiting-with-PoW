# Difficulty sweep with a solving attacker

Each row is one fixed difficulty, pooled over its runs. Throughput is PoW-gated accepted requests per second (the free requests inside the threshold are excluded), computed per run and then averaged over the runs. Solve and total times are pooled over the challenged transactions.

| Difficulty (bits) | Runs | Bots per run | Transactions | Free (no challenge) | Accepted | Solve timeouts | PoW-gated accepted/s per bot | Min over runs | Max over runs | Accepted/s total | Median solve (ms) | p95 solve (ms) | Median total (ms) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 10 | 3 | 1 | 1172 | 15 | 1172 | 0 | 12.849 | 10.932 | 14.231 | 12.849 | 0.71 | 3.32 | 70.46 |
| 12 | 3 | 1 | 887 | 15 | 887 | 0 | 11.119 | 8.399 | 12.529 | 11.119 | 3.05 | 20.2 | 77.67 |
| 14 | 3 | 1 | 851 | 15 | 851 | 0 | 9.277 | 7.714 | 12.287 | 9.277 | 11.75 | 79.41 | 93.67 |
| 16 | 3 | 1 | 565 | 15 | 565 | 0 | 6.088 | 4.03 | 8.765 | 6.088 | 40.04 | 232.6 | 116.72 |
| 18 | 3 | 1 | 238 | 15 | 238 | 0 | 2.465 | 1.829 | 2.909 | 2.465 | 183.44 | 1124.5 | 260.32 |
| 20 | 2 | 1 | 115 | 10 | 115 | 0 | 0.854 | 0.708 | 1.0 | 0.854 | 668.1 | 3505.52 | 738.95 |
| 22 | 2 | 1 | 35 | 10 | 35 | 0 | 0.207 | 0.2 | 0.214 | 0.207 | 3837.17 | 12793.85 | 3990.63 |
