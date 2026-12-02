// 가구 밀착·그룹 이동을 실제 편집기에서: 서버를 켠 뒤 실행
//   uv run lgb-api            (다른 창)
//   node tests/e2e/collide_group.js [http://localhost:8000]
// 1) 하부장을 옆 장 쪽으로 빠르게 끌면 통과하지 않고 옆면에 맞닿는다 (안내: '…와 닿았어요')
// 2) 위에 걸린 상부장은 하부장을 막지 않는다
// 3) Ctrl+클릭 세 장 → Ctrl+G → 한꺼번에 끌기 → 하나가 벽에 닿으면 다 같이 멈춘다. 냉장고는 그대로
// 4) 새로고침해도 그룹이 남고, 되돌리기로 그룹 이동이 돌아가고, 그룹 해제 후에는 하나씩 옮겨진다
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
  const toScreen = (c, y = 0) => page.evaluate(([c, y]) => document.getElementById("viewer").viewer.toScreen(c, y), [c, y]);
  const menuText = () => page.evaluate(() => (document.getElementById("actBar").hidden ? "" : document.getElementById("actBar").innerText));
  const toasts = () => page.evaluate(() => document.getElementById("toast")?.textContent || "");
  const onCanvas = (p) => page.evaluate(([x, y]) => document.elementFromPoint(x, y)?.tagName === "CANVAS", p);

  await page.goto(BASE + "/#/");
  await page.setInputFiles("#file", path.join(ROOT, "data/samples/ugscan_2026-11-18.usdz"));
  await page.click("#go");
  await page.waitForFunction(() => location.hash.startsWith("#/c/"), null, { timeout: 60000 });
  const pid = page.url().split("#/c/")[1].split("?")[0];
  const state = async () => (await api(`/api/projects/${pid}`, null, "GET")).scene_state;
  const pl = async (id) => (await state()).placements.find((q) => q.placement_id === id);
  const room = await api(`/api/projects/${pid}/room`, null, "GET");
  await api(`/api/projects/${pid}/objects/hidden`, { hidden: true, object_ids: room.objects.map((o) => o.object_id) }, "PUT"); // 빈 거실에서
  const put = async (x, y = Y, sku = "decor:basecab", size = [0.6, 0.85, 0.6]) =>
    (await api(`/api/projects/${pid}/placements`, { sku, center_xz: [x, y], yaw_rad: UP, snap: false, slot: false, size_m: size })).placement.placement_id;
  const A = await put(-3.2), B = await put(-2.0), D = await put(-3.8);
  const U = await put(-1.0, Y, "decor:cab_wall", [0.6, 0.7, 0.35]);
  await api(`/api/projects/${pid}/placements/${U}`, { base_m: 1.45 }, "PATCH");
  const F = (await api(`/api/projects/${pid}/placements`, { sku: "G646GBB031", center_xz: [-1.5, -2.5], yaw_rad: 0, snap: false })).placement;
  await page.reload();
  await page.waitForSelector("#libTabs", { state: "attached", timeout: 60000 });
  await page.waitForTimeout(5000);
  // 장들이 크게 보이게 가까이 (아래 메뉴에 가리지 않게)
  const zoomIn = async () => { // 장 줄을 위에서 비스듬히 크게 (아래 메뉴·오른쪽 카드에 가리지 않게)
    await page.evaluate(() => document.getElementById("viewer").viewer.setCamera({ pos: [-3.2, 4.2, 3.6], target: [-3.2, 0, -0.4] }));
    await page.waitForTimeout(1200);
  };
  await zoomIn();

  // 3D 위 버튼(아래 메뉴)을 누르지 않게, 그 점이 캔버스일 때만 누른다
  const select = async (x, y = Y, ctrl = false) => {
    let p = null;
    for (const [ox, oy] of [[0, 0], [0, -0.2], [0.2, -0.2], [-0.2, -0.2], [0.2, 0], [-0.2, 0]]) {
      const q = await toScreen([x + ox, y + oy], 0.85);
      if (await onCanvas(q)) { p = q; break; }
    }
    if (!p) { console.log("  (메뉴가 가려서 못 누름)", x, y); return false; }
    if (ctrl) { // Ctrl+클릭은 한 번만 (두 번 누르면 빠진다). 메뉴가 바뀔 때까지 기다린다
      const was = await menuText();
      await page.keyboard.down("Control");
      await page.mouse.click(...p);
      await page.keyboard.up("Control");
      await page.waitForFunction((w) => document.getElementById("actBar").innerText !== w, was, { timeout: 8000 }).catch(() => {});
      return true;
    }
    for (let i = 0; i < 5; i++) {
      await page.mouse.click(...p);
      await page.waitForTimeout(1500);
      if ((await menuText()).length) return true;
    }
    return false;
  };
  const drag = async (from, to, steps = 1) => {
    await page.mouse.move(...(await toScreen(from, 0.85)));
    await page.mouse.down();
    await page.mouse.move(...(await toScreen([from[0] + 0.05, from[1]], 0.85)), { steps: 3 }); // 잡히기
    await page.waitForTimeout(300);
    await page.mouse.move(...(await toScreen(to, 0.85)), { steps }); // 한 번에 멀리 (빠르게 끌기)
    await page.waitForTimeout(500);
    await page.mouse.up();
    await page.waitForTimeout(2500);
  };

  // 1) 밀착
  check("하부장 A가 골라진다", await select(-3.2));
  await drag([-3.2, Y], [-0.3, Y], 1);
  const a1 = await pl(A), b1 = await pl(B);
  check("빠르게 끌어도 B를 통과하지 않고 옆면에 맞닿는다", Math.abs(a1.center_xz[0] - -2.6) < 0.002, `A x ${a1.center_xz[0].toFixed(4)}`);
  check("B는 밀리지 않는다", Math.abs(b1.center_xz[0] - -2.0) < 1e-6);
  check("폭·깊이 그대로", a1.size_m[0] === 0.6 && a1.size_m[2] === 0.6);
  check("닿은 대상을 알려 준다", (await toasts()).includes("닿았어요"), await toasts());
  if (SHOT) await page.screenshot({ path: path.join(SHOT, "1-flush.png") });

  // 2) 상부장 아래로는 지나간다
  check("하부장 B가 골라진다", await select(-2.0));
  await drag([-2.0, Y], [-1.0, Y], 6);
  const b2 = await pl(B);
  check("상부장 밑으로 하부장이 들어간다", b2.center_xz[0] > -1.25, `B x ${b2.center_xz[0].toFixed(3)}`);

  await api(`/api/projects/${pid}/placements/${U}`, null, "DELETE"); // 상부장 밑에 든 B를 누르면 상부장이 먼저 잡혀서 치운다
  await page.keyboard.press("Escape");
  await page.waitForTimeout(3500);
  // 3) Ctrl+클릭 세 장 → Ctrl+G
  await select(-3.8);
  await select(-2.6, Y, true);
  await select(b2.center_xz[0], Y, true);
  check("세 장을 고르면 '그룹 만들기'가 뜬다", (await menuText()).includes("그룹 만들기 (3)"), await menuText());
  await page.keyboard.press("Control+g");
  await page.waitForTimeout(2500);
  let ss = await state();
  check("Ctrl+G로 그룹이 저장된다", ss.groups?.length === 1 && ss.groups[0].ids.length === 3, JSON.stringify(ss.groups));
  if (SHOT) await page.screenshot({ path: path.join(SHOT, "2-grouped.png") });
  const before = Object.fromEntries(await Promise.all([A, B, D].map(async (i) => [i, (await pl(i)).center_xz])));
  await select(-3.8);
  check("그룹 가구를 누르면 '그룹 해제'가 보인다", (await menuText()).includes("그룹 해제"), await menuText());
  await drag([-3.8, Y], [-9.0, Y], 1); // 왼쪽 벽 너머까지 한 번에
  const after = Object.fromEntries(await Promise.all([A, B, D].map(async (i) => [i, (await pl(i)).center_xz])));
  const dx = after[D][0] - before[D][0];
  check("그룹이 함께 움직인다", dx < -1.0, `dx ${dx.toFixed(3)}`);
  check("간격·방향 그대로 (모두 같은 만큼)", [A, B].every((i) => Math.abs(after[i][0] - before[i][0] - dx) < 1e-6 && Math.abs(after[i][1] - before[i][1] - (after[D][1] - before[D][1])) < 1e-6));
  const dv = await pl(D);
  check("벽을 지나가지 않는다 (판정에도 벽 뚫음이 없다)", after[D][0] > -5.7 && !dv.reasons.some((q) => q.code === "hits_wall"), `D ${JSON.stringify(dv.center_xz)} yaw ${dv.yaw_rad} · ${dv.verdict} ${JSON.stringify(dv.reasons)}`);
  const f1 = await pl(F.placement_id);
  check("고르지 않은 냉장고는 그대로", Math.hypot(f1.center_xz[0] - F.center_xz[0], f1.center_xz[1] - F.center_xz[1]) < 1e-6);
  if (SHOT) await page.screenshot({ path: path.join(SHOT, "3-group-wall.png") });

  // 4) 새로고침 · 되돌리기 · 해제
  await page.reload();
  await page.waitForSelector("#libTabs", { state: "attached", timeout: 60000 });
  await page.waitForTimeout(5000);
  await zoomIn();
  check("새로고침해도 그룹이 남는다", (await state()).groups?.length === 1);
  await page.keyboard.press("Control+z");
  await page.waitForTimeout(500);
  await select(after[D][0]);
  check("새로고침 뒤에도 그룹 가구를 누르면 '그룹 해제'", (await menuText()).includes("그룹 해제"), await menuText());
  await page.keyboard.press("Control+Shift+g");
  await page.waitForTimeout(2500);
  ss = await state();
  check("그룹 해제", (ss.groups || []).length === 0);
  await select(after[A][0]);
  await drag(after[A], [after[A][0], Y + 0.8], 6);
  const a3 = await pl(A), b3 = await pl(B);
  check("해제 후 A만 따로 옮겨진다", a3.center_xz[1] > Y + 0.5 && Math.abs(b3.center_xz[1] - after[B][1]) < 1e-6, `A ${a3.center_xz.map((v) => v.toFixed(2))}`);
  await page.keyboard.press("Control+z");
  await page.waitForTimeout(2500);
  check("되돌리기: A가 원래 자리로", Math.hypot((await pl(A)).center_xz[0] - after[A][0], (await pl(A)).center_xz[1] - after[A][1]) < 1e-4);
  await page.keyboard.press("Control+z");
  await page.waitForTimeout(2500);
  check("되돌리기: 그룹이 다시 묶인다", (await state()).groups?.length === 1);
  check("오류 없음", errors.length === 0, errors.join(" | "));
  await api(`/api/projects/${pid}`, null, "DELETE").catch(() => {});
  await browser.close();
  process.exit(failed ? 1 : 0);
})();
