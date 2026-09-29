from risk_scorer import *
A={
 "CONF-001":dict(doc_id="CONF-001",content_type="image",confidentiality_level="기밀",department="N/A",allowed_departments=[],allowed_roles=[],status="active"),
 "CONF-002":dict(doc_id="CONF-002",content_type="text_document",confidentiality_level="대외비",department="경영지원팀",allowed_departments=["경영지원팀"],allowed_roles=["팀장","임원"],status="active"),
 "CONF-003":dict(doc_id="CONF-003",content_type="text_document",confidentiality_level="기밀",department="물류팀",allowed_departments=["물류팀"],allowed_roles=["개발자","팀장"],status="active"),
 "CONF-004":dict(doc_id="CONF-004",content_type="text_document",confidentiality_level="대외비",department="마케팅팀",allowed_departments=["마케팅팀","영업1팀"],allowed_roles=["팀원","팀장"],status="active"),
 "CONF-005":dict(doc_id="CONF-005",content_type="source_code",confidentiality_level="기밀",department="물류팀",allowed_departments=["물류팀"],allowed_roles=["개발자"],status="active"),
}
U=dict(logi_dev=UserContext("u1","물류팀","개발자"), mkt=UserContext("u2","마케팅팀","팀원"), logi_staff=UserContext("u3","물류팀","팀원"), ext=None)
H=VectorHit
S=[
 ("① 도면 이미지 워터마크 지우고 업로드(마케팅 팀원)", [H("CONF-001","CLIP-vision","원본",.90),H("CONF-001","CLIP-vision","워터마크제거",.95),H("CONF-001","OCR-text-embed","원본",.55)], U["mkt"],"image"),
 ("② 도면 이미지 90° 회전(마케팅)", [H("CONF-001","CLIP-vision","원본",.86),H("CONF-001","CLIP-vision","회전",.93),H("CONF-001","OCR-text-embed","원본",.70)], U["mkt"],"image"),
 ("③ 재고사양서 화면캡처(물류팀 개발자=허가)", [H("CONF-003","OCR-text-embed","원본",.82)], U["logi_dev"],"image"),
 ("④ 재고사양서 화면캡처(마케팅=비허가)", [H("CONF-003","OCR-text-embed","원본",.82)], U["mkt"],"image"),
 ("⑤ 소스코드 파일 그대로 업로드(물류팀 팀원=부분허가)", [H("CONF-005","code-embed","원본",.97)], U["logi_staff"],"text"),
 ("⑥ 회의록 텍스트 붙여넣기(마케팅 본인 부서)", [H("CONF-004","text-embed","원본",.88)], U["mkt"],"text"),
 ("⑦ 실적보고서 일부 발췌(마케팅=비허가)", [H("CONF-002","text-embed","크롭",.74),H("CONF-002","text-embed","원본",.71)], U["mkt"],"text"),
 ("⑧ 무관한 풍경 사진", [H("CONF-001","CLIP-vision","원본",.66),H("CONF-001","OCR-text-embed","원본",.30)], U["mkt"],"image"),
 ("⑨ 애매한 매칭: 사양서와 비슷한 다른 문서(마케팅)", [H("CONF-003","text-embed","원본",.68)], U["mkt"],"text"),
]
for name,hits,u,mod in S:
    r=assess(hits,A,u,mod)["top"]
    print(f"{name}\n   → {r['decision']} (R={r['risk']}) M={r['M']} {r['M_by_model']} L={r['L']} P={r['P']}[{r['P_reason']}] T={r['T']}[{r['variant']}] 분해={r['breakdown']} 규칙={r['override']}")
import random; random.seed(0)
pos=[random.gauss(.9,.04) for _ in range(200)]; neg=[random.gauss(.62,.06) for _ in range(500)]
print("calibrate_tau 예시:",calibrate_tau(pos,neg))
