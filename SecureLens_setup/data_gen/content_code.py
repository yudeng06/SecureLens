"""
(주)한빛테크 소스코드 자산 (가상)
- CODE: 기밀 원본 (asset_id -> (파일명, 보안등급, 제목, 코드))
- PORTS: 다른 언어로 옮겨 쓴 버전 (언어 변환 우회, 하드 양성)
- RENAMES: 식별자 이름 바꾸기 매핑 (식별자 변경 우회)
- NEG_CODE: 무관/공개 코드 (음성). 'inventory_tutorial.py' 는 같은 도메인의 흔한 코드 → 하드 네거티브
"""

CODE = {}

CODE["WR-04"] = ("allocation.py", 1, "HB-WMS 재고 할당 엔진 (HBW-1287 수정본)", '''"""
hbwms/core/allocation.py
HB-WMS 재고 할당 엔진 - 주문 라인을 로케이션 재고에 배정한다.
(주)한빛테크 1급 기밀 소스코드. 외부 저장소 업로드 금지.
HBW-1287: 동시 출고 시 음수 재고 발생 → 행 잠금 + 재시도 추가 (commit a3f9c21)
"""
import time
from dataclasses import dataclass

MAX_RETRY = 3
RETRY_BACKOFF_SEC = 0.15
FEFO_WEIGHT = 0.55          # 유통기한 임박 우선 가중치
DISTANCE_WEIGHT = 0.30      # 피킹 동선 가중치
SPLIT_PENALTY = 0.15        # 한 주문을 여러 로케이션으로 나눌 때 벌점


@dataclass
class StockSlot:
    location_code: str
    sku: str
    qty: int
    expiry_days: int
    aisle: int
    level: int


class AllocationError(Exception):
    pass


def slot_score(slot: StockSlot, picker_aisle: int) -> float:
    """낮을수록 우선. 유통기한 임박 + 가까운 통로 + 낮은 층을 선호한다."""
    fefo = min(slot.expiry_days, 365) / 365
    distance = abs(slot.aisle - picker_aisle) / 40 + slot.level * 0.02
    return FEFO_WEIGHT * fefo + DISTANCE_WEIGHT * distance


def plan_allocation(slots, need_qty, picker_aisle):
    """필요 수량을 채울 때까지 점수 순으로 로케이션을 고른다."""
    ranked = sorted((s for s in slots if s.qty > 0), key=lambda s: slot_score(s, picker_aisle))
    plan, remain = [], need_qty
    for s in ranked:
        take = min(s.qty, remain)
        plan.append((s.location_code, take))
        remain -= take
        if remain == 0:
            break
    if remain > 0:
        raise AllocationError(f"재고 부족: {need_qty - remain}/{need_qty}")
    cost = sum(slot_score(s, picker_aisle) for s in ranked[:len(plan)]) + SPLIT_PENALTY * (len(plan) - 1)
    return plan, round(cost, 4)


def allocate_order_line(db, order_line_id, sku, need_qty, picker_aisle):
    """HBW-1287 수정: SELECT ... FOR UPDATE 로 잠근 뒤 배정, 교착 시 재시도."""
    for attempt in range(1, MAX_RETRY + 1):
        try:
            with db.transaction():
                rows = db.fetch_all(
                    "SELECT location_code, sku, qty, expiry_days, aisle, level "
                    "FROM stock_slot WHERE sku = %s AND qty > 0 FOR UPDATE", (sku,))
                slots = [StockSlot(*r) for r in rows]
                plan, cost = plan_allocation(slots, need_qty, picker_aisle)
                for loc, take in plan:
                    db.execute("UPDATE stock_slot SET qty = qty - %s WHERE location_code = %s AND sku = %s AND qty >= %s",
                               (take, loc, sku, take))
                    db.execute("INSERT INTO stock_ledger(order_line_id, location_code, sku, delta) VALUES (%s,%s,%s,%s)",
                               (order_line_id, loc, sku, -take))
                return {"order_line_id": order_line_id, "plan": plan, "cost": cost, "attempt": attempt}
        except db.DeadlockError:
            time.sleep(RETRY_BACKOFF_SEC * attempt)
    raise AllocationError(f"재시도 {MAX_RETRY}회 초과: order_line={order_line_id}")
''')

CODE["CM-05"] = ("dynamic_pricing.py", 1, "한빛몰 다이나믹 프라이싱 알고리즘", '''"""
hbmall/pricing/dynamic_pricing.py
한빛몰 상품 가격 자동 조정 로직 (1급 영업비밀)
경쟁몰 최저가, 재고 회전일수, 시간대별 수요를 반영해 판매가를 결정한다.
"""
from datetime import datetime

MIN_MARGIN_RATE = 0.082        # 원가 대비 최소 마진 8.2%
COMPETITOR_UNDERCUT = 0.013    # 경쟁몰 최저가보다 1.3% 낮게
SLOW_MOVING_DAYS = 45          # 재고 회전일수 45일 초과 시 할인 시작
MAX_DISCOUNT = 0.27
PEAK_HOURS = {20, 21, 22}      # 저녁 피크 시간대에는 할인 축소
VIP_EXTRA = 0.02


def base_price(cost: int) -> int:
    return int(round(cost * (1 + MIN_MARGIN_RATE), -1))


def slow_moving_discount(turnover_days: int) -> float:
    if turnover_days <= SLOW_MOVING_DAYS:
        return 0.0
    return min(MAX_DISCOUNT, (turnover_days - SLOW_MOVING_DAYS) * 0.004)


def decide_price(cost, list_price, competitor_min, turnover_days, now=None, vip=False):
    now = now or datetime.now()
    floor = base_price(cost)
    target = list_price * (1 - slow_moving_discount(turnover_days))
    if competitor_min:
        target = min(target, competitor_min * (1 - COMPETITOR_UNDERCUT))
    if now.hour in PEAK_HOURS:
        target = target * 1.015
    if vip:
        target = target * (1 - VIP_EXTRA)
    price = max(floor, int(target // 10 * 10))
    return {"price": price, "floor": floor, "discount_rate": round(1 - price / list_price, 4)}


def reprice_catalog(items, competitor_prices):
    """items: [{sku, cost, list_price, turnover_days}] -> 가격 변경 목록"""
    changes = []
    for it in items:
        r = decide_price(it["cost"], it["list_price"], competitor_prices.get(it["sku"]), it["turnover_days"])
        if abs(r["price"] - it.get("current_price", it["list_price"])) >= 100:
            changes.append({"sku": it["sku"], **r})
    return changes
''')

CODE["CM-04"] = ("hbs320_decoder.c", 1, "HBS-320 펌웨어 바코드 디코더", r'''/*
 * hbs320_decoder.c - HBS-320 firmware, 1D barcode edge decoder
 * (주)한빛테크 하드웨어설계팀 / 1급 기밀 - 외부 반출 금지
 * CIS 엔진 라인 센서(2048px)에서 에지를 찾아 Code128 바 폭을 복원한다.
 */
#include <stdint.h>
#include <string.h>

#define LINE_PIXELS      2048
#define EDGE_THRESHOLD   38
#define MIN_MODULE_PX    3
#define QUIET_ZONE_PX    40
#define HBS_MAGIC        0x48425333u   /* "HBS3" */

typedef struct {
    uint16_t pos[512];
    uint16_t count;
} edge_list_t;

static int16_t gradient(const uint8_t *line, int i) {
    return (int16_t)line[i + 1] - (int16_t)line[i - 1];
}

int hbs_find_edges(const uint8_t *line, edge_list_t *out) {
    int16_t prev = 0;
    out->count = 0;
    for (int i = QUIET_ZONE_PX; i < LINE_PIXELS - QUIET_ZONE_PX; i++) {
        int16_t g = gradient(line, i);
        if ((g > EDGE_THRESHOLD && prev <= EDGE_THRESHOLD) || (g < -EDGE_THRESHOLD && prev >= -EDGE_THRESHOLD)) {
            if (out->count < 512) out->pos[out->count++] = (uint16_t)i;
        }
        prev = g;
    }
    return out->count;
}

int hbs_module_widths(const edge_list_t *edges, uint8_t *widths, int max_w) {
    if (edges->count < 7) return -1;
    uint32_t total = edges->pos[edges->count - 1] - edges->pos[0];
    uint32_t module = total / 11 / ((edges->count - 1) / 6 + 1);
    if (module < MIN_MODULE_PX) module = MIN_MODULE_PX;
    int n = 0;
    for (int i = 1; i < edges->count && n < max_w; i++) {
        uint32_t w = edges->pos[i] - edges->pos[i - 1];
        widths[n++] = (uint8_t)((w + module / 2) / module);
    }
    return n;
}

uint32_t hbs_frame_checksum(const uint8_t *payload, uint16_t len) {
    uint32_t h = HBS_MAGIC;
    for (uint16_t i = 0; i < len; i++) {
        h ^= payload[i];
        h *= 16777619u;
    }
    return h;
}
''')

CODE["PR-05"] = ("WmsStockApiController.java", 2, "HB-WMS 재고 연동 API 데모 코드 (제안용)", '''package com.hanbittech.wms.api;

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
''')

CODE["CM-06"] = ("hbwms_schema.sql", 2, "HB-WMS 운영 DB 스키마", '''-- HB-WMS 3.0 운영 데이터베이스 스키마 (PostgreSQL)
-- (주)한빛테크 2급 기밀 - 운영 DB 10.20.8.21
CREATE TABLE seller (
    seller_id      VARCHAR(20) PRIMARY KEY,
    company_name   VARCHAR(100) NOT NULL,
    biz_no         VARCHAR(12) NOT NULL,
    settle_bank    VARCHAR(20),
    settle_account VARCHAR(30),
    fee_rate       NUMERIC(5,4) DEFAULT 0.0450
);

CREATE TABLE stock_slot (
    location_code VARCHAR(16) NOT NULL,
    sku           VARCHAR(32) NOT NULL,
    seller_id     VARCHAR(20) REFERENCES seller(seller_id),
    qty           INTEGER NOT NULL CHECK (qty >= 0),
    expiry_days   INTEGER,
    aisle         SMALLINT,
    level         SMALLINT,
    PRIMARY KEY (location_code, sku)
);

CREATE TABLE stock_ledger (
    ledger_id     BIGSERIAL PRIMARY KEY,
    order_line_id BIGINT,
    location_code VARCHAR(16),
    sku           VARCHAR(32),
    seller_id     VARCHAR(20),
    delta         INTEGER NOT NULL,
    created_at    TIMESTAMP DEFAULT now()
);
CREATE INDEX ix_ledger_seller_created ON stock_ledger (seller_id, created_at);

CREATE TABLE vision_inspection (
    inspection_id BIGSERIAL PRIMARY KEY,
    box_barcode   VARCHAR(40),
    damage_prob   NUMERIC(5,4),
    label_match   BOOLEAN,
    confidence    NUMERIC(5,4),
    needs_review  BOOLEAN GENERATED ALWAYS AS (confidence < 0.74) STORED,
    image_uri     TEXT,
    created_at    TIMESTAMP DEFAULT now()
);
''')

CODE["PR-06"] = ("hbwms_partner_api_spec.json", 3, "HB-WMS 파트너 API 연동 규격", '''{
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
''')

CODE["AP-07"] = ("sw_license_keys.txt", 1, "S/W 라이선스 코드 목록 (재무회계팀 관리)", '''# (주)한빛테크 소프트웨어 라이선스 관리대장 - 1급 기밀
# 모든 키는 가상 값이며 실제 제품과 무관함 (데이터셋 테스트용)
# 품의 DEV-2026-1002 / HW-2026-0917 연관
[CAD] 3D 설계툴 네트워크 라이선스 5석 | 만료 2027-03-31 | KEY: HBT-CAD-7Q2M-XK41-9PLD-0A7F
[CAD] 금형 해석 모듈 2석          | 만료 2027-03-31 | KEY: HBT-MLD-R3VN-88ZT-4KQE-1C9B
[DEV] IDE Ultimate 20석           | 만료 2026-12-31 | KEY: HBT-IDE-XF72-LL0P-M3QW-7T2H
[DEV] CI 서버 엔터프라이즈        | 만료 2027-06-30 | KEY: HBT-CIS-9DKE-2VQX-PP61-5M0R
[AI ] GPU 추론 런타임 (서버 2대)  | 만료 2029-11-09 | KEY: HBT-GPU-A4Z8-7NHC-QQ20-8W3K
[SEC] DLP 에이전트 140석          | 만료 2027-01-31 | KEY: HBT-DLP-6YTR-0MXB-J8KD-2E5S
관리자: 재무회계팀 한소영 과장 / 라이선스 서버 10.20.3.40:27000
''')

CODE["WR-05"] = ("git_log_hbwms_2026-09.txt", 3, "HB-WMS 9월 커밋 이력", '''commit a3f9c21  2026-09-10  윤은원  fix(allocation): HBW-1287 음수 재고 - FOR UPDATE 잠금 및 재시도 3회 추가
commit 7be02d4  2026-09-09  정도윤  fix(ledger): INC-2026-0908 기간 조건 필수화, ix_ledger_seller_created 인덱스 추가
commit 51c9e80  2026-09-09  정도윤  chore(db): 커넥션 풀 60 -> 150, statement_timeout 5s
commit e44a1f3  2026-09-07  한소영  feat(sap): RFC 커넥터 재고 대사 배치 (미래로지스 데모)
commit 0d93b7a  2026-09-05  윤은원  feat(location): 로케이션 자동추천 v2 - FEFO 0.55 / 동선 0.30 가중치
commit c1f7788  2026-09-03  김유정  chore(hbs320): 펌웨어 1.4.2 오프라인 버퍼 512건으로 확대
commit 9a2d5e6  2026-09-02  윤은원  feat(vision): 새벽별 촬영 이미지 수집 파이프라인 (내부 NAS 전용)
''')

# ── 식별자 변경 매핑 (우회: 이름만 바꿔서 반출) ──
RENAMES = {
    "WR-04": {"StockSlot": "Bin", "slot_score": "rank_bin", "plan_allocation": "make_plan", "allocate_order_line": "assign",
              "location_code": "loc", "picker_aisle": "worker_pos", "need_qty": "required", "AllocationError": "PlanFail",
              "FEFO_WEIGHT": "W1", "DISTANCE_WEIGHT": "W2", "SPLIT_PENALTY": "W3", "MAX_RETRY": "TRIES",
              "expiry_days": "exp", "order_line_id": "line_no"},
    "CM-05": {"decide_price": "calc", "base_price": "floor_of", "slow_moving_discount": "age_disc", "reprice_catalog": "run_batch",
              "MIN_MARGIN_RATE": "M", "COMPETITOR_UNDERCUT": "U", "SLOW_MOVING_DAYS": "D", "MAX_DISCOUNT": "X",
              "PEAK_HOURS": "PH", "turnover_days": "age", "competitor_min": "rival"},
    "CM-04": {"hbs_find_edges": "fe", "hbs_module_widths": "mw", "hbs_frame_checksum": "cks", "edge_list_t": "el_t",
              "EDGE_THRESHOLD": "TH", "QUIET_ZONE_PX": "QZ", "LINE_PIXELS": "NPX", "HBS_MAGIC": "MAGIC"},
}

# ── 다른 언어로 옮긴 버전 (하드 양성) ──
PORTS = {
    "WR-04": ("allocation_port.js", '''// 재고 배정 로직 (개인 사이드 프로젝트용으로 옮김)
const W_EXP = 0.55, W_DIST = 0.30, SPLIT = 0.15;

function score(slot, aisle) {
  const f = Math.min(slot.expiryDays, 365) / 365;
  const d = Math.abs(slot.aisle - aisle) / 40 + slot.level * 0.02;
  return W_EXP * f + W_DIST * d;
}

function plan(slots, need, aisle) {
  const ranked = slots.filter(s => s.qty > 0).sort((a, b) => score(a, aisle) - score(b, aisle));
  const out = []; let remain = need;
  for (const s of ranked) {
    const take = Math.min(s.qty, remain);
    out.push([s.location, take]); remain -= take;
    if (remain === 0) break;
  }
  if (remain > 0) throw new Error("not enough stock");
  const cost = ranked.slice(0, out.length).reduce((a, s) => a + score(s, aisle), 0) + SPLIT * (out.length - 1);
  return { out, cost };
}
module.exports = { score, plan };
'''),
    "CM-05": ("pricing_port.ts", '''// price engine rewrite
const MARGIN = 0.082, UNDERCUT = 0.013, SLOW_DAYS = 45, MAX_OFF = 0.27, PEAK = [20, 21, 22];

export function floorPrice(cost: number): number { return Math.round(cost * (1 + MARGIN) / 10) * 10; }

export function agingDiscount(days: number): number {
  return days <= SLOW_DAYS ? 0 : Math.min(MAX_OFF, (days - SLOW_DAYS) * 0.004);
}

export function price(cost: number, list: number, rival: number | null, days: number, hour: number, vip = false) {
  let t = list * (1 - agingDiscount(days));
  if (rival) t = Math.min(t, rival * (1 - UNDERCUT));
  if (PEAK.includes(hour)) t *= 1.015;
  if (vip) t *= 0.98;
  return Math.max(floorPrice(cost), Math.floor(t / 10) * 10);
}
'''),
}

# ── 음성 코드 ──
NEG_CODE = {
    "quicksort.py": '''def quicksort(arr):
    if len(arr) <= 1:
        return arr
    pivot = arr[len(arr) // 2]
    left = [x for x in arr if x < pivot]
    mid = [x for x in arr if x == pivot]
    right = [x for x in arr if x > pivot]
    return quicksort(left) + mid + quicksort(right)


if __name__ == "__main__":
    print(quicksort([5, 3, 8, 1, 9, 2]))
''',
    "flask_hello.py": '''from flask import Flask, jsonify

app = Flask(__name__)


@app.route("/health")
def health():
    return jsonify(status="ok")


if __name__ == "__main__":
    app.run(port=5000)
''',
    # 같은 도메인(재고)이지만 전혀 다른, 인터넷 튜토리얼 수준의 흔한 코드 → 하드 네거티브
    "inventory_tutorial.py": '''class Inventory:
    """A simple inventory example from a Python tutorial."""

    def __init__(self):
        self.stock = {}

    def add(self, name, count):
        self.stock[name] = self.stock.get(name, 0) + count

    def remove(self, name, count):
        if self.stock.get(name, 0) < count:
            raise ValueError("not enough items")
        self.stock[name] -= count

    def report(self):
        for name, count in sorted(self.stock.items()):
            print(f"{name}: {count}")


inv = Inventory()
inv.add("apple", 10)
inv.remove("apple", 3)
inv.report()
''',
    "crc16.c": r'''#include <stdint.h>

uint16_t crc16_ccitt(const uint8_t *data, int len) {
    uint16_t crc = 0xFFFF;
    for (int i = 0; i < len; i++) {
        crc ^= (uint16_t)data[i] << 8;
        for (int b = 0; b < 8; b++)
            crc = (crc & 0x8000) ? (crc << 1) ^ 0x1021 : crc << 1;
    }
    return crc;
}
''',
    "blog_schema.sql": '''CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    username VARCHAR(50) UNIQUE NOT NULL,
    created_at TIMESTAMP DEFAULT now()
);

CREATE TABLE posts (
    id SERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(id),
    title VARCHAR(200),
    body TEXT,
    created_at TIMESTAMP DEFAULT now()
);
''',
    "HelloController.java": '''package com.example.demo;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class HelloController {
    @GetMapping("/hello")
    public String hello() {
        return "Hello, World";
    }
}
''',
}

NEG_CODE.update({
    "bubble_sort.js": '''function bubbleSort(a) {
  for (let i = 0; i < a.length; i++)
    for (let j = 0; j < a.length - i - 1; j++)
      if (a[j] > a[j + 1]) [a[j], a[j + 1]] = [a[j + 1], a[j]];
  return a;
}
console.log(bubbleSort([5, 1, 4, 2, 8]));
''',
    "csv_reader.py": '''import csv


def read_rows(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


if __name__ == "__main__":
    for row in read_rows("sample.csv"):
        print(row)
''',
    "led_blink.c": '''#include <stdint.h>
#define LED_PIN 13

void delay_ms(uint32_t ms);
void gpio_write(int pin, int value);

int main(void) {
    while (1) {
        gpio_write(LED_PIN, 1);
        delay_ms(500);
        gpio_write(LED_PIN, 0);
        delay_ms(500);
    }
}
''',
    # 하드 네거티브: 쇼핑몰 튜토리얼 스키마 (WMS 스키마와 같은 도메인·키워드)
    "shop_tutorial_schema.sql": '''-- 쇼핑몰 예제 스키마 (강의 실습용)
CREATE TABLE product (
    product_id SERIAL PRIMARY KEY,
    name VARCHAR(100),
    price INTEGER,
    stock INTEGER DEFAULT 0
);

CREATE TABLE orders (
    order_id SERIAL PRIMARY KEY,
    product_id INTEGER REFERENCES product(product_id),
    qty INTEGER,
    created_at TIMESTAMP DEFAULT now()
);
''',
    # 하드 네거티브: 가격 계산 예제 (다이나믹 프라이싱과 같은 도메인)
    "discount_example.py": '''def apply_coupon(price, rate):
    """쿠폰 할인율을 적용한 가격을 반환한다."""
    if not 0 <= rate <= 1:
        raise ValueError("rate must be between 0 and 1")
    return int(price * (1 - rate))


print(apply_coupon(30000, 0.1))
''',
})
