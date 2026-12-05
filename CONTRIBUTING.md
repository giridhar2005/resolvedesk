# Contributing

ResolveDesk is a small portfolio project. Changes should keep its local-only boundary and make decisions easy to inspect.
For adapter work, follow [the plugin contract](docs/plugin-development.md); never load untrusted plugin modules dynamically.

## Development setup

Requires Python 3.9 or newer. The application and its checks use only the Python standard library.

~~~sh
python3 server.py
~~~

Open `http://127.0.0.1:8000`. Use synthetic examples only. Runtime data is created under `data/runtime/` and is ignored by Git.

## Before opening a change

~~~sh
python3 -m unittest discover -s tests -v
python3 server.py --eval
python3 benchmark.py
python3 benchmark.py --dataset data/challenge_cases_v2.json
python3 retrieval_benchmark.py
~~~

Report the dataset version, denominators, and misses. `challenge_cases.json` is a tuning stress set, not a holdout. Keep changes away from `challenge_cases_v2.json` outcomes; if rules change after scoring it, create a new separately labeled set before claiming a fresh evaluation.

## Pull request notes

Explain the user problem, the observable behavior change, the verification performed, and any new limitation. Include screenshots for meaningful interface changes. Keep bundled tickets, policies, and labels synthetic. Do not include runtime databases, audit logs, credentials, or customer data.

## Change boundaries

- Keep outbound actions behind human review and a separate approval step.
- Preserve citations to approved knowledge-base passages and record the evidence used.
- Keep the default server bound to loopback.
- Update the API and architecture documentation when a public route or response contract changes.
- Use actionable error responses and avoid recording unredacted secrets in diagnostics.
