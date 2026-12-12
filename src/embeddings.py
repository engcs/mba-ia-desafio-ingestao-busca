import logging
import math
import os
import re
import traceback
from collections.abc import Sequence

from dotenv import load_dotenv
from langchain_core.embeddings import Embeddings
from langchain_google_genai import GoogleGenerativeAIEmbeddings

logger = logging.getLogger(__name__)

OUTPUT_DIMENSIONALITY = 1536
DOCUMENT_TASK_TYPE = "RETRIEVAL_DOCUMENT"
QUERY_TASK_TYPE = "RETRIEVAL_QUERY"
NORMALIZED_NORM_TOLERANCE = 1e-12

_SECRET_ASSIGNMENT_PATTERN = re.compile(
    r"(?i)((?:google_api_key|api[_ -]?key|authorization|"
    r"access[_ -]?token|refresh[_ -]?token|password|secret)\s*[=:]\s*)"
    r"""("[^"]*"|'[^']*'|[^\s,;]+)"""
)
_BEARER_TOKEN_PATTERN = re.compile(
    r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*"
)
_GOOGLE_API_KEY_PATTERN = re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b")


class EmbeddingProviderError(RuntimeError):
    """Falha ao solicitar embeddings ao provedor."""


def estimate_gemini_embedding_tokens(text: str) -> int:
    """Estima tokens com a heurística de batching do SDK Gemini fixado."""
    return 2 * len(GoogleGenerativeAIEmbeddings._split_by_punctuation(text))


def _format_provider_diagnostic(error: Exception) -> str:
    """Formata a cadeia completa de exceções, ocultando apenas credenciais."""
    diagnostic = "".join(traceback.format_exception(error))
    configured_key = os.getenv("GOOGLE_API_KEY")
    if configured_key:
        diagnostic = diagnostic.replace(configured_key, "[REDACTED]")
    diagnostic = _SECRET_ASSIGNMENT_PATTERN.sub(
        r"\1[REDACTED]",
        diagnostic,
    )
    diagnostic = _BEARER_TOKEN_PATTERN.sub("Bearer [REDACTED]", diagnostic)
    return _GOOGLE_API_KEY_PATTERN.sub("[REDACTED]", diagnostic)


def _log_provider_failure(operation: str, error: Exception) -> None:
    """Registra o traceback completo do provedor sem expor credenciais."""
    logger.error(
        "Falha no provedor Google Gemini durante %s; "
        "diagnóstico completo (credenciais redigidas):\n%s",
        operation,
        _format_provider_diagnostic(error),
    )


class GeminiEmbeddings(Embeddings):
    """Adapta o Gemini ao contrato vetorial da aplicação."""

    def __init__(
        self,
        model: str | None = None,
    ) -> None:
        load_dotenv()
        selected_model = model or os.getenv("GOOGLE_EMBEDDING_MODEL")
        if not selected_model or not selected_model.strip():
            raise ValueError(
                "Configure GOOGLE_EMBEDDING_MODEL antes de criar o adaptador."
            )
        self._client = GoogleGenerativeAIEmbeddings(
            model=selected_model.strip(),
            task_type=None,
        )

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        try:
            embeddings = self._client.embed_documents(
                texts,
                task_type=DOCUMENT_TASK_TYPE,
                output_dimensionality=OUTPUT_DIMENSIONALITY,
            )
        except Exception as error:
            _log_provider_failure("geração de embeddings de documentos", error)
            raise EmbeddingProviderError(
                "Falha no provedor Google Gemini ao gerar embeddings de documentos."
            ) from error

        try:
            embeddings = list(embeddings)
        except TypeError:
            raise ValueError(
                "O provedor não retornou uma coleção de embeddings para documentos."
            ) from None

        if len(embeddings) != len(texts):
            raise ValueError(
                "Quantidade de embeddings divergente: "
                f"esperados {len(texts)}, recebidos {len(embeddings)}."
            )

        return [
            self._normalize_vector(vector, position=index)
            for index, vector in enumerate(embeddings)
        ]

    def embed_query(self, text: str) -> list[float]:
        if not isinstance(text, str) or not text.strip():
            raise ValueError("A consulta para geração de embedding não pode ser vazia.")

        try:
            embedding = self._client.embed_query(
                text,
                task_type=QUERY_TASK_TYPE,
                output_dimensionality=OUTPUT_DIMENSIONALITY,
            )
        except Exception as error:
            _log_provider_failure("geração de embedding da consulta", error)
            raise EmbeddingProviderError(
                "Falha no provedor Google Gemini ao gerar embedding da consulta."
            ) from error

        return self._normalize_vector(embedding, position="consulta")

    @staticmethod
    def _normalize_vector(
        vector: Sequence[float],
        *,
        position: int | str,
    ) -> list[float]:
        try:
            values = [float(value) for value in vector]
        except (TypeError, ValueError, OverflowError):
            raise ValueError(
                f"Embedding na posição {position} não contém valores numéricos."
            ) from None

        if len(values) != OUTPUT_DIMENSIONALITY:
            raise ValueError(
                f"Embedding na posição {position} tem {len(values)} dimensões; "
                f"esperadas {OUTPUT_DIMENSIONALITY}."
            )

        if not all(math.isfinite(value) for value in values):
            raise ValueError(
                f"Embedding na posição {position} contém valor NaN ou infinito."
            )

        norm = math.hypot(*values)
        if not math.isfinite(norm):
            raise ValueError(
                f"Embedding na posição {position} tem norma não finita."
            )
        if norm == 0.0:
            raise ValueError(f"Embedding na posição {position} tem norma zero.")

        normalized = [value / norm for value in values]
        normalized_norm = math.hypot(*normalized)
        if not math.isclose(
            normalized_norm,
            1.0,
            rel_tol=0.0,
            abs_tol=NORMALIZED_NORM_TOLERANCE,
        ):
            raise ValueError(
                f"Embedding na posição {position} não atingiu norma unitária."
            )

        return normalized
