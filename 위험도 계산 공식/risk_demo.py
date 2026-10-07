from risk_scorer import *
A={
 "CONF-001":dict(doc_id="CONF-001",content_type="image",confidentiality_level="기밀",department="N/A",allowed_departments=[],allowed_roles=[],status="active"),
 "CONF-002":dict(doc_id="CONF-002",content_type="text_document",confidentiality_level="대외비",department="경영지원팀",allowed_departments=["경영지원팀"],allowed_roles=["팀장","임원"],status="active"),
 "CONF-003":dict(doc_id="CONF-003",content_type="text_document",confidentiality_level="기밀",department="물류팀",allowed_departments=["물류팀"],allowed_roles=["개발자","팀장"],status="active"),
 "CONF-004":dict(doc_id="CONF-004",content_type="text_document",confidentiality_level="대외비",department="마케팅팀",allowed_departments=["마케팅팀","영업1팀"],allowed_roles=["팀원","팀장"],status="active"),
 "CONF-005":dict(doc_id="CONF-005",content_type="source_code",confidentiality_level="기밀",department="물류팀",allowed_departments=["물류팀"],allowed_roles=["개발자"],status="active"),
 "TOP-001":dict(doc_id="TOP-001",content_type="image",confidentiality_level="극비",department="전략기획실",allowed_departments=["전략기획실"],allowed_roles=["팀장","임원"],status="active"),
}
U=dict(logi_dev=UserContext("u1","물류팀","개발자"), mkt=UserContext("u2","마케팅팀","팀원"), logi_staff=UserContext("u3","물류팀","팀원"),
       mgmt_lead=UserContext("u4","경영지원팀","팀장"), plan_lead=UserContext("u5","전략기획실","팀장"), ext=None)
H=VectorHit
def show(name,hits,u,mod,cfg=RiskConfig(),**kw):
    r=assess(hits,A,u,mod,cfg,**kw)["top"]
    print(f"{name}\n   → {r['decision']} (R={r['risk']}) M={r['M']} {r['M_by_model']} L={r['L']} P={r['P']}[{r['P_reason']}] T={r['T']}[{r['variant']}] 분해={r['breakdown']} 규칙={r['override']}")

# 모델 이름·유사도는 판단 서버(backend/risk_engine.py)가 넘기는 것과 같은 형태: 이미지는 CLIP·OCR 을 합친 최종 유사도 하나
S=[
 ("① 도면 이미지 워터마크 지우고 업로드(마케팅 팀원)", [H("CONF-001","image-final","원본",.80),H("CONF-001","image-final","워터마크제거",.86)], U["mkt"],"image"),
 ("② 도면 이미지 90° 회전(마케팅)", [H("CONF-001","image-final","원본",.78),H("CONF-001","image-final","회전",.805)], U["mkt"],"image"),
 ("③ 재고사양서 화면캡처(물류팀 개발자=허가)", [H("CONF-003","image-final","원본",.80)], U["logi_dev"],"image"),
 ("④ 재고사양서 화면캡처(마케팅=비허가)", [H("CONF-003","image-final","원본",.80)], U["mkt"],"image"),
 ("⑤ 소스코드 파일 그대로 업로드(물류팀 팀원=부분허가)", [H("CONF-005","code-embed","원본",.97)], U["logi_staff"],"text"),
 ("⑥ 회의록 텍스트 붙여넣기(마케팅 본인 부서)", [H("CONF-004","text-embed","원본",.88)], U["mkt"],"text"),
 ("⑦ 실적보고서 일부 발췌(마케팅=비허가)", [H("CONF-002","text-embed","크롭",.75),H("CONF-002","text-embed","원본",.72)], U["mkt"],"text"),
 ("⑧ 무관한 풍경 사진", [H("CONF-001","CLIP-only","원본",.66)], U["mkt"],"image"),
 ("⑨ 애매한 매칭: 사양서와 비슷한 다른 문서(마케팅)", [H("CONF-003","text-embed","원본",.70)], U["mkt"],"text"),
]
for s in S: show(*s)

# 검토 정리(리스크_공식_검토_정리.md)의 논의 항목 — 기본 설정 vs 스위치를 켰을 때
print("\n── 검토 정리 2.1: 극비 + 허가 사용자 (permitted_max_warn)")
top=[H("TOP-001","image-final","원본",.90)]
show("⑩ 극비 자료 공유(전략기획실 팀장=허가) · 기본", top, U["plan_lead"],"image")
show("⑩ 〃 · permitted_max_warn=True", top, U["plan_lead"],"image", RiskConfig(permitted_max_warn=True))
show("⑪ 극비 자료(마케팅=비허가) · permitted_max_warn=True 여도 차단", top, U["mkt"],"image", RiskConfig(permitted_max_warn=True))

print("\n── 검토 정리 2.3 / 3장 (나): 유사도 단계는 경고인데 M 이 낮은 경우 (floor_decision)")
weak=[H("TOP-001","image-final","원본",.705)]
show("⑫ 극비 메신저 캡처, τ_low 바로 위(마케팅) · 기본", weak, U["mkt"],"image")
show("⑫ 〃 · floor_decision='경고'", weak, U["mkt"],"image", floor_decision="경고")

print("\n── 검토 정리 3장 (다): 대외비 문서를 이미지로 올림 (cross_modal_skip_permitted)")
shot=[H("CONF-002","image-final","원본",.85)]
show("⑬ 실적보고서 스크린샷(경영지원팀 팀장=허가) · 기본", shot, U["mgmt_lead"],"image")
show("⑬ 〃 · cross_modal_skip_permitted=True", shot, U["mgmt_lead"],"image", RiskConfig(cross_modal_skip_permitted=True))

print("\n── 검토 정리 4장: 변형본 등록 없이 T 주기 (observed_variant)")
rot=[H("TOP-001","image-final","원본",.765)]
show("⑭ 극비 15° 회전(마케팅), 원본만 등록 · 기본", rot, U["mkt"],"image")
show("⑭ 〃 · observed_variant='회전' (탐지 단계의 회전 보정 각도)", rot, U["mkt"],"image", observed_variant="회전")

import random; random.seed(0)
pos=[random.gauss(.9,.04) for _ in range(200)]; neg=[random.gauss(.62,.06) for _ in range(500)]
print("\ncalibrate_tau 예시:",calibrate_tau(pos,neg))
