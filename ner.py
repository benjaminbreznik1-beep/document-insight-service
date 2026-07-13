import spacy

nlp = spacy.load("en_core_web_sm")


def extract_entities(text: str) -> list:
    doc = nlp(text)
    return [
        {"text": ent.text, "label": ent.label_}
        for ent in doc.ents
    ]

import re

FIELD_PATTERNS = {
    "PERCENT": (["%", "percent", "vat", "tax"], r"\d+(\.\d+)?\s*%"),
    "MONEY": (["total", "due", "cost", "price", "amount", "worth", "gross", "net", "$"], r"\$?\s?\d[\d,]*[.,]\d{2}"),
    "DATE": (["date", "when", "issued"], r"\d{4}-\d{2}-\d{2}"),
}


def detect_expected_type(question: str) -> str:
    question_lower = question.lower()
    for field_type, (keywords, pattern) in FIELD_PATTERNS.items():
        if any(keyword in question_lower for keyword in keywords):
            return field_type
    return None


def find_structured_value(question: str, context: str):
    expected_type = detect_expected_type(question)
    if not expected_type:
        return None

    keywords, pattern = FIELD_PATTERNS[expected_type]
    question_words = [w.strip("?.,!").lower() for w in question.split() if len(w) > 2]

    best_line = None
    best_score = 0

    for line in context.split("\n"):
        line_lower = line.lower()
        match = re.search(pattern, line)
        if not match:
            continue

        score = sum(1 for word in question_words if word in line_lower)
        if score > best_score:
            best_score = score
            best_line = (line, match)

    if best_line is None:
        return None

    line, match = best_line
    return {
        "value": match.group(0).strip(),
        "type": expected_type,
        "source_line": line.strip()
    }