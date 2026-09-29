/*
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
