import base64
import json
import logging
from pathlib import Path
from typing import List, Optional

from pydantic import BaseModel, Field, ValidationError

from app.config import Settings, get_settings
from app.schemas.invoice import (
    DocumentFormat,
    ExtractionMetadata,
    InvoiceExtractionResult,
    InvoiceHeader,
    InvoiceLine,
    InvoiceTotals,
    ParsedDocument,
    TaxLine,
)


class _ConfidenceEntry(BaseModel):
    field_name: str
    confidence: float


class _EvidenceEntry(BaseModel):
    field_name: str
    snippet: str


class _GeminiMetadata(BaseModel):
    field_confidence: List[_ConfidenceEntry] = Field(default_factory=list)
    source_pages: List[int] = Field(default_factory=list)
    evidence: List[_EvidenceEntry] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


class _GeminiInvoiceSchema(BaseModel):
    """Gemini Developer API compatible schema (avoids Dict/additionalProperties)."""

    invoice_header: InvoiceHeader = Field(default_factory=InvoiceHeader)
    invoice_lines: List[InvoiceLine] = Field(default_factory=list)
    tax_lines: List[TaxLine] = Field(default_factory=list)
    totals: InvoiceTotals = Field(default_factory=InvoiceTotals)
    metadata: _GeminiMetadata = Field(default_factory=_GeminiMetadata)

logger = logging.getLogger(__name__)


class ExtractionError(Exception):
    """Raised when structured AI extraction fails or credentials are missing."""

    def __init__(self, message: str, exception_type: str = "EXTRACTION_FAILED") -> None:
        super().__init__(message)
        self.exception_type = exception_type


SYSTEM_PROMPT = """You are an expert invoice structured data extraction agent.
Extract invoice information from the provided document content (and/or document images) into the exact JSON schema requested.

Rules:
1. Never invent, guess, or fabricate values that are not present in the source document. Use null for missing fields.
2. Normalize invoice_date to YYYY-MM-DD when a date is present.
3. Extract all line items into invoice_lines and all tax entries into tax_lines.
4. Preserve numeric precision for quantities, prices, tax rates, tax amounts, and totals.
5. Populate metadata.field_confidence (0.0 to 1.0) and metadata.evidence with short snippets from the document supporting key fields.
6. If handwriting or scan text is unclear, set uncertain fields to null and add a note in metadata.warnings.
"""


class LLMInvoiceExtractor:
    """Extracts standardized InvoiceExtractionResult using Gemini or OpenAI (with Vision support)."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()

    def _build_user_prompt(
        self,
        parsed_doc: ParsedDocument,
        retry_feedback: Optional[str] = None,
    ) -> str:
        parts = [
            f"Document Format: {parsed_doc.document_format.value}",
            f"Parser Used: {parsed_doc.parser_used}",
            f"Page Count: {parsed_doc.page_count}",
        ]
        if parsed_doc.ocr_confidence is not None:
            parts.append(f"OCR Confidence: {parsed_doc.ocr_confidence}")
        if retry_feedback:
            parts.append(
                "PREVIOUS EXTRACTION HAD VALIDATION ISSUES. Re-examine the document carefully to fix or confirm:\n"
                f"{retry_feedback}"
            )
        if parsed_doc.raw_text:
            parts.append(f"--- EXTRACTED DOCUMENT TEXT ---\n{parsed_doc.raw_text}")
        if parsed_doc.tables_markdown:
            parts.append("--- EXTRACTED TABLES ---\n" + "\n\n".join(parsed_doc.tables_markdown))
        return "\n\n".join(parts)

    def extract(
        self,
        parsed_doc: ParsedDocument,
        retry_feedback: Optional[str] = None,
        use_vision: bool = False,
    ) -> InvoiceExtractionResult:
        if not self.settings.has_llm_credentials():
            raise ExtractionError(
                f"LLM provider '{self.settings.llm_provider}' API key is not configured. "
                "Set GEMINI_API_KEY or OPENAI_API_KEY in backend/.env to enable AI extraction.",
                exception_type="LLM_NOT_CONFIGURED",
            )

        prompt = self._build_user_prompt(parsed_doc, retry_feedback=retry_feedback)
        should_attach_images = (
            use_vision
            or parsed_doc.document_format == DocumentFormat.HANDWRITTEN
            or bool(parsed_doc.metadata.get("requires_vision"))
        ) and bool(parsed_doc.image_paths)

        if self.settings.llm_provider == "gemini":
            return self._extract_with_gemini(prompt, parsed_doc.image_paths if should_attach_images else [])
        if self.settings.llm_provider == "openai":
            return self._extract_with_openai(prompt, parsed_doc.image_paths if should_attach_images else [])

        raise ExtractionError(
            f"Unsupported LLM provider: {self.settings.llm_provider}",
            exception_type="LLM_NOT_CONFIGURED",
        )

    def _extract_with_gemini(self, prompt: str, image_paths: List[str]) -> InvoiceExtractionResult:
        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:
            raise ExtractionError("google-genai package is not installed.", "LLM_NOT_CONFIGURED") from exc

        client = genai.Client(api_key=self.settings.gemini_api_key)
        contents: list = [prompt]

        for img_path_str in image_paths[:4]:
            img_path = Path(img_path_str)
            if img_path.exists():
                mime = "image/png" if img_path.suffix.lower() == ".png" else "image/jpeg"
                contents.append(types.Part.from_bytes(data=img_path.read_bytes(), mime_type=mime))

        try:
            response = client.models.generate_content(
                model=self.settings.gemini_model,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    response_mime_type="application/json",
                    response_schema=_GeminiInvoiceSchema,
                    temperature=0.0,
                ),
            )
            raw_json = response.text
            gemini_obj = _GeminiInvoiceSchema.model_validate_json(raw_json)
            result = InvoiceExtractionResult(
                invoice_header=gemini_obj.invoice_header,
                invoice_lines=gemini_obj.invoice_lines,
                tax_lines=gemini_obj.tax_lines,
                totals=gemini_obj.totals,
                metadata=ExtractionMetadata(
                    field_confidence={
                        e.field_name: e.confidence for e in gemini_obj.metadata.field_confidence
                    },
                    source_pages=gemini_obj.metadata.source_pages,
                    evidence={e.field_name: e.snippet for e in gemini_obj.metadata.evidence},
                    warnings=gemini_obj.metadata.warnings,
                    extraction_method="gemini_vision" if image_paths else "gemini_structured",
                    model_used=self.settings.gemini_model,
                ),
            )
            return result
        except ValidationError as exc:
            raise ExtractionError(
                f"LLM returned invalid structured output: {exc}",
                exception_type="INVALID_LLM_OUTPUT",
            ) from exc
        except Exception as exc:
            raise ExtractionError(f"Gemini extraction failed: {exc}", exception_type="EXTRACTION_FAILED") from exc

    def _extract_with_openai(self, prompt: str, image_paths: List[str]) -> InvoiceExtractionResult:
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise ExtractionError("openai package is not installed.", "LLM_NOT_CONFIGURED") from exc

        client = OpenAI(api_key=self.settings.openai_api_key)
        user_content: list = [{"type": "text", "text": prompt}]

        for img_path_str in image_paths[:4]:
            img_path = Path(img_path_str)
            if img_path.exists():
                b64 = base64.b64encode(img_path.read_bytes()).decode("utf-8")
                mime = "image/png" if img_path.suffix.lower() == ".png" else "image/jpeg"
                user_content.append(
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}}
                )

        try:
            completion = client.beta.chat.completions.parse(
                model=self.settings.openai_model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_content},
                ],
                response_format=InvoiceExtractionResult,
                temperature=0.0,
            )
            parsed = completion.choices[0].message.parsed
            if parsed is None:
                raise ExtractionError("OpenAI returned an empty structured response.", "INVALID_LLM_OUTPUT")
            parsed.metadata.extraction_method = "openai_vision" if image_paths else "openai_structured"
            parsed.metadata.model_used = self.settings.openai_model
            return parsed
        except ValidationError as exc:
            raise ExtractionError(
                f"LLM returned invalid structured output: {exc}",
                exception_type="INVALID_LLM_OUTPUT",
            ) from exc
        except ExtractionError:
            raise
        except Exception as exc:
            raise ExtractionError(f"OpenAI extraction failed: {exc}", exception_type="EXTRACTION_FAILED") from exc
