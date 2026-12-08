# Agentic Structured Data Capture – Invoice Processing System

End-to-end AI-powered invoice capture pipeline supporting **PDF, Scanned PDF, JPG/JPEG, PNG, DOCX, and Handwritten invoices**, orchestrated with **LangGraph**, **Docling/OCR/Vision**, **FastAPI**, **PostgreSQL (SQLAlchemy)**, and **React + TypeScript**.

## Architecture

1. **Document Classification & Processing (`backend/app/services/document_processor.py`)**:
   - Text PDFs: Docling with `pypdfium2` fallback.
   - Scanned PDFs & JPG/PNG: `pypdfium2` rendering + `RapidOCR` (with platform OCR & Vision-ready image attachment fallback).
   - DOCX: `python-docx` paragraph and markdown table extraction.
   - Handwritten notes: Vision-ready image routing.
2. **LangGraph Agentic Workflow (`backend/app/workflow/agent_graph.py`)**:
   - `classify_and_parse` → `extract_structured` → `validate_extraction` → conditional `prepare_retry` (with Vision fallback & validation feedback) → `mark_completed` or `mark_exception`.
3. **PostgreSQL Normalized Schema (`backend/app/db/models.py`)**:
   - `invoice_documents`, `invoices`, `invoice_lines`, `invoice_taxes`, `invoice_exceptions`.
4. **FastAPI REST APIs (`backend/app/api/routes/invoices.py`)**:
   - `POST /api/invoices/upload`
   - `GET /api/invoices`
   - `GET /api/invoices/{invoice_id}`
   - `GET /api/invoices/exceptions`
   - `GET /api/invoices/{invoice_id}/document`
   - `POST /api/invoices/{invoice_id}/retry`
   - `PUT /api/invoices/{invoice_id}/review`
5. **React + TypeScript Dashboard (`frontend/`)**:
   - Dashboard stats & multi-file drag-and-drop upload
   - Invoice Management table with search, status filter, and pagination
   - Invoice Details page (Header, Lines, Taxes, Totals, Original Document Preview, Validation & Audit Trail)
   - Exception Management queue with Retry and Manual Review & Correction modal

## Configuration

Copy `backend/.env.example` to `backend/.env` and configure:
- `DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/invoice_db`
- `LLM_PROVIDER=gemini` (or `openai`)
- `GEMINI_API_KEY=...` (or `OPENAI_API_KEY=...`)

> No fake AI responses are ever generated in the pipeline. If no LLM API key is configured, uploads are cleanly recorded as `EXCEPTION` (`LLM_NOT_CONFIGURED`).

## Running Locally

### Backend
```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

### Frontend
```powershell
cd frontend
npm.cmd run dev
```

### Tests
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```
