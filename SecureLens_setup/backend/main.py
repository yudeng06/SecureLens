"""
SecureLens FastAPI 백엔드
실행 (프로젝트 루트에서): python -m uvicorn backend.main:app --reload
문서: http://127.0.0.1:8000/docs

Streamlit PoC 는 backend.pipeline 을 직접 import 해서 쓰고,
외부 시스템(DLP 에이전트 등)은 이 API 로 같은 기능을 호출한다.
"""
import io

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from PIL import Image

from backend import ollama_client
from backend.pipeline import detect, detect_file, register_document, register_file, register_public
from database import chroma_manager as db

app = FastAPI(title="SecureLens API")


def _summary(r: dict) -> dict:
    out = {k: r[k] for k in ("matched", "matched_metadata", "clip_similarity", "clip_best_angle",
                             "ocr_similarity", "final_similarity", "score_method",
                             "decision", "risk_level", "message", "elapsed_sec")}
    # 기밀 문서의 OCR 원문은 업로드한 직원에게 절대 돌려주지 않는다 (API 응답을 통한 2차 유출 방지)
    if out["matched_metadata"]:
        out["matched_metadata"] = {k: v for k, v in out["matched_metadata"].items() if k != "ocr_text"}
    return out


@app.get("/")
def read_root():
    return {"status": "ok"}


@app.get("/health")
def health():
    ok, msg = ollama_client.is_available()
    return {"status": "ok", "documents": len(db.list_documents()), "ollama": {"ok": ok, "message": msg}}


@app.get("/documents")
def documents():
    return [{k: v for k, v in m.items() if k != "ocr_text"} for m in db.list_documents()]


@app.post("/register")
async def register(document_id: str = Form(...), document_name: str = Form(...),
                   security_level: str = Form(...), file: UploadFile = File(...)):
    img = Image.open(io.BytesIO(await file.read()))
    return register_document(img, document_id, document_name, security_level, file.filename)


@app.post("/detect")
async def detect_upload(file: UploadFile = File(...), explain: bool = False):
    img = Image.open(io.BytesIO(await file.read()))
    r = detect(img)
    out = _summary(r)
    if explain:
        out["llm_explanation"] = ollama_client.explain_detection(r)
    return out


# ── 문서 파일 (Word / Excel / PDF / 소스코드) ──────────────────
@app.get("/files")
def files():
    return db.list_text_documents()


@app.post("/register_file")
async def register_file_upload(document_id: str = Form(...), document_name: str = Form(...),
                               security_level: str = Form(...), file: UploadFile = File(...)):
    try:
        return register_file(await file.read(), document_id, document_name, security_level, file.filename)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ── 공개 양식 화이트리스트 (기밀 아님: 표준 빈 양식·공개 자료) ──────────
@app.get("/public")
def public_list():
    return db.list_public()


@app.post("/register_public")
async def register_public_upload(name: str = Form(...), file: UploadFile = File(...)):
    try:
        return register_public(await file.read(), file.filename, name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/detect_file")
async def detect_file_upload(file: UploadFile = File(...)):
    try:
        r = detect_file(await file.read(), file.filename)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    # 기밀 원문·추출 텍스트는 응답에 넣지 않는다
    return {k: r[k] for k in ("matched", "matched_metadata", "doc_similarity", "final_similarity",
                              "score_method", "decision", "risk_level", "message", "elapsed_sec")}
