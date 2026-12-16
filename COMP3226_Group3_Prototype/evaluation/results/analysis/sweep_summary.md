# Difficulty sweep with a solving attacker

Each row is one fixed difficulty, pooled over its runs. Throughput is accepted requests per second, computed per run and then averaged over the runs; solve times are pooled over all transactions.

| Difficulty (bits) | Runs | Bots per run | Transactions | Accepted | Solve timeouts | Accepted/s per bot | Min over runs | Max over runs | Accepted/s total | Median solve (ms) | p95 solve (ms) | Median total (ms) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 10 | 3 | 1 | 1172 | 1172 | 0 | 13.015 | 11.099 | 14.398 | 13.015 | 0.71 | 3.32 | 70.47 |
| 12 | 3 | 1 | 887 | 887 | 0 | 11.315 | 8.566 | 12.783 | 11.315 | 3.05 | 20.2 | 77.64 |
| 14 | 3 | 1 | 851 | 851 | 0 | 9.443 | 7.88 | 12.453 | 9.443 | 11.75 | 79.41 | 92.96 |
| 16 | 3 | 1 | 565 | 565 | 0 | 6.254 | 4.195 | 8.932 | 6.254 | 40.04 | 232.6 | 115.41 |
| 18 | 3 | 1 | 238 | 238 | 0 | 2.63 | 1.995 | 3.074 | 2.63 | 183.44 | 1124.5 | 245.43 |
| 20 | 2 | 1 | 115 | 115 | 0 | 0.935 | 0.788 | 1.082 | 0.935 | 668.1 | 3505.52 | 649.74 |
| 22 | 2 | 1 | 35 | 35 | 0 | 0.289 | 0.283 | 0.296 | 0.289 | 3837.17 | 12793.85 | 2724.47 |
