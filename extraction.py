import re
import fitz  
import easyocr
from PIL import Image
import numpy as np

ocr_reader = easyocr.Reader(['en'])

def normalize_text(text: str) -> str:
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    return "\n".join(line for line in lines if line)

def group_ocr_results_by_row(results, y_threshold=15):
    boxes = []
    for bbox, text, conf in results:
        top_y = min(point[1] for point in bbox)
        left_x = min(point[0] for point in bbox)
        boxes.append((top_y, left_x, text))

    boxes.sort(key=lambda b: b[0])  # sort top-to-bottom first

    rows = []
    for top_y, left_x, text in boxes:
        placed = False
        for row in rows:
            if abs(row["y"] - top_y) <= y_threshold:
                row["items"].append((left_x, text))
                placed = True
                break
        if not placed:
            rows.append({"y": top_y, "items": [(left_x, text)]})

    lines = []
    for row in rows:
        row["items"].sort(key=lambda item: item[0])  # left-to-right within the row
        lines.append(" ".join(text for _, text in row["items"]))

    return "\n".join(lines)

#SCALE IMAGE SO OCR IS LESS LIKELY TO MISSREAD
def preprocess_for_ocr(image: Image.Image) -> Image.Image:
    image = image.convert("L")  # grayscale
    threshold = 150
    image = image.point(lambda p: 255 if p > threshold else 0)  # pure black/white
    scale = 2
    image = image.resize((image.width * scale, image.height * scale), Image.LANCZOS)
    return image

def extract_text_from_pdf(file_path: str) -> str:
    text = ""
    doc = fitz.open(file_path)
    for page in doc:
        page_text = page.get_text()
        if page_text.strip():
            text += page_text
        else:                                        #added so PDF scans can be readable aswell
            pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2))
            img_array = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(
                pixmap.height, pixmap.width, pixmap.n
            )
            results = ocr_reader.readtext(img_array)
            text += group_ocr_results_by_row(results) + "\n"
    doc.close()
    return normalize_text(text)


def extract_text_from_image(file_path: str) -> str:
    image = Image.open(file_path).convert("RGB")
    image = preprocess_for_ocr(image)
    img_array = np.array(image)
    results = ocr_reader.readtext(img_array)
    text = group_ocr_results_by_row(results)
    return normalize_text(text)