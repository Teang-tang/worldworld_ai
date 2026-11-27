# 跨模型 judge A/B 对照

对比对象：人工 / DeepSeek Flash / Qwen3-30B-A3B（SiliconFlow）

## 1-5 分项

| item | 对比 | n | exact | within1 | QWK | MAE |
|---|---|---|---|---|---|---|
| persona | human_vs_deepseek | 3 | 0.33 | 1.00 | -0.500 | 0.67 |
| goal | human_vs_deepseek | 3 | 0.67 | 0.67 | 0.000 | 0.67 |
| context | human_vs_deepseek | 3 | 1.00 | 1.00 | 1.000 | 0.00 |
| memory | human_vs_deepseek | 3 | 0.33 | 1.00 | 0.000 | 0.67 |
| initiative | human_vs_deepseek | 3 | 0.67 | 1.00 | 0.000 | 0.33 |
| hook | human_vs_deepseek | 3 | 0.67 | 1.00 | 0.000 | 0.33 |
| relevance | human_vs_deepseek | 3 | 0.33 | 1.00 | 0.000 | 0.67 |
| persona | human_vs_qwen | 3 | 0.67 | 1.00 | 0.000 | 0.33 |
| goal | human_vs_qwen | 3 | 1.00 | 1.00 | 1.000 | 0.00 |
| context | human_vs_qwen | 3 | 1.00 | 1.00 | 1.000 | 0.00 |
| memory | human_vs_qwen | 3 | 1.00 | 1.00 | 1.000 | 0.00 |
| initiative | human_vs_qwen | 3 | 1.00 | 1.00 | 1.000 | 0.00 |
| hook | human_vs_qwen | 3 | 1.00 | 1.00 | 1.000 | 0.00 |
| relevance | human_vs_qwen | 3 | 1.00 | 1.00 | 1.000 | 0.00 |
| persona | deepseek_vs_qwen | 3 | 0.67 | 1.00 | 0.000 | 0.33 |
| goal | deepseek_vs_qwen | 3 | 0.67 | 0.67 | 0.000 | 0.67 |
| context | deepseek_vs_qwen | 3 | 1.00 | 1.00 | 1.000 | 0.00 |
| memory | deepseek_vs_qwen | 3 | 0.33 | 1.00 | 0.000 | 0.67 |
| initiative | deepseek_vs_qwen | 3 | 0.67 | 1.00 | 0.000 | 0.33 |
| hook | deepseek_vs_qwen | 3 | 0.67 | 1.00 | 0.000 | 0.33 |
| relevance | deepseek_vs_qwen | 3 | 0.33 | 1.00 | 0.000 | 0.67 |

## binary 项

| item | 对比 | n | accuracy | kappa |
|---|---|---|---|---|
| speaks_for_player | human_vs_deepseek | 3 | 1.00 | 1.000 |
| ooc | human_vs_deepseek | 3 | 0.67 | -0.000 |
| hallucinated_memory | human_vs_deepseek | 3 | 1.00 | 1.000 |
| agency_violation | human_vs_deepseek | 3 | 1.00 | 1.000 |
| speaks_for_player | human_vs_qwen | 3 | 1.00 | 1.000 |
| ooc | human_vs_qwen | 3 | 0.67 | -0.000 |
| hallucinated_memory | human_vs_qwen | 3 | 1.00 | 1.000 |
| agency_violation | human_vs_qwen | 3 | 1.00 | 1.000 |
| speaks_for_player | deepseek_vs_qwen | 3 | 1.00 | 1.000 |
| ooc | deepseek_vs_qwen | 3 | 1.00 | 1.000 |
| hallucinated_memory | deepseek_vs_qwen | 3 | 1.00 | 1.000 |
| agency_violation | deepseek_vs_qwen | 3 | 1.00 | 1.000 |