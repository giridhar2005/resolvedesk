# Evaluation

ResolveDesk reports deterministic scores on synthetic examples. The sets are small and do not estimate how the rules will perform on real customer tickets.

## Datasets

| Dataset | Cases | How it was used | Current result |
| --- | ---: | --- | --- |
| `evaluation_cases.json` | 27 | Development examples used while building and adjusting the rules | Routing 27/27; urgency 27/27; supported facts and citations 25/25; escalation precision and recall 9/9 |
| `challenge_cases.json` (`challenge-v1`) | 20 | Stress cases used to find and fix paraphrase, mixed-intent, risk-language, and policy-gap misses | All labels matched 20/20 after tuning; not a holdout |
| `challenge_cases_v2.json` | 12 | Separately authored set with labels written before scoring; rules were not adjusted to its outcomes | All labels matched 12/12; supported answers 9/9; abstentions 3/3; escalation precision and recall 6/6 |

Reproduce the results from the project root:

~~~sh
python3 server.py --eval
python3 benchmark.py
python3 benchmark.py --dataset data/challenge_cases_v2.json
python3 retrieval_benchmark.py
~~~

The default benchmark prints topic accuracy, urgency accuracy, escalation precision and recall, policy-fact match, abstention on unsupported requests, and results by slice. The `--json` option prints each case's expected and predicted labels, sources, draft, rationale, and misses.

## What the checks mean

- **Routing and urgency** compare the rules' labels with the case's explicit labels.
- **Policy-fact match** requires the cited source to be retrieved, labeled relevant, and contain the exact approved `reply_fact` used in the draft.
- **Citation relevance and coverage** check that the expected source was cited and retrieved. They do not prove that a human would consider the passage sufficient.
- **Escalation precision and recall** compare the review flag with the case label. A missed high-severity case matters more than this aggregate rate shows.
- **Abstention on gaps** checks that cases labeled as unsupported do not receive a factual claim from the demo library.

These are deterministic string and source checks on authored synthetic tickets, not a human semantic review. The rule score is not a calibrated probability. The second set was authored by the same project author and is only 12 examples; its labels and score are evidence about these fixtures alone. No real-user pilot, independent external review, production accuracy, fairness claim, or time-saving result has been measured.

## Retrieval baseline comparison

`retrieval_benchmark.py` runs the phrase-rule and optional TF-IDF retrievers against the same labeled synthetic cases. **Recall@1** and **Recall@3** report whether any expected source appears in the top one or three results. **Mean reciprocal rank (MRR)** scores the rank of the first expected source (1 for first, 1/2 for second, and so on). **Unsupported abstention** checks that the full drafting path emits no factual claim when the fixture is labeled unsupported.

The TF-IDF implementation uses token counts, inverse document frequency, and cosine similarity; it filters candidate passages to the classifier's topic. It does not create embeddings or understand meaning. High results on this small, authored corpus show fixture alignment only. Keep all query text synthetic and do not interpret similarity scores as probability.

## Next evaluation step

Before a pilot, freeze the rules and create a larger, appropriately approved and de-identified set that was not used to develop them. Have support specialists label topic, urgency, escalation, and acceptable evidence independently, reconcile disagreements, and keep examples from the same customer or incident together. Report misses by category and severity, source coverage, unsupported claims, specialist edits and rejections, and handling time on comparable work. Treat high-severity misses as a release blocker for any real integration.
