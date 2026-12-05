# Reviewer tour

This short tour exercises the product and the decisions behind it. All bundled content is synthetic.

## 1. See a normal case

Start ResolveDesk and select a delivery or billing sample. Check the suggested route, urgency explanation, heuristic match score, matched source, cited draft, and current ticket state.

## 2. See a held case

Submit this synthetic request:

> Please delete my personal data from the account.

The privacy rule should explain why specialist review is needed. Record a reviewer and a note, then inspect the ticket again. Review should advance it to approval and remain a separate audit event.

## 3. Exercise approval and traceability

Inspect or edit the final reply, enter an approver, and approve. Confirm that the app records a mock reference and adds the review, approval, and mock-write events to the ticket history.

## 4. Read the evidence

Open the quality panel and inspect the labeled development results and case-level misses. Run `python3 benchmark.py --dataset data/challenge_cases_v2.json` to reproduce the separately authored scorecard. Read [evaluation.md](evaluation.md) for denominators and limits. Synthetic scores describe these fixtures only.

Run `python3 retrieval_benchmark.py` to compare the keyword and TF-IDF passage rankers with Recall@k, MRR, and unsupported-case abstention metrics.

## Questions to ask of the design

- Which passage supports each factual claim?
- Which conditions trigger human review?
- What prevents a flagged request from skipping review?
- How do retry and concurrent edits behave?
- Which data would need protection before a real integration?
