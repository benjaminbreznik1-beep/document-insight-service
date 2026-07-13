from transformers import pipeline

MODEL_NAME = "distilbert-base-cased-distilled-squad"
qa_pipeline = pipeline ("question-answering", model= MODEL_NAME)

def answer_question (question: str, context: str) -> dict:
    result = qa_pipeline(question = question, context =context)
    return {
        "answer": result ["answer"],
        "confidence": round (result ["score"], 4)
    }