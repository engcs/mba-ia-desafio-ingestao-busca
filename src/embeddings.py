import math
import os
from collections.abc import Sequence

from dotenv import load_dotenv
from langchain_core.embeddings import Embeddings
from langchain_google_genai import GoogleGenerativeAIEmbeddings

OUTPUT_DIMENSIONALITY = 1536
DOCUMENT_TASK_TYPE = "RETRIEVAL_DOCUMENT"
QUERY_TASK_TYPE = "RETRIEVAL_QUERY"
NORMALIZED_NORM_TOLERANCE = 1e-12


class EmbeddingProviderError(RuntimeError):
    """Falha sanitizada ao solicitar embeddings ao provedor."""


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
            raise EmbeddingProviderError(
                "Falha no provedor Google Gemini ao gerar embeddings de documentos "
                f"({type(error).__name__})."
            ) from None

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
            raise EmbeddingProviderError(
                "Falha no provedor Google Gemini ao gerar embedding da consulta "
                f"({type(error).__name__})."
            ) from None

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
