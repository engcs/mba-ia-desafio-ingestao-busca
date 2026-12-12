import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path
from unittest.mock import MagicMock, patch

from langchain_core.documents import Document

from src.embeddings import (
    DOCUMENT_TASK_TYPE,
    OUTPUT_DIMENSIONALITY,
    EmbeddingProviderError,
    GeminiEmbeddings,
)
from src.ingest import (
    AutomaticIngestionResult,
    DEFAULT_GOOGLE_EMBEDDING_TPM_LIMIT,
    EmbeddingArtifact,
    EmbeddingArtifactError,
    IngestionPreconditionError,
    MarkdownExportError,
    PDFChunkingError,
    PDFChunkPreviewResult,
    PDFChunkSpan,
    PDFChunkValidationError,
    PDFChunkValidationResult,
    PDFInspectionResult,
    PDFIngestionResult,
    PDFLoadError,
    PDFPageLoadResult,
    PostgresIngestionError,
    PostgresPreflightResult,
    REQUIRED_INGEST_ENV_VARS,
    REQUIRED_SUPERVISED_ENV_VARS,
    SupervisedIngestionError,
    chunk_pdf_pages,
    chunk_pdf_pages_with_spans,
    embed_approved_chunks,
    export_embeddings_json,
    export_chunks_markdown,
    export_pages_markdown,
    get_google_embedding_tpm_limit,
    inspect_pdf,
    ingest_pdf,
    load_embeddings_json,
    main,
    load_pdf_pages,
    preview_pdf_chunks,
    preflight_postgres_collection,
    persist_snapshot_to_postgres,
    run_snapshot_persistence,
    run_automatic_ingestion,
    render_chunks_markdown,
    render_pages_markdown,
    run_supervised_simulation,
    validate_ingest_preconditions,
    validate_inspection_preconditions,
    validate_supervised_preconditions,
    validate_snapshot_persistence_preconditions,
    validate_pdf_chunk_spans,
)


class IngestPreconditionTests(unittest.TestCase):
    def environment(self, pdf_path: str) -> dict[str, str]:
        return {
            "PDF_PATH": pdf_path,
            "GOOGLE_API_KEY": "unit-test-api-key",
            "GOOGLE_EMBEDDING_MODEL": "unit-test-embedding-model",
            "DATABASE_URL": "postgresql://127.0.0.1:5434/unit_test",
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

    def test_inspection_requires_only_pdf_path(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            pdf_path = Path(directory) / "document.pdf"
            pdf_path.write_bytes(b"")
            with (
                patch.dict(os.environ, {"PDF_PATH": str(pdf_path)}, clear=True),
                patch("src.ingest.load_dotenv") as load_dotenv,
            ):
                result = validate_inspection_preconditions()

        self.assertEqual(result, pdf_path)
        load_dotenv.assert_called_once_with()

    def test_inspection_rejects_missing_pdf_path(self) -> None:
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("src.ingest.load_dotenv"),
        ):
            with self.assertRaisesRegex(IngestionPreconditionError, "PDF_PATH"):
                validate_inspection_preconditions()

    def test_supervised_requires_gemini_but_not_database_configuration(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            pdf_path = Path(directory) / "document.pdf"
            pdf_path.write_bytes(b"")
            environment = {
                "PDF_PATH": str(pdf_path),
                "GOOGLE_API_KEY": "unit-test-api-key",
                "GOOGLE_EMBEDDING_MODEL": "unit-test-embedding-model",
            }

            with (
                patch.dict(os.environ, environment, clear=True),
                patch("src.ingest.load_dotenv") as load_dotenv,
            ):
                result = validate_supervised_preconditions()

        self.assertEqual(result, pdf_path)
        load_dotenv.assert_called_once_with()
        self.assertTrue(
            set(REQUIRED_SUPERVISED_ENV_VARS).isdisjoint(
                {"DATABASE_URL", "PG_VECTOR_COLLECTION_NAME"}
            )
        )

    def test_google_embedding_tpm_limit_defaults_to_25000(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(
                get_google_embedding_tpm_limit(),
                DEFAULT_GOOGLE_EMBEDDING_TPM_LIMIT,
            )

    def test_google_embedding_tpm_limit_reads_environment_override(self) -> None:
        with patch.dict(
            os.environ,
            {"GOOGLE_EMBEDDING_TPM_LIMIT": "18000"},
            clear=True,
        ):
            self.assertEqual(get_google_embedding_tpm_limit(), 18_000)

    def test_supervised_rejects_invalid_google_embedding_tpm_limit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            pdf_path = Path(directory) / "document.pdf"
            pdf_path.write_bytes(b"")
            environment = {
                **self.environment(str(pdf_path)),
                "GOOGLE_EMBEDDING_TPM_LIMIT": "twenty-five-thousand",
            }

            with (
                patch.dict(os.environ, environment, clear=True),
                patch("src.ingest.load_dotenv"),
            ):
                with self.assertRaisesRegex(
                    IngestionPreconditionError,
                    "GOOGLE_EMBEDDING_TPM_LIMIT",
                ):
                    validate_supervised_preconditions()

    def test_supervised_rejects_nonpositive_google_embedding_tpm_limit(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            pdf_path = Path(directory) / "document.pdf"
            pdf_path.write_bytes(b"")
            for value in ("0", "-1"):
                with self.subTest(value=value):
                    environment = {
                        **self.environment(str(pdf_path)),
                        "GOOGLE_EMBEDDING_TPM_LIMIT": value,
                    }
                    with (
                        patch.dict(os.environ, environment, clear=True),
                        patch("src.ingest.load_dotenv"),
                    ):
                        with self.assertRaisesRegex(
                            IngestionPreconditionError,
                            "GOOGLE_EMBEDDING_TPM_LIMIT",
                        ):
                            validate_supervised_preconditions()

    def test_supervised_missing_configuration_reports_names_not_values(self) -> None:
        environment = {
            "PDF_PATH": "private-test-path",
            "GOOGLE_API_KEY": "private-test-key",
            "GOOGLE_EMBEDDING_MODEL": " ",
        }
        with (
            patch.dict(os.environ, environment, clear=True),
            patch("src.ingest.load_dotenv"),
        ):
            with self.assertRaises(IngestionPreconditionError) as raised:
                validate_supervised_preconditions()

        message = str(raised.exception)
        self.assertIn("GOOGLE_EMBEDDING_MODEL", message)
        self.assertNotIn("private-test-path", message)
        self.assertNotIn("private-test-key", message)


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
        self.assertEqual(result.empty_page_numbers, [1])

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
                with self.assertRaisesRegex(PDFLoadError, "ordem das páginas"):
                    load_pdf_pages(Path("sample.pdf"))

    @patch("src.ingest.PyPDFLoader")
    def test_rejects_pages_out_of_order(self, loader_class: MagicMock) -> None:
        loader_class.return_value.load.return_value = [
            self.document("Second page", page=1),
            self.document("First page", page=0),
        ]

        with self.assertRaisesRegex(PDFLoadError, "ordem das páginas"):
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


class MarkdownExportTests(unittest.TestCase):
    def test_preserves_literal_text_page_numbers_and_fences(self) -> None:
        pages = [
            Document(
                page_content="  primeira linha\n```\nlinha final\n",
                metadata={"source": "sample.pdf", "page": 0},
            ),
            Document(
                page_content="# texto original\núltima",
                metadata={"source": "sample.pdf", "page": 2},
            ),
        ]

        self.assertEqual(
            render_pages_markdown(pages),
            "# Documento extraído\n\n"
            "## Página 1\n\n````text\n  primeira linha\n```\nlinha final\n\n````\n\n"
            "## Página 3\n\n```text\n# texto original\núltima\n```\n",
        )

    def test_creates_utf8_markdown_and_reuses_identical_output(self) -> None:
        pages = [Document(page_content="Olá", metadata={"page": 0})]
        with tempfile.TemporaryDirectory() as directory:
            pdf_path = Path(directory) / "document.pdf"
            output_dir = Path(directory) / "ingest"
            with patch("src.ingest.MARKDOWN_OUTPUT_DIR", output_dir):
                output = export_pages_markdown(pdf_path, pages)
                self.assertEqual(output, output_dir / "document.md")
                self.assertEqual(
                    output.read_bytes(), render_pages_markdown(pages).encode("utf-8")
                )
                self.assertEqual(export_pages_markdown(pdf_path, pages), output)

    def test_refuses_to_overwrite_different_content(self) -> None:
        pages = [Document(page_content="Novo texto", metadata={"page": 0})]
        with tempfile.TemporaryDirectory() as directory:
            pdf_path = Path(directory) / "document.pdf"
            output_dir = Path(directory) / "ingest"
            output_dir.mkdir(parents=True)
            output = output_dir / "document.md"
            output.write_text("Documento existente", encoding="utf-8")
            with patch("src.ingest.MARKDOWN_OUTPUT_DIR", output_dir):
                with self.assertRaisesRegex(MarkdownExportError, "já existe"):
                    export_pages_markdown(pdf_path, pages)
            self.assertEqual(output.read_text(encoding="utf-8"), "Documento existente")

    def test_removes_partial_markdown_after_write_failure(self) -> None:
        pages = [Document(page_content="Novo texto", metadata={"page": 0})]
        with tempfile.TemporaryDirectory() as directory:
            pdf_path = Path(directory) / "document.pdf"
            output_dir = Path(directory) / "ingest"
            output = output_dir / "document.md"
            original_open = Path.open

            class PartialWriter:
                def __init__(self, stream: object) -> None:
                    self.stream = stream

                def __enter__(self) -> "PartialWriter":
                    return self

                def __exit__(self, *_: object) -> None:
                    self.stream.close()

                def write(self, content: bytes) -> None:
                    self.stream.write(content[:5])
                    raise OSError("disk full")

            def open_with_write_failure(
                path: Path,
                mode: str = "r",
                *args: object,
                **kwargs: object,
            ) -> object:
                stream = original_open(path, mode, *args, **kwargs)
                if path == output and mode == "xb":
                    return PartialWriter(stream)
                return stream

            with (
                patch("src.ingest.MARKDOWN_OUTPUT_DIR", output_dir),
                patch("pathlib.Path.open", autospec=True, side_effect=open_with_write_failure),
            ):
                with self.assertRaisesRegex(MarkdownExportError, "OSError"):
                    export_pages_markdown(pdf_path, pages)

            self.assertFalse(output.exists())

    @patch("src.ingest.render_pages_markdown")
    def test_sanitizes_export_errors(self, render: MagicMock) -> None:
        render.side_effect = RuntimeError("private document contents")
        with self.assertRaises(MarkdownExportError) as raised:
            export_pages_markdown(Path("sample.pdf"), [])
        self.assertIn("RuntimeError", str(raised.exception))
        self.assertNotIn("private document contents", str(raised.exception))


class PDFChunkingTests(unittest.TestCase):
    @staticmethod
    def page(content: str, page_number: int) -> Document:
        return Document(
            page_content=content,
            metadata={
                "source": "sample.pdf",
                "page": page_number,
                "page_label": str(page_number + 1),
            },
        )

    def test_splits_pages_independently_and_preserves_global_order_metadata(
        self,
    ) -> None:
        pages = [
            self.page("A" * 1200, 0),
            self.page("B" * 1200, 2),
        ]

        chunks = chunk_pdf_pages(pages)

        self.assertGreaterEqual(len(chunks), 4)
        self.assertEqual(
            [chunk.metadata["chunk_index"] for chunk in chunks],
            list(range(len(chunks))),
        )
        self.assertEqual(
            [chunk.metadata["page"] for chunk in chunks],
            sorted(chunk.metadata["page"] for chunk in chunks),
        )
        for chunk in chunks:
            self.assertLessEqual(len(chunk.page_content), 1000)
            self.assertEqual(chunk.metadata["source"], "sample.pdf")
            self.assertEqual(
                chunk.metadata["page_label"],
                str(chunk.metadata["page"] + 1),
            )
            self.assertEqual(len(set(chunk.page_content)), 1)
            self.assertIn(chunk.page_content[0], {"A", "B"})

    def test_assigns_global_indexes_to_short_pages(self) -> None:
        chunks = chunk_pdf_pages(
            [self.page("First page.", 0), self.page("Second page.", 1)]
        )

        self.assertEqual(
            [chunk.metadata["chunk_index"] for chunk in chunks],
            [0, 1],
        )
        self.assertEqual(
            [chunk.page_content for chunk in chunks],
            ["First page.", "Second page."],
        )

    def test_returns_empty_list_when_no_pages_are_provided(self) -> None:
        self.assertEqual(chunk_pdf_pages([]), [])

    def test_chunk_spans_match_source_without_persisting_offsets(self) -> None:
        page = self.page(
            "Heading\n\n" + ("Alpha sentence. Beta sentence.\n" * 90),
            0,
        )

        chunk_spans = chunk_pdf_pages_with_spans([page])

        self.assertGreater(len(chunk_spans), 1)
        self.assertEqual(
            [span.document.metadata["chunk_index"] for span in chunk_spans],
            list(range(len(chunk_spans))),
        )
        for chunk_span in chunk_spans:
            self.assertEqual(
                page.page_content[
                    chunk_span.start_index : chunk_span.end_index
                ],
                chunk_span.document.page_content,
            )
            self.assertNotIn("start_index", chunk_span.document.metadata)
            self.assertNotIn("end_index", chunk_span.document.metadata)

    def test_chunk_spans_cover_source_and_report_effective_overlap(self) -> None:
        page = self.page("abc def ghi " * 150, 0)

        chunk_spans = chunk_pdf_pages_with_spans([page])
        validation = validate_pdf_chunk_spans([page], chunk_spans)

        self.assertEqual(validation.chunks_by_page, {0: len(chunk_spans)})
        self.assertEqual(len(validation.overlaps_by_chunk), len(chunk_spans))
        self.assertEqual(validation.overlaps_by_chunk[0], 0)
        self.assertTrue(
            any(overlap > 0 for overlap in validation.overlaps_by_chunk[1:])
        )

    def test_chunk_validation_rejects_uncovered_non_whitespace_source(self) -> None:
        page = self.page("abcdef", 0)
        chunk = Document(
            page_content="abc",
            metadata={"source": "sample.pdf", "page": 0, "chunk_index": 0},
        )

        with self.assertRaisesRegex(PDFChunkValidationError, "sem cobertura"):
            validate_pdf_chunk_spans(
                [page],
                [PDFChunkSpan(document=chunk, start_index=0, end_index=3)],
            )

    def test_chunk_validation_rejects_offsets_that_do_not_match_source(self) -> None:
        page = self.page("abcdef", 0)
        chunk = Document(
            page_content="xyz",
            metadata={"source": "sample.pdf", "page": 0, "chunk_index": 0},
        )

        with self.assertRaisesRegex(PDFChunkValidationError, "não corresponde"):
            validate_pdf_chunk_spans(
                [page],
                [PDFChunkSpan(document=chunk, start_index=0, end_index=3)],
            )

    @patch("src.ingest.RecursiveCharacterTextSplitter")
    def test_sanitizes_chunking_failure(
        self,
        splitter_class: MagicMock,
    ) -> None:
        splitter_class.return_value.split_documents.side_effect = RuntimeError(
            "private document contents"
        )

        with self.assertRaises(PDFChunkingError) as raised:
            chunk_pdf_pages([self.page("Private text.", 0)])

        self.assertIn("RuntimeError", str(raised.exception))
        self.assertNotIn("private document contents", str(raised.exception))

    def test_ingest_pipeline_returns_pages_and_chunks(self) -> None:
        pages = [
            Document(
                page_content="Page text.",
                metadata={"source": "sample.pdf", "page": 0},
            )
        ]
        chunks = [
            Document(
                page_content="Page text.",
                metadata={
                    "source": "sample.pdf",
                    "page": 0,
                    "chunk_index": 0,
                },
            )
        ]
        page_result = PDFPageLoadResult(
            total_pages=1,
            pages_with_text=pages,
            empty_page_numbers=[],
        )

        with (
            patch(
                "src.ingest.validate_ingest_preconditions",
                return_value=Path("sample.pdf"),
            ) as validate,
            patch("src.ingest.load_pdf_pages", return_value=page_result) as load,
            patch(
                "src.ingest.export_pages_markdown",
                return_value=Path("sample.md"),
            ) as export,
            patch("src.ingest.chunk_pdf_pages", return_value=chunks) as split,
        ):
            result = ingest_pdf()

        self.assertEqual(
            result,
            PDFIngestionResult(
                total_pages=1,
                pages_with_text=pages,
                chunks=chunks,
                markdown_path=Path("sample.md"),
            ),
        )
        validate.assert_called_once_with()
        load.assert_called_once_with(Path("sample.pdf"))
        export.assert_called_once_with(Path("sample.pdf"), pages)
        split.assert_called_once_with(pages)

    def test_ingest_pipeline_rejects_empty_chunk_result(self) -> None:
        page_result = PDFPageLoadResult(
            total_pages=1,
            pages_with_text=[
                Document(
                    page_content="Page text.",
                    metadata={"source": "sample.pdf", "page": 0},
                )
            ],
            empty_page_numbers=[],
        )

        with (
            patch("src.ingest.validate_ingest_preconditions"),
            patch("src.ingest.load_pdf_pages", return_value=page_result),
            patch("src.ingest.export_pages_markdown"),
            patch("src.ingest.chunk_pdf_pages", return_value=[]),
        ):
            with self.assertRaisesRegex(PDFChunkingError, "não gerou chunks"):
                ingest_pdf()


class PDFInspectionTests(unittest.TestCase):
    def test_inspection_exports_markdown_and_reports_blank_pages(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            pdf_path = Path(directory) / "document.pdf"
            pdf_path.write_bytes(b"placeholder")
            output_dir = Path(directory) / "ingest"
            loaded_pages = [
                Document(
                    page_content="Texto da página 1.",
                    metadata={"source": str(pdf_path), "page": 0},
                ),
                Document(
                    page_content=" \n ",
                    metadata={"source": str(pdf_path), "page": 1},
                ),
                Document(
                    page_content="Texto da página 3.",
                    metadata={"source": str(pdf_path), "page": 2},
                ),
            ]
            with (
                patch.dict(
                    os.environ,
                    {"PDF_PATH": str(pdf_path)},
                    clear=True,
                ),
                patch("src.ingest.load_dotenv"),
                patch("src.ingest.PyPDFLoader") as loader_class,
                patch("src.ingest.MARKDOWN_OUTPUT_DIR", output_dir),
                patch("src.ingest.chunk_pdf_pages") as chunker,
            ):
                loader_class.return_value.load.return_value = loaded_pages
                result = inspect_pdf()
            markdown_text = result.markdown_path.read_text(encoding="utf-8")

        self.assertEqual(result.total_pages, 3)
        self.assertEqual(result.pdf_path, pdf_path)
        self.assertEqual(
            [page.metadata["page"] for page in result.pages_with_text],
            [0, 2],
        )
        self.assertEqual(result.empty_page_numbers, [1])
        self.assertEqual(result.markdown_path, output_dir / "document.md")
        self.assertEqual(
            markdown_text,
            render_pages_markdown([loaded_pages[0], loaded_pages[2]]),
        )
        chunker.assert_not_called()


class PDFChunkPreviewTests(unittest.TestCase):
    @staticmethod
    def page(content: str, page_number: int) -> Document:
        return Document(
            page_content=content,
            metadata={"source": "sample.pdf", "page": page_number},
        )

    def test_render_includes_full_chunks_offsets_and_effective_overlap(self) -> None:
        pages = [self.page("A " * 900, 0)]
        chunks = chunk_pdf_pages_with_spans(pages)

        report = render_chunks_markdown(pages, chunks)

        self.assertIn("# Prévia dos chunks", report)
        self.assertIn("não fazem parte do texto dos chunks", report)
        self.assertIn("Conteúdo integral dos chunks", report)
        self.assertIn("Intervalo na página", report)
        self.assertIn("Overlap efetivo", report)
        for chunk_span in chunks:
            self.assertIn(chunk_span.document.page_content, report)

    def test_export_creates_and_reuses_chunk_report_without_overwrite(
        self,
    ) -> None:
        pages = [self.page("A " * 900, 0)]
        chunks = chunk_pdf_pages_with_spans(pages)

        with tempfile.TemporaryDirectory() as directory:
            pdf_path = Path(directory) / "document.pdf"
            output_dir = Path(directory) / "ingest"
            with patch("src.ingest.MARKDOWN_OUTPUT_DIR", output_dir):
                report_path = export_chunks_markdown(pdf_path, pages, chunks)
                self.assertEqual(
                    report_path,
                    output_dir / "document.chunks.md",
                )
                self.assertEqual(
                    report_path.read_text(encoding="utf-8"),
                    render_chunks_markdown(pages, chunks),
                )
                self.assertEqual(
                    export_chunks_markdown(pdf_path, pages, chunks),
                    report_path,
                )

    def test_export_refuses_to_overwrite_divergent_chunk_report(self) -> None:
        pages = [self.page("A " * 900, 0)]
        chunks = chunk_pdf_pages_with_spans(pages)

        with tempfile.TemporaryDirectory() as directory:
            pdf_path = Path(directory) / "document.pdf"
            output_dir = Path(directory) / "ingest"
            output_dir.mkdir()
            report_path = output_dir / "document.chunks.md"
            report_path.write_text("Relatório existente", encoding="utf-8")
            with patch("src.ingest.MARKDOWN_OUTPUT_DIR", output_dir):
                with self.assertRaisesRegex(MarkdownExportError, "já existe"):
                    export_chunks_markdown(pdf_path, pages, chunks)
            self.assertEqual(
                report_path.read_text(encoding="utf-8"),
                "Relatório existente",
            )

    def test_preview_reuses_inspection_and_generates_local_report(self) -> None:
        pages = [
            self.page("Texto de página. " * 100, 0),
            self.page("Outra página. " * 100, 1),
        ]
        inspection = PDFInspectionResult(
            pdf_path=Path("sample.pdf"),
            total_pages=2,
            pages_with_text=pages,
            empty_page_numbers=[],
            markdown_path=Path("sample.md"),
        )

        with (
            tempfile.TemporaryDirectory() as directory,
            patch("src.ingest.MARKDOWN_OUTPUT_DIR", Path(directory)),
            patch("src.ingest.inspect_pdf", return_value=inspection) as inspect,
        ):
            result = preview_pdf_chunks()

        inspect.assert_called_once_with()
        self.assertEqual(result.inspection, inspection)
        self.assertEqual(
            result.markdown_path,
            Path(directory) / "sample.chunks.md",
        )
        self.assertEqual(result.validation.chunks_by_page, {0: 2, 1: 2})


class SupervisedSimulationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.pages = [
            Document(
                page_content="Primeiro texto.",
                metadata={"source": "sample.pdf", "page": 0},
            ),
            Document(
                page_content="Segundo texto.",
                metadata={"source": "sample.pdf", "page": 1},
            ),
        ]
        self.inspection = PDFInspectionResult(
            pdf_path=Path("sample.pdf"),
            total_pages=2,
            pages_with_text=self.pages,
            empty_page_numbers=[],
            markdown_path=Path("sample.md"),
        )

    def preview(self, directory: str) -> PDFChunkPreviewResult:
        with (
            patch("src.ingest.MARKDOWN_OUTPUT_DIR", Path(directory)),
            patch("src.ingest.inspect_pdf", return_value=self.inspection),
        ):
            return preview_pdf_chunks()

    def test_approval_sends_exact_preview_texts_in_order(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            preview = self.preview(directory)
            with (
                patch("sys.stdin.isatty", return_value=True),
                patch("builtins.input", return_value="S"),
                patch(
                    "src.ingest.simulate_document_embeddings",
                    return_value=[[1.0], [2.0]],
                ) as provider,
                patch("src.ingest.chunk_pdf_pages_with_spans") as split,
            ):
                count = run_supervised_simulation(preview)

        self.assertEqual(count, 2)
        provider.assert_called_once_with(["Primeiro texto.", "Segundo texto."])
        split.assert_not_called()

    def test_refusal_missing_confirmation_and_interrupt_block_provider(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            preview = self.preview(directory)
            for answer in ("N", EOFError(), KeyboardInterrupt()):
                with self.subTest(answer=repr(answer)):
                    with (
                        patch("sys.stdin.isatty", return_value=True),
                        patch("builtins.input") as prompt,
                        patch("src.ingest.simulate_document_embeddings") as provider,
                    ):
                        if isinstance(answer, BaseException):
                            prompt.side_effect = answer
                        else:
                            prompt.return_value = answer
                        with self.assertRaises(SupervisedIngestionError):
                            run_supervised_simulation(preview)
                        provider.assert_not_called()

    def test_noninteractive_execution_blocks_prompt_and_provider(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            preview = self.preview(directory)
            with (
                patch("sys.stdin.isatty", return_value=False),
                patch("builtins.input") as prompt,
                patch("src.ingest.simulate_document_embeddings") as provider,
            ):
                with self.assertRaisesRegex(SupervisedIngestionError, "interativo"):
                    run_supervised_simulation(preview)
                prompt.assert_not_called()
                provider.assert_not_called()

    def test_invalid_input_reprompts_before_provider_call(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            preview = self.preview(directory)
            output = StringIO()
            with (
                patch("sys.stdin.isatty", return_value=True),
                patch("builtins.input", side_effect=["A", "", "s"]) as prompt,
                patch(
                    "src.ingest.simulate_document_embeddings",
                    return_value=[[1.0], [2.0]],
                ) as provider,
                redirect_stdout(output),
            ):
                self.assertEqual(run_supervised_simulation(preview), 2)
            self.assertEqual(prompt.call_count, 3)
            self.assertEqual(output.getvalue().count("Resposta inválida"), 2)
            provider.assert_called_once_with(["Primeiro texto.", "Segundo texto."])

    def test_invalid_input_then_refusal_never_calls_provider(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            preview = self.preview(directory)
            with (
                patch("sys.stdin.isatty", return_value=True),
                patch("builtins.input", side_effect=["A", "n"]) as prompt,
                patch("src.ingest.simulate_document_embeddings") as provider,
                redirect_stdout(StringIO()) as output,
            ):
                with self.assertRaisesRegex(
                    SupervisedIngestionError,
                    "não aprovados",
                ):
                    run_supervised_simulation(preview)
                self.assertIn("Resposta inválida", output.getvalue())
                self.assertEqual(prompt.call_count, 2)
                provider.assert_not_called()

    def test_provider_failure_and_wrong_count_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            preview = self.preview(directory)
            for result in (RuntimeError("private text"), [[1.0]]):
                with self.subTest(result=repr(result)):
                    with (
                        patch("sys.stdin.isatty", return_value=True),
                        patch("builtins.input", return_value="s"),
                        patch("src.ingest.simulate_document_embeddings") as provider,
                    ):
                        if isinstance(result, Exception):
                            provider.side_effect = result
                        else:
                            provider.return_value = result
                        with self.assertRaises(SupervisedIngestionError) as raised:
                            run_supervised_simulation(preview)
                        self.assertNotIn("private text", str(raised.exception))

    def test_command_shows_reports_then_runs_simulation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            preview = self.preview(directory)
            output = StringIO()

            def approve(_: str) -> str:
                self.assertIn("Markdown da extração validado:", output.getvalue())
                self.assertIn("Prévia integral dos chunks:", output.getvalue())
                return "s"

            with (
                patch("src.ingest.preview_pdf_chunks", return_value=preview),
                patch("sys.stdin.isatty", return_value=True),
                patch("builtins.input", side_effect=approve),
                redirect_stdout(output),
            ):
                main(["--simulate-supervised"])

        self.assertIn("2 vetores fictícios em memória", output.getvalue())
        self.assertIn("nenhum embedding real ou dado persistido", output.getvalue())

    def test_real_supervised_cli_calls_provider_only_after_approval(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            preview = self.preview(directory)
            output = StringIO()
            stderr = StringIO()
            provider = MagicMock()
            provider.embed_documents.return_value = [
                [1.0] + [0.0] * (OUTPUT_DIMENSIONALITY - 1),
                [0.0, 1.0] + [0.0] * (OUTPUT_DIMENSIONALITY - 2),
            ]
            environment = {
                "PDF_PATH": "sample.pdf",
                "GOOGLE_API_KEY": "unit-test-api-key",
                "GOOGLE_EMBEDDING_MODEL": "unit-test-embedding-model",
            }

            def approve(prompt: str) -> str:
                self.assertIn("2 chunks", prompt)
                self.assertIn("Google Gemini", prompt)
                self.assertIn("Modo supervisionado", output.getvalue())
                self.assertNotIn("DATABASE_URL", os.environ)
                factory.assert_not_called()
                return "S"

            with (
                patch.dict(os.environ, environment, clear=True),
                patch("src.ingest.validate_supervised_preconditions") as preconditions,
                patch("src.ingest.preview_pdf_chunks", return_value=preview),
                patch("src.ingest.MARKDOWN_OUTPUT_DIR", Path(directory)),
                patch("src.ingest._create_gemini_embeddings", return_value=provider)
                as factory,
                patch("sys.stdin.isatty", return_value=True),
                patch("builtins.input", side_effect=approve),
                redirect_stdout(output),
                redirect_stderr(stderr),
            ):
                main(["--supervised"])

            artifact_files = list(
                Path(directory).glob("sample.embeddings.*.json")
            )
            self.assertEqual(len(artifact_files), 1)
            payload = json.loads(
                artifact_files[0].read_text(encoding="utf-8")
            )
            self.assertEqual(payload["chunk_count"], 2)

        preconditions.assert_called_once_with()
        factory.assert_called_once_with()
        provider.embed_documents.assert_called_once_with(
            ["Primeiro texto.", "Segundo texto."]
        )
        self.assertIn("Artefato JSON de embeddings:", output.getvalue())
        self.assertIn(
            "2 embeddings salvos no artefato",
            output.getvalue(),
        )
        self.assertIn("nenhum dado foi persistido no PostgreSQL", output.getvalue())
        self.assertEqual(stderr.getvalue(), "")

    def test_real_supervised_refusal_never_creates_provider(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            preview = self.preview(directory)
            stderr = StringIO()

            with (
                patch("src.ingest.validate_supervised_preconditions"),
                patch("src.ingest.preview_pdf_chunks", return_value=preview),
                patch("src.ingest._create_gemini_embeddings") as factory,
                patch("sys.stdin.isatty", return_value=True),
                patch("builtins.input", return_value="N"),
                redirect_stderr(stderr),
            ):
                with self.assertRaises(SystemExit) as raised:
                    main(["--supervised"])

        self.assertEqual(raised.exception.code, 1)
        factory.assert_not_called()
        self.assertIn("Chunks não aprovados", stderr.getvalue())

    def test_real_supervised_precondition_failure_blocks_preview_and_provider(
        self,
    ) -> None:
        stderr = StringIO()
        with (
            patch(
                "src.ingest.validate_supervised_preconditions",
                side_effect=IngestionPreconditionError(
                    "Configure GOOGLE_API_KEY."
                ),
            ),
            patch("src.ingest.preview_pdf_chunks") as preview,
            patch("src.ingest._create_gemini_embeddings") as factory,
            redirect_stderr(stderr),
        ):
            with self.assertRaises(SystemExit) as raised:
                main(["--supervised"])

        self.assertEqual(raised.exception.code, 1)
        self.assertIn(
            "Pré-condições da ingestão supervisionada não atendidas",
            stderr.getvalue(),
        )
        preview.assert_not_called()
        factory.assert_not_called()


class EmbeddingArtifactExportTests(unittest.TestCase):
    setUp = SupervisedSimulationTests.setUp
    preview = SupervisedSimulationTests.preview

    @staticmethod
    def unit_vectors() -> list[list[float]]:
        return [
            [1.0] + [0.0] * (OUTPUT_DIMENSIONALITY - 1),
            [0.0, 1.0] + [0.0] * (OUTPUT_DIMENSIONALITY - 2),
        ]

    def test_exports_timestamped_json_with_chunks_metadata_and_vectors(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            preview = self.preview(directory)
            generated_at = datetime(
                2026,
                12,
                12,
                12,
                0,
                0,
                123456,
                tzinfo=timezone.utc,
            )
            with (
                patch("src.ingest.MARKDOWN_OUTPUT_DIR", Path(directory)),
                patch("src.ingest.datetime") as datetime_mock,
            ):
                datetime_mock.now.return_value = generated_at
                artifact_path = export_embeddings_json(
                    preview,
                    self.unit_vectors(),
                    model="gemini-test-model",
                    token_budget_per_minute=25_000,
                )

            self.assertEqual(
                artifact_path.name,
                "sample.embeddings.20261212T120000.123456Z.json",
            )
            self.assertTrue(artifact_path.is_file())
            payload = json.loads(artifact_path.read_text(encoding="utf-8"))

        self.assertEqual(payload["schema_version"], 1)
        self.assertEqual(payload["generated_at_utc"], "2026-12-12T12:00:00.123456Z")
        self.assertEqual(payload["source_pdf"], "sample.pdf")
        self.assertEqual(
            payload["embedding"],
            {
                "model": "gemini-test-model",
                "dimension": OUTPUT_DIMENSIONALITY,
                "task_type": DOCUMENT_TASK_TYPE,
                "normalization": "L2",
            },
        )
        self.assertEqual(payload["token_budget_per_minute"], 25_000)
        self.assertEqual(payload["chunk_count"], 2)
        self.assertEqual(
            [chunk["text"] for chunk in payload["chunks"]],
            ["Primeiro texto.", "Segundo texto."],
        )
        self.assertEqual(
            payload["chunks"][0]["metadata"],
            {"source": "sample.pdf", "page": 0, "chunk_index": 0},
        )
        self.assertEqual(payload["chunks"][0]["embedding"], self.unit_vectors()[0])
        self.assertEqual(payload["chunks"][1]["embedding"], self.unit_vectors()[1])

    def test_keeps_existing_timestamped_artifact_without_overwriting(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            preview = self.preview(directory)
            fixed_time = datetime(
                2026,
                12,
                12,
                12,
                0,
                0,
                123456,
                tzinfo=timezone.utc,
            )
            with (
                patch("src.ingest.MARKDOWN_OUTPUT_DIR", Path(directory)),
                patch("src.ingest.datetime") as datetime_mock,
            ):
                datetime_mock.now.return_value = fixed_time
                artifact_path = export_embeddings_json(
                    preview,
                    self.unit_vectors(),
                    model="gemini-test-model",
                    token_budget_per_minute=25_000,
                )
                original_content = artifact_path.read_bytes()

                with self.assertRaisesRegex(
                    EmbeddingArtifactError,
                    "nenhum arquivo foi sobrescrito",
                ):
                    export_embeddings_json(
                        preview,
                        self.unit_vectors(),
                        model="gemini-test-model",
                        token_budget_per_minute=25_000,
                    )

            self.assertEqual(artifact_path.read_bytes(), original_content)

    def test_preserves_snapshots_from_separate_runs(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            preview = self.preview(directory)
            generated_times = [
                datetime(
                    2026,
                    12,
                    12,
                    12,
                    0,
                    second,
                    tzinfo=timezone.utc,
                )
                for second in (0, 1)
            ]
            with (
                patch("src.ingest.MARKDOWN_OUTPUT_DIR", Path(directory)),
                patch("src.ingest.datetime") as datetime_mock,
            ):
                datetime_mock.now.side_effect = generated_times
                first_artifact = export_embeddings_json(
                    preview,
                    self.unit_vectors(),
                    model="gemini-test-model",
                    token_budget_per_minute=25_000,
                )
                first_content = first_artifact.read_bytes()
                second_artifact = export_embeddings_json(
                    preview,
                    self.unit_vectors(),
                    model="gemini-test-model",
                    token_budget_per_minute=25_000,
                )

            self.assertNotEqual(first_artifact, second_artifact)
            self.assertTrue(first_artifact.is_file())
            self.assertTrue(second_artifact.is_file())
            self.assertEqual(first_artifact.read_bytes(), first_content)
            self.assertEqual(
                len(list(Path(directory).glob("sample.embeddings.*.json"))),
                2,
            )

    def test_rejects_incomplete_or_invalid_vectors_without_writing_json(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            preview = self.preview(directory)
            invalid_vectors = (
                ([self.unit_vectors()[0]], "quantidade"),
                ([[1.0], self.unit_vectors()[1]], "dimensões"),
                ([[0.0] * OUTPUT_DIMENSIONALITY, self.unit_vectors()[1]], "L2"),
            )
            with patch("src.ingest.MARKDOWN_OUTPUT_DIR", Path(directory)):
                for vectors, error_text in invalid_vectors:
                    with self.subTest(error_text=error_text):
                        with self.assertRaisesRegex(
                            EmbeddingArtifactError,
                            error_text,
                        ):
                            export_embeddings_json(
                                preview,
                                vectors,
                                model="gemini-test-model",
                                token_budget_per_minute=25_000,
                            )
            self.assertEqual(list(Path(directory).glob("*.json")), [])


class EmbeddingArtifactLoadTests(unittest.TestCase):
    @staticmethod
    def payload() -> dict[str, object]:
        return {
            "schema_version": 1,
            "source_pdf": "sample.pdf",
            "embedding": {
                "model": "gemini-test-model",
                "dimension": OUTPUT_DIMENSIONALITY,
                "task_type": DOCUMENT_TASK_TYPE,
                "normalization": "L2",
            },
            "chunk_count": 2,
            "chunks": [
                {
                    "text": f"Texto {index}.",
                    "metadata": {
                        "source": "sample.pdf",
                        "page": index,
                        "chunk_index": index,
                    },
                    "embedding": (
                        [1.0] + [0.0] * (OUTPUT_DIMENSIONALITY - 1)
                    ),
                }
                for index in range(2)
            ],
        }

    def test_loads_valid_snapshot_preserving_order_metadata_and_vectors(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "snapshot.json"
            path.write_text(json.dumps(self.payload()), encoding="utf-8")

            artifact = load_embeddings_json(path)

        self.assertEqual(artifact.source_pdf, "sample.pdf")
        self.assertEqual(
            artifact.embedding["model"],
            "gemini-test-model",
        )
        self.assertEqual(
            [chunk.page_content for chunk in artifact.chunks],
            ["Texto 0.", "Texto 1."],
        )
        self.assertEqual(
            [chunk.metadata["chunk_index"] for chunk in artifact.chunks],
            [0, 1],
        )
        self.assertEqual(len(artifact.vectors), 2)
        self.assertTrue(
            all(len(vector) == OUTPUT_DIMENSIONALITY for vector in artifact.vectors)
        )

    def test_rejects_invalid_snapshot_without_external_services(self) -> None:
        invalid_mutations = (
            ("schema", lambda payload: payload.update(schema_version=2)),
            ("count", lambda payload: payload.update(chunk_count=3)),
            (
                "order",
                lambda payload: payload["chunks"][1]["metadata"].update(
                    chunk_index=0
                ),
            ),
            (
                "metadata",
                lambda payload: payload["chunks"][0]["metadata"].pop("source"),
            ),
            (
                "dimension",
                lambda payload: payload["chunks"][0].update(embedding=[1.0]),
            ),
            (
                "normalization",
                lambda payload: payload["chunks"][0].update(
                    embedding=[0.0] * OUTPUT_DIMENSIONALITY
                ),
            ),
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "snapshot.json"
            for label, mutate in invalid_mutations:
                with self.subTest(label=label):
                    payload = self.payload()
                    mutate(payload)
                    path.write_text(json.dumps(payload), encoding="utf-8")
                    with self.assertRaises(EmbeddingArtifactError):
                        load_embeddings_json(path)

    def test_rejects_missing_or_malformed_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "snapshot.json"
            with self.assertRaises(EmbeddingArtifactError):
                load_embeddings_json(path)

            path.write_text("{not-json", encoding="utf-8")
            with self.assertRaises(EmbeddingArtifactError):
                load_embeddings_json(path)


class PostgresSnapshotIngestionTests(unittest.TestCase):
    @staticmethod
    def artifact() -> EmbeddingArtifact:
        vector = [1.0] + [0.0] * (OUTPUT_DIMENSIONALITY - 1)
        return EmbeddingArtifact(
            source_pdf="sample.pdf",
            embedding={
                "model": "gemini-test-model",
                "dimension": OUTPUT_DIMENSIONALITY,
                "task_type": DOCUMENT_TASK_TYPE,
                "normalization": "L2",
            },
            chunks=[
                Document(
                    page_content="Persistir este chunk.",
                    metadata={
                        "source": "sample.pdf",
                        "page": 0,
                        "chunk_index": 0,
                    },
                )
            ],
            vectors=[vector],
        )

    @staticmethod
    def readonly_connection() -> tuple[MagicMock, MagicMock]:
        engine = MagicMock()
        connection = MagicMock()
        engine.connect.return_value.__enter__.return_value = connection
        connection.begin.return_value.__enter__.return_value = MagicMock()
        connection.begin.return_value.__enter__.return_value.__exit__.return_value = (
            False
        )
        return engine, connection

    def test_preflight_checks_database_and_collection_read_only(self) -> None:
        engine, connection = self.readonly_connection()
        identity = MagicMock()
        identity.one.return_value = ("rag", "postgres", "cluster-id")
        extension = MagicMock()
        extension.scalar_one_or_none.return_value = "0.8.7"
        tables = MagicMock()
        tables.one.return_value = (None, None)
        connection.execute.side_effect = [
            MagicMock(),
            identity,
            extension,
            tables,
        ]

        with patch("sqlalchemy.create_engine", return_value=engine):
            result = preflight_postgres_collection(
                "postgresql+psycopg://safe-test-url",
                "project_collection",
            )

        self.assertEqual(result.database, "rag")
        self.assertEqual(result.user, "postgres")
        self.assertEqual(result.cluster_identifier, "cluster-id")
        self.assertEqual(result.pgvector_version, "0.8.7")
        self.assertFalse(result.collection_exists)
        self.assertEqual(result.collection_embedding_count, 0)
        self.assertIn(
            "SET TRANSACTION READ ONLY",
            str(connection.execute.call_args_list[0].args[0]),
        )
        engine.dispose.assert_called_once_with()

    def test_preflight_rejects_database_outside_project(self) -> None:
        engine, connection = self.readonly_connection()
        identity = MagicMock()
        identity.one.return_value = ("other_db", "postgres", "cluster-id")
        connection.execute.side_effect = [MagicMock(), identity]

        with (
            patch("sqlalchemy.create_engine", return_value=engine),
            self.assertRaisesRegex(PostgresIngestionError, "não aponta"),
        ):
            preflight_postgres_collection(
                "postgresql+psycopg://safe-test-url",
                "project_collection",
            )

        engine.dispose.assert_called_once_with()

    def test_preflight_logs_full_traceback_with_database_password_redacted(
        self,
    ) -> None:
        database_url = (
            "postgresql+psycopg://postgres:unit-secret@127.0.0.1:5434/rag"
        )
        with (
            patch(
                "sqlalchemy.create_engine",
                side_effect=RuntimeError(f"connection failed for {database_url}"),
            ),
            self.assertLogs("src.ingest", level="ERROR") as captured,
            self.assertRaisesRegex(PostgresIngestionError, "RuntimeError"),
        ):
            preflight_postgres_collection(database_url, "project_collection")

        diagnostic = "\n".join(captured.output)
        self.assertIn("Traceback (most recent call last)", diagnostic)
        self.assertIn("RuntimeError: connection failed", diagnostic)
        self.assertNotIn("unit-secret", diagnostic)
        self.assertIn("postgres:***@", diagnostic)

    def test_persistence_uses_snapshot_vectors_and_confirms_database_rows(
        self,
    ) -> None:
        artifact = self.artifact()
        vector_text = "[" + ",".join(str(value) for value in artifact.vectors[0]) + "]"
        rows = [
            (
                artifact.chunks[0].page_content,
                artifact.chunks[0].metadata,
                OUTPUT_DIMENSIONALITY,
                vector_text,
            )
        ]
        engine, connection = self.readonly_connection()
        verification = MagicMock()
        verification.all.return_value = rows
        connection.execute.side_effect = [MagicMock(), verification]
        store = MagicMock()
        store._engine = None
        embedding_function = MagicMock()
        preflight_result = PostgresPreflightResult(
            database="rag",
            user="postgres",
            cluster_identifier="cluster-id",
            pgvector_version="0.8.7",
            collection_exists=False,
            collection_embedding_count=0,
        )

        with (
            patch(
                "src.ingest.preflight_postgres_collection",
                return_value=preflight_result,
            ) as preflight,
            patch(
                "langchain_postgres.vectorstores.PGVector.from_embeddings",
                return_value=store,
            ) as from_embeddings,
            patch("sqlalchemy.create_engine", return_value=engine),
        ):
            result = persist_snapshot_to_postgres(
                artifact,
                database_url="postgresql+psycopg://safe-test-url",
                collection_name="project_collection",
                embedding_function=embedding_function,
            )

        preflight.assert_called_once_with(
            "postgresql+psycopg://safe-test-url",
            "project_collection",
        )
        self.assertEqual(result.collection_embedding_count, 1)
        self.assertEqual(
            from_embeddings.call_args.kwargs["text_embeddings"],
            [(artifact.chunks[0].page_content, artifact.vectors[0])],
        )
        self.assertEqual(
            from_embeddings.call_args.kwargs["metadatas"],
            [artifact.chunks[0].metadata],
        )
        self.assertTrue(from_embeddings.call_args.kwargs["pre_delete_collection"])
        self.assertFalse(from_embeddings.call_args.kwargs["create_extension"])
        self.assertEqual(
            from_embeddings.call_args.kwargs["embedding"],
            embedding_function,
        )
        engine.dispose.assert_called_once_with()

    def test_persistence_fails_confirmation_on_count_mismatch(self) -> None:
        artifact = self.artifact()
        engine, connection = self.readonly_connection()
        verification = MagicMock()
        verification.all.return_value = []
        connection.execute.side_effect = [MagicMock(), verification]
        store = MagicMock()
        store._engine = None
        preflight_result = PostgresPreflightResult(
            database="rag",
            user="postgres",
            cluster_identifier="cluster-id",
            pgvector_version="0.8.7",
            collection_exists=False,
            collection_embedding_count=0,
        )

        with (
            patch(
                "src.ingest.preflight_postgres_collection",
                return_value=preflight_result,
            ),
            patch(
                "langchain_postgres.vectorstores.PGVector.from_embeddings",
                return_value=store,
            ),
            patch("sqlalchemy.create_engine", return_value=engine),
            self.assertRaisesRegex(PostgresIngestionError, "quantidade persistida"),
        ):
            persist_snapshot_to_postgres(
                artifact,
                database_url="postgresql+psycopg://safe-test-url",
                collection_name="project_collection",
                embedding_function=MagicMock(),
            )

    def test_snapshot_configuration_requires_same_embedding_model(self) -> None:
        artifact = self.artifact()
        environment = {
            "DATABASE_URL": "postgresql+psycopg://safe-test-url",
            "PG_VECTOR_COLLECTION_NAME": "project_collection",
            "GOOGLE_API_KEY": "unit-test-key",
            "GOOGLE_EMBEDDING_MODEL": "different-model",
        }
        with (
            patch("src.ingest.load_dotenv"),
            patch.dict(os.environ, environment, clear=True),
            self.assertRaisesRegex(PostgresIngestionError, "difere"),
        ):
            validate_snapshot_persistence_preconditions(artifact)

    def test_snapshot_replacement_requires_interactive_approval(self) -> None:
        artifact = self.artifact()
        preflight_result = PostgresPreflightResult(
            database="rag",
            user="postgres",
            cluster_identifier="cluster-id",
            pgvector_version="0.8.7",
            collection_exists=True,
            collection_embedding_count=9,
        )
        with (
            patch("src.ingest.load_embeddings_json", return_value=artifact),
            patch(
                "src.ingest.validate_snapshot_persistence_preconditions",
                return_value=("postgresql+psycopg://safe-test-url", "project_collection"),
            ),
            patch(
                "src.ingest.preflight_postgres_collection",
                return_value=preflight_result,
            ),
            patch("src.ingest.persist_snapshot_to_postgres") as persist,
            patch("sys.stdin.isatty", return_value=False),
            redirect_stdout(StringIO()),
            self.assertRaisesRegex(PostgresIngestionError, "terminal"),
        ):
            run_snapshot_persistence(Path("snapshot.json"))

        persist.assert_not_called()

    def test_snapshot_replacement_approves_only_after_showing_scope(self) -> None:
        artifact = self.artifact()
        preflight_result = PostgresPreflightResult(
            database="rag",
            user="postgres",
            cluster_identifier="cluster-id",
            pgvector_version="0.8.7",
            collection_exists=True,
            collection_embedding_count=9,
        )
        with (
            patch("src.ingest.load_embeddings_json", return_value=artifact),
            patch(
                "src.ingest.validate_snapshot_persistence_preconditions",
                return_value=("postgresql+psycopg://safe-test-url", "project_collection"),
            ),
            patch(
                "src.ingest.preflight_postgres_collection",
                return_value=preflight_result,
            ),
            patch(
                "src.ingest.persist_snapshot_to_postgres",
                return_value=preflight_result,
            ) as persist,
            patch("sys.stdin.isatty", return_value=True),
            patch("builtins.input", side_effect=["?", "s"]),
            redirect_stdout(StringIO()) as stdout,
        ):
            result = run_snapshot_persistence(Path("snapshot.json"))

        self.assertIs(result, preflight_result)
        persist.assert_called_once()
        self.assertIn("9 embeddings atuais serão removidos", stdout.getvalue())
        self.assertIn("Nenhuma outra collection ou volume", stdout.getvalue())
        self.assertIn("Resposta inválida", stdout.getvalue())


class AutomaticIngestionTests(unittest.TestCase):
    def test_automatic_embedding_call_does_not_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            fixture = SupervisedSimulationTests()
            fixture.setUp()
            preview = fixture.preview(directory)
            provider = MagicMock()
            provider.embed_documents.return_value = [
                [1.0] + [0.0] * (OUTPUT_DIMENSIONALITY - 1),
                [1.0] + [0.0] * (OUTPUT_DIMENSIONALITY - 1),
            ]
            with patch("src.ingest._approve_supervised_chunks") as approve:
                vectors = embed_approved_chunks(
                    preview,
                    lambda: provider,
                    require_approval=False,
                )

        approve.assert_not_called()
        provider.embed_documents.assert_called_once_with(
            ["Primeiro texto.", "Segundo texto."]
        )
        self.assertEqual(len(vectors), 2)

    def test_automatic_flow_preflights_before_embeddings_and_persists_snapshot(
        self,
    ) -> None:
        preview = MagicMock()
        preview.chunks = [MagicMock(), MagicMock()]
        artifact = PostgresSnapshotIngestionTests.artifact()
        persistence = PostgresPreflightResult(
            database="rag",
            user="postgres",
            cluster_identifier="cluster-id",
            pgvector_version="0.8.7",
            collection_exists=True,
            collection_embedding_count=2,
        )
        provider_factory = MagicMock()
        events: list[str] = []
        environment = {
            "PDF_PATH": "sample.pdf",
            "GOOGLE_API_KEY": "test-key",
            "GOOGLE_EMBEDDING_MODEL": "gemini-test-model",
            "GOOGLE_EMBEDDING_TPM_LIMIT": "25000",
            "DATABASE_URL": "postgresql+psycopg://safe-test-url",
            "PG_VECTOR_COLLECTION_NAME": "project_collection",
        }

        with (
            patch.dict(os.environ, environment, clear=True),
            patch("src.ingest.load_dotenv"),
            patch(
                "src.ingest.validate_ingest_preconditions",
                side_effect=lambda: events.append("configuration"),
            ),
            patch(
                "src.ingest.preview_pdf_chunks",
                side_effect=lambda: (events.append("reports_and_chunks") or preview),
            ),
            patch(
                "src.ingest.preflight_postgres_collection",
                side_effect=lambda *_: (events.append("preflight") or persistence),
            ),
            patch(
                "src.ingest._find_reusable_embeddings_snapshot",
                side_effect=lambda *_args, **_kwargs: (
                    events.append("snapshot_lookup") or None
                ),
            ),
            patch(
                "src.ingest.embed_approved_chunks",
                side_effect=lambda *_args, **kwargs: (
                    events.append("embeddings")
                    or self.assertFalse(kwargs["require_approval"])
                    or artifact.vectors
                ),
            ) as embed,
            patch(
                "src.ingest.export_embeddings_json",
                side_effect=lambda *_args, **_kwargs: (
                    events.append("snapshot") or Path("snapshot.json")
                ),
            ),
            patch(
                "src.ingest.load_embeddings_json",
                side_effect=lambda _path: (events.append("snapshot_validation") or artifact),
            ),
            patch(
                "src.ingest.persist_snapshot_to_postgres",
                side_effect=lambda *_args, **_kwargs: (
                    events.append("persistence") or persistence
                ),
            ) as persist,
        ):
            result = run_automatic_ingestion(provider_factory)

        self.assertIsInstance(result, AutomaticIngestionResult)
        self.assertIs(result.preview, preview)
        self.assertEqual(result.artifact_path, Path("snapshot.json"))
        self.assertFalse(result.snapshot_reused)
        self.assertIs(result.persistence, persistence)
        self.assertEqual(
            events,
            [
                "configuration",
                "reports_and_chunks",
                "preflight",
                "snapshot_lookup",
                "embeddings",
                "snapshot",
                "snapshot_validation",
                "persistence",
            ],
        )
        self.assertIs(embed.call_args.args[1], provider_factory)
        persist.assert_called_once_with(
            artifact,
            database_url="postgresql+psycopg://safe-test-url",
            collection_name="project_collection",
        )

    def test_automatic_flow_reuses_matching_snapshot_without_embeddings(
        self,
    ) -> None:
        preview = MagicMock()
        preview.chunks = [MagicMock()]
        artifact = PostgresSnapshotIngestionTests.artifact()
        persistence = PostgresPreflightResult(
            database="rag",
            user="postgres",
            cluster_identifier="cluster-id",
            pgvector_version="0.8.7",
            collection_exists=True,
            collection_embedding_count=1,
        )
        snapshot_path = Path("existing.embeddings.json")
        environment = {
            "PDF_PATH": "sample.pdf",
            "GOOGLE_API_KEY": "test-key",
            "GOOGLE_EMBEDDING_MODEL": "gemini-test-model",
            "DATABASE_URL": "postgresql+psycopg://safe-test-url",
            "PG_VECTOR_COLLECTION_NAME": "project_collection",
        }

        with (
            patch.dict(os.environ, environment, clear=True),
            patch("src.ingest.load_dotenv"),
            patch("src.ingest.validate_ingest_preconditions"),
            patch("src.ingest.preview_pdf_chunks", return_value=preview),
            patch(
                "src.ingest.preflight_postgres_collection",
                return_value=persistence,
            ),
            patch(
                "src.ingest._find_reusable_embeddings_snapshot",
                return_value=(artifact, snapshot_path),
            ) as find_snapshot,
            patch("src.ingest.embed_approved_chunks") as embed,
            patch("src.ingest.export_embeddings_json") as export,
            patch(
                "src.ingest.persist_snapshot_to_postgres",
                return_value=persistence,
            ) as persist,
        ):
            result = run_automatic_ingestion()

        find_snapshot.assert_called_once()
        embed.assert_not_called()
        export.assert_not_called()
        persist.assert_called_once_with(
            artifact,
            database_url="postgresql+psycopg://safe-test-url",
            collection_name="project_collection",
        )
        self.assertTrue(result.snapshot_reused)
        self.assertEqual(result.artifact_path, snapshot_path)

    def test_snapshot_lookup_prefers_explicit_path_and_validates_input(
        self,
    ) -> None:
        from src.ingest import _find_reusable_embeddings_snapshot

        with tempfile.TemporaryDirectory() as directory:
            fixture = SupervisedSimulationTests()
            fixture.setUp()
            preview = fixture.preview(directory)
            artifact = EmbeddingArtifact(
                source_pdf="sample.pdf",
                embedding={"model": "gemini-test-model"},
                chunks=[span.document for span in preview.chunks],
                vectors=[
                    [1.0] + [0.0] * (OUTPUT_DIMENSIONALITY - 1)
                    for _ in preview.chunks
                ],
            )
            explicit_path = Path(directory) / "chosen.json"
            explicit_path.write_text("{}", encoding="utf-8")
            with patch(
                "src.ingest.load_embeddings_json",
                return_value=artifact,
            ) as load_snapshot:
                result = _find_reusable_embeddings_snapshot(
                    preview,
                    model="gemini-test-model",
                    explicit_path=explicit_path,
                )

        self.assertEqual(result, (artifact, explicit_path))
        load_snapshot.assert_called_once_with(explicit_path)

    def test_snapshot_lookup_rejects_explicit_snapshot_for_other_chunks(
        self,
    ) -> None:
        from src.ingest import _find_reusable_embeddings_snapshot

        with tempfile.TemporaryDirectory() as directory:
            fixture = SupervisedSimulationTests()
            fixture.setUp()
            preview = fixture.preview(directory)
            explicit_path = Path(directory) / "chosen.json"
            explicit_path.touch()
            artifact = PostgresSnapshotIngestionTests.artifact()
            with (
                patch("src.ingest.load_embeddings_json", return_value=artifact),
                self.assertRaisesRegex(
                    EmbeddingArtifactError,
                    "não corresponde ao PDF",
                ),
            ):
                _find_reusable_embeddings_snapshot(
                    preview,
                    model="gemini-test-model",
                    explicit_path=explicit_path,
                )

    def test_snapshot_lookup_uses_newest_matching_timestamped_file(self) -> None:
        from src.ingest import _find_reusable_embeddings_snapshot

        with tempfile.TemporaryDirectory() as directory:
            fixture = SupervisedSimulationTests()
            fixture.setUp()
            preview = fixture.preview(directory)
            artifact = EmbeddingArtifact(
                source_pdf="sample.pdf",
                embedding={"model": "gemini-test-model"},
                chunks=[span.document for span in preview.chunks],
                vectors=[
                    [1.0] + [0.0] * (OUTPUT_DIMENSIONALITY - 1)
                    for _ in preview.chunks
                ],
            )
            older = Path(directory) / "sample.embeddings.20260101T000000Z.json"
            newer = Path(directory) / "sample.embeddings.20260201T000000Z.json"
            older.touch()
            newer.touch()
            with (
                patch("src.ingest.MARKDOWN_OUTPUT_DIR", Path(directory)),
                patch("src.ingest.load_embeddings_json", return_value=artifact) as load,
            ):
                result = _find_reusable_embeddings_snapshot(
                    preview,
                    model="gemini-test-model",
                )

        self.assertEqual(result, (artifact, newer))
        load.assert_called_once_with(newer)

    def test_cli_forwards_explicit_snapshot_to_automatic_mode(self) -> None:
        result = AutomaticIngestionResult(
            preview=MagicMock(chunks=[MagicMock()]),
            artifact_path=Path("existing.json"),
            snapshot_reused=True,
            persistence=PostgresPreflightResult(
                database="rag",
                user="postgres",
                cluster_identifier="cluster-id",
                pgvector_version="0.8.7",
                collection_exists=True,
                collection_embedding_count=1,
            ),
        )
        with (
            patch("src.ingest.run_automatic_ingestion", return_value=result) as run,
            redirect_stdout(StringIO()) as stdout,
        ):
            main(["--automatic", "--snapshot", "existing.json"])

        run.assert_called_once_with(snapshot_path=Path("existing.json"))
        self.assertIn("snapshot reutilizado", stdout.getvalue())

    def test_automatic_flow_stops_before_embeddings_when_preflight_fails(
        self,
    ) -> None:
        environment = {
            "PDF_PATH": "sample.pdf",
            "GOOGLE_API_KEY": "test-key",
            "GOOGLE_EMBEDDING_MODEL": "gemini-test-model",
            "DATABASE_URL": "postgresql+psycopg://safe-test-url",
            "PG_VECTOR_COLLECTION_NAME": "project_collection",
        }
        with (
            patch.dict(os.environ, environment, clear=True),
            patch("src.ingest.load_dotenv"),
            patch("src.ingest.validate_ingest_preconditions"),
            patch("src.ingest.preview_pdf_chunks", return_value=MagicMock()),
            patch(
                "src.ingest.preflight_postgres_collection",
                side_effect=PostgresIngestionError("Destino inválido."),
            ),
            patch("src.ingest.embed_approved_chunks") as embed,
            patch("src.ingest.persist_snapshot_to_postgres") as persist,
            self.assertRaisesRegex(PostgresIngestionError, "Destino inválido"),
        ):
            run_automatic_ingestion(MagicMock())

        embed.assert_not_called()
        persist.assert_not_called()


class SupervisedEmbeddingAdapterTests(unittest.TestCase):
    setUp = SupervisedSimulationTests.setUp
    preview = SupervisedSimulationTests.preview

    def test_approved_chunks_reach_adapter_in_order_and_return_normalized_vectors(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            preview = self.preview(directory)
            client = MagicMock()
            client.embed_documents.return_value = [
                [3.0, 4.0] + [0.0] * (OUTPUT_DIMENSIONALITY - 2),
                [0.0, 5.0] + [0.0] * (OUTPUT_DIMENSIONALITY - 2),
            ]
            with (
                patch("sys.stdin.isatty", return_value=True),
                patch("builtins.input", return_value="s"),
                patch("src.embeddings.load_dotenv") as dotenv,
                patch(
                    "src.embeddings.GoogleGenerativeAIEmbeddings",
                    return_value=client,
                ) as google_client,
                patch("src.ingest.chunk_pdf_pages_with_spans") as split,
            ):
                vectors = embed_approved_chunks(
                    preview,
                    lambda: GeminiEmbeddings(model="unit-test-model"),
                )

        dotenv.assert_called_once_with()
        google_client.assert_called_once_with(model="unit-test-model", task_type=None)
        client.embed_documents.assert_called_once_with(
            ["Primeiro texto.", "Segundo texto."],
            task_type=DOCUMENT_TASK_TYPE,
            output_dimensionality=OUTPUT_DIMENSIONALITY,
        )
        split.assert_not_called()
        self.assertEqual(len(vectors), 2)
        self.assertEqual(vectors[0][:2], [0.6, 0.8])
        self.assertEqual(vectors[1][:2], [0.0, 1.0])
        self.assertTrue(
            all(len(vector) == OUTPUT_DIMENSIONALITY for vector in vectors)
        )

    def test_token_budget_batches_chunks_and_waits_for_rolling_window(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            preview = self.preview(directory)
            now = [0.0]
            waits: list[float] = []
            calls: list[tuple[float, list[str]]] = []
            client = MagicMock()

            def embed_documents(texts: list[str]) -> list[list[float]]:
                calls.append((now[0], list(texts)))
                return [
                    [1.0] if text == "Primeiro texto." else [2.0]
                    for text in texts
                ]

            def sleep(seconds: float) -> None:
                waits.append(seconds)
                now[0] += seconds

            client.embed_documents.side_effect = embed_documents
            with (
                patch("sys.stdin.isatty", return_value=True),
                patch("builtins.input", return_value="s"),
                redirect_stdout(StringIO()),
            ):
                vectors = embed_approved_chunks(
                    preview,
                    lambda: client,
                    token_budget_per_minute=25_000,
                    token_estimator=lambda text: (
                        15_000 if text == "Primeiro texto." else 12_000
                    ),
                    clock=lambda: now[0],
                    sleeper=sleep,
                )

        self.assertEqual(
            [texts for _, texts in calls],
            [["Primeiro texto."], ["Segundo texto."]],
        )
        self.assertEqual([timestamp for timestamp, _ in calls], [0.0, 61.0])
        self.assertEqual(waits, [61.0])
        self.assertEqual(vectors, [[1.0], [2.0]])

    def test_token_budget_groups_fit_without_wait_and_preserve_order(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            preview = self.preview(directory)
            now = [0.0]
            client = MagicMock()
            client.embed_documents.side_effect = lambda texts: [
                [float(index)] for index, _ in enumerate(texts)
            ]
            sleeper = MagicMock()
            with (
                patch("sys.stdin.isatty", return_value=True),
                patch("builtins.input", return_value="s"),
                redirect_stdout(StringIO()),
            ):
                vectors = embed_approved_chunks(
                    preview,
                    lambda: client,
                    token_budget_per_minute=25_000,
                    token_estimator=lambda _: 12_000,
                    clock=lambda: now[0],
                    sleeper=sleeper,
                )

        client.embed_documents.assert_called_once_with(
            ["Primeiro texto.", "Segundo texto."]
        )
        sleeper.assert_not_called()
        self.assertEqual(vectors, [[0.0], [1.0]])

    def test_test_mode_can_bypass_tpm_wait_and_keep_token_groups(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            preview = self.preview(directory)
            now = [0.0]
            calls: list[tuple[float, list[str]]] = []
            client = MagicMock()

            def embed_documents(texts: list[str]) -> list[list[float]]:
                calls.append((now[0], list(texts)))
                return [
                    [1.0] if text == "Primeiro texto." else [2.0]
                    for text in texts
                ]

            client.embed_documents.side_effect = embed_documents
            sleeper = MagicMock()
            with (
                patch("sys.stdin.isatty", return_value=True),
                patch("builtins.input", return_value="s"),
                redirect_stdout(StringIO()),
            ):
                vectors = embed_approved_chunks(
                    preview,
                    lambda: client,
                    token_budget_per_minute=25_000,
                    token_estimator=lambda text: (
                        15_000 if text == "Primeiro texto." else 12_000
                    ),
                    wait_for_tpm_window=False,
                    clock=lambda: now[0],
                    sleeper=sleeper,
                )

        self.assertEqual(
            calls,
            [
                (0.0, ["Primeiro texto."]),
                (0.0, ["Segundo texto."]),
            ],
        )
        sleeper.assert_not_called()
        self.assertEqual(vectors, [[1.0], [2.0]])

    def test_single_chunk_over_budget_fails_before_approval_or_provider(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            preview = self.preview(directory)
            factory = MagicMock()
            with (
                patch("sys.stdin.isatty", return_value=True),
                patch("builtins.input") as prompt,
            ):
                with self.assertRaisesRegex(
                    SupervisedIngestionError,
                    "excede o orçamento configurado",
                ):
                    embed_approved_chunks(
                        preview,
                        factory,
                        token_budget_per_minute=10,
                        token_estimator=lambda _: 11,
                    )
            prompt.assert_not_called()
            factory.assert_not_called()

    def test_refusal_or_cancel_does_not_create_adapter(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            preview = self.preview(directory)
            for answer in ("n", EOFError(), KeyboardInterrupt()):
                with self.subTest(answer=repr(answer)):
                    factory = MagicMock()
                    with (
                        patch("sys.stdin.isatty", return_value=True),
                        patch("builtins.input") as prompt,
                    ):
                        if isinstance(answer, BaseException):
                            prompt.side_effect = answer
                        else:
                            prompt.return_value = answer
                        with self.assertRaises(SupervisedIngestionError):
                            embed_approved_chunks(preview, factory)
                    factory.assert_not_called()

    def test_adapter_failures_preserve_causes_and_do_not_return_vectors(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            preview = self.preview(directory)
            for response in (
                RuntimeError("private text"),
                [[1.0] * OUTPUT_DIMENSIONALITY],
                [[1.0], [1.0]],
            ):
                with self.subTest(response=repr(response)[:40]):
                    client = MagicMock()
                    if isinstance(response, Exception):
                        client.embed_documents.side_effect = response
                    else:
                        client.embed_documents.return_value = response
                    with (
                        patch("sys.stdin.isatty", return_value=True),
                        patch("builtins.input", return_value="s"),
                        patch("src.embeddings.load_dotenv"),
                        patch(
                            "src.embeddings.GoogleGenerativeAIEmbeddings",
                            return_value=client,
                        ),
                    ):
                        with self.assertRaises(
                            SupervisedIngestionError
                        ) as raised:
                            if isinstance(response, Exception):
                                with self.assertLogs(
                                    "src.embeddings",
                                    level="ERROR",
                                ):
                                    embed_approved_chunks(
                                        preview,
                                        lambda: GeminiEmbeddings(
                                            model="unit-test-model"
                                        ),
                                    )
                            else:
                                embed_approved_chunks(
                                    preview,
                                    lambda: GeminiEmbeddings(
                                        model="unit-test-model"
                                    ),
                                )
                    self.assertNotIn("private text", str(raised.exception))
                    if isinstance(response, Exception):
                        self.assertEqual(
                            str(raised.exception),
                            "Falha ao gerar embeddings (EmbeddingProviderError).",
                        )
                        self.assertIsInstance(
                            raised.exception.__cause__,
                            EmbeddingProviderError,
                        )
                        self.assertIs(
                            raised.exception.__cause__.__cause__,
                            response,
                        )
                    else:
                        self.assertEqual(
                            str(raised.exception),
                            "Falha ao gerar embeddings (ValueError).",
                        )
                        self.assertIsInstance(
                            raised.exception.__cause__,
                            ValueError,
                        )


class IngestCommandTests(unittest.TestCase):
    def test_main_dispatches_explicit_snapshot_persistence_mode(self) -> None:
        result = PostgresPreflightResult(
            database="rag",
            user="postgres",
            cluster_identifier="cluster-id",
            pgvector_version="0.8.7",
            collection_exists=True,
            collection_embedding_count=67,
        )
        stdout = StringIO()
        with (
            patch(
                "src.ingest.run_snapshot_persistence",
                return_value=result,
            ) as persist,
            redirect_stdout(stdout),
        ):
            main(["--persist-snapshot", "ingest/snapshot.json"])

        persist.assert_called_once_with(Path("ingest/snapshot.json"))
        self.assertIn("67 embeddings", stdout.getvalue())
        self.assertIn("pgvector 0.8.7", stdout.getvalue())

    @patch(
        "src.ingest.inspect_pdf",
        side_effect=IngestionPreconditionError("Configure PDF_PATH."),
    )
    def test_main_reports_precondition_failure_separately(
        self,
        inspect_pdf_mock: MagicMock,
    ) -> None:
        stderr = StringIO()

        with redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as raised:
                main([])

        self.assertEqual(raised.exception.code, 1)
        self.assertIn("Pré-condições da inspeção não atendidas", stderr.getvalue())
        self.assertNotIn("Falha ao carregar o PDF", stderr.getvalue())
        inspect_pdf_mock.assert_called_once_with()

    @patch(
        "src.ingest.inspect_pdf",
        side_effect=PDFLoadError("PDF sem texto extraível."),
    )
    def test_main_reports_pdf_load_failure(
        self,
        inspect_pdf_mock: MagicMock,
    ) -> None:
        stderr = StringIO()

        with redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as raised:
                main([])

        self.assertEqual(raised.exception.code, 1)
        self.assertIn("Falha ao carregar o PDF", stderr.getvalue())
        inspect_pdf_mock.assert_called_once_with()

    @patch(
        "src.ingest.inspect_pdf",
        return_value=PDFInspectionResult(
            pdf_path=Path("sample.pdf"),
            total_pages=3,
            pages_with_text=[
                Document(
                    page_content="Text",
                    metadata={"source": "sample.pdf", "page": 0},
                )
            ],
            empty_page_numbers=[1, 2],
            markdown_path=Path("sample.md"),
        ),
    )
    @patch("src.ingest.chunk_pdf_pages")
    def test_main_reports_inspection_result_without_chunking(
        self,
        chunker: MagicMock,
        inspect_pdf_mock: MagicMock,
    ) -> None:
        stdout = StringIO()

        with redirect_stdout(stdout):
            main([])

        self.assertIn("PDF carregado: 3 páginas; 1 contêm texto.", stdout.getvalue())
        self.assertIn(
            "Páginas sem texto (numeração a partir de 1): 2, 3.",
            stdout.getvalue(),
        )
        self.assertIn(
            "Markdown da extração validado: sample.md",
            stdout.getvalue(),
        )
        self.assertIn(
            "chunking, embeddings e persistência não foram executados.",
            stdout.getvalue(),
        )
        inspect_pdf_mock.assert_called_once_with()
        chunker.assert_not_called()

    @patch(
        "src.ingest.inspect_pdf",
        side_effect=MarkdownExportError("Falha segura."),
    )
    def test_main_reports_markdown_export_failure(
        self,
        inspect_pdf_mock: MagicMock,
    ) -> None:
        stderr = StringIO()
        with redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as raised:
                main([])
        self.assertEqual(raised.exception.code, 1)
        self.assertIn("Falha ao gerar o Markdown", stderr.getvalue())
        inspect_pdf_mock.assert_called_once_with()

    @patch(
        "src.ingest.inspect_pdf",
        return_value=PDFInspectionResult(
            pdf_path=Path("sample.pdf"),
            total_pages=4,
            pages_with_text=[
                Document(
                    page_content="Text",
                    metadata={"source": "sample.pdf", "page": 0},
                )
            ],
            empty_page_numbers=[],
            markdown_path=Path("sample.md"),
        ),
    )
    def test_main_reports_inspection_only_result(
        self,
        inspect_pdf_mock: MagicMock,
    ) -> None:
        stdout = StringIO()

        with redirect_stdout(stdout):
            main([])

        self.assertIn("PDF carregado: 4 páginas; 1 contêm texto.", stdout.getvalue())
        self.assertIn("Páginas sem texto: nenhuma.", stdout.getvalue())
        self.assertIn(
            "Markdown da extração validado: sample.md",
            stdout.getvalue(),
        )
        self.assertIn(
            "chunking, embeddings e persistência não foram executados.",
            stdout.getvalue(),
        )
        inspect_pdf_mock.assert_called_once_with()

    @patch(
        "src.ingest.preview_pdf_chunks",
        return_value=PDFChunkPreviewResult(
            inspection=PDFInspectionResult(
                pdf_path=Path("sample.pdf"),
                total_pages=2,
                pages_with_text=[
                    Document(
                        page_content="Text",
                        metadata={"source": "sample.pdf", "page": 0},
                    )
                ],
                empty_page_numbers=[1],
                markdown_path=Path("sample.md"),
            ),
            chunks=[
                PDFChunkSpan(
                    document=Document(
                        page_content="Text",
                        metadata={
                            "source": "sample.pdf",
                            "page": 0,
                            "chunk_index": 0,
                        },
                    ),
                    start_index=0,
                    end_index=4,
                )
            ],
            validation=PDFChunkValidationResult(
                chunks_by_page={0: 1},
                min_characters=4,
                mean_characters=4.0,
                max_characters=4,
                omitted_whitespace_characters=0,
                overlaps_by_chunk=[0],
            ),
            markdown_path=Path("sample.chunks.md"),
        ),
    )
    def test_main_reports_local_chunk_preview(
        self,
        preview_mock: MagicMock,
    ) -> None:
        stdout = StringIO()

        with redirect_stdout(stdout):
            main(["--preview-chunks"])

        self.assertIn(
            "Páginas sem texto (numeração a partir de 1): 2.",
            stdout.getvalue(),
        )
        self.assertIn("Chunks validados: 1.", stdout.getvalue())
        self.assertIn(
            "Prévia integral dos chunks: sample.chunks.md",
            stdout.getvalue(),
        )
        self.assertIn(
            "embeddings e persistência não foram executados.",
            stdout.getvalue(),
        )
        preview_mock.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
