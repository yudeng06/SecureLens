"""
화면 공통 스타일 · HTML 조각 (8주차 UI)
- 색·글꼴 기본값은 .streamlit/config.toml 테마, 카드·배지·판정 카드 같은 모양은 여기 CSS
- 카드는 st.container(border=True, key="card_...") 로 만들고 CSS 에서 st-key-card 클래스로 흰 배경을 준다
"""
from __future__ import annotations

import base64
import html
from contextlib import contextmanager

import streamlit as st

# 판정 → (CSS 종류, 한글 단계, 직원 안내 동작, 짧은 판정)
DECISION = {
    "BLOCK": ("bad", "위험", "업로드 차단", "차단"),
    "WARNING": ("warn", "주의", "관리자 승인 필요", "승인 필요"),
    "ALLOW": ("ok", "안전", "업로드 가능", "허용"),
}
# 보안 등급 → (정책 등급, 배지 색, 설명)
LEVELS = {
    "1급 기밀": ("극비", "bad", "최고 등급 · 매칭되면 가장 엄격하게 판정"),
    "2급 기밀": ("기밀", "warn", "특정 부서·역할만 열람"),
    "3급 기밀": ("대외비", "info", "사내 구성원 열람, 외부 반출 금지"),
}

CSS = """
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Sans+KR:wght@400;500;700;800&family=JetBrains+Mono:wght@500;700&display=swap">
<style>
:root{--sl-surface:#fff;--sl-surface2:#f6f8fb;--sl-line:#e3e8ef;--sl-fg:#1b2433;--sl-muted:#6b778a;--sl-primary:#2563eb;--sl-primary-soft:#e8effd;
  --sl-bad:#dc2626;--sl-bad-soft:#fdecec;--sl-warn:#d97706;--sl-warn-soft:#fff4e0;--sl-ok:#16a34a;--sl-ok-soft:#e7f6ec;
  --sl-mono:'JetBrains Mono',Consolas,monospace}
.block-container{padding-top:2.2rem;max-width:1320px}
[class*="st-key-card"]{background:var(--sl-surface);border-radius:12px}
[data-testid="stSidebarNav"] a[aria-current="page"],[data-testid="stSidebarNav"] a[data-active="true"]{background:#2563eb !important}
[data-testid="stSidebarNav"] a[aria-current="page"] span,[data-testid="stSidebarNav"] a[data-active="true"] span{color:#fff !important}
[data-testid="stSidebarNavSeparator"]{border-color:#2c3a5a}
[class*="st-key-lvl"] [role="radiogroup"]{gap:8px;width:100%}
[class*="st-key-lvl"] [role="radiogroup"] label{border:1px solid var(--sl-line);border-radius:9px;padding:9px 12px;width:100%;margin:0}
[class*="st-key-lvl"] [role="radiogroup"] label:has(input:checked){border-color:var(--sl-primary);background:var(--sl-primary-soft)}
.sl-crumb{font-size:12px;color:var(--sl-muted);margin-bottom:2px}
.sl-head h1{font-size:24px;font-weight:800;margin:0;padding:0;color:var(--sl-fg)}
.sl-head p{margin:2px 0 6px;color:var(--sl-muted);font-size:13.5px}
.sl-sec{display:flex;align-items:center;gap:8px;font-size:15.5px;font-weight:700;margin:0 0 2px;color:var(--sl-fg)}
.sl-sec small{font-weight:400;color:var(--sl-muted);font-size:12.5px}
.sl-step{width:22px;height:22px;border-radius:50%;background:var(--sl-primary);color:#fff;font-size:12px;display:inline-grid;place-items:center;flex:none}
.sl-pill{display:inline-flex;align-items:center;padding:2px 8px;border-radius:999px;font-size:11.5px;font-weight:700;white-space:nowrap;border:1px solid transparent}
.sl-pill.bad{background:var(--sl-bad-soft);color:var(--sl-bad);border-color:#f5c2c2}
.sl-pill.warn{background:var(--sl-warn-soft);color:var(--sl-warn);border-color:#f5d9a8}
.sl-pill.ok{background:var(--sl-ok-soft);color:var(--sl-ok);border-color:#b7e2c4}
.sl-pill.info{background:var(--sl-primary-soft);color:var(--sl-primary)}
.sl-pill.mute{background:var(--sl-surface2);color:var(--sl-muted);border-color:var(--sl-line)}
.sl-stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:4px 0 8px}
.sl-stat{border:1px solid var(--sl-line);border-radius:10px;padding:12px 14px;background:var(--sl-surface);display:grid;gap:2px;min-width:0}
.sl-stat span{font-size:12px;color:var(--sl-muted)}
.sl-stat b{font-family:var(--sl-mono);font-size:24px;font-weight:700;color:var(--sl-fg);font-variant-numeric:tabular-nums}
.sl-stat small{font-size:11.5px;color:var(--sl-muted);overflow-wrap:anywhere}
.sl-stat.bad b{color:var(--sl-bad)}.sl-stat.warn b{color:var(--sl-warn)}.sl-stat.ok b{color:var(--sl-ok)}
.sl-verdict{border-radius:12px;padding:14px;display:grid;justify-items:center;text-align:center;gap:3px;border:1px solid}
.sl-verdict.bad{background:var(--sl-bad-soft);border-color:#f5c2c2;color:var(--sl-bad)}
.sl-verdict.warn{background:var(--sl-warn-soft);border-color:#f5d9a8;color:var(--sl-warn)}
.sl-verdict.ok{background:var(--sl-ok-soft);border-color:#b7e2c4;color:var(--sl-ok)}
.sl-verdict .big{font-size:24px;font-weight:800}
.sl-verdict small{color:var(--sl-muted);font-size:12px}
.sl-verdict .r{font-family:var(--sl-mono);font-size:20px;font-weight:700}
.sl-verdict .act{padding:3px 12px;border-radius:7px;color:#fff;font-weight:700;font-size:12px}
.sl-verdict.bad .act{background:var(--sl-bad)}.sl-verdict.warn .act{background:var(--sl-warn)}.sl-verdict.ok .act{background:var(--sl-ok)}
.sl-msg{border-radius:10px;padding:11px 14px;font-size:13.5px;border:1px solid;margin:4px 0}
.sl-msg.bad{background:var(--sl-bad-soft);color:var(--sl-bad);border-color:#f5c2c2}
.sl-msg.warn{background:var(--sl-warn-soft);color:#b45309;border-color:#f5d9a8}
.sl-msg.ok{background:var(--sl-ok-soft);color:#15803d;border-color:#b7e2c4}
.sl-msg.info{background:var(--sl-primary-soft);color:var(--sl-fg);border-color:#c9d8fa}
.sl-file{display:grid;gap:2px;font-size:12.5px;color:var(--sl-muted)}
.sl-file b{font-size:14px;color:var(--sl-fg);overflow-wrap:anywhere}
.sl-tbl{overflow-x:auto;border:1px solid var(--sl-line);border-radius:10px;margin:4px 0 8px}
.sl-tbl table{border-collapse:collapse;width:100%;font-size:12.8px;margin:0}
.sl-tbl th{background:var(--sl-surface2);color:var(--sl-muted);font-weight:600;text-align:left;padding:8px 10px;white-space:nowrap;border:0;border-bottom:1px solid var(--sl-line)}
.sl-tbl td{padding:8px 10px;white-space:nowrap;border:0;border-bottom:1px solid var(--sl-line);vertical-align:middle;color:var(--sl-fg)}
.sl-tbl tr:last-child td{border-bottom:0}
.sl-tbl td.w{white-space:normal;min-width:180px}
.sl-tbl .n{text-align:right;font-family:var(--sl-mono);font-variant-numeric:tabular-nums;white-space:nowrap}
.sl-tbl .m{font-family:var(--sl-mono);font-size:12px}
.sl-bar{height:6px;border-radius:9px;background:var(--sl-surface2);min-width:70px;overflow:hidden}
.sl-bar i{display:block;height:100%;border-radius:9px}
.sl-meter{display:grid;gap:5px;margin:6px 0}
.sl-meter .track{height:10px;border-radius:9px;display:flex;overflow:hidden;position:relative}
.sl-meter .track i:nth-child(1){background:#cdebd6}.sl-meter .track i:nth-child(2){background:#fbe3b8}.sl-meter .track i:nth-child(3){background:#f8caca}
.sl-meter .pin{position:absolute;top:-3px;width:4px;height:16px;border-radius:2px;background:var(--sl-fg)}
.sl-meter .legend{display:flex;justify-content:space-between;font-size:11px;color:var(--sl-muted)}
.sl-formula{font-family:var(--sl-mono);font-size:12.5px;background:var(--sl-surface2);border:1px solid var(--sl-line);border-radius:8px;padding:9px 12px;overflow-x:auto;white-space:nowrap;color:var(--sl-fg)}
.sl-cap{color:var(--sl-muted);font-size:12px;margin:2px 0}
.sl-status{display:grid;gap:7px}
.sl-status div{display:flex;justify-content:space-between;gap:10px;font-size:12.8px;border-bottom:1px dashed var(--sl-line);padding-bottom:6px}
.sl-status div:last-child{border:0}
.sl-status span{color:var(--sl-muted);white-space:nowrap}
.sl-status b{font-weight:600;text-align:right;overflow-wrap:anywhere;font-family:var(--sl-mono);font-size:12px}
.sl-login-art{background:#111c33;border-radius:14px;padding:44px 36px;color:#c9d3e6;display:grid;gap:14px;min-height:420px;align-content:center}
.sl-login-art .brand{display:flex;align-items:center;gap:10px;color:#fff;font-weight:800;font-size:26px}
.sl-login-art p{margin:0;color:#fff;font-size:17px;font-weight:600}
.sl-login-art ul{margin:0;padding-left:18px;display:grid;gap:6px;font-size:13.5px}
.sl-login-art b{color:#fff}
.sl-profile{display:flex;gap:10px;align-items:center;padding:4px 2px}
.sl-profile .av{width:34px;height:34px;border-radius:50%;background:#2b3a5c;display:grid;place-items:center;color:#fff;font-weight:700;flex:none}
.sl-profile b{color:#fff;font-size:13.5px;display:block}
.sl-profile small{font-size:11.5px;color:#8794ad}
.sl-guide{border:1px solid var(--sl-line);border-radius:10px;padding:12px 14px;margin:0 0 10px;font-size:13.5px}
.sl-guide h4{display:flex;gap:8px;align-items:center;font-size:14.5px;margin:0 0 6px;padding:0}
.sl-guide ul{margin:0;padding-left:18px;color:var(--sl-muted)}
.sl-guide li b{color:var(--sl-fg)}
.sl-empty{border:1.5px dashed #c9d8fa;border-radius:12px;background:var(--sl-primary-soft);padding:48px 20px;text-align:center;color:var(--sl-muted);font-size:13.5px}
.sl-empty b{display:block;color:var(--sl-fg);font-size:15px;margin-bottom:4px}
[data-stale="true"]{opacity:1 !important;filter:none !important}
.sl-tl{position:fixed;inset:0;z-index:999990;background:rgba(15,23,42,.55);display:flex;flex-direction:column;align-items:center;justify-content:center;gap:14px;cursor:default}
label.sl-tl-wrap input{display:none}
label.sl-tl-wrap input:checked+.sl-tl{display:none}
.sl-tl.done{cursor:pointer;animation:sl-tl-out .4s ease 3s forwards}
.sl-tl-box{background:#1f2430;border:3px solid #3a4152;border-radius:30px;padding:14px;display:grid;gap:12px}
.sl-tl-box i{display:block;width:58px;height:58px;border-radius:50%;opacity:.16}
.sl-tl-box .r{background:#ef4444}.sl-tl-box .y{background:#f59e0b}.sl-tl-box .g{background:#22c55e}
.sl-tl.wait .sl-tl-box i{animation:sl-tl-blink 1.8s infinite}
.sl-tl.wait .sl-tl-box .y{animation-delay:-1.2s}.sl-tl.wait .sl-tl-box .r{animation-delay:-.6s}
.sl-tl.done .sl-tl-box i.on{opacity:1;transform:scale(1.06)}
.sl-tl-msg{color:#fff;font-size:17px;font-weight:700;text-align:center}
.sl-tl-sub{color:#cbd5e1;font-size:13px;text-align:center}
.sl-tl-dots span{display:inline-block;width:7px;height:7px;margin:0 3px;border-radius:50%;background:#cbd5e1;animation:sl-tl-dot 1.2s infinite}
.sl-tl-dots span:nth-child(2){animation-delay:.2s}.sl-tl-dots span:nth-child(3){animation-delay:.4s}
@keyframes sl-tl-blink{0%,33%{opacity:1;transform:scale(1.06)}34%,100%{opacity:.16;transform:none}}
@keyframes sl-tl-dot{0%,80%,100%{opacity:.2}40%{opacity:1}}
@keyframes sl-tl-out{to{opacity:0;visibility:hidden}}
.sl-boot{position:fixed;inset:0;z-index:999990;background:#111c33;display:flex;align-items:center;justify-content:center;padding:24px 16px}
.sl-boot-card{width:100%;max-width:440px;display:grid;gap:18px;justify-items:center;text-align:center}
.sl-boot-logo{position:relative;width:96px;height:96px;display:grid;place-items:center}
.sl-boot-ring{position:absolute;inset:0;border-radius:50%;border:3px solid rgba(255,255,255,.12);border-top-color:#60a5fa;animation:sl-spin 1.1s linear infinite}
.sl-boot-ring.done{animation:none;border-color:#22c55e}
.sl-boot h2{color:#fff;font-size:21px;font-weight:700;margin:0;padding:0}
.sl-boot p{color:#8794ad;font-size:13px;margin:2px 0 0}
.sl-boot-steps{width:100%;display:grid;gap:8px;text-align:left}
.sl-boot-step{display:flex;align-items:center;gap:10px;background:rgba(255,255,255,.04);border:1px solid rgba(255,255,255,.08);border-radius:10px;padding:10px 12px;color:#8794ad;font-size:13.5px}
.sl-boot-step i{width:20px;height:20px;border-radius:50%;display:grid;place-items:center;font-size:12px;font-style:normal;flex:none;border:2px solid #3a4763;box-sizing:border-box}
.sl-boot-step.run{color:#fff;border-color:rgba(96,165,250,.5)}
.sl-boot-step.run i{border-color:#60a5fa;border-top-color:transparent;animation:sl-spin .8s linear infinite}
.sl-boot-step.ok{color:#cbd5e1}
.sl-boot-step.ok i{background:#22c55e;border-color:#22c55e;color:#fff}
.sl-boot-step small{margin-left:auto;font-family:var(--sl-mono);font-size:11.5px;color:#64748b}
.sl-boot-bar{width:100%;height:6px;border-radius:9px;background:rgba(255,255,255,.08);overflow:hidden}
.sl-boot-bar b{display:block;height:100%;background:#60a5fa;transition:width .4s}
.sl-boot-dots{display:flex;gap:6px}.sl-boot-dots span{width:8px;height:8px;border-radius:50%}
.sl-boot-tips{position:relative;width:100%;min-height:40px;color:#94a3b8;font-size:12.5px;line-height:1.5}
.sl-boot-tips div{position:absolute;inset:0;opacity:0;animation:sl-tip 10s infinite}
.sl-boot-tips b{color:#fff}
@keyframes sl-spin{to{transform:rotate(360deg)}}
@keyframes sl-tip{0%{opacity:0}3%,22%{opacity:1}25%,100%{opacity:0}}
</style>
"""

LOGO_SVG = ('<svg width="{s}" height="{s}" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2">'
            '<path d="M12 3l8 3v6c0 4.5-3.4 8.3-8 9-4.6-.7-8-4.5-8-9V6l8-3z"/><circle cx="12" cy="11" r="2.6"/>'
            '<path d="M14 13l2.2 2.2"/></svg>')


def esc(v) -> str:
    return html.escape("" if v is None else str(v))


def inject_css() -> None:
    st.html(CSS)


def md(s: str) -> None:
    st.markdown(s, unsafe_allow_html=True)


def page_header(title: str, desc: str = "", crumb: str = "") -> None:
    md(f'<div class="sl-head">{f"<div class=sl-crumb>{esc(crumb)}</div>" if crumb else ""}'
       f'<h1>{esc(title)}</h1>{f"<p>{esc(desc)}</p>" if desc else ""}</div>')


def section(title: str, step: int | str | None = None, sub: str = "") -> None:
    md(f'<div class="sl-sec">{f"<span class=sl-step>{step}</span>" if step is not None else ""}{esc(title)}'
       f'{f" <small>{esc(sub)}</small>" if sub else ""}</div>')


def pill(text, kind: str = "mute") -> str:
    return f'<span class="sl-pill {kind}">{esc(text)}</span>'


def decision_pill(decision: str, text: str | None = None) -> str:
    return pill(text or decision, DECISION.get(decision, ("mute",))[0])


def level_pill(level: str | None) -> str:
    if not level:
        return pill("-")
    return pill(level, LEVELS.get(level, (None, "mute"))[1])


def stats(items: list[tuple]) -> None:
    """items: (라벨, 값, 보조문구, 종류 bad/warn/ok/'')"""
    md('<div class="sl-stats">' + "".join(
        f'<div class="sl-stat {k}"><span>{esc(l)}</span><b>{esc(v)}</b>{f"<small>{esc(s)}</small>" if s else ""}</div>'
        for l, v, s, k in items) + "</div>")


def msg(text: str, kind: str = "info") -> None:
    md(f'<div class="sl-msg {kind}">{esc(text)}</div>')


def caption(text: str) -> None:
    md(f'<div class="sl-cap">{esc(text)}</div>')


def table(headers: list[str], rows: list[list[str]], num_cols: tuple[int, ...] = (), wrap_cols: tuple[int, ...] = ()) -> None:
    """rows 의 셀은 이미 HTML (esc 처리 필요 시 호출 쪽에서). num_cols = 오른쪽 정렬 숫자 열, wrap_cols = 줄바꿈 허용 열."""
    th = "".join(f'<th{" class=n" if i in num_cols else ""}>{esc(h)}</th>' for i, h in enumerate(headers))
    body = "".join("<tr>" + "".join(f'<td{" class=n" if i in num_cols else " class=w" if i in wrap_cols else ""}>{c}</td>' for i, c in enumerate(r))
                   + "</tr>" for r in rows)
    md(f'<div class="sl-tbl"><table><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>')


def bar(v: float | None, warn: float, block: float) -> str:
    if v is None:
        return ""
    color = "var(--sl-bad)" if v >= block else "var(--sl-warn)" if v >= warn else "var(--sl-ok)"
    return f'<div class="sl-bar"><i style="width:{max(0.0, min(v, 1.0)) * 100:.0f}%;background:{color}"></i></div>'


def verdict(decision: str, r: float | None, block_th: float | None) -> None:
    kind, ko, act, _ = DECISION[decision]
    score = "" if r is None else (f'<small>리스크 점수 R</small><span class="r">{r:g}'
                                  f'{f" <small>/ 차단 {block_th:g}</small>" if block_th is not None else ""}</span>')
    md(f'<div class="sl-verdict {kind}"><span class="big">{ko}</span>{score}<span class="act">{act}</span></div>')


def meter(r: float, warn: float, block: float, top: float) -> None:
    top = max(top, r, block + 1e-9)
    w1, w2 = warn / top * 100, (block - warn) / top * 100
    pos = min(r / top, 1.0) * 100
    md(f'<div class="sl-meter"><div class="track"><i style="width:{w1:.1f}%"></i><i style="width:{w2:.1f}%"></i>'
       f'<i style="flex:1"></i><span class="pin" style="left:calc({pos:.1f}% - 2px)"></span></div>'
       f'<div class="legend"><span>안전 &lt; {warn:g}</span><span>경고 {warn:g} 이상</span><span>차단 {block:g} 이상</span></div></div>')


def formula(text: str) -> None:
    md(f'<div class="sl-formula">{esc(text)}</div>')


def status(rows: list[tuple[str, str]]) -> None:
    md('<div class="sl-status">' + "".join(f"<div><span>{esc(k)}</span><b>{v}</b></div>" for k, v in rows) + "</div>")


def empty(title: str, text: str) -> None:
    md(f'<div class="sl-empty"><b>{esc(title)}</b>{esc(text)}</div>')


# 검사 대기 신호등 (초록 → 노랑 → 빨강 순환, 끝나면 판정 색에서 멈춤 · 3초 뒤 또는 클릭 시 닫힘)
TL_RESULT = {"ALLOW": ("g", "안전"), "WARNING": ("y", "경고"), "BLOCK": ("r", "차단")}


def _lights(on: str = "") -> str:
    return '<div class="sl-tl-box">' + "".join(f'<i class="{c}{" on" if c == on else ""}"></i>' for c in "ryg") + "</div>"


@contextmanager
def traffic_light(text: str):
    """with ui.traffic_light("검사 중...") as tl: r = detect(...); tl["decision"] = r["decision"]
    decision 을 넣지 않으면 (등록 등) 끝나는 즉시 닫힌다."""
    box = st.empty()

    def show_wait(msg: str):
        box.html(f'<div class="sl-tl wait">{_lights()}<div class="sl-tl-msg">{esc(msg)}</div>'
                 '<div class="sl-tl-dots"><span></span><span></span><span></span></div></div>')

    show_wait(text)
    # tl["progress"]("검사 중... (2/3) a.docx") 로 대기 문구를 바꿀 수 있다 (여러 파일 검사)
    # tl["summary"] 를 넣으면 결과 화면에 한 줄 더 보여 준다 (예: "3개 파일 · 차단 1 · 경고 1 · 안전 1")
    tl: dict = {"progress": show_wait}
    try:
        yield tl
    finally:
        decision = tl.get("decision")
        if decision not in TL_RESULT:
            box.empty()
        else:
            color, label = TL_RESULT[decision]
            summary = f'<div class="sl-tl-sub">{esc(tl["summary"])}</div>' if tl.get("summary") else ""
            box.html(f'<label class="sl-tl-wrap"><input type="checkbox"><div class="sl-tl done">{_lights(color)}'
                     f'<div class="sl-tl-msg">{label} · {esc(DECISION[decision][2])}</div>{summary}'
                     '<div class="sl-tl-sub">클릭하면 바로 결과를 볼 수 있습니다</div></div></label>')


# 로그인 직후 접속 중 화면 (모델 로딩 단계 체크리스트 + 진행 막대 + 기능 소개 문구)
BOOT_TIPS = [
    "회전·크롭·워터마크로 바꾼 이미지도 원본과 비교해 찾아냅니다.",
    "모니터를 찍은 사진도 원근을 보정해서 검사합니다.",
    "감사 로그에는 파일 내용 대신 해시와 판정 근거만 남습니다.",
    "문서 속 붉은 인감도 따로 찾아 대조합니다.",
]


# st.html 은 인라인 svg 를 지우므로 img data URI 로 넣는다
_LOGO_URI = "data:image/svg+xml;base64," + base64.b64encode(
    LOGO_SVG.format(s=44).replace("<svg ", '<svg xmlns="http://www.w3.org/2000/svg" ').encode()).decode()


def boot_screen(title: str, sub: str, steps: list[str], times: list[float], tip_start: int = 0) -> str:
    """steps 중 len(times) 개는 끝났고 (걸린 시간 표시), 다음 하나가 진행 중. 모두 끝나면 완료 상태."""
    done = len(times) >= len(steps)
    rows = []
    for i, label in enumerate(steps):
        if i < len(times):
            t = "준비됨" if times[i] < 0.05 else f"{times[i]:.1f}s"
            rows.append(f'<div class="sl-boot-step ok"><i>✓</i>{esc(label)}<small>{t}</small></div>')
        else:
            rows.append(f'<div class="sl-boot-step{" run" if i == len(times) else ""}"><i></i>{esc(label)}</div>')
    tips = "".join(f'<div style="animation-delay:{k * 2.5}s"><b>알고 계셨나요?</b> {esc(BOOT_TIPS[(tip_start + k) % len(BOOT_TIPS)])}</div>'
                   for k in range(len(BOOT_TIPS)))
    return (f'<div class="sl-boot"><div class="sl-boot-card">'
            f'<div class="sl-boot-logo"><div class="sl-boot-ring{" done" if done else ""}"></div>'
            f'<img src="{_LOGO_URI}" width="44" height="44" alt=""></div>'
            f'<div><h2>{esc(title)}</h2><p>{esc(sub)}</p></div>'
            f'<div class="sl-boot-steps">{"".join(rows)}</div>'
            f'<div class="sl-boot-bar"><b style="width:{len(times) / len(steps) * 100:.0f}%"></b></div>'
            '<div class="sl-boot-dots"><span style="background:#ef4444"></span><span style="background:#f59e0b"></span>'
            '<span style="background:#22c55e"></span></div>'
            f'<div class="sl-boot-tips">{tips}</div></div></div>')
