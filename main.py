import os
import uuid

from fastapi import FastAPI, UploadFile, File, HTTPException
from typing import List

from pathlib import Path

from extraction import extract_text_from_pdf, extract_text_from_image

from pydantic import BaseModel
from qa import answer_question

from ner import extract_entities, find_structured_value

app = FastAPI(title="Document Insight Service")

STORAGE_DIR = os.environ.get("STORAGE_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), "storage")) 
os.makedirs(STORAGE_DIR, exist_ok=True)
ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg"}
MAX_FILE_SIZE_MB = 10
MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024
CONFIDENCE_FLOOR = 0.75

@app.get("/health")
def health_check():
    return {"status": "working"}


@app.post ("/upload")
def upload_documents(files: List[UploadFile] = File(...)):
    session_id = str(uuid.uuid4())
    session_folder = os.path.join(STORAGE_DIR, session_id)
    os.makedirs(session_folder, exist_ok=True)

    processed_files=[]

    for uploaded_file in files:
        filename = uploaded_file.filename
        extension = os.path.splitext(filename)[1].lower()

        #FIRST CHECK FILE TYPE
        if extension not in ALLOWED_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported file type '{extension}' for file '{filename}'. "
                       f"Allowed types: {', '.join(ALLOWED_EXTENSIONS)}"
            )
        #SECOND CHECK FILE SIZE
        contents = uploaded_file.file.read()
        if len(contents) > MAX_FILE_SIZE_BYTES:
            raise HTTPException(
                status_code=400,
                detail=f"File '{filename}' exceeds the {MAX_FILE_SIZE_MB}MB size limit."
            )
        
        #Protecting path 
        safe_filename = Path(filename).name
        file_path = os.path.join(session_folder, safe_filename)
        
        with open(file_path, "wb") as f:
            f.write(contents)

        # TEXT EXTRACTION
        try:
            if extension == ".pdf":
                extracted_text = extract_text_from_pdf(file_path)
            else:
                extracted_text = extract_text_from_image(file_path)
        except Exception as e:
            processed_files.append({
                "filename": filename,
                "characters_extracted": 0,
                "error": f"Failed to extract text: {str(e)}"
            })
            continue

        text_path = file_path + ".txt"

        with open(text_path, "w", encoding="utf-8") as f:
            f.write(extracted_text)

        processed_files.append({
            "filename": uploaded_file.filename,
            "characters_extracted": len(extracted_text)
        })

    return {
        "session_id": session_id,
        "files": processed_files
    }

class AskRequest(BaseModel):
    session_id: str
    question: str


@app.post("/ask")
def ask_question(request: AskRequest):
    session_folder = os.path.join(STORAGE_DIR, request.session_id)

    if not os.path.isdir(session_folder):
        raise HTTPException(
            status_code=404,
            detail=f"No session found with id '{request.session_id}'. Upload documents first."
        )

    text_files = [f for f in os.listdir(session_folder) if f.endswith(".txt")]

    if not text_files:
        raise HTTPException(
            status_code=404,
            detail="No extracted text found for this session."
        )

    best_result = None
    best_context = None

    for text_filename in text_files:
        text_path = os.path.join(session_folder, text_filename)
        with open(text_path, "r", encoding="utf-8") as f:
            context = f.read()

        if not context.strip():
            continue

        result = answer_question(question=request.question, context=context)

        if best_result is None or result["confidence"] > best_result["confidence"]:
            best_result = {
                "answer": result["answer"],
                "confidence": result["confidence"],
                "source_document": text_filename.replace(".txt", "")
            }
            best_context = context

    if best_result is None:
        raise HTTPException(
            status_code=404,
            detail="Could not find an answer - no readable text in this session's documents."
        )

    response = {
        "question": request.question,
        **best_result
    }

    if best_result["confidence"] < CONFIDENCE_FLOOR:
        response["warning"] = (
            f"Low confidence ({best_result['confidence']}) - please verify this answer "
            f"against the source document '{best_result['source_document']}'."
        )
        structured_match = find_structured_value(request.question, best_context)
        if structured_match:
            response["structured_match"] = structured_match

    response["entities"] = extract_entities(best_context)

    return response