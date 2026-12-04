# Pilot plan

The bundled queue and benchmark are synthetic. A small pilot with real users is a separate phase; do not infer time savings from this demo or from its synthetic evaluation.

## Before a pilot

1. Obtain the business's approval for the data and participant plan. Use a secure, approved environment with sign-in, role checks, data minimization, retention, and deletion controls before loading real ticket content.
2. Replace the demo policy snippets with the business's versioned, approved sources and name an owner for each source.
3. Freeze a baseline and prepare a separate, de-identified holdout set labeled by support specialists. Reconcile label disagreements before scoring.
4. Keep safety, privacy, security, legal, fraud, and unsupported requests on mandatory human review. Require named human approval for every outbound action.

## Measures to collect

- Routing accuracy by queue and urgency accuracy by priority.
- Citation relevance and source coverage; whether every factual draft claim is supported by an approved passage.
- Escalation precision and recall, with missed high-risk cases reviewed first.
- Human accept, edit, reject, and escalation rates, including the reason for each change.
- Task handling time for a matched set of comparable tickets, using a predeclared start/end point and reporting the sample size, median, and spread.
- Any incorrect write, privacy issue, or safety miss. Pause the pilot and review before resuming if one occurs.

Compare assisted and current handling on comparable work, and report uncertainty and limitations. Claim time savings only if the pilot actually measures them and the evidence supports the claim. A small pilot may not support a reliable business-wide estimate.

## Demo boundary

ResolveDesk currently stores entered text and audit events as unencrypted local JSON, has no authentication, and writes only to its own mock system. Keep it on loopback and use synthetic content. A real integration needs a separate security, privacy, access-control, and operational review.
