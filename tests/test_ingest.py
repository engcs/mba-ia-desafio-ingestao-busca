import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src.ingest import (
    IngestionPreconditionError,
    REQUIRED_INGEST_ENV_VARS,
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


if __name__ == "__main__":
    unittest.main()
