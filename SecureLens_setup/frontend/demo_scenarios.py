"""
중간발표 시연 시나리오 (7주차) — dataset_hanbit 의 실제 쿼리 파일을 그대로 쓴다 (결과 조작 없음)
- users: 같은 파일을 여러 사람이 보내는 경우 비교. "허가"/"부분허가"/"비허가" 는 자산 메타데이터의 허용 부서·역할로
  사용자를 자동으로 골라 쓰고, None 은 미식별 사용자
- 시연 전 준비: python tools/demo_setup.py --reset
"""
SCENARIOS = [
    {
        "key": "same_file",
        "title": "① 같은 파일, 다른 사람 — 권한(P)에 따라 판정이 달라짐",
        "file": "queries/positive/CM-01/CM-01__screenshot.png",
        "asset": "CM-01",
        "users": ["허가", "부분허가", "비허가", None],
        "point": "극비 '임직원 인사 명부' 화면 캡처. 유사도만 보면 모두 '차단'이지만, 리스크 공식은 권한이 있는 담당자에게는 "
                 "'경고'(관리자 승인), 권한 없는 사람·미식별 사용자에게는 '차단'을 준다.",
    },
    {
        "key": "rotate",
        "title": "② 이미지 우회 — 90° 회전한 서버 랙 도면",
        "file": "queries/positive/AP-10/AP-10__rotation_90.png",
        "asset": "AP-10",
        "users": ["비허가"],
        "point": "회전 TTA(CLIP 여러 각도 비교) + OCR 회전 재시도로 원본을 찾아낸다.",
    },
    {
        "key": "flip",
        "title": "③ 이미지 우회 — 좌우 반전한 개발 화면 캡처",
        "file": "queries/positive/WR-03/WR-03__flip_h.png",
        "asset": "WR-03",
        "users": ["비허가"],
        "point": "6주차에 추가한 좌우 반전 TTA·OCR 반전 재시도 (반전 탐지율 42% → 92%).",
    },
    {
        "key": "messenger",
        "title": "④ 메신저 대화창 캡처 — 거래처 사업자등록증",
        "file": "queries/positive/AP-06/AP-06__messenger_capture.png",
        "asset": "AP-06",
        "users": ["부분허가", "비허가"],
        "point": "대화 말풍선 안에 기밀 이미지가 들어간 경우. 부분허가는 경고, 비허가는 차단.",
    },
    {
        "key": "csv",
        "title": "⑤ 문서 형식 변환 — 거래처 계좌 정보를 엑셀로 바꿔 반출",
        "file": "queries/positive/AP-08/AP-08__format_xlsx.xlsx",
        "asset": "AP-08",
        "users": ["비허가"],
        "point": "표·CSV 구분자를 무시하고 글자 조각(n-gram)으로 비교 → 형식을 바꿔도 탐지.",
    },
    {
        "key": "code",
        "title": "⑥ 소스코드 — 주석을 지운 API 코드",
        "file": "queries/positive/PR-05/PR-05__strip_comments.java",
        "asset": "PR-05",
        "users": ["허가", "비허가"],
        "point": "주석을 지워도 코드 본문 n-gram 이 그대로 남아 탐지. 담당 개발자는 경고, 타 부서는 차단.",
    },
    {
        "key": "paraphrase",
        "title": "⑦ 의역 — 문장을 바꿔 쓴 월간 업무보고서",
        "file": "queries/positive/WR-01/WR-01__paraphrase.txt",
        "asset": "WR-01",
        "users": ["비허가"],
        "point": "글자는 달라도 의미 임베딩(multilingual-e5) 유사도로 '의역 의심' 경고.",
    },
    {
        "key": "blank_form",
        "title": "⑧ 오탐 방지 — 회사 표준 빈 양식 캡처",
        "file": "queries/negative/hard/NEG__proposal_template_blank_screenshot.png",
        "asset": None,
        "users": ["비허가"],
        "point": "모양은 기밀 제안서와 같지만 내용이 없는 빈 양식 → 공개 양식 화이트리스트로 안전.",
    },
    {
        "key": "other_seal",
        "title": "⑨ 오탐 방지 — 다른 회사 인감 (7주차 신규 규칙)",
        "file": "queries/negative/hard/neg_other_company_seal.png",
        "asset": None,
        "users": ["비허가"],
        "point": "도장 모양·문구가 같고 회사명만 다름. 회사명 불일치 규칙으로 안전 (6주차까지는 차단 오탐).",
    },
    {
        "key": "unrelated",
        "title": "⑩ 무관한 파일 — 주차 안내문",
        "file": "queries/negative/easy/NEG__parking_notice.txt",
        "asset": None,
        "users": ["비허가"],
        "point": "기밀과 무관한 일반 문서는 그대로 통과.",
    },
]
