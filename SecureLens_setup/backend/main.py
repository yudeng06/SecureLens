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

from backend import audit_log, ollama_client, policy_settings
from backend.pipeline import detect, detect_file, register_document, register_file, register_public
from database import chroma_manager as db

app = FastAPI(title="SecureLens API")


def _risk_summary(r: dict) -> dict:
    """리스크 공식 결과 요약 (점수 분해 포함). 사용자 개인정보는 넣지 않는다."""
    risk = r.get("risk")
    if not risk:
        return {"similarity_decision": r.get("similarity_decision"), "risk": None}
    top = risk["top"] or {}
    return {"similarity_decision": r["similarity_decision"],
            "risk": {"formula": risk.get("formula"), "R": risk["risk"], "decision": risk["decision"],
                     "breakdown": top.get("breakdown"), "G": top.get("G"), "A": top.get("A"), "E": top.get("E"), "U": top.get("U"),
                     "M": top.get("M"), "L": top.get("L"), "P": top.get("P"), "P_reason": top.get("P_reason"),
                     "T": top.get("T"), "variant": top.get("variant"), "override": top.get("override")}}


def _summary(r: dict) -> dict:
    out = {k: r[k] for k in ("matched", "matched_metadata", "clip_similarity", "clip_best_angle",
                             "ocr_similarity", "final_similarity", "score_method",
                             "decision", "risk_level", "message", "elapsed_sec")}
    out.update(_risk_summary(r))
    out["audit_log_id"] = (r.get("audit") or {}).get("log_id")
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
async def detect_upload(file: UploadFile = File(...), explain: bool = False, user_id: str | None = Form(None),
                        channel: str | None = Form(None)):
    data = await file.read()
    img = Image.open(io.BytesIO(data))
    r = detect(img, user_id=user_id, file_name=file.filename, data=data, channel=channel)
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
async def detect_file_upload(file: UploadFile = File(...), user_id: str | None = Form(None),
                             channel: str | None = Form(None)):
    try:
        r = detect_file(await file.read(), file.filename, user_id=user_id, channel=channel)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    # 기밀 원문·추출 텍스트는 응답에 넣지 않는다
    out = {k: r[k] for k in ("matched", "matched_metadata", "doc_similarity", "final_similarity",
                             "score_method", "decision", "risk_level", "message", "elapsed_sec")}
    out.update(_risk_summary(r))
    out["audit_log_id"] = (r.get("audit") or {}).get("log_id")
    return out


# ── 보안팀 감사 로그 · 관리자 정책 설정 (7주차) ──────────────────
@app.get("/audit_log")
def audit_log_list(limit: int = 100, decision: str | None = None):
    return audit_log.read(limit, decision)


@app.get("/audit_report")
def audit_report(since: str | None = None, fmt: str = "json"):
    """보안팀 현황 리포트 (8주차): 부서·자산·사용자·채널별 차단/경고 집계. fmt=md 면 Markdown."""
    rep = audit_log.report(since=since)
    return {"markdown": audit_log.report_markdown(rep)} if fmt == "md" else rep


@app.get("/audit_weekly")
def audit_weekly(end: str | None = None, days: int = 7, fmt: str = "json"):
    """주간 리포트 (10주차): end 까지 days 일 vs 직전 같은 기간. fmt=md 면 Markdown."""
    wk = audit_log.weekly_report(end, days)
    return {"markdown": audit_log.weekly_markdown(wk)} if fmt == "md" else wk


@app.get("/policy")
def policy_get():
    return {"overrides": policy_settings.load(), "editable": list(policy_settings.EDITABLE)}


@app.post("/policy")
def policy_set(values: dict):
    try:
        return policy_settings.save(values)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
