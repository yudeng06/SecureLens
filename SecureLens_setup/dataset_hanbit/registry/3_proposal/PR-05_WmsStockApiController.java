package com.hanbittech.wms.api;

/*
 * HB-WMS 3.0 재고 연동 API - (주)미래로지스 제안 데모
 * SAP ERP 및 외부 TMS 가 호출하는 실시간 재고 API
 * (주)한빛테크 2급 기밀
 */
import java.util.List;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v3/stock")
public class WmsStockApiController {

    private static final int MAX_PAGE_SIZE = 500;
    private static final String PARTNER_HEADER = "X-HB-Partner-Key";
    private final StockQueryService stockQueryService;
    private final PartnerAuthService partnerAuthService;

    public WmsStockApiController(StockQueryService s, PartnerAuthService p) {
        this.stockQueryService = s;
        this.partnerAuthService = p;
    }

    @GetMapping("/{centerCode}/{sku}")
    public ResponseEntity<StockDto> getStock(@PathVariable String centerCode, @PathVariable String sku,
                                             @RequestHeader(PARTNER_HEADER) String partnerKey) {
        partnerAuthService.verify(partnerKey, centerCode);
        return ResponseEntity.ok(stockQueryService.findAvailable(centerCode, sku));
    }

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

    @PostMapping("/{centerCode}/sap/sync")
    public ResponseEntity<SyncResult> syncFromSap(@PathVariable String centerCode, @RequestBody SapStockBatch batch,
                                                  @RequestHeader(PARTNER_HEADER) String partnerKey) {
        partnerAuthService.verify(partnerKey, centerCode);
        return ResponseEntity.accepted().body(stockQueryService.reconcile(centerCode, batch));
    }
}
