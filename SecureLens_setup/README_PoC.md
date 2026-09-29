# SecureLens PoC — 이미지 변형 우회 기밀유출 탐지

CLIP 이미지 임베딩 + OCR 텍스트 유사도로, 회전·크롭·워터마크 등으로 변형된 기밀 문서 이미지를 탐지하고
정책(Allow / Warning / Block)에 따라 판정하는 Streamlit PoC.

> 모든 데이터는 테스트용 가상 문서입니다. 실제 회사 기밀정보는 사용하지 않습니다.

---

## 폴더 구조 (SecureLens_setup 기준)

```text
SecureLens_setup/
├── config.py                  # 모든 설정값 (모델, 가중치, 임계값, 변형 강도)
├── ai/                        # ← 프롬프트의 models/  (전부 Python 내부 실행)
│   ├── clip_model.py          #   CLIP 이미지 임베딩 (+ 회전 TTA, 흰 여백 제거)
│   ├── ocr_model.py           #   Tesseract OCR (+ 회전 이미지 자동 보정)
│   ├── text_embedding.py      #   OCR 텍스트 → 벡터 (다국어 sentence-transformers)
│   └── document_parser.py     #   Word/PDF/코드 파일 → 텍스트 추출 (표 포함)
├── database/
│   ├── chroma_manager.py      #   ChromaDB 저장/검색 (이미지·텍스트 컬렉션 2개)
│   └── chroma_db/             #   (자동 생성) 벡터 DB 파일
├── backend/                   # ← 프롬프트의 detection/
│   ├── similarity.py          #   CLIP / OCR / 최종 유사도 계산
│   ├── risk_policy.py         #   임계값 → BLOCK / WARNING / ALLOW
│   ├── image_transform.py     #   회전·크롭·워터마크·밝기·노이즈 변형 생성
│   ├── pipeline.py            #   등록/탐지 전체 흐름 (UI·API 공용)
│   ├── ollama_client.py       #   Ollama HTTP API (LLM 설명문 생성만 담당)
│   └── main.py                #   FastAPI (/register, /detect, /documents, /health,
│                              #            /register_file, /detect_file, /files)
├── frontend/
│   └── app.py                 #   Streamlit UI
├── dataset/
│   ├── confidential/          # ← 프롬프트의 data/confidential (등록 원본 사본)
│   └── test/                  # ← 프롬프트의 data/test (변형 이미지)
└── tests/                     #   단계별 확인 스크립트 step3 ~ step9
```

### 역할 분리 (중요)

```text
Streamlit (frontend/app.py)  ─┐
FastAPI   (backend/main.py)  ─┴→ backend/pipeline.py
                                  ├── ai/clip_model.py      CLIP      (PyTorch, Python 프로세스)
                                  ├── ai/ocr_model.py       OCR       (Tesseract 실행파일)
                                  ├── ai/text_embedding.py  Text Emb. (sentence-transformers)
                                  ├── database/             ChromaDB  (로컬 파일 DB)
                                  └── backend/ollama_client Ollama    (localhost:11434 HTTP, LLM만)
```
CLIP·OCR은 Ollama 안에서 돌지 않습니다. Ollama(llama3)는 **탐지 결과를 관리자용 문장으로 설명**하는 역할만 하고,
판정은 전적으로 계산된 수치로 결정됩니다. Ollama가 꺼져 있어도 탐지는 정상 동작합니다.

---

## macOS 환경 설정 (Apple Silicon 기준)

`config.py` 가 OS를 자동 판별해서 Tesseract 경로(PATH에서 검색)와 한글 폰트(Apple SD 산돌고딕 Neo)를 고릅니다.

```bash
brew install tesseract tesseract-lang ollama   # tesseract-lang 에 kor 포함
ollama pull llama3
cd SecureLens_setup
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python tests/step3_clip.py                     # 이후 단계는 아래 표와 동일 (경로 구분자만 / 사용)
```

## 단계별 실행 (Windows PowerShell, 프로젝트 루트에서)

```powershell
cd D:\SecureLens_setup
.\.venv\Scripts\Activate.ps1
$env:PYTHONIOENCODING="utf-8"
```

| 단계 | 명령 | 정상 기준 |
|---|---|---|
| 1. 폴더 | (이미 완료) | 위 구조와 동일 |
| 2. 설치 | `pip install -r requirements.txt` + Tesseract(kor) + Ollama | `tesseract --list-langs`에 kor/eng |
| 3. CLIP | `python tests\step3_clip.py` | 벡터 (512,), 같은 문서 변형 > 다른 문서 |
| 4. OCR | `python tests\step4_ocr.py` | 한글 정상 출력, 회전 이미지 보정각도 -45° |
| 5. ChromaDB | `python tests\step5_chroma.py` | 5건 등록, 컬렉션 5/5건 |
| 6. 유사도 | `python tests\step6_similarity.py` | 변형 6종의 실제 수치 + 판정 표 |
| 7. UI | `python -m streamlit run frontend/app.py` | 브라우저 http://localhost:8501 |
| 8. Ollama | `python tests\step8_ollama.py` | 한국어 설명문 출력 |
| 9. 통합 | `python tests\step9_integration.py` | 양성=BLOCK/WARNING, 음성=ALLOW, CSV 저장 |
| 10. 문서 파일 | `python tests\step10_documents.py` | Word·코드 변형본 BLOCK, 무관 문서 ALLOW, CSV 저장 |

(선택) API: `python -m uvicorn backend.main:app --reload` → http://127.0.0.1:8000/docs

첫 실행 시 CLIP(약 600MB)과 다국어 텍스트 임베딩 모델(약 470MB)을 자동 다운로드합니다.

---

## 유사도 계산 방식

| 항목 | 계산 |
|---|---|
| CLIP 유사도 | 업로드 이미지를 0/±45/±90/180°로 되돌려 임베딩 → 원본과 코사인 유사도 최댓값 |
| OCR 유사도 | 텍스트 임베딩 코사인 × 0.3 + 글자 3-gram 포함률 × 0.7 (무관한 한국어 문서끼리 임베딩이 0.8까지 나와 n-gram 비중을 높임) |
| 최종 유사도 | CLIP × 0.7 + OCR × 0.3 (**OCR 결과 없으면 CLIP 단독**) |
| 정책 | ≥ 0.85 BLOCK / ≥ 0.70 WARNING / 그 외 ALLOW |

모든 값은 `config.py`에서 변경합니다.

### 왜 OCR이 필요한가 (시연 포인트)
CLIP만 쓰면 **서로 다른 문서도 "흰 종이 + 글자"라는 이유로 0.8 전후**가 나옵니다
(step3 결과: CONF-001 vs CONF-003 = 0.80). OCR 텍스트 유사도가 이런 오탐을 낮춰 줍니다.

---

## 실측 결과 (2026-09-28, CPU, `tests/results_integration.csv`)

CONF-001 (도면) 기준:

| 테스트 | CLIP | OCR | 최종 | 판정 |
|---|---:|---:|---:|---|
| 원본 | 1.000 | 1.000 | 1.000 | BLOCK |
| 45° 회전 | 0.992 | 0.579 | 0.868 | BLOCK |
| 크롭 (60%) | 0.913 | 0.446 | 0.773 | WARNING |
| 워터마크 | 0.892 | 0.826 | 0.872 | BLOCK |
| 밝기 ×1.5 | 0.958 | 0.727 | 0.889 | BLOCK |
| 노이즈 σ15 | 0.988 | 0.907 | 0.964 | BLOCK |

전체 5개 문서 × 6변형 = 30건: **BLOCK 17 / WARNING 13 / 미탐 0, 원본 문서 매칭 30/30 정확**
무관 이미지 3건(점심 메뉴 공지·그라데이션·빈 종이): **전부 ALLOW (0.62~0.66)**

### 개발 중 실측으로 발견·수정한 문제
| 문제 | 원인 | 수정 |
|---|---|---|
| 45° 회전 CLIP 0.78 | 되돌린 이미지가 큰 흰 캔버스에 작게 놓임 | 회전 TTA + 흰 여백 제거 → 0.99 |
| CLIP 수치 부정확 | openai 가중치를 GELU 구조로 로드 | `ViT-B-32-quickgelu` 사용 |
| 회전 이미지 OCR이 쓰레기 문자 채택 | 글자 수로 각도 선택 | Tesseract 신뢰도 가중 점수로 선택 |
| 밝기 변경 시 OCR 실패 → 다른 문서로 오매칭 | 흐려진 글자 | 감마 보정 재시도 (44자 → 347자) |
| 점심 메뉴 공지가 WARNING (오탐) | 한국어 문장끼리 임베딩 0.8 | OCR 점수에서 n-gram 비중 0.7 |
| API 응답에 기밀 OCR 원문 포함 | metadata 그대로 반환 | `/detect` 응답에서 `ocr_text` 제거 |

---

## 문서 파일 탐지 (Word / PDF / 소스코드) — 5주차 추가

이미지가 아닌 첨부파일은 CLIP·OCR 대신 **파일 안의 텍스트를 직접 추출**해 비교합니다.
- 추출: `.docx` 본문+표(문서 순서대로), `.pdf` 텍스트 레이어, 코드/텍스트 파일은 그대로
- 유사도: 임베딩 코사인 × 0.3 + 글자 3-gram 포함률 × 0.7 (`config.DOC_EMBED_WEIGHT`), 정책 임계값은 이미지와 동일
- 저장: ChromaDB `confidential_docs` 컬렉션 (원문은 metadata가 아닌 documents 필드 → API 응답에 노출 안 됨)
- UI: Streamlit 4번째 탭 "📄 문서 파일", API: `/register_file`, `/detect_file`, `/files`

### 실측 결과 (2026-09-29, macOS CPU, `tests/results_documents.csv`)
| 테스트 | 건수 | 문서 유사도 | 판정 |
|---|---:|---|---|
| dataset 변형본 (수치 변경·발췌·재배치·함수 수정·삭제·원본) | 16 | 0.962 ~ 1.000 | 전부 BLOCK |
| 본문 200자만 복사 / 함수 25줄만 복사 | 2 | 0.931 / 0.981 | BLOCK |
| **의역해서 새로 작성** | 1 | **0.333** | **ALLOW (미탐)** |
| 무관 문서 (점심 메뉴·휴가 안내·무관한 코드) | 3 | 0.136 ~ 0.440 | 전부 ALLOW |

원본 매칭 19/19 정확, 오탐 0.

### 확인된 한계 (다음 단계 과제)
- **의역(paraphrase) 미탐**: 문장을 새로 쓰면 n-gram이 0.21로 떨어지고, 문서 전체 평균 임베딩도 0.61에 그침
  → 문단 단위 청크 임베딩 최댓값 비교, 의미 유사도 전용 가중치 검토 필요
- **무관한 코드끼리 n-gram 0.40**: `return`, `for _ in` 같은 공통 문법 때문 → 코드 정규화(식별자·키워드 처리) 필요 (6주차 소스코드 단계)
- dataset 의 `rewrite` 파일은 실제 의역이 아니라 표의 부서명만 바꾼 것 → 진짜 의역본 데이터 추가 필요
- docx 안에 삽입된 그림, 스캔 PDF(텍스트 레이어 없음)는 아직 읽지 않음

---

## 시연 결과를 조절하는 방법 (숫자 조작 없이)

결과가 원하는 판정이 안 나올 때 **수치를 고치지 말고** 아래를 조절하세요.

1. **변형 강도** (`config.TRANSFORM_PARAMS`)
   - `crop_ratio`: 0.6 → 0.8 로 올리면 원본 정보가 더 많이 남아 유사도 상승
   - `watermark_opacity`: 낮출수록 원본에 가까움 (90 → 60)
   - `brightness_factor`: 1.5 → 1.3, `noise_sigma`: 15 → 8
2. **테스트 데이터**
   - 글자가 많고 큼직한 문서가 OCR 유사도가 안정적 (작은 글씨·도면 치수는 OCR 잡음 많음)
   - 해상도는 긴 변 1500px 이상 권장
3. **탐지 기법 on/off** (방어 기법의 효과를 보여주는 비교 시연)
   - `CLIP_ROTATION_TTA = False` 로 두면 45° 회전의 CLIP 유사도가 크게 떨어지는 것을 확인 가능
     → "회전 보정이 없으면 우회된다"를 실측으로 보여줄 수 있음
4. **정책 임계값** (`BLOCK_THRESHOLD`, `WARNING_THRESHOLD`) — 조정 시 반드시 음성 테스트(step9)도 같이 확인해서
   무관한 이미지가 BLOCK 되지 않는지(오탐) 검증할 것

---

## 한계 (발표 시 솔직하게 언급할 부분)
- CLIP은 문서 "내용"보다 "모양"을 봄 → 문서끼리 기본 유사도가 높음 (OCR로 보완)
- 강한 크롭(면적 36% 이하)은 CLIP·OCR 모두 떨어져 WARNING 수준
- Tesseract는 회전·잡음에 약해 CPU에서 회전 이미지 OCR에 수 초 소요
- 등록 문서 수가 많아지면 문서 간 오탐 가능성 증가 → 실제 서비스에서는 문서 도메인 특화 모델/미세조정 필요
