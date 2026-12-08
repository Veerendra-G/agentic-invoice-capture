import logging
from pathlib import Path
from typing import List, Optional, TypedDict

from langgraph.graph import END, StateGraph

from app.config import Settings, get_settings
from app.schemas.invoice import (
    DocumentFormat,
    InvoiceExtractionResult,
    ParsedDocument,
    ProcessingStatus,
    ValidationResult,
)
from app.services.document_processor import DocumentProcessingError, DocumentProcessor
from app.services.llm_extractor import ExtractionError, LLMInvoiceExtractor
from app.services.validator import InvoiceValidator

logger = logging.getLogger(__name__)


class InvoiceWorkflowState(TypedDict, total=False):
    file_path: str
    filename: str
    hint_handwritten: bool
    document_format: Optional[DocumentFormat]
    parsed_document: Optional[ParsedDocument]
    extraction_result: Optional[InvoiceExtractionResult]
    validation_result: Optional[ValidationResult]
    processing_stage: str
    status: ProcessingStatus
    retry_count: int
    max_retries: int
    use_vision_fallback: bool
    exception_type: Optional[str]
    exception_reason: Optional[str]
    missing_fields: List[str]
    audit_trail: List[str]


class InvoiceAgentWorkflow:
    """LangGraph-based agentic workflow for classifying, parsing, extracting, validating, and retrying invoices."""

    def __init__(
        self,
        processor: Optional[DocumentProcessor] = None,
        extractor: Optional[LLMInvoiceExtractor] = None,
        validator: Optional[InvoiceValidator] = None,
        settings: Optional[Settings] = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.processor = processor or DocumentProcessor()
        self.extractor = extractor or LLMInvoiceExtractor(self.settings)
        self.validator = validator or InvoiceValidator(self.settings)
        self.graph = self._build_graph()

    def _build_graph(self):
        builder = StateGraph(InvoiceWorkflowState)

        builder.add_node("classify_and_parse", self._node_classify_and_parse)
        builder.add_node("extract_structured", self._node_extract_structured)
        builder.add_node("validate_extraction", self._node_validate_extraction)
        builder.add_node("prepare_retry", self._node_prepare_retry)
        builder.add_node("mark_completed", self._node_mark_completed)
        builder.add_node("mark_exception", self._node_mark_exception)

        builder.set_entry_point("classify_and_parse")

        builder.add_conditional_edges(
            "classify_and_parse",
            self._route_after_parse,
            {
                "extract": "extract_structured",
                "exception": "mark_exception",
            },
        )

        builder.add_conditional_edges(
            "extract_structured",
            self._route_after_extract,
            {
                "validate": "validate_extraction",
                "retry": "prepare_retry",
                "exception": "mark_exception",
            },
        )

        builder.add_conditional_edges(
            "validate_extraction",
            self._route_after_validate,
            {
                "completed": "mark_completed",
                "retry": "prepare_retry",
                "exception": "mark_exception",
            },
        )

        builder.add_edge("prepare_retry", "extract_structured")
        builder.add_edge("mark_completed", END)
        builder.add_edge("mark_exception", END)

        return builder.compile()

    def _node_classify_and_parse(self, state: InvoiceWorkflowState) -> InvoiceWorkflowState:
        trail = list(state.get("audit_trail", []))
        file_path = Path(state["file_path"])
        hint_hw = bool(state.get("hint_handwritten", False))

        try:
            parsed = self.processor.process(file_path, hint_handwritten=hint_hw)
            trail.append(f"Parsed {file_path.name} as {parsed.document_format.value} via {parsed.parser_used}")
            return {
                "processing_stage": "DOCUMENT_PARSING",
                "document_format": parsed.document_format,
                "parsed_document": parsed,
                "status": ProcessingStatus.PROCESSING,
                "audit_trail": trail,
            }
        except DocumentProcessingError as exc:
            trail.append(f"Parsing failed ({exc.exception_type}): {exc}")
            return {
                "processing_stage": "DOCUMENT_PARSING",
                "status": ProcessingStatus.EXCEPTION,
                "exception_type": exc.exception_type,
                "exception_reason": str(exc),
                "missing_fields": [],
                "audit_trail": trail,
            }

    def _route_after_parse(self, state: InvoiceWorkflowState) -> str:
        if state.get("status") == ProcessingStatus.EXCEPTION:
            return "exception"
        return "extract"

    def _node_extract_structured(self, state: InvoiceWorkflowState) -> InvoiceWorkflowState:
        trail = list(state.get("audit_trail", []))
        parsed_doc = state["parsed_document"]
        retry_count = state.get("retry_count", 0)
        use_vision = bool(state.get("use_vision_fallback", False))
        prev_validation = state.get("validation_result")
        feedback = prev_validation.summary_reason if prev_validation and not prev_validation.is_valid else None

        try:
            extracted = self.extractor.extract(
                parsed_doc,
                retry_feedback=feedback,
                use_vision=use_vision,
            )
            trail.append(
                f"AI extraction attempt {retry_count + 1} succeeded via "
                f"{extracted.metadata.extraction_method or 'llm'}"
            )
            return {
                "processing_stage": "AI_EXTRACTION",
                "extraction_result": extracted,
                "status": ProcessingStatus.EXTRACTED,
                "exception_type": None,
                "exception_reason": None,
                "audit_trail": trail,
            }
        except ExtractionError as exc:
            trail.append(f"AI extraction attempt {retry_count + 1} failed ({exc.exception_type}): {exc}")
            return {
                "processing_stage": "AI_EXTRACTION",
                "status": ProcessingStatus.EXCEPTION,
                "exception_type": exc.exception_type,
                "exception_reason": str(exc),
                "audit_trail": trail,
            }

    def _route_after_extract(self, state: InvoiceWorkflowState) -> str:
        if state.get("status") == ProcessingStatus.EXCEPTION:
            exc_type = state.get("exception_type")
            # Do not retry if credentials are missing
            if exc_type == "LLM_NOT_CONFIGURED":
                return "exception"
            if state.get("retry_count", 0) < state.get("max_retries", self.settings.max_extraction_retries):
                return "retry"
            return "exception"
        return "validate"

    def _node_validate_extraction(self, state: InvoiceWorkflowState) -> InvoiceWorkflowState:
        trail = list(state.get("audit_trail", []))
        extracted = state["extraction_result"]
        validation = self.validator.validate(extracted)

        if validation.is_valid:
            trail.append("Validation passed.")
            return {
                "processing_stage": "VALIDATION",
                "validation_result": validation,
                "status": ProcessingStatus.VALIDATED,
                "missing_fields": [],
                "exception_type": None,
                "exception_reason": None,
                "audit_trail": trail,
            }

        trail.append(f"Validation failed ({validation.exception_type}): {validation.summary_reason}")
        return {
            "processing_stage": "VALIDATION",
            "validation_result": validation,
            "status": ProcessingStatus.NEEDS_REVIEW,
            "missing_fields": validation.missing_fields,
            "exception_type": validation.exception_type,
            "exception_reason": validation.summary_reason,
            "audit_trail": trail,
        }

    def _route_after_validate(self, state: InvoiceWorkflowState) -> str:
        validation = state.get("validation_result")
        if validation and validation.is_valid:
            return "completed"
        if state.get("retry_count", 0) < state.get("max_retries", self.settings.max_extraction_retries):
            return "retry"
        return "exception"

    def _node_prepare_retry(self, state: InvoiceWorkflowState) -> InvoiceWorkflowState:
        trail = list(state.get("audit_trail", []))
        new_retry = state.get("retry_count", 0) + 1
        parsed = state.get("parsed_document")
        has_images = bool(parsed and parsed.image_paths)
        trail.append(
            f"Scheduling retry #{new_retry}" + (" with Vision fallback." if has_images else " with validation feedback.")
        )
        return {
            "retry_count": new_retry,
            "use_vision_fallback": has_images,
            "status": ProcessingStatus.PROCESSING,
            "audit_trail": trail,
        }

    def _node_mark_completed(self, state: InvoiceWorkflowState) -> InvoiceWorkflowState:
        return {"status": ProcessingStatus.COMPLETED, "processing_stage": "COMPLETED"}

    def _node_mark_exception(self, state: InvoiceWorkflowState) -> InvoiceWorkflowState:
        # Preserve NEEDS_REVIEW if we extracted partial data, otherwise EXCEPTION
        has_partial = state.get("extraction_result") is not None
        final_status = ProcessingStatus.NEEDS_REVIEW if has_partial else ProcessingStatus.EXCEPTION
        return {"status": final_status}

    def run(
        self,
        file_path: Path,
        hint_handwritten: bool = False,
        max_retries: Optional[int] = None,
    ) -> InvoiceWorkflowState:
        initial_state: InvoiceWorkflowState = {
            "file_path": str(file_path),
            "filename": file_path.name,
            "hint_handwritten": hint_handwritten,
            "extraction_result": None,
            "validation_result": None,
            "retry_count": 0,
            "max_retries": max_retries if max_retries is not None else self.settings.max_extraction_retries,
            "use_vision_fallback": False,
            "missing_fields": [],
            "audit_trail": [],
            "status": ProcessingStatus.UPLOADED,
            "processing_stage": "UPLOADED",
        }
        return self.graph.invoke(initial_state)
