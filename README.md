# Document Insight Service

A REST API that ingests PDF or image documents (scanned contracts, invoices, receipts), extracts their text, and answers natural-language questions about them using a local QA model — no API keys or external services required.

## Features
- Accepts PDF and image (PNG/JPG) uploads, one or more per request
- Hybrid text extraction: PDF text layer first, OCR (EasyOCR) fallback for scanned pages/images, with image preprocessing (binarization, upscaling) for better OCR accuracy
- Session-based storage — ask multiple questions about the same uploaded documents
- Local extractive QA (DistilBERT, fine-tuned on SQuAD) — no external API calls
- Confidence floor with transparent low-confidence warnings
- Named Entity Recognition (spaCy) — detected entities attached to every answer
- Structured-field matching — a regex-based fallback that finds label:value pairs (money, dates, percentages) on low-confidence answers
- Simple Gradio web UI for manual testing, alongside the REST API
- Fully Dockerized (API + UI as separate services via Docker Compose)

## Project Structure
```
document-insight-service/
├── main.py              # FastAPI app: /upload, /ask, /health endpoints
├── extraction.py         # PDF/image text extraction (PyMuPDF + EasyOCR)
├── qa.py                 # QA pipeline (DistilBERT)
├── ner.py                 # Named entity recognition + structured field matching (spaCy)
├── ui.py                  # Gradio web UI (calls the API over HTTP)
├── requirements.txt       # API dependencies
├── requirements-ui.txt    # UI dependencies
├── Dockerfile              # API container
├── Dockerfile.ui            # UI container
├── docker-compose.yml       # Runs both containers together
├── test_docs/                # Sample/dummy test documents
├── reasoning.md               # Full design decisions, alternatives, trade-offs
└── README.md
```

## Setup

### Option 1: Manual (Python virtual environments)

Requires Python 3.10+.

**1. Set up the API:**
```bash
python -m venv venv
# Windows:
.\venv\Scripts\Activate.ps1
# macOS/Linux:
source venv/bin/activate

pip install -r requirements.txt
python -m spacy download en_core_web_sm

uvicorn main:app --reload
```
The API will be available at `http://127.0.0.1:8000` (interactive docs at `/docs`).

**2. Set up the UI** (in a separate terminal, separate virtual environment):
```bash
python -m venv ui_venv
# Windows:
.\ui_venv\Scripts\Activate.ps1
# macOS/Linux:
source ui_venv/bin/activate

pip install -r requirements-ui.txt
python ui.py
```
The UI will be available at `http://127.0.0.1:7860`.

> The API and UI use separate virtual environments because their dependencies conflict (`gradio` requires a newer `huggingface-hub` than `transformers` supports) — see `reasoning.md` for details.

### Option 2: Docker

Requires Docker Desktop.

```bash
docker compose up --build
```
This builds and starts both the API (`http://127.0.0.1:8000`) and the UI (`http://127.0.0.1:7860`) together. Uploaded files persist in a local `storage/` folder mounted into the API container, so data survives container restarts.

## API Reference

### `POST /upload`
Accepts one or more documents and returns a `session_id` used to ask questions about them later.

**Request** (multipart form data):
```bash
curl -X POST http://127.0.0.1:8000/upload \
  -F "files=@dummy_invoice.pdf" \
  -F "files=@dummy_receipt.png"
```

**Response:**
```json
{
  "session_id": "b0e0619b-a214-4088-96fa-e2d8597f6b61",
  "files": [
    {"filename": "dummy_invoice.pdf", "characters_extracted": 186},
    {"filename": "dummy_receipt.png", "characters_extracted": 85}
  ]
}
```

If a file fails to process (corrupt file, unreadable format), it's reported individually without failing the rest of the batch:
```json
{"filename": "corrupt_scan.png", "characters_extracted": 0, "error": "Failed to extract text: ..."}
```

Supported file types: `.pdf`, `.png`, `.jpg`, `.jpeg`. Maximum file size: 10MB.

### `POST /ask`
Takes a `session_id` (from a previous `/upload` call) and a natural-language `question`, runs the QA pipeline over the stored documents, and returns the best answer found.

**Request:**
```bash
curl -X POST http://127.0.0.1:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"session_id": "b0e0619b-a214-4088-96fa-e2d8597f6b61", "question": "What is the total due?"}'
```

**Response (high confidence):**
```json
{
  "question": "What is the total due?",
  "answer": "$1,999.00",
  "confidence": 0.94,
  "source_document": "dummy_invoice",
  "entities": [
    {"text": "2026-07-09", "label": "DATE"},
    {"text": "Acme Corp", "label": "ORG"},
    {"text": "1,999.00", "label": "MONEY"}
  ]
}
```

**Response (low confidence — includes a warning and, when available, a structured-field match as a second signal):**
```json
{
  "question": "What is the total due?",
  "answer": "$1,999.00",
  "confidence": 0.3759,
  "source_document": "dummy_invoice",
  "warning": "Low confidence (0.3759) - please verify this answer against the source document 'dummy_invoice'.",
  "structured_match": {
    "value": "$1,999.00",
    "type": "MONEY",
    "source_line": "Total Due: $1,999.00"
  },
  "entities": [...]
}
```

### `GET /health`
Simple health check.
```json
{"status": "working"}
```

## Approach

**Framework:** FastAPI, chosen for automatic request validation and interactive docs, which sped up manual testing during development.

**Text extraction:** PyMuPDF (`fitz`) for PDFs, EasyOCR for images — a hybrid approach that tries the PDF's embedded text layer first (fast, 100% accurate) and only falls back to OCR per-page when no text layer exists, so a single code path handles pure-text, pure-scan, and mixed PDFs. OCR images are preprocessed (grayscale, binarization, 2x upscaling) to improve character recognition accuracy.

**QA model:** DistilBERT fine-tuned on SQuAD (`distilbert-base-cased-distilled-squad`), run locally via Hugging Face `transformers`. Chosen over an LLM API to keep the service self-contained, reusable, and free of external API dependencies or keys.

**Confidence floor:** Answers below a `0.75` confidence threshold are still returned (rather than rejected outright) but flagged with a `warning`, since extractive QA confidence scores are not a perfect proxy for correctness — particularly on structured, non-prose documents like invoices (see below).

**Enhancement — Named Entity Recognition + structured-field matching:** Testing revealed the QA model struggles specifically with structured label:value documents (e.g. invoices), since it was trained on full-sentence prose. NER (spaCy) was chosen to help mitigate this: every answer is accompanied by detected entities (money, dates, organizations, etc.), and for low-confidence answers, a regex-based matcher cross-references the question against document text to find same-line label:value pairs as a second, structurally-grounded signal.

**Storage:** Session-based, local folder per upload batch (`storage/<session_id>/`), with extracted text saved as sibling `.txt` files. Simple, inspectable, and sufficient for this assignment's scope; not intended to scale past a single machine (see Known Limitations).

Full reasoning, alternatives considered, and trade-offs for every decision are documented in [`reasoning.md`](reasoning.md).

## Known Limitations

- **Cross-document answer selection** can occasionally pick the wrong document if its answer scores higher confidence than the correct document's, since extractive QA always returns *some* answer regardless of relevance.
- **Structured/tabular documents** (invoices with multi-row tables) can defeat both the QA model and the structured-field matcher when a value's label lives in a separate row rather than the same line — this requires true table-position parsing to fully resolve.
- **Non-US number formatting** (e.g. comma decimal separators) can reduce NER and regex-matcher accuracy, which currently assume US/UK formatting conventions.
- Full details and reasoning for each of these are in [`reasoning.md`](reasoning.md).

## Testing

Sample test documents are included in `test_docs/` (a synthetic invoice and receipt with known expected content, generated via `generate_test_docs.py`).
