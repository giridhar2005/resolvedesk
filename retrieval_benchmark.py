"""Compare keyword and TF-IDF policy retrieval on labeled synthetic fixtures."""

import argparse
import json
from pathlib import Path

from server import (
    DATA_DIR,
    KNOWLEDGE_BASE,
    KeywordKnowledgePlugin,
    LocalMockDestinationPlugin,
    RuleClassifierPlugin,
    TfidfKnowledgePlugin,
    classify_ticket,
    create_analysis,
    read_json,
)
from plugins import PluginRegistry


DATASETS = {
    "development": DATA_DIR / "evaluation_cases.json",
    "challenge-v1": DATA_DIR / "challenge_cases.json",
    "challenge-v2": DATA_DIR / "challenge_cases_v2.json",
}
RETRIEVERS = (KeywordKnowledgePlugin, TfidfKnowledgePlugin)


def cases_from(path):
    value = read_json(path)
    return value if isinstance(value, list) else value["cases"]


def expected_sources(case):
    if "expected_sources" in case:
        return set(case["expected_sources"]) if case.get("expected_supported", True) else set()
    return {case["source"]} if case.get("source") else set()


def score_dataset(cases, knowledge_base, plugin_type):
    classifier = RuleClassifierPlugin()
    retriever = plugin_type()
    registry = PluginRegistry(classifier, retriever, LocalMockDestinationPlugin())
    supported = []
    unsupported = []
    reciprocal_ranks = []
    recall_at_1 = []
    recall_at_3 = []

    for case in cases:
        text = case["text"]
        expected = expected_sources(case)
        if expected:
            topic = classify_ticket(text)["category"]
            ranked = retriever.retrieve(text, topic, knowledge_base)
            ids = [row["doc_id"] for row in ranked]
            ranks = [ids.index(doc_id) + 1 for doc_id in expected if doc_id in ids]
            first_rank = min(ranks) if ranks else None
            reciprocal_ranks.append(1.0 / first_rank if first_rank else 0.0)
            recall_at_1.append(bool(set(ids[:1]) & expected))
            recall_at_3.append(bool(set(ids[:3]) & expected))
            supported.append(case["id"])
        else:
            analysis = create_analysis(text, knowledge_base, registry)
            unsupported.append(not analysis["claims"])

    def rate(values):
        return {"correct": sum(values), "total": len(values), "rate": sum(values) / len(values) if values else None}

    return {
        "supported_queries": len(supported),
        "unsupported_queries": len(unsupported),
        "recall_at_1": rate(recall_at_1),
        "recall_at_3": rate(recall_at_3),
        "mean_reciprocal_rank": {
            "value": sum(reciprocal_ranks) / len(reciprocal_ranks) if reciprocal_ranks else None,
            "queries": len(reciprocal_ranks),
        },
        "unsupported_abstention": rate(unsupported),
    }


def evaluate(dataset_names):
    results = {}
    for name in dataset_names:
        cases = cases_from(DATASETS[name])
        results[name] = {
            "count": len(cases),
            "retrievers": {
                cls().name: score_dataset(cases, KNOWLEDGE_BASE, cls)
                for cls in RETRIEVERS
            },
        }
    return {
        "description": "Deterministic retrieval ranking over synthetic labeled cases; not a semantic quality or production estimate.",
        "results": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--datasets", nargs="+", choices=tuple(DATASETS), default=list(DATASETS))
    parser.add_argument("--json", action="store_true", help="Print machine-readable metrics.")
    args = parser.parse_args()
    report = evaluate(args.datasets)
    if args.json:
        print(json.dumps(report, indent=2))
        return
    for name, result in report["results"].items():
        print(f"{name} | {result['count']} synthetic cases")
        for retriever, metrics in result["retrievers"].items():
            def pct(key):
                item = metrics[key]
                return "n/a" if item["rate"] is None else f"{item['correct']}/{item['total']} ({item['rate']:.0%})"

            mrr = metrics["mean_reciprocal_rank"]["value"]
            mrr_text = "n/a" if mrr is None else f"{mrr:.3f}"
            print(
                f"  {retriever:16} Recall@1 {pct('recall_at_1'):16} "
                f"Recall@3 {pct('recall_at_3'):16} MRR {mrr_text:5} "
                f"abstain {pct('unsupported_abstention')}"
            )


if __name__ == "__main__":
    main()
