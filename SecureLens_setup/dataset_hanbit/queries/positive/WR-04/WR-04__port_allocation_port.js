// 재고 배정 로직 (개인 사이드 프로젝트용으로 옮김)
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
