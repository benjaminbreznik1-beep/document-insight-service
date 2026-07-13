import gradio as gr
import requests

import os

API_URL = os.environ.get("API_URL", "http://127.0.0.1:8000")

def upload_files(files):
    if not files:
        return "No files selected.", None

    files_payload = []
    for file_path in files:
        filename = file_path.split("\\")[-1].split("/")[-1]
        files_payload.append(("files", (filename, open(file_path, "rb"))))

    response = requests.post(f"{API_URL}/upload", files=files_payload)

    if response.status_code != 200:
        return f"Upload failed: {response.text}", None

    data = response.json()
    session_id = data["session_id"]

    summary_lines = [f"Session ID: {session_id}", ""]
    for f in data["files"]:
        if "error" in f:
            summary_lines.append(f"{f['filename']}: FAILED - {f['error']}")
        else:
            summary_lines.append(f"{f['filename']}: {f['characters_extracted']} characters extracted")

    return "\n".join(summary_lines), session_id


def ask_question(session_id, question):
    if not session_id:
        return "Please upload documents first."
    if not question.strip():
        return "Please enter a question."

    response = requests.post(
        f"{API_URL}/ask",
        json={"session_id": session_id, "question": question}
    )

    if response.status_code != 200:
        return f"Error: {response.text}"

    data = response.json()
    result = f"Answer: {data['answer']}\nConfidence: {data['confidence']}\nSource: {data['source_document']}"

    if "warning" in data:
        result += f"\n\nWarning: {data['warning']}"

    return result


with gr.Blocks(title="Document Insight Service") as demo:
    gr.Markdown("# Document Insight Service")
    gr.Markdown("Upload documents, then ask questions about them.")

    session_state = gr.State(None)

    file_input = gr.File(file_count="multiple", label="Upload documents (PDF, PNG, JPG)")
    upload_button = gr.Button("Upload")
    upload_output = gr.Textbox(label="Upload result", lines=6)

    question_input = gr.Textbox(label="Ask a question about your documents")
    ask_button = gr.Button("Ask")
    answer_output = gr.Textbox(label="Answer", lines=6)

    upload_button.click(
        fn=upload_files,
        inputs=file_input,
        outputs=[upload_output, session_state]
    )

    ask_button.click(
        fn=ask_question,
        inputs=[session_state, question_input],
        outputs=answer_output
    )

demo.launch(server_name="0.0.0.0")