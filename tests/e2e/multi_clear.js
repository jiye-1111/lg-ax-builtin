// Ctrl·Shift 여러 개 같이 옮기기 · 가구 치우기(모든 가구 ✕, 모두 치우기) · 파티션 늘리기를 실제 편집기에서
//   uv run lgb-api            (다른 창)
//   node tests/e2e/multi_clear.js [http://localhost:8000]
const { chromium } = require("playwright");
const path = require("path");

const BASE = process.argv[2] || "http://localhost:8000";
const ROOT = path.resolve(__dirname, "../..");
const SHOT = process.env.SHOT_DIR || "";
let failed = 0;
const check = (name, ok, info = "") => { if (!ok) failed += 1; console.log(`${ok ? "PASS" : "FAIL"}  ${name}${info ? "  · " + info : ""}`); };
const UP = Math.PI / 2, Y = 0;

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  await ctx.addInitScript(() => { try { localStorage.setItem("lgb.tour.v1", "1"); } catch { /* 안내만 건너뛴다 */ } });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e.stack || e).split("\n").slice(0, 3).join(" ")));
  const api = (url, body, method = "POST") => page.evaluate(async ([u, b, m]) =>
    (await fetch(u, { method: m, headers: { "Content-Type": "application/json" }, body: b ? JSON.stringify(b) : undefined })).json(), [url, body, method]);
  const V = (fn, arg) => page.evaluate(([f, a]) => new Function("v", "a", `return (${f})(v, a)`)(document.getElementById("viewer").viewer, a), [fn.toString(), arg]);
  const toScreen = (c, y = 0) => page.evaluate(([c, y]) => document.getElementById("viewer").viewer.toScreen(c, y), [c, y]);
  const menuText = () => page.evaluate(() => (document.getElementById("actBar").hidden ? "" : document.getElementById("actBar").innerText));
  const toasts = () => page.evaluate(() => document.getElementById("toast")?.textContent || "");
  const onCanvas = (p) => page.evaluate(([x, y]) => document.elementFromPoint(x, y)?.tagName === "CANVAS", p);

  await page.goto(BASE + "/#/new");
  await page.setInputFiles("#file", path.join(ROOT, "data/samples/ugscan_2026-11-18.usdz"));
  await page.click("#go");
  await page.waitForFunction(() => location.hash.startsWith("#/c/"), null, { timeout: 60000 });
  const pid = page.url().split("#/c/")[1].split("?")[0];
  const state = async () => (await api(`/api/projects/${pid}`, null, "GET")).scene_state;
  const pl = async (id) => (await state()).placements.find((q) => q.placement_id === id);
  const room = await api(`/api/projects/${pid}/room`, null, "GET");
  await api(`/api/projects/${pid}/objects/hidden`, { hidden: true, object_ids: room.objects.map((o) => o.object_id) }, "PUT");
  const put = async (x, y = Y, sku = "decor:basecab", size = [0.6, 0.85, 0.6]) =>
    (await api(`/api/projects/${pid}/placements`, { sku, center_xz: [x, y], yaw_rad: UP, snap: false, slot: false, size_m: size })).placement.placement_id;
  const A = await put(-3.4), B = await put(-2.2);
  const P = await put(-2.8, -1.6, "decor:partition", [3.6, 2.1, 0.05]);
  const S = await put(-2.8, 1.4, "decor:sofa", [2.0, 0.85, 0.9]);
  await page.reload();
  await page.waitForSelector("#libTabs", { state: "attached", timeout: 60000 });
  await page.waitForTimeout(6000);
  const cam = async () => { await V((v) => v.setCamera({ pos: [-2.8, 4.6, 4.2], target: [-2.8, 0, -0.2] })); await page.waitForTimeout(1500); };
  await cam();

  // 0) 파티션: 3.6 m로 늘려도 살 간격(약 10.5 cm)은 그대로, 개수가 는다
  await page.waitForFunction((id) => document.getElementById("viewer").viewer.partNames(id).some((n) => /^slat/.test(n)), P, { timeout: 30000 }).catch(() => {});
  const names = await V((v, id) => v.partNames(id), P);
  const slats = names.filter((n) => /^slat\d+$/.test(n)).length;
  check("3.6 m 파티션은 살이 33~35개 (12개가 벌어지지 않는다)", slats >= 33 && slats <= 35, `${slats}개 · ${names.slice(0, 6).join(",")}`);
  if (SHOT) await page.screenshot({ path: path.join(SHOT, "0-partition.png") });

  const click = async (x, y, mod = null) => {
    let p = null;
    for (const [ox, oy] of [[0, 0], [0, -0.2], [0.2, -0.2], [-0.2, -0.2], [0.2, 0], [-0.2, 0]]) {
      const q = await toScreen([x + ox, y + oy], 0.85);
      if (await onCanvas(q)) { p = q; break; }
    }
    if (!p) return false;
    const was = await menuText();
    if (mod) await page.keyboard.down(mod);
    await page.mouse.click(...p);
    if (mod) await page.keyboard.up(mod);
    await page.waitForFunction((w) => document.getElementById("actBar").innerText !== w, was, { timeout: 8000 }).catch(() => {});
    await page.waitForTimeout(400);
    return true;
  };

  // 1) 클릭 + Shift 클릭 → 2개 고름, 끌면 둘 다 같은 만큼
  await click(-3.4, Y);
  await click(-2.2, Y, "Shift");
  check("Shift+클릭으로 2개가 골라진다", (await menuText()).includes("2개 고름"), await menuText());
  if (SHOT) await page.screenshot({ path: path.join(SHOT, "1-two-selected.png") });
  const a0 = (await pl(A)).center_xz, b0 = (await pl(B)).center_xz;
  await page.mouse.move(...(await toScreen([-3.4, Y], 0.85)));
  await page.mouse.down();
  await page.mouse.move(...(await toScreen([-3.35, Y], 0.85)), { steps: 3 });
  await page.waitForTimeout(300);
  await page.mouse.move(...(await toScreen([-3.4, Y + 0.6], 0.85)), { steps: 8 });
  await page.waitForTimeout(400);
  await page.mouse.up();
  await page.waitForTimeout(3000);
  const a1 = (await pl(A)).center_xz, b1 = (await pl(B)).center_xz;
  const dA = [a1[0] - a0[0], a1[1] - a0[1]], dB = [b1[0] - b0[0], b1[1] - b0[1]];
  check("고른 둘이 같이 움직인다", Math.hypot(...dA) > 0.3 && Math.abs(dA[0] - dB[0]) < 1e-6 && Math.abs(dA[1] - dB[1]) < 1e-6, `A ${dA.map((q) => q.toFixed(3))} B ${dB.map((q) => q.toFixed(3))}`);
  check("묶지는 않는다", !(await state()).groups?.length);
  await page.keyboard.press("Control+z");
  await page.waitForTimeout(3000);
  const a2 = (await pl(A)).center_xz, b2 = (await pl(B)).center_xz;
  check("되돌리기 한 번에 둘 다 제자리", Math.hypot(a2[0] - a0[0], a2[1] - a0[1]) < 1e-6 && Math.hypot(b2[0] - b0[0], b2[1] - b0[1]) < 1e-6);
  // Ctrl+클릭으로 빼기
  await click(-3.4, Y);
  await click(-2.2, Y, "Control");
  check("Ctrl+클릭도 더한다", (await menuText()).includes("2개 고름"), await menuText());
  await click(-2.2, Y, "Control");
  check("한 번 더 Ctrl+클릭하면 빠진다", !(await menuText()).includes("개 고름"), await menuText());
  await page.keyboard.press("Escape");

  // 2) 가구 치우기: 놓은 가구에도 마우스를 올리면 ✕
  await api(`/api/projects/${pid}/objects/hidden`, { hidden: false, object_ids: room.objects.map((o) => o.object_id) }, "PUT");
  await page.reload();
  await page.waitForSelector("#libTabs", { state: "attached", timeout: 60000 });
  await page.waitForTimeout(6000);
  await cam();
  await page.click("#furn");
  await page.waitForTimeout(500);
  await page.mouse.move(...(await toScreen([-2.8, 1.4], 0.6)), { steps: 4 });
  await page.waitForTimeout(800);
  const xs = await page.evaluate(() => [...document.querySelectorAll("#furnX button")].map((b) => b.dataset.type + ":" + b.dataset.id));
  check("소파(놓은 가구)에 마우스를 올리면 ✕가 뜬다", xs.includes(`placement:${S}`), JSON.stringify(xs));
  if (SHOT) await page.screenshot({ path: path.join(SHOT, "2-hover-x.png") });
  const allBtn = await page.evaluate(() => { const b = document.getElementById("furnAll"); return !b.hidden && b.textContent; });
  check("'모두 치우기' 버튼이 보인다", allBtn === "모두 치우기", String(allBtn));
  await page.click("#furnAll");
  await page.waitForTimeout(3500);
  let ss = await state();
  const ids = new Set(ss.placements.map((q) => q.placement_id));
  check("모두 치우기: 소파·하부장은 빠지고 파티션은 남는다", !ids.has(S) && !ids.has(A) && !ids.has(B) && ids.has(P), [...ids].join(","));
  check("스캔 가구도 다 치운다", room.objects.every((o) => ss.hidden_objects.includes(o.object_id)));
  check("안내가 뜬다", (await toasts()).includes("치웠어요"), await toasts());
  check("버튼이 '모두 되돌리기'로 바뀐다", (await page.textContent("#furnAll")) === "모두 되돌리기");
  if (SHOT) await page.screenshot({ path: path.join(SHOT, "3-cleared.png") });
  await page.keyboard.press("Control+z");
  await page.waitForTimeout(3500);
  ss = await state();
  const back = new Set(ss.placements.map((q) => q.placement_id));
  check("되돌리기 한 번에 같은 가구가 그대로 돌아온다", [A, B, S, P].every((i) => back.has(i)) && !ss.hidden_objects?.length, [...back].join(","));
  await page.keyboard.press("Control+Shift+z");
  await page.waitForTimeout(3500);
  check("다시 실행하면 또 치운다", !(await state()).placements.some((q) => q.placement_id === S));

  check("화면 오류 없음", errors.length === 0, errors.join(" | "));
  await browser.close();
  console.log(failed ? `\n${failed}개 실패` : "\n모두 통과");
  process.exit(failed ? 1 : 0);
})();
