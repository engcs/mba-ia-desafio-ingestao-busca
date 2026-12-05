import os
import sys
from pathlib import Path

from dotenv import load_dotenv

REQUIRED_INGEST_ENV_VARS = (
    "PDF_PATH",
    "GOOGLE_API_KEY",
    "GOOGLE_EMBEDDING_MODEL",
    "DATABASE_URL",
    "PG_VECTOR_COLLECTION_NAME",
)


class IngestionPreconditionError(ValueError):
    """Pré-condição ausente ou inválida para iniciar a ingestão."""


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


def ingest_pdf() -> Path:
    """Executa somente a validação inicial enquanto as próximas etapas não existem."""
    return validate_ingest_preconditions()


def main() -> None:
    try:
        ingest_pdf()
    except IngestionPreconditionError as error:
        print(f"Pré-condições da ingestão não atendidas: {error}", file=sys.stderr)
        raise SystemExit(1) from None

    print(
        "Pré-condições validadas; as demais etapas da ingestão ainda não foram "
        "executadas."
    )


if __name__ == "__main__":
    main()
