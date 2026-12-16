# Request outcomes by mode, scenario and role

Counts are summed over all trials in the manifest.

| Mode | Scenario | Role | Trials | Requests | Accepted | Rejected | Unanswered challenge | Other | Accepted % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| pow | burst_ignore | bot_ignores_pow | 3 | 36 | 15 | 0 | 21 | 0 | 41.7% |
| pow | burst_invalid | bot_sends_invalid_pow | 3 | 36 | 15 | 21 | 0 | 0 | 41.7% |
| pow | burst_solve | client_solves_pow | 3 | 36 | 36 | 0 | 0 | 0 | 100.0% |
| pow | flood_ignore | flood_bot | 3 | 900 | 75 | 0 | 825 | 0 | 8.3% |
| pow | mixed | flood_bot | 3 | 144 | 60 | 0 | 84 | 0 | 41.7% |
| pow | mixed | legitimate | 3 | 36 | 36 | 0 | 0 | 0 | 100.0% |
| pow | normal | legitimate | 3 | 15 | 15 | 0 | 0 | 0 | 100.0% |
| rate_limit_only | burst_ignore | bot_ignores_pow | 3 | 36 | 15 | 21 | 0 | 0 | 41.7% |
| rate_limit_only | flood_ignore | flood_bot | 3 | 900 | 75 | 825 | 0 | 0 | 8.3% |
| rate_limit_only | mixed | flood_bot | 3 | 144 | 60 | 84 | 0 | 0 | 41.7% |
| rate_limit_only | mixed | legitimate | 3 | 36 | 15 | 21 | 0 | 0 | 41.7% |
| rate_limit_only | normal | legitimate | 3 | 15 | 15 | 0 | 0 | 0 | 100.0% |
