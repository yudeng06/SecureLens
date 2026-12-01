"""
SecureLens 전역 설정 파일
- 모델 이름, 경로, 가중치, 위험도 임계값 등 '바꿀 수 있는 값'은 전부 여기에 모아둔다.
- 다른 모듈은 이 파일의 값을 import해서만 사용한다. (코드 곳곳에 숫자를 하드코딩하지 않음)
"""
import platform
import shutil
from pathlib import Path

IS_WINDOWS = platform.system() == "Windows"

# ──────────────────────────────────────────────
# 1. 경로
# ──────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent
DATASET_DIR = BASE_DIR / "dataset"
CONFIDENTIAL_DIR = DATASET_DIR / "confidential"   # 관리자가 등록한 기밀 원본 이미지 사본
TEST_DIR = DATASET_DIR / "test"                   # 변형(우회 공격) 테스트 이미지
CHROMA_DIR = BASE_DIR / "database" / "chroma_db"  # ChromaDB 영구 저장 폴더

for _d in (CONFIDENTIAL_DIR, TEST_DIR, CHROMA_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# ──────────────────────────────────────────────
# 2. CLIP (Python 내부에서 실행 - Ollama 아님)
# ──────────────────────────────────────────────
CLIP_MODEL_NAME = "ViT-B-32-quickgelu"   # openai 가중치는 QuickGELU 구조로 로드해야 정확함
CLIP_PRETRAINED = "openai"          # open_clip.list_pretrained() 참고
DEVICE = "cpu"                      # GPU가 있으면 "cuda"

# 회전 우회 대응: 업로드 이미지를 여러 각도로 돌려 임베딩한 뒤 가장 높은 유사도를 사용
# (Test-Time Augmentation). 끄면 업로드 이미지 그대로 1번만 비교한다.
CLIP_ROTATION_TTA = True
CLIP_TTA_ANGLES = [0, 15, -15, 45, -45, 90, -90, 180]   # ±15 는 8주차 추가 (살짝 기울인 촬영·회전)
CLIP_TTA_MIRROR = True              # 좌우 반전 이미지도 함께 임베딩 (반전 캡처 우회 대응, 키 "mirror")

# ──────────────────────────────────────────────
# 3. OCR (Tesseract - Python 내부에서 실행)
# ──────────────────────────────────────────────
# Windows: 기본 설치 경로 / macOS·Linux: PATH에서 찾음 (brew install tesseract tesseract-lang)
TESSERACT_CMD = (r"C:\Program Files\Tesseract-OCR\tesseract.exe" if IS_WINDOWS
                 else shutil.which("tesseract") or "tesseract")
OCR_LANG = "kor+eng"
OCR_MAX_SIDE = 2400                 # OCR 전에 긴 변을 이 크기로 축소 (CPU 속도용)
# 0°에서 글자가 거의 안 읽히면 아래 각도들로 다시 시도 (회전 이미지 대응)
# ±15°·±30° 는 2026-10-05 추가: 살짝 기울인 캡처(15° 회전)가 OCR 실패 → CLIP 단독 판정으로 넘어가던 문제
OCR_RETRY_ANGLES = [-15, 15, 90, -90, 180]   # 10주차 OCR 경량화: 9각(±30·±45 포함) → 5각. calib 에서 OCR 시간 86%, 내용 보존 −0.002 (tools/ocr_speed.py)
OCR_MIN_CHARS = 60                  # 신뢰도 가중 글자 수가 이보다 적으면 "읽기 실패"로 보고 재시도
OCR_RETRY_GAMMA = 3.0               # 밝기 과다(글자 흐림) 이미지 재시도 시 감마 보정값 (>1 이면 어둡게)
OCR_MIN_CONF = 50                  # Tesseract 단어 신뢰도(0~100) 이 값 미만은 버림
OCR_EMPTY_THRESHOLD = 10            # 최종 텍스트가 이보다 짧으면 "OCR 결과 없음" 처리
# 글자 품질: 문자(한글·영문) 중 '단어처럼 이어진 글자'(한글 2자+·영문 4자+)의 비율.
# 좌우 반전·90° 회전 이미지는 0°에서도 "fic HW Rl loly" 같은 쓰레기 글자가 신뢰도 50 이상으로 읽혀
# 재시도를 건너뛰던 문제(2026-10-06) → 품질이 이 값보다 낮으면 재시도하고, 각도 선택도 '글자 수 × 품질'로 한다.
OCR_MIN_QUALITY = 0.5
OCR_WORKERS = 4                     # OCR 재시도 동시 실행 수 (7주차 속도 개선, 1 이면 한 개씩)
OCR_TRY_MIRROR = True               # 재시도 후보에 좌우 반전 이미지 포함 (반전 캡처 우회 대응)

# ──────────────────────────────────────────────
# 4. Text Embedding (OCR 텍스트 → 벡터)
# ──────────────────────────────────────────────
# all-MiniLM-L6-v2 는 영어 전용이라 한국어 문서에 약함 → 다국어 모델 사용
TEXT_EMBEDDING_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

# OCR 유사도 = 의미(임베딩) 유사도 × W + 글자 n-gram 포함률 × (1-W)
#  - 임베딩: 내용이 비슷한지 (OCR 오타에 강함)
#  - n-gram 포함률: 업로드 이미지의 글자가 원본에 얼마나 '그대로' 들어있는지 (크롭에 강함)
#  ※ 실측(step9): 무관한 한국어 문서끼리도 임베딩 코사인이 0.8 가까이 나옴 (점심메뉴 vs 회의록 = 0.81)
#     반면 n-gram 포함률은 무관 문서 0.0~0.03 / 실제 유출 0.4~0.9 로 변별력이 높음 → n-gram 비중을 높게
OCR_EMBED_WEIGHT = 0.3
CHAR_NGRAM = 3
# OCR n-gram 도 문서 경로처럼 1/sqrt(문서 빈도) 가중 → 빈 결재 양식처럼 '양식 문구만 같은' 이미지의 OCR 점수 감소

# ──────────────────────────────────────────────
# 4-1. 문서 파일 (Word / Excel / PDF / 소스코드) 텍스트 탐지
# ──────────────────────────────────────────────
# 이미지가 아닌 첨부파일은 파일 안의 텍스트를 직접 추출해서 OCR 유사도와 같은 방식으로 비교한다.
#   문서 유사도 = 임베딩 코사인 × W + 글자 n-gram 포함률 × (1-W)
# ※ 실측(step10): 변형 문서 0.96~1.00 / 무관 문서 0.05~0.27
DOC_EMBED_WEIGHT = 0.3
# n-gram 은 1/sqrt(문서 빈도) 로 가중 (similarity.ngram_containment) → 양식·문법 공통 조각의 영향 감소
# 문서 경로 WARNING 임계값: 가중 후 점수가 전체적으로 낮아지므로 별도 값 사용
#   실측(dataset_hanbit, 2026-10-05): 무관 문서 최대 0.64 (가중 전 0.72) → 0.65 에서 탐지율 유지·오탐 0%
DOC_WARNING_THRESHOLD = 0.65

# 의미(semantic) 보조 판정: 의역·형식 변환처럼 글자는 달라졌지만 내용이 같은 유출 대응 (2026-10-06)
#  - 위 MiniLM 은 무관 문서끼리도 0.8 이 나와 의역(평균 0.74)과 구분이 안 됨
#  - multilingual-e5-small 은 hard 변형(의역·번역·이식·JSON 변환)의 정답 원본을 100% 1순위로 찾음
#  - 실측: 무관 문서 최대 0.951 → 0.955 이상이면 WARNING (calib·test 모두 오탐 0%), 의미 근거만으로는 BLOCK 하지 않음
USE_SEMANTIC = True
SEMANTIC_EMBEDDING_MODEL = "intfloat/multilingual-e5-small"
SEMANTIC_PREFIX = "query: "          # e5 모델 규칙: 대칭 비교는 양쪽 모두 "query: " 접두어
SEMANTIC_WARNING_THRESHOLD = 0.955
CODE_EXTENSIONS = [".py", ".java", ".js", ".ts", ".c", ".cpp", ".h", ".cs", ".go", ".kt", ".sql"]
TEXT_EXTENSIONS = [".txt", ".md", ".csv", ".json"]
DOC_UPLOAD_TYPES = ["docx", "xlsx", "pdf"] + [e[1:] for e in CODE_EXTENSIONS + TEXT_EXTENSIONS]

# ──────────────────────────────────────────────
# 5. 최종 유사도 가중치
# ──────────────────────────────────────────────
CLIP_WEIGHT = 0.7
OCR_WEIGHT = 0.3
# OCR 결과가 없으면 CLIP 유사도만으로 판단 (similarity.py 참고)

# ──────────────────────────────────────────────
# 6. 위험도 정책 (임계값만 바꾸면 정책이 바뀜)
# ──────────────────────────────────────────────
BLOCK_THRESHOLD = 0.85            # 문서 파일 경로 BLOCK
WARNING_THRESHOLD = 0.70          # 이미지(CLIP+OCR) 경로 WARNING (문서 경로는 DOC_WARNING_THRESHOLD)

# 이미지 경로 (dataset_hanbit 실측으로 보정, 2026-10-05 / 근거: README_PoC.md "6주차 개선")
#  - 글자 증거가 있는(CLIP+OCR) 경우: OCR 가중 n-gram 으로 양식 오탐이 줄어 BLOCK 을 0.80 으로 낮춰도 음성 BLOCK 이 늘지 않음
#  - 글자 증거가 없는(CLIP 단독) 경우: 무관 사진·빈 종이도 0.70~0.74 가 나오므로 별도 임계값.
#    0.95 이상(거의 동일한 이미지)일 때만 BLOCK, 그 외는 관리자 승인(WARNING)으로 보냄
IMAGE_BLOCK_THRESHOLD = 0.80
CLIP_ONLY_WARNING_THRESHOLD = 0.78
CLIP_ONLY_BLOCK_THRESHOLD = 0.95

# 글자 근거 규칙 (2026-10-06, 이미지 경로)
#  업로드 이미지의 글자가 '제대로' 읽혔을 때(품질 ≥ OCR_MIN_QUALITY, 3-gram ≥ IMAGE_TEXT_MIN_NGRAMS)
#  ① 후보와 겹치는 글자 중 '그 문서에만 있는 내용'(문서 빈도 1, 공개 양식 제외)이 IMAGE_MIN_UNIQUE 미만
#     → 모양이 비슷해도 다른 문서(빈 양식·같은 템플릿의 다른 문서)로 보고 ALLOW
#  ② 후보 쪽에 글자가 없으면 모양(CLIP)만으로는 판정하지 않음 (CLIP_ONLY_BLOCK 이상일 때만 WARNING)
#  값은 dataset_hanbit calib 세트로 정함 (README_PoC.md "6주차 개선 2")
IMAGE_TEXT_MIN_NGRAMS = 10
IMAGE_MIN_UNIQUE = 0.04

# 공개 양식 화이트리스트: 회사 표준 빈 양식·공개 자료를 등록하면, 그 글자는 '모든 문서에 공통인 글자'로 취급
# (문서 빈도에 WHITELIST_DF 를 더함 → 가중치↓, 고유 내용에서 제외). 설계안의 '공개 자료 화이트리스트' 구현
WHITELIST_DF = 10
# 업로드 글자의 이 비율 이상이 공개 양식에 들어 있으면 공개 양식 자체(빈 양식)로 보고 ALLOW
#  실측: 기밀 변형본은 최대 0.15(문서)/0.32(이미지), 빈 양식은 0.70~1.0
PUBLIC_COVERAGE_ALLOW = 0.6

# 회사명 불일치 규칙 (7주차, 이미지 경로) — 남은 이미지 오탐 5건이 전부 '타사 인감'(도장 모양·문구 동일, 회사명만 다름)
#  등록 자산의 글자가 짧고(인감·로고류) 우리 회사명이 들어 있는데, 업로드 글자에는 회사 표기(주식회사·대표이사 등)만 있고
#  우리 회사명 조각(2글자)이 하나도 없으면 다른 회사의 인감·로고로 보고 ALLOW
#  ※ OCR 이 첫 글자를 자주 놓쳐("식회사론전자") 회사명은 2글자 조각 단위로 비교
COMPANY_NAMES = ["한빛테크", "Hanbit"]
COMPANY_MARKERS = r"주식회사|식회사|㈜|\(주\)|대표이사|Co\.|Ltd"
SHORT_ASSET_MAX_CHARS = 60          # 등록 OCR 글자 수가 이 이하인 자산(인감·로고·명판)에만 적용

POLICY_MESSAGES = {
    # 주제 2 요구사항 (다): 위험 기준치 초과 시 즉시 차단 안내 문구 + 보안팀 감사 로그 (backend/audit_log.py)
    "BLOCK": "요청하신 내용은 사내 핵심 기밀로 분류된 자료입니다. 외부 전송이 차단되었으며 보안팀 감사 로그에 기록되었습니다.",
    "WARNING": "기밀정보와 유사한 자료가 탐지되었습니다. 관리자 승인이 필요합니다.",
    "ALLOW": "기밀정보와의 유사성이 낮습니다.",
}
RISK_LEVELS = {"BLOCK": "HIGH", "WARNING": "MEDIUM", "ALLOW": "LOW"}

SECURITY_LEVELS = ["1급 기밀", "2급 기밀", "3급 기밀"]

# ──────────────────────────────────────────────
# 7. ChromaDB
# ──────────────────────────────────────────────
CHROMA_IMAGE_COLLECTION = "confidential_images"   # CLIP 이미지 벡터
CHROMA_TEXT_COLLECTION = "confidential_texts"     # OCR 텍스트 벡터
CHROMA_DOC_COLLECTION = "confidential_docs"       # 문서 파일(Word/PDF/코드) 텍스트 벡터
CHROMA_SEM_COLLECTION = "confidential_docs_sem"   # 문서 파일 의미 벡터 (multilingual-e5, 의역 대응)
CHROMA_PUBLIC_COLLECTION = "public_whitelist"     # 공개 양식·공개 자료 (기밀 아님, 문서 빈도 보정용)
SEARCH_TOP_K = 3

# ──────────────────────────────────────────────
# 8. 변형(우회 공격) 강도 - 시연 결과 조절용
# ──────────────────────────────────────────────
TRANSFORM_PARAMS = {
    "rotation_angle": 45,         # 회전 각도
    "crop_ratio": 0.6,            # 원본의 몇 %를 남길지 (가로/세로 각각, 중앙 기준)
    "watermark_text": "INTERNAL COPY",
    "watermark_opacity": 90,      # 0~255
    "brightness_factor": 1.5,     # 1.0 = 원본
    "noise_sigma": 15,            # 가우시안 노이즈 표준편차 (0~255 스케일)
}
# 워터마크·음성 테스트 이미지용 한글 폰트 (Windows: 맑은 고딕 / macOS: Apple SD 산돌고딕 Neo)
KOREAN_FONT_PATH = (r"C:\Windows\Fonts\malgun.ttf" if IS_WINDOWS
                    else "/System/Library/Fonts/AppleSDGothicNeo.ttc")

# ──────────────────────────────────────────────
# 9. Ollama (별도 프로세스, HTTP API) - LLM 설명 생성용
# ──────────────────────────────────────────────
OLLAMA_HOST = "http://localhost:11434"
OLLAMA_MODEL = "llama3"
OLLAMA_TIMEOUT = 120

# ──────────────────────────────────────────────
# 10. 리스크 스코어 (6주차: 김유정 설계 공식 연결, backend/risk_engine.py)
# ──────────────────────────────────────────────
# R = 100 × M × S × (0.50·L + 0.25·P + 0.25·T),  R < 30 안전 / 30~50 경고 / ≥ 50 차단 (+ 강제 규칙)
# 공식 구현은 저장소의 `위험도 계산 공식/risk_scorer.py` 를 그대로 사용 (가중치·임계값·규칙도 그 파일의 RiskConfig)
USE_RISK_SCORER = True
RISK_SCORER_PATH = BASE_DIR.parent / "위험도 계산 공식" / "risk_scorer.py"
ASSET_METADATA_PATH = BASE_DIR / "dataset_hanbit" / "policy" / "confidential_assets_metadata.json"
USERS_PATH = BASE_DIR / "dataset_hanbit" / "policy" / "users.csv"
# 화면에서 새로 등록한 문서(정책 메타데이터 없음)의 등급 매핑
SECURITY_LEVEL_TO_CONFIDENTIALITY = {"1급 기밀": "극비", "2급 기밀": "기밀", "3급 기밀": "대외비"}
# 모델별 유사도 보정 구간 τ = (τ_low, τ_high)  — dataset_hanbit calib 세트 기준 (2026-10-06)
#  설계안 7장 calibrate_tau()(τ_low = 음성 99백분위)를 원시 CLIP·OCR 에 그대로 쓰면 타사 인감·빈 양식 때문에
#  "양성/음성 분리 안 됨" 경고가 남 (CLIP 0.964 > 0.870). 이런 음성은 유사도 단계 규칙이 이미 걸러내므로
#  τ_low = 규칙을 통과하는 기준선(=WARNING 임계값), τ_high = 그 기준을 넘은 calib 양성 점수의 20백분위 로 정함.
#  이미지는 CLIP·OCR 을 합친 최종 유사도 하나로 M 을 계산 (원시 CLIP·OCR 각각은 분리력이 없어 noisy-OR 이득이 없음)
RISK_TAU = {
    "image-final": (0.70, 0.814),      # CLIP×0.7 + OCR×0.3 (calib 양성 110건)
    "CLIP-only": (0.78, 0.95),         # 글자 근거 없는 이미지 (calib 양성 1건뿐 → 상한은 CLIP_ONLY_BLOCK 값 사용)
    "text-embed": (0.65, 0.829),       # 문서 유사도 (calib 양성 70건)
    "code-embed": (0.65, 0.939),       # 코드 (calib 양성 14건)
    "semantic-embed": (0.955, 0.976),  # 의미 유사도 e5 (calib 양성 81건)
}

# ──────────────────────────────────────────────
# 11. 감사 로그 · 관리자 정책 설정 (7주차)
# ──────────────────────────────────────────────
# 실행할 때마다 쌓이는 파일이라 git 으로 관리하지 않는다 (.gitignore: SecureLens_setup/runtime/)
RUNTIME_DIR = BASE_DIR / "runtime"
# 판정 1건 = JSON 1줄. 파일 내용·추출 텍스트는 남기지 않고 해시·판정 근거(R 분해)만 기록 (로그를 통한 2차 유출 방지)
AUDIT_LOG_ENABLED = True
AUDIT_LOG_PATH = RUNTIME_DIR / "audit_log.jsonl"
# 관리자 화면에서 바꾼 리스크 공식 설정 (RiskConfig 필드 덮어쓰기). 파일을 지우면 risk_scorer.py 기본값으로 돌아감
POLICY_SETTINGS_PATH = RUNTIME_DIR / "policy_settings.json"

# ──────────────────────────────────────────────
# 12. 로그인 · 화면 권한 (8주차, backend/auth.py)
# ──────────────────────────────────────────────
# 이 부서 소속이면 관리자 화면, 그 외 직원은 업로드 검사 화면만 (부서 이름을 추가·변경하면 바로 반영)
ADMIN_DEPARTMENTS = ["정보보호팀"]
# users.csv 의 password_hash 열 (pbkdf2-sha256). 시연용 평문 비밀번호 목록은 DEMO_ACCOUNTS_PATH
#  비밀번호 생성·갱신: python tools/set_user_passwords.py  (data_gen/build.py 로 users.csv 를 다시 만들면 다시 실행)
PASSWORD_HASH_ITERATIONS = 100_000
DEMO_ACCOUNTS_PATH = BASE_DIR / "dataset_hanbit" / "policy" / "demo_accounts.csv"

# ──────────────────────────────────────────────
# 모니터 촬영 원근 보정 (7주차, ai/rectify.py)
# ──────────────────────────────────────────────
#  밝은 문서 영역이 사진의 이 비율 범위일 때만 보정 (거의 전체면 일반 캡처로 보고 건너뜀)
USE_RECTIFY = True
RECTIFY_MIN_AREA = 0.25
RECTIFY_MAX_AREA = 0.93
#  속도 개선: 0° 원본 OCR 이 충분히 읽히면(회전·반전·촬영본이 아님) CLIP 회전·반전 TTA 생략
SKIP_TTA_IF_UPRIGHT = True

# ──────────────────────────────────────────────
# 개인정보·거래처 1건 발췌 대응 (7주차): 고유 식별값 일치 규칙
# ──────────────────────────────────────────────
#  "1명 정보만 문장으로 옮겨 보내기"는 글자 비교로는 원본(수백 명 명부) 대비 비율이 너무 작아 놓친다.
#  → 업로드 글자에서 전화번호·이메일·주민번호·계좌·사업자번호·사번/회원ID 같은 '식별값'을 뽑아,
#    등록 문서 1~2곳에만 있는 식별값이 ID_MATCH_MIN 개 이상 그대로 나오면 그 문서의 발췌로 보고 WARNING 이상.
USE_ID_MATCH = True
ID_MATCH_MIN = 2
ID_MAX_DOCS = 2                     # 이보다 많은 문서에 있는 식별값은 '흔한 값'으로 제외
IDENTIFIER_PATTERNS = [
    r"\d{6}-[1-4]\d{6}",                       # 주민등록번호
    r"01[016789]-\d{3,4}-\d{4}",               # 휴대폰
    r"[A-Za-z0-9._%+-]+@[\w.-]+\.[A-Za-z]+",    # 이메일
    r"\d{3}-\d{2}-\d{5}",                      # 사업자등록번호
    r"\d{3}-\d{4,6}-\d{2,6}(?:-\d{2,6})?",     # 계좌번호 (날짜 2026-09-01 은 제외되는 형태)
    r"[A-Za-z]{2,}\d{5,}",                     # 사번·회원ID (HB2025076, hbm101099)
    r"[A-Z]{2,}-\d{4}-\d{3,5}",                # 접수·관리 번호 (CS-2609-0071)
]

# ──────────────────────────────────────────────
# 같은 파일 판정 결과 캐시 (8주차 속도 개선)
# ──────────────────────────────────────────────
#  같은 파일(SHA-256 같음)이 다시 올라오면 유사도 단계(OCR·CLIP·n-gram)는 앞 결과를 쓰고 리스크 공식만 다시 계산.
#  기밀·공개 양식 등록이 바뀌면 캐시는 자동으로 무효. 감사 로그는 건마다 남긴다.
USE_RESULT_CACHE = True
RESULT_CACHE_SIZE = 256

# ──────────────────────────────────────────────
# 8주차 미탐 개선 (2026-10-27)
# ──────────────────────────────────────────────
#  ① 메신저·화면 캡처 안의 이미지 영역 잘라 비교 (ai/embedded.py)
USE_EMBED_CROP = True
EMBED_BG_TOL = 28                   # 배경색과 이 값(0~255) 이하 차이면 배경으로 봄
EMBED_BG_UNIFORM = 0.85             # 테두리 픽셀 중 배경색 비율이 이 이상일 때만 (단색 대화방 배경)
EMBED_MIN_AREA = 0.12               # 잘라낼 영역이 캡처의 이 비율 범위일 때만
EMBED_MAX_AREA = 0.85
EMBED_MIN_SOLID = 0.85              # 영역이 사각형으로 꽉 차 있어야 함 (말풍선 글자 덩어리 제외)
#  ② 글자 겹침으로 후보 추가: 의미 벡터 검색에 안 걸리는 표 발췌(숫자·이름만)·캡처도 원본을 후보에 넣는다
NGRAM_CANDIDATES = 3                # 글자 포함률 상위 몇 개 문서를 후보에 추가할지
NGRAM_CANDIDATE_MIN = 0.3           # 이 포함률 이상인 문서만
#  ③ 글자가 거의 안 읽힌 이미지(OCR 점수 < OCR_MIN_CHARS)인데 CLIP ≥ CLIP_ONLY_BLOCK_THRESHOLD 면 '고유 내용' 규칙 대신 CLIP 단독 판정
#     (15° 회전된 통장 사본처럼 쓰레기 글자 몇 개만 읽혀 '다른 문서'로 잘못 판단하던 문제)
WEAK_OCR_CLIP_ONLY = True
#  ④ 표 파일(csv·xlsx) 칸 단위 일치: 이름 열만 뽑는 식의 발췌는 칸 경계에서 글자 조각이 어긋나 n-gram 이 낮다.
#     업로드 표의 칸(2글자 이상, 머리글 제외) 중 등록 문서 1~2곳에만 있는 값이 CELL_MATCH_MIN 개 이상이고
#     CELL_MATCH_RATIO 이상이면 그 문서의 발췌로 보고 WARNING 이상.
USE_CELL_MATCH = True
CELL_MATCH_MIN = 5
CELL_MATCH_RATIO = 0.6
TABULAR_EXTENSIONS = {".csv", ".tsv", ".xlsx"}

# ──────────────────────────────────────────────
# 문서 속 인감 검출 (9주차, ai/seal.py) — 7주차 피드백: 한문 인감·문서 안에 박힌 인감
# ──────────────────────────────────────────────
#  붉은 잉크 덩어리 중 정사각형에 가까운 것을 인감으로 잘라, 등록 인감과 '붉은 잉크만 남긴 그림'끼리 비교.
#  판정 임계값은 새로 정하지 않고 기존 CLIP 단독 기준(CLIP_ONLY_WARNING/BLOCK)을 그대로 쓴다.
#  인감 글자에서 우리 회사명(한글·한문)이 읽히면 '회사명 일치', 다른 회사명이 읽히면 우리 인감이 아님.
USE_SEAL = True
SEAL_MIN_SAT = 70                   # 붉은 잉크로 볼 최소 채도 (0~255)
SEAL_WEAK_SAT = 40                  # 10주차: 확실한 잉크 바로 옆이면 이 채도까지 잉크로 이어 붙임 (흐린·JPEG 인감 획 끊김 보정, 0=끔)
SEAL_MIN_SIDE = 60                  # 인감 후보 최소 크기 (px, 원본 기준)
SEAL_MIN_FILL = 0.55                # 덩어리 바깥선 안쪽이 상자에서 차지하는 비율 (원 ≈ 0.785, 붉은 테두리 상자는 낮음)
SEAL_MAX_PER_IMAGE = 4
SEAL_OCR_LANG = "kor+chi_tra"
SEAL_ASSET_MIN_AREA = 0.25          # 등록 이미지에서 인감이 이 비율 이상이면 '인감 자산'으로 봄
COMPANY_NAMES_HANJA = ["韓光技術", "韓光"]   # 한빛테크 한문 등록 상호 (가상)
SEAL_OCR_ANGLES = [0, -8, 8, -15, 15]   # 문서에 기울여 찍힌 인감 글자 읽기
SEAL_MATCH_TH = 0.85                  # 인영 대조 기준: calib 음성(seal_eval + 기존 데이터셋) 인영 일치도 최댓값 + 0.02 (tools/eval_seal.py 가 계산; 9주차 0.807→0.83, 10주차 흐린 획 보정 후 0.835→0.85)
# 11주차: 잘린 인감 (가운데만 자른 인감은 원 테두리가 끊겨 인감으로 안 잡힘 → CLIP 단독 0.97 로 타사 인감도 차단되던 오탐)
#  업로드 대부분이 붉은 잉크인데 인감 단독으로 안 잡히면, 등록 인감을 같은 비율로 잘라 가운데 띠를 대조한다.
SEAL_PARTIAL_MIN_RED = 0.05         # 업로드에서 붉은 잉크 비율이 이 이상이면 '인감 일부를 자른 이미지'로 봄 (문서 속 인감은 1~2%)
SEAL_PARTIAL_SCALES = (0.5, 0.6, 0.7, 0.8, 0.9, 1.0)   # 등록 인감을 가운데 기준 이 비율로 잘라 비교
SEAL_PARTIAL_MIN_IMP = 0.60         # 이보다 낮으면 가운데 띠가 안 보이는 크롭(모서리 등) → 대조 근거로 쓰지 않음 (판정 유지)

# ──────────────────────────────────────────────
# 도면 일부 대조 (14주차, ai/drawing.py) — 기말 피드백: 기업은 인감보다 도면 유출에 더 민감
# ──────────────────────────────────────────────
#  도면 모서리·일부만 잘라 내보내면 CLIP·OCR 이 약해진다 → SIFT 특징점 + RANSAC 으로 '등록 도면의 일부인가'를 확인.
#  등록 도면끼리 공통인 특징점(테두리·표제란 양식)은 미리 빼고, 짝이 고르게 퍼지고 변환이 자연스러울 때만 인정.
#  기준(DRAWING_MIN_CELLS)은 tools/eval_drawing.py 가 계산: 음성·다른 도면 쪽 최댓값 + 2 (2026-12-02: 5 → 7)
USE_DRAWING_MATCH = True
DRAWING_NAME_PATTERN = r"도면|배치도|실장도|설계도|회로도|조립도|구성도|DWG"   # 등록 이름에 이 말이 있으면 도면 자산
DRAWING_FEATURES = 4000             # SIFT 특징점 최대 개수
DRAWING_MAX_SIDE = 1600             # 특징점 계산 전 긴 변을 이 크기로 줄임 (px)
DRAWING_GRID = 6                    # 업로드 이미지를 6×6 칸으로 나눠 짝이 몇 칸에 퍼졌는지 셈
DRAWING_MIN_CELLS = 7               # 짝이 2개 이상 있는 칸이 이 수 이상이어야 '도면 일부 일치'
DRAWING_MAX_ANISO = 1.6             # 가로·세로 배율 차이 한도 (잘라내기·확대·회전 수준만 인정)
DRAWING_MAX_PERSPECTIVE = 2e-3      # 원근 왜곡 한도
