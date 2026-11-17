"""
SecureLens - 이미지 변형 우회 기밀유출 탐지 PoC (Streamlit)
실행 (프로젝트 루트에서):  python -m streamlit run frontend/app.py

로그인 (8주차): 사번 + 비밀번호 (시연용 목록 dataset_hanbit/policy/demo_accounts.csv)
 - config.ADMIN_DEPARTMENTS(정보보호팀) 소속 → 관리자 화면 (대시보드 · 기밀자료 · 정책 · 우회 테스트 · 감사 로그)
 - 그 외 직원 → 업로드 검사 화면만 (관리자 페이지는 메뉴에도 없고 실행되지도 않음)
"""
import base64
import datetime as dt
import io
import random
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd
import streamlit as st
from PIL import Image

import config
from ai import clip_model, text_embedding
from backend import audit_log, auth, image_transform, ollama_client, policy_settings, risk_engine, upload_router
from backend.pipeline import detect, detect_file, register_document, register_file, register_public
from database import chroma_manager as db
from frontend import ui
from frontend.ui import esc

st.set_page_config(page_title="SecureLens", page_icon="🔒", layout="wide")
ui.inject_css()

IMAGE_TYPES = ["png", "jpg", "jpeg", "bmp", "webp"]
DECISION_CELL = {"BLOCK": "background-color:#fdecec;color:#dc2626;font-weight:700",
                 "WARNING": "background-color:#fff4e0;color:#d97706;font-weight:700",
                 "ALLOW": "background-color:#e7f6ec;color:#16a34a;font-weight:700"}
LEVEL_CELL = {"1급 기밀": "color:#dc2626;font-weight:700", "2급 기밀": "color:#d97706;font-weight:700",
              "3급 기밀": "color:#2563eb;font-weight:700"}


@st.cache_resource(show_spinner=False)  # 로그인 직후 boot() 접속 화면에서 모델을 미리 불러옴
def warm_up():
    clip_model.load_model()
    text_embedding.load_model()
    if config.USE_SEMANTIC:
        text_embedding.load_semantic_model()
    return True


def user_label(u: dict | None) -> str:
    return f"{u['성명']} · {u['department']} · {u['role']}" if u else "미식별 사용자 (비허가 취급)"


def card(key: str):
    return st.container(border=True, key=f"card_{key}")


def fmt(v):
    return "OCR 결과 없음" if v is None else f"{v:.3f}"


def f3(v):
    return "없음" if v is None else f"{v:.3f}"


# ════════════════════════════════════════════════
# 정책 기준 (판정 카드 · 미터 · 안내창 공통)
# ════════════════════════════════════════════════
def risk_scale(formula: str | None = None):
    """(경고 기준, 차단 기준, 미터 최대값) — 현재 저장된 정책 기준."""
    cfg = risk_engine.risk_config()
    if (formula or cfg.formula) == "stage":
        return cfg.stage_warn, cfg.stage_block, cfg.stage_block + cfg.stage_step
    return cfg.th_warn, cfg.th_block, 100.0


def similarity_rules() -> str:
    return (f"이미지 BLOCK ≥ {config.IMAGE_BLOCK_THRESHOLD} / WARNING ≥ {config.WARNING_THRESHOLD} "
            f"(CLIP 단독: BLOCK ≥ {config.CLIP_ONLY_BLOCK_THRESHOLD} / WARNING ≥ {config.CLIP_ONLY_WARNING_THRESHOLD})"
            f" · 문서 BLOCK ≥ {config.BLOCK_THRESHOLD} / WARNING ≥ {config.DOC_WARNING_THRESHOLD}")


@st.dialog("판단 정책 안내", width="large")
def policy_dialog(admin: bool):
    warn, block, _ = risk_scale()
    cfg = risk_engine.risk_config()
    if not admin:
        ui.caption("현재 적용된 보안 정책 기준은 다음과 같습니다.")
        ui.table(["리스크 점수", "판정"], [
            [ui.pill(f"{block:g} 이상", "bad"), "차단"],
            [ui.pill(f"{warn:g} ~ {block:g} 미만", "warn"), "경고 (관리자 승인 요청)"],
            [ui.pill(f"{warn:g} 미만", "ok"), "허용"]])
        ui.md('<div class="sl-guide"><ul>'
              "<li><b>보안 등급</b>: 1급 기밀(극비) &gt; 2급 기밀(기밀) &gt; 3급 기밀(대외비). 높을수록 점수가 커집니다.</li>"
              "<li><b>권한</b>: 내 부서·역할이 그 자료의 허가 대상이 아니면 점수가 올라갑니다.</li>"
              "<li><b>우회 흔적</b>: 회전·크롭·워터마크 등으로 변형한 흔적이 있으면 점수가 올라갑니다.</li>"
              f"<li><b>유사도 기준</b>: {esc(similarity_rules())}</li></ul></div>")
    else:
        ui.md(f"""
<div class="sl-guide"><h4><span class="sl-step">1</span>계산 방식</h4><ul>
<li><b>정책표 단계 점수</b>: R = G 등급 단계 + A 권한 불일치 수 + 2·(E 우회 흔적 − U 불확실 매칭)</li>
<li><b>가중합 (v0.2)</b>: R = 100·M·S·(w_L·L + w_P·P + w_T·T)</li>
<li>지금 적용 중: <b>{esc(policy_settings.FORMULAS[cfg.formula])}</b></li></ul></div>
<div class="sl-guide"><h4><span class="sl-step">2</span>임계치 및 차단 단계</h4><ul>
<li><b>위험 / 차단</b> (R ≥ {block:g}): 외부 전송을 막고 보안팀 감사 로그에 남깁니다.</li>
<li><b>주의 / 승인</b> (R ≥ {warn:g}): 관리자 승인이 필요하다고 안내합니다.</li>
<li><b>안전 / 허용</b>: 그대로 업로드합니다.</li></ul></div>
<div class="sl-guide"><h4><span class="sl-step">3</span>보정 모듈 · 강제 규칙</h4><ul>
<li><b>우회 흔적</b>: 변형본으로 매칭되면 한 단계 올립니다.</li>
<li><b>불확실 매칭</b>: 유사도가 τ 구간 아래쪽(x &lt; 기준)이면 한 단계 내립니다.</li>
<li><b>폐기 자산 · 다중 자산</b>: 상황에 맞게 켜고 끕니다.</li>
<li><b>허가 사용자 상한 · 극비 강제 차단</b>: 가중합(v0.2) 방식의 강제 규칙입니다.</li></ul></div>
<div class="sl-guide"><h4><span class="sl-step">4</span>공개 양식 (화이트리스트)</h4><ul>
<li>등록한 공개 양식의 글자는 '모든 문서에 공통인 글자'로 취급되어 판정 근거에서 빠집니다.</li></ul></div>
<div class="sl-guide"><h4><span class="sl-step">5</span>유사도 기준</h4><ul><li>{esc(similarity_rules())}</li></ul></div>""")
    if st.button("확인", type="primary"):
        st.rerun()


# ════════════════════════════════════════════════
# 검사 결과 화면 (직원·관리자 업로드 · 관리자 우회 테스트 공통)
# ════════════════════════════════════════════════
def result_header(result: dict, title_sub: str, file_label: str, uploader: str, admin: bool, key: str,
                  thumb: Image.Image | None = None):
    risk = result.get("risk") or {}
    _, block, _ = risk_scale(risk.get("formula"))
    kind = ui.DECISION[result["decision"]][0]
    with card(f"{key}_head"):
        h1, h2 = st.columns([8, 1])
        with h1:
            ui.section("검사 결과", sub=title_sub)
        if not admin and h2.button("?", key=f"{key}_help", help="판단 정책 안내"):
            policy_dialog(False)
        c1, c2 = st.columns([1.7, 1], vertical_alignment="center")
        with c1:
            if thumb is not None:
                a, b = st.columns([1, 2], vertical_alignment="center")
                a.image(thumb, width="stretch")
                box = b
            else:
                box = st
            box.markdown(f'<div class="sl-file"><b>{esc(file_label)}</b>'
                         f'<span>처리 시간 {result["elapsed_sec"]:.2f}s</span>'
                         f'<span>업로드 사용자 · {esc(uploader)}</span></div>', unsafe_allow_html=True)
        with c2:
            ui.verdict(result["decision"], risk.get("risk"), block if risk else None)
        ui.msg(result["message"], kind)


def risk_detail(result: dict):
    """리스크 점수 분해: 미터 + 공식 줄 + 근거 캡션 (정책표 단계 점수 = G·A·E·U, 가중합 v0.2 = 등급·권한·우회)."""
    risk = result.get("risk")
    if not risk:
        return
    warn, block, top_v = risk_scale(risk.get("formula"))
    ui.meter(risk["risk"], warn, block, top_v)
    top = risk["top"]
    if not top:
        ui.formula(f"R = {risk['risk']:g}")
        ui.caption("기밀 자산과의 매칭 근거 없음 → R = 0")
        return
    bd = top["breakdown"]
    if risk.get("formula") == "stage":
        terms = " ".join(f"{'+' if v >= 0 else '−'} {k} {abs(v)}" for k, v in bd.items() if v or k in ("등급", "권한"))
        ui.formula(f"R = {terms.lstrip('+ ')} = {risk['risk']:g}")
        ui.caption(f"G 등급 단계 {top['G']} ({['일반', '대외비', '기밀', '극비'][top['G']]}) · "
                   f"A 권한 불일치 수 {top['A']} [{top['P_reason']}] · "
                   f"E 우회 흔적 {top['E']} [{top['variant']}] · U 불확실 매칭 {top['U']} (τ 구간 위치 x = {top['M']})"
                   + (f" · 관문 규칙: {top['override']}" if top.get("override") else ""))
    else:
        ui.formula(f"R = 등급 {bd['등급']} + 권한 {bd['권한']} + 우회 {bd['우회']} = {risk['risk']:g}")
        ui.caption(f"M(매칭 확신도) {top['M']} · L(등급) {top['L']} · P(권한) {top['P']} [{top['P_reason']}] · "
                   f"T(우회) {top['T']} [{top['variant']}] · S(상태) {top['S']}"
                   + (f" · 강제 규칙: {top['override']}" if top.get("override") else ""))


def summary_stats(result: dict, sim_label: str, sim_sub: str):
    risk = result.get("risk") or {}
    kind, _, _, short = ui.DECISION[result["decision"]]
    _, block, _ = risk_scale(risk.get("formula"))
    ui.stats([
        (sim_label, f"{result['final_similarity']:.3f}", sim_sub, kind),
        ("리스크 점수", f"{risk['risk']:g} / 차단 {block:g}" if risk else "-",
         f"유사도만으로는 {result.get('similarity_decision', result['decision'])}", kind),
        ("판단 결과", short, f"Risk Level {result['risk_level']} · {result['decision']}", kind),
    ])


def show_image_result(result: dict, img: Image.Image, label: str, uploader: str, admin: bool, key: str,
                      sub: str | None = None):
    meta = result["matched_metadata"]
    sub = sub or ("변형 이미지와 회사의 기밀자료를 비교한 결과입니다." if admin
                  else "업로드한 이미지와 회사의 기밀자료를 비교한 결과입니다.")
    result_header(result, sub, label, uploader, admin, key, img)

    cands = result["candidates"]
    if cands:
        with card(f"{key}_cands"):
            ui.section("유사도 상위 기밀자료")
            ui.table(["순위", "문서", "보안 등급", "CLIP", "OCR", "최종 유사도", "", "판정"], [
                [str(i + 1), f'<b class="m">{esc(c["document_id"])}</b> {esc(c["metadata"].get("document_name"))}',
                 ui.level_pill(c["metadata"].get("security_level")), f3(c["clip_similarity"]), f3(c["ocr_similarity"]),
                 f3(c["final_similarity"]),
                 ui.bar(c["final_similarity"], config.WARNING_THRESHOLD, config.IMAGE_BLOCK_THRESHOLD),
                 ui.decision_pill(c["decision"])]
                for i, c in enumerate(cands[:5])], num_cols=(3, 4, 5))

    with card(f"{key}_detail"):
        ui.section("상세 분석")
        summary_stats(result, "유사도 (최고값)", result["score_method"])
        risk_detail(result)

        detail = result["ocr_detail"]
        angle = result["clip_best_angle"]
        clip_note = ({"mirror": "좌우 반전 보정", "rect": "원근 보정 (모니터 촬영)",
                      "embed": "캡처 안 이미지 영역 (메신저 캡처)",
                      "seal": "문서 속 인감 대조 (붉은 인감 영역)"}.get(angle, f"회전 보정 {angle}°")
                     if config.CLIP_ROTATION_TTA else "TTA 꺼짐")
        ui.table(["항목", "값", "비고"], [
            ["CLIP Image Similarity", f'<span class="m">{result["clip_similarity"]:.3f}</span>', esc(clip_note)],
            ["OCR Similarity", f'<span class="m">{fmt(result["ocr_similarity"])}</span>',
             esc(f"임베딩 {detail['embedding']:.3f} / n-gram {detail['ngram']:.3f}" if detail else "-")],
            ["Final Similarity", f'<span class="m">{result["final_similarity"]:.3f}</span>', esc(result["score_method"])],
            ["Security Level", ui.level_pill(meta["security_level"]) if meta else "-", ""],
            ["Risk Level", f'<span class="m">{result["risk_level"]}</span>', ""],
            ["Decision", ui.decision_pill(result["decision"]), ""],
        ], wrap_cols=(2,))
        ui.caption(("같은 파일 앞 결과 재사용 (리스크만 재계산) · " if result.get("cached") else "")
                   + f"처리 시간 {result['elapsed_sec']:.1f}s · 정책: BLOCK ≥ {config.IMAGE_BLOCK_THRESHOLD} / "
                   f"WARNING ≥ {config.WARNING_THRESHOLD} (CLIP 단독: BLOCK ≥ {config.CLIP_ONLY_BLOCK_THRESHOLD} / "
                   f"WARNING ≥ {config.CLIP_ONLY_WARNING_THRESHOLD})")

        c1, c2 = st.columns(2)
        with c1:
            st.markdown("**매칭된 원본 기밀 문서**")
            path = config.CONFIDENTIAL_DIR / meta["file_name"] if meta else None
            if path and path.exists():
                st.image(str(path), caption=f"{meta['document_id']} · {meta['document_name']}", width="stretch")
            else:
                ui.msg("매칭된 기밀 문서 없음", "info")
        with c2:
            st.markdown("**업로드 이미지**")
            st.image(img, caption=label, width="stretch")

        with st.expander("OCR 추출 텍스트 비교"):
            a, b = st.columns(2)
            a.markdown("**원본 (등록 시 OCR)**")
            a.text_area("orig", meta["ocr_text"] if meta else "", height=180, label_visibility="collapsed",
                        key=f"{key}_ocr_a")
            b.markdown("**업로드 이미지 OCR** (" + ("원근 보정본" if result.get("query_rectified")
                                                   else f"보정 {result['query_ocr_angle']}°") + ")")
            b.text_area("query", result["query_ocr_text"] or "(OCR 결과 없음)", height=180,
                        label_visibility="collapsed", key=f"{key}_ocr_b")

        if admin:
            with st.container(border=True):
                l, r = st.columns([3, 2], vertical_alignment="center")
                l.markdown("**LLM 관리자 보고서**")
                if r.button("Ollama(LLM)로 관리자 보고서 생성", key=f"{key}_ollama", width="stretch"):
                    with st.spinner(f"Ollama {config.OLLAMA_MODEL} 호출 중..."):
                        st.session_state[f"{key}_ollama_text"] = ollama_client.explain_detection(result)
                if st.session_state.get(f"{key}_ollama_text"):
                    ui.msg(st.session_state[f"{key}_ollama_text"], "info")
                ui.caption("※ 판정은 CLIP·OCR 수치로 결정되며, Ollama는 설명문만 생성합니다.")


def show_file_result(fr: dict, file_label: str, uploader: str, admin: bool, key: str):
    meta, d = fr["matched_metadata"], fr["doc_detail"]
    result_header(fr, "업로드한 파일과 회사의 기밀 문서를 비교한 결과입니다.", file_label, uploader, admin, key)

    with card(f"{key}_detail"):
        ui.section("상세 분석")
        summary_stats(fr, "문서 유사도", f"매칭: {meta['document_id']} · {meta['document_name']}" if meta else "매칭 문서 없음")
        risk_detail(fr)
        sem = fr.get("semantic")
        ident = fr.get("identifier")
        rows = [
            ["매칭 문서", esc(f"{meta['document_id']} · {meta['document_name']}" if meta else "-"), ""],
            ["Document Similarity", f'<span class="m">{fr["doc_similarity"]:.3f}</span>', esc(fr["score_method"])],
            ["└ 임베딩 (의미)", f'<span class="m">{d["embedding"]:.3f}</span>' if d else "-", "내용이 비슷한지"],
            ["└ n-gram 포함률", f'<span class="m">{d["ngram"]:.3f}</span>' if d else "-", "원문 문장이 그대로 들어있는지"],
            ["의미 유사도 (e5)", f'<span class="m">{sem["similarity"]:.3f} · {esc(sem["document_id"])}</span>' if sem else "-",
             esc(f"≥ {config.SEMANTIC_WARNING_THRESHOLD} 이면 WARNING (의역·형식 변환)")],
        ]
        if ident:
            rows.append(["고유 식별값 일치", esc(f"{len(ident['matched'])}개 · {ident['document_id']}"),
                         "개인정보·거래처 1건 발췌 의심"])
        tc = fr.get("table_cells")
        if tc:
            rows.append(["표 칸 일치", esc(f"{tc['matched']}/{tc['cells']}칸 · {tc['document_id']}"),
                         "표 일부 열·행 발췌 의심"])
        rows += [["Security Level", ui.level_pill(meta["security_level"]) if meta else "-", ""],
                 ["Decision", ui.decision_pill(fr["decision"]), ""]]
        ui.table(["항목", "값", "비고"], rows, wrap_cols=(2,))
        ui.caption(("같은 파일 앞 결과 재사용 (리스크만 재계산) · " if fr.get("cached") else "")
                   + f"처리 시간 {fr['elapsed_sec']:.2f}s · 계산: 임베딩×{config.DOC_EMBED_WEIGHT} + "
                   f"n-gram×{1 - config.DOC_EMBED_WEIGHT:.1f} · 정책: BLOCK ≥ {config.BLOCK_THRESHOLD} / "
                   f"WARNING ≥ {config.DOC_WARNING_THRESHOLD}")
        if len(fr["candidates"]) > 1:
            with st.expander("다른 후보 문서와의 유사도"):
                ui.table(["문서", "보안 등급", "임베딩", "n-gram", "문서 유사도", ""], [
                    [f'<b class="m">{esc(c["document_id"])}</b> {esc(c["metadata"].get("document_name"))}',
                     ui.level_pill(c["metadata"].get("security_level")),
                     f3(c["doc_detail"]["embedding"]), f3(c["doc_detail"]["ngram"]), f3(c["doc_similarity"]),
                     ui.bar(c["doc_similarity"], config.DOC_WARNING_THRESHOLD, config.BLOCK_THRESHOLD)]
                    for c in fr["candidates"]], num_cols=(2, 3, 4))


# ════════════════════════════════════════════════
# 로그인
# ════════════════════════════════════════════════
BOOT_STEP_MIN = 0.5  # 모델이 이미 메모리에 있어도 단계마다 이만큼은 보여 줌 (화면 깜빡임 방지)


def boot(user: dict):
    """로그인 직후 접속 중 화면. 모델 로딩을 실제로 한 단계씩 진행하며 체크리스트를 갱신한다."""
    steps = [("계정 확인", lambda: None), ("이미지 모델 (CLIP) 불러오기", clip_model.load_model),
             ("텍스트 임베딩 모델 불러오기", text_embedding.load_model)]
    if config.USE_SEMANTIC:
        steps.append(("의미 검색 모델 (e5) 불러오기", text_embedding.load_semantic_model))
    labels = [s[0] for s in steps]
    dest = "관리자 화면" if auth.is_admin(user) else "업로드 검사 화면"
    sub = f"{user['department']} · {dest}으로 이동합니다"
    tip = random.randrange(len(ui.BOOT_TIPS))
    box = st.empty()
    times = []
    for _, load in steps:
        box.html(ui.boot_screen(f"{user['성명']}님, 접속하는 중입니다", sub, labels, times, tip))
        t0 = time.perf_counter()
        load()
        times.append(time.perf_counter() - t0)
        time.sleep(max(0.0, BOOT_STEP_MIN - times[-1]))
    box.html(ui.boot_screen("준비 완료", sub, labels, times, tip))
    time.sleep(0.6)


def page_login():
    st.write("")
    left, right = st.columns([1, 1], gap="large", vertical_alignment="center")
    with left:
        admins = ", ".join(config.ADMIN_DEPARTMENTS)
        ui.md(f"""<div class="sl-login-art"><div class="brand">{ui.LOGO_SVG.format(s=30)}SecureLens</div>
<p>사내 기밀자료 외부 반출 검사 시스템</p>
<ul><li><b>{esc(admins)}</b> 계정 → 관리자 화면 (자료 등록 · 정책 · 우회 테스트 · 감사 로그)</li>
<li><b>그 외 직원</b> 계정 → 업로드 검사 화면</li></ul>
<p style="font-size:12.5px;font-weight:400;color:#8794ad">CLIP 이미지 임베딩 + OCR 텍스트 유사도 → ChromaDB 검색 → 리스크 정책 판정 (테스트용 가상 문서만 사용)</p></div>""")
    with right:
        with card("login"):
            ui.page_header("로그인", "사번과 비밀번호를 입력하세요.")
            with st.form("login_form"):
                uid = st.text_input("사번", placeholder="예: HB2016001")
                pw = st.text_input("비밀번호", type="password")
                ok = st.form_submit_button("로그인", type="primary", width="stretch")
            if ok:
                user = auth.authenticate(uid, pw)
                if user:
                    boot(user)
                    st.session_state["auth_user"] = user["user_id"]
                    st.rerun()
                else:
                    ui.msg("사번 또는 비밀번호가 맞지 않습니다. 다시 확인하세요.", "bad")
            ui.caption("시연용 계정 목록: dataset_hanbit/policy/demo_accounts.csv")


# ════════════════════════════════════════════════
# 관리자 화면
# ════════════════════════════════════════════════
def page_dashboard():
    ui.page_header("대시보드", "판정 현황과 탐지 엔진 상태를 한눈에 확인합니다.", "홈 › 대시보드")
    logs = audit_log.read()
    ui.stats([("전체 판정", len(logs), "감사 로그 누적", ""),
              ("차단", sum(r["decision"] == "BLOCK" for r in logs), "BLOCK", "bad"),
              ("경고 (승인 대기)", sum(r["decision"] == "WARNING" for r in logs), "WARNING", "warn"),
              ("안전", sum(r["decision"] == "ALLOW" for r in logs), "ALLOW", "ok")])
    c1, c2 = st.columns(2, gap="medium")
    with c1, card("dash_recent"):
        ui.section("최근 판정")
        if logs:
            ui.table(["시각", "사용자", "채널", "파일", "판정", "R"], [
                [f'<span class="m">{esc(r["time"].replace("T", " ")[5:16])}</span>',
                 esc(risk_engine.users().get(r["user_id"], {}).get("성명", r["user_id"])), esc(r.get("channel")),
                 esc(r.get("file_name")), ui.decision_pill(r["decision"]),
                 "-" if r.get("R") is None else f"{r['R']:.1f}"] for r in logs[:6]], num_cols=(5,))
        else:
            ui.caption("기록된 판정이 없습니다.")
        st.page_link(PAGES["audit"], label="감사 로그 전체 보기 →")
    with c2, card("dash_status"):
        ui.section("시스템 상태")
        ok, ollama_msg = ollama_client.is_available()
        dot = "#16a34a" if ok else "#d97706"
        ui.status([
            ("CLIP", esc(f"{config.CLIP_MODEL_NAME} ({config.CLIP_PRETRAINED}) · Python")),
            ("OCR", esc(f"Tesseract {config.OCR_LANG} · Python")),
            ("Text Emb.", esc(config.TEXT_EMBEDDING_MODEL.split("/")[-1])),
            ("Ollama", f'<span style="color:{dot}">●</span> {esc(ollama_msg)}'),
            ("가중치", esc(f"CLIP {config.CLIP_WEIGHT} / OCR {config.OCR_WEIGHT}")),
            ("정책 (이미지)", esc(f"BLOCK ≥ {config.IMAGE_BLOCK_THRESHOLD}, WARNING ≥ {config.WARNING_THRESHOLD}")
             + "<br>" + esc(f"CLIP 단독 BLOCK ≥ {config.CLIP_ONLY_BLOCK_THRESHOLD}, WARNING ≥ {config.CLIP_ONLY_WARNING_THRESHOLD}")),
            ("정책 (문서)", esc(f"BLOCK ≥ {config.BLOCK_THRESHOLD}, WARNING ≥ {config.DOC_WARNING_THRESHOLD}")),
            ("리스크 공식", esc(policy_settings.FORMULAS[risk_engine.risk_config().formula])),
        ])


def level_radio(key: str):
    return st.radio("보안 등급", config.SECURITY_LEVELS, key=key,
                    format_func=lambda l: f"{l} ({ui.LEVELS[l][0]}) — {ui.LEVELS[l][2]}")


# 문서 ID 규칙: 영문·숫자 + 하이픈. '#' 은 변형본 구분자(AP-01#rotate)라 금지, 같은 유형 안 중복은 upsert 덮어쓰기라 금지
DOC_ID_RE = re.compile(r"[A-Z0-9]+(?:-[A-Z0-9]+)*")
DOC_ID_MAX = 30


def next_doc_id(prefix: str = "CONF") -> str:
    nums = [int(m.group(1)) for d in db.list_documents() + db.list_text_documents()
            if (m := re.fullmatch(rf"{prefix}-(\d+)", d["document_id"]))]
    return f"{prefix}-{max(nums, default=0) + 1:03d}"


def check_doc_id(doc_id: str, kind: str) -> str | None:
    """등록 전 문서 ID 검사 (kind: image | file). 문제가 있으면 안내 문구, 없으면 None."""
    if "#" in doc_id:
        return "'#'은 변형본 구분용 내부 기호라 문서 ID에 쓸 수 없습니다."
    if not DOC_ID_RE.fullmatch(doc_id) or len(doc_id) > DOC_ID_MAX:
        return f"문서 ID는 영문 대문자·숫자와 하이픈(-)만, {DOC_ID_MAX}자 이내로 쓸 수 있습니다. 예: {next_doc_id()}"
    same = db.get_document(doc_id) if kind == "image" else db.get_text_document(doc_id)
    if same:
        label = "이미지" if kind == "image" else "문서 파일"
        return (f"{doc_id} 는 이미 {label}로 등록된 ID입니다 ({same['metadata'].get('document_name')}). "
                f"그대로 등록하면 기존 기밀자료가 덮어써지므로 다른 ID(추천: {next_doc_id()})를 쓰거나 "
                "기밀자료 관리에서 기존 문서를 먼저 삭제하세요.")
    return None


def id_rules_help():
    with st.popover("?", help="문서 ID · 문서명 작성 규칙"):
        ui.md(f"""
<div class="sl-guide"><h4><span class="sl-step">1</span>문서 ID</h4><ul>
<li><b>형식</b>: 영문 대문자 접두어 + 하이픈 + 번호 (예: CONF-003). 소문자는 대문자로 바뀝니다.</li>
<li><b>사용 가능 문자</b>: 영문 · 숫자 · 하이픈(-), {DOC_ID_MAX}자 이내. '#'은 쓸 수 없습니다.</li>
<li><b>중복 금지</b>: 같은 유형(이미지 / 문서 파일)에 이미 있는 ID는 등록되지 않습니다. 기존 자료가 덮어써지는 것을 막기 위해서입니다.</li>
<li><b>같은 자산의 다른 형태</b>: 이미지로 등록한 자산을 문서 파일로도 등록할 때는 같은 ID를 씁니다.</li>
<li><b>표시 위치</b>: 검사 결과와 감사 로그에 그대로 남습니다.</li></ul></div>
<div class="sl-guide"><h4><span class="sl-step">2</span>문서명</h4><ul>
<li><b>내용</b>: 문서 종류를 알 수 있는 짧은 이름 (예: 3분기 내부업무보고서)</li>
<li><b>주의</b>: 직원 검사 결과 화면에도 보이므로 기밀 수치·고객명은 넣지 않습니다.</li>
<li><b>파일명과 별개</b>: 업로드한 파일 이름과 달라도 됩니다.</li></ul></div>""")
        ui.msg(f"다음 추천 ID: {next_doc_id()}", "info")


def page_register():
    ui.page_header("기밀자료 등록", "회사 기밀 이미지나 문서 파일을 등록하고 보안 등급을 지정합니다.",
                   "홈 › 기밀자료 관리 › 기밀자료 등록")
    tab_img, tab_file = st.tabs(["이미지 (CLIP + OCR)", "문서 파일 (Word · Excel · PDF · 코드)"])

    with tab_img:
        with st.form("register_form", border=False):
            left, right = st.columns(2, gap="medium")
            with left, card("reg_img_up"):
                ui.section("파일 업로드", 1)
                up = st.file_uploader("기밀 문서 이미지", type=IMAGE_TYPES)
            with right, card("reg_img_info"):
                h1, h2 = st.columns([8, 1], vertical_alignment="center")
                with h1:
                    ui.section("보안 등급 · 기본 정보", 2)
                with h2:
                    id_rules_help()
                level = level_radio("lvl_img")
                a, b = st.columns(2)
                doc_id = a.text_input("문서 ID", value=next_doc_id()).strip().upper()
                doc_name = b.text_input("문서명", value="설계도면_A")
                submitted = st.form_submit_button("등록하기", type="primary")
        if submitted:
            id_err = check_doc_id(doc_id, "image") if doc_id else None
            if not (doc_id and doc_name.strip() and up):
                ui.msg("문서 ID, 문서명, 이미지를 모두 입력하세요.", "bad")
            elif id_err:
                ui.msg(id_err, "bad")
            else:
                with ui.traffic_light("CLIP 임베딩 → OCR → 텍스트 임베딩 → ChromaDB 저장 중..."):
                    st.session_state["reg_img_done"] = register_document(
                        Image.open(up), doc_id, doc_name.strip(), level, up.name)
        r = st.session_state.get("reg_img_done")
        if r:
            ui.msg(f"✅ {r['document_id']} 등록 완료 ({r['elapsed_sec']:.1f}s) · "
                   f"CLIP {r['embedding_dim']}차원 · OCR {r['ocr_chars']}자", "ok")
            with st.expander("OCR 결과"):
                st.write(r["ocr_text"] or "(OCR 결과 없음 → 탐지 시 CLIP 단독 판단)")

    with tab_file:
        ui.caption("이미지가 아닌 첨부파일은 파일 안의 텍스트를 직접 추출해 비교합니다. "
                   f"(임베딩×{config.DOC_EMBED_WEIGHT} + 글자 n-gram 포함률×{1 - config.DOC_EMBED_WEIGHT:.1f})")
        with st.form("register_file_form", border=False):
            left, right = st.columns(2, gap="medium")
            with left, card("reg_file_up"):
                ui.section("파일 업로드", 1)
                f_up = st.file_uploader("기밀 문서 파일", type=config.DOC_UPLOAD_TYPES, key="f_reg")
            with right, card("reg_file_info"):
                h1, h2 = st.columns([8, 1], vertical_alignment="center")
                with h1:
                    ui.section("보안 등급 · 기본 정보", 2)
                with h2:
                    id_rules_help()
                f_level = level_radio("lvl_file")
                a, b = st.columns(2)
                f_id = a.text_input("문서 ID", value=next_doc_id()).strip().upper()
                f_name = b.text_input("문서명", value="3분기 내부업무보고서")
                f_submit = st.form_submit_button("등록하기", type="primary")
        if f_submit:
            id_err = check_doc_id(f_id, "file") if f_id else None
            if not (f_id and f_name.strip() and f_up):
                ui.msg("문서 ID, 문서명, 파일을 모두 입력하세요.", "bad")
            elif id_err:
                ui.msg(id_err, "bad")
            else:
                try:
                    with ui.traffic_light("텍스트 추출 → 임베딩 → ChromaDB 저장 중..."):
                        r = register_file(f_up.getvalue(), f_id, f_name.strip(), f_level, f_up.name)
                    ui.msg(f"✅ {r['document_id']} 등록 완료 ({r['file_type']}, 텍스트 {r['text_chars']}자)", "ok")
                except ValueError as e:
                    ui.msg(str(e), "bad")


@st.cache_data(show_spinner=False, max_entries=500)
def thumb_uri(path: str, mtime: float) -> str | None:
    try:
        img = Image.open(path).convert("RGB")
    except OSError:
        return None
    img.thumbnail((120, 90))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def page_assets():
    head, btn = st.columns([5, 1], vertical_alignment="bottom")
    with head:
        ui.page_header("기밀자료 관리", "등록된 기밀 이미지와 문서 파일을 확인하고 삭제할 수 있습니다.", "홈 › 기밀자료 관리")
    btn.page_link(PAGES["register"], label="＋ 기밀자료 등록")

    rows = []
    for d in db.list_documents():
        p = config.CONFIDENTIAL_DIR / d["file_name"]
        rows.append({"미리보기": thumb_uri(str(p), p.stat().st_mtime) if p.exists() else None,
                     "문서 ID": d["document_id"], "문서명": d["document_name"], "파일": d["file_name"],
                     "유형": "이미지", "보안 등급": d["security_level"]})
    for d in db.list_text_documents():
        rows.append({"미리보기": None, "문서 ID": d["document_id"], "문서명": d["document_name"],
                     "파일": d["file_name"], "유형": f"문서 파일 · {d.get('file_type', '')}".rstrip(" ·"),
                     "보안 등급": d["security_level"]})

    with card("assets"):
        f1, f2, f3_ = st.columns([3, 1, 1])
        q = f1.text_input("검색", placeholder="문서 ID, 문서명, 파일명 검색", label_visibility="collapsed")
        t = f2.selectbox("유형", ["전체 유형", "이미지", "문서 파일"], label_visibility="collapsed")
        lv = f3_.selectbox("등급", ["전체 등급"] + config.SECURITY_LEVELS, label_visibility="collapsed")
        view = [r for r in rows
                if (not q or q.lower() in f"{r['문서 ID']} {r['문서명']} {r['파일']}".lower())
                and (t == "전체 유형" or r["유형"].startswith(t))
                and (lv == "전체 등급" or r["보안 등급"] == lv)]
        if not rows:
            ui.empty("아직 등록된 문서가 없습니다.", "기밀자료 등록 화면에서 이미지나 문서 파일을 등록하세요.")
            return
        ui.caption(f"전체 {len(rows)}건 중 {len(view)}건 · 삭제할 행을 선택하세요.")
        df = pd.DataFrame(view, columns=["미리보기", "문서 ID", "문서명", "파일", "유형", "보안 등급"])
        sel = st.dataframe(df.style.map(lambda v: LEVEL_CELL.get(v, ""), subset=["보안 등급"]),
                           hide_index=True, width="stretch", on_select="rerun", selection_mode="multi-row",
                           row_height=56, key="assets_table",
                           column_config={"미리보기": st.column_config.ImageColumn("미리보기", width="small")})
        picked = [view[i]["문서 ID"] for i in sel.selection.rows if i < len(view)]
        if picked:
            c1, c2 = st.columns([3, 1], vertical_alignment="center")
            confirm = c1.checkbox(f"선택한 {len(picked)}건({', '.join(picked)})을 삭제합니다. 되돌릴 수 없습니다.",
                                  key="assets_confirm")
            if c2.button("선택 문서 삭제", type="primary", disabled=not confirm, width="stretch"):
                for i in picked:
                    db.delete_document(i)
                st.session_state.pop("assets_confirm", None)
                st.rerun()


def page_public():
    ui.page_header("공개 양식 (화이트리스트)", "표준 빈 양식·공개 자료를 등록하면 그 글자는 기밀 판정 근거에서 빠집니다.",
                   "홈 › 기밀자료 관리 › 공개 양식")
    left, right = st.columns(2, gap="medium")
    with left, card("pub_reg"):
        ui.section("공개 양식 등록")
        ui.msg("여기 등록한 글자는 '모든 문서에 공통인 글자'로 취급되어 기밀 판정 근거에서 빠집니다. "
               "(빈 결재 양식 캡처가 기밀로 오탐되는 것을 방지)", "info")
        p_name = st.text_input("양식 이름", value="표준 품의서 양식", key="p_name")
        p_up = st.file_uploader("공개 양식 파일 (문서 또는 이미지)",
                                type=config.DOC_UPLOAD_TYPES + ["png", "jpg", "jpeg"], key="p_up")
        if st.button("공개 양식 등록", key="p_btn", type="primary", disabled=p_up is None):
            try:
                r = register_public(p_up.getvalue(), p_up.name, p_name)
                ui.msg(f"✅ {r['public_id']} 등록 완료 (텍스트 {r['text_chars']}자)", "ok")
            except ValueError as e:
                ui.msg(str(e), "bad")
    with right, card("pub_list"):
        ui.section("등록된 공개 양식")
        pubs = db.list_public()
        if pubs:
            st.dataframe(pd.DataFrame(pubs), hide_index=True, width="stretch")
            c1, c2 = st.columns([2, 1], vertical_alignment="bottom")
            del_pub = c1.selectbox("삭제할 공개 양식", ["-"] + [p["public_id"] for p in pubs], key="del_pub")
            if c2.button("선택 양식 삭제", key="del_pub_btn", disabled=del_pub == "-", width="stretch"):
                db.delete_public(del_pub)
                st.rerun()
        else:
            ui.caption("등록된 공개 양식이 없습니다.")


POLICY_TABLE = {"대외비": ["안전", "경고", "경고"], "기밀": ["경고", "경고", "차단"], "극비": ["경고", "차단", "차단"]}


def policy_grid(cfg, x: float) -> pd.DataFrame:
    """현재 설정으로 등급 × 권한 판정표를 계산 (원본 매칭, x = τ 구간 안의 위치 0~1). 강한 매칭에서 팀 정책표와 다르면 ✗."""
    s = risk_engine.scorer()
    perms = {"허가": s.UserContext("u", "A", "팀원"), "부분허가": s.UserContext("u", "A", "인턴"),
             "비허가": s.UserContext("u", "B", "인턴")}
    lo, hi = cfg.tau["text-embed"]
    sim = lo + x * (hi - lo)
    rows = []
    for lvl, want in POLICY_TABLE.items():
        row = {"등급": lvl}
        meta = {"doc_id": "X", "confidentiality_level": lvl, "content_type": "text_document", "department": "A",
                "allowed_departments": ["A"], "allowed_roles": ["팀원"], "status": "active", "is_whitelisted": False}
        for (perm, u), w in zip(perms.items(), want):
            r = s.score_asset([s.VectorHit("X", "text-embed", "원본", sim)], meta, u, "text", cfg)
            row[perm] = f"{r['decision']} ({r['risk']:.0f})" + ("" if x < 1 or r["decision"] == w else f" ✗ 정책표 {w}")
        rows.append(row)
    return pd.DataFrame(rows)


def grid_style(df: pd.DataFrame):
    color = {"차단": DECISION_CELL["BLOCK"], "경고": DECISION_CELL["WARNING"], "안전": DECISION_CELL["ALLOW"]}
    return df.style.map(lambda v: next((c for k, c in color.items() if str(v).startswith(k)), ""),
                        subset=["허가", "부분허가", "비허가"])


def page_policy():
    head, btn = st.columns([8, 1], vertical_alignment="bottom")
    with head:
        ui.page_header("판단 정책 관리", "리스크 점수 계산 방식과 차단·경고 기준, 보정 모듈을 설정합니다. 저장하면 다음 판정부터 적용됩니다.",
                       "홈 › 판단 정책 관리")
    if btn.button("?", key="policy_help", help="판단 정책 안내"):
        policy_dialog(True)

    cfg = risk_engine.risk_config()
    with card("pol_formula"):
        ui.section("계산 방식", 1)
        formula = st.radio("계산 방식", list(policy_settings.FORMULAS), format_func=policy_settings.FORMULAS.get,
                           index=list(policy_settings.FORMULAS).index(cfg.formula), horizontal=True, key="pol_formula",
                           label_visibility="collapsed")
        if formula == "stage":
            ui.caption("G 등급 단계(일반 0·대외비 1·기밀 2·극비 3) + A 권한 불일치 수(부서·역할 중 불일치 개수 0~2) "
                       "+ 2·E 우회 흔적 − 2·U 불확실 매칭 · 보정 1단계 = 경고 구간 폭(2점) · 보정 모듈은 상황에 맞게 켜고 끔")
        ui.caption(f"공식 구현: 위험도 계산 공식/risk_scorer.py v{risk_engine.scorer().VERSION} · "
                   "바꾼 값은 runtime/policy_settings.json 에 저장되어 다음 판정부터 적용")

    fields = policy_settings.STAGE_EDITABLE if formula == "stage" else policy_settings.V02_EDITABLE
    blk, wrn = ("stage_block", "stage_warn") if formula == "stage" else ("th_block", "th_warn")
    vals = {"formula": formula}

    def num(k, container, collapsed=False):
        label, lo, hi, step = fields[k]
        vals[k] = container.number_input(label, min_value=lo, max_value=hi, value=float(policy_settings.get(cfg, k)),
                                         step=step, key=f"pol_{k}", format="%.0f" if step >= 1 else "%.2f",
                                         label_visibility="collapsed" if collapsed else "visible")

    with st.form("policy_form", border=False):
        left, right = st.columns(2, gap="medium")
        with left, card("pol_th"):
            ui.section("임계치 및 차단 단계", 2)
            for k, pill_html, action in ((blk, ui.pill("위험 / 차단", "bad"), "외부 전송 차단 + 감사 로그"),
                                         (wrn, ui.pill("주의 / 승인", "warn"), "관리자 승인 필요")):
                a, b, c = st.columns([1.2, 1.3, 2], vertical_alignment="center")
                a.markdown(pill_html, unsafe_allow_html=True)
                num(k, b, collapsed=True)
                c.caption(f"R 이상 → {action}")
            a, b, c = st.columns([1.2, 1.3, 2], vertical_alignment="center")
            a.markdown(ui.pill("안전 / 허용", "ok"), unsafe_allow_html=True)
            b.caption("그 미만")
            c.caption("허용")
            rest = [k for k, f in fields.items() if f[1] is not None and k not in (blk, wrn)]
            cols = st.columns(2)
            for i, k in enumerate(rest):
                num(k, cols[i % 2])
            if formula != "stage":
                ui.caption("가중치 합은 1이어야 하고, 경고 기준은 차단 기준보다 작아야 합니다.")
        with right, card("pol_mod"):
            ui.section("보정 모듈 · 강제 규칙", 3)
            for k, (label, *_rest) in fields.items():
                if _rest[0] is None:
                    vals[k] = st.checkbox(label, value=bool(policy_settings.get(cfg, k)), key=f"pol_{k}")
            changed = policy_settings.load()
            base = risk_engine.scorer().RiskConfig()
            diff = {k: f"{policy_settings.get(base, k)} → {v}" for k, v in changed.items()
                    if policy_settings.get(base, k) != v}
            ui.msg("기본값과 다른 항목: " + (", ".join(f"{k} {v}" for k, v in diff.items()) if diff
                                         else "없음 (risk_scorer.py 기본값)"), "info")
            s1, s2 = st.columns(2)
            do_reset = s1.form_submit_button("기본값으로 초기화", width="stretch")
            do_save = s2.form_submit_button("정책 저장", type="primary", width="stretch")
    if do_save:
        try:
            policy_settings.save(vals)
            st.toast("저장했습니다. 같은 파일을 다시 판정하면 바뀐 정책이 적용됩니다.", icon="✅")
            st.rerun()
        except ValueError as e:
            ui.msg(str(e), "bad")
    if do_reset:
        policy_settings.reset()
        for k in policy_settings.ALLOWED_KEYS:
            st.session_state.pop(f"pol_{k}", None)
        st.rerun()

    with card("pol_grid"):
        ui.section("등급 × 권한 판정표 미리보기", 4, "현재 저장된 설정으로 계산 · 강한 매칭에서 팀 정책표와 다르면 ✗")
        if formula != cfg.formula:
            ui.msg("계산 방식을 바꾸면 저장한 뒤에 아래 판정표가 바뀝니다.", "warn")
        weak_x = cfg.ambiguous_x / 2 if cfg.formula == "stage" else 0.0
        g1, g2 = st.columns(2)
        with g1:
            st.markdown("**강한 매칭 (x = 1)**")
            st.dataframe(grid_style(policy_grid(cfg, 1.0)), hide_index=True, width="stretch")
        with g2:
            st.markdown(f"**애매한 매칭 (x = {weak_x:g})** — 정책표보다 한 단계 낮은 것이 목표")
            st.dataframe(grid_style(policy_grid(cfg, weak_x)), hide_index=True, width="stretch")


def page_test():
    ui.page_header("우회 탐지 테스트", "등록된 기밀 이미지를 변형해 탐지되는지 확인합니다. 결과는 감사 로그에 '관리자 테스트' 채널로 남습니다.",
                   "홈 › 우회 탐지 테스트")
    docs = db.list_documents()
    if not docs:
        ui.empty("등록된 기밀 이미지가 없습니다.", "기밀자료 등록 화면에서 기밀 문서를 먼저 등록하세요.")
        st.page_link(PAGES["register"], label="기밀자료 등록으로 이동 →")
        return
    tab_one, tab_all = st.tabs(["단건 변형 테스트", "변형 유형별 비교표"])

    with tab_one:
        with card("test_ctl"):
            users = risk_engine.users()
            c1, c2, c3 = st.columns(3)
            options = {f"{d['document_id']} · {d['document_name']}": d for d in docs}
            sel = options[c1.selectbox("원본 이미지 선택", list(options), key="t_src")]
            target_user = c2.selectbox("검사 대상 사용자 (권한 P 계산)", [""] + list(users), key="t_user",
                                       format_func=lambda i: user_label(users.get(i)))
            t_label = c3.selectbox("변형 방식", list(image_transform.TRANSFORMS), key="t_kind")
            original = Image.open(config.CONFIDENTIAL_DIR / sel["file_name"])
            b1, b2, _ = st.columns([1, 1, 3])
            if b1.button("변형 이미지 생성", width="stretch"):
                kind = image_transform.TRANSFORMS[t_label]
                img = image_transform.apply(original, kind)
                img.save(config.TEST_DIR / f"{sel['document_id']}_{kind}.png")
                st.session_state.update(test_img=img, test_label=t_label, test_result=None, test_ollama_text=None)
            ready = st.session_state.get("test_img") is not None
            if b2.button("탐지 테스트", type="primary", disabled=not ready, width="stretch"):
                with ui.traffic_light("CLIP 검색 + OCR + 유사도 계산 중...") as tl:
                    st.session_state["test_result"] = detect(st.session_state["test_img"], user_id=target_user or None,
                                                             file_name=st.session_state["test_label"],
                                                             channel="관리자 테스트")
                    tl["decision"] = st.session_state["test_result"]["decision"]
                    st.session_state["test_user"] = target_user
                    st.session_state["test_ollama_text"] = None
            i1, i2 = st.columns(2)
            i1.image(original, caption=f"원본: {sel['document_id']}", width="stretch")
            if ready:
                i2.image(st.session_state["test_img"], caption=f"변형: {st.session_state['test_label']}", width="stretch")
            else:
                with i2:
                    ui.empty("변형 이미지 없음", "변형 방식을 고르고 '변형 이미지 생성'을 누르세요.")
        if st.session_state.get("test_result"):
            show_image_result(st.session_state["test_result"], st.session_state["test_img"],
                              st.session_state["test_label"],
                              user_label(users.get(st.session_state.get("test_user") or "")), True, "test")

    with tab_all:
        with card("cmp"):
            ids = [d["document_id"] for d in docs]
            c1, c2 = st.columns([1, 3])
            target = c1.selectbox("기준 문서", ids, key="cmp_doc")
            kinds = c2.multiselect("테스트할 변형", list(image_transform.TRANSFORMS),
                                   default=list(image_transform.TRANSFORMS))
            if st.button("전체 비교 실행", type="primary", disabled=not kinds):
                meta = next(d for d in docs if d["document_id"] == target)
                original = Image.open(config.CONFIDENTIAL_DIR / meta["file_name"])
                rows, bar = [], st.progress(0.0)
                for i, label in enumerate(kinds):
                    r = detect(image_transform.apply(original, image_transform.TRANSFORMS[label]),
                               file_name=f"{target}_{label}", channel="관리자 테스트")
                    rows.append({
                        "테스트": label,
                        "매칭 문서": r["matched_metadata"]["document_id"] if r["matched"] else "-",
                        "CLIP 유사도": round(r["clip_similarity"], 3),
                        "OCR 유사도": None if r["ocr_similarity"] is None else round(r["ocr_similarity"], 3),
                        "최종 유사도": round(r["final_similarity"], 3),
                        "판정": r["decision"],
                    })
                    bar.progress((i + 1) / len(kinds), text=f"{i + 1} / {len(kinds)}")
                st.session_state["compare_df"] = pd.DataFrame(rows)
            if st.session_state.get("compare_df") is not None:
                df = st.session_state["compare_df"]
                st.dataframe(df.style.map(lambda v: DECISION_CELL.get(v, ""), subset=["판정"])
                             .format({"CLIP 유사도": "{:.3f}", "OCR 유사도": "{:.3f}", "최종 유사도": "{:.3f}"},
                                     na_rep="없음"), hide_index=True, width="stretch")
                l, r = st.columns([4, 1], vertical_alignment="center")
                l.caption("모든 값은 현재 모델에서 실제로 계산된 결과입니다. (임의 조작 없음)")
                r.download_button("CSV 다운로드", df.to_csv(index=False).encode("utf-8-sig"),
                                  "securelens_compare.csv", "text/csv", width="stretch")


def page_audit():
    ui.page_header("보안팀 감사 로그", "모든 판정 기록입니다. 파일 내용은 저장하지 않고 해시와 판정 근거만 남깁니다.", "홈 › 감사 로그")
    logs = audit_log.read()
    ui.stats([("전체 판정", len(logs), "", ""),
              ("차단", sum(r["decision"] == "BLOCK" for r in logs), "BLOCK", "bad"),
              ("경고 (승인 대기)", sum(r["decision"] == "WARNING" for r in logs), "WARNING", "warn"),
              ("안전", sum(r["decision"] == "ALLOW" for r in logs), "ALLOW", "ok")])
    with card("audit"):
        flt = st.segmented_control("판정 필터", ["전체", "BLOCK", "WARNING", "ALLOW"], default="전체",
                                   key="log_flt", label_visibility="collapsed") or "전체"
        rows = [r for r in logs if flt == "전체" or r["decision"] == flt]
        if rows:
            df = pd.DataFrame([{
                "시각": r["time"].replace("T", " "), "사용자": r["user_id"], "부서": r.get("department"),
                "역할": r.get("role"), "채널": r.get("channel"), "파일": r.get("file_name"), "판정": r["decision"],
                "R": r.get("R"), "자산": r.get("asset_id"), "권한": r.get("P_reason"), "강제 규칙": r.get("override"),
                "SHA-256": (r.get("sha256") or "")[:12], "로그 ID": r["log_id"],
            } for r in rows])
            st.dataframe(df.style.map(lambda v: DECISION_CELL.get(v, ""), subset=["판정"])
                         .format({"R": "{:.1f}"}, na_rep="-"), hide_index=True, width="stretch")
            l, r = st.columns([4, 1], vertical_alignment="center")
            l.caption("파일 내용·추출 텍스트는 기록하지 않고 파일 해시(SHA-256)와 판정 근거만 남깁니다. (로그를 통한 2차 유출 방지)")
            r.download_button("감사 로그 CSV", df.to_csv(index=False).encode("utf-8-sig"),
                              "securelens_audit_log.csv", "text/csv", width="stretch")
        else:
            ui.caption("기록된 판정이 없습니다.")
        with st.expander("위험 작업 · 감사 로그 비우기 (시연 전 초기화)"):
            ok = st.checkbox("감사 로그 전체를 비우는 데 동의합니다. 되돌릴 수 없습니다.", key="log_clear_ck")
            if st.button("비우기", key="log_clear", disabled=not ok):
                audit_log.clear()
                st.session_state.pop("log_clear_ck", None)
                st.rerun()

    audit_report(logs)
    audit_weekly(logs)


def audit_weekly(logs: list[dict]):
    """주간 리포트 (10주차): 고른 기간 vs 직전 같은 길이 기간의 차단·경고 증감."""
    with card("audit_weekly"):
        ui.section("주간 보안 리포트", sub="이번 기간과 직전 같은 기간을 비교해 늘어난 부서·자산·사용자를 먼저 보여 줍니다")
        a, b = st.columns(2)
        end = a.date_input("기간 마지막 날", value=dt.date.today(), key="wk_end")
        days = b.segmented_control("기간 길이", [7, 14, 30], default=7, key="wk_days",
                                   format_func=lambda d: f"{d}일") or 7
        wk = audit_log.weekly_report(end.isoformat(), days, rows=logs)
        cur, d = wk["current"], wk["delta"]
        ui.caption(f"이번 {' ~ '.join(wk['range'])}  vs  지난 {' ~ '.join(wk['prev_range'])}")
        if not cur["total"] and not wk["previous"]["total"]:
            ui.caption("두 기간 모두 기록된 판정이 없습니다.")
            return
        rate = lambda v: "-" if v is None else f"{v * 100:.1f}%"
        ui.stats([("전체 판정", cur["total"], f"지난 기간 대비 {d['total']:+d}", ""),
                  ("차단", cur["counts"]["BLOCK"], f"{d['BLOCK']:+d}", "bad"),
                  ("경고", cur["counts"]["WARNING"], f"{d['WARNING']:+d}", "warn"),
                  ("차단·경고 비율", rate(wk["flag_rate"][0]), f"지난 기간 {rate(wk['flag_rate'][1])}", "")])

        def tbl(rows, label, with_name=False):
            if not rows:
                ui.caption("없음")
                return
            ui.table([label] + (["이름"] if with_name else []) + ["이번", "지난", "증감"], [
                [f'<b class="m">{esc(g["key"])}</b>'] + ([esc(g.get("name") or "-")] if with_name else [])
                + [f'<span class="m">{g["now"]}</span>', f'<span class="m">{g["before"]}</span>',
                   f'<b class="m">{g["delta"]:+d}</b>']
                for g in rows], num_cols=tuple(range(2 if with_name else 1, 5 if with_name else 4)))

        c1, c2, c3 = st.columns(3)
        for col, key, label, named in ((c1, "by_department", "부서", False), (c2, "by_asset", "자산", True),
                                       (c3, "by_user", "사용자", False)):
            with col:
                ui.md(f'<div style="color:var(--sl-fg);font-weight:700;margin:6px 0">{label}별 차단·경고 증감</div>')
                tbl(wk[key], label, named)
        if wk["new_assets"]:
            ui.msg("이번 기간 처음 걸린 자산: " + ", ".join(wk["new_assets"]), "warn")
        l, r = st.columns([4, 1], vertical_alignment="center")
        with l:
            ui.caption("집계만 담습니다 (파일 원문 없음). API: GET /audit_weekly?end=YYYY-MM-DD&days=7&fmt=md")
        r.download_button("주간 리포트 (MD)", audit_log.weekly_markdown(wk).encode("utf-8"),
                          f"securelens_weekly_{wk['range'][1]}.md", "text/markdown", width="stretch")


def audit_report(logs: list[dict]):
    """보안팀 현황 리포트 (8주차): 감사 로그를 부서·자산·사용자·채널·날짜별로 집계."""
    rep = audit_log.report(logs)
    with card("audit_report"):
        ui.section("보안팀 현황 리포트", sub="부서·자산·사용자·채널별 차단 / 경고 / 안전 건수")
        if not rep["total"]:
            ui.caption("기록된 판정이 없습니다.")
            return

        def tbl(rows, label, with_name=False):
            ui.table([label] + (["이름"] if with_name else []) + ["차단", "경고", "안전", "합계"], [
                [f'<b class="m">{esc(g["key"])}</b>'] + ([esc(g.get("name") or "-")] if with_name else [])
                + [f'<span class="m">{g[k]}</span>' for k in ("BLOCK", "WARNING", "ALLOW", "total")]
                for g in rows], num_cols=tuple(range(2 if with_name else 1, 6 if with_name else 5)))

        def head(text):
            ui.md(f'<div style="color:var(--sl-fg);font-weight:700;margin:6px 0">{esc(text)}</div>')

        c1, c2 = st.columns(2)
        with c1:
            head("부서별")
            tbl(rep["by_department"], "부서")
            head("채널별")
            tbl(rep["by_channel"], "채널")
        with c2:
            head("자산별 (차단·경고 건)")
            if rep["by_asset"]:
                tbl(rep["by_asset"], "자산", True)
            else:
                ui.caption("없음")
            head("사용자별 (차단·경고가 있었던 사용자)")
            if rep["by_user"]:
                tbl(rep["by_user"], "사용자")
            else:
                ui.caption("없음")
        if len(rep["by_day"]) > 1:
            head("날짜별 추이")
            st.bar_chart(pd.DataFrame(rep["by_day"]).set_index("key")[["BLOCK", "WARNING", "ALLOW"]])
        if rep["repeat_attempts"]:
            ui.msg("같은 파일 반복 시도 (차단·경고 후 재시도): "
                   + ", ".join(f"{r['user_id']} {r['count']}회" for r in rep["repeat_attempts"]), "warn")
        l, r = st.columns([4, 1], vertical_alignment="center")
        with l:
            ui.caption("집계만 담습니다 (파일 원문·전체 해시 없음). API: GET /audit_report?fmt=md")
        r.download_button("현황 리포트 (MD)", audit_log.report_markdown(rep).encode("utf-8"),
                          "securelens_report.md", "text/markdown", width="stretch")


# ════════════════════════════════════════════════
# 업로드 검사 (직원: 내 권한으로 검사 / 관리자: 검사 대상 사용자를 골라 검사)
# ════════════════════════════════════════════════
def current_user() -> dict:
    return risk_engine.users()[st.session_state["auth_user"]]


def target_user(admin: bool, key: str) -> dict:
    """직원은 본인, 관리자는 검사 대상 사용자를 고른다 (리스크 공식의 권한 A·P 가 이 사용자 기준으로 계산됨)."""
    me = current_user()
    if not admin:
        return me
    users = risk_engine.users()
    ids = list(users)
    uid = st.selectbox("검사 대상 사용자 (권한 계산 기준)", ids, index=ids.index(me["user_id"]), key=key,
                       format_func=lambda i: user_label(users.get(i)))
    return users[uid]


TL_ICON = {"BLOCK": "🔴", "WARNING": "🟡", "ALLOW": "🟢", None: "⚪"}


def scan_one(up, kind: str | None, who: dict, channel: str) -> dict:
    """파일 하나 검사 → 결과 묶음. 검사하지 못하면 decision=None + error 문구 (전체 판정에서는 경고로 셈)."""
    item = {"name": up.name, "kind": kind, "result": None, "img": None, "error": None}
    if kind is None:
        item["error"] = "지원하지 않는 형식이라 검사하지 않았습니다."
        return item
    try:
        if kind == "image":
            img = Image.open(up).convert("RGB")
            item.update(img=img, result=detect(img, user_id=who["user_id"], file_name=up.name, data=up.getvalue(),
                                               channel=channel))
        else:
            item["result"] = detect_file(up.getvalue(), up.name, user_id=who["user_id"], channel=channel)
    except ValueError as e:  # 열 수 없는 문서 · 글자 없는 문서 (document_parser 안내 문구)
        item["error"] = str(e)
    except Exception:  # 손상된 이미지 등
        item["error"] = "파일을 열 수 없어 검사하지 못했습니다. 보안팀에 확인을 요청하세요."
    return item


def item_decision(item: dict) -> str | None:
    return item["result"]["decision"] if item["result"] else None


def scan_summary(items: list[dict]) -> str:
    ds = [item_decision(i) for i in items]
    parts = [f"{label} {ds.count(d)}" for d, label in (("BLOCK", "차단"), ("WARNING", "경고"), ("ALLOW", "안전"),
                                                       (None, "검사 못 함")) if ds.count(d)]
    return f"{len(items)}개 파일 · " + " · ".join(parts)


def show_item(item: dict, uploader: str, admin: bool, key: str):
    if item["error"]:
        with card(f"{key}_err"):
            ui.section("검사 결과", sub=item["name"])
            ui.msg(item["error"], "warn")
            ui.caption("검사하지 못한 파일은 '안전'으로 보지 않고 전체 판정에서 경고로 셉니다.")
    elif item["kind"] == "image":
        show_image_result(item["result"], item["img"], item["name"], uploader, admin, key,
                          sub="업로드한 이미지와 회사의 기밀자료를 비교한 결과입니다.")
    else:
        show_file_result(item["result"], item["name"], uploader, admin, key)


def page_upload(admin: bool = False):
    """12주차: 업로드 창 하나 — 확장자로 이미지 검사 / 문서 검사를 자동 분류 (backend/upload_router.py).
    여러 파일(이미지·문서 섞어도 됨)을 한 번에 올리면 각각 검사하고, 신호등은 전체 판정
    (하나라도 차단 → 차단 / 경고 있으면 → 경고 / 모두 안전 → 안전), 오른쪽 결과는 파일별 탭으로 본다."""
    p = "adm_" if admin else ""
    left, right = st.columns([1, 1.8], gap="medium")
    with left, card(f"{p}emp_up"):
        ui.page_header("파일 업로드", "이미지든 문서든 그대로 올리세요. 여러 파일을 한 번에 올려도 형식을 자동으로 구분해 "
                                    "회사 기밀 자료와 비교합니다.")
        who = target_user(admin, f"{p}who_up")
        ups = st.file_uploader("파일을 드래그하여 업로드하거나 클릭하여 선택하세요. (여러 개 가능)",
                               type=upload_router.ALL_EXTS, accept_multiple_files=True, key=f"{p}up") or []
        kinds = [upload_router.kind_of(u.name) for u in ups]
        if ups:
            ui.caption("자동 분류: " + " · ".join(f"{u.name} → {'이미지' if k == 'image' else '문서' if k else '지원 안 함'}"
                                                for u, k in zip(ups, kinds)))
        if st.button("검사하기", type="primary", disabled=not any(kinds), width="stretch"):
            channel = "관리자 업로드" if admin else "직원 업로드"
            st.session_state.pop(f"{p}up_items", None)
            items = []
            with ui.traffic_light("검사 중...") as tl:
                for n, (up, kind) in enumerate(zip(ups, kinds), 1):
                    if len(ups) > 1:
                        tl["progress"](f"검사 중... ({n}/{len(ups)}) {up.name}")
                    items.append(scan_one(up, kind, who, channel))
                tl["decision"] = upload_router.overall_decision([item_decision(i) for i in items])
                if len(items) > 1:
                    tl["summary"] = scan_summary(items)
            st.session_state.update({f"{p}up_items": items, f"{p}up_user": who})
        ui.caption("지원 형식: 이미지(png · jpg 등) · 문서(Word · Excel · PDF · 코드 · 텍스트). "
                   "압축 · 암호 · 한글(hwp) · 파워포인트는 아직 검사하지 않습니다.")
    with right:
        items = st.session_state.get(f"{p}up_items")
        if not items:
            ui.empty("검사 결과가 여기에 표시됩니다.", "왼쪽에서 파일을 올리고 '검사하기'를 누르세요.")
            return
        uploader = user_label(st.session_state[f"{p}up_user"])
        if len(items) == 1:
            show_item(items[0], uploader, admin, f"{p}r0")
            return
        overall = upload_router.overall_decision([item_decision(i) for i in items])
        with card(f"{p}up_overall"):
            c1, c2 = st.columns([1.7, 1], vertical_alignment="center")
            with c1:
                ui.section("전체 판정", sub=scan_summary(items))
                ui.caption("하나라도 차단이면 차단, 차단 없이 경고가 있으면 경고, 모두 안전이면 안전입니다. "
                           "검사하지 못한 파일은 경고로 셉니다.")
            with c2:
                ui.verdict(overall, None, None)
            ui.table(["#", "파일", "형식", "판정"], [
                [str(n), esc(i["name"]), "이미지" if i["kind"] == "image" else "문서",
                 ui.decision_pill(item_decision(i), ui.DECISION[item_decision(i)][3]) if i["result"]
                 else ui.pill("검사 못 함", "warn")]
                for n, i in enumerate(items, 1)])
        tabs = st.tabs([f"{TL_ICON[item_decision(i)]} {i['name']}" for i in items])
        for n, (tab, item) in enumerate(zip(tabs, items)):
            with tab:
                show_item(item, uploader, admin, f"{p}r{n}")


def page_admin_upload():
    page_upload(admin=True)


def page_guide():
    ui.page_header("이용 가이드", "업로드 검사 방식과 현재 적용 중인 판정 기준입니다.")
    warn, block, _ = risk_scale()
    c1, c2 = st.columns(2, gap="medium")
    with c1, card("guide_how"):
        ui.section("검사는 이렇게 진행됩니다")
        ui.md('<div class="sl-guide"><ul>'
              "<li><b>업로드는 한 곳</b>: 이미지인지 문서인지 고를 필요 없이 '파일 업로드'에 올리면 형식을 보고 자동으로 나눠 검사합니다.</li>"
              "<li><b>이미지</b>: 그림 자체의 유사도(CLIP)와 이미지 속 글자(OCR)를 함께 비교합니다. "
              "회전·크롭·워터마크·밝기·노이즈·모니터 촬영도 보정해서 비교합니다.</li>"
              "<li><b>문서 파일</b>: 파일 안의 텍스트를 꺼내 의미와 문장 일치율을 비교합니다. (Word · Excel · PDF · 코드)</li>"
              "<li><b>판정</b>: 유사도와 문서 보안 등급, 내 부서·역할 권한을 합쳐 리스크 점수를 냅니다.</li>"
              "<li><b>기록</b>: 판정 결과는 보안팀 감사 로그에 남습니다. 파일 내용은 저장하지 않습니다.</li></ul></div>")
    with c2, card("guide_std"):
        ui.section("현재 판정 기준")
        ui.table(["리스크 점수", "판정"], [
            [ui.pill(f"{block:g} 이상", "bad"), "차단 — 외부 전송이 막히고 보안팀에 기록됩니다."],
            [ui.pill(f"{warn:g} ~ {block:g} 미만", "warn"), "경고 — 관리자 승인이 필요합니다."],
            [ui.pill(f"{warn:g} 미만", "ok"), "허용"]], wrap_cols=(1,))
        ui.caption(f"유사도 기준: {similarity_rules()}")


# ════════════════════════════════════════════════
# 라우팅: 로그인 여부 · 권한에 따라 보이는 페이지가 달라짐
# ════════════════════════════════════════════════
user = risk_engine.users().get(st.session_state.get("auth_user") or "")
if not user:
    st.session_state.pop("auth_user", None)
    st.navigation([st.Page(page_login, title="로그인", icon=":material/login:")], position="hidden").run()
    st.stop()

warm_up()
admin = auth.is_admin(user)
if admin:
    PAGES = {
        "dash": st.Page(page_dashboard, title="대시보드", icon=":material/home:", default=True),
        "register": st.Page(page_register, title="기밀자료 등록", icon=":material/add_circle:"),
        "assets": st.Page(page_assets, title="기밀자료 관리", icon=":material/folder:"),
        "public": st.Page(page_public, title="공개 양식 (화이트리스트)", icon=":material/task_alt:"),
        "policy": st.Page(page_policy, title="판단 정책 관리", icon=":material/policy:"),
        "test": st.Page(page_test, title="우회 탐지 테스트", icon=":material/science:"),
        "audit": st.Page(page_audit, title="감사 로그", icon=":material/receipt_long:"),
        "upload": st.Page(page_admin_upload, title="파일 업로드", icon=":material/upload_file:"),
    }
    nav = st.navigation({"": [PAGES["dash"], PAGES["upload"]],
                         "기밀자료": [PAGES["register"], PAGES["assets"], PAGES["public"]],
                         "정책 · 검증": [PAGES["policy"], PAGES["test"], PAGES["audit"]]})
else:
    PAGES = {
        "upload": st.Page(page_upload, title="파일 업로드", icon=":material/upload_file:", default=True),
        "guide": st.Page(page_guide, title="이용 가이드", icon=":material/help:"),
    }
    nav = st.navigation(list(PAGES.values()))

with st.sidebar:
    ui.md(f'<div class="sl-profile"><div class="av">{esc(user["성명"][0])}</div><div><b>{esc(user["성명"])}</b>'
          f'<small>{"관리자" if admin else "직원"} · {esc(user["department"])} · {esc(user["user_id"])}</small></div></div>')
    if st.button("로그아웃", width="stretch"):
        for k in list(st.session_state):
            del st.session_state[k]
        st.rerun()

st.logo(str(ROOT / "frontend" / "logo.svg"), size="large")
nav.run()
