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
| quant_5d | `model`, `n_train`, `train_end`, `base_rate` | model info |
| quant_5d | `drivers` | list of `[feature, contribution in log-odds]`, top 3 |
| quant_5d | `plan` | `{action: "buy"\|"no_buy", entry, atr, target_lo, target_hi, stop, target_atr, stop_atr, trail_atr, max_hold_days, size_pct, exit_rules: [str], risk_flags: [str], reasons: [str], selected: bool}`; `entry` is the as_of close (fill is next open); `selected` = picked for the 10-position book (sector cap 30%) |
| quant_5d | `cap`, `sector` | `"large"\|"mid"`, sector ETF |
| follow_spy | `rule` | baseline; same prob for every ticker on a date |
| earnings_drift | `z`, `rel_return`, `window`, `announced`, `surprise_pct` | reaction-window move vs SPY |
| news_event | `abstain`, `score`, `post_earnings`, `n_headlines`, `veto`, `exit` | `abstain` true = prob 0.5, no material news |
| news_event | `items` | top 8 scored headlines `{index, title, event_type, direction, severity, tier, age_days, value, priced_in, post_earnings}` |
| news_event | `llm_usage` | as council |
| combined_v2 | `inputs` | `{source: {prob, prob_cal, weight}}` |
| combined_v2 | `prior_weight`, `state` | weight left on the 0.5 prior; monthly weights / calibration |

Actionable vs research: `quant_5d` plans and `combined_v2` are the actionable outputs; `earnings_drift`
and `news_event` are research candidates; `follow_spy` is a baseline. Trade outcomes:
`Ledger.list_trade_results()` (table `trade_results`). Ticker groups: `trading_sim.v2.universe`
(`LARGE_30`, `MID_40`, `cap_bucket()`, `SECTOR_ETF`). Helpers: `trading_sim.v2.trades.equity_curve()`,
`trading_sim.v2.combine.calibration_table()`.
