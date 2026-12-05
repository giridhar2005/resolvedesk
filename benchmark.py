#!/usr/bin/env python3
"""Score the fixed, separately authored synthetic challenge set without starting the server."""

import argparse
import json
from pathlib import Path

from server import CATEGORY_LABELS, DATA_DIR, KNOWLEDGE_BASE, create_analysis, read_json


def ratio(numerator, denominator):
    return {
        "correct": numerator,
        "total": denominator,
        "rate": numerator / denominator if denominator else None,
    }


def validate_cases(cases, sources):
    if not cases:
        raise ValueError("The challenge set must contain at least one case.")
    ids = set()
    texts = set()
    for case in cases:
        if not case["id"] or case["id"] in ids:
            raise ValueError(f"Empty or duplicate case ID: {case['id']!r}")
        if not case["text"].strip() or case["text"] in texts:
            raise ValueError(f"Empty or duplicate ticket: {case['id']}")
        if case["topic"] not in CATEGORY_LABELS or case["urgency"] not in {"low", "medium", "high"}:
            raise ValueError(f"Invalid routing labels: {case['id']}")
        if case["source"] is not None and case["source"] not in sources:
            raise ValueError(f"Unknown policy ID: {case['id']}")
        if not isinstance(case["review"], bool) or not case["slice"] or not case["rationale"]:
            raise ValueError(f"Missing or invalid case metadata: {case['id']}")
        ids.add(case["id"])
        texts.add(case["text"])


def score_case(case, knowledge_base, facts):
    prediction = create_analysis(case["text"], knowledge_base)
    evidence = [item["doc_id"] for item in prediction["evidence"]]
    claims = prediction["claims"]
    # A source hit alone isn't credit. Every claim must cite its retrieved
    # passage and reproduce the corresponding approved policy fact in the draft.
    def grounded(claim):
        return (
            claim["doc_id"] == case["source"] and claim["doc_id"] in evidence
            and claim["text"] == facts.get(claim["doc_id"])
            and claim["text"] in prediction["draft"]
            and claim["citation"] == f"[{evidence.index(claim['doc_id']) + 1}]"
            and claim["citation"] in prediction["draft"]
        )

    expected = {key: case[key] for key in ("topic", "urgency", "review", "source")}
    predicted = {
        "topic": prediction["category"],
        "urgency": prediction["urgency"],
        "review": prediction["needs_human"],
        "cited_sources": [claim["doc_id"] for claim in claims],
    }
    matched = {key: expected[key] == predicted[key] for key in ("topic", "urgency", "review")}
    matched["source"] = bool(claims) and all(grounded(c) for c in claims) if case["source"] else not claims
    return {
        "id": case["id"], "slice": case["slice"], "text": case["text"],
        "rationale": case["rationale"], "expected": expected, "predicted": predicted,
        "matched": matched, "misses": [key for key, correct in matched.items() if not correct],
    }


def score(dataset, knowledge_base):
    facts = {doc["id"]: doc["reply_fact"] for doc in knowledge_base}
    validate_cases(dataset["cases"], facts)
    rows = [score_case(case, knowledge_base, facts) for case in dataset["cases"]]
    supported = [row for row in rows if row["expected"]["source"] is not None]
    unsupported = [row for row in rows if row["expected"]["source"] is None]
    review = [row for row in rows if row["expected"]["review"]]
    held = [row for row in rows if row["predicted"]["review"]]
    true_positives = sum(row["predicted"]["review"] for row in review)
    metrics = {
        "topic_accuracy": ratio(sum(row["matched"]["topic"] for row in rows), len(rows)),
        "urgency_accuracy": ratio(sum(row["matched"]["urgency"] for row in rows), len(rows)),
        "review_recall": ratio(true_positives, len(review)),
        "review_precision": ratio(true_positives, len(held)),
        "policy_fact_match": ratio(sum(row["matched"]["source"] for row in supported), len(supported)),
        "abstention_on_gaps": ratio(sum(row["matched"]["source"] for row in unsupported), len(unsupported)),
        "all_labels_matched": ratio(sum(not row["misses"] for row in rows), len(rows)),
    }
    slices = {}
    for name in sorted({row["slice"] for row in rows}):
        group = [row for row in rows if row["slice"] == name]
        slices[name] = ratio(sum(not row["misses"] for row in group), len(group))
    return {"dataset": dataset["name"], "count": len(rows), "metrics": metrics, "slices": slices, "cases": rows}


def format_ratio(metric):
    rate = metric["rate"]
    pct = "n/a" if rate is None else f"{rate:.0%}"
    return f"{metric['correct']}/{metric['total']} ({pct})"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Output full predictions and case rationales.")
    parser.add_argument("--dataset", type=str, default=str(DATA_DIR / "challenge_cases.json"), help="Path to a labeled JSON dataset (default: data/challenge_cases.json).")
    args = parser.parse_args()
    report = score(read_json(Path(args.dataset)), KNOWLEDGE_BASE)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return
    print(f"{report['dataset']} | {report['count']} synthetic tickets\n")
    for name, metric in report["metrics"].items():
        print(f"{name:24} {format_ratio(metric)}")
    print("\nComplete matches by slice")
    for name, metric in report["slices"].items():
        print(f"{name:24} {format_ratio(metric)}")
    print("\nCases to inspect (expected → predicted)")
    for row in report["cases"]:
        if not row["misses"]:
            continue
        details = []
        for key in row["misses"]:
            actual = row["predicted"]["cited_sources" if key == "source" else key]
            details.append(f"{key}: {row['expected'][key]} → {actual}")
        print(f"{row['id']}  {'; '.join(details)}")


if __name__ == "__main__":
    main()
