# tests/sanity — 설치 확인용 스크립트

프로젝트 초기에 라이브러리가 제대로 설치됐는지만 확인하던 일회성 스크립트입니다.
탐지 파이프라인과는 관계없고, 다른 코드에서 불러 쓰지 않습니다. (원래 `database/`, `frontend/` 에 있던 파일)

| 파일 | 확인하는 것 | 실행 |
|---|---|---|
| `test_chroma.py` | ChromaDB 동작 | `python tests/sanity/test_chroma.py` |
| `test_embedding.py` | sentence-transformers 동작 | `python tests/sanity/test_embedding.py` |
| `test_ocr.py` + `test_image.png` | Tesseract 한글 OCR | `python tests/sanity/test_ocr.py` |
| `test_ollama.py` | Ollama(llama3) 응답 | `python tests/sanity/test_ollama.py` |
| `app_test.py` | Streamlit 실행 | `python -m streamlit run tests/sanity/app_test.py` |
