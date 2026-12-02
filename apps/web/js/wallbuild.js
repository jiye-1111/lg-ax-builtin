// 벽면 맞춤가구를 하나씩 조립하는 편집기의 화면 계산 (정면도 좌표 s mm, 방 안에서 벽을 봤을 때 왼쪽 0).
// 자리·판정은 서버가 계산한다. 여기서는 끌기 붙임과 그리기용 구간만.

const SNAP_MM = 30;
const GRID_MM = 10;
const MIN_SPAN_MM = 150;

/** 끌어 옮긴 장 왼쪽 면 s: 옆 장 모서리·벽 끝 가까이(30 mm)면 붙이고, 아니면 10 mm 단위 */
export function snapS(s, w, others, L) {
  const edges = [0, L, ...others.flat()];
  let best = null;
  for (const e of edges) {
    for (const cand of [e, e - w]) { // 내 왼쪽 면이 붙거나 내 오른쪽 면이 붙거나
      const d = Math.abs(cand - s);
      if (d <= SNAP_MM && (!best || d < best.d)) best = { s: cand, d };
    }
  }
  const out = best ? best.s : Math.round(s / GRID_MM) * GRID_MM;
  return Math.max(0, Math.min(out, L - w));
}

/** 놓을 수 있는 빈 구간: 하부는 문·통로를 빼고, 상부는 창까지 뺀다 (150 mm보다 짧은 틈은 버린다) */
export function placeable(rep, band) {
  const holes = rep.openings.filter((o) => (band === "wall" ? true : o.type !== "window")).map((o) => [o.s0, o.s1]);
  const out = [];
  for (const [a, b] of rep.usage[band === "wall" ? "wall" : "base"].free) {
    let segs = [[a, b]];
    for (const [h0, h1] of holes) {
      segs = segs.flatMap(([x, y]) => (h1 <= x || h0 >= y ? [[x, y]] : [[x, h0], [h1, y]].filter(([p, q]) => q - p > 0)));
    }
    out.push(...segs.filter(([p, q]) => q - p >= MIN_SPAN_MM));
  }
  return out;
}

const STATE_KO = { placed: "배치됨", checked: "설치 조건 확인됨", kept: "기존 것 유지", missing: "아직 없음" };
/** 필수 구성 상태 이름 */
export const nextState = (s) => STATE_KO[s] || s;

/** 받침에 맞는 조사: josa("팬트리", "을를") → "팬트리를" */
export function josa(word, pair) {
  const ch = (word || "").trim().slice(-1), c = ch.charCodeAt(0);
  // 숫자로 끝나면 읽는 소리로 (영·일·삼·육·칠·팔, 십·백·천은 받침 있음)
  const has = /\d/.test(ch) ? "013678".includes(ch) : c >= 0xac00 && c <= 0xd7a3 && (c - 0xac00) % 28 > 0;
  return word + (has ? pair[0] : pair[1]);
}

/** 먼저 넣을 빌트인 가전 칩. 이미 장에 들어간 가전·장·꾸미기 가구는 빼고, fits(sku)가 참인 것만(빌트인으로 넣을 수 있는 가전),
 * 같은 모델은 처음 놓은 것 하나로 묶어 개수를 붙인다. */
export function firstChips(placed, fits) {
  const out = new Map();
  for (const x of placed) {
    const sku = String(x.sku || "");
    if (x.cab || x.in_cab || sku.startsWith("decor:") || !fits(sku)) continue;
    const c = out.get(sku);
    if (c) c.count += 1; else out.set(sku, { sku, id: x.placement_id, count: 1 });
  }
  return [...out.values()];
}

// 편집기 '고른 장 → 종류'에 넣을 프리셋: 가전 장(host가 있는 종류)·베이·거실장·자동 마감 부재는 빼고,
// 상부장은 상부장끼리, 하부 줄은 키큰장은 키큰장끼리(팬트리 ↔ 유리장)·하부장은 하부장끼리. 지금 프리셋은 뺀다.
// host는 서버가 늘 배열로 준다(빈 배열 = 가전 장 아님)
const NO_SWAP = ["corner", "island_storage", "tvwall", "low", "low_wall", "counter", "filler", "end_panel"];
export function swapKinds(presets, kinds, cab) {
  const band = cab.tier === "wall" ? "wall" : "base";
  return presets.filter((p) => {
    const k = kinds[p.kind];
    if (p.bay || k?.host?.length || NO_SWAP.includes(p.kind) || String(p.id).startsWith("living_") || p.id === cab.preset) return false;
    if ((k?.band === "wall" ? "wall" : "base") !== band) return false;
    return band === "wall" || (k?.band === "tall") === (cab.type === "tall");
  });
}
