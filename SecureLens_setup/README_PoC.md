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
│   └── document_parser.py     #   Word/Excel/PDF/코드 파일 → 텍스트 추출 (표 포함)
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
| 7. UI | `python -m streamlit run frontend/app.py` | 브라우저 http://localhost:8501 · 로그인 (demo_accounts.csv) |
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
| OCR 유사도 | 텍스트 임베딩 코사인 × 0.3 + 글자 3-gram 포함률 × 0.7 (무관한 한국어 문서끼리 임베딩이 0.8까지 나와 n-gram 비중을 높임). n-gram 은 **1/√(문서 빈도) 가중** — 여러 기밀 문서에 공통인 양식 문구는 덜 중요하게 |
| 최종 유사도 | CLIP × 0.7 + OCR × 0.3 (**OCR 결과 없으면 CLIP 단독**) |
| 정책 (이미지, CLIP+OCR) | ≥ 0.80 BLOCK / ≥ 0.70 WARNING / 그 외 ALLOW |
| 정책 (이미지, CLIP 단독) | ≥ 0.95 BLOCK / ≥ 0.78 WARNING — 글자 증거가 없으면 더 엄격하게 (무관 사진도 0.70~0.74 가 나옴) |
| 글자 근거 규칙 (이미지) | 업로드 글자가 제대로 읽혔을 때: 공개 양식과 60% 이상 일치 → ALLOW / 후보 문서 고유 내용 일치 < 4% → ALLOW / 후보에 글자 없음 → 모양 단독 판정 제한 |
| 정책 (문서 파일) | ≥ 0.85 BLOCK / ≥ 0.65 WARNING, 의미 유사도(e5) ≥ 0.955 이면 WARNING (의역·형식 변환) |
| **최종 판정 (6주차~)** | 위 유사도 판정을 통과한 후보로 **리스크 점수 R = 100·M·S·(0.5L+0.25P+0.25T)** 계산 → R < 30 안전 / < 50 경고 / ≥ 50 차단 (`위험도 계산 공식/risk_scorer.py`) |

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

## 문서 파일 탐지 (Word / Excel / PDF / 소스코드) — 5주차 추가

이미지가 아닌 첨부파일은 CLIP·OCR 대신 **파일 안의 텍스트를 직접 추출**해 비교합니다.
- 추출: `.docx` 본문+표(문서 순서대로), `.xlsx` 모든 시트 셀 값(행 단위), `.pdf` 텍스트 레이어, 코드/텍스트 파일은 그대로
- 유사도: 임베딩 코사인 × 0.3 + 글자 3-gram 포함률 × 0.7 (`config.DOC_EMBED_WEIGHT`)
  - n-gram 은 공백과 표·CSV·JSON 구분자(`| , ; : " { } [ ]`)를 지우고 비교, 1/√(문서 빈도) 가중 (6주차)
  - 정책: BLOCK ≥ 0.85, WARNING ≥ 0.65 (`config.DOC_WARNING_THRESHOLD`)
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
- **의역(paraphrase)·번역·언어 이식 미탐**: 문장을 새로 쓰면 n-gram이 0.21로 떨어지고 임베딩도 0.61에 그침.
  6주차에 문단 단위 임베딩 최댓값도 실험했지만 의역본(평균 0.67)이 무관 문서(최대 0.85)보다 낮게 나와 **현재 임베딩 모델(MiniLM)로는 구분 불가**
  → 더 강한 다국어 임베딩 모델(예: multilingual-e5, bge-m3) 교체 실험 필요 (7주차)
- ~~무관한 코드끼리 n-gram 0.40~~ → 6주차: 공통 문법 조각을 문서 빈도로 가중치↓ (dataset_hanbit 튜토리얼 코드·SQL 음성 0.67~0.69 → 0.64 이하)
- dataset 의 `rewrite` 파일은 실제 의역이 아니라 표의 부서명만 바꾼 것 → dataset_hanbit 의 `paraphrase` 변형으로 대체
- docx 안에 삽입된 그림, 스캔 PDF(텍스트 레이어 없음)는 아직 읽지 않음

## 6주차 개선 (2026-10-05) — dataset_hanbit 오탐 감소

5주차 기준선(`data_gen/README_dataset.md`)에서 드러난 문제를 실측 데이터로 원인 분석 후 수정.
조정값은 calib 세트로 정하고 test 세트에서 같은 경향인지 확인함 (`python data_gen/validate.py text|image`).

| 경로 | 지표 | 5주차 | 6주차 |
|---|---|---:|---:|
| 텍스트 (양성 193 / 음성 38) | 탐지 (BLOCK+WARNING) | 83.4% (xlsx 6건 제외) | **84.5%** (xlsx 포함) |
| | BLOCK | ≈66% | **74.1%** |
| | 오탐 | 2.6% | **0.0%** |
| 이미지 (양성 220 / 음성 53) | 탐지 | 89.1% | 88.6% |
| | BLOCK | 55.0% | **64.5%** |
| | 오탐 | **45.3%** | **18.9%** |

| 문제 | 원인 (실측) | 수정 |
|---|---|---|
| `.xlsx` 미지원 | 파서 없음 | `document_parser._xlsx_text` (openpyxl, 모든 시트, 날짜·정수 셀 원문 형식으로) |
| csv→엑셀/표 발췌 미탐 | 원본 csv `a,b` 와 표 `a \| b` 의 3-gram 이 구분자 때문에 어긋남 | 문서 n-gram 에서 구분자 제거 (`similarity.DOC_STRIP`) → xlsx 6/6, 표 발췌 18% → 82% |
| 다른 회사 명부·빈 양식·튜토리얼 코드가 0.70 근처 | 양식 문구·코드 문법처럼 **여러 기밀 문서에 공통인 조각**이 점수를 올림 | n-gram 을 1/√(문서 빈도)로 가중, 문서 WARNING 0.65 |
| 풍경·빈 종이·사무실 사진이 WARNING | 글자 없는 이미지는 CLIP 단독(0.70~0.74)으로 판정 | CLIP 단독 전용 임계값 (WARNING 0.78 / BLOCK 0.95) |
| 15° 기울인 캡처가 CLIP 단독으로 판정 | OCR 재시도 각도에 ±15·±30° 없음 | `OCR_RETRY_ANGLES` 에 추가 |
| 빈 결재 양식 이미지 BLOCK | OCR 양식 문구 일치 | OCR n-gram 도 문서 빈도 가중 → WARNING 으로 완화, 이미지 BLOCK 0.80 |
| 변형본 등록 시 오탐 100% | 회전 변형본은 OCR 이 비어 CLIP 단독으로 넘어감 | `register_document(..., ocr_text=원본 OCR)` 로 원본 텍스트 공유 → 탐지 97.3% · 오탐 100% → 28.3% |

**남은 이미지 오탐 (10/53)** — ※ 2026-10-06 "6주차 개선 2"에서 빈 양식 5건 해결, 현재 5/53: 빈 결재·제안서 양식 캡처 5건(WARNING), **타사 인감 5건** (4건 BLOCK).
인감은 Tesseract 가 도장 글자를 읽지 못해 모양(CLIP 0.92~0.998)만으로 비교되므로 우리 인감과 구분할 근거가 없음
→ 인감·로고류는 등록 시 '모양 단독 차단 금지' 표시하거나, 도장 글자 전용 인식이 필요.
**남은 이미지 미탐**: 좌우 반전 42%, 모니터 촬영 58%, 메신저 캡처 75% → CLIP TTA 에 좌우 반전 추가, 원근 보정이 다음 과제.

## 6주차 개선 2 (2026-10-06) — 이미지 오탐 10% 이하 · 의역 대응 · 리스크 공식 연결

### 결과 요약 (dataset_hanbit, `python data_gen/validate.py text|image|image_variants|events`)
| 경로 | 지표 | 5주차 | 10-05 | **10-06** |
|---|---|---:|---:|---:|
| 텍스트 (양성 193 / 음성 38) | 탐지 | 83.4% | 84.5% | **90.2%** |
| | BLOCK / 오탐 | ≈66% / 2.6% | 74.1% / 0% | **74.1% / 0%** |
| 이미지 (양성 220 / 음성 53) | 탐지 | 89.1% | 88.6% | **90.5%** |
| | BLOCK / 오탐 | 55.0% / 45.3% | 64.5% / 18.9% | **73.6% / 9.4%** ✅ 목표 ≤10% |
| 이미지 + 변형본 등록 | 탐지 / 오탐 | 100% / 100% | 97.3% / 28.3% | **95.9% / 20.8%** |

- calib / test: 이미지 탐지 94.2% / 86.0%, 오탐 12.0% / 7.1% · 텍스트 탐지 91.3% / 89.1%, 오탐 0% / 0%
- ⚠️ 측정 조건: 회사 표준 빈 양식 3종(품의서·제안서·사업계획서)을 **공개 양식 화이트리스트로 등록**한 상태. 이 3개 파일은 음성 쿼리이기도 함 (`validate.py --no-whitelist` 로 끌 수 있음)
- 남은 이미지 오탐 5건은 모두 **타사 인감**: OCR 은 "주식회사**새론전자**"를 읽지만 도장 글자가 우리 인감과 대부분 같아 구분 실패 → 인감·로고류는 회사명 일치 검사가 필요 (7주차 과제)
- 나빠진 항목 (숨기지 않음): 개인정보 1명분 발췌 single_record 67% → 0%, 모니터 촬영 67% → 54%, 중앙 크롭 100% → 92%, 모서리 25% 크롭 92% → 83%

| 문제 | 원인 (실측) | 수정 |
|---|---|---|
| 좌우 반전 캡처 미탐 (42%) | CLIP·OCR 모두 반전을 고려하지 않음. 반전 글자가 "fic HW Rl loly" 처럼 읽혀도 신뢰도 50 이상이라 재시도 안 함 | CLIP TTA 에 좌우 반전 추가, OCR 에 **글자 품질**(단어처럼 이어진 글자 비율) 도입 → 품질 낮으면 반전·회전 재시도 → **92%** |
| 90° 회전 이미지 OCR 이 숫자 잡음 채택 | 잘못된 각도에서 "131013 13807" 같은 숫자가 많이 읽힘 | 품질 계산에서 숫자 제외, 각도 선택 기준 = 글자 수 × 품질 |
| 빈 양식·같은 템플릿의 다른 문서 오탐 | 등록된 결재 문서가 1건뿐이라 양식 문구도 '그 문서 고유 내용'으로 계산됨 | **공개 양식 화이트리스트** (`register_public`, UI·API) + 공개 양식 60% 이상 일치 시 ALLOW + 고유 내용 일치 4% 미만이면 ALLOW |
| 글자 있는 업로드가 글자 없는 후보와 모양만으로 매칭 | CLIP 단독 판정 | 후보에 글자가 없으면 CLIP 0.95 이상일 때만 WARNING (5주차 발표에서 약속한 규칙) |
| 의역·JSON 변환·표 발췌 미탐 | MiniLM 임베딩은 무관 문서끼리도 0.8 → 의역(0.74)과 구분 불가 | **의미 보조 판정**: multilingual-e5-small(약 470MB, 첫 실행 시 자동 다운로드) 유사도 ≥ 0.955 → WARNING. e5 는 hard 변형의 정답 원본을 100% 1순위로 찾음 (e5-base 는 오히려 분리력 낮음) → 의역 0/5 → 3/5, JSON 변환 50% → 100% |

**여전히 못 잡는 것**: 영어 번역 0/2, 다른 언어로 이식한 코드 0/2, 개인정보 1명분 발췌 0/6, 모니터 촬영 54%.
**코드 정규화(6주차 계획)는 하지 않음**: 실측 결과 주석 제거·식별자 변경·포맷 변경이 이미 100% 탐지되고(코드 양성 29건 중 27건), 무관 코드 오탐 0% (최고 0.63 < 0.65) — 공통 문법 문제는 문서 빈도 가중으로 해결됨.

### 리스크 공식 연결 (김유정 설계안 → 판단 서버)
- `backend/risk_engine.py`: 저장소의 `위험도 계산 공식/risk_scorer.py` 를 **수정 없이 그대로 불러와** 입력만 만들어 줌 (팀원이 공식을 고치면 바로 반영)
  - M: 유사도 단계를 통과한 후보의 점수를 모델별 τ 로 보정 (규칙이 ALLOW 한 후보는 제외)
  - L·S: `dataset_hanbit/policy/confidential_assets_metadata.json` (없으면 등록 시 보안등급으로 대체, 허용 부서·역할 미정의 → fail-closed)
  - P: `policy/users.csv` 의 부서·역할 / T: 매칭된 변형본 종류 + 문서 자산을 이미지로 올렸는지
- τ 보정: 설계안 7장의 `calibrate_tau()` 를 원시 CLIP·OCR 에 쓰면 "양성/음성 분리 안 됨" 경고 (타사 인감·빈 양식 때문) → τ_low = 유사도 규칙 기준선, τ_high = calib 양성 20백분위 (`config.RISK_TAU`)
- 화면: 사이드바에서 업로드 사용자 선택, 결과에 **R 과 분해(등급·권한·우회) 막대**, M·L·P(사유)·T·강제 규칙 표시. API `/detect`, `/detect_file` 에 `user_id` 추가, 응답에 `risk`·`similarity_decision`
- 테스트: `python tests/step11_risk.py` (모델 없이 7개 시나리오, 7/7 통과)

**반출 시나리오 240건 검증** (`scenarios/upload_events.csv`, 정답 = 팀 정책표, `baseline/results_events.csv`)
| 판정 방식 | 정답 일치 | 차단해야 할 것을 통과 | 무관 파일 오탐 |
|---|---:|---:|---:|
| 유사도만 (5주차 방식) | 63.7% | 1.2% | 5.1% |
| **리스크 공식 (6주차)** | **71.7%** | 1.7% | 5.1% |

평균 판정 시간 1.62초 (이미지 133건 포함, CPU).
불일치 원인 (팀 논의 필요):
1. **극비 × 허가**: 정책표(`build.py` POLICY_TABLE, `tune_weights.py`)는 '경고'인데, 공식은 등급 항만 0.5 × 1.0 × 100 = 50점이라 강한 매칭이면 무조건 '차단' (설계안 강제 규칙 4도 '차단'). 26건 — 정책표와 공식 중 어느 쪽을 맞출지 결정 필요 (규칙 4만 빼도 72.1%)
2. **애매한 매칭(hard 변형)**: 정책표는 '한 단계 하향'인데 실제로는 M 이 0 근처라 '안전'까지 내려감 (경고 → 안전 25건) → τ_low 를 낮출지 팀 결정

---

## 7주차 (2026-10-10) — 중간발표 시연 준비 · 감사 로그 · 관리자 정책 화면

### 결과 (dataset_hanbit, macOS CPU, `python data_gen/validate.py image|events`)
| 항목 | 6주차 | 7주차 |
|---|---:|---:|
| 이미지 탐지율 (양성 220) | 90.5% | 90.5% |
| 이미지 오탐률 (음성 53) | 9.4% | **3.8%** (타사 인감 5건 → 2건) |
| 반출 시나리오 240건 정책표 일치 | 71.7% | **79.2%** (risk_scorer v0.2) |
| 차단 대상 통과 / 무관 파일 오탐 | 1.7% / 5.1% | 1.2% / 5.1% |

- 리스크 공식 v0.2 (김유정): M 바닥값 0.55, 허가 사용자 최대 '경고', 극비 강제 차단은 권한 불일치일 때만 → 판단 서버에 그대로 반영됨 (경로 로드)
- 남은 이미지 오탐 2건: 타사 인감 중앙 크롭(글자 없음, CLIP 0.97) · 모니터 촬영(회사명이 안 읽힘) — 글자 근거가 없어 모양만으로는 구분 불가

### 추가 기능
- **회사명 불일치 규칙** (`pipeline._company_mismatch`, `config.COMPANY_NAMES`): 인감·로고처럼 글자가 짧은 자산에 우리 회사명이 있는데, 업로드 글자에는 회사 표기만 있고 회사명 조각이 없으면 타사 자료로 보고 ALLOW
- **차단 안내 문구** (요구사항 다): "요청하신 내용은 사내 핵심 기밀로 분류된 자료입니다…"
- **보안팀 감사 로그** (`backend/audit_log.py` → `runtime/audit_log.jsonl`): 판정 1건 = 1줄. 사용자·부서·채널·파일명·SHA-256·판정·R 분해·강제 규칙. 파일 내용·OCR 텍스트는 저장하지 않음. API `GET /audit_log`
- **관리자 정책 설정** (`backend/policy_settings.py` → `runtime/policy_settings.json`): 차단·경고 기준, 가중치, M 바닥값, 허가자 상한을 화면에서 바꾸면 다음 판정부터 적용. `risk_scorer.py` 는 수정하지 않음. API `GET/POST /policy`
- **Streamlit 🛡️ 관리자 탭**: 정책 설정 + 등급×권한 판정표 미리보기(팀 정책표와 다르면 ✗) + 공개 양식 관리 + 감사 로그 조회·CSV
- **시연 준비** `python tools/demo_setup.py --reset`: 한빛테크 43개 자산 + 공개 양식 3건을 실제 앱 DB에 등록 (약 3분)
- 테스트: `python tests/step12_admin_audit.py` (모델 없이 23개 확인)

## 7주차 2 (2026-10-13) — 남은 미탐 개선 · 속도

### 결과 (dataset_hanbit, macOS CPU, `python data_gen/validate.py text|image|events`)
| 항목 | 7주차 (10-10) | 7주차 2 (10-13) |
|---|---:|---:|
| 이미지 탐지율 (양성 220) / BLOCK | 90.5% / 73.6% | **93.2% / 76.8%** |
| 이미지 오탐률 (음성 53) | 3.8% | **1.9%** (타사 인감 중앙 크롭 1건) |
| 모니터 촬영 탐지 (24건) / 정답 원본 매칭 | 54.2% / 12건 | **79.2% / 20건** |
| 문서·코드 탐지율 (양성 193) / 오탐 | 90.2% / 0% | **93.3% / 0%** |
| 개인정보·거래처 1건 발췌 (6건) | 0/6 | **5/6** |
| 반출 시나리오 240건 정책표 일치 | 79.2% | **80.0%** (차단 대상 통과 1.2%, 무관 오탐 5.1%) |
| 평균 판정 시간 (240건) | 1.58s | **1.08s** |
| 이미지 1건 (무작위 60건 A/B) | 2.55s | **1.58s** (판정 결과 동일) |

### 추가 기능
- **원근 보정** (`ai/rectify.py`, `config.USE_RECTIFY`): 모니터·종이 촬영 사진에서 밝은 문서 영역의 네 꼭짓점을 찾아 직사각형으로 펴고 선명화. 원본 OCR 이 약할 때만 보정본을 읽고(`ocr_model.extract_text(rectified=)`), 보정본이 채택되면 CLIP 비교에 `"rect"` 키를 추가 (회전·반전 비교는 유지 — 보정본만 쓰면 반전·90° 캡처가 약해지는 것을 측정으로 확인)
- **식별값 일치 규칙** (`similarity.identifiers/identifier_match`, `config.IDENTIFIER_PATTERNS`): 전화·이메일·주민번호·계좌·사업자번호·사번/회원ID·접수번호가 기밀 문서 1~2곳(`ID_MAX_DOCS`)에 그대로 있고 2개(`ID_MATCH_MIN`) 이상 일치하면 그 문서의 발췌로 보고 WARNING 이상 (리스크 공식에는 text-embed M = 경고 기준값으로 입력)
- **속도**: OCR 재시도(감마·반전·9각도)를 `OCR_WORKERS`(4)개씩 동시 실행 — 순서대로 비교·같은 조기 종료라 결과 동일. 0°에서 글자가 충분히 읽히면 CLIP 회전·반전 TTA 생략(`SKIP_TTA_IF_UPRIGHT`)
- Streamlit '🎬 시연' 탭 제거 (발표 시연은 기존 탭으로 진행)
- 테스트: `python tests/step13_week7_misses.py` (모델 없이 11개 확인)

## 8주차: 로그인 · 화면 개편

- **로그인** (`backend/auth.py`): 사번 + 비밀번호. `users.csv` 의 `password_hash` 열(pbkdf2-sha256)로 확인하고, 평문은 저장하지 않음
  - 시연용 계정·비밀번호 목록: `dataset_hanbit/policy/demo_accounts.csv` (관리자 11명 = 정보보호팀)
  - 비밀번호 발급: `python tools/set_user_passwords.py` (없는 사람만) / `--reset` (전원 새로). `data_gen/build.py` 로 users.csv 를 다시 만들면 이 명령을 다시 실행 (기존 비밀번호 유지)
- **권한별 화면**: `config.ADMIN_DEPARTMENTS`(기본 정보보호팀) 소속 → 관리자 메뉴 7개 (대시보드 · 기밀자료 등록 · 기밀자료 관리 · 공개 양식 · 판단 정책 관리 · 우회 탐지 테스트 · 감사 로그). 그 외 → 이미지 업로드 · 문서 업로드 · 이용 가이드만. 관리자 페이지는 직원 세션에서 메뉴에도 없고 실행되지도 않음 (`st.navigation`)
- 직원 검사의 업로드 사용자 = 로그인 계정 (예전 사이드바 선택 대신). 관리자 우회 테스트에서는 "검사 대상 사용자"를 골라 권한 P 계산
- 디자인: `.streamlit/config.toml` (테마) + `frontend/ui.py` (카드·배지·판정 카드 CSS). **프로젝트 루트(SecureLens_setup)에서 실행해야 테마가 적용됨**
- 브라우저 새로고침 시 로그아웃됨 (Streamlit 세션 단위 로그인)

## 8주차 2 (2026-10-27) — 미탐 개선: 메신저 캡처 · 15° 회전 · 표 발췌 · 결과 캐시 · 보안팀 현황 리포트

### 결과 (dataset_hanbit, macOS CPU, `python data_gen/validate.py text|image|events`)
| 항목 | 7주차 (10-13) | 8주차 (10-27) |
|---|---:|---:|
| 이미지 탐지율 (양성 220) / BLOCK | 93.2% / 76.8% | **95.9% / 84.1%** |
| 이미지 오탐률 (음성 53) | 1.9% | **1.9%** (같은 1건: 타사 인감 중앙 크롭) |
| 메신저 캡처 (12건) / 15° 회전 (12건) | 75.0% / 83.3% | **100% / 100%** |
| 모니터 촬영 (25건) | 76.0% | **80.0%** |
| 문서·코드 탐지율 (양성 193) / 오탐 / 정답 원본 매칭 | 93.3% / 0% / 99.0% | **94.3% / 0% / 100%** |
| 반출 시나리오 240건 정책표 일치 — 단계 점수 v0.3 (기본) | 78.8% (8주차 UI 커밋 측정) | **82.5%** (차단 대상 통과 0건, 무관 오탐 5.1%) |
| 반출 시나리오 240건 정책표 일치 — 가중합 v0.2 | 80.0% (7주차) | **81.7%** (차단 대상 통과 0건) |
| 평균 판정 시간 (240건) | 1.08s | 캐시 끔 1.20s → **캐시 켬 0.93~0.99s** (240건 중 같은 파일 52건) |

### 추가 기능
- **캡처 안 이미지 영역** (`ai/embedded.py`, `config.USE_EMBED_CROP`): 단색 대화방 배경 위에서 가장 큰 사각형 영역(공유된 이미지)을 잘라 CLIP 비교(`"embed"` 키)와 OCR 에 추가. 후보마다 전체 글자·잘라낸 영역 글자로 각각 판정해 강한 쪽 채택 → 말풍선·이름·시각 글자 때문에 '고유 내용 일치'가 낮아지던 문제 해결. 원근 보정 영역이 잡힌 사진(모니터 촬영)은 보정 쪽에서 처리
- **CLIP 회전 ±15°** (`CLIP_TTA_ANGLES`): 살짝 기울인 캡처·촬영
- **글자가 거의 안 읽힌 이미지** (`WEAK_OCR_CLIP_ONLY`): OCR 점수 < `OCR_MIN_CHARS` 인데 CLIP ≥ `CLIP_ONLY_BLOCK_THRESHOLD`(0.95) 면 '고유 내용' 규칙 대신 CLIP 단독 판정 (쓰레기 글자 몇 개 때문에 '다른 문서'로 판단하던 15° 통장 사본). CLIP 이 애매하면 기존 규칙 그대로 — 전부 CLIP 단독으로 바꾸면 메신저 캡처에서 다른 자산이 경고되는 것을 확인
- **글자 겹침 후보** (`similarity.ngram_candidates`, `NGRAM_CANDIDATES`): 벡터 검색(의미)에 안 걸리는 숫자·이름 위주 발췌도 원본을 후보에 추가 (이미지 OCR·문서 파일 모두)
- **표 칸 일치 규칙** (`similarity.cell_match`, `USE_CELL_MATCH`): csv·xlsx 업로드의 칸 값 중 등록 문서 1~2곳에만 있는 값이 5개(`CELL_MATCH_MIN`) 이상·60%(`CELL_MATCH_RATIO`) 이상이면 그 문서의 발췌로 보고 WARNING 이상 (이름 열만 뽑은 투입 인력표). 다른 회사 명부·공개 연락처는 안전 유지
- **같은 파일 결과 캐시** (`USE_RESULT_CACHE`, 새 미탐 대응으로 늘어난 시간 1.08→1.20s 를 상쇄): 파일 SHA-256 + 등록 상태(`chroma_manager.registry_version`)가 같으면 유사도 단계를 재사용하고 리스크 공식만 다시 계산(`pipeline.reassess`). 기밀·공개 양식 등록이 바뀌면 자동 무효, 감사 로그는 건마다 기록. 화면에 '앞 결과 재사용' 표시
- **보안팀 현황 리포트** (`audit_log.report/report_markdown`, API `GET /audit_report?since=&fmt=md`, 관리자 탭 ④): 부서·자산·사용자·채널·날짜별 차단/경고/안전 건수, 같은 사용자가 같은 파일을 반복 시도한 경우, 적용된 강제 규칙. Markdown 다운로드 (집계만, 원문·전체 해시 없음)
- 테스트: `python tests/step14_week8.py` (모델 없이 24개 확인)
- `validate.py events` 수정: 리스크 공식 기본값이 v0.3(stage)으로 바뀐 뒤 'v0.2 (가중합)' 열이 실제로는 기본값(v0.3)으로 계산되던 문제 → v0.2·v0.3 모두 `formula_risk()` 로 명시해서 계산

## 9주차 (2026-10-27) — 7주차 피드백 반영: 문서 속 인감 · 한문 인감 · 임계값 근거 · 시나리오 공개

### 결과
| 항목 | 8주차 | 9주차 |
|---|---:|---:|
| 인감 평가 세트 42건 (`tools/eval_seal.py`) — 양성 16 탐지 / 음성 26 오탐 | 31.2% / 7.7% (인감 기능 없음) | **81.2% / 0%** (test 절반: 75.0% / 0%) |
| └ 문서 속 우리 인감 — 한글 6 / 한문 6 | 1 / 0 | **6 / 3** |
| 이미지 (양성 220 / 음성 53) 탐지 · 차단 · 오탐 | 95.9% · 84.1% · 1.9% | 95.9% · **85.0%** · 1.9% (우리 인감 2건 경고→차단) |
| 반출 시나리오 240건 정책표 일치 (v0.3) | 82.5% | 82.5% (차단 대상 통과 0건) |

### 추가 기능
- **문서 속 인감 검출** (`ai/seal.py`, `config.USE_SEAL`): HSV 빨강 영역 중 정사각형에 가깝고 속이 찬 덩어리를 인감으로 잘라, 붉은 잉크만 남긴 흑백 그림으로 정규화 (아래 깔린 글자·바탕 제거). 붉은 제목·붉은 테두리 상자는 인감으로 보지 않음
- **인감 대조** (`seal.impression_score`): 은행 인감 대조처럼 잉크 모양을 등록 인감과 겹쳐 봄. 원 테두리는 모든 인감에 공통이라 빼고 **회사명이 들어가는 가운데 띠**만 비교 (획 1~2px 허용 F1, 360° 회전 + 좌우 반전 탐색). 글자를 읽지 않으므로 한글·한문 인감 모두 같은 방식 — CLIP 은 모양이 같은 타사 인감과 구별하지 못함(우리 0.957 vs 타사 0.955)
- 등록 이미지 중 인감이 면적 25% 이상인 것(AP-05)을 '인감 자산'으로 자동 인식 (`pipeline._seal_assets`, 등록 상태가 바뀔 때만 재계산)
- 판정: 인감 대조 ≥ `SEAL_MATCH_TH` 이면 그 인감 자산 후보 추가, 강도는 **기존 CLIP 단독 기준 그대로**(새 임계값 없음, 최소 WARNING). 공개 양식(화이트리스트) 규칙보다 우선 — 공개 서식에 찍힌 우리 인감도 유출. 인감 단독 이미지인데 대조가 안 맞으면 인감 자산 후보는 ALLOW (한문 타사 인감은 OCR 회사명 규칙이 못 읽음)
- **`SEAL_MATCH_TH` = 0.83 근거**: 두 데이터셋의 **calib 음성** 이미지 속 인감 대조 점수 최댓값(0.807, 타사 인감 15° 회전) + 0.02. 결과를 보고 고른 값이 아니고 test 절반으로만 성능 확인 (`tools/eval_seal.py` 가 매번 다시 계산해 출력)
- **인감 평가 세트** (`data_gen/gen_seal_eval.py` → `dataset_hanbit/seal_eval/`): 한문 법인 인감 AP-11(株式會社 韓光技術 代表理事印, 이 평가에서만 등록) + 공개 서식 6종에 우리/타사 × 한글/한문 인감을 곱하기 합성으로 찍은 문서 24건, 인감 단독 변형 6건, 인감 없는 서식·붉은 글씨 서식 12건. 서식 단위로 calib/test 구분
- **임계값 근거 분석** (`tools/threshold_evidence.py` → `docs/임계값_근거_분석.md`, 모델 없이 실행): (A) 단계 점수 경계 2·4 는 정책표 9칸을 맞추는 유일한 정수 쌍 (B) τ_high 를 calib/test 따로 계산해 비교 (C) ambiguous_x 0.3~0.7 에서 test 일치율 변동 0.8%p
- **반출 시나리오 공개 문서** (`tools/scenario_report.py` → `dataset_hanbit/scenarios/README.md`): 만든 방법·열 설명·정답 규칙·구성 표·현재 결과 자동 생성
- 테스트: `python tests/step15_week9.py` (모델 없이 15개)

### 한계
- 문서 속 **한문 인감 3/6**: JPEG 압축·축소로 가는 획이 뭉개지면 대조 점수가 떨어짐 (0.48·0.77). 기준값을 낮추면 타사 인감 단독 이미지(0.80)가 걸리므로 낮추지 않음
- 인감 평가 세트는 직접 만든 합성 서식이라 실제 스캔 문서(번짐·이중 날인)로 추가 확인 필요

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
