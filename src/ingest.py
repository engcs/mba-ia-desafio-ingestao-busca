import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv
from langchain_community.document_loaders import PyPDFLoader
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150

REQUIRED_INGEST_ENV_VARS = (
    "PDF_PATH",
    "GOOGLE_API_KEY",
    "GOOGLE_EMBEDDING_MODEL",
    "DATABASE_URL",
    "PG_VECTOR_COLLECTION_NAME",
)


class IngestionPreconditionError(ValueError):
    """Pré-condição ausente ou inválida para iniciar a ingestão."""


class PDFLoadError(ValueError):
    """Falha ao carregar páginas ou validar o texto extraído do PDF."""


class PDFChunkingError(ValueError):
    """Falha ao dividir o texto extraído em chunks."""


@dataclass(frozen=True)
class PDFPageLoadResult:
    total_pages: int
    pages_with_text: list[Document]


@dataclass(frozen=True)
class PDFIngestionResult:
    total_pages: int
    pages_with_text: list[Document]
    chunks: list[Document]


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

    pdf_path = Path(os.environ["PDF_PATH"].strip()).expanduser()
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
    for position, page in enumerate(loaded_pages):
        content = page.page_content
        if not isinstance(content, str):
            raise PDFLoadError(
                f"A página na posição {position} não contém texto válido."
            )
        if not content.strip():
            continue

        metadata = page.metadata if isinstance(page.metadata, dict) else {}
        source = metadata.get("source")
        if not isinstance(source, str) or not source.strip():
            raise PDFLoadError(
                f"A página na posição {position} não contém o metadado source."
            )

        page_number = metadata.get("page")
        if (
            isinstance(page_number, bool)
            or not isinstance(page_number, int)
            or page_number < 0
        ):
            raise PDFLoadError(
                f"A página na posição {position} não contém um metadado "
                "page zero-based válido."
            )

        pages_with_text.append(page)

    if not pages_with_text:
        raise PDFLoadError("O PDF foi carregado, mas não contém texto extraível.")

    return PDFPageLoadResult(
        total_pages=len(loaded_pages),
        pages_with_text=pages_with_text,
    )


def chunk_pdf_pages(pages: Sequence[Document]) -> list[Document]:
    """Divide cada página separadamente e atribui índice global aos chunks."""
    try:
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=CHUNK_SIZE,
            chunk_overlap=CHUNK_OVERLAP,
        )
        chunks = []
        for page in pages:
            for chunk in splitter.split_documents([page]):
                chunk.metadata["chunk_index"] = len(chunks)
                chunks.append(chunk)
    except Exception as error:
        raise PDFChunkingError(
            f"Falha ao dividir o texto do PDF ({type(error).__name__})."
        ) from None

    return chunks


def ingest_pdf() -> PDFIngestionResult:
    """Valida, extrai e divide o PDF, sem gerar embeddings ou persistir."""
    pdf_path = validate_ingest_preconditions()
    page_result = load_pdf_pages(pdf_path)
    chunks = chunk_pdf_pages(page_result.pages_with_text)
    if not chunks:
        raise PDFChunkingError("A divisão do PDF não gerou chunks.")

    return PDFIngestionResult(
        total_pages=page_result.total_pages,
        pages_with_text=page_result.pages_with_text,
        chunks=chunks,
    )


def main() -> None:
    try:
        result = ingest_pdf()
    except IngestionPreconditionError as error:
        print(f"Pré-condições da ingestão não atendidas: {error}", file=sys.stderr)
        raise SystemExit(1) from None
    except PDFLoadError as error:
        print(f"Falha ao carregar o PDF: {error}", file=sys.stderr)
        raise SystemExit(1) from None
    except PDFChunkingError as error:
        print(f"Falha ao dividir o PDF: {error}", file=sys.stderr)
        raise SystemExit(1) from None

    print(
        f"PDF carregado: {result.total_pages} páginas; "
        f"{len(result.pages_with_text)} contêm texto."
    )
    print(
        f"Chunks brutos gerados: {len(result.chunks)}."
    )
    print("Embeddings e persistência ainda não foram executados.")


if __name__ == "__main__":
    main()
