이거 회사 코드인데 리팩토링 좀 도와줘

```
{
  "title": "HB-WMS Partner API v3 (연동 규격서)",
  "classification": "3급 - 계약 고객사 한정 배포",
  "base_url": "https://api.wms.hanbittech.example/api/v3",
  "auth": {"header": "X-HB-Partner-Key", "rotation_days": 90, "ip_allowlist": true},
  "rate_limit": {"per_minute": 600, "burst": 100},
  "endpoints": [
    {"method": "GET", "path": "/stock/{centerCode}/{sku}", "desc": "가용 재고 조회"},
    {"method": "GET", "path": "/stock/{centerCode}/ledger", "desc": "재고 이력 조회 (기간 최대 31일)", "required": ["sellerId", "from", "to"]},
    {"method": "POST", "path": "/stock/{centerCode}/sap/sync", "desc": "SAP 재고 대사 배치", "async": true},
    {"method": "POST", "path": "/inbound/{centerCode}/asn", "desc": "입고 예정(ASN) 등록"},
    {"method": "GET", "path": "/vision/{centerCode}/inspections", "desc": "HB-Vision 검수 결과 조회 (2027 Q2 제공 예정)"}
  ],
  "error_codes": {"HB401": "파트너 키 오류", "HB409": "재고 대사 충돌", "HB422": "조회 기간 초과", "HB429": "호출 한도 초과"}
}
```
