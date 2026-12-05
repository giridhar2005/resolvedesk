"""Unit tests for the TF-IDF policy retrieval baseline."""

import unittest

from retrieval import retrieve_tfidf
from server import KNOWLEDGE_BASE


class TfidfRetrievalTests(unittest.TestCase):
    def test_relevant_policy_is_ranked_first_with_traceable_terms(self):
        results = retrieve_tfidf(
            "The payment invoice shows a duplicate charge. Please check billing.",
            "billing",
            KNOWLEDGE_BASE,
        )
        self.assertTrue(results)
        self.assertEqual(results[0]["doc_id"], "policy-billing")
        self.assertGreater(results[0]["score"], 0)
        self.assertTrue(results[0]["matched_terms"])
        self.assertEqual(results[0]["reply_fact"], KNOWLEDGE_BASE[1]["reply_fact"])

    def test_retrieval_never_crosses_the_classified_policy_topic(self):
        self.assertEqual(
            retrieve_tfidf("Where is my billing receipt?", "account_access", KNOWLEDGE_BASE),
            [],
        )

    def test_query_without_usable_terms_abstains(self):
        self.assertEqual(retrieve_tfidf("How can you help me?", "general", KNOWLEDGE_BASE), [])


if __name__ == "__main__":
    unittest.main()
