# SecureLens setup

## 1. Folder structure
backend/      FastAPI backend
frontend/     Streamlit UI
ai/           CLIP / OCR / Text Embedding logic
database/     ChromaDB related code
dataset/      test data
tests/        test code

## 2. Install
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
pip install -r requirements.txt

## 3. OCR note
pytesseract is the Python wrapper. The Tesseract OCR engine itself must also be installed on the operating system.

## 4. Ollama
Ollama is treated as the local LLM/API environment. CLIP, OCR and Text Embedding are handled by Python-side components unless the team later changes the architecture.

## 5. Metadata
metadata.csv contains the planned experimental dataset records. The security_level values 1/2/3 are project test values, not real company security classifications.
