"""Small standard-library TF-IDF retriever for the synthetic policy corpus."""

from __future__ import annotations

import math
import re
from collections import Counter


TOKEN = re.compile(r"[\w]+", re.UNICODE)
STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "can", "could", "do", "does",
    "for", "from", "get", "help", "how", "i", "in", "is", "it", "me", "my",
    "of", "on", "or", "please", "the", "this", "to", "with", "would", "you",
}


def tokenize(text: str) -> list[str]:
    return [token for token in TOKEN.findall(text.lower()) if len(token) > 1 and token not in STOP_WORDS]


def retrieve_tfidf(ticket_text: str, category: str, knowledge_base: list[dict], limit: int = 3) -> list[dict]:
    """Rank approved policy documents by cosine TF-IDF similarity.

    This is lexical vector retrieval, not a language model or embedding model.
    Zero-overlap queries abstain. Similarity is a ranking score, not a calibrated
    confidence or a measure that the passage semantically answers the request.
    """
    if not knowledge_base or limit < 1:
        return []
    query_counts = Counter(tokenize(ticket_text))
    if not query_counts:
        return []

    documents = []
    document_frequency = Counter()
    for doc in knowledge_base:
        # Use approved source material and its retrieval aliases only; never index
        # labels, ticket examples, or a generated reply as evidence.
        content = " ".join((doc.get("title", ""), doc.get("excerpt", ""), " ".join(doc.get("keywords", []))))
        counts = Counter(tokenize(content))
        documents.append((doc, counts))
        document_frequency.update(counts.keys())

    total_documents = len(documents)

    def weights(counts):
        return {
            term: (1.0 + math.log(count)) * (math.log((1 + total_documents) / (1 + document_frequency[term])) + 1.0)
            for term, count in counts.items()
        }

    query_weights = weights(query_counts)
    query_norm = math.sqrt(sum(value * value for value in query_weights.values()))
    ranked = []
    for doc, counts in documents:
        # Keep evidence inside the classifier's predicted policy domain. A
        # topical word elsewhere in a ticket must not pull in an unrelated rule.
        if doc.get("topic") != category:
            continue
        doc_weights = weights(counts)
        doc_norm = math.sqrt(sum(value * value for value in doc_weights.values()))
        dot = sum(value * doc_weights.get(term, 0.0) for term, value in query_weights.items())
        similarity = dot / (query_norm * doc_norm) if query_norm and doc_norm else 0.0
        if similarity <= 0:
            continue
        matched_terms = [term for term in query_weights if term in counts]
        ranked.append((similarity, doc, matched_terms))

    ranked.sort(key=lambda item: (-item[0], item[1]["id"]))
    return [
        {
            "doc_id": doc["id"],
            "title": doc["title"],
            "source_ref": doc["source_ref"],
            "excerpt": doc["excerpt"],
            "reply_fact": doc["reply_fact"],
            "topic": doc["topic"],
            "score": round(similarity, 4),
            "matched_terms": terms[:6],
        }
        for similarity, doc, terms in ranked[:limit]
    ]
