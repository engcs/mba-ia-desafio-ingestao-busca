import argparse
import json
import logging
import math
import os
import re
import sys
import tempfile
import time
import traceback
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from langchain_community.document_loaders import PyPDFLoader
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150
MARKDOWN_OUTPUT_DIR = Path(__file__).resolve().parent.parent / "ingest"
GOOGLE_EMBEDDING_TPM_LIMIT_ENV = "GOOGLE_EMBEDDING_TPM_LIMIT"
DEFAULT_GOOGLE_EMBEDDING_TPM_LIMIT = 25_000
GOOGLE_EMBEDDING_TPM_WINDOW_SECONDS = 60.0
GOOGLE_EMBEDDING_TPM_SAFETY_SECONDS = 1.0
GOOGLE_EMBEDDING_MAX_BATCH_SIZE = 100
logger = logging.getLogger(__name__)

REQUIRED_INGEST_ENV_VARS = (
    "PDF_PATH",
    "GOOGLE_API_KEY",
    "GOOGLE_EMBEDDING_MODEL",
    "DATABASE_URL",
    "PG_VECTOR_COLLECTION_NAME",
)
REQUIRED_SUPERVISED_ENV_VARS = (
    "PDF_PATH",
    "GOOGLE_API_KEY",
    "GOOGLE_EMBEDDING_MODEL",
)


class IngestionPreconditionError(ValueError):
    """Pré-condição ausente ou inválida para iniciar a ingestão."""


class PDFLoadError(ValueError):
    """Falha ao carregar páginas ou validar o texto extraído do PDF."""


class PDFChunkingError(ValueError):
    """Falha ao dividir o texto extraído em chunks."""


class PDFChunkValidationError(ValueError):
    """Falha ao validar a cobertura, a ordem ou os metadados dos chunks."""


class MarkdownExportError(ValueError):
    """Falha ao gerar ou salvar o Markdown da extração."""


class SupervisedIngestionError(ValueError):
    """Ingestão supervisionada interrompida ou resultado inválido."""


class EmbeddingArtifactError(ValueError):
    """Falha ao validar ou gravar o artefato local de embeddings."""


class PostgresIngestionError(RuntimeError):
    """Falha na validação, persistência ou confirmação no PostgreSQL."""


@dataclass(frozen=True)
class EmbeddingArtifact:
    source_pdf: str
    embedding: dict[str, object]
    chunks: list[Document]
    vectors: list[list[float]]


@dataclass(frozen=True)
class PostgresPreflightResult:
    database: str
    user: str
    cluster_identifier: str
    pgvector_version: str
    collection_exists: bool
    collection_embedding_count: int


@dataclass(frozen=True)
class PDFPageLoadResult:
    total_pages: int
    pages_with_text: list[Document]
    empty_page_numbers: list[int]


@dataclass(frozen=True)
class PDFInspectionResult:
    pdf_path: Path
    total_pages: int
    pages_with_text: list[Document]
    empty_page_numbers: list[int]
    markdown_path: Path


@dataclass(frozen=True)
class PDFChunkSpan:
    document: Document
    start_index: int
    end_index: int


@dataclass(frozen=True)
class PDFChunkValidationResult:
    chunks_by_page: dict[int, int]
    min_characters: int
    mean_characters: float
    max_characters: int
    omitted_whitespace_characters: int
    overlaps_by_chunk: list[int]


@dataclass(frozen=True)
class PDFChunkPreviewResult:
    inspection: PDFInspectionResult
    chunks: list[PDFChunkSpan]
    validation: PDFChunkValidationResult
    markdown_path: Path


@dataclass(frozen=True)
class PDFIngestionResult:
    total_pages: int
    pages_with_text: list[Document]
    chunks: list[Document]
    markdown_path: Path


@dataclass(frozen=True)
class AutomaticIngestionResult:
    preview: PDFChunkPreviewResult
    artifact_path: Path
    snapshot_reused: bool
    persistence: PostgresPreflightResult


def _log_postgres_failure(
    operation: str,
    error: Exception,
    database_url: str,
) -> None:
    """Registra traceback PostgreSQL completo sem incluir a URL local."""
    diagnostic = "".join(traceback.format_exception(error))
    try:
        from sqlalchemy.engine import make_url

        safe_url = make_url(database_url).render_as_string(hide_password=True)
        diagnostic = diagnostic.replace(database_url, safe_url)
    except Exception:
        diagnostic = diagnostic.replace(
            database_url,
            "[DATABASE_URL REDACTED]",
        )
    logger.error(
        "Falha PostgreSQL durante %s; diagnóstico completo "
        "(credenciais redigidas):\n%s",
        operation,
        diagnostic,
    )


def validate_ingest_preconditions() -> Path:
    """Valida configuração e caminho sem ler o PDF nem acessar serviços externos."""
    load_dotenv()

    missing = [
        name
        for name in REQUIRED_INGEST_ENV_VARS
        if not (os.getenv(name) or "").strip()
    ]
    if missing:
        raise IngestionPreconditionError(
            "Configure as variáveis necessárias à ingestão: "
            + ", ".join(missing)
        )

    get_google_embedding_tpm_limit()
    return _validate_pdf_file(os.environ["PDF_PATH"])


def validate_supervised_preconditions() -> Path:
    """Valida PDF e Gemini sem exigir configuração ou conexão com o banco."""
    load_dotenv()

    missing = [
        name
        for name in REQUIRED_SUPERVISED_ENV_VARS
        if not (os.getenv(name) or "").strip()
    ]
    if missing:
        raise IngestionPreconditionError(
            "Configure as variáveis necessárias à ingestão supervisionada: "
            + ", ".join(missing)
        )

    get_google_embedding_tpm_limit()
    return _validate_pdf_file(os.environ["PDF_PATH"])


def get_google_embedding_tpm_limit() -> int:
    """Retorna o limite local configurado ou 25 mil tokens estimados/minuto."""
    raw_limit = os.getenv(GOOGLE_EMBEDDING_TPM_LIMIT_ENV)
    if raw_limit is None or not raw_limit.strip():
        return DEFAULT_GOOGLE_EMBEDDING_TPM_LIMIT
    try:
        limit = int(raw_limit)
    except ValueError:
        raise IngestionPreconditionError(
            f"{GOOGLE_EMBEDDING_TPM_LIMIT_ENV} deve ser um inteiro positivo."
        ) from None
    if limit <= 0:
        raise IngestionPreconditionError(
            f"{GOOGLE_EMBEDDING_TPM_LIMIT_ENV} deve ser um inteiro positivo."
        )
    return limit


def validate_inspection_preconditions() -> Path:
    """Valida somente PDF_PATH; inspeção não depende de serviços externos."""
    load_dotenv()
    pdf_path = os.getenv("PDF_PATH", "")
    if not pdf_path.strip():
        raise IngestionPreconditionError(
            "Configure a variável necessária à inspeção: PDF_PATH"
        )
    return _validate_pdf_file(pdf_path)


def _validate_pdf_file(value: str) -> Path:
    pdf_path = Path(value.strip()).expanduser()
    try:
        is_file = pdf_path.is_file()
    except (OSError, RuntimeError, ValueError):
        is_file = False

    if not is_file:
        raise IngestionPreconditionError(
            "PDF_PATH deve apontar para um arquivo existente."
        )

    return pdf_path


def load_pdf_pages(pdf_path: Path) -> PDFPageLoadResult:
    """Carrega páginas, preservando metadados e descartando páginas sem texto."""
    try:
        loaded_pages = PyPDFLoader(str(pdf_path)).load()
    except Exception as error:
        raise PDFLoadError(
            f"Falha ao carregar o PDF ({type(error).__name__})."
        ) from None

    if not loaded_pages:
        raise PDFLoadError("O PDF não contém páginas.")

    pages_with_text = []
    empty_page_numbers = []
    for position, page in enumerate(loaded_pages):
        content = page.page_content
        if not isinstance(content, str):
            raise PDFLoadError(
                f"A página na posição {position} não contém texto válido."
            )
        metadata = page.metadata if isinstance(page.metadata, dict) else {}
        page_number = metadata.get("page")
        if (
            isinstance(page_number, bool)
            or not isinstance(page_number, int)
            or page_number != position
        ):
            raise PDFLoadError(
                f"A ordem das páginas é inválida na posição {position}; "
                "o metadado page deve corresponder à posição base zero."
            )

        if not content.strip():
            empty_page_numbers.append(page_number)
            continue

        source = metadata.get("source")
        if not isinstance(source, str) or not source.strip():
            raise PDFLoadError(
                f"A página na posição {position} não contém o metadado source."
            )
        pages_with_text.append(page)

    if not pages_with_text:
        raise PDFLoadError("O PDF foi carregado, mas não contém texto extraível.")

    return PDFPageLoadResult(
        total_pages=len(loaded_pages),
        pages_with_text=pages_with_text,
        empty_page_numbers=empty_page_numbers,
    )


def render_pages_markdown(pages: Sequence[Document]) -> str:
    """Organiza texto literal por página, sem interpretar sua estrutura."""
    sections = ["# Documento extraído\n"]
    for page in pages:
        text = page.page_content
        fence = _markdown_fence(text)
        sections.append(
            f"## Página {page.metadata['page'] + 1}\n\n"
            f"{fence}text\n{text}\n{fence}\n"
        )
    return "\n".join(sections)


def _markdown_fence(text: str) -> str:
    longest_fence = max((len(run) for run in re.findall(r"`+", text)), default=0)
    return "`" * max(3, longest_fence + 1)


def _write_markdown(markdown_path: Path, render: Callable[[], str]) -> Path:
    created_output = False

    def remove_created_output() -> None:
        if created_output:
            try:
                markdown_path.unlink(missing_ok=True)
            except OSError:
                pass

    try:
        content = render().encode("utf-8")
        markdown_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with markdown_path.open("xb") as output:
                created_output = True
                output.write(content)
        except FileExistsError:
            if markdown_path.read_bytes() != content:
                raise MarkdownExportError(
                    "O arquivo Markdown de destino já existe com conteúdo diferente; "
                    "nenhum arquivo foi sobrescrito."
                ) from None
        if markdown_path.read_bytes() != content:
            raise MarkdownExportError(
                "O Markdown salvo não corresponde ao conteúdo desta execução."
            )
    except MarkdownExportError:
        remove_created_output()
        raise
    except Exception as error:
        remove_created_output()
        raise MarkdownExportError(
            f"Falha ao gerar o Markdown ({type(error).__name__})."
        ) from None
    return markdown_path


def export_pages_markdown(pdf_path: Path, pages: Sequence[Document]) -> Path:
    """Cria o Markdown da extração sem sobrescrever conteúdo divergente."""
    markdown_path = MARKDOWN_OUTPUT_DIR / f"{pdf_path.stem}.md"
    return _write_markdown(
        markdown_path,
        lambda: render_pages_markdown(pages),
    )


def _split_pdf_pages(
    pages: Sequence[Document],
    *,
    capture_offsets: bool,
) -> list[tuple[Document, int | None]]:
    """Executa a divisão comum, capturando offsets somente quando solicitados."""
    try:
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=CHUNK_SIZE,
            chunk_overlap=CHUNK_OVERLAP,
            add_start_index=capture_offsets,
        )
        chunks: list[tuple[Document, int | None]] = []
        for page in pages:
            for chunk in splitter.split_documents([page]):
                start_index = (
                    chunk.metadata.pop("start_index", None)
                    if capture_offsets
                    else None
                )
                if capture_offsets and (
                    isinstance(start_index, bool)
                    or not isinstance(start_index, int)
                ):
                    raise PDFChunkingError(
                        "O splitter não retornou a posição inicial de um chunk."
                    )
                chunk.metadata["chunk_index"] = len(chunks)
                chunks.append((chunk, start_index))
    except PDFChunkingError:
        raise
    except Exception as error:
        raise PDFChunkingError(
            f"Falha ao dividir o texto do PDF ({type(error).__name__})."
        ) from None

    return chunks


def chunk_pdf_pages_with_spans(
    pages: Sequence[Document],
) -> list[PDFChunkSpan]:
    """Divide páginas e associa cada chunk ao intervalo de texto de origem."""
    chunks_with_offsets = _split_pdf_pages(pages, capture_offsets=True)
    spans = []
    for chunk, start_index in chunks_with_offsets:
        if start_index is None:
            raise PDFChunkingError(
                "O splitter não retornou a posição inicial de um chunk."
            )
        spans.append(
            PDFChunkSpan(
                document=chunk,
                start_index=start_index,
                end_index=start_index + len(chunk.page_content),
            )
        )
    return spans


def chunk_pdf_pages(pages: Sequence[Document]) -> list[Document]:
    """Divide cada página e atribui índice global sem persistir offsets."""
    return [
        chunk
        for chunk, _ in _split_pdf_pages(pages, capture_offsets=False)
    ]


def validate_pdf_chunk_spans(
    pages: Sequence[Document],
    chunks: Sequence[PDFChunkSpan],
) -> PDFChunkValidationResult:
    """Valida os chunks contra intervalos exatos das páginas de origem."""
    if not chunks:
        raise PDFChunkValidationError("A divisão não gerou chunks.")

    pages_by_number: dict[int, Document] = {}
    page_positions: dict[int, int] = {}
    for position, page in enumerate(pages):
        page_number = page.metadata.get("page")
        if (
            isinstance(page_number, bool)
            or not isinstance(page_number, int)
            or page_number in pages_by_number
        ):
            raise PDFChunkValidationError(
                "As páginas fornecidas para validar os chunks têm "
                "metadados page inválidos ou repetidos."
            )
        pages_by_number[page_number] = page
        page_positions[page_number] = position

    chunks_by_page: dict[int, int] = {}
    covered_by_page = {
        page_number: bytearray(len(page.page_content))
        for page_number, page in pages_by_number.items()
    }
    overlaps_by_chunk: list[int] = []
    previous_page_number: int | None = None
    previous_page_position = -1
    previous_start_index = -1
    previous_end_index = -1
    omitted_whitespace_characters = 0

    for expected_index, chunk_span in enumerate(chunks):
        chunk = chunk_span.document
        metadata = chunk.metadata
        page_number = metadata.get("page")
        if (
            isinstance(page_number, bool)
            or not isinstance(page_number, int)
            or page_number not in pages_by_number
        ):
            raise PDFChunkValidationError(
                f"O chunk {expected_index} referencia uma página inexistente."
            )

        start_index = chunk_span.start_index
        end_index = chunk_span.end_index
        if (
            isinstance(start_index, bool)
            or not isinstance(start_index, int)
            or isinstance(end_index, bool)
            or not isinstance(end_index, int)
        ):
            raise PDFChunkValidationError(
                f"Os offsets do chunk {expected_index} não são inteiros."
            )

        page_position = page_positions[page_number]
        if page_position < previous_page_position:
            raise PDFChunkValidationError(
                f"A ordem das páginas retrocede no chunk {expected_index}."
            )
        if (
            page_number == previous_page_number
            and chunk_span.start_index < previous_start_index
        ):
            raise PDFChunkValidationError(
                f"A ordem dos offsets retrocede no chunk {expected_index}."
            )

        expected_chunk_index = metadata.get("chunk_index")
        if (
            isinstance(expected_chunk_index, bool)
            or not isinstance(expected_chunk_index, int)
            or expected_chunk_index != expected_index
        ):
            raise PDFChunkValidationError(
                f"O índice global do chunk {expected_index} é inválido."
            )

        page = pages_by_number[page_number]
        if metadata.get("source") != page.metadata.get("source"):
            raise PDFChunkValidationError(
                f"A origem do chunk {expected_index} não corresponde à página."
            )
        if not isinstance(chunk.page_content, str) or not chunk.page_content.strip():
            raise PDFChunkValidationError(
                f"O chunk {expected_index} está vazio."
            )
        if len(chunk.page_content) > CHUNK_SIZE:
            raise PDFChunkValidationError(
                f"O chunk {expected_index} excede {CHUNK_SIZE} caracteres."
            )

        if (
            start_index < 0
            or end_index <= start_index
            or end_index > len(page.page_content)
            or end_index - start_index != len(chunk.page_content)
            or page.page_content[start_index:end_index] != chunk.page_content
        ):
            raise PDFChunkValidationError(
                f"O conteúdo ou o intervalo do chunk {expected_index} "
                "não corresponde ao texto da página de origem."
            )

        if page_number == previous_page_number:
            overlaps_by_chunk.append(
                max(0, previous_end_index - start_index)
            )
        else:
            overlaps_by_chunk.append(0)
            previous_start_index = -1

        for covered_index in range(start_index, end_index):
            covered_by_page[page_number][covered_index] = 1

        chunks_by_page[page_number] = chunks_by_page.get(page_number, 0) + 1
        previous_page_number = page_number
        previous_page_position = page_position
        previous_start_index = start_index
        previous_end_index = end_index

    for page_number, page in pages_by_number.items():
        if page_number not in chunks_by_page:
            raise PDFChunkValidationError(
                f"A página {page_number} não foi representada por nenhum chunk."
            )
        for character, covered in zip(
            page.page_content,
            covered_by_page[page_number],
            strict=True,
        ):
            if not covered:
                if not character.isspace():
                    raise PDFChunkValidationError(
                        f"Há conteúdo não branco da página {page_number} "
                        "sem cobertura nos chunks."
                    )
                omitted_whitespace_characters += 1

    lengths = [len(chunk.document.page_content) for chunk in chunks]
    return PDFChunkValidationResult(
        chunks_by_page=chunks_by_page,
        min_characters=min(lengths),
        mean_characters=sum(lengths) / len(lengths),
        max_characters=max(lengths),
        omitted_whitespace_characters=omitted_whitespace_characters,
        overlaps_by_chunk=overlaps_by_chunk,
    )


def render_chunks_markdown(
    pages: Sequence[Document],
    chunks: Sequence[PDFChunkSpan],
) -> str:
    """Renderiza chunks integrais e diagnósticos, sem alterar seu conteúdo."""
    validation = validate_pdf_chunk_spans(pages, chunks)
    sections = [
        "# Prévia dos chunks\n",
        "> Artefato de inspeção. Cabeçalhos, métricas e cercas Markdown "
        "não fazem parte do texto dos chunks nem dos embeddings.\n",
        "## Resumo\n",
        f"- Páginas com texto: {len(pages)}",
        f"- Chunks: {len(chunks)}",
        f"- Limites configurados: {CHUNK_SIZE} caracteres; "
        f"overlap configurado de {CHUNK_OVERLAP}",
        f"- Comprimento dos chunks: mínimo {validation.min_characters}, "
        f"média {validation.mean_characters:.1f}, "
        f"máximo {validation.max_characters} caracteres",
        f"- Espaços em branco sem cobertura após a divisão: "
        f"{validation.omitted_whitespace_characters}",
        "",
        "## Chunks por página\n",
        "| Página (base um) | `page` (base zero) | Chunks |",
        "| ---: | ---: | ---: |",
    ]
    for page in pages:
        page_number = page.metadata["page"]
        sections.append(
            f"| {page_number + 1} | {page_number} | "
            f"{validation.chunks_by_page[page_number]} |"
        )

    sections.extend(["", "## Conteúdo integral dos chunks\n"])
    for chunk_number, chunk_span in enumerate(chunks):
        chunk = chunk_span.document
        page_number = chunk.metadata["page"]
        overlap = validation.overlaps_by_chunk[chunk_number]
        text = chunk.page_content
        fence = _markdown_fence(text)
        sections.append(
            f"### Chunk {chunk.metadata['chunk_index']} — página "
            f"{page_number + 1} (`page={page_number}`)\n\n"
            f"- Caracteres: {len(text)}\n"
            f"- Intervalo na página: "
            f"`[{chunk_span.start_index}, {chunk_span.end_index})` "
            "(base zero; fim exclusivo)\n"
            f"- Overlap efetivo com o chunk anterior da página: "
            f"{overlap} caracteres\n\n"
            f"{fence}text\n{text}\n{fence}\n"
        )
    return "\n".join(sections)


def export_chunks_markdown(
    pdf_path: Path,
    pages: Sequence[Document],
    chunks: Sequence[PDFChunkSpan],
) -> Path:
    """Grava a prévia dos chunks sem sobrescrever conteúdo divergente."""
    markdown_path = MARKDOWN_OUTPUT_DIR / f"{pdf_path.stem}.chunks.md"
    return _write_markdown(
        markdown_path,
        lambda: render_chunks_markdown(pages, chunks),
    )


def export_embeddings_json(
    preview: PDFChunkPreviewResult,
    vectors: Sequence[Sequence[float]],
    *,
    model: str,
    token_budget_per_minute: int,
) -> Path:
    """Grava chunks e embeddings validados em um JSON novo, sem sobrescrever."""
    if __package__:
        from .embeddings import DOCUMENT_TASK_TYPE, OUTPUT_DIMENSIONALITY
    else:
        from embeddings import DOCUMENT_TASK_TYPE, OUTPUT_DIMENSIONALITY

    if len(vectors) != len(preview.chunks):
        raise EmbeddingArtifactError(
            "A quantidade de embeddings não corresponde à quantidade de chunks."
        )

    validated_vectors: list[list[float]] = []
    for index, vector in enumerate(vectors):
        try:
            values = [float(value) for value in vector]
        except (TypeError, ValueError, OverflowError):
            raise EmbeddingArtifactError(
                f"O embedding {index} contém valores não numéricos."
            ) from None
        if len(values) != OUTPUT_DIMENSIONALITY:
            raise EmbeddingArtifactError(
                f"O embedding {index} tem {len(values)} dimensões; "
                f"esperadas {OUTPUT_DIMENSIONALITY}."
            )
        if not all(math.isfinite(value) for value in values):
            raise EmbeddingArtifactError(
                f"O embedding {index} contém valor não finito."
            )
        if not math.isclose(
            math.hypot(*values),
            1.0,
            rel_tol=0.0,
            abs_tol=1e-12,
        ):
            raise EmbeddingArtifactError(
                f"O embedding {index} não está normalizado em L2."
            )
        validated_vectors.append(values)

    generated_at = datetime.now(timezone.utc)
    timestamp = generated_at.strftime("%Y%m%dT%H%M%S.%fZ")
    artifact_path = (
        MARKDOWN_OUTPUT_DIR
        / f"{preview.inspection.pdf_path.stem}.embeddings.{timestamp}.json"
    )
    payload = {
        "schema_version": 1,
        "generated_at_utc": generated_at.isoformat(
            timespec="microseconds"
        ).replace("+00:00", "Z"),
        "source_pdf": preview.inspection.pdf_path.name,
        "embedding": {
            "model": model,
            "dimension": OUTPUT_DIMENSIONALITY,
            "task_type": DOCUMENT_TASK_TYPE,
            "normalization": "L2",
        },
        "token_budget_per_minute": token_budget_per_minute,
        "chunking": {
            "chunk_size": CHUNK_SIZE,
            "chunk_overlap": CHUNK_OVERLAP,
        },
        "chunk_count": len(preview.chunks),
        "chunks": [
            {
                "text": chunk.document.page_content,
                "metadata": dict(chunk.document.metadata),
                "embedding": vector,
            }
            for chunk, vector in zip(
                preview.chunks,
                validated_vectors,
                strict=True,
            )
        ],
    }

    temporary_path: Path | None = None
    try:
        MARKDOWN_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        if artifact_path.exists():
            raise EmbeddingArtifactError(
                "O artefato de embeddings com este timestamp já existe; "
                "nenhum arquivo foi sobrescrito."
            )
        serialized = json.dumps(
            payload,
            ensure_ascii=False,
            allow_nan=False,
            indent=2,
        ) + "\n"
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=MARKDOWN_OUTPUT_DIR,
            prefix=f".{artifact_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            temporary_file.write(serialized)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())
        temporary_path.rename(artifact_path)
    except EmbeddingArtifactError:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        raise
    except Exception as error:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        raise EmbeddingArtifactError(
            "Falha ao gravar o artefato de embeddings "
            f"({type(error).__name__})."
        ) from None

    return artifact_path


def load_embeddings_json(artifact_path: Path) -> EmbeddingArtifact:
    """Carrega e valida snapshot local sem acessar provedores ou o banco."""
    if __package__:
        from .embeddings import DOCUMENT_TASK_TYPE, OUTPUT_DIMENSIONALITY
    else:
        from embeddings import DOCUMENT_TASK_TYPE, OUTPUT_DIMENSIONALITY

    try:
        payload = json.loads(artifact_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise EmbeddingArtifactError(
            "Não foi possível ler o JSON do snapshot de embeddings."
        ) from None

    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise EmbeddingArtifactError(
            "Versão ou estrutura do snapshot de embeddings inválida."
        )

    source_pdf = payload.get("source_pdf")
    embedding = payload.get("embedding")
    chunks_payload = payload.get("chunks")
    chunk_count = payload.get("chunk_count")
    if (
        not isinstance(source_pdf, str)
        or not source_pdf.strip()
        or not isinstance(embedding, dict)
        or not isinstance(chunks_payload, list)
        or not chunks_payload
        or isinstance(chunk_count, bool)
        or not isinstance(chunk_count, int)
        or chunk_count != len(chunks_payload)
    ):
        raise EmbeddingArtifactError(
            "Contagem ou estrutura dos chunks do snapshot inválida."
        )

    model = embedding.get("model")
    if (
        not isinstance(model, str)
        or not model.strip()
        or embedding.get("dimension") != OUTPUT_DIMENSIONALITY
        or embedding.get("task_type") != DOCUMENT_TASK_TYPE
        or embedding.get("normalization") != "L2"
    ):
        raise EmbeddingArtifactError(
            "Configuração vetorial do snapshot incompatível."
        )

    documents: list[Document] = []
    vectors: list[list[float]] = []
    for index, chunk in enumerate(chunks_payload):
        if not isinstance(chunk, dict):
            raise EmbeddingArtifactError(
                f"O chunk {index} tem estrutura inválida."
            )
        text = chunk.get("text")
        metadata = chunk.get("metadata")
        vector = chunk.get("embedding")
        if (
            not isinstance(text, str)
            or not text.strip()
            or not isinstance(metadata, dict)
            or not isinstance(metadata.get("source"), str)
            or not metadata["source"].strip()
            or isinstance(metadata.get("page"), bool)
            or not isinstance(metadata.get("page"), int)
            or metadata["page"] < 0
            or isinstance(metadata.get("chunk_index"), bool)
            or not isinstance(metadata.get("chunk_index"), int)
            or metadata.get("chunk_index") != index
            or not isinstance(vector, list)
        ):
            raise EmbeddingArtifactError(
                f"O chunk {index} tem texto, metadados ou ordem inválidos."
            )
        try:
            values = [float(value) for value in vector]
        except (TypeError, ValueError, OverflowError):
            raise EmbeddingArtifactError(
                f"O embedding {index} contém valores não numéricos."
            ) from None
        if len(values) != OUTPUT_DIMENSIONALITY:
            raise EmbeddingArtifactError(
                f"O embedding {index} tem dimensão incompatível."
            )
        if not all(math.isfinite(value) for value in values):
            raise EmbeddingArtifactError(
                f"O embedding {index} contém valor não finito."
            )
        if not math.isclose(
            math.hypot(*values), 1.0, rel_tol=0.0, abs_tol=1e-12
        ):
            raise EmbeddingArtifactError(
                f"O embedding {index} não está normalizado em L2."
            )
        documents.append(Document(page_content=text, metadata=dict(metadata)))
        vectors.append(values)

    return EmbeddingArtifact(
        source_pdf=source_pdf,
        embedding=dict(embedding),
        chunks=documents,
        vectors=vectors,
    )


def preflight_postgres_collection(
    database_url: str,
    collection_name: str,
) -> PostgresPreflightResult:
    """Inspeciona banco e collection em transação estritamente somente leitura."""
    from sqlalchemy import create_engine, text

    if not database_url.strip() or not collection_name.strip():
        raise PostgresIngestionError(
            "Configure DATABASE_URL e PG_VECTOR_COLLECTION_NAME."
        )

    engine = None
    try:
        engine = create_engine(
            database_url,
            connect_args={"connect_timeout": 5},
        )
        with engine.connect() as connection:
            with connection.begin():
                connection.execute(text("SET TRANSACTION READ ONLY"))
                database, user, cluster_identifier = connection.execute(
                    text(
                        "SELECT current_database(), current_user, "
                        "system_identifier::text FROM pg_control_system()"
                    )
                ).one()
                if database != "rag":
                    raise PostgresIngestionError(
                        "A URL configurada não aponta para o banco do projeto."
                    )

                pgvector_version = connection.execute(
                    text(
                        "SELECT extversion FROM pg_extension "
                        "WHERE extname = 'vector'"
                    )
                ).scalar_one_or_none()
                if pgvector_version is None:
                    raise PostgresIngestionError(
                        "A extensão pgvector não está instalada no banco."
                    )

                collection_table, embedding_table = connection.execute(
                    text(
                        "SELECT to_regclass('public.langchain_pg_collection'), "
                        "to_regclass('public.langchain_pg_embedding')"
                    )
                ).one()
                if (collection_table is None) != (embedding_table is None):
                    raise PostgresIngestionError(
                        "O schema PGVector está incompleto; persistência bloqueada."
                    )
                if collection_table is None:
                    return PostgresPreflightResult(
                        database=database,
                        user=user,
                        cluster_identifier=cluster_identifier,
                        pgvector_version=pgvector_version,
                        collection_exists=False,
                        collection_embedding_count=0,
                    )

                vector_type, metadata_type = connection.execute(
                    text(
                        "SELECT "
                        "(SELECT format_type(a.atttypid, a.atttypmod) "
                        "FROM pg_attribute a "
                        "WHERE a.attrelid = 'public.langchain_pg_embedding'::regclass "
                        "AND a.attname = 'embedding' AND NOT a.attisdropped), "
                        "(SELECT format_type(a.atttypid, a.atttypmod) "
                        "FROM pg_attribute a "
                        "WHERE a.attrelid = 'public.langchain_pg_embedding'::regclass "
                        "AND a.attname = 'cmetadata' AND NOT a.attisdropped)"
                    )
                ).one()
                if vector_type != "vector(1536)" or metadata_type != "jsonb":
                    raise PostgresIngestionError(
                        "O schema PGVector não corresponde ao contrato "
                        "vector(1536)/jsonb."
                    )

                collection_ids = connection.execute(
                    text(
                        "SELECT uuid::text FROM public.langchain_pg_collection "
                        "WHERE name = :collection_name"
                    ),
                    {"collection_name": collection_name},
                ).scalars().all()
                if len(collection_ids) > 1:
                    raise PostgresIngestionError(
                        "O nome da collection não é único no schema esperado."
                    )
                if not collection_ids:
                    return PostgresPreflightResult(
                        database=database,
                        user=user,
                        cluster_identifier=cluster_identifier,
                        pgvector_version=pgvector_version,
                        collection_exists=False,
                        collection_embedding_count=0,
                    )
                count = connection.execute(
                    text(
                        "SELECT count(*) FROM public.langchain_pg_embedding "
                        "WHERE collection_id = CAST(:collection_id AS uuid)"
                    ),
                    {"collection_id": collection_ids[0]},
                ).scalar_one()
                return PostgresPreflightResult(
                    database=database,
                    user=user,
                    cluster_identifier=cluster_identifier,
                    pgvector_version=pgvector_version,
                    collection_exists=True,
                    collection_embedding_count=count,
                )
    except PostgresIngestionError:
        raise
    except Exception as error:
        _log_postgres_failure("pré-verificação da collection", error, database_url)
        raise PostgresIngestionError(
            "Falha na pré-verificação PostgreSQL "
            f"({type(error).__name__}); nenhuma collection foi alterada."
        ) from None
    finally:
        if engine is not None:
            engine.dispose()


def persist_snapshot_to_postgres(
    artifact: EmbeddingArtifact,
    *,
    database_url: str,
    collection_name: str,
    embedding_function: Embeddings | None = None,
) -> PostgresPreflightResult:
    """Substitui a collection configurada pelos dados do snapshot validado."""
    if __package__:
        from .embeddings import OUTPUT_DIMENSIONALITY, GeminiEmbeddings
    else:
        from embeddings import OUTPUT_DIMENSIONALITY, GeminiEmbeddings

    from langchain_postgres.vectorstores import DistanceStrategy, PGVector
    from sqlalchemy import create_engine, text

    if not collection_name.strip():
        raise PostgresIngestionError(
            "PG_VECTOR_COLLECTION_NAME precisa identificar a collection do projeto."
        )
    if artifact.embedding.get("dimension") != OUTPUT_DIMENSIONALITY:
        raise PostgresIngestionError(
            "A dimensão do snapshot não corresponde ao contrato vetorial."
        )

    before = preflight_postgres_collection(database_url, collection_name)
    active_embeddings = embedding_function or GeminiEmbeddings(
        model=str(artifact.embedding["model"])
    )
    store = None
    try:
        text_embeddings = [
            (document.page_content, vector)
            for document, vector in zip(
                artifact.chunks,
                artifact.vectors,
                strict=True,
            )
        ]
        store = PGVector.from_embeddings(
            text_embeddings=text_embeddings,
            embedding=active_embeddings,
            metadatas=[dict(document.metadata) for document in artifact.chunks],
            collection_name=collection_name,
            distance_strategy=DistanceStrategy.COSINE,
            pre_delete_collection=True,
            connection=database_url,
            embedding_length=OUTPUT_DIMENSIONALITY,
            create_extension=False,
            use_jsonb=True,
        )

        engine = create_engine(
            database_url,
            connect_args={"connect_timeout": 5},
        )
        try:
            with engine.connect() as connection:
                with connection.begin():
                    connection.execute(text("SET TRANSACTION READ ONLY"))
                    rows = connection.execute(
                        text(
                            "SELECT e.document, e.cmetadata, "
                            "vector_dims(e.embedding), e.embedding::text "
                            "FROM public.langchain_pg_embedding e "
                            "JOIN public.langchain_pg_collection c "
                            "ON c.uuid = e.collection_id "
                            "WHERE c.name = :collection_name "
                            "ORDER BY (e.cmetadata->>'chunk_index')::integer"
                        ),
                        {"collection_name": collection_name},
                    ).all()
        finally:
            engine.dispose()

        if len(rows) != len(artifact.chunks):
            raise PostgresIngestionError(
                "A quantidade persistida diverge do snapshot: "
                f"esperados {len(artifact.chunks)}, encontrados {len(rows)}."
            )
        for index, (row, document, expected_vector) in enumerate(
            zip(rows, artifact.chunks, artifact.vectors, strict=True)
        ):
            if (
                row[0] != document.page_content
                or row[1] != document.metadata
                or row[2] != OUTPUT_DIMENSIONALITY
            ):
                raise PostgresIngestionError(
                    f"A verificação da persistência divergiu no chunk {index}."
                )
            try:
                stored_vector = [
                    float(value)
                    for value in row[3].strip("[]").split(",")
                ]
            except (AttributeError, TypeError, ValueError):
                raise PostgresIngestionError(
                    f"O vetor persistido do chunk {index} não pôde ser lido."
                ) from None
            if len(stored_vector) != len(expected_vector) or any(
                not math.isclose(
                    actual,
                    expected,
                    rel_tol=0.0,
                    abs_tol=1e-6,
                )
                for actual, expected in zip(
                    stored_vector,
                    expected_vector,
                    strict=True,
                )
            ):
                raise PostgresIngestionError(
                    f"O vetor persistido divergiu do snapshot no chunk {index}."
                )

        return PostgresPreflightResult(
            database=before.database,
            user=before.user,
            cluster_identifier=before.cluster_identifier,
            pgvector_version=before.pgvector_version,
            collection_exists=True,
            collection_embedding_count=len(rows),
        )
    except PostgresIngestionError:
        raise
    except Exception as error:
        _log_postgres_failure("persistência do snapshot", error, database_url)
        raise PostgresIngestionError(
            "Falha ao substituir ou confirmar a collection configurada "
            f"({type(error).__name__}). A exclusão e a carga não são atômicas."
        ) from None
    finally:
        if store is not None and getattr(store, "_engine", None) is not None:
            store._engine.dispose()


def validate_snapshot_persistence_preconditions(
    artifact: EmbeddingArtifact,
) -> tuple[str, str]:
    """Valida configuração local sem expor valores de credenciais."""
    load_dotenv()
    required = (
        "DATABASE_URL",
        "PG_VECTOR_COLLECTION_NAME",
        "GOOGLE_API_KEY",
        "GOOGLE_EMBEDDING_MODEL",
    )
    missing = [name for name in required if not (os.getenv(name) or "").strip()]
    if missing:
        raise PostgresIngestionError(
            "Configure as variáveis necessárias: " + ", ".join(missing) + "."
        )
    configured_model = os.environ["GOOGLE_EMBEDDING_MODEL"].strip()
    if configured_model != artifact.embedding.get("model"):
        raise PostgresIngestionError(
            "O modelo configurado difere do modelo gravado no snapshot."
        )
    return (
        os.environ["DATABASE_URL"].strip(),
        os.environ["PG_VECTOR_COLLECTION_NAME"].strip(),
    )


def run_snapshot_persistence(artifact_path: Path) -> PostgresPreflightResult:
    """Mostra o alcance, confirma a substituição e persiste o snapshot."""
    artifact = load_embeddings_json(artifact_path)
    database_url, collection_name = validate_snapshot_persistence_preconditions(
        artifact
    )
    before = preflight_postgres_collection(database_url, collection_name)
    print(
        f"Destino validado: banco {before.database}, "
        f"cluster {before.cluster_identifier}, pgvector "
        f"{before.pgvector_version}."
    )
    if before.collection_exists:
        print(
            "A collection configurada será substituída integralmente; "
            f"seus {before.collection_embedding_count} embeddings atuais "
            "serão removidos."
        )
    else:
        print("A collection configurada ainda não existe.")
    print(
        f"O snapshot contém {len(artifact.chunks)} chunks. "
        "Nenhuma outra collection ou volume será alterado."
    )
    if not sys.stdin.isatty():
        raise PostgresIngestionError(
            "A substituição da collection exige confirmação em terminal."
        )
    while True:
        try:
            answer = input(
                "Confirma substituir somente a collection configurada? [S/N] "
            )
        except (EOFError, KeyboardInterrupt):
            raise PostgresIngestionError(
                "Confirmação cancelada ou ausente; nenhuma collection foi alterada."
            ) from None
        response = answer.strip().casefold()
        if response == "n":
            raise PostgresIngestionError(
                "Substituição recusada; nenhuma collection foi alterada."
            )
        if response == "s":
            break
        print("Resposta inválida; informe S ou N.")

    return persist_snapshot_to_postgres(
        artifact,
        database_url=database_url,
        collection_name=collection_name,
    )


def preview_pdf_chunks() -> PDFChunkPreviewResult:
    """Gera e valida chunks localmente, sem embeddings ou persistência."""
    inspection = inspect_pdf()
    chunks = chunk_pdf_pages_with_spans(inspection.pages_with_text)
    validation = validate_pdf_chunk_spans(inspection.pages_with_text, chunks)
    markdown_path = export_chunks_markdown(
        inspection.pdf_path,
        inspection.pages_with_text,
        chunks,
    )
    return PDFChunkPreviewResult(
        inspection=inspection,
        chunks=chunks,
        validation=validation,
        markdown_path=markdown_path,
    )


def ingest_pdf() -> PDFIngestionResult:
    """Valida, extrai, gera Markdown e divide, sem embeddings ou banco."""
    pdf_path = validate_ingest_preconditions()
    page_result = load_pdf_pages(pdf_path)
    markdown_path = export_pages_markdown(pdf_path, page_result.pages_with_text)
    chunks = chunk_pdf_pages(page_result.pages_with_text)
    if not chunks:
        raise PDFChunkingError("A divisão do PDF não gerou chunks.")

    return PDFIngestionResult(
        total_pages=page_result.total_pages,
        pages_with_text=page_result.pages_with_text,
        chunks=chunks,
        markdown_path=markdown_path,
    )


def inspect_pdf() -> PDFInspectionResult:
    """Executa o modo de inspeção e encerra antes de fragmentar ou integrar."""
    pdf_path = validate_inspection_preconditions()
    page_result = load_pdf_pages(pdf_path)
    markdown_path = export_pages_markdown(pdf_path, page_result.pages_with_text)
    return PDFInspectionResult(
        pdf_path=pdf_path,
        total_pages=page_result.total_pages,
        pages_with_text=page_result.pages_with_text,
        empty_page_numbers=page_result.empty_page_numbers,
        markdown_path=markdown_path,
    )


def simulate_document_embeddings(texts: list[str]) -> list[list[float]]:
    """Retorna vetores fictícios, sem significado semântico ou serviços externos."""
    return [[1.0, 0.0] for _ in texts]


def _approve_supervised_chunks(prompt: str) -> None:
    """Solicita confirmação antes de criar ou chamar qualquer provedor."""
    if not sys.stdin.isatty():
        raise SupervisedIngestionError("É necessário um terminal interativo.")
    while True:
        try:
            answer = input(prompt)
        except (EOFError, KeyboardInterrupt):
            raise SupervisedIngestionError(
                "Confirmação cancelada ou ausente."
            ) from None
        response = answer.strip().casefold()
        if response == "n":
            raise SupervisedIngestionError("Chunks não aprovados.")
        if response == "s":
            break
        print("Resposta inválida; informe S ou N.")


def _batch_texts_by_token_budget(
    texts: Sequence[str],
    token_budget: int,
    token_estimator: Callable[[str], int],
) -> list[tuple[list[str], int]]:
    """Agrupa textos sem ultrapassar o orçamento estimado de uma janela."""
    if token_budget <= 0:
        raise SupervisedIngestionError(
            f"{GOOGLE_EMBEDDING_TPM_LIMIT_ENV} deve ser positivo."
        )

    batches: list[tuple[list[str], int]] = []
    current_texts: list[str] = []
    current_tokens = 0
    for index, text in enumerate(texts):
        estimated_tokens = token_estimator(text)
        if (
            isinstance(estimated_tokens, bool)
            or not isinstance(estimated_tokens, int)
            or estimated_tokens < 0
        ):
            raise SupervisedIngestionError(
                "A estimativa local de tokens retornou um valor inválido."
            )
        if estimated_tokens > token_budget:
            raise SupervisedIngestionError(
                f"O chunk {index} excede o orçamento configurado de "
                f"{token_budget} tokens estimados por minuto."
            )

        if current_texts and (
            current_tokens + estimated_tokens > token_budget
            or len(current_texts) >= GOOGLE_EMBEDDING_MAX_BATCH_SIZE
        ):
            batches.append((current_texts, current_tokens))
            current_texts = []
            current_tokens = 0

        current_texts.append(text)
        current_tokens += estimated_tokens

    if current_texts:
        batches.append((current_texts, current_tokens))
    return batches


class _RollingTokenBudget:
    """Limita envios sequenciais usando estimativas numa janela móvel."""

    def __init__(
        self,
        tokens_per_minute: int,
        *,
        clock: Callable[[], float] | None = None,
        sleeper: Callable[[float], None] | None = None,
    ) -> None:
        self._tokens_per_minute = tokens_per_minute
        self._clock = clock or time.monotonic
        self._sleeper = sleeper or time.sleep
        self._window_seconds = (
            GOOGLE_EMBEDDING_TPM_WINDOW_SECONDS
            + GOOGLE_EMBEDDING_TPM_SAFETY_SECONDS
        )
        self._completed_batches: deque[tuple[float, int]] = deque()

    def wait_for_capacity(self, estimated_tokens: int) -> None:
        """Espera até que o próximo grupo caiba no orçamento da janela."""
        while True:
            now = self._clock()
            while (
                self._completed_batches
                and now - self._completed_batches[0][0] >= self._window_seconds
            ):
                self._completed_batches.popleft()

            used_tokens = sum(
                token_count
                for _, token_count in self._completed_batches
            )
            if used_tokens + estimated_tokens <= self._tokens_per_minute:
                return

            earliest_completion = self._completed_batches[0][0]
            wait_seconds = max(
                earliest_completion + self._window_seconds - now,
                0.0,
            )
            print(
                "Limite local de embeddings: aguardando "
                f"{wait_seconds:.1f}s para manter o envio abaixo de "
                f"{self._tokens_per_minute} tokens estimados por minuto."
            )
            self._sleeper(wait_seconds)

    def record_completed_batch(self, estimated_tokens: int) -> None:
        """Reserva conservadoramente o uso após a chamada do provedor."""
        self._completed_batches.append((self._clock(), estimated_tokens))


def embed_approved_chunks(
    preview: PDFChunkPreviewResult,
    provider_factory: Callable[[], Embeddings],
    *,
    approval_target: str = "provedor",
    token_budget_per_minute: int | None = None,
    token_estimator: Callable[[str], int] | None = None,
    require_approval: bool = True,
    wait_for_tpm_window: bool = True,
    clock: Callable[[], float] | None = None,
    sleeper: Callable[[float], None] | None = None,
) -> list[list[float]]:
    """Gera vetores após aprovação; permite pular espera em testes simulados."""
    texts = [span.document.page_content for span in preview.chunks]
    batches: list[tuple[list[str], int]] | None = None
    if token_budget_per_minute is not None:
        if token_estimator is None:
            raise ValueError(
                "É necessário fornecer uma estimativa local de tokens."
            )
        batches = _batch_texts_by_token_budget(
            texts,
            token_budget_per_minute,
            token_estimator,
        )
        total_estimated_tokens = sum(
            estimated_tokens for _, estimated_tokens in batches
        )
        group_label = "grupo" if len(batches) == 1 else "grupos"
        print(
            "Plano de envio: "
            f"{len(texts)} chunks, {total_estimated_tokens} tokens estimados, "
            f"{len(batches)} {group_label} e limite de "
            f"{token_budget_per_minute} tokens estimados por 60 segundos. "
            "A estimativa não substitui a contagem do provedor."
        )

    approval_prompt = (
        f"Aprovar o envio de {len(texts)} chunks para {approval_target}"
    )
    if token_budget_per_minute is not None:
        approval_prompt += (
            f" com teto de {token_budget_per_minute} tokens estimados/60s"
        )
    if require_approval:
        _approve_supervised_chunks(f"{approval_prompt}? [S/N]: ")

    token_budget = (
        _RollingTokenBudget(
            token_budget_per_minute,
            clock=clock,
            sleeper=sleeper,
        )
        if token_budget_per_minute is not None and wait_for_tpm_window
        else None
    )
    try:
        provider = provider_factory()
        vectors: list[list[float]] = []
        provider_batches = batches or [(texts, 0)]
        for batch_texts, estimated_tokens in provider_batches:
            if token_budget is not None:
                token_budget.wait_for_capacity(estimated_tokens)
            try:
                batch_vectors = provider.embed_documents(batch_texts)
            finally:
                if token_budget is not None:
                    token_budget.record_completed_batch(estimated_tokens)
            if len(batch_vectors) != len(batch_texts):
                raise ValueError(
                    "Quantidade de embeddings divergente no grupo: "
                    f"esperados {len(batch_texts)}, recebidos "
                    f"{len(batch_vectors)}."
                )
            vectors.extend(batch_vectors)
    except Exception as error:
        raise SupervisedIngestionError(
            f"Falha ao gerar embeddings ({type(error).__name__})."
        ) from error
    if len(vectors) != len(texts):
        raise SupervisedIngestionError(
            "Quantidade de vetores diferente da quantidade de chunks."
        )
    return vectors


class _SimulatedEmbeddings(Embeddings):
    """Provedor de diagnóstico sem rede nem significado semântico."""

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return simulate_document_embeddings(texts)

    def embed_query(self, text: str) -> list[float]:
        raise NotImplementedError("A simulação não realiza consultas.")


def run_supervised_simulation(preview: PDFChunkPreviewResult) -> int:
    """Executa o fluxo aprovado usando somente o provedor fictício."""
    return len(
        embed_approved_chunks(
            preview,
            _SimulatedEmbeddings,
            approval_target="simulação local",
        )
    )


def _create_gemini_embeddings() -> Embeddings:
    """Cria o adaptador real somente depois da aprovação supervisionada."""
    if __package__:
        from .embeddings import GeminiEmbeddings
    else:
        from embeddings import GeminiEmbeddings

    return GeminiEmbeddings()


def run_supervised_ingestion(
    preview: PDFChunkPreviewResult,
) -> list[list[float]]:
    """Gera embeddings Gemini em memória após aprovação explícita."""
    if __package__:
        from .embeddings import estimate_gemini_embedding_tokens
    else:
        from embeddings import estimate_gemini_embedding_tokens

    return embed_approved_chunks(
        preview,
        _create_gemini_embeddings,
        approval_target="Google Gemini",
        token_budget_per_minute=get_google_embedding_tpm_limit(),
        token_estimator=estimate_gemini_embedding_tokens,
    )


def _snapshot_matches_automatic_input(
    artifact: EmbeddingArtifact,
    preview: PDFChunkPreviewResult,
    model: str,
) -> bool:
    """Confere se o snapshot representa exatamente os chunks desta execução."""
    if (
        artifact.source_pdf != preview.inspection.pdf_path.name
        or artifact.embedding.get("model") != model
        or len(artifact.chunks) != len(preview.chunks)
    ):
        return False
    return all(
        document.page_content == span.document.page_content
        and document.metadata == span.document.metadata
        for document, span in zip(artifact.chunks, preview.chunks, strict=True)
    )


def _find_reusable_embeddings_snapshot(
    preview: PDFChunkPreviewResult,
    *,
    model: str,
    explicit_path: Path | None = None,
) -> tuple[EmbeddingArtifact, Path] | None:
    """Usa um snapshot explícito ou o mais recente que corresponda aos chunks."""
    if explicit_path is not None:
        if not explicit_path.is_file():
            raise EmbeddingArtifactError(
                "O snapshot indicado para reutilização não existe ou não é arquivo."
            )
        candidates = [explicit_path]
    else:
        prefix = f"{preview.inspection.pdf_path.stem}.embeddings."
        try:
            candidates = sorted(
                (
                    path
                    for path in MARKDOWN_OUTPUT_DIR.iterdir()
                    if path.is_file()
                    and path.name.startswith(prefix)
                    and path.name.endswith(".json")
                ),
                key=lambda path: path.name,
                reverse=True,
            )
        except OSError:
            candidates = []

    for candidate in candidates:
        try:
            artifact = load_embeddings_json(candidate)
        except EmbeddingArtifactError:
            if explicit_path is not None:
                raise
            logger.warning(
                "Snapshot local inválido ignorado na busca automática: %s",
                candidate.name,
            )
            continue
        if _snapshot_matches_automatic_input(artifact, preview, model):
            return artifact, candidate
        if explicit_path is not None:
            raise EmbeddingArtifactError(
                "O snapshot indicado não corresponde ao PDF, modelo, "
                "chunks e metadados atuais."
            )
    return None


def run_automatic_ingestion(
    provider_factory: Callable[[], Embeddings] | None = None,
    *,
    snapshot_path: Path | None = None,
) -> AutomaticIngestionResult:
    """Executa ingestão completa após seleção explícita do modo automático."""
    if __package__:
        from .embeddings import estimate_gemini_embedding_tokens
    else:
        from embeddings import estimate_gemini_embedding_tokens

    validate_ingest_preconditions()
    preview = preview_pdf_chunks()
    database_url = os.environ["DATABASE_URL"].strip()
    collection_name = os.environ["PG_VECTOR_COLLECTION_NAME"].strip()

    # Verifica o destino antes de consumir cota do provedor.
    preflight_postgres_collection(database_url, collection_name)
    model = os.environ["GOOGLE_EMBEDDING_MODEL"].strip()
    reusable_snapshot = _find_reusable_embeddings_snapshot(
        preview,
        model=model,
        explicit_path=snapshot_path,
    )
    if reusable_snapshot is None:
        token_budget = get_google_embedding_tpm_limit()
        vectors = embed_approved_chunks(
            preview,
            provider_factory or _create_gemini_embeddings,
            approval_target="Google Gemini",
            token_budget_per_minute=token_budget,
            token_estimator=estimate_gemini_embedding_tokens,
            require_approval=False,
        )
        artifact_path = export_embeddings_json(
            preview,
            vectors,
            model=model,
            token_budget_per_minute=token_budget,
        )
        artifact = load_embeddings_json(artifact_path)
        snapshot_reused = False
    else:
        artifact, artifact_path = reusable_snapshot
        snapshot_reused = True
    persistence = persist_snapshot_to_postgres(
        artifact,
        database_url=database_url,
        collection_name=collection_name,
    )
    return AutomaticIngestionResult(
        preview=preview,
        artifact_path=artifact_path,
        snapshot_reused=snapshot_reused,
        persistence=persistence,
    )


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Inspeciona, valida ou ingere chunks de um PDF."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--preview-chunks",
        action="store_true",
        help=(
            "gera e valida os chunks localmente e grava sua prévia em "
            "ingest/<pdf>.chunks.md"
        ),
    )
    mode.add_argument(
        "--simulate-supervised",
        action="store_true",
        help="solicita aprovação e simula embeddings localmente, sem rede ou banco",
    )
    mode.add_argument(
        "--supervised",
        action="store_true",
        help=(
            "revisa os chunks, pede aprovação e gera embeddings reais em memória; "
            "não persiste no PostgreSQL"
        ),
    )
    mode.add_argument(
        "--automatic",
        action="store_true",
        help=(
            "executa ingestão completa sem prompts; reutiliza snapshot "
            "compatível quando disponível"
        ),
    )
    parser.add_argument(
        "--snapshot",
        type=Path,
        metavar="JSON",
        help=(
            "reutiliza explicitamente este snapshot com --automatic; "
            "sem esta opção, busca o mais recente compatível"
        ),
    )
    mode.add_argument(
        "--persist-snapshot",
        type=Path,
        metavar="JSON",
        help=(
            "valida um snapshot JSON explícito e pede confirmação para "
            "substituir somente a collection configurada"
        ),
    )
    arguments = parser.parse_args(argv)
    if arguments.snapshot is not None and not arguments.automatic:
        parser.error("--snapshot só pode ser usado junto com --automatic.")
    if arguments.automatic:
        try:
            result = run_automatic_ingestion(snapshot_path=arguments.snapshot)
        except (
            IngestionPreconditionError,
            PDFLoadError,
            MarkdownExportError,
            PDFChunkingError,
            PDFChunkValidationError,
            SupervisedIngestionError,
            EmbeddingArtifactError,
            PostgresIngestionError,
        ) as error:
            print(f"Ingestão automática interrompida: {error}", file=sys.stderr)
            raise SystemExit(1) from None
        print(
            f"Ingestão automática concluída: {len(result.preview.chunks)} chunks, "
            f"snapshot {'reutilizado' if result.snapshot_reused else 'gerado'} "
            f"em {result.artifact_path} e "
            f"{result.persistence.collection_embedding_count} embeddings "
            f"confirmados na collection configurada em {result.persistence.database}."
        )
        return
    if arguments.persist_snapshot is not None:
        try:
            result = run_snapshot_persistence(arguments.persist_snapshot)
        except (EmbeddingArtifactError, PostgresIngestionError) as error:
            print(f"Carga do snapshot interrompida: {error}", file=sys.stderr)
            raise SystemExit(1) from None
        print(
            "Snapshot persistido e confirmado: "
            f"{result.collection_embedding_count} embeddings em "
            f"{result.database} (pgvector {result.pgvector_version})."
        )
        return

    uses_chunk_preview = (
        arguments.preview_chunks
        or arguments.simulate_supervised
        or arguments.supervised
    )

    try:
        if arguments.supervised:
            validate_supervised_preconditions()
        result = (
            preview_pdf_chunks()
            if uses_chunk_preview
            else inspect_pdf()
        )
    except IngestionPreconditionError as error:
        operation = (
            "ingestão supervisionada"
            if arguments.supervised
            else "prévia dos chunks"
            if uses_chunk_preview
            else "inspeção"
        )
        print(
            f"Pré-condições da {operation} não atendidas: {error}",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
    except PDFLoadError as error:
        print(f"Falha ao carregar o PDF: {error}", file=sys.stderr)
        raise SystemExit(1) from None
    except MarkdownExportError as error:
        print(f"Falha ao gerar o Markdown: {error}", file=sys.stderr)
        raise SystemExit(1) from None
    except PDFChunkingError as error:
        print(f"Falha ao dividir o PDF: {error}", file=sys.stderr)
        raise SystemExit(1) from None
    except PDFChunkValidationError as error:
        print(f"Falha ao validar os chunks: {error}", file=sys.stderr)
        raise SystemExit(1) from None

    inspection = (
        result.inspection
        if isinstance(result, PDFChunkPreviewResult)
        else result
    )
    print(
        f"PDF carregado: {inspection.total_pages} páginas; "
        f"{len(inspection.pages_with_text)} contêm texto."
    )
    if inspection.empty_page_numbers:
        empty_pages = ", ".join(
            str(page_number + 1)
            for page_number in inspection.empty_page_numbers
        )
        print(f"Páginas sem texto (numeração a partir de 1): {empty_pages}.")
    else:
        print("Páginas sem texto: nenhuma.")
    print(f"Markdown da extração validado: {inspection.markdown_path}")

    if isinstance(result, PDFChunkPreviewResult):
        print(f"Chunks validados: {len(result.chunks)}.")
        print(
            "Comprimento dos chunks: "
            f"mínimo {result.validation.min_characters}, "
            f"média {result.validation.mean_characters:.1f}, "
            f"máximo {result.validation.max_characters} caracteres."
        )
        print(f"Prévia integral dos chunks: {result.markdown_path}")
        if arguments.simulate_supervised:
            print(
                "Simulação local: revise os relatórios antes de aprovar. "
                "Nenhum texto será enviado ao Gemini ou ao banco."
            )
            try:
                count = run_supervised_simulation(result)
            except SupervisedIngestionError as error:
                print(f"Simulação interrompida: {error}", file=sys.stderr)
                raise SystemExit(1) from None
            print(
                f"Simulação concluída: {count} vetores fictícios em memória; "
                "nenhum embedding real ou dado persistido."
            )
        elif arguments.supervised:
            print(
                "Modo supervisionado: revise os relatórios. A prévia não mede "
                "tokens; após a aprovação, a aplicação usará uma estimativa "
                "local para limitar o ritmo dos envios ao Gemini. Os vetores "
                "ficarão em memória e o PostgreSQL não será acessado."
            )
            try:
                vectors = run_supervised_ingestion(result)
                artifact_path = export_embeddings_json(
                    result,
                    vectors,
                    model=os.environ["GOOGLE_EMBEDDING_MODEL"].strip(),
                    token_budget_per_minute=get_google_embedding_tpm_limit(),
                )
            except (SupervisedIngestionError, EmbeddingArtifactError) as error:
                print(
                    f"Ingestão supervisionada interrompida: {error}",
                    file=sys.stderr,
                )
                raise SystemExit(1) from None
            print(
                f"Artefato JSON de embeddings: {artifact_path}"
            )
            print(
                f"Ingestão supervisionada concluída: {len(vectors)} embeddings "
                "salvos no artefato; nenhum dado foi persistido no PostgreSQL."
            )
        else:
            print(
                "Prévia local concluída; embeddings e persistência "
                "não foram executados."
            )
    else:
        print(
            "Modo de inspeção concluído; chunking, embeddings e persistência "
            "não foram executados."
        )


if __name__ == "__main__":
    main()
