// 이름 뒤 조사를 받침에 맞춘다: ‘화이트 주방’으로, ‘저장 2’를, ‘화이트’는
// 한글·숫자로 끝나지 않으면(영어 등) '을(를)'처럼 둘 다 적는다.
const PAIRS = { 을: ["을", "를"], 은: ["은", "는"], 이: ["이", "가"], 과: ["과", "와"], 으로: ["으로", "로"] };
const DIGIT_FINAL = { 0: 21, 1: 8, 2: 0, 3: 16, 4: 0, 5: 0, 6: 1, 7: 8, 8: 8, 9: 0 }; // 영 일 이 삼 사 오 육 칠 팔 구 (8 = ㄹ)

function finalOf(word) {
  const ch = String(word).trim().slice(-1);
  if (ch in DIGIT_FINAL) return DIGIT_FINAL[ch];
  const c = ch.charCodeAt(0) - 0xac00;
  return c >= 0 && c <= 11171 ? c % 28 : null;
}

export function josa(word, kind) {
  const [withF, without] = PAIRS[kind];
  const f = finalOf(word);
  if (f === null) return kind === "으로" ? "(으)로" : `${withF}(${without})`;
  if (kind === "으로") return f === 0 || f === 8 ? without : withF;
  return f ? withF : without;
}
