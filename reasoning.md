# Design Decisions & Reasoning

This document records the design decisions made while building the Document Insight Service, the alternatives considered, and the trade-offs behind each choice. It also documents limitations discovered through real-world testing that were deliberately left unresolved, with reasoning for why.

## Table of Contents

**Part 1 — Design Decisions**
1. [Web framework: FastAPI](#1-web-framework-fastapi-over-flask)
2. [PDF text extraction: PyMuPDF](#2-pdf-text-extraction-pymupdf-fitz)
3. [OCR engine: EasyOCR](#3-ocr-engine-easyocr-over-tesseract)
4. [Hybrid PDF extraction](#4-hybrid-pdf-extraction-text-layer-first-ocr-fallback-per-page)
5. [Storage: local folder per session](#5-storage-local-folder-per-session-over-a-database)
6. [Extracted text as sibling .txt files](#6-extracted-text-stored-as-sibling-txt-files-over-a-json-index-or-db)
7. [Testing via curl](#7-testing-via-curl-over-relying-solely-on-swagger-ui)
8. [Validation strategy](#8-validation-fail-fast-on-file-type-per-file-graceful-handling-on-corrupt-content)
9. [File size limit](#9-file-size-limit-10mb-checked-in-memory-before-writing-to-disk)
10. [Dummy test docs generation](#10-dummy-test-docs-generated-programmatically-over-sourcing-real-files-online)
11. [QA model: local DistilBERT](#11-qa-model-local-distilbert-extractive-over-an-llm-api)
12. [Confidence floor design](#12-confidence-floor-on-ask-answers)
13. [OCR image preprocessing](#13-ocr-image-preprocessing-from-grayscaleupscale-to-binarization)
14. [UI: Gradio in a separate venv](#14-ui-gradio-prototype-over-streamlit-running-in-its-own-separate-venv)
15. [Enhancement choice: NER over RAG/caching](#15-mandatory-enhancement-named-entity-recognition-over-rag-or-caching)
16. [NER + regex combined mitigation](#16-combined-mitigation-ner--label-proximity-regex-matching-for-structured-fields)

**Part 2 — Known Limitations (from real-world testing)**
1. [Swagger UI file-array rendering bug](#1-swagger-ui-file-array-rendering)
2. [transformers v5.3 breaking change](#2-transformers-v53-removed-the-qa-pipeline-shortcut)
3. [Cross-document answer selection](#3-cross-document-answer-selection-can-pick-the-wrong-document)
4. [QA confidence miscalibration on non-prose documents](#4-extractive-qa-confidence-is-poorly-calibrated-on-non-prose-documents)
5. [OCR flattening loses document layout/structure](#5-ocr-flattening-loses-document-layoutstructure)
6. [Multi-row table layouts](#6-multi-row-table-layouts-defeat-same-line-label-matching)
7. [European number formatting](#7-european-number-formatting-affects-ner-and-regex-accuracy)
8. [NER entity boundary bleeding](#8-ner-entity-spans-occasionally-bleed-across-line-breaks)

---

# Part 1 — Design Decisions

## 1. Web framework: FastAPI (over Flask)
- **Alternatives considered:** Flask
- **Why FastAPI:** Assignment explicitly allows either. FastAPI was chosen because it auto-generates interactive API docs (`/docs`), which made manual testing much faster during development. It also has built-in request validation via type hints (e.g. `List[UploadFile]`), reducing boilerplate compared to Flask.
- **Trade-off:** Flask has a gentler learning curve and more tutorials/examples online. FastAPI's async nature and automatic validation can be confusing for beginners (we hit this directly with the Swagger UI file-array quirk — see Known Limitations #1).
- **Future improvement:** N/A — this decision is unlikely to change.

## 2. PDF text extraction: PyMuPDF (fitz)
- **Alternatives considered:** pdfplumber, pdfminer.six, PyPDF2
- **Why PyMuPDF:** Fast, actively maintained, simple API (`page.get_text()`), and it also supports rendering pages as images (`page.get_pixmap()`) — which we needed anyway for the OCR fallback, so one library covers both jobs.
- **Trade-off:** pdfplumber has better table-extraction support, which we don't need for this assignment but could matter for structured documents like invoices.
- **Future improvement:** If invoice/table data becomes important, consider pdfplumber or camelot for structured table extraction.

## 3. OCR engine: EasyOCR (over Tesseract)
- **Alternatives considered:** pytesseract (Tesseract), cloud OCR (Google Vision, AWS Textract)
- **Why EasyOCR:** Works out of the box with pip install, no separate system-level binary to install (unlike Tesseract). Reasonable accuracy without manual image preprocessing.
- **Trade-off:** Larger dependency (pulls in PyTorch), slower cold-start, slower per-image than Tesseract on CPU-only machines. Cloud OCR would likely be more accurate but costs money and requires API keys/internet access — not ideal for a self-contained take-home assignment.
- **Future improvement:** Could benchmark Tesseract vs EasyOCR accuracy on the actual test docs used, and pick based on real results instead of assumption.

## 4. Hybrid PDF extraction (text layer first, OCR fallback per page)
- **Alternatives considered:** (a) Always use OCR on every PDF page, ignoring any embedded text layer. (b) Two separate code paths/endpoints for "text PDFs" vs "scanned PDFs," decided upfront by the user.
- **Why hybrid, per-page:** Embedded text (when it exists) is faster and 100% accurate, so we prefer it. Falling back to OCR only when a page has no text layer means a single function correctly handles pure-text, pure-scan, and mixed PDFs without the user having to specify which type they're uploading.
- **Trade-off:** Slightly more complex code than "always OCR" or "always text-layer."
- **Future improvement:** Could add a quality check (if text layer returns very few characters relative to page size, treat it as suspect and OCR anyway, in case of corrupted/garbled text layers).

## 5. Storage: local folder per session (over a database)
- **Alternatives considered:** SQLite, PostgreSQL, in-memory Python dict
- **Why folder + session_id:** Simplest possible approach that still satisfies "session-based retrieval." No schema, no ORM, easy to inspect manually during development.
- **Trade-off:** Not scalable beyond a single machine/process, no query capability across sessions, files persist forever with no cleanup, and wouldn't survive a container restart without a mounted volume (later addressed — see `docker-compose.yml`'s volume mount).
- **Future improvement:** Move to SQLite for a lightweight, queryable upgrade. Add a cleanup/expiry job for old sessions.

## 6. Extracted text stored as sibling .txt files (over a JSON index or DB)
- **Alternatives considered:** Single JSON index file per session, database table
- **Why .txt files:** Easiest to implement and manually inspect/debug (just open the file in Notepad).
- **Trade-off:** No structured metadata (upload time, file size, etc.) unless added separately. Harder to query programmatically than JSON/DB.
- **Future improvement:** Wrap this in a small JSON index or SQLite table so retrieval logic doesn't depend on filename string matching.

## 7. Testing via curl (over relying solely on Swagger UI)
- **Why:** Swagger UI's auto-generated form for `List[UploadFile]` didn't reliably render a proper file-picker (see Known Limitations #1), causing a 422 error when a file path was typed as a string instead of actually uploaded. curl gave a reliable, scriptable way to test file uploads directly, and doubles as ready-made example requests for the README.
- **Future improvement:** Investigate the Swagger UI file-array rendering issue further so `/docs` is fully usable for manual testing too.

## 8. Validation: fail-fast on file type, per-file graceful handling on corrupt content
- **Alternatives considered:** (a) Skip invalid files silently and continue. (b) Reject the entire batch on any single bad file, including corrupt-but-correctly-typed files.
- **Why this split behavior:** A wrong file *type* is a fail-fast client error (400) — usually a mistake, so stopping immediately gives clear feedback. A file with the *right* type but corrupt content is handled per-file instead — recorded with an `"error"` field, rest of the batch still processes. Distinguishes "you probably made a mistake" from "this one file happens to be bad."
- **Trade-off:** Two different error-handling paths for what could look like similar failures adds a small amount of inconsistency.
- **Future improvement:** Could make this configurable (e.g. a "strict mode" flag that rejects the whole batch on any failure).

## 9. File size limit: 10MB, checked in-memory before writing to disk
- **Alternatives considered:** No limit at all; streaming to disk with a byte-counter that aborts mid-write if it exceeds the limit.
- **Why this approach:** Reading the file into memory first avoids partially-written oversized files. 10MB is a reasonable ceiling for scanned contracts/invoices.
- **Trade-off:** Not ideal for very large files or high concurrency (memory usage scales with concurrent uploads).
- **Future improvement:** Validate size via the `Content-Length` header up front and/or stream-check, for a production system.

## 10. Dummy test docs: generated programmatically (over sourcing real files online)
- **Alternatives considered:** Downloading real sample invoices/contracts, manually typing/printing documents by hand.
- **Why generated:** A small Python script (PyMuPDF for a real PDF text layer, Pillow for a rendered image) produces clean, purpose-built fixtures with known expected content, no licensing ambiguity, and easy to regenerate/extend.
- **Trade-off:** Synthetic documents don't stress-test OCR accuracy as much as genuine noisy scans would.
- **Future improvement:** Add real-world-style noisy scans — later done via downloaded real invoice/receipt samples during `/ask` testing (see Known Limitations #5–#8).

## 11. QA model: local DistilBERT (extractive) over an LLM API
- **Alternatives considered:** OpenAI/Anthropic API-based QA, local LLM (e.g. Llama via Ollama), other Hugging Face extractive QA models
- **Why DistilBERT-base-cased-distilled-squad:** Runs fully locally with no API key, no internet dependency at inference time, no per-request cost — fits the goal of an adaptable, reusable, self-contained service. Small enough to run on CPU, one-line `pipeline()` call via `transformers`.
- **Trade-off:** Extractive QA can only return a substring that literally appears in the document — no summarization or cross-sentence inference. Its confidence score is not well-calibrated outside of SQuAD-style prose (see Known Limitations #4).
- **Future improvement:** Swap in a generative LLM for questions needing synthesis, or as a fallback when extractive confidence is very low.

## 12. Confidence floor on /ask answers
- **Alternatives considered:** (a) No floor — always return the highest-scoring answer with no caveat. (b) Hard floor — reject the request entirely if confidence is below the threshold.
- **Why a soft floor (warning, not rejection):** `CONFIDENCE_FLOOR = 0.75`. Below this, the response still includes the answer, plus a `"warning"` field. Keeps the endpoint useful while being honest about reliability, rather than hiding a potentially-correct-but-unconfident answer behind a hard error.
- **Trade-off:** Only flags weak *winning* answers — doesn't fix cases where a wrong answer from an irrelevant document scores *above* the floor (see Known Limitations #3). Threshold chosen by observation, not systematic tuning.
- **Future improvement:** Tune the threshold against a larger set of real question/answer pairs; make it configurable via an env var like `STORAGE_DIR` already is.

## 13. OCR image preprocessing: from grayscale/upscale to binarization
- **Alternatives considered:** No preprocessing; generic contrast boost (`ImageEnhance.Contrast`); binarization/thresholding; regex-based post-hoc "correction" of suspected OCR errors.
- **First attempt — grayscale + 2x upscale:** A standard, general way to improve OCR accuracy on lower-resolution source images. Confirmed via testing that it changed model confidence on a test receipt (0.7847 → 0.5095), but did **not** conclusively fix an observed `$` → `5` misread on the same image.
- **Root cause identified:** The misread traced to anti-aliasing — font rendering adds soft gray pixels around glyph edges, blurring distinguishing strokes at small sizes. A generic contrast boost had little to work with, since the source images already used pure black text on white.
- **Fix — binarization (thresholding):** Forcing every pixel to pure black or white at a fixed threshold (150) removes the anti-aliased gray edges entirely. **Confirmed via testing:** after adding this, the `$` → `5` misread no longer occurred and currency values extracted correctly. Regex-based post-hoc correction was ruled out from the start as too fragile — it can't reliably distinguish a genuine OCR error from a legitimate number.
- **Trade-off:** Binarization isn't guaranteed to generalize to every image type (e.g. noisier real-world scans with uneven lighting, where a single global threshold may not suit the whole image). The threshold value was chosen empirically for this project's test images.
- **Future improvement:** Adaptive thresholding (cutoff computed per local region rather than one global value) for more varied real-world scans.

## 14. UI: Gradio prototype (over Streamlit), running in its own separate venv
- **Alternatives considered:** Streamlit; no UI at all (curl-only testing); building the UI inside the same virtual environment as the main app.
- **Why Gradio:** Purpose-built for quick "upload a file, get a model output" demos — built-in file upload and text components meant almost no custom layout code. Also the tool named first in the assignment's optional "UI" bullet.
- **Why a separate venv:** Installing Gradio pulled in a newer `huggingface-hub` version than `transformers` supports, breaking the QA pipeline entirely due to a genuine dependency conflict between the two packages. Since the UI only needs to be a client of the API (see below), it doesn't need `transformers` installed at all — isolating it into its own venv sidesteps the conflict completely.
- **Why decoupled via HTTP instead of importing app functions directly:** `ui.py` calls the running FastAPI server over HTTP (`requests.post(...)`), the same way curl has been used throughout. Keeps the API as the single source of truth.
- **Trade-off:** Requires running two processes side by side instead of one combined process.
- **Future improvement:** Containerize the UI alongside the API in Docker Compose so both start together with one command — **done** (see `docker-compose.yml`).

## 15. Mandatory enhancement: Named Entity Recognition (over RAG or caching)
- **Alternatives considered:** RAG (embeddings + FAISS retrieval), caching layer (Redis) for document embeddings.
- **Why NER:** Directly targets the most impactful real problem observed during testing — the QA model failing to associate labels with values on structured documents (e.g. asking "what is the VAT[%]?" on a real invoice returned "Gross" at confidence 0.0526). NER lets entities (PERCENT, MONEY, DATE, etc.) be matched to their nearest label as a second signal. Also the better scope fit given remaining time before delivery.
- **Why not RAG:** RAG would better address a *different* bug found during testing — cross-document mis-ranking (Known Limitations #3) — real and worth solving, but a larger lift (embeddings, chunking, vector similarity) for a problem secondary to the structured-text issue NER targets.
- **Why not caching:** Weakest fit — no embeddings are being generated (no RAG), so there'd be nothing to cache without building RAG first. Purely a performance optimization, hard to meaningfully demonstrate at this project's scale.
- **Future improvement:** RAG remains a strong next step if the cross-document ranking bug needs solving later — noted here as a deliberate scope decision, not an oversight.

## 16. Combined mitigation: NER + label-proximity regex matching for structured fields
- **Alternatives considered:** NER alone (entities list only, no accuracy improvement); full table-structure parsing (column-position matching across header/data rows, e.g. via pdfplumber).
- **Why combined NER + regex:** Pure NER (spaCy `en_core_web_sm`) reliably detects MONEY/DATE/PERCENT/ORG entities, satisfying the assignment's literal "highlight entities in responses" requirement. But it can't resolve *which* detected value answers a specific question — a regex matcher scoring each line of the (already row-grouped) text by how many words it shares with the actual question, restricted to lines containing a value matching the question's expected type, fills that gap for same-line label:value documents.
- **Result:** Confirmed working on `dummy_invoice.pdf` — "What is the total due?" correctly returns `structured_match: $1,999.00` from the "Total Due:" line, not the earlier, wrong "Price: $150.00" line-item match from before a line-scoring fix was applied.
- **Trade-off:** Only resolves same-line label:value formatting — does not resolve multi-row table layouts (see Known Limitations #6). Full table-position parsing was ruled out as too large a scope increase for the remaining timeline.
- **Future improvement:** Extend regex patterns to fully handle European number formatting (see Known Limitations #7); consider column-position-aware table parsing for the multi-row case.

---

# Part 2 — Known Limitations (from real-world testing)

## 1. Swagger UI file-array rendering
- Swagger UI (`/docs`) does not render a file-picker button for the `files` field on `POST /upload` — shows a plain text input instead. Confirmed, currently open upstream bug, not an issue in this project's code:
  - Since FastAPI 0.129.1, it generates OpenAPI schemas for file uploads using `"contentMediaType": "application/octet-stream"` (OpenAPI 3.1 / JSON Schema 2020-12), replacing the older `"format": "binary"`.
  - Swagger UI 5.x only renders a file-picker when it sees `"format": "binary"` — it doesn't yet understand `contentMediaType`. (See fastapi/fastapi discussion #14975 and swagger-api/swagger-ui issue #10825.)
  - Compounded by a second, older, separate Swagger UI limitation with *arrays* of files specifically.
  - Confirmed via web search this affects other developers broadly — upgrading FastAPI does not fix it (the newer version introduced the regression).
- The endpoint itself is correct and unaffected — verified via curl and end-to-end testing, including multi-file requests.
- **Workaround used:** test `/upload` via curl instead of `/docs` for this endpoint.

## 2. transformers v5.3 removed the QA pipeline shortcut
- Running `pipeline("question-answering", model=...)` on a fresh install raised `KeyError: "Unknown task question-answering"`. Confirmed via web search this is a real, documented breaking change in `transformers` 5.3 — the `"question-answering"` task shortcut was removed.
- **Fix:** Pinned `transformers<5` in `requirements.txt`.
- **Future improvement:** Revisit the pin once a stable replacement API is confirmed in `transformers` 5.x.

## 3. Cross-document answer selection can pick the wrong document
- `/ask` runs the QA model against every uploaded document independently and returns whichever has the highest confidence score. Extractive QA models always return *some* answer regardless of relevance, so an irrelevant document can score higher than the correct one. Observed directly: for "What is the total due?" across an invoice + a receipt, the receipt (wrong document) returned confidence 0.7847, beating the invoice's correct answer at 0.3759 — and 0.7847 is above the confidence floor, so no warning triggered either.
- **Why not fixed now:** Out of scope for the assignment timeline; documenting it is more honest than a rushed fix.
- **Future improvement:** A lightweight relevance pre-filter (keyword-overlap between question and document) before running QA, or RAG-based retrieval (see Design Decisions #15).

## 4. Extractive QA confidence is poorly calibrated on non-prose documents
- DistilBERT-SQuAD is trained on clean, full-sentence Wikipedia paragraphs. Tested against real documents (structured invoices, and the assignment brief itself), confidence scores were extremely low (0.0–0.13) even for directionally reasonable answers (e.g. "AI Backend Developer Assignments" for "what is the name of the assignment?" scored 0.0004). This isn't specific to invoices — it's a general calibration gap between SQuAD prose and real-world document formatting (headers, bullets, multi-column layout, label:value pairs).
- **Impact:** The confidence floor correctly flags all of these as low-confidence, but can't distinguish "wrong guess" from "right guess phrased oddly for this model."
- **Future improvement:** A document-QA-specific model (e.g. LayoutLM family) or a generative LLM-based approach would likely have better answers and better-calibrated confidence.

## 5. OCR flattening loses document layout/structure
- Real-world invoice/receipt images showed inaccurate answers traceable to a cause more specific than confidence calibration alone: OCR extracts text in approximate reading order as a flat string, discarding the 2D positional relationships (table rows/columns, label-value alignment) that give structured documents their meaning. A QA model reading the flattened text can no longer reliably tell which number belongs to which label, since that link was purely visual/positional in the original document.
- **Distinct from #4:** #4 is about confidence being poorly calibrated on terse/structured phrasing. This is about actual information loss during extraction — the correct label-value association may not be recoverable from the flattened text at all, regardless of model confidence.
- **Partial mitigation:** Row-grouping was implemented (reconstructing line/row order from OCR bounding boxes) and confirmed to fix the underlying reading-order bug, but testing showed answers were still often incorrect afterward — confirming this and the confidence-calibration issue are two separate, stacked problems, not one.
- **Future improvement:** A layout-aware model (e.g. LayoutLM, trained using bounding box/position data, not just token sequence) would address this directly.

## 6. Multi-row table layouts defeat same-line label matching
- Testing against a real downloaded invoice image showed a VAT percentage positioned in a header row (`VAT [%]  Net worth  VAT  Gross worth`) with its actual value in a separate data row below it, aligned by column position rather than proximity in the flattened text. Neither the QA model, spaCy NER, nor the same-line regex matcher can resolve this, since none of them have access to column-position information — only row-level text order.
- **Root cause:** True table structure (which column a value belongs to) is a 2D spatial relationship lost once text is linearized, even when row order itself is correct.
- **Future improvement:** Column-aware table extraction (e.g. `pdfplumber`'s table detection) would be the correct fix — out of scope for this assignment's timeline.

## 7. European number formatting affects NER and regex accuracy
- A real downloaded invoice used European number formatting (comma as decimal separator, space as thousands separator, e.g. `"1 606,67"`) rather than the US/UK format both spaCy's English model and the project's regex patterns assume.
- **Impact on NER:** spaCy misclassified plain prices as `PERCENT` or `CARDINAL` instead of `MONEY` (e.g. `"29,99" → PERCENT`, incorrect).
- **Impact on regex matcher:** the `MONEY` pattern originally required a period before the final two digits, silently failing to match any value in this document's format until broadened to accept commas too. Even after that fix, the space-as-thousands-separator convention causes partial matches (e.g. `"606,67"` instead of the full `"1 606,67"`).
- **Future improvement:** Detect number-format locale (or accept a locale parameter) and adjust regex patterns and/or apply a normalization pass before NER.

## 8. NER entity spans occasionally bleed across line breaks
- Observed on the same real invoice: `"Michael Street\nDenisesshire" → PERSON` incorrectly merged an address fragment across a row boundary into one nonsensical entity. spaCy's default sentence/entity segmentation doesn't treat embedded newlines from row-grouped text as strong boundaries the way it would treat actual sentence punctuation.
- **Future improvement:** Pass each row-grouped line to spaCy as a separate call rather than the whole multi-line text at once, forcing entity boundaries to respect row structure — not implemented due to remaining time constraints.