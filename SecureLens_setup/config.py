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
CLIP_TTA_ANGLES = [0, 45, -45, 90, -90, 180]

# ──────────────────────────────────────────────
# 3. OCR (Tesseract - Python 내부에서 실행)
# ──────────────────────────────────────────────
# Windows: 기본 설치 경로 / macOS·Linux: PATH에서 찾음 (brew install tesseract tesseract-lang)
TESSERACT_CMD = (r"C:\Program Files\Tesseract-OCR\tesseract.exe" if IS_WINDOWS
                 else shutil.which("tesseract") or "tesseract")
OCR_LANG = "kor+eng"
OCR_MAX_SIDE = 2400                 # OCR 전에 긴 변을 이 크기로 축소 (CPU 속도용)
# 0°에서 글자가 거의 안 읽히면 아래 각도들로 다시 시도 (회전 이미지 대응)
OCR_RETRY_ANGLES = [-45, 45, 90, -90, 180]
OCR_MIN_CHARS = 60                  # 신뢰도 가중 글자 수가 이보다 적으면 "읽기 실패"로 보고 재시도
OCR_RETRY_GAMMA = 3.0               # 밝기 과다(글자 흐림) 이미지 재시도 시 감마 보정값 (>1 이면 어둡게)
OCR_MIN_CONF = 50                  # Tesseract 단어 신뢰도(0~100) 이 값 미만은 버림
OCR_EMPTY_THRESHOLD = 10            # 최종 텍스트가 이보다 짧으면 "OCR 결과 없음" 처리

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

# ──────────────────────────────────────────────
# 4-1. 문서 파일 (Word / PDF / 소스코드) 텍스트 탐지
# ──────────────────────────────────────────────
# 이미지가 아닌 첨부파일은 파일 안의 텍스트를 직접 추출해서 OCR 유사도와 같은 방식으로 비교한다.
#   문서 유사도 = 임베딩 코사인 × W + 글자 n-gram 포함률 × (1-W)
# ※ 실측(step10): 변형 문서 0.96~1.00 / 무관 문서 0.05~0.27
DOC_EMBED_WEIGHT = 0.3
CODE_EXTENSIONS = [".py", ".java", ".js", ".ts", ".c", ".cpp", ".h", ".cs", ".go", ".kt", ".sql"]
TEXT_EXTENSIONS = [".txt", ".md", ".csv", ".json"]
DOC_UPLOAD_TYPES = ["docx", "pdf"] + [e[1:] for e in CODE_EXTENSIONS + TEXT_EXTENSIONS]

# ──────────────────────────────────────────────
# 5. 최종 유사도 가중치
# ──────────────────────────────────────────────
CLIP_WEIGHT = 0.7
OCR_WEIGHT = 0.3
# OCR 결과가 없으면 CLIP 유사도만으로 판단 (similarity.py 참고)

# ──────────────────────────────────────────────
# 6. 위험도 정책 (임계값만 바꾸면 정책이 바뀜)
# ──────────────────────────────────────────────
BLOCK_THRESHOLD = 0.85
WARNING_THRESHOLD = 0.70

POLICY_MESSAGES = {
    "BLOCK": "기밀정보 유출 위험이 높아 업로드가 차단되었습니다.",
    "WARNING": "기밀정보와 유사한 이미지가 탐지되었습니다. 관리자 승인이 필요합니다.",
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
