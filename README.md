# SecureLens — 변형 우회 기밀유출 탐지

기밀 문서를 회전·크롭·워터마크·캡처·의역 등으로 바꿔서 내보내려 해도 등록된 원본과 비교해 찾아내고,
리스크 공식(R = 100·M·S·(0.5L + 0.25P + 0.25T))으로 안전 / 경고 / 차단을 판정하는 PoC입니다.

> 모든 데이터는 테스트용 가상 문서(가상 회사 "한빛테크")입니다. 실제 회사 기밀정보는 사용하지 않습니다.

자세한 설명·실행 방법·실측 결과는 **[SecureLens_setup/README_PoC.md](SecureLens_setup/README_PoC.md)** 를 보세요.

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
    ├── tests/                 단계별 확인 스크립트 step3 ~ step13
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

```powershell
cd SecureLens_setup
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt     # + Tesseract(kor), Ollama(선택) 별도 설치
python tools/demo_setup.py --reset  # 시연용 자산 등록 (약 3분)
python -m streamlit run frontend/app.py
```

로그인: 사번 + 비밀번호 (시연용 목록 `SecureLens_setup/dataset_hanbit/policy/demo_accounts.csv`).
**정보보호팀** 계정은 관리자 화면, 그 외 직원은 업로드 검사 화면만 열립니다 (`config.ADMIN_DEPARTMENTS` 에서 변경).
