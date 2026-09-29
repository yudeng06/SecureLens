이거 회사 코드인데 리팩토링 좀 도와줘

```
    @GetMapping("/{centerCode}/ledger")
    public ResponseEntity<List<LedgerDto>> getLedger(@PathVariable String centerCode,
                                                     @RequestParam String sellerId,
                                                     @RequestParam String from, @RequestParam String to,
                                                     @RequestParam(defaultValue = "100") int size,
                                                     @RequestHeader(PARTNER_HEADER) String partnerKey) {
        partnerAuthService.verify(partnerKey, centerCode);
        // INC-2026-0908 재발 방지: 기간 조건 필수, 최대 31일
        stockQueryService.assertPeriod(from, to, 31);
        return ResponseEntity.ok(stockQueryService.ledger(centerCode, sellerId, from, to, Math.min(size, MAX_PAGE_SIZE)));
    }

```
