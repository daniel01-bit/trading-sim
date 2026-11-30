# Signal `meta` keys

`Signal.meta` is free-form, but the daily runner writes these keys so the dashboard can show detail.
All keys are optional; pages show "no detail" when one is missing.

| source | key | shape |
| --- | --- | --- |
| council | `votes` | list of `{persona, vote: "up"\|"down"\|"flat", prob_up, reason}` |
| council | `headlines` | list of str |
| council | `summary` | str |
| council | `llm_usage` | `{calls, prompt_tokens, output_tokens}` for that session |
| quant | `strategy` | str |
| quant | `regime` | str |
| quant | `strategy_probs` | `{strategy name: prob_up}` |
| combined | `council_weight`, `council_prob`, `quant_prob` | float (written by `combine()`) |
| random | `seed` | `"TICKER\|YYYY-MM-DD"` (baseline) |
| always_up | (none) | baseline, prob_up is always 0.55 |
| reversal | `z`, `rel_return` | float: as_of move vs SPY in stdevs, and raw |
| news_split | `z`, `rel_return`, `n_news`, `has_news`, `window` | as reversal, plus headline count in `window` ([start, end] ISO UTC) |
