"""
임직원 / 고객 / 거래처 개인정보 표 생성 (전부 가상)
반환값은 {asset_id: (파일 stem, 보안등급, 제목, rows)} — rows[0] 은 머리글
"""
from __future__ import annotations

from common import CLIENTS_B2B, DEPARTMENTS, RANKS, VENDORS, Fake

# 문서 작성자로 등장하는 인물 (기존 CONF-001~004 와 동일). 명부에는 주민번호 등 민감정보 없이 싣지 않는다.
AUTHORS = {"윤은원": ("플랫폼개발팀", "대리"), "정도윤": ("플랫폼개발팀", "팀장"),
           "한소영": ("재무회계팀", "과장"), "김유정": ("하드웨어설계팀", "팀장")}


def employees(fk: Fake, n: int = 120):
    hdr = ["사번", "성명", "부서", "직급", "입사일", "주민등록번호", "휴대폰", "사내메일", "자택주소",
           "연봉(만원)", "급여은행", "급여계좌", "보안인가등급"]
    rows = [hdr]
    depts = list(DEPARTMENTS)
    for i in range(1, n + 1):
        rank = fk.r.choices(RANKS, weights=[30, 22, 20, 14, 8, 4, 2])[0]
        base = {"사원": 3600, "주임": 4100, "대리": 4800, "과장": 5900, "차장": 7000, "부장": 8400, "이사": 11000}[rank]
        dept = fk.r.choice(depts)
        bank, acct = fk.account()
        clearance = 1 if rank in ("부장", "이사") or dept in ("전략기획실", "정보보호팀") else (2 if rank in ("과장", "차장") else 3)
        rows.append([f"HB{2015 + i % 11}{i:03d}", fk.name(), dept, rank, fk.date(2015, 2026), fk.rrn(), fk.phone(),
                     fk.email(f"emp{i:03d}"), fk.address(), base + fk.r.randint(-300, 900), bank, acct, f"{clearance}급"])
    return rows


def customers(fk: Fake, n: int = 500):
    hdr = ["회원ID", "성명", "생년월일", "성별", "휴대폰", "이메일", "배송주소", "가입일", "회원등급", "누적구매액(원)", "마케팅수신"]
    rows = [hdr]
    for i in range(1, n + 1):
        y = fk.r.randint(1960, 2006)
        total = int(fk.r.lognormvariate(12.6, 1.0)) // 10 * 10
        grade = "VIP" if total > 3_000_000 else ("GOLD" if total > 800_000 else "SILVER")
        rows.append([f"hbm{100000 + i * 7}", fk.name(), f"{y}-{fk.r.randint(1, 12):02d}-{fk.r.randint(1, 28):02d}",
                     fk.r.choice(["M", "F"]), fk.phone(), fk.email(f"user{i:04d}", "mail.example"), fk.address(),
                     fk.date(2018, 2026), grade, total, fk.r.choice(["Y", "N"])])
    return rows


def b2b_clients(fk: Fake):
    hdr = ["고객사", "사업자등록번호", "계약 제품", "연간 계약액(만원)", "계약 만료일", "담당자", "직책", "연락처", "이메일", "당사 영업담당"]
    rows = [hdr]
    products = ["HB-WMS 3.0 SaaS", "HB-WMS 온프레미스", "3PL 풀필먼트", "HBS-320 + WMS 번들"]
    for c in CLIENTS_B2B:
        n = fk.name()
        rows.append([c, fk.biz_no(), fk.r.choice(products), fk.r.randint(3000, 42000), fk.date(2026, 2028), n,
                     fk.r.choice(["물류팀장", "SCM 과장", "운영본부장", "IT 차장"]), fk.phone(),
                     fk.email("contact", c.replace("(주)", "").replace("(", "").replace(")", "") + ".example"),
                     fk.name()])
    return rows


def vendors(fk: Fake):
    hdr = ["거래처", "사업자등록번호", "대표자", "업태/종목", "담당자", "연락처", "은행", "계좌번호", "예금주", "거래 품목"]
    rows = [hdr]
    fixed = {"(주)세진정밀": ("새빛은행", "912-448120-37-205", "사출·금형"),
             "코어서버시스템(주)": ("한결은행", "934-201877-11-402", "서버·스토리지")}
    for v in VENDORS:
        bank, acct, item = fixed.get(v, (*fk.account(), fk.r.choice(["네트워크 장비", "라벨링 용역", "광학 모듈"])))
        rows.append([v, fk.biz_no(), fk.name(), "제조/도소매", fk.name(), fk.phone(), bank, acct, v, item])
    return rows


def cs_log(fk: Fake, cust_rows, n: int = 80):
    """고객 CS/클레임 조치 내역 (업무보고서 연관, 고객 개인정보 포함)."""
    hdr = ["접수번호", "접수일", "회원ID", "고객명", "연락처", "유형", "내용", "조치", "담당자", "보상(원)"]
    rows = [hdr]
    kinds = [("오배송", "주문 상품과 다른 상품 수령", "회수 후 재발송"), ("파손", "박스 찌그러짐, 내용물 파손", "환불 처리"),
             ("배송지연", "출고 지연 (9/8 장애 영향)", "적립금 지급"), ("수량오류", "수량 1개 누락", "누락분 추가 발송"),
             ("개인정보", "주소 변경 요청 미반영", "주소 정정 및 사과")]
    agents = [fk.name() for _ in range(6)]
    for i in range(1, n + 1):
        c = fk.r.choice(cust_rows[1:])
        k, d, a = fk.r.choice(kinds)
        rows.append([f"CS-2609-{i:04d}", f"2026-09-{fk.r.randint(1, 28):02d}", c[0], c[1], c[4], k, d, a,
                     fk.r.choice(agents), fk.r.choice([0, 3000, 5000, 10000, 0])])
    return rows


def project_staff(fk: Fake, emp_rows):
    """제안서 투입 인력 이력 (이름/직급/경력/자격증/주요 수행 실적)."""
    hdr = ["성명", "소속", "직급", "역할", "경력(년)", "자격증", "최종학력", "주요 수행 실적", "투입률"]
    rows = [hdr]
    for name, (dept, rank) in AUTHORS.items():
        role = {"정도윤": "PM", "윤은원": "WMS 설계", "한소영": "연동 개발", "김유정": "H/W·현장"}[name]
        rows.append([name, dept, rank, role, {"정도윤": 14, "윤은원": 6, "한소영": 9, "김유정": 11}[name],
                     {"정도윤": "PMP, 정보관리기술사", "윤은원": "정보처리기사", "한소영": "SAP ABAP 인증", "김유정": "산업안전기사"}[name],
                     "학사", "대성푸드유통 WMS 구축(2025), 청담뷰티 WMS 고도화(2024)", "100%"])
    certs = ["정보처리기사", "SQLD", "AWS SAA", "CISSP", "리눅스마스터 1급", "-"]
    for e in fk.r.sample(emp_rows[1:], 6):
        rows.append([e[1], e[2], e[3], fk.r.choice(["개발", "테스트", "데이터 이관", "인프라"]), fk.r.randint(2, 15),
                     fk.r.choice(certs), fk.r.choice(["학사", "석사"]), "HB-WMS 3.0 개발", fk.r.choice(["50%", "100%"])])
    return rows


def build_all(fk: Fake):
    emp = employees(fk)
    cus = customers(fk)
    return {
        "CM-01": ("employees_master", 1, "임직원 인사 명부", emp),
        "CM-02": ("hbmall_customers", 1, "한빛몰 회원 정보", cus),
        "CM-03": ("b2b_clients", 2, "B2B 고객사 계약·담당자 목록", b2b_clients(fk)),
        "AP-08": ("vendors_bank_info", 1, "거래처 사업자·계좌 정보", vendors(fk)),
        "WR-06": ("cs_claims_2026-09", 1, "9월 고객 CS/클레임 조치 내역", cs_log(fk, cus)),
        "PR-08": ("mirae_project_staff", 2, "미래로지스 제안 투입 인력 이력", project_staff(fk, emp)),
    }


def dummy_public_contacts():
    """음성: 공개 대표 연락처 (개인정보 아님)."""
    return [["부서", "대표 연락처", "이메일"], ["고객센터", "1500-0000", "help@hanbittech.example"],
            ["영업 문의", "1500-0001", "sales@hanbittech.example"], ["언론 문의", "1500-0002", "press@hanbittech.example"]]


def dummy_other_company_roster(fk: Fake, n: int = 30):
    """음성(하드): 같은 양식이지만 다른 회사·다른 사람의 명부 → '양식만 같은' 오탐 테스트."""
    rows = [["사번", "성명", "부서", "직급", "입사일", "휴대폰"]]
    for i in range(n):
        rows.append([f"SR{i:04d}", fk.name(), fk.r.choice(["생산팀", "품질팀", "구매팀"]), fk.r.choice(RANKS[:4]),
                     fk.date(2010, 2025), fk.phone()])
    return rows
