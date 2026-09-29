#include <stdint.h>
#include <string.h>
#define NPX      2048
#define TH   38
#define MIN_MODULE_PX    3
#define QZ    40
#define MAGIC        0x48425333u
typedef struct {
    uint16_t pos[512];
    uint16_t count;
} el_t;
static int16_t gradient(const uint8_t *line, int i) {
    return (int16_t)line[i + 1] - (int16_t)line[i - 1];
}
int fe(const uint8_t *line, el_t *out) {
    int16_t prev = 0;
    out->count = 0;
    for (int i = QZ; i < NPX - QZ; i++) {
        int16_t g = gradient(line, i);
        if ((g > TH && prev <= TH) || (g < -TH && prev >= -TH)) {
            if (out->count < 512) out->pos[out->count++] = (uint16_t)i;
        }
        prev = g;
    }
    return out->count;
}
int mw(const el_t *edges, uint8_t *widths, int max_w) {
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
uint32_t cks(const uint8_t *payload, uint16_t len) {
    uint32_t h = MAGIC;
    for (uint16_t i = 0; i < len; i++) {
        h ^= payload[i];
        h *= 16777619u;
    }
    return h;
}
