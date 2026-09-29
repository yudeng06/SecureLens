package com.hanbittech.wms.api;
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
