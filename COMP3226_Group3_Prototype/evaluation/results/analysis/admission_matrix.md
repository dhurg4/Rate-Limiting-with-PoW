# Admission matrix, mixed scenario

PoW is a work gate, not a classifier. Bots that ignore challenges are admitted only while inside the free threshold. Requests admitted within the threshold count as admitted.

| Mode | Client type | Admitted | Not admitted | Admitted % |
| --- | --- | --- | --- | --- |
| rate_limit_only | legitimate | 15 | 21 | 41.7% |
| rate_limit_only | bot | 60 | 84 | 41.7% |
| pow | legitimate | 36 | 0 | 100.0% |
| pow | bot | 60 | 84 | 41.7% |
