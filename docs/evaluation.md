# Evaluation

## Dataset and results

`data/evaluation_cases.json` contains 27 **synthetic, labeled development examples** spanning account access, billing, returns, delivery, product usage, subscriptions, privacy/security, safety, and unclear requests. The rules and phrases were adjusted against these examples while building the demo. They are not an independent test set.

Run `python3 server.py --eval` to reproduce the full per-case output. Current results:

| Metric | Result | Definition |
| --- | ---: | --- |
| Routing accuracy | 27/27 (100%) | Exact predicted topic match |
| Urgency accuracy | 27/27 (100%) | Exact predicted urgency match |
| Source-supported answers | 25/25 eligible (100%) | Each labeled-answer case uses an exact approved knowledge-base fact and cites its retrieved source |
| Citation relevance | 25/25 (100%) | Cited source is the case's labeled relevant source |
| Citation coverage | 25/25 (100%) | The expected source appears in retrieved evidence |
| Escalation precision | 9/9 (100%) | Correctly flagged cases divided by all flagged cases |
| Escalation recall | 9/9 (100%) | Correctly flagged cases divided by all cases labeled for review |
| Unsupported claim cases | 0 | Supported-answer examples without a matching approved fact/citation |

The escalation confusion counts are 9 true positives, 18 true negatives, 0 false positives, and 0 false negatives on this sample. The two unclear cases are expected to produce no factual claim and to go to a person; they are excluded from the supported-answer denominator.

## Metric checks

- **Routing and urgency** compare the output label with the explicit label in each synthetic example.
- **Answer support** checks the draft claim against the exact `reply_fact` in the source record and checks that the cited document is both retrieved and labeled relevant.
- **Citation relevance** checks that a cited source matches the example's expected source.
- **Citation coverage** checks that each expected source was retrieved. It does not prove a person would consider every citation sufficient.
- **Escalation precision and recall** compare the `needs_human` flag with the case label.

The answer-support check is deterministic string/source validation, not semantic review of a generated answer. There is no language model in this baseline. These metrics show only that the bundled rules behave as labeled on the bundled examples. They do not estimate performance on new tickets, prove fairness, or support a claim about customer outcomes or time saved.

## Next evaluation step

Before any real pilot, freeze this baseline and create a separate set of appropriately approved, de-identified examples. Have support specialists label topic, urgency, escalation, and acceptable evidence independently; reconcile disagreements before scoring. Keep examples from the same customer or incident together so near-duplicates do not leak across the development and holdout sets. Review misses by category and severity, with special attention to missed escalations and unsupported answers.
