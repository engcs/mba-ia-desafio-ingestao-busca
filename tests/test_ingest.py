from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from langchain_core.documents import Document

from src.ingest import (
    IngestionPreconditionError,
    PDFLoadError,
    PDFPageLoadResult,
    REQUIRED_INGEST_ENV_VARS,
    main,
    load_pdf_pages,
    validate_ingest_preconditions,
)


class IngestPreconditionTests(unittest.TestCase):
    def environment(self, pdf_path: str) -> dict[str, str]:
        return {
            "PDF_PATH": pdf_path,
            "GOOGLE_API_KEY": "unit-test-api-key",
            "GOOGLE_EMBEDDING_MODEL": "unit-test-embedding-model",
            "DATABASE_URL": "postgresql://localhost/unit_test",
            "PG_VECTOR_COLLECTION_NAME": "unit_test_collection",
        }

    def test_validates_file_path_without_requiring_chat_model(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            pdf_path = Path(directory) / "document.pdf"
            pdf_path.write_bytes(b"")
            environment = self.environment(str(pdf_path))

            with (
                patch.dict(os.environ, environment, clear=True),
                patch("src.ingest.load_dotenv") as load_dotenv,
            ):
                result = validate_ingest_preconditions()

            self.assertEqual(result, pdf_path)
            load_dotenv.assert_called_once_with()
            self.assertNotIn("GOOGLE_LLM_MODEL", environment)

    def test_resolves_relative_path_from_current_working_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            original_cwd = Path.cwd()
            try:
                os.chdir(directory)
                relative_pdf = Path("documents/document.pdf")
                relative_pdf.parent.mkdir()
                relative_pdf.write_bytes(b"")
                environment = self.environment(str(relative_pdf))

                with (
                    patch.dict(os.environ, environment, clear=True),
                    patch("src.ingest.load_dotenv"),
                ):
                    result = validate_ingest_preconditions()
            finally:
                os.chdir(original_cwd)

        self.assertEqual(result, relative_pdf)
        self.assertFalse(result.is_absolute())

    def test_reports_all_missing_or_blank_variables_by_name_only(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            environment = self.environment(str(Path(directory) / "document.pdf"))
            environment["GOOGLE_API_KEY"] = "private-unit-test-value"
            environment["DATABASE_URL"] = " "
            environment["PG_VECTOR_COLLECTION_NAME"] = ""

            with (
                patch.dict(os.environ, environment, clear=True),
                patch("src.ingest.load_dotenv"),
            ):
                with self.assertRaises(IngestionPreconditionError) as raised:
                    validate_ingest_preconditions()

        message = str(raised.exception)
        self.assertIn("DATABASE_URL", message)
        self.assertIn("PG_VECTOR_COLLECTION_NAME", message)
        self.assertNotIn("private-unit-test-value", message)
        self.assertNotIn("localhost", message)

    def test_rejects_missing_pdf_path(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            environment = self.environment(str(Path(directory) / "missing.pdf"))

            with (
                patch.dict(os.environ, environment, clear=True),
                patch("src.ingest.load_dotenv"),
            ):
                with self.assertRaisesRegex(
                    IngestionPreconditionError,
                    "PDF_PATH deve apontar para um arquivo existente",
                ):
                    validate_ingest_preconditions()

    def test_rejects_directory_as_pdf_path(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            environment = self.environment(directory)

            with (
                patch.dict(os.environ, environment, clear=True),
                patch("src.ingest.load_dotenv"),
            ):
                with self.assertRaisesRegex(
                    IngestionPreconditionError,
                    "PDF_PATH deve apontar para um arquivo existente",
                ):
                    validate_ingest_preconditions()

    def test_missing_settings_error_lists_variable_names(self) -> None:
        environment = {
            name: f"test-value-{name}"
            for name in REQUIRED_INGEST_ENV_VARS
        }
        environment.pop("GOOGLE_API_KEY")
        environment.pop("DATABASE_URL")

        with (
            patch.dict(os.environ, environment, clear=True),
            patch("src.ingest.load_dotenv"),
        ):
            with self.assertRaises(IngestionPreconditionError) as raised:
                validate_ingest_preconditions()

        message = str(raised.exception)
        self.assertIn("GOOGLE_API_KEY", message)
        self.assertIn("DATABASE_URL", message)
        self.assertNotIn("test-value", message)


class PDFPageLoadingTests(unittest.TestCase):
    @staticmethod
    def document(
        content: str,
        *,
        source: str = "sample.pdf",
        page: object = 0,
    ) -> Document:
        return Document(
            page_content=content,
            metadata={"source": source, "page": page},
        )

    @patch("src.ingest.PyPDFLoader")
    def test_loads_text_pages_and_preserves_metadata(
        self,
        loader_class: MagicMock,
    ) -> None:
        pages = [
            self.document("First page", page=0),
            self.document("Second page", page=1),
        ]
        loader_class.return_value.load.return_value = pages
        pdf_path = Path("sample.pdf")

        result = load_pdf_pages(pdf_path)

        loader_class.assert_called_once_with(str(pdf_path))
        self.assertEqual(result.total_pages, 2)
        self.assertEqual(result.pages_with_text, pages)
        self.assertEqual(
            [page.metadata["page"] for page in result.pages_with_text],
            [0, 1],
        )

    @patch("src.ingest.PyPDFLoader")
    def test_skips_blank_pages_and_preserves_original_page_numbers(
        self,
        loader_class: MagicMock,
    ) -> None:
        pages = [
            self.document("First page", page=0),
            self.document(" \t\n ", page=1),
            self.document("Third page", page=2),
        ]
        loader_class.return_value.load.return_value = pages

        result = load_pdf_pages(Path("sample.pdf"))

        self.assertEqual(result.total_pages, 3)
        self.assertEqual(
            [page.metadata["page"] for page in result.pages_with_text],
            [0, 2],
        )

    @patch("src.ingest.PyPDFLoader")
    def test_rejects_pdf_without_pages(self, loader_class: MagicMock) -> None:
        loader_class.return_value.load.return_value = []

        with self.assertRaisesRegex(PDFLoadError, "não contém páginas"):
            load_pdf_pages(Path("sample.pdf"))

    @patch("src.ingest.PyPDFLoader")
    def test_rejects_pdf_when_all_pages_are_blank(
        self,
        loader_class: MagicMock,
    ) -> None:
        loader_class.return_value.load.return_value = [
            self.document(""),
            self.document(" \t\n ", page=1),
        ]

        with self.assertRaisesRegex(PDFLoadError, "não contém texto extraível"):
            load_pdf_pages(Path("sample.pdf"))

    @patch("src.ingest.PyPDFLoader")
    def test_rejects_text_page_without_source_metadata(
        self,
        loader_class: MagicMock,
    ) -> None:
        loader_class.return_value.load.return_value = [
            Document(page_content="Text", metadata={"page": 0})
        ]

        with self.assertRaisesRegex(PDFLoadError, "metadado source"):
            load_pdf_pages(Path("sample.pdf"))

    @patch("src.ingest.PyPDFLoader")
    def test_rejects_missing_or_invalid_page_metadata(
        self,
        loader_class: MagicMock,
    ) -> None:
        for invalid_page in (None, -1, "0", True):
            with self.subTest(page=invalid_page):
                loader_class.return_value.load.return_value = [
                    self.document("Text", page=invalid_page)
                ]
                with self.assertRaisesRegex(PDFLoadError, "page zero-based"):
                    load_pdf_pages(Path("sample.pdf"))

    @patch("src.ingest.PyPDFLoader")
    def test_sanitizes_loader_failure(self, loader_class: MagicMock) -> None:
        loader_class.return_value.load.side_effect = RuntimeError(
            "private document contents"
        )

        with self.assertRaises(PDFLoadError) as raised:
            load_pdf_pages(Path("sample.pdf"))

        self.assertIn("RuntimeError", str(raised.exception))
        self.assertNotIn("private document contents", str(raised.exception))


class IngestCommandTests(unittest.TestCase):
    @patch(
        "src.ingest.ingest_pdf",
        side_effect=IngestionPreconditionError("Configure PDF_PATH."),
    )
    def test_main_reports_precondition_failure_separately(
        self,
        ingest_pdf: MagicMock,
    ) -> None:
        stderr = StringIO()

        with redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as raised:
                main()

        self.assertEqual(raised.exception.code, 1)
        self.assertIn("Pré-condições da ingestão não atendidas", stderr.getvalue())
        self.assertNotIn("Falha ao carregar o PDF", stderr.getvalue())
        ingest_pdf.assert_called_once_with()

    @patch(
        "src.ingest.ingest_pdf",
        side_effect=PDFLoadError("PDF sem texto extraível."),
    )
    def test_main_reports_pdf_load_failure(
        self,
        ingest_pdf: MagicMock,
    ) -> None:
        stderr = StringIO()

        with redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as raised:
                main()

        self.assertEqual(raised.exception.code, 1)
        self.assertIn("Falha ao carregar o PDF", stderr.getvalue())
        ingest_pdf.assert_called_once_with()

    @patch(
        "src.ingest.ingest_pdf",
        return_value=PDFPageLoadResult(
            total_pages=4,
            pages_with_text=[
                Document(
                    page_content="Text",
                    metadata={"source": "sample.pdf", "page": 0},
                )
            ],
        ),
    )
    def test_main_reports_page_counts_without_claiming_ingestion_complete(
        self,
        ingest_pdf: MagicMock,
    ) -> None:
        stdout = StringIO()

        with redirect_stdout(stdout):
            main()

        self.assertIn("PDF carregado: 4 páginas; 1 contêm texto.", stdout.getvalue())
        self.assertIn(
            "Chunking, embeddings e persistência ainda não foram executados.",
            stdout.getvalue(),
        )
        ingest_pdf.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
