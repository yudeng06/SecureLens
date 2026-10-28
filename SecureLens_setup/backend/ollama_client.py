"""
Ollama 연동 모듈 (별도 프로세스의 HTTP API 호출)

역할 분리:
  - CLIP / OCR / Text Embedding → Python 내부 모델 (ai/ 폴더)
  - Ollama                      → LLM 기능만 담당 (탐지 결과를 관리자용 문장으로 설명)

Ollama가 꺼져 있어도 탐지 자체는 정상 동작해야 하므로 모든 호출은 실패를 허용한다.
"""
from __future__ import annotations

import ollama

import config

_client = ollama.Client(host=config.OLLAMA_HOST, timeout=config.OLLAMA_TIMEOUT)


def is_available() -> tuple[bool, str]:
    try:
        models = [m.model for m in _client.list().models]
        if not any(m.startswith(config.OLLAMA_MODEL) for m in models):
            return False, f"Ollama는 실행 중이지만 '{config.OLLAMA_MODEL}' 모델이 없습니다. (ollama pull {config.OLLAMA_MODEL})"
        return True, f"Ollama 연결됨 ({config.OLLAMA_MODEL})"
    except Exception as e:  # 서버 미실행 등
        return False, f"Ollama 연결 실패: {e}"


def _risk_line(result: dict) -> str:
    risk = result.get("risk")
    if not risk or not risk.get("top"):
        return "해당 없음"
    t = risk["top"]
    terms = " + ".join(f"{k} {v}" for k, v in t["breakdown"].items() if v or k in ("등급", "권한"))
    return (f"R={risk['risk']} ({risk['decision_ko']}) = {terms} / 권한: {t['P_reason']}"
            + (f" / 규칙: {t['override']}" if t.get("override") else ""))


def explain_detection(result: dict) -> str:
    """탐지 결과(숫자)를 바탕으로 관리자 보고용 설명문 생성. 판정 자체는 바꾸지 않는다."""
    m = result.get("matched_metadata") or {}
    ocr = result.get("ocr_similarity")
    a = result.get("clip_best_angle", 0)
    fix = {"mirror": "좌우 반전", "rect": "원근 보정", "embed": "캡처 안 이미지 영역", "seal": "문서 속 인감 대조"}.get(a, f"회전 {a}°")
    prompt = f"""당신은 기업 DLP(정보유출방지) 시스템의 보안 분석 보조자입니다.
아래는 직원이 업로드한 이미지에 대한 자동 탐지 결과입니다. 수치는 이미 계산된 실제 값이며, 수치를 바꾸거나 새로 만들지 마세요.

- 가장 유사한 기밀 문서: {m.get('document_id', '-')} / {m.get('document_name', '-')} ({m.get('security_level', '-')})
- CLIP 이미지 유사도: {result['clip_similarity']:.3f} (보정: {fix})
- OCR 텍스트 유사도: {f"{ocr:.3f}" if ocr is not None else "OCR 결과 없음"}
- 최종 유사도: {result['final_similarity']:.3f} ({result['score_method']})
- 판정: {result['decision']} (위험도 {result['risk_level']})
- 리스크 점수: {_risk_line(result)}
- 업로드 이미지 OCR 일부: {result.get('query_ocr_text', '')[:200]}

관리자에게 보고할 내용을 한국어로 3~4문장으로 작성하세요.
1) 어떤 기밀 문서와 왜 유사하다고 판단했는지, 2) 어떤 변형(회전/크롭/워터마크 등)이 의심되는지, 3) 권장 조치.
"Here is" 같은 영어 머리말 없이 한국어 보고서 본문만 출력하세요."""
    try:
        resp = _client.chat(model=config.OLLAMA_MODEL, messages=[
            {"role": "system", "content": "You answer only in Korean. Output only the report body."},
            {"role": "user", "content": prompt},
        ])
        return resp.message.content.strip()
    except Exception as e:
        return f"(Ollama 설명 생성 실패: {e})"
