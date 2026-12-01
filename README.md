# SecureLens — 임베딩 기반 변형 우회 탐지 및 기밀 유출 차단 시스템

> 한성대학교 융합보안학과 프리캡스톤(2026) · **(주)소만사 기업 연계 과제 주제 2**
> 「임베딩 기반 사내 핵심 기밀 데이터 유출 차단 및 리스크 평가 시스템」 · v1.0 (2026-11-25 최종발표)

기밀 문서를 **캡처·촬영·회전·크롭·형식 변환**처럼 모양을 바꿔서 내보내려 해도, 회사에 등록된 원본과 임베딩 유사도로 비교해 찾아냅니다.
그리고 **누가 보내는지**(기밀 등급 × 부서·역할 권한)를 더한 리스크 점수로 **안전 / 경고 / 차단**을 판정하고, 이유와 함께 감사 로그에 남깁니다.

> 모든 데이터는 테스트용 가상 문서(가상 회사 "한빛테크")입니다. 실제 회사 기밀정보·개인정보는 사용하지 않습니다.

![직원 업로드 화면 — 엑셀로 바꾼 인사 명부와 모니터 촬영 사진을 함께 올려 둘 다 차단](docs/images/demo_upload.jpg)

<sub>직원(영업1팀) 계정으로 극비 인사 명부를 엑셀로 바꾼 파일과 모니터를 찍은 사진을 함께 올린 화면. 두 파일 모두 차단되고, 리스크 점수 R = 5의 근거(등급 · 권한)가 함께 표시됩니다.</sub>

## 핵심 결과 — 완성 기준 9개 모두 충족

개선할 점은 끝이 없기 때문에 "여기까지면 완성"이라는 기준을 먼저 숫자로 정하고 측정했습니다.

| 지표 | 완성 기준 | v1.0 결과 |
|---|---:|---:|
| 이미지 탐지율 (변형 이미지) | ≥ 90% | **95.9%** |
| 이미지 오탐률 (무관 이미지) | ≤ 5% | **0%** |
| 문서·코드 탐지율 | ≥ 90% | **94.3%** |
| 문서·코드 오탐률 | ≤ 5% | **0%** |
| 반출 시나리오 240건 — 정책표와 일치 | ≥ 80% | **83.3%** |
| 차단해야 할 것을 통과시킨 건수 | 0건 | **0건** |
| 인감 탐지율 / 오탐률 | ≥ 80% / ≤ 5% | **93.8% / 0%** |
| 평균 판정 시간 (CPU) | ≤ 1.5초 | **약 1초** |

- 평가 데이터: 등록 기밀 자산 43건, 변형본 413건, 무관 파일 91건, 사람·권한·정답 판정이 포함된 반출 시나리오 240건
- 기준값(임계값)은 데이터 절반으로 정하고 나머지 절반으로 확인했습니다.
- 개선 과정: 이미지 오탐률 45.3% → 0%, 정책표 일치율 63.7%(유사도만) → 83.3%(리스크 점수 추가)

> **v1.0 이후 (14주차, 2026-12-02)** — 최종발표 피드백("기업은 도면 유출에 더 민감")을 반영해 **도면 일부 대조**를 추가했습니다.
> 이미지 탐지율 95.9% → **96.4%**(오탐 0% 유지), 기술 도면 변형 63/64 → **64/64**, 도면 일부 평가 135건의 양성 탐지 89.5% → **96.2%**.
> 자세한 내용은 [README_PoC 14주차](SecureLens_setup/README_PoC.md#14주차-2026-12-02--기말-피드백-반영-도면-일부-대조) 절을 보세요.

## 과제 요구사항 대응

| 소만사 과제 요구사항 | SecureLens 구현 | 위치 |
|---|---|---|
| ① Vision 임베딩 벡터 스토리지 | CLIP ViT-B/32 이미지 벡터 + OCR·문서 텍스트 벡터를 ChromaDB에 저장 | `ai/`, `database/` |
| ② 코사인 유사도 · 리스크 스코어링 | 유사도 단계 판정 + 리스크 점수 **R = G + A + 2·(E − U)** | `backend/`, `위험도 계산 공식/` |
| ③ 임베딩 데이터 관리 · 판단 정책 UI | 관리자 화면: 기밀 자산 등록, 정책 설정, 우회 테스트, 감사 로그, 주간 리포트 | `frontend/app.py` |
| ④ 이미지 업로드 테스트 UI | 직원 화면: 이미지·문서 통합 '파일 업로드', 여러 파일 한 번에 검사 | `frontend/app.py`, `backend/upload_router.py` |

## 주요 기능

1. **변형 탐지** — 이미지는 모양(CLIP)과 글자(OCR)를 함께 비교하고, 비스듬히 찍은 화면은 반듯하게 편 뒤, 메신저 캡처는 안의 이미지만 잘라서 비교합니다. 문서(Word·Excel·PDF·코드)는 글자 조각 겹침과 표 칸·사번 같은 고유값으로 비교하고, 의미 비교(다국어 임베딩)는 보조로 씁니다.
2. **인감 대조** — 문서에 찍힌 붉은 원형 인감의 회사명 띠를 펴서 등록 인감과 비교합니다. 회전·흐림·잘림에도 대조하고, 모양이 비슷한 다른 회사 인감은 통과시킵니다.
3. **보내는 사람에 따른 판정** — 같은 파일이라도 기밀 등급(G), 부서·역할 권한 어긋남(A), 캡처·워터마크 제거 같은 숨긴 흔적(E), 애매한 일치(U)로 점수를 계산합니다. 경고 ≥ 2, 차단 ≥ 4는 팀 정책표를 그대로 재현하는 값입니다.
4. **추적** — 판정마다 사용자·부서·점수 분해를 감사 로그에 남기고, 파일 원문 대신 SHA-256 해시만 저장합니다. 주간 보안 리포트로 증감을 봅니다.
5. **설명문 (선택)** — 로컬 LLM(Ollama llama3)은 판정에 관여하지 않고, 왜 막혔는지 관리자용 설명문만 만듭니다.

## 한계와 다음 단계

| 구분 | 아직 못 하는 것 | 다음 버전 |
|---|---|---|
| 형식 | 압축 파일, 한글(hwp)·파워포인트, 문서 속 이미지·스캔 PDF, 암호 걸린 문서 (지금은 "검사 못 함 → 보안팀 확인" 안내) | v2 |
| 변형 | 의역·번역, 코드를 다른 언어로 옮기기 | v2 |
| 데이터 | 가상 회사·합성 인감으로만 평가, 판정 0.5초 목표는 GPU 필요 | v2 |
| 운영 | 메일·메신저·USB 등 실제 반출 경로, 사내 계정·승인 흐름 연동 | v3 |

## 팀

| 이름 | 역할 |
|---|---|
| 김유정 | 리스크 점수 공식 설계·검증 (`위험도 계산 공식/`), 시스템 구성도 |
| 윤은원 | 탐지 시스템 구현 (임베딩·OCR·인감 대조·판정 서버·화면), 평가 데이터셋 |

멘토링: (주)소만사

자세한 설명, 주차별 개선 기록, 실측 결과는 **[SecureLens_setup/README_PoC.md](SecureLens_setup/README_PoC.md)** 를 보세요.

---

## 폴더 지도

```text
SecureLens/
├── README.md                  ← 지금 이 파일 (전체 지도)
├── docs/                      ← 회의·검토용 문서 (코드에서 읽지 않음)
├── 위험도 계산 공식/            ← 리스크 공식 R (김유정 담당)
│   ├── risk_scorer.py         ★ 공식 구현 원본 — 판단 서버가 이 파일을 그대로 불러 씀
│   ├── risk_profile.py        회사별 FN/FP 비용 → 임계값·τ 자동 산정
│   ├── tune_weights.py        정책표에 맞춰 가중치·임계값 격자 탐색
│   ├── analyze_events.py      반출 시나리오 240건 불일치 원인 분석
│   ├── risk_demo.py / compare_perm.py   단독 실행 데모·비교 실험
│   └── *.md / *.xlsx          설계안·실험 결과
└── SecureLens_setup/          ← 탐지 시스템 본체 (모든 명령은 이 폴더에서 실행)
    ├── config.py              모든 설정값 (모델·가중치·임계값·경로)
    ├── ai/                    이미지·텍스트 → 벡터 (CLIP, OCR, 텍스트 임베딩, 문서 파싱, 원근 보정)
    ├── database/              ChromaDB 저장·검색
    ├── backend/               유사도 계산 → 판정 → 리스크 점수 → 감사 로그, FastAPI
    ├── frontend/app.py        Streamlit 시연 화면
    ├── tools/demo_setup.py    시연 준비 (한빛테크 자산을 앱 DB에 등록)
    ├── data_gen/              dataset_hanbit 생성(build.py)·검증(validate.py)
    ├── dataset_hanbit/        6주차~ 메인 실험 데이터 (등록 원본·쿼리·정책·측정 결과)
    ├── dataset/               1~5주차 초기 데이터 (CONF-001~005)
    ├── tests/                 단계별 확인 스크립트 step3 ~ step18
    │   └── sanity/            처음 설치할 때 라이브러리 동작만 확인하던 스크립트
    └── runtime/               (자동 생성, git 제외) 감사 로그·관리자 정책 설정
```

## 한 번의 탐지가 흘러가는 순서

```text
업로드 (Streamlit frontend/app.py 또는 FastAPI backend/main.py)
  → backend/pipeline.py
      → ai/            이미지·문서를 벡터로 변환 (CLIP / OCR / 텍스트 임베딩)
      → database/      ChromaDB에서 비슷한 기밀 원본 검색
      → backend/similarity.py   유사도 계산
      → backend/risk_policy.py  유사도 단계 판정 (BLOCK / WARNING / ALLOW)
  → backend/risk_engine.py  → 위험도 계산 공식/risk_scorer.py   리스크 점수 R (등급·권한·변형 반영)
  → backend/audit_log.py    감사 로그 기록
  → backend/ollama_client.py (선택) 관리자용 설명문 생성 — 판정에는 관여하지 않음
```

## 빠른 시작

Python 3.12 기준입니다. 처음 실행할 때 CLIP(약 600MB)과 텍스트 임베딩 모델을 자동으로 내려받습니다.

**Windows (PowerShell)**

```powershell
cd SecureLens_setup
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt     # + Tesseract(kor), Ollama(선택) 별도 설치
python tools/demo_setup.py --reset  # 시연용 자산 등록 (약 3분)
python -m streamlit run frontend/app.py
```

**macOS**

```bash
brew install tesseract tesseract-lang   # Ollama 설명문을 쓰려면: brew install ollama && ollama pull llama3
cd SecureLens_setup
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python tools/demo_setup.py --reset
python -m streamlit run frontend/app.py
```

브라우저에서 http://localhost:8501 이 열립니다.

로그인: 사번 + 비밀번호 (시연용 목록 `SecureLens_setup/dataset_hanbit/policy/demo_accounts.csv`).
**정보보호팀** 계정은 관리자 화면, 그 외 직원은 업로드 검사 화면만 열립니다 (`config.ADMIN_DEPARTMENTS` 에서 변경).
