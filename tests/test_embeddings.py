import asyncio
import math
import os
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from google.ai.generativelanguage_v1beta.types import TaskType
from langchain_core.embeddings import Embeddings
from langchain_google_genai import GoogleGenerativeAIEmbeddings

from src.embeddings import (
    DOCUMENT_TASK_TYPE,
    NORMALIZED_NORM_TOLERANCE,
    OUTPUT_DIMENSIONALITY,
    QUERY_TASK_TYPE,
    EmbeddingProviderError,
    GeminiEmbeddings,
    estimate_gemini_embedding_tokens,
)


def vector(first: float, second: float) -> list[float]:
    return [first, second] + [0.0] * (OUTPUT_DIMENSIONALITY - 2)


class GeminiEmbeddingsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = Mock()
        with (
            patch("src.embeddings.load_dotenv"),
            patch(
                "src.embeddings.GoogleGenerativeAIEmbeddings",
                return_value=self.client,
            ),
        ):
            self.embeddings = GeminiEmbeddings(model="unit-test-model")

    def test_implements_langchain_embeddings_interface(self) -> None:
        self.assertIsInstance(self.embeddings, Embeddings)
        self.assertTrue(math.isclose(NORMALIZED_NORM_TOLERANCE, 1e-12))

    def test_token_estimate_matches_the_pinned_sdk_batching_heuristic(self) -> None:
        text = "Texto com pontuação, números 123 e espaços."

        self.assertEqual(
            estimate_gemini_embedding_tokens(text),
            2
            * len(
                GoogleGenerativeAIEmbeddings._split_by_punctuation(text)
            ),
        )

    @patch.dict(os.environ, {"GOOGLE_EMBEDDING_MODEL": "gemini-test-model"})
    @patch("src.embeddings.load_dotenv")
    @patch("src.embeddings.GoogleGenerativeAIEmbeddings")
    def test_loads_model_from_environment(
        self,
        google_embeddings: Mock,
        load_dotenv: Mock,
    ) -> None:
        GeminiEmbeddings()

        load_dotenv.assert_called_once_with()
        google_embeddings.assert_called_once_with(
            model="gemini-test-model",
            task_type=None,
        )

    def test_documents_forward_dimension_and_document_task(self) -> None:
        self.client.embed_documents.return_value = [vector(3.0, 4.0)]

        result = self.embeddings.embed_documents(["document"])

        self.client.embed_documents.assert_called_once_with(
            ["document"],
            task_type=DOCUMENT_TASK_TYPE,
            output_dimensionality=OUTPUT_DIMENSIONALITY,
        )
        self.assertEqual(result[0][:2], [0.6, 0.8])
        self.assertAlmostEqual(math.hypot(*result[0]), 1.0, delta=1e-12)

    def test_query_forwards_dimension_and_query_task(self) -> None:
        self.client.embed_query.return_value = vector(3.0, 4.0)

        result = self.embeddings.embed_query("question")

        self.client.embed_query.assert_called_once_with(
            "question",
            task_type=QUERY_TASK_TYPE,
            output_dimensionality=OUTPUT_DIMENSIONALITY,
        )
        self.assertEqual(result[:2], [0.6, 0.8])
        self.assertAlmostEqual(math.hypot(*result), 1.0, delta=1e-12)

    def test_google_document_request_contains_explicit_task_and_dimension(self) -> None:
        api = Mock()
        api.batch_embed_contents.return_value = SimpleNamespace(
            embeddings=[SimpleNamespace(values=vector(3.0, 4.0))]
        )
        google_client = GoogleGenerativeAIEmbeddings.model_construct(
            model="models/gemini-embedding-001",
            task_type=None,
            client=api,
        )

        with (
            patch("src.embeddings.load_dotenv"),
            patch(
                "src.embeddings.GoogleGenerativeAIEmbeddings",
                return_value=google_client,
            ),
        ):
            adapter = GeminiEmbeddings(model="gemini-embedding-001")
            adapter.embed_documents(["document"])

        request = api.batch_embed_contents.call_args.args[0].requests[0]
        self.assertEqual(request.task_type, TaskType.RETRIEVAL_DOCUMENT)
        self.assertEqual(request.output_dimensionality, OUTPUT_DIMENSIONALITY)

    def test_google_query_request_contains_explicit_task_and_dimension(self) -> None:
        api = Mock()
        api.embed_content.return_value = SimpleNamespace(
            embedding=SimpleNamespace(values=vector(3.0, 4.0))
        )
        google_client = GoogleGenerativeAIEmbeddings.model_construct(
            model="models/gemini-embedding-001",
            task_type=None,
            client=api,
        )

        with (
            patch("src.embeddings.load_dotenv"),
            patch(
                "src.embeddings.GoogleGenerativeAIEmbeddings",
                return_value=google_client,
            ),
        ):
            adapter = GeminiEmbeddings(model="gemini-embedding-001")
            adapter.embed_query("question")

        request = api.embed_content.call_args.args[0]
        self.assertEqual(request.task_type, TaskType.RETRIEVAL_QUERY)
        self.assertEqual(request.output_dimensionality, OUTPUT_DIMENSIONALITY)

    def test_normalization_preserves_vector_direction(self) -> None:
        self.client.embed_documents.return_value = [vector(6.0, 8.0)]

        result = self.embeddings.embed_documents(["document"])[0]

        self.assertEqual(result[:2], [0.6, 0.8])
        self.assertAlmostEqual(result[0] / result[1], 6.0 / 8.0)

    def test_document_order_is_preserved(self) -> None:
        self.client.embed_documents.return_value = [
            vector(3.0, 4.0),
            vector(5.0, 12.0),
        ]

        result = self.embeddings.embed_documents(["first", "second"])

        self.assertEqual(result[0][:2], [0.6, 0.8])
        self.assertAlmostEqual(result[1][0], 5.0 / 13.0)
        self.assertAlmostEqual(result[1][1], 12.0 / 13.0)

    def test_empty_document_list_returns_without_provider_call(self) -> None:
        self.assertEqual(self.embeddings.embed_documents([]), [])
        self.client.embed_documents.assert_not_called()

    def test_empty_query_is_rejected_without_provider_call(self) -> None:
        for query in ("", " \t\n "):
            with self.subTest(query=repr(query)):
                with self.assertRaises(ValueError):
                    self.embeddings.embed_query(query)
        self.client.embed_query.assert_not_called()

    def test_zero_vector_is_rejected(self) -> None:
        self.client.embed_documents.return_value = [
            [0.0] * OUTPUT_DIMENSIONALITY
        ]

        with self.assertRaisesRegex(ValueError, "norma zero"):
            self.embeddings.embed_documents(["document"])

    def test_non_finite_values_are_rejected(self) -> None:
        for invalid_value in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=invalid_value):
                self.client.embed_documents.return_value = [
                    vector(invalid_value, 1.0)
                ]
                with self.assertRaisesRegex(ValueError, "NaN ou infinito"):
                    self.embeddings.embed_documents(["document"])

    def test_incorrect_dimensionality_is_rejected(self) -> None:
        self.client.embed_documents.return_value = [
            [1.0] * (OUTPUT_DIMENSIONALITY - 1)
        ]

        with self.assertRaisesRegex(ValueError, "dimensões"):
            self.embeddings.embed_documents(["document"])

    def test_incorrect_embedding_count_is_rejected(self) -> None:
        self.client.embed_documents.return_value = [vector(1.0, 0.0)]

        with self.assertRaisesRegex(ValueError, "Quantidade de embeddings"):
            self.embeddings.embed_documents(["first", "second"])

    def test_document_provider_failure_logs_full_redacted_traceback(self) -> None:
        def fail_request(*args: object, **kwargs: object) -> None:
            try:
                raise ValueError("upstream status detail")
            except ValueError as cause:
                raise RuntimeError(
                    "HTTP 413; GOOGLE_API_KEY=private-test-value"
                ) from cause

        self.client.embed_documents.side_effect = fail_request

        with (
            self.assertLogs("src.embeddings", level="ERROR") as captured,
            self.assertRaises(EmbeddingProviderError) as raised,
        ):
            self.embeddings.embed_documents(["document"])

        self.assertIn("Traceback (most recent call last)", captured.output[0])
        self.assertIn("HTTP 413", captured.output[0])
        self.assertIn("upstream status detail", captured.output[0])
        self.assertIn("GOOGLE_API_KEY=[REDACTED]", captured.output[0])
        self.assertNotIn("private-test-value", captured.output[0])
        self.assertIsInstance(raised.exception.__cause__, RuntimeError)
        self.assertIsInstance(raised.exception.__cause__.__cause__, ValueError)

    def test_query_provider_failure_logs_full_redacted_traceback(self) -> None:
        self.client.embed_query.side_effect = RuntimeError(
            "HTTP 503; GOOGLE_API_KEY=private-test-value"
        )

        with (
            self.assertLogs("src.embeddings", level="ERROR") as captured,
            self.assertRaises(EmbeddingProviderError) as raised,
        ):
            self.embeddings.embed_query("question")

        self.assertIn("Traceback (most recent call last)", captured.output[0])
        self.assertIn("HTTP 503", captured.output[0])
        self.assertIn("GOOGLE_API_KEY=[REDACTED]", captured.output[0])
        self.assertNotIn("private-test-value", captured.output[0])
        self.assertIsInstance(raised.exception.__cause__, RuntimeError)

    def test_langchain_async_interface_uses_the_same_query_contract(self) -> None:
        self.client.embed_query.return_value = vector(3.0, 4.0)

        result = asyncio.run(self.embeddings.aembed_query("question"))

        self.client.embed_query.assert_called_once_with(
            "question",
            task_type=QUERY_TASK_TYPE,
            output_dimensionality=OUTPUT_DIMENSIONALITY,
        )
        self.assertEqual(result[:2], [0.6, 0.8])


if __name__ == "__main__":
    unittest.main()
