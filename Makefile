.PHONY: run test eval benchmark retrieval-benchmark verify

run:
	python3 server.py

test:
	python3 -m unittest discover -s tests -v

eval:
	python3 server.py --eval

benchmark:
	python3 benchmark.py
	python3 benchmark.py --dataset data/challenge_cases_v2.json

retrieval-benchmark:
	python3 retrieval_benchmark.py

verify:
	python3 -m compileall -q server.py storage.py plugins.py retrieval.py benchmark.py retrieval_benchmark.py tests
	python3 -m unittest discover -s tests -v
	python3 server.py --eval
	python3 benchmark.py
	python3 benchmark.py --dataset data/challenge_cases_v2.json
	python3 retrieval_benchmark.py
