// 같은 간격으로 늘어선 부품(파티션 살 등)을 새 폭에 맞춰 다시 늘어놓는다.
// 부품마다 자리만 비율로 늘리면 폭을 키울 때 살 사이가 벌어져 반대편이 훤히 보인다.
// 그래서 양 끝 여유와 살 간격은 기준 모델 그대로 두고 개수를 늘리거나 줄인다.

/** xs = 기준 모델의 부품 x 자리(작은 것부터), refW = 기준 폭, w = 새 폭 → 새 x 자리들 */
export function rowXs(xs, refW, w) {
  if (!xs.length) return [];
  if (xs.length === 1) return [xs[0] * (w / refW)];
  const edge = refW / 2 - Math.max(Math.abs(xs[0]), Math.abs(xs.at(-1))); // 바깥 살과 틀 끝 사이
  const p0 = (xs.at(-1) - xs[0]) / (xs.length - 1);
  const span = Math.max(0, w - 2 * edge);
  const n = Math.max(2, Math.round(span / p0) + 1);
  const p = span / (n - 1); // 남는 길이는 간격에 고루 나눈다 (끝에 반쪽 칸이 생기지 않게)
  return Array.from({ length: n }, (_, i) => -span / 2 + i * p);
}
