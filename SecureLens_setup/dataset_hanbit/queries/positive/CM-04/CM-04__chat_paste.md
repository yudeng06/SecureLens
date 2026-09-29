이거 회사 코드인데 리팩토링 좀 도와줘

```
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

```
