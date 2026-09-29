// price engine rewrite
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
