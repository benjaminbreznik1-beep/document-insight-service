"""
One-off script to generate dummy test documents for test_docs/.
Run once with: python generate_test_docs.py
Safe to delete after running - it's not part of the actual application.
"""

import os
import fitz  # PyMuPDF
from PIL import Image, ImageDraw, ImageFont

TEST_DOCS_DIR = "test_docs"
os.makedirs(TEST_DOCS_DIR, exist_ok=True)

# --- 1. Fake invoice PDF (real embedded text layer) ---

invoice_text = """INVOICE #1042
Date: 2026-07-09
Bill To: Acme Corp

Item: Consulting Services        Qty: 10      Price: $150.00
Item: Software License           Qty: 1       Price: $499.00

Total Due: $1,999.00
Payment Terms: Net 30
"""

pdf_path = os.path.join(TEST_DOCS_DIR, "dummy_invoice.pdf")
doc = fitz.open()
page = doc.new_page()
page.insert_text((50, 72), invoice_text, fontsize=12)
doc.save(pdf_path)
doc.close()
print(f"Created {pdf_path}")

# --- 2. Fake "scanned" receipt image (no text layer, needs OCR) ---

receipt_text = [
    "COFFEE SHOP",
    "123 Main Street",
    "",
    "1x Latte           $4.50",
    "1x Croissant       $3.25",
    "",
    "TOTAL:             $7.75",
    "",
    "Thank you!",
]

img_width, img_height = 400, 400
image = Image.new("RGB", (img_width, img_height), color="white")
draw = ImageDraw.Draw(image)

try:
    font = ImageFont.truetype("arial.ttf", 18)
except IOError:
    font = ImageFont.load_default()

y = 20
for line in receipt_text:
    draw.text((20, y), line, fill="black", font=font)
    y += 30

img_path = os.path.join(TEST_DOCS_DIR, "dummy_receipt.png")
image.save(img_path)
print(f"Created {img_path}")

print("\nDone. Two dummy test docs created in test_docs/.")
