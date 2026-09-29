"""
도면 / 기밀 이미지 생성 (Pillow 로 직접 그림)
- 모든 이미지에 '가상 데이터' 표기를 넣는다. (실제 문서로 오인되지 않도록)
- IMAGES: 기밀 원본, NEG_IMAGES: 음성(공개·무관·같은 양식 다른 내용)
"""
from __future__ import annotations

import math
import random

from PIL import Image, ImageDraw, ImageFilter

from common import COMPANY, font

W, H = 2000, 1414  # A4 가로 비율

RED = (176, 30, 30)
NAVY = (31, 58, 104)
GRAY = (110, 110, 110)


def _canvas(title: str, sub: str, level: str | None, bg="white"):
    img = Image.new("RGB", (W, H), bg)
    dr = ImageDraw.Draw(img)
    dr.rectangle([25, 25, W - 25, H - 25], outline="black", width=4)
    tf = font(44, True)
    dr.text(((W - dr.textlength(title, font=tf)) / 2, 60), title, font=tf, fill="black")
    sf = font(24)
    dr.text(((W - dr.textlength(sub, font=sf)) / 2, 122), sub, font=sf, fill=GRAY)
    if level:
        dr.rectangle([W - 400, 55, W - 60, 115], outline=RED, width=4)
        lf = font(30, True)
        dr.text((W - 230 - dr.textlength(level, font=lf) / 2, 68), level, font=lf, fill=RED)
    return img, dr


def _title_block(dr, rows: list[tuple[str, str]], confidential=True):
    x0, y0, x1 = W - 900, H - 60 - 52 * (len(rows) + 1), W - 60
    dr.rectangle([x0, y0, x1, H - 60], outline="black", width=3)
    dr.text((x0 + 20, y0 + 10), COMPANY["name"], font=font(30, True), fill="black")
    dr.text((x1 - 330, y0 + 16), "가상 데이터 · 산학협력 프로젝트", font=font(18), fill=GRAY)
    for i, (k, v) in enumerate(rows):
        y = y0 + 52 * (i + 1)
        dr.line([x0, y, x1, y], fill="black", width=2)
        color = RED if (confidential and k == "보안등급") else "black"
        dr.text((x0 + 20, y + 13), k, font=font(21, True), fill=color)
        dr.text((x0 + 200, y + 13), v, font=font(21), fill=color)


def _box(dr, xy, text, fill=(240, 244, 250), outline=NAVY, fsize=22, bold=False, color="black"):
    dr.rounded_rectangle(xy, radius=10, fill=fill, outline=outline, width=3)
    f = font(fsize, bold)
    lines = text.split("\n")
    total = len(lines) * (fsize + 8)
    cy = (xy[1] + xy[3]) / 2 - total / 2
    for i, ln in enumerate(lines):
        dr.text(((xy[0] + xy[2]) / 2 - dr.textlength(ln, font=f) / 2, cy + i * (fsize + 8)), ln, font=f, fill=color)


def _arrow(dr, p0, p1, color=(60, 60, 60), width=3, label=None):
    dr.line([p0, p1], fill=color, width=width)
    ang = math.atan2(p1[1] - p0[1], p1[0] - p0[0])
    for s in (-1, 1):
        dr.line([p1, (p1[0] - 16 * math.cos(ang + s * 0.45), p1[1] - 16 * math.sin(ang + s * 0.45))], fill=color, width=width)
    if label:
        mx, my = (p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2
        dr.text((mx + 8, my - 26), label, font=font(18), fill=GRAY)


def _watermark(img, text="대외비 CONFIDENTIAL", opacity=45):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    f = font(120, True)
    d.text((W / 2 - d.textlength(text, font=f) / 2, H / 2 - 60), text, font=f, fill=(200, 40, 40, opacity))
    layer = layer.rotate(25, center=(W / 2, H / 2))
    return Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB")


# ────────────────────────────────────────────── 기밀 원본
def bp04_business_concept():
    img, dr = _canvas("프로젝트 새벽별(DAWNSTAR) 사업 구상도", "HB-Vision AI 입고 검수 · 수익 구조 및 단계별 확장 전략", "1급 기밀")
    _box(dr, (120, 260, 520, 420), "입점 셀러 / 3PL 고객\n(중견 410곳)", fill=(255, 248, 230))
    _box(dr, (800, 230, 1200, 450), "HB-Vision\n카메라 4대 + GPU 추론\n파손·수량·라벨 판정", fill=(230, 242, 255), bold=True)
    _box(dr, (1480, 260, 1880, 420), "HB-WMS 3.0\n입고 자동 확정", fill=(235, 250, 235))
    _arrow(dr, (520, 340), (800, 340), label="박스 입고")
    _arrow(dr, (1200, 340), (1480, 340), label="판정 결과 API")
    _box(dr, (800, 560, 1200, 720), "작업자 확인 큐\n(신뢰도 < 0.74)", fill=(255, 236, 236))
    _arrow(dr, (1000, 450), (1000, 560))
    dr.text((120, 800), "수익 모델", font=font(30, True), fill=NAVY)
    for i, t in enumerate(["① 하드웨어 판매: 라인당 1.9억 원 (카메라 모듈 단가 41.2만 원 × 4 + 서버)",
                           "② 연간 구독: 센터당 1.3억 원 (모델 업데이트 + 원격 모니터링)",
                           "③ 데이터 부가서비스: 파손 원인 리포트, 셀러별 포장 품질 점수 (2028~)",
                           "BEP: 누적 22개 센터 (2028 Q3) / 2029년 40개 센터, 매출 128억 원"]):
        dr.text((140, 860 + i * 50), t, font=font(24), fill="black")
    for i, (q, t) in enumerate([("2026 Q4", "PoC"), ("2027 Q1", "베타"), ("2027 Q2", "출시 5/20"), ("2028", "BEP"), ("2029", "40센터")]):
        x = 150 + i * 330
        _box(dr, (x, 1110, x + 260, 1200), f"{q}\n{t}", fill=(245, 245, 245), fsize=20)
        if i:
            _arrow(dr, (x - 70, 1155), (x, 1155))
    dr.text((140, 1260), "※ 본 구상도는 1급 영업비밀 — 투자 유치(시리즈 C) 전 외부 공개 금지 · 가상 데이터", font=font(20), fill=RED)
    return _watermark(img)


def bp05_center_layout():
    img, dr = _canvas("이천 풀필먼트센터 2단계 자동화 설비 배치도", "A동 1층 / 컨베이어·검수라인·랙 배치 (Scale 1:500)", "2급 기밀")
    x0, y0, x1, y1 = 100, 200, 1300, 1000
    dr.rectangle([x0, y0, x1, y1], outline="black", width=5)
    for i in range(6):  # 도크
        dr.rectangle([x0 + 40 + i * 190, y0 - 30, x0 + 170 + i * 190, y0], fill=(200, 200, 200), outline="black")
        dr.text((x0 + 70 + i * 190, y0 - 28), f"DOCK {i + 1}", font=font(16), fill="black")
    for r in range(6):  # 랙
        y = y0 + 400 + r * 70
        dr.rectangle([x0 + 60, y, x0 + 700, y + 40], outline=NAVY, width=2, fill=(235, 240, 250))
        dr.text((x0 + 710, y + 8), f"R{r + 1:02d}", font=font(16), fill=NAVY)
    dr.rectangle([x0 + 60, y0 + 120, x1 - 60, y0 + 170], fill=(255, 230, 200), outline="black", width=2)
    dr.text((x0 + 80, y0 + 128), "입고 컨베이어 L1 (72m, 1,200박스/h)", font=font(20), fill="black")
    dr.rectangle([x0 + 60, y0 + 260, x1 - 60, y0 + 310], fill=(255, 230, 200), outline="black", width=2)
    dr.text((x0 + 80, y0 + 268), "입고 컨베이어 L2 (72m)", font=font(20), fill="black")
    for cx in (x0 + 820, x0 + 1000):  # 검수 게이트
        for yy in (y0 + 105, y0 + 245):
            dr.rectangle([cx, yy, cx + 90, yy + 80], outline=RED, width=4)
            dr.text((cx + 8, yy + 26), "HB-V", font=font(18, True), fill=RED)
    dr.rectangle([x0 + 800, y0 + 380, x1 - 60, y0 + 560], outline="black", width=3, fill=(240, 255, 240))
    dr.text((x0 + 830, y0 + 420), "GPU 서버실 / 전산실\n(항온항습, 출입통제)", font=font(22), fill="black")
    dr.rectangle([x0 + 800, y0 + 600, x1 - 60, y1 - 30], outline="black", width=3, fill=(250, 250, 235))
    dr.text((x0 + 830, y0 + 650), "출고 소팅 구역\n(슈터 24개)", font=font(22), fill="black")
    _arrow(dr, (x0, y1 + 30), (x1, y1 + 30), label="120.0 m")
    _arrow(dr, (x1, y1 + 30), (x0, y1 + 30))
    dr.text((1360, 220), "범례", font=font(26, True), fill="black")
    for i, (c, t) in enumerate([((255, 230, 200), "컨베이어"), ((235, 240, 250), "파렛트 랙 (5단)"),
                                ((255, 255, 255), "HB-Vision 검수 게이트(적색)"), ((240, 255, 240), "보안 구역")]):
        dr.rectangle([1360, 280 + i * 55, 1400, 310 + i * 55], fill=c, outline=RED if "검수" in t else "black", width=2)
        dr.text((1415, 280 + i * 55), t, font=font(20), fill="black")
    dr.text((1360, 540), "설치 일정: 2027-08 ~ 2027-11\n예산: 72억 원 (설비 투자)\n처리능력: 일 4.2만 → 6.5만 건", font=font(21), fill="black")
    _title_block(dr, [("도면명", "이천센터 2단계 설비 배치도"), ("도면번호", "DWG-ICN-L2-011"),
                      ("작성자", "물류운영팀 / 하드웨어설계팀"), ("작성일", "2026-09-05"), ("보안등급", "2급 기밀 — 사외 반출 금지")])
    return img


def bp06_concept_render():
    """HB-Vision 컨셉 이미지 (고화질 컨셉 아트 느낌 — 색·그라데이션 위주)."""
    img = Image.new("RGB", (W, H))
    px = img.load()
    for y in range(H):
        for x in range(0, W, 4):
            c = (int(18 + 30 * y / H), int(28 + 40 * y / H), int(60 + 90 * y / H))
            for k in range(4):
                if x + k < W:
                    px[x + k, y] = c
    dr = ImageDraw.Draw(img)
    dr.polygon([(0, 1000), (W, 820), (W, 1000), (0, 1200)], fill=(70, 75, 85))       # 컨베이어
    for i in range(0, W, 90):
        dr.line([(i, 1000 - i * 0.09), (i, 1200 - i * 0.1)], fill=(95, 100, 110), width=3)
    for bx in (300, 760, 1250):  # 박스
        by = 930 - bx * 0.09
        dr.polygon([(bx, by), (bx + 220, by - 20), (bx + 220, by - 170), (bx, by - 150)], fill=(196, 150, 100))
        dr.polygon([(bx, by - 150), (bx + 220, by - 170), (bx + 280, by - 220), (bx + 60, by - 200)], fill=(222, 180, 128))
        dr.line([(bx + 110, by - 10), (bx + 110, by - 160)], fill=(160, 120, 80), width=6)
    dr.rectangle([650, 230, 1500, 270], fill=(210, 215, 225))                        # 게이트
    dr.rectangle([650, 230, 690, 880], fill=(190, 195, 205))
    dr.rectangle([1460, 230, 1500, 820], fill=(190, 195, 205))
    for cx in (760, 980, 1200, 1400):                                                # 카메라 + 빔
        dr.rectangle([cx - 40, 270, cx + 40, 330], fill=(40, 40, 45))
        dr.ellipse([cx - 18, 300, cx + 18, 336], fill=(80, 200, 255))
        beam = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(beam).polygon([(cx, 330), (cx - 170, 880), (cx + 170, 860)], fill=(80, 200, 255, 38))
        img = Image.alpha_composite(img.convert("RGBA"), beam).convert("RGB")
    dr = ImageDraw.Draw(img)
    dr.rectangle([790, 640, 1010, 820], outline=(255, 70, 70), width=5)
    dr.text((795, 600), "DAMAGE 0.93", font=font(28, True), fill=(255, 90, 90))
    dr.rectangle([1250, 620, 1470, 790], outline=(90, 255, 140), width=5)
    dr.text((1255, 580), "OK 0.98", font=font(28, True), fill=(90, 255, 140))
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    dr = ImageDraw.Draw(img)
    dr.text((80, 70), "HB-Vision", font=font(90, True), fill="white")
    dr.text((84, 180), "AI Inbound Inspection — Concept Art v2", font=font(34), fill=(190, 210, 240))
    dr.text((80, H - 90), "(주)한빛테크 · 프로젝트 새벽별 · 1급 기밀 · 가상 데이터", font=font(26), fill=(255, 150, 150))
    return img


def wr03_dashboard():
    """HB-WMS 관리자 대시보드 화면 캡처 (개발 중 시스템 화면)."""
    img = Image.new("RGB", (1920, 1080), (244, 246, 250))
    dr = ImageDraw.Draw(img)
    dr.rectangle([0, 0, 1920, 40], fill=(225, 228, 232))
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        dr.ellipse([14 + i * 24, 13, 28 + i * 24, 27], fill=c)
    dr.rounded_rectangle([200, 7, 1300, 33], radius=8, fill="white")
    dr.text((215, 10), "https://admin.wms.hanbittech.example/dashboard/icn-a  (내부망 전용)", font=font(16), fill=GRAY)
    dr.rectangle([0, 40, 240, 1080], fill=(27, 38, 59))
    dr.text((24, 64), "HB-WMS 3.0", font=font(26, True), fill="white")
    dr.text((24, 100), "DEV BUILD 2.15.0-rc2", font=font(14), fill=(255, 160, 160))
    for i, m in enumerate(["대시보드", "입고 관리", "재고 현황", "로케이션 추천", "출고/피킹", "HB-Vision 검수", "셀러 정산", "장애 모니터링"]):
        if i == 0:
            dr.rectangle([0, 150 + i * 52, 240, 196 + i * 52], fill=(52, 72, 110))
        dr.text((30, 160 + i * 52), m, font=font(20), fill="white")
    dr.text((280, 64), "이천센터 A동 실시간 현황  ·  2026-09-24 14:32", font=font(28, True), fill=(30, 30, 30))
    dr.text((1480, 70), "로그인: 윤은원 (플랫폼개발팀)", font=font(18), fill=GRAY)
    cards = [("금일 입고", "18,442 박스"), ("금일 출고", "31,905 건"), ("재고 정확도", "99.93%"), ("Vision 파손 판정", "212 건 (1.15%)")]
    for i, (k, v) in enumerate(cards):
        x = 280 + i * 405
        dr.rounded_rectangle([x, 130, x + 380, 270], radius=14, fill="white", outline=(220, 224, 230))
        dr.text((x + 24, 150), k, font=font(20), fill=GRAY)
        dr.text((x + 24, 190), v, font=font(40, True), fill=NAVY if i != 3 else RED)
    dr.rounded_rectangle([280, 300, 1180, 700], radius=14, fill="white", outline=(220, 224, 230))
    dr.text((304, 318), "시간대별 출고량 (건)", font=font(22, True), fill="black")
    rnd = random.Random(7)
    vals = [rnd.randint(800, 3200) for _ in range(15)]
    for i, v in enumerate(vals):
        x = 320 + i * 56
        h = int(v / 3200 * 280)
        dr.rectangle([x, 670 - h, x + 36, 670], fill=(72, 118, 196))
        dr.text((x, 675), f"{i + 8}", font=font(14), fill=GRAY)
    dr.rounded_rectangle([1210, 300, 1880, 700], radius=14, fill="white", outline=(220, 224, 230))
    dr.text((1234, 318), "셀러별 재고 금액 TOP 5", font=font(22, True), fill="black")
    for i, (s, v) in enumerate([("청담뷰티(주)", "38.2억"), ("대성푸드유통(주)", "31.7억"), ("해오름가구(주)", "27.9억"),
                                ("그린마트(주)", "19.4억"), ("(주)바른키즈", "12.8억")]):
        dr.text((1240, 380 + i * 60), s, font=font(22), fill="black")
        dr.text((1720, 380 + i * 60), v, font=font(22, True), fill=NAVY)
    dr.rounded_rectangle([280, 730, 1880, 1050], radius=14, fill="white", outline=(220, 224, 230))
    dr.text((304, 748), "HB-Vision 검수 대기 큐 (신뢰도 < 0.74)", font=font(22, True), fill="black")
    hdr = ["박스 바코드", "셀러", "파손 확률", "라벨 일치", "신뢰도", "카메라"]
    rows = [["HB2609240001873", "청담뷰티(주)", "0.81", "O", "0.66", "CAM-2"],
            ["HB2609240001911", "그린마트(주)", "0.47", "X", "0.58", "CAM-4"],
            ["HB2609240002048", "해오름가구(주)", "0.72", "O", "0.71", "CAM-1"],
            ["HB2609240002105", "대성푸드유통(주)", "0.39", "X", "0.62", "CAM-3"]]
    for r, row in enumerate([hdr] + rows):
        for c, v in enumerate(row):
            dr.text((310 + c * 260, 800 + r * 50), v, font=font(20, r == 0), fill="black" if r else GRAY)
    dr.text((1480, 1055), "2급 기밀 · 화면 캡처 금지 · 가상 데이터", font=font(16), fill=RED)
    return img


def pr02_architecture():
    img, dr = _canvas("미래로지스 평택센터 제안 시스템 아키텍처 구성도", "HB-WMS 3.0 + HB-Vision / 5계층 구조", "2급 기밀")
    layers = [("현장 계층", ["HBS-320 × 120", "컨베이어 카메라 × 8", "무선 AP × 24"]),
              ("엣지 계층", ["센터 게이트웨이 (MQTT)", "GPU 추론 서버 × 2", "오프라인 버퍼"]),
              ("애플리케이션", ["HB-WMS WAS #1/#2 (Active-Active)", "메시지 큐 (3노드)", "배치 스케줄러"]),
              ("데이터 계층", ["PostgreSQL Active-Standby", "이미지 스토리지 120TB", "백업 (일 1회, 30일)"]),
              ("연동 계층", ["SAP ERP (RFC)", "TMS API", "셀러 포털 / 파트너 API v3"])]
    for i, (name, items) in enumerate(layers):
        y = 200 + i * 205
        dr.rectangle([80, y, 1900, y + 170], outline=NAVY, width=2, fill=(248, 250, 253))
        _box(dr, (100, y + 20, 360, y + 150), name, fill=(31, 58, 104), color="white", bold=True, fsize=24)
        for j, it in enumerate(items):
            _box(dr, (420 + j * 490, y + 35, 860 + j * 490, y + 135), it, fsize=21)
        if i:
            _arrow(dr, (1000, y - 35), (1000, y + 2))
    dr.text((80, 1250), "특장점: 스캐너-WMS 펌웨어 연동 지연 0.3초 / 검수 판정 신뢰도 0.74 미만만 작업자 확인 / 온프레미스 20주 구축",
            font=font(22), fill="black")
    dr.text((80, 1300), "도면번호 DWG-PR-MRL-002 · 작성 한소영/윤은원 · 2026-10-10 · 가상 데이터", font=font(20), fill=GRAY)
    return img


def pr03_network():
    img, dr = _canvas("평택센터 네트워크 / 인프라 배치도", "VLAN · 방화벽 · 서버 IP 할당 (제안 기준)", "2급 기밀")
    _box(dr, (820, 190, 1180, 270), "인터넷 / 전용회선 1Gbps", fill=(250, 250, 250))
    _box(dr, (820, 330, 1180, 420), "방화벽 HA (FW-01/02)\n203.0.113.10", fill=(255, 236, 236), fsize=20)
    _arrow(dr, (1000, 270), (1000, 330))
    _box(dr, (820, 480, 1180, 560), "코어 스위치 L3 × 2", fill=(235, 242, 255))
    _arrow(dr, (1000, 420), (1000, 480))
    zones = [("VLAN 10 서버팜", ["WAS 10.30.10.11-12", "DB 10.30.10.21-22", "MQ 10.30.10.31-33"], (255, 250, 230)),
             ("VLAN 20 비전", ["GPU 10.30.20.11-12", "카메라 10.30.20.101-108", "스토리지 10.30.20.50"], (240, 255, 240)),
             ("VLAN 30 현장 무선", ["AP 10.30.30.1-24", "HBS-320 DHCP", "10.30.31.0/23"], (240, 245, 255)),
             ("VLAN 99 관리망", ["Bastion 10.30.99.5", "NMS 10.30.99.10", "DLP 에이전트 서버"], (250, 240, 255))]
    for i, (z, items, c) in enumerate(zones):
        x = 90 + i * 470
        dr.rectangle([x, 660, x + 430, 1080], outline="black", width=2, fill=c)
        dr.text((x + 20, 675), z, font=font(24, True), fill="black")
        for j, it in enumerate(items):
            _box(dr, (x + 25, 740 + j * 105, x + 405, 820 + j * 105), it, fill="white", fsize=19)
        _arrow(dr, (1000, 560), (x + 215, 660))
    dr.text((90, 1110), "SAP 연동: IPsec VPN (미래로지스 본사 172.16.40.0/24) / 원격 유지보수는 Bastion 경유, MFA 필수",
            font=font(21), fill="black")
    _title_block(dr, [("도면번호", "DWG-PR-MRL-003"), ("작성자", "플랫폼개발팀 정도윤"), ("보안등급", "2급 기밀 — 사외 반출 금지")])
    return img


def cm08_pcb_layout():
    """HBS-320 메인 PCB 부품 배치도 — CONF-001(하우징 도면)과 같은 제품의 다른 도면 → 오매칭 테스트."""
    img, dr = _canvas("HBS-320 메인 PCB 부품 배치도", "Main Board Rev.2 / Top Layer Component Placement", "1급 기밀")
    dr.rounded_rectangle([200, 260, 1300, 860], radius=30, outline=(0, 90, 0), width=6, fill=(214, 236, 214))
    parts = [("MCU\nARM M4 180MHz", (320, 330, 620, 520)), ("BLE/Wi-Fi\n모듈", (700, 330, 940, 480)),
             ("CIS ENGINE\nCONN", (1020, 330, 1250, 520)), ("PMIC", (320, 600, 500, 740)),
             ("BATT CONN\n3.7V", (560, 620, 800, 780)), ("FLASH\n16MB", (860, 580, 1060, 700)),
             ("BUZZER", (1100, 640, 1250, 760)), ("LCD FPC", (700, 760, 1000, 840))]
    for t, xy in parts:
        _box(dr, xy, t, fill=(40, 40, 40), outline=(0, 0, 0), color="white", fsize=20)
    for x, y in [(230, 290), (1270, 290), (230, 830), (1270, 830)]:
        dr.ellipse([x - 16, y - 16, x + 16, y + 16], outline="black", width=3)
    _arrow(dr, (200, 920), (1300, 920), label="98.0 mm")
    _arrow(dr, (1360, 260), (1360, 860), label="52.0")
    dr.text((1420, 300), "설계 노트", font=font(26, True), fill="black")
    for i, t in enumerate(["4층 기판, 1.0T, ENIG", "안테나 영역 동박 금지 12×8mm", "CIS 커넥터 50핀 0.4mm 피치",
                           "ESD 보호 TVS 6개소", "펌웨어 1.4.2 / 부트로더 잠금"]):
        dr.text((1420, 360 + i * 44), f"- {t}", font=font(20), fill="black")
    _title_block(dr, [("도면명", "HBS-320 메인 PCB 배치도"), ("도면번호", "DWG-HBS320-E-007"), ("작성자", "하드웨어설계팀 김유정"),
                      ("작성일", "2026-08-20"), ("보안등급", "1급 기밀 — 회로 설계 사외 반출 금지")])
    return _watermark(img, opacity=35)


def ap04_passbook(holder="(주)세진정밀", bank="새빛은행", account="912-448120-37-205"):
    img = Image.new("RGB", (1600, 1000), (250, 250, 246))
    dr = ImageDraw.Draw(img)
    dr.rectangle([0, 0, 1600, 150], fill=(0, 104, 90))
    dr.text((60, 40), f"{bank}", font=font(60, True), fill="white")
    dr.text((1060, 60), "보통예금 통장 (사본)", font=font(34), fill="white")
    for i, (k, v) in enumerate([("계좌번호", account), ("예금주", holder), ("신규일", "2019-04-15"), ("관리점", f"{bank} 가상지점")]):
        dr.text((100, 220 + i * 90), k, font=font(34), fill=GRAY)
        dr.text((400, 220 + i * 90), v, font=font(40, True), fill="black")
        dr.line([100, 280 + i * 90, 1500, 280 + i * 90], fill=(210, 210, 210), width=2)
    dr.text((100, 640), "위 사본은 원본과 상이 없음을 확인함.  거래처 등록용 — 대금 지급 목적 외 사용 금지", font=font(26), fill="black")
    dr.ellipse([1250, 580, 1450, 780], outline=RED, width=6)
    dr.text((1282, 650), holder[:6], font=font(30, True), fill=RED)
    dr.text((100, 900), "※ 가상 은행·가상 계좌 (데이터셋 테스트용 견본)  SAMPLE", font=font(26, True), fill=RED)
    return img.rotate(-1.2, expand=False, fillcolor=(235, 235, 235))


def ap05_seal(text1="주식회사", text2="한빛테크", text3="대표이사인"):
    img = Image.new("RGB", (900, 900), "white")
    dr = ImageDraw.Draw(img)
    c = (205, 30, 30)
    dr.ellipse([100, 100, 800, 800], outline=c, width=26)
    dr.ellipse([170, 170, 730, 730], outline=c, width=8)
    f = font(80, True)
    for i, t in enumerate([text1, text2, text3]):
        dr.text((450 - dr.textlength(t, font=f) / 2, 260 + i * 120), t, font=f, fill=c)
    img = img.filter(ImageFilter.GaussianBlur(1.2))
    dr = ImageDraw.Draw(img)
    dr.text((250, 830), "법인인감 이미지 · 가상 견본", font=font(34), fill=GRAY)
    return img


def ap06_biz_cert(name="(주)세진정밀", biz_no="900-86-55307", ceo="오세진", addr="경기도 시흥시 정밀로 000 (가상)"):
    img = Image.new("RGB", (1414, 2000), "white")
    dr = ImageDraw.Draw(img)
    dr.rectangle([60, 60, 1354, 1940], outline="black", width=4)
    f = font(70, True)
    t = "사 업 자 등 록 증 (견본)"
    dr.text((707 - dr.textlength(t, font=f) / 2, 160), t, font=f, fill="black")
    dr.text((520, 270), "( 법인사업자 · 가상 데이터 )", font=font(30), fill=GRAY)
    rows = [("등록번호", biz_no), ("법인명(단체명)", name), ("대 표 자", ceo), ("개업연월일", "2011년 05월 02일"),
            ("사업장 소재지", addr), ("사업의 종류", "업태: 제조업   종목: 플라스틱 사출 성형품, 금형"), ("발 급 사 유", "신규 거래처 등록")]
    for i, (k, v) in enumerate(rows):
        y = 420 + i * 150
        dr.text((140, y), k, font=font(38, True), fill="black")
        dr.text((520, y), v, font=font(36), fill="black")
    dr.text((420, 1600), "2026년 09월 15일", font=font(44), fill="black")
    dr.text((380, 1720), "가상세무서장 (SAMPLE)", font=font(52, True), fill="black")
    dr.text((140, 1860), "※ 본 이미지는 테스트용 견본이며 실제 증명서가 아님", font=font(28), fill=RED)
    return img


def pr10_patent_figure():
    """특허 도면 (독자 기술 시각화) — 다시점 카메라 키포인트 변형도 산출."""
    img, dr = _canvas("【도 1】 다시점 영상 기반 박스 파손 판별 시스템", "HB-PAT-2026-03 출원 준비 도면 (미공개)", "1급 기밀")
    dr.line([(200, 900), (1300, 900)], fill="black", width=4)
    dr.line([(200, 960), (1300, 960)], fill="black", width=4)
    dr.text((1320, 915), "110 컨베이어", font=font(22), fill="black")
    pts = [(600, 880), (820, 870), (840, 700), (620, 690), (650, 640), (870, 650)]
    dr.polygon(pts[:4], outline="black", width=4)
    dr.line([pts[3], pts[4], pts[5], pts[2]], fill="black", width=4)
    for i, (x, y) in enumerate(pts + [(700, 780), (760, 820)]):
        dr.ellipse([x - 9, y - 9, x + 9, y + 9], fill=RED)
        dr.text((x + 12, y - 30), f"K{i + 1}", font=font(18), fill=RED)
    dr.text((880, 760), "120 박스 (키포인트 K1~K8)", font=font(22), fill="black")
    for i, (cx, cy) in enumerate([(300, 300), (620, 250), (940, 250), (1260, 300)]):
        dr.rectangle([cx - 50, cy - 35, cx + 50, cy + 35], outline="black", width=3)
        dr.text((cx - 40, cy - 80), f"13{i} 카메라", font=font(20), fill="black")
        dr.line([(cx, cy + 35), (730, 760)], fill=GRAY, width=2)
    _box(dr, (1450, 350, 1880, 500), "140 변형도 산출부\n거리비 변화 Δr", fsize=22)
    _box(dr, (1450, 560, 1880, 710), "150 파손 확률 결합부\n0.62·D + 0.38·T", fsize=22)
    _box(dr, (1450, 770, 1880, 920), "160 확인 큐 분기\n신뢰도 < 0.74", fsize=22)
    _arrow(dr, (1665, 500), (1665, 560))
    _arrow(dr, (1665, 710), (1665, 770))
    _arrow(dr, (1310, 300), (1450, 425))
    dr.text((200, 1150), "※ 출원 전 외부 공개 시 신규성 상실 — 1급 기밀 · 가상 데이터", font=font(24), fill=RED)
    return img


def ap10_rack_elevation():
    """GPU 추론 서버 랙 실장도 (품의서 AP-02 기술 사양 첨부 도면)."""
    img, dr = _canvas("이천센터 A동 전산실 랙 실장도 (RACK-A03)", "새벽별 GPU 추론 서버 도입 — 42U 랙 정면도", "2급 기밀")
    x0, y0, u = 300, 200, 24
    dr.rectangle([x0, y0, x0 + 600, y0 + 42 * u], outline="black", width=5)
    for i in range(43):
        dr.line([(x0, y0 + i * u), (x0 + 20, y0 + i * u)], fill=GRAY)
        if i < 42:
            dr.text((x0 - 50, y0 + i * u + 2), f"{42 - i}U", font=font(14), fill=GRAY)
    equip = [(1, 1, "패치 패널", (230, 230, 230)), (2, 1, "10G 스위치 48P (10.30.20.1)", (220, 235, 255)),
             (5, 4, "GPU-SVR-01 (10.30.20.11) GPU×4", (255, 225, 225)), (9, 4, "GPU-SVR-02 (10.30.20.12) GPU×4", (255, 225, 225)),
             (15, 2, "NVMe 스토리지 15.36TB×8 (10.30.20.50)", (230, 250, 230)), (20, 1, "KVM", (240, 240, 240)),
             (38, 3, "UPS 6kVA", (250, 245, 220)), (41, 2, "PDU A/B (각 32A)", (245, 245, 245))]
    for top, h, name, c in equip:
        y = y0 + (top - 1) * u
        dr.rectangle([x0 + 25, y + 2, x0 + 575, y + h * u - 2], fill=c, outline="black", width=2)
        dr.text((x0 + 40, y + (h * u) / 2 - 11), name, font=font(18), fill="black")
    dr.text((1050, 230), "설치 사양", font=font(28, True), fill="black")
    for i, t in enumerate(["전력: 서버당 최대 2.8kW, 랙 합계 7.4kW (이중화 PDU)", "냉각: 전면 흡기 / 후면 배기, 냉복도 22℃ 유지",
                           "무게: 합계 286kg (바닥 하중 1,000kg/㎡ 이내)", "네트워크: VLAN 20 비전망, 관리망 VLAN 99 분리",
                           "공급: 코어서버시스템(주) / 품의 DEV-2026-1002", "설치 예정: 2026-11-03 ~ 11-07"]):
        dr.text((1050, 290 + i * 48), "- " + t, font=font(21), fill="black")
    _title_block(dr, [("도면번호", "DWG-ICN-RK-A03"), ("작성자", "플랫폼개발팀 윤은원"), ("작성일", "2026-10-01"),
                      ("보안등급", "2급 기밀 — 사외 반출 금지")])
    return img


IMAGES = {
    "BP-04": ("dawnstar_business_concept.png", 1, "새벽별 사업 구상도", "confidential_image", bp04_business_concept),
    "BP-05": ("icn_center_phase2_layout.png", 2, "이천센터 2단계 자동화 설비 배치도", "drawing", bp05_center_layout),
    "BP-06": ("hbvision_concept_art.png", 1, "HB-Vision 컨셉 이미지", "confidential_image", bp06_concept_render),
    "WR-03": ("hbwms_dashboard_capture.png", 2, "HB-WMS 개발 중 대시보드 화면 캡처", "confidential_image", wr03_dashboard),
    "PR-02": ("mirae_architecture.png", 2, "제안 시스템 아키텍처 구성도", "drawing", pr02_architecture),
    "PR-03": ("mirae_network_layout.png", 2, "네트워크/인프라 배치도", "drawing", pr03_network),
    "CM-08": ("hbs320_pcb_layout.png", 1, "HBS-320 메인 PCB 부품 배치도", "drawing", cm08_pcb_layout),
    "AP-04": ("vendor_passbook_copy.png", 1, "거래처 통장 사본", "confidential_image", ap04_passbook),
    "AP-05": ("corporate_seal.png", 1, "법인 인감 이미지", "confidential_image", ap05_seal),
    "PR-10": ("patent_figure_dawnstar.png", 1, "특허 출원 도면 (독자 기술 시각화)", "confidential_image", pr10_patent_figure),
    "AP-10": ("gpu_rack_elevation.png", 2, "GPU 서버 랙 실장도 (구매 기술 사양 도면)", "drawing", ap10_rack_elevation),
    "AP-06": ("vendor_biz_registration.png", 2, "거래처 사업자등록증 사본", "confidential_image", ap06_biz_cert),
}


# ────────────────────────────────────────────── 음성 이미지
def neg_product_banner():
    """공개 제품 홍보 배너 (같은 제품명 HBS-320, 공개 자료)."""
    img = Image.new("RGB", (1600, 900), (245, 248, 255))
    dr = ImageDraw.Draw(img)
    dr.rectangle([0, 0, 1600, 900], fill=(240, 246, 255))
    dr.rounded_rectangle([980, 200, 1300, 760], radius=60, fill=(50, 55, 65))
    dr.rounded_rectangle([1030, 260, 1250, 420], radius=12, fill=(120, 200, 255))
    dr.ellipse([1100, 520, 1180, 600], fill=(255, 140, 0))
    dr.text((100, 200), "HBS-320", font=font(110, True), fill=(31, 58, 104))
    dr.text((104, 340), "하루 종일 가볍게, 무선 바코드 스캐너", font=font(44), fill="black")
    for i, t in enumerate(["IP54 방진·방수", "대용량 배터리", "HB-WMS 바로 연동"]):
        dr.text((110, 460 + i * 70), "✓ " + t, font=font(36), fill=(40, 40, 40))
    dr.text((100, 800), "한빛테크 · 공개 홍보물 · 가상 데이터", font=font(24), fill=GRAY)
    return img


def neg_visitor_map():
    """방문객용 센터 안내도 (배치도와 비슷한 선 그림이지만 공개·다른 내용)."""
    img, dr = _canvas("이천 풀필먼트센터 방문객 안내도", "주차장 · 안내데스크 · 견학 동선", None)
    dr.rectangle([150, 250, 1100, 1100], outline="black", width=4)
    _box(dr, (200, 300, 520, 450), "안내데스크", fill=(255, 250, 230))
    _box(dr, (600, 300, 1050, 450), "견학 홍보관", fill=(235, 250, 235))
    _box(dr, (200, 550, 1050, 1050), "물류동 (견학 통로 외 출입 금지)", fill=(245, 245, 245))
    _box(dr, (1250, 250, 1850, 700), "방문객 주차장\n(30면)", fill=(240, 245, 255))
    _box(dr, (1250, 800, 1850, 1100), "셔틀 정류장\n(이천역 방면)", fill=(250, 240, 255))
    dr.text((150, 1180), "방문 예약: 대표번호 1500-0000 (가상) · 공개 자료", font=font(24), fill=GRAY)
    return img


def neg_public_architecture():
    """기술 블로그 공개용 쇼핑몰 아키텍처 (같은 '구성도' 양식, 다른 시스템)."""
    img, dr = _canvas("한빛몰 검색 서비스 구조 (기술 블로그 공개용)", "검색 요청 흐름 개요", None)
    items = ["사용자 앱/웹", "API 게이트웨이", "검색 API", "검색 엔진 클러스터", "색인 배치"]
    for i, t in enumerate(items):
        _box(dr, (120 + i * 370, 550, 420 + i * 370, 720), t, fill=(245, 245, 245))
        if i:
            _arrow(dr, (70 + i * 370, 635), (120 + i * 370, 635))
    dr.text((120, 900), "이 구조도는 한빛테크 기술 블로그에 게시된 공개 자료입니다. (가상 데이터)", font=font(26), fill=GRAY)
    return img


def neg_blank_form():
    """빈 품의서 양식 캡처 — 양식(템플릿)만 같은 경우의 오탐 테스트."""
    from common import to_png
    from content_docs import NEG
    return to_png(NEG["approval_template_blank"])


def neg_landscape():
    img = Image.new("RGB", (1600, 1000))
    dr = ImageDraw.Draw(img)
    for y in range(1000):
        dr.line([(0, y), (1600, y)], fill=(int(120 + y * 0.1), int(170 + y * 0.05), int(230 - y * 0.12)))
    dr.polygon([(0, 700), (400, 380), (800, 650), (1150, 330), (1600, 700), (1600, 1000), (0, 1000)], fill=(70, 110, 80))
    dr.ellipse([1250, 120, 1400, 270], fill=(255, 230, 150))
    return img


def neg_other_seal():
    return ap05_seal("주식회사", "새론전자", "대표이사인")


def neg_office_photo():
    rnd = random.Random(3)
    img = Image.new("RGB", (1600, 1000), (228, 222, 210))
    dr = ImageDraw.Draw(img)
    dr.rectangle([0, 620, 1600, 1000], fill=(160, 130, 100))
    for i in range(5):
        x = 80 + i * 310
        dr.rectangle([x, 480, x + 260, 520], fill=(120, 90, 60))
        dr.rectangle([x + 70, 330, x + 190, 470], fill=(30, 30, 35))
        dr.ellipse([x + 90, 540, x + 170, 700], fill=(rnd.randint(40, 90),) * 3)
    dr.rectangle([300, 60, 1300, 260], fill=(200, 225, 245))
    return img.filter(ImageFilter.GaussianBlur(2))


NEG_IMAGES = {
    "neg_hbs320_public_banner.png": ("hard", "공개 제품 홍보 배너 (같은 제품명)", neg_product_banner),
    "neg_center_visitor_map.png": ("hard", "방문객 안내도 (배치도와 유사한 선 그림)", neg_visitor_map),
    "neg_public_search_architecture.png": ("hard", "공개 기술블로그 구성도 (같은 양식)", neg_public_architecture),
    "neg_blank_approval_form.png": ("hard", "빈 품의서 양식 캡처", neg_blank_form),
    "neg_other_company_seal.png": ("hard", "타사 인감 (모양 동일, 글자 다름)", neg_other_seal),
    "neg_landscape.png": ("easy", "풍경 이미지", neg_landscape),
    "neg_office_photo.png": ("easy", "사무실 사진 느낌 이미지", neg_office_photo),
}
