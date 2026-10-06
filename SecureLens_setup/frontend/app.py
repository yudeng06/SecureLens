"""
SecureLens - 이미지 변형 우회 기밀유출 탐지 PoC (Streamlit)
실행 (프로젝트 루트에서):  python -m streamlit run frontend/app.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd
import streamlit as st
from PIL import Image

import config
from ai import clip_model, text_embedding
from backend import image_transform, ollama_client, risk_engine
from backend.pipeline import detect, detect_file, register_document, register_file, register_public
from database import chroma_manager as db

st.set_page_config(page_title="SecureLens PoC", page_icon="🔒", layout="wide")

DECISION_STYLE = {
    "BLOCK": ("#fdecea", "#d32f2f", "⛔"),
    "WARNING": ("#fff8e1", "#f9a825", "⚠️"),
    "ALLOW": ("#e8f5e9", "#2e7d32", "✅"),
}


@st.cache_resource(show_spinner="AI 모델 로딩 중 (CLIP / Text Embedding)...")
def warm_up():
    clip_model.load_model()
    text_embedding.load_model()
    if config.USE_SEMANTIC:
        text_embedding.load_semantic_model()
    return True


def decision_box(result: dict):
    bg, fg, icon = DECISION_STYLE[result["decision"]]
    st.markdown(
        f"""<div style="background:{bg};border:3px solid {fg};border-radius:10px;padding:18px 22px;margin:8px 0;">
        <div style="color:{fg};font-size:28px;font-weight:800;">{icon} {result['risk_level']} RISK → {result['decision']}</div>
        <div style="color:#222;font-size:18px;margin-top:4px;">Final Similarity: <b>{result['final_similarity']:.3f}</b></div>
        <div style="color:#333;font-size:16px;margin-top:6px;">{result['message']}</div></div>""",
        unsafe_allow_html=True,
    )
    risk_box(result)


def risk_box(result: dict):
    """리스크 공식 R = 100·M·S·(0.5L+0.25P+0.25T) 의 점수 분해 (등급·권한·우회) 표시."""
    risk = result.get("risk")
    if not risk:
        return
    top = risk["top"]
    u = risk.get("user")
    who = f"{u['성명']} · {u['department']} · {u['role']}" if u else "미식별 사용자 (권한 비허가로 간주)"
    st.markdown(f"**리스크 점수 R = {risk['risk']:.1f}** → {risk['decision_ko']} "
                f"(유사도만으로는 {result['similarity_decision']}) · 업로드: {who}")
    if not top:
        st.caption("기밀 자산과의 매칭 근거 없음 → R = 0")
        return
    bd = top["breakdown"]
    st.progress(min(risk["risk"] / 100, 1.0), text=f"등급 {bd['등급']} + 권한 {bd['권한']} + 우회 {bd['우회']} = {risk['risk']}"
                                                    "  (안전 < 30 ≤ 경고 < 50 ≤ 차단)")
    st.caption(f"M(매칭 확신도) {top['M']} · L(등급) {top['L']} · P(권한) {top['P']} [{top['P_reason']}] · "
               f"T(우회) {top['T']} [{top['variant']}] · S(상태) {top['S']}"
               + (f" · 강제 규칙: {top['override']}" if top.get("override") else ""))


def fmt(v):
    return "OCR 결과 없음" if v is None else f"{v:.3f}"


def show_result(result: dict, test_img: Image.Image, test_label: str):
    st.divider()
    st.subheader("🔎 탐지 결과 (현재 모델에서 측정된 실제 값)")
    meta = result["matched_metadata"]

    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**[원본 기밀 문서]**")
        if meta:
            st.image(str(config.CONFIDENTIAL_DIR / meta["file_name"]), width="stretch")
            st.markdown(f"### {meta['document_id']}")
            st.caption(meta["document_name"])
        else:
            st.info("매칭된 기밀 문서 없음")
    with c2:
        st.markdown("**[변형된 테스트 이미지]**")
        st.image(test_img, width="stretch")
        st.markdown(f"### {test_label}")

    st.markdown("<div style='text-align:center;font-size:32px;'>↓</div>", unsafe_allow_html=True)

    detail = result["ocr_detail"]
    rows = [
        ("CLIP Image Similarity", f"{result['clip_similarity']:.3f}",
         ("좌우 반전 보정" if result['clip_best_angle'] == "mirror" else f"회전 보정 {result['clip_best_angle']}°")
         if config.CLIP_ROTATION_TTA else "TTA 꺼짐"),
        ("OCR Similarity", fmt(result["ocr_similarity"]),
         f"임베딩 {detail['embedding']:.3f} / n-gram {detail['ngram']:.3f}" if detail else "-"),
        ("Final Similarity", f"{result['final_similarity']:.3f}", result["score_method"]),
        ("Security Level", meta["security_level"] if meta else "-", ""),
        ("Risk Level", result["risk_level"], ""),
        ("Decision", result["decision"], ""),
    ]
    st.table(pd.DataFrame(rows, columns=["항목", "값", "비고"]).set_index("항목"))
    decision_box(result)
    st.caption(f"처리 시간 {result['elapsed_sec']:.1f}s · "
               f"정책: BLOCK ≥ {config.IMAGE_BLOCK_THRESHOLD} / WARNING ≥ {config.WARNING_THRESHOLD} "
               f"(CLIP 단독: BLOCK ≥ {config.CLIP_ONLY_BLOCK_THRESHOLD} / WARNING ≥ {config.CLIP_ONLY_WARNING_THRESHOLD})")

    with st.expander("OCR 추출 텍스트 비교"):
        a, b = st.columns(2)
        a.markdown("**원본 (등록 시 OCR)**")
        a.text_area("orig", meta["ocr_text"] if meta else "", height=180, label_visibility="collapsed")
        b.markdown(f"**업로드 이미지 OCR** (보정 {result['query_ocr_angle']}°)")
        b.text_area("query", result["query_ocr_text"] or "(OCR 결과 없음)", height=180,
                    label_visibility="collapsed")

    if len(result["candidates"]) > 1:
        with st.expander("다른 후보 문서와의 유사도"):
            st.dataframe(pd.DataFrame([{
                "문서": c["document_id"], "CLIP": round(c["clip_similarity"], 3),
                "OCR": None if c["ocr_similarity"] is None else round(c["ocr_similarity"], 3),
                "최종": round(c["final_similarity"], 3), "판정": c["decision"],
            } for c in result["candidates"]]), hide_index=True)

    if st.button("🤖 Ollama(LLM)로 관리자 보고서 생성", key="ollama_btn"):
        with st.spinner(f"Ollama {config.OLLAMA_MODEL} 호출 중..."):
            st.session_state["ollama_text"] = ollama_client.explain_detection(result)
    if st.session_state.get("ollama_text"):
        st.info(st.session_state["ollama_text"])
        st.caption("※ 판정은 CLIP·OCR 수치로 결정되며, Ollama는 설명문만 생성합니다.")


# ════════════════════════════════════════════════
warm_up()

with st.sidebar:
    st.header("👤 업로드 사용자")
    _users = risk_engine.users()
    _ids = [""] + list(_users)
    st.session_state["user_id"] = st.selectbox(
        "리스크 점수의 권한(P) 계산에 사용", _ids,
        format_func=lambda i: f"{_users[i]['성명']} · {_users[i]['department']} · {_users[i]['role']}" if i
        else "미식별 사용자 (비허가 취급)", key="user_select") or None
    st.divider()
    st.header("⚙️ 시스템 상태")
    st.write(f"**CLIP**: {config.CLIP_MODEL_NAME} ({config.CLIP_PRETRAINED}) · Python")
    st.write(f"**OCR**: Tesseract {config.OCR_LANG} · Python")
    st.write(f"**Text Emb.**: {config.TEXT_EMBEDDING_MODEL.split('/')[-1]}")
    ok, msg = ollama_client.is_available()
    (st.success if ok else st.warning)(msg)
    st.write(f"**가중치**: CLIP {config.CLIP_WEIGHT} / OCR {config.OCR_WEIGHT}")
    st.write(f"**정책(이미지)**: BLOCK ≥ {config.IMAGE_BLOCK_THRESHOLD}, WARNING ≥ {config.WARNING_THRESHOLD}"
             f" · CLIP 단독 BLOCK ≥ {config.CLIP_ONLY_BLOCK_THRESHOLD}, WARNING ≥ {config.CLIP_ONLY_WARNING_THRESHOLD}")
    st.write(f"**정책(문서)**: BLOCK ≥ {config.BLOCK_THRESHOLD}, WARNING ≥ {config.DOC_WARNING_THRESHOLD}")

    st.divider()
    st.header("📁 등록된 기밀 문서")
    docs = db.list_documents()
    if docs:
        st.dataframe(pd.DataFrame([{"ID": d["document_id"], "문서명": d["document_name"],
                                    "등급": d["security_level"]} for d in docs]), hide_index=True)
        del_id = st.selectbox("삭제할 문서", ["-"] + [d["document_id"] for d in docs])
        if st.button("선택 문서 삭제") and del_id != "-":
            db.delete_document(del_id)
            st.rerun()
    else:
        st.caption("아직 등록된 문서가 없습니다.")
    files = db.list_text_documents()
    if files:
        st.caption("문서 파일 (Word·Excel·PDF·코드)")
        st.dataframe(pd.DataFrame([{"ID": d["document_id"], "파일": d["file_name"],
                                    "등급": d["security_level"]} for d in files]), hide_index=True)

st.title("🔒 SecureLens · 이미지 변형 우회 기밀유출 탐지 PoC")
st.caption("CLIP 이미지 임베딩 + OCR 텍스트 유사도 → ChromaDB 검색 → 위험도 정책 판정 (테스트용 가상 문서만 사용)")

tab_demo, tab_upload, tab_compare, tab_files = st.tabs(
    ["🧪 등록 · 우회 테스트", "👤 직원 이미지 업로드", "📊 변형별 비교표", "📄 문서 파일 (Word·Excel·PDF·코드)"])

# ── 탭 1: 등록 + 변형 테스트 ──────────────────────
with tab_demo:
    left, right = st.columns(2, gap="large")

    with left:
        st.subheader("① 기밀문서 등록 (관리자)")
        with st.form("register_form", clear_on_submit=False):
            doc_id = st.text_input("문서 ID", value="CONF-001")
            doc_name = st.text_input("문서명", value="설계도면_A")
            level = st.selectbox("보안등급", config.SECURITY_LEVELS)
            up = st.file_uploader("기밀 문서 이미지", type=["png", "jpg", "jpeg", "bmp", "webp"])
            submitted = st.form_submit_button("기밀문서 등록", type="primary")
        if submitted:
            if not (doc_id and doc_name and up):
                st.error("문서 ID, 문서명, 이미지를 모두 입력하세요.")
            else:
                with st.spinner("CLIP 임베딩 → OCR → 텍스트 임베딩 → ChromaDB 저장 중..."):
                    r = register_document(Image.open(up), doc_id.strip(), doc_name.strip(), level, up.name)
                st.success(f"✅ {r['document_id']} 등록 완료 ({r['elapsed_sec']:.1f}s) · "
                           f"CLIP {r['embedding_dim']}차원 · OCR {r['ocr_chars']}자")
                with st.expander("OCR 결과"):
                    st.write(r["ocr_text"] or "(OCR 결과 없음 → 탐지 시 CLIP 단독 판단)")
                st.rerun()

    with right:
        st.subheader("② 변형 이미지 우회 테스트")
        docs = db.list_documents()
        if not docs:
            st.info("왼쪽에서 기밀 문서를 먼저 등록하세요.")
        else:
            options = {f"{d['document_id']} · {d['document_name']}": d for d in docs}
            sel = options[st.selectbox("원본 이미지 선택", list(options))]
            original = Image.open(config.CONFIDENTIAL_DIR / sel["file_name"])
            st.image(original, caption=f"원본: {sel['document_id']}", width="stretch")

            t_label = st.selectbox("변형 방식", list(image_transform.TRANSFORMS))
            if st.button("변형 이미지 생성"):
                kind = image_transform.TRANSFORMS[t_label]
                img = image_transform.apply(original, kind)
                img.save(config.TEST_DIR / f"{sel['document_id']}_{kind}.png")
                st.session_state.update(test_img=img, test_label=t_label, result=None, ollama_text=None)

            if st.session_state.get("test_img") is not None:
                st.image(st.session_state["test_img"], caption=f"변형: {st.session_state['test_label']}",
                         width="stretch")
                if st.button("탐지 테스트", type="primary"):
                    with st.spinner("CLIP 검색 + OCR + 유사도 계산 중..."):
                        st.session_state["result"] = detect(st.session_state["test_img"], user_id=st.session_state.get("user_id"))
                        st.session_state["result_src"] = "demo"
                        st.session_state["ollama_text"] = None

    if st.session_state.get("result") and st.session_state.get("result_src") == "demo":
        show_result(st.session_state["result"], st.session_state["test_img"], st.session_state["test_label"])

# ── 탭 2: 직원 업로드 ─────────────────────────────
with tab_upload:
    st.subheader("직원 이미지 업로드 (외부 전송 시도 시뮬레이션)")
    emp = st.file_uploader("업로드할 이미지", type=["png", "jpg", "jpeg", "bmp", "webp"], key="emp")
    if emp and st.button("업로드 검사", type="primary"):
        img = Image.open(emp).convert("RGB")
        with st.spinner("검사 중..."):
            st.session_state.update(result=detect(img, user_id=st.session_state.get("user_id")), result_src="upload",
                                    test_img=img, test_label=emp.name, ollama_text=None)
    if st.session_state.get("result") and st.session_state.get("result_src") == "upload":
        show_result(st.session_state["result"], st.session_state["test_img"], st.session_state["test_label"])

# ── 탭 3: 비교표 ─────────────────────────────────
with tab_compare:
    st.subheader("변형 유형별 실제 탐지 결과")
    docs = db.list_documents()
    if not docs:
        st.info("등록된 문서가 없습니다.")
    else:
        ids = [d["document_id"] for d in docs]
        target = st.selectbox("기준 문서", ids, key="cmp_doc")
        kinds = st.multiselect("테스트할 변형", list(image_transform.TRANSFORMS),
                               default=list(image_transform.TRANSFORMS))
        if st.button("전체 비교 실행", type="primary"):
            meta = next(d for d in docs if d["document_id"] == target)
            original = Image.open(config.CONFIDENTIAL_DIR / meta["file_name"])
            rows, bar = [], st.progress(0.0)
            for i, label in enumerate(kinds):
                r = detect(image_transform.apply(original, image_transform.TRANSFORMS[label]))
                rows.append({
                    "테스트": label,
                    "매칭 문서": r["matched_metadata"]["document_id"] if r["matched"] else "-",
                    "CLIP 유사도": round(r["clip_similarity"], 3),
                    "OCR 유사도": None if r["ocr_similarity"] is None else round(r["ocr_similarity"], 3),
                    "최종 유사도": round(r["final_similarity"], 3),
                    "판정": r["decision"],
                })
                bar.progress((i + 1) / len(kinds))
            st.session_state["compare_df"] = pd.DataFrame(rows)

        if st.session_state.get("compare_df") is not None:
            df = st.session_state["compare_df"]
            colors = {k: f"background-color:{v[0]};color:{v[1]};font-weight:700"
                      for k, v in DECISION_STYLE.items()}
            st.dataframe(df.style.map(lambda v: colors.get(v, ""), subset=["판정"])
                         .format({"CLIP 유사도": "{:.3f}", "OCR 유사도": "{:.3f}", "최종 유사도": "{:.3f}"},
                                 na_rep="없음"),
                         hide_index=True, width="stretch")
            st.caption("모든 값은 현재 모델에서 실제로 계산된 결과입니다. (임의 조작 없음)")
            st.download_button("CSV 다운로드", df.to_csv(index=False).encode("utf-8-sig"),
                               "securelens_compare.csv", "text/csv")

# ── 탭 4: 문서 파일 ───────────────────────────────
with tab_files:
    st.caption("이미지가 아닌 첨부파일은 파일 안의 텍스트를 직접 추출해 비교합니다. "
               f"(임베딩×{config.DOC_EMBED_WEIGHT} + 글자 n-gram 포함률×{1 - config.DOC_EMBED_WEIGHT:.1f})")
    left, right = st.columns(2, gap="large")

    with left:
        st.subheader("① 기밀 문서 파일 등록 (관리자)")
        with st.form("register_file_form"):
            f_id = st.text_input("문서 ID", value="CONF-002")
            f_name = st.text_input("문서명", value="3분기 내부업무보고서")
            f_level = st.selectbox("보안등급", config.SECURITY_LEVELS, key="f_level")
            f_up = st.file_uploader("기밀 문서 파일", type=config.DOC_UPLOAD_TYPES, key="f_reg")
            f_submit = st.form_submit_button("문서 파일 등록", type="primary")
        if f_submit:
            if not (f_id and f_name and f_up):
                st.error("문서 ID, 문서명, 파일을 모두 입력하세요.")
            else:
                try:
                    r = register_file(f_up.getvalue(), f_id.strip(), f_name.strip(), f_level, f_up.name)
                    st.success(f"✅ {r['document_id']} 등록 완료 ({r['file_type']}, 텍스트 {r['text_chars']}자)")
                except ValueError as e:
                    st.error(str(e))

        with st.expander("공개 양식(화이트리스트) 등록 — 표준 빈 양식·공개 자료"):
            st.caption("여기 등록한 글자는 '모든 문서에 공통인 글자'로 취급되어 기밀 판정 근거에서 빠집니다. "
                       "(빈 결재 양식 캡처가 기밀로 오탐되는 것을 방지)")
            p_name = st.text_input("양식 이름", value="표준 품의서 양식", key="p_name")
            p_up = st.file_uploader("공개 양식 파일 (문서 또는 이미지)",
                                    type=config.DOC_UPLOAD_TYPES + ["png", "jpg", "jpeg"], key="p_up")
            if p_up and st.button("공개 양식 등록", key="p_btn"):
                try:
                    r = register_public(p_up.getvalue(), p_up.name, p_name)
                    st.success(f"✅ {r['public_id']} 등록 완료 (텍스트 {r['text_chars']}자)")
                except ValueError as e:
                    st.error(str(e))
            pubs = db.list_public()
            if pubs:
                st.dataframe(pd.DataFrame(pubs), hide_index=True)

    with right:
        st.subheader("② 직원 파일 업로드 검사")
        q_up = st.file_uploader("검사할 파일", type=config.DOC_UPLOAD_TYPES, key="f_detect")
        if q_up and st.button("파일 검사", type="primary"):
            try:
                with st.spinner("텍스트 추출 → 임베딩 → ChromaDB 검색 중..."):
                    st.session_state["file_result"] = detect_file(q_up.getvalue(), q_up.name, user_id=st.session_state.get("user_id"))
            except ValueError as e:
                st.error(str(e))

    fr = st.session_state.get("file_result")
    if fr:
        st.divider()
        meta, d = fr["matched_metadata"], fr["doc_detail"]
        rows = [
            ("매칭 문서", f"{meta['document_id']} · {meta['document_name']}" if meta else "-", ""),
            ("Document Similarity", f"{fr['doc_similarity']:.3f}", fr["score_method"]),
            ("  └ 임베딩 (의미)", f"{d['embedding']:.3f}" if d else "-", "내용이 비슷한지"),
            ("  └ n-gram 포함률", f"{d['ngram']:.3f}" if d else "-", "원문 문장이 그대로 들어있는지"),
            ("의미 유사도 (e5)", f"{fr['semantic']['similarity']:.3f} · {fr['semantic']['document_id']}"
             if fr.get("semantic") else "-", f"≥ {config.SEMANTIC_WARNING_THRESHOLD} 이면 WARNING (의역·형식 변환)"),
            ("Security Level", meta["security_level"] if meta else "-", ""),
            ("Decision", fr["decision"], ""),
        ]
        st.table(pd.DataFrame(rows, columns=["항목", "값", "비고"]).set_index("항목"))
        decision_box(fr)
        st.caption(f"처리 시간 {fr['elapsed_sec']:.2f}s")
        if len(fr["candidates"]) > 1:
            with st.expander("다른 후보 문서와의 유사도"):
                st.dataframe(pd.DataFrame([{
                    "문서": c["document_id"], "임베딩": round(c["doc_detail"]["embedding"], 3),
                    "n-gram": round(c["doc_detail"]["ngram"], 3), "문서 유사도": round(c["doc_similarity"], 3),
                } for c in fr["candidates"]]), hide_index=True)
