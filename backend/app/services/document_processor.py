import logging
import platform
import subprocess
import tempfile
from pathlib import Path
from typing import List, Optional, Tuple

import pypdfium2 as pdfium
from docx import Document as DocxDocument
from PIL import Image, UnidentifiedImageError

from app.schemas.invoice import DocumentFormat, ParsedDocument

logger = logging.getLogger(__name__)


class DocumentProcessingError(Exception):
    """Raised when a document is corrupted, unsupported, or unreadable."""

    def __init__(self, message: str, exception_type: str = "DOCUMENT_PARSING_FAILED") -> None:
        super().__init__(message)
        self.exception_type = exception_type


class DocumentProcessor:
    """Identifies invoice document formats and extracts text, tables, and page images."""

    SUPPORTED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png", ".docx"}

    def __init__(self) -> None:
        self._ocr_engine = None
        self._ocr_unavailable = False
        self._docling_converter = None
        self._docling_unavailable = False

    def _get_ocr_engine(self):
        if self._ocr_engine is None:
            from rapidocr_onnxruntime import RapidOCR

            self._ocr_engine = RapidOCR()
        return self._ocr_engine

    def _get_docling_converter(self):
        if self._docling_converter is None:
            from docling.document_converter import DocumentConverter

            self._docling_converter = DocumentConverter()
        return self._docling_converter

    def classify_document(self, file_path: Path, hint_handwritten: bool = False) -> DocumentFormat:
        ext = file_path.suffix.lower()
        if ext not in self.SUPPORTED_EXTENSIONS:
            raise DocumentProcessingError(
                f"Unsupported file extension: '{ext}'. Supported: {sorted(self.SUPPORTED_EXTENSIONS)}",
                exception_type="UNSUPPORTED_FORMAT",
            )

        if not file_path.exists() or file_path.stat().st_size == 0:
            raise DocumentProcessingError(
                "Uploaded file is empty or missing.",
                exception_type="CORRUPTED_DOCUMENT",
            )

        if ext == ".docx":
            return DocumentFormat.DOCX

        if ext in {".jpg", ".jpeg", ".png"}:
            # Verify image integrity
            try:
                with Image.open(file_path) as img:
                    img.verify()
            except (UnidentifiedImageError, Exception) as exc:
                raise DocumentProcessingError(
                    f"Corrupted or unreadable image file: {exc}",
                    exception_type="CORRUPTED_DOCUMENT",
                ) from exc
            if hint_handwritten:
                return DocumentFormat.HANDWRITTEN
            return DocumentFormat.IMAGE_JPG if ext in {".jpg", ".jpeg"} else DocumentFormat.IMAGE_PNG

        # PDF: inspect text layer using pypdfium2
        try:
            doc = pdfium.PdfDocument(str(file_path))
        except Exception as exc:
            raise DocumentProcessingError(
                f"Corrupted or invalid PDF file: {exc}",
                exception_type="CORRUPTED_DOCUMENT",
            ) from exc

        try:
            page_count = len(doc)
            if page_count == 0:
                raise DocumentProcessingError("PDF has zero pages.", exception_type="CORRUPTED_DOCUMENT")
            extracted_chars = 0
            for idx in range(page_count):
                page = doc[idx]
                textpage = page.get_textpage()
                extracted_chars += len(textpage.get_text_range().strip())
                textpage.close()
                page.close()
            if extracted_chars >= 40:
                return DocumentFormat.TEXT_PDF
            return DocumentFormat.SCANNED_PDF
        finally:
            doc.close()

    def process(self, file_path: Path, hint_handwritten: bool = False) -> ParsedDocument:
        doc_format = self.classify_document(file_path, hint_handwritten=hint_handwritten)
        logger.info("Classified %s as %s", file_path.name, doc_format.value)

        if doc_format == DocumentFormat.TEXT_PDF:
            return self._parse_text_pdf_with_docling(file_path)
        if doc_format == DocumentFormat.DOCX:
            return self._parse_docx(file_path)
        if doc_format == DocumentFormat.SCANNED_PDF:
            return self._parse_scanned_pdf(file_path)
        if doc_format in {DocumentFormat.IMAGE_JPG, DocumentFormat.IMAGE_PNG, DocumentFormat.HANDWRITTEN}:
            return self._parse_image(file_path, doc_format)

        raise DocumentProcessingError(
            f"Unable to route document format: {doc_format}",
            exception_type="UNSUPPORTED_FORMAT",
        )

    def _parse_text_pdf_with_docling(self, file_path: Path) -> ParsedDocument:
        tables_md: List[str] = []
        raw_text = ""
        page_count = 1
        parser_used = "docling"

        try:
            pdf_doc = pdfium.PdfDocument(str(file_path))
            page_count = len(pdf_doc)
            page_texts: List[str] = []
            for i in range(page_count):
                page = pdf_doc[i]
                textpage = page.get_textpage()
                page_texts.append(f"--- Page {i + 1} ---\n{textpage.get_text_range()}")
                textpage.close()
                page.close()
            pdf_doc.close()
            fallback_text = "\n\n".join(page_texts)
        except Exception as exc:
            raise DocumentProcessingError(f"Failed to read PDF: {exc}", "CORRUPTED_DOCUMENT") from exc

        if not self._docling_unavailable:
            try:
                converter = self._get_docling_converter()
                result = converter.convert(str(file_path))
                raw_text = result.document.export_to_markdown()
                for table in getattr(result.document, "tables", []):
                    try:
                        tables_md.append(table.export_to_markdown())
                    except Exception:
                        pass
            except Exception as exc:
                logger.warning(
                    "Docling conversion failed for %s (%s); using pypdfium2 text fallback.",
                    file_path.name,
                    exc,
                )
                if "dll" in str(exc).lower() or "torch" in str(exc).lower():
                    self._docling_unavailable = True
                raw_text = fallback_text
                parser_used = "pypdfium2_fallback"
        else:
            raw_text = fallback_text
            parser_used = "pypdfium2_fallback"

        if not raw_text.strip():
            raw_text = fallback_text

        return ParsedDocument(
            document_format=DocumentFormat.TEXT_PDF,
            raw_text=raw_text.strip(),
            tables_markdown=tables_md,
            page_count=page_count,
            parser_used=parser_used,
        )

    def _parse_docx(self, file_path: Path) -> ParsedDocument:
        # Try Docling first, then python-docx for reliable paragraph + table extraction
        try:
            docx_doc = DocxDocument(str(file_path))
        except Exception as exc:
            raise DocumentProcessingError(
                f"Corrupted or invalid DOCX file: {exc}",
                exception_type="CORRUPTED_DOCUMENT",
            ) from exc

        sections: List[str] = []
        for para in docx_doc.paragraphs:
            text = para.text.strip()
            if text:
                sections.append(text)

        tables_md: List[str] = []
        for table in docx_doc.tables:
            rows_md: List[str] = []
            for idx, row in enumerate(table.rows):
                cells = [c.text.strip().replace("\n", " ") for c in row.cells]
                rows_md.append("| " + " | ".join(cells) + " |")
                if idx == 0:
                    rows_md.append("| " + " | ".join(["---"] * len(cells)) + " |")
            if rows_md:
                table_str = "\n".join(rows_md)
                tables_md.append(table_str)
                sections.append(table_str)

        raw_text = "\n\n".join(sections).strip()
        if not raw_text:
            raise DocumentProcessingError(
                "DOCX document contains no readable text or tables.",
                exception_type="EMPTY_DOCUMENT",
            )

        return ParsedDocument(
            document_format=DocumentFormat.DOCX,
            raw_text=raw_text,
            tables_markdown=tables_md,
            page_count=1,
            parser_used="python-docx",
        )

    def _run_windows_ocr(self, image_path: Path) -> Tuple[str, Optional[float]]:
        script_path = Path(__file__).with_name("win_ocr.ps1")
        if not script_path.exists():
            return "", None
        try:
            proc = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(script_path),
                    "-ImagePath",
                    str(image_path),
                ],
                capture_output=True,
                text=True,
                timeout=30,
                check=True,
            )
            text = proc.stdout.strip()
            return text, (0.88 if text else 0.0)
        except Exception as exc:
            logger.warning("Windows native OCR failed for %s: %s", image_path.name, exc)
            return "", None

    def _run_ocr_on_image_path(self, image_path: Path) -> Tuple[str, Optional[float]]:
        if not self._ocr_unavailable:
            try:
                ocr = self._get_ocr_engine()
                result, _ = ocr(str(image_path))
                if not result:
                    return "", 0.0
                lines: List[str] = []
                confidences: List[float] = []
                for item in result:
                    if len(item) >= 3:
                        lines.append(str(item[1]))
                        try:
                            confidences.append(float(item[2]))
                        except (TypeError, ValueError):
                            pass
                avg_conf = sum(confidences) / len(confidences) if confidences else None
                return "\n".join(lines), avg_conf
            except Exception as exc:
                logger.warning("RapidOCR unavailable (%s); trying platform OCR fallback.", exc)
                if "dll" in str(exc).lower() or "onnxruntime" in str(exc).lower():
                    self._ocr_unavailable = True
        if platform.system() == "Windows":
            text, conf = self._run_windows_ocr(image_path)
            if text:
                return text, conf
        return "", 0.0

    def _parse_scanned_pdf(self, file_path: Path) -> ParsedDocument:
        rendered_paths: List[str] = []
        page_texts: List[str] = []
        confidences: List[float] = []

        tmp_dir = Path(tempfile.mkdtemp(prefix="invoice_scan_"))
        try:
            pdf_doc = pdfium.PdfDocument(str(file_path))
            page_count = len(pdf_doc)
            for idx in range(page_count):
                page = pdf_doc[idx]
                bitmap = page.render(scale=220 / 72)
                pil_image = bitmap.to_pil()
                img_path = tmp_dir / f"page_{idx + 1}.png"
                pil_image.save(str(img_path))
                page.close()
                rendered_paths.append(str(img_path))
                text, conf = self._run_ocr_on_image_path(img_path)
                if text.strip():
                    page_texts.append(f"--- Page {idx + 1} ---\n{text.strip()}")
                if conf is not None:
                    confidences.append(conf)
            pdf_doc.close()
        except Exception as exc:
            raise DocumentProcessingError(
                f"Failed to render/OCR scanned PDF: {exc}",
                exception_type="OCR_FAILED",
            ) from exc

        avg_conf = sum(confidences) / len(confidences) if confidences else 0.0
        raw_text = "\n\n".join(page_texts).strip()
        if not raw_text and not rendered_paths:
            raise DocumentProcessingError(
                "OCR could not recognize readable text from the scanned PDF.",
                exception_type="UNREADABLE_SCANNED_DOCUMENT",
            )

        return ParsedDocument(
            document_format=DocumentFormat.SCANNED_PDF,
            raw_text=raw_text,
            page_count=page_count,
            ocr_confidence=round(avg_conf, 3),
            image_paths=rendered_paths,
            parser_used="pypdfium2+ocr+vision_ready" if not raw_text else "pypdfium2+ocr",
            metadata={"requires_vision": not bool(raw_text)},
        )

    def _parse_image(self, file_path: Path, doc_format: DocumentFormat) -> ParsedDocument:
        text, avg_conf = self._run_ocr_on_image_path(file_path)

        # Heuristic: if OCR yields very little text or low confidence, classify as handwritten/vision-needed
        effective_format = doc_format
        if doc_format != DocumentFormat.HANDWRITTEN and (len(text.strip()) < 25 or (avg_conf or 0.0) < 0.55):
            logger.info(
                "Low OCR yield/confidence on %s (len=%d, conf=%.2f); flagging for Vision-capable extraction.",
                file_path.name,
                len(text.strip()),
                avg_conf or 0.0,
            )

        if not text.strip() and effective_format != DocumentFormat.HANDWRITTEN:
            # Still attach image_paths so a Vision LLM can attempt extraction before failing
            return ParsedDocument(
                document_format=effective_format,
                raw_text="",
                page_count=1,
                ocr_confidence=0.0,
                image_paths=[str(file_path)],
                parser_used="rapidocr+vision_ready",
                metadata={"requires_vision": True},
            )

        return ParsedDocument(
            document_format=effective_format,
            raw_text=text.strip(),
            page_count=1,
            ocr_confidence=round(avg_conf, 3) if avg_conf is not None else None,
            image_paths=[str(file_path)],
            parser_used="rapidocr+vision_ready",
            metadata={"requires_vision": effective_format == DocumentFormat.HANDWRITTEN},
        )
