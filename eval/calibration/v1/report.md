# Judge 人工校准结果

| item | n | exact | within1 | QWK | MAE | bias |
|---|---|---|---|---|---|---|
| persona | 3 | 0.33 | 1.00 | -0.500 | 0.67 | +0.00 |
| goal | 3 | 0.67 | 0.67 | 0.000 | 0.67 | +0.67 |
| context | 3 | 1.00 | 1.00 | 1.000 | 0.00 | +0.00 |
| memory | 3 | 0.33 | 1.00 | 0.000 | 0.67 | +0.67 |
| initiative | 3 | 0.67 | 1.00 | 0.000 | 0.33 | +0.33 |
| hook | 3 | 0.67 | 1.00 | 0.000 | 0.33 | +0.33 |
| relevance | 3 | 0.33 | 1.00 | 0.000 | 0.67 | +0.67 |
| persona_consistency | 2 | 0.00 | 1.00 | -1.000 | 1.00 | +0.00 |
| plot_progression | 2 | 0.50 | 1.00 | 0.000 | 0.50 | -0.50 |

| item | n | accuracy | kappa |
|---|---|---|---|
| speaks_for_player | 3 | 1.00 | 1.000 |
| ooc | 3 | 0.67 | -0.000 |
| hallucinated_memory | 3 | 1.00 | 1.000 |
| agency_violation | 3 | 1.00 | 1.000 |
| player_agency_respected | 2 | 1.00 | 1.000 |
| memory_probe_ok | 2 | 1.00 | 1.000 |
| contradictions | 2 | 1.00 | 1.000 |
