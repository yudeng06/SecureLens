"""19단계: 14주차 테스트 — 도면 일부 대조 (ai/drawing.py, 기말 피드백 '도면 유출')
실행: python tests/step19_week14.py          (도면 판별·특징점 대조, 모델 없이 수십 초)
      python tests/step19_week14.py --full   (+ 전체 파이프라인: 놓치던 PCB 배치도 모서리 25% 크롭이 경고 이상, 모델 로딩 필요)
- --full 은 임시 DB·임시 감사 로그를 쓴다 (database/chroma_db · runtime 로그는 건드리지 않음).
"""
import _path  # noqa: F401

import sys
import tempfile
from pathlib import Path

from PIL import Image

import config
from ai import drawing

ROOT = Path(config.BASE_DIR)
DS = ROOT / "dataset_hanbit"
REG = DS / "registry"
results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(f"{'✅' if ok else '❌'} {name}" + (f"   ({detail})" if detail else ""))


# ── 1. 도면 자산 판별 (등록 이름 기준) ──
check("배치도 · 실장도 · 도면 · 구성도 → 도면", all(drawing.is_drawing(n) for n in
      ("HBS-320 메인 PCB 부품 배치도", "GPU 서버 랙 실장도", "특허 출원 도면", "제안 시스템 아키텍처 구성도")))
check("품의서 · 인감 · 통장 사본 → 도면 아님", not any(drawing.is_drawing(n) for n in
      ("금형 외주 계약 품의서", "법인 인감 이미지", "거래처 통장 사본", "새벽별 사업 구상도")))

# ── 2. 특징점 대조 (공통 양식 제외) ──
files = {"PR-09": REG / "3_proposal/PR-09_hbs320_pcb_layout.png",
         "AP-10": REG / "4_approval/AP-10_gpu_rack_elevation.png",
         "BP-05": REG / "1_business_plan/BP-05_icn_center_phase2_layout.png"}
raw = {k: drawing.features(Image.open(p)) for k, p in files.items()}
refs = drawing.remove_common(raw)
check("같은 회사 도면끼리 공통 양식 특징점이 빠짐", all(r["n_common"] > 0 for r in refs.values()),
      ", ".join(f"{k} {r['n_common']}점" for k, r in refs.items()))

q = DS / "queries/positive/PR-09/PR-09__crop_corner25.png"     # 11-10 평가에서 유일하게 놓친 도면 변형
aid, m = drawing.best_match(Image.open(q), refs)
check("놓쳤던 PCB 배치도 모서리 25% → PR-09 로 대조", aid == "PR-09" and m["plausible"]
      and m["cells"] >= config.DRAWING_MIN_CELLS, f"{aid} · {m['inliers']}점 · {m['cells']}칸")

neg = DS / "queries/negative/hard/neg_center_visitor_map.png"     # 설비 배치도와 같은 센터 이름·비슷한 선 그림
aid, m = drawing.best_match(Image.open(neg), refs)
check("공개 방문객 안내도 → 도면 일부로 보지 않음", not (m["plausible"] and m["cells"] >= config.DRAWING_MIN_CELLS),
      f"최고 {aid} · {m['inliers']}점 · {m['cells']}칸")

blank = Image.new("RGB", (800, 600), "white")
aid, m = drawing.best_match(blank, refs)
check("빈 이미지 → 대조 없음", m["inliers"] == 0)
check("등록 도면이 없으면 대조 생략", drawing.best_match(blank, {})[0] is None)

# ── 3. 전체 파이프라인 (--full) ──
if "--full" in sys.argv:
    tmp = Path(tempfile.mkdtemp(prefix="securelens_step19_"))
    config.CHROMA_DIR, config.CONFIDENTIAL_DIR = tmp / "chroma", tmp / "confidential"
    config.CONFIDENTIAL_DIR.mkdir(parents=True)
    config.AUDIT_LOG_PATH, config.POLICY_SETTINGS_PATH = tmp / "audit.jsonl", tmp / "policy.json"
    from backend import pipeline

    for k, title in (("PR-09", "HBS-320 메인 PCB 부품 배치도"), ("AP-10", "GPU 서버 랙 실장도"),
                     ("BP-05", "이천센터 2단계 자동화 설비 배치도")):
        pipeline.register_document(Image.open(files[k]).convert("RGB"), k, title, "1급 기밀", files[k].name)
    r = pipeline.detect(Image.open(q).convert("RGB"))
    check("파이프라인: PCB 배치도 모서리 25% → 경고 이상 · PR-09", r["similarity_decision"] in ("WARNING", "BLOCK")
          and r["matched_metadata"]["document_id"] == "PR-09", f"{r['similarity_decision']} · {r['score_method'][-60:]}")
    r = pipeline.detect(Image.open(neg).convert("RGB"))
    check("파이프라인: 공개 방문객 안내도 → 안전", r["similarity_decision"] == "ALLOW", r["similarity_decision"])
    config.USE_DRAWING_MATCH = False
    r = pipeline.detect(Image.open(q).convert("RGB"))
    check("도면 대조를 끄면 예전처럼 놓침 (기능 효과 확인)", r["similarity_decision"] == "ALLOW", r["similarity_decision"])

print(f"\n{sum(results)}/{len(results)} 통과")
sys.exit(0 if all(results) else 1)
