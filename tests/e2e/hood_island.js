// 인덕션과 후드 점검 (docs/specs/cooktop-hood.md): 인덕션을 놓으면 후드 '후보'만 뜨고, 옮기면 후보만 다시 계산되고,
// '후드 추가'로 놓은 후드는 인덕션을 옮기거나 지워도 그대로 있다. 판정 카드는 인덕션 / 후드 / 조합으로 나뉜다.
//   uv run lgb-api            (다른 창)
//   node tests/e2e/hood_island.js [http://localhost:8000] [스크린샷 폴더]
// 타공·지지·배기·전원 값은 '모의 입력'으로 넣어 본다. 현장 검수가 아니다.
const { chromium } = require("playwright");
const path = require("path");

const BASE = process.argv[2] || "http://localhost:8000";
const SHOTS = process.argv[3] || "";
const ROOT = path.resolve(__dirname, "../..");
const GLASS = 0.004; // 조리대 윗면 ~ 유리 윗면
let failed = 0;
const check = (name, ok, info = "") => { if (!ok) failed += 1; console.log(`${ok ? "PASS" : "FAIL"}  ${name}${info ? "  · " + info : ""}`); };

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: SHOTS ? 2 : 1 });
  await ctx.addInitScript(() => { try { localStorage.setItem("lgb.tour.v1", "1"); } catch { /* 안내만 건너뛴다 */ } });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e.stack || e)));
  const api = (url, body, method = "POST") => page.evaluate(async ([u, b, m]) =>
    (await fetch(u, { method: m, headers: { "Content-Type": "application/json" }, body: b ? JSON.stringify(b) : undefined })).json(), [url, body, method]);
  const toScreen = (c, y = 0) => page.evaluate(([c, y]) => document.getElementById("viewer").viewer.toScreen(c, y), [c, y]);
  const shot = async (name) => { if (SHOTS) await page.screenshot({ path: path.join(SHOTS, name) }); };
  const settle = (ms = 2500) => page.waitForTimeout(ms);
  const reload = async () => { await page.reload(); await page.waitForFunction(() => document.getElementById("plan")?.children.length > 0, null, { timeout: 90000 }); await settle(5000); };
  const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
  // 헤드리스는 그리기가 느려서 다시 읽기까지 10초 넘게 걸리기도 한다: 정해진 시간 대신 바뀔 때까지 기다린다
  const until = async (fn, ms = 90000) => { const t = Date.now(); while (Date.now() - t < ms) { try { if (await fn()) return true; } catch { /* 다시 그리는 중 */ } await page.waitForTimeout(500); } return false; };
  const press = (sel) => page.evaluate((q) => document.querySelector(q).click(), sel);
  const verdictOf = (code) => page.locator(`.hood-card li[data-code="${code}"]`).getAttribute("data-verdict", { timeout: 2000 });
  const cardIs = async (v) => (await page.locator(".hood-card").getAttribute("data-verdict", { timeout: 2000 })) === v;

  await page.goto(BASE + "/#/");
  await page.setInputFiles("#file", path.join(ROOT, "data/samples/ugscan_2026-11-18.usdz"));
  await page.click("#go");
  await page.waitForFunction(() => location.hash.startsWith("#/c/"), null, { timeout: 60000 });
  const pid = page.url().split("#/c/")[1].split("?")[0];
  const state = async () => (await api(`/api/projects/${pid}`, null, "GET")).scene_state;
  const all = async () => (await state()).placements;
  const one = async (id) => (await all()).find((q) => q.placement_id === id);
  const hoods = async () => (await all()).filter((q) => q.sku === "decor:hood" || q.sku === "decor:islandhood");
  const plan = async (id) => (await state()).cooktops?.[id];
  const planCands = () => page.locator("#plan .hood-cand").count();
  const drawn = () => page.evaluate(() => document.getElementById("viewer").viewer.hoodCandidates());
  const room = await api(`/api/projects/${pid}/room`, null, "GET");
  await api(`/api/projects/${pid}/objects/hidden`, { hidden: true }, "PUT"); // 가구를 치우고 빈 방에서 본다
  const mid = room.walls.reduce((a, w) => [a[0] + (w.start[0] + w.end[0]) / 2 / room.walls.length, a[1] + (w.start[1] + w.end[1]) / 2 / room.walls.length], [0, 0]);
  // 놓은 후드가 인덕션을 가리면 클릭이 후드에 닿는다. 그때는 목록에서 고르듯 id로 고른다
  const pick = async (x) => { await page.evaluate((id) => window.__lgbSelect(id), x.placement_id); await settle(900); };
  const select = async (x) => {
    const [sx, sy] = await toScreen(x.center_xz, x.base_m + 0.03); await page.mouse.click(sx, sy); await settle(900);
    if (!(await page.locator(".hood-card").count())) await pick(x);
  };
  // 고른 것을 방향키로 민다 (화면 기준 10 cm). 막힌 쪽이면 다른 쪽으로
  const nudge = async (x) => {
    await pick(x);
    for (const key of ["ArrowRight", "ArrowLeft", "ArrowUp", "ArrowDown"]) {
      await page.keyboard.press(key);
      if (await until(async () => dist((await one(x.placement_id)).center_xz, x.center_xz) > 0.03, 20000)) break;
    }
    await settle(4000);
  };
  const openSec = async (key) => page.evaluate((k) => { const d = document.querySelector(`.hood-card [data-sec="${k}"]`); if (d && !d.open) d.open = true; }, key);
  const item = (code) => page.locator(`.hood-card li[data-code="${code}"]`);
  const drag = async (x, to) => {
    const [x0, y0] = await toScreen(x.center_xz, x.base_m + 0.03), [x1, y1] = await toScreen(to, x.base_m + 0.03);
    await page.mouse.move(x0, y0); await page.mouse.down();
    await page.mouse.move((x0 + x1) / 2, (y0 + y1) / 2, { steps: 6 }); await page.mouse.move(x1, y1, { steps: 6 });
    await page.mouse.up();
    await until(async () => dist((await one(x.placement_id)).center_xz, x.center_xz) > 0.02, 30000);
    await settle(4000);
  };

  // 1) 가구 목록
  await reload();
  await page.click('#libTabs [data-tab="furniture"]');
  check("가구에 아일랜드 식탁이 있다", await page.locator('#decorLib [data-decor="decor:islandtable"]').count() === 1);
  await page.click('#libTabs [data-tab="storage"]');
  check("수납에 후드가 있다", await page.locator('#decorLib [data-decor="decor:hood"]').count() === 1);

  // 2) 벽 쪽 하부장 위 BEI3ANHLE, 아일랜드 식탁 위 BEI3ANPLE → 놓인 후드는 없고 후보만 둘
  const cab = (await api(`/api/projects/${pid}/auto-place`, { sku: "decor:basecab" })).placement;
  let cw = (await api(`/api/projects/${pid}/placements`, { sku: "BEI3ANHLE", center_xz: cab.center_xz, yaw_rad: cab.yaw_rad, snap: false })).placement;
  const isl = (await api(`/api/projects/${pid}/placements`, { sku: "decor:islandtable", center_xz: mid, yaw_rad: 0, snap: false })).placement;
  let ci = (await api(`/api/projects/${pid}/placements`, { sku: "BEI3ANPLE", center_xz: mid, yaw_rad: 0, snap: false })).placement;
  check("인덕션 둘이 조리대 위에 놓인다", cw.on === cab.placement_id && ci.on === isl.placement_id);
  check("놓인 후드는 없다 (후보는 물건이 아니다)", (await hoods()).length === 0);
  let pw = await plan(cw.placement_id), pi = await plan(ci.placement_id);
  check("벽 쪽은 벽부형 후보, 아일랜드는 천장형 후보", pw?.candidate?.kind === "wall" && pi?.candidate?.kind === "island");
  check("후보 밑면은 유리 윗면에서 700 mm", Math.abs(pw.candidate.base_m - (cw.base_m + GLASS + 0.7)) < 0.002, `${pw.candidate.base_m}`);
  await reload();
  check("평면도에 후보 점선이 둘", await planCands() === 2);
  check("3D에 후보 미리 보기가 둘", (await drawn()).length === 2);
  await shot("1-candidates.png");

  // 3) 인덕션을 고르면 판정 카드: 인덕션 / 후드 / 조합, 그 SKU의 전달본 규칙
  await select(cw);
  check("카드가 뜬다", await page.locator(".hood-card").count() === 1);
  check("칸이 셋 (인덕션·후드·조합)", (await page.locator(".hood-card .hc-sec").evaluateAll((els) => els.map((e) => e.dataset.sec))).join() === "cooktop,hood,combo");
  check("후보는 '후드 후보 · 미확정'으로 보인다", (await page.locator(".hood-card .hc-strip").innerText()).includes("후드 후보 · 미확정"));
  check("기준이 BEI3ANHLE 전달본 규칙이다", (await page.locator(".hood-card .bc-note").innerText()).includes("BEI3ANHLE 전달본 규칙"));
  check("후드 필요 여부는 처음엔 확인 필요", await page.locator('.hood-card [data-need="unknown"].on').count() === 1);
  for (const k of ["cooktop", "hood", "combo"]) await openSec(k);
  check("타공 폭 560 · 깊이 480이 외형과 따로 나온다", (await item("cutout_w").innerText()).includes("560") && (await item("cutout_d").innerText()).includes("480") && (await item("envelope").innerText()).includes("580"));
  check("65 mm와 10 mm가 다른 항목이다", (await item("depth_below_top").innerText()).includes("65") && (await item("bottom_to_support").innerText()).includes("10 mm"));
  check("타공 허용 범위·모서리 반경이 확인 필요로 남는다", await item("cutout_tolerance").getAttribute("data-verdict") === "check" && await item("corner_radius").getAttribute("data-verdict") === "check");
  check("배기·전원·지지·천장 이유가 따로 나온다", (await Promise.all(["duct", "power", "support", "ceiling_finish"].map((c) => item(c).getAttribute("data-verdict")))).every((v) => v === "check"));
  check("후보 기준 간격은 미확정이라 확인 필요", await item("hood_gap").getAttribute("data-verdict") === "check");
  await shot("2-card.png");

  // 4) 모의 입력: 타공 561 → 크다고 통과시키지 않는다. 모의 입력 표시가 뜬다
  await page.selectOption('.hood-card [data-sec="cooktop"] [data-origin="values"]', "mock");
  await page.fill('.hood-card [data-val="cutout_w"]', "561");
  await page.locator('.hood-card [data-val="cutout_w"]').blur();
  await until(async () => (await item("cutout_w").innerText({ timeout: 2000 })).includes("561"));
  check("타공 561은 확인 필요", await item("cutout_w").getAttribute("data-verdict") === "check", await item("cutout_w").innerText());
  check("모의 입력이라고 표시된다", await page.locator(".hood-card .hc-mock").count() === 1 && (await item("cutout_w").innerText()).includes("모의 입력"));
  await shot("3-mock-input.png");

  // 5) 아일랜드 위 인덕션을 끌면 후보만 따라온다
  await page.keyboard.press("Escape");
  await select(ci);
  await drag(ci, [ci.center_xz[0], ci.center_xz[1] + 0.25]);
  const ciMoved = await one(ci.placement_id);
  pi = await plan(ci.placement_id);
  check("인덕션이 끌린다", dist(ciMoved.center_xz, ci.center_xz) > 0.05);
  check("천장형 후보가 새 자리로 온다", dist(pi.candidate.center_xz, ciMoved.center_xz) < 0.02);
  check("끌어도 후드가 생기지 않는다", (await hoods()).length === 0 && Object.keys((await state()).cooktops).length === 2);
  ci = ciMoved;

  // 6) 벽 쪽 인덕션을 돌려도 벽부형 후보는 벽에 맞춰 있다
  await select(cw);
  const yaw0 = pw.candidate.yaw_rad;
  await press("#actRot");
  await until(async () => Math.abs(Math.sin((await one(cw.placement_id)).yaw_rad - cab.yaw_rad)) > 0.9);
  cw = await one(cw.placement_id);
  pw = await plan(cw.placement_id);
  check("인덕션이 돈다", Math.abs(Math.sin(cw.yaw_rad - cab.yaw_rad)) > 0.9);
  check("벽부형 후보는 같이 돌지 않는다", pw.candidate.state === "ok" && Math.abs(Math.sin(pw.candidate.yaw_rad - yaw0)) < 0.02);
  await api(`/api/projects/${pid}/placements/${cw.placement_id}`, { yaw_rad: cab.yaw_rad, snap: false }, "PATCH"); // 원래 방향으로
  await reload();
  cw = await one(cw.placement_id);
  await select(cw);

  // 7) '후드 추가' → 놓인 후드 하나, 인덕션을 옮겨도 그대로
  await press('.hood-card [data-act="add"]');
  await until(async () => (await hoods()).length === 1 && (await planCands()) === 1);
  let hs = await hoods();
  check("후드가 하나 놓인다", hs.length === 1 && hs[0].over === cw.placement_id && hs[0].sku === "decor:hood");
  check("이 인덕션의 후보는 없어지고 다른 후보는 남는다", (await planCands()) === 1 && (await drawn()).join() === ci.placement_id);
  const fixed = hs[0];
  await nudge(cw); // 후드가 위를 가려서 끌기 대신 방향키로 옮긴다
  const cwMoved = await one(cw.placement_id);
  hs = await hoods();
  check("후드를 놓은 뒤에도 인덕션이 옮겨진다", dist(cwMoved.center_xz, cw.center_xz) > 0.03, `${dist(cwMoved.center_xz, cw.center_xz).toFixed(3)} m`);
  check("놓은 후드는 움직이지 않는다", hs.length === 1 && dist(hs[0].center_xz, fixed.center_xz) < 1e-6 && hs[0].base_m === fixed.base_m && hs[0].yaw_rad === fixed.yaw_rad);
  check("연결은 그대로다", (await plan(cw.placement_id)).hood_id === fixed.placement_id);
  cw = cwMoved;
  await shot("4-hood-added.png");

  // 8) 599 / 600 / 601 mm: 유리 윗면에서 잰다. 600을 넘어도 후드 조건이 미확인이라 전체는 적합 후보가 아니다
  for (const [gap, want] of [[599, "fail"], [600, "candidate"], [601, "candidate"]]) {
    await api(`/api/projects/${pid}/placements/${fixed.placement_id}`, { base_m: cw.base_m + GLASS + gap / 1000 }, "PATCH");
    await reload();
    await select(cw);
    await openSec("combo");
    const txt = await item("hood_gap").innerText();
    check(`간격 ${gap} mm → ${want === "fail" ? "부적합" : "적합 후보"}`, await item("hood_gap").getAttribute("data-verdict") === want && txt.includes(`${gap} mm`), txt.replace(/\s+/g, " ").slice(0, 80));
    check(`간격 ${gap} mm여도 전체는 적합 후보가 아니다`, await page.locator(".hood-card").getAttribute("data-verdict") !== "candidate");
    if (gap === 599) await shot("5-gap-599.png");
    if (gap === 600) await shot("5-gap-600.png");
  }
  check("높이를 바꿔도 후드는 하나, 연결 그대로", (await hoods()).length === 1 && (await plan(cw.placement_id)).hood_id === fixed.placement_id);

  // 9) 필수인데 빠진 경우와 선택이라 안 다는 경우 (아일랜드 쪽 인덕션)
  await page.keyboard.press("Escape");
  await select(ci);
  await press('.hood-card [data-need="required"]');
  await until(() => page.locator("#needBanner").isVisible());
  check("필수인데 없으면 위에 '필수 구성: 후드 미배치'", await page.locator("#needBanner").isVisible() && (await page.locator("#needBanner").innerText()).includes("필수 구성: 후드 미배치"));
  await until(() => cardIs("fail"));
  check("조합 결과는 부적합", await cardIs("fail"));
  await shot("6-required-missing.png");
  await press('.hood-card [data-need="optional"]');
  await until(async () => !(await page.locator("#needBanner").isVisible()));
  await press('.hood-card [data-act="plan-none"]');
  await until(async () => (await planCands()) === 0);
  await openSec("combo");
  check("선택이고 안 달면 알림이 없다", !(await page.locator("#needBanner").isVisible()));
  await until(async () => (await verdictOf("hood_gap")) === "na");
  check("그때 간격은 해당 없음", (await verdictOf("hood_gap")) === "na");
  check("안 다는 인덕션의 후보는 사라진다", (await planCands()) === 0 && (await hoods()).length === 1);
  await shot("7-optional-none.png");
  await press('.hood-card [data-act="plan-new"]');
  await until(async () => (await planCands()) === 1);
  check("다시 켜면 후보가 돌아온다", (await planCands()) === 1);

  // 10) 미리 보기 숨기기
  await press('.hood-card [data-act="hide"]');
  await until(async () => (await planCands()) === 0);
  check("숨기면 평면도·3D에서 후보가 안 보인다", (await planCands()) === 0 && (await drawn()).length === 0);
  check("숨겨도 후보 자체는 남아 있다", (await plan(ci.placement_id)).candidate?.state === "ok");
  await press('.hood-card [data-act="hide"]');
  await until(async () => (await planCands()) === 1);
  check("다시 켜진다", (await planCands()) === 1);

  // 11) 새로고침: 개수와 연결이 그대로
  const before = await state();
  await reload();
  const after = await state();
  check("새로고침 뒤 배치 개수가 같다", after.placements.length === before.placements.length && (await hoods()).length === 1);
  check("새로고침 뒤 연결이 같다", after.cooktops[cw.placement_id].hood_id === fixed.placement_id && after.cooktops[ci.placement_id].hood_id === null);
  check("새로고침 뒤 후보가 다시 그려진다", (await planCands()) === 1 && (await drawn()).join() === ci.placement_id);
  check("모의 입력 값이 남아 있다", after.cooktops[cw.placement_id].setup.values.cutout_w.mm === 561 && after.cooktops[cw.placement_id].review.mock === true);

  // 12) 벽을 누르기만 해서는 아무것도 생기지 않는다
  const w0 = room.walls.reduce((a, w) => (dist(w.start, w.end) > dist(a.start, a.end) ? w : a));
  const [wx, wy] = await toScreen([(w0.start[0] + w0.end[0]) / 2, (w0.start[1] + w0.end[1]) / 2], 1.9);
  const n0 = (await all()).length;
  await page.mouse.click(wx, wy);
  await settle(1500);
  check("벽을 눌러도 후드·가구가 생기지 않는다", (await all()).length === n0);
  await page.keyboard.press("Escape");

  // 13) 벽 쪽 후보를 가진 인덕션을 아일랜드로 옮기면 후보가 따라오지 않고 방식 변경을 묻는다
  const cab2 = (await api(`/api/projects/${pid}/auto-place`, { sku: "decor:basecab" })).placement;
  const c3 = (await api(`/api/projects/${pid}/placements`, { sku: "BEI3ANBLE", center_xz: cab2.center_xz, yaw_rad: cab2.yaw_rad, snap: false })).placement;
  check("세 번째 인덕션도 벽부형 후보", (await plan(c3.placement_id))?.candidate?.kind === "wall", c3.on || "조리대 아님");
  const spot = [isl.center_xz[0] + 0.3, isl.center_xz[1] - 0.1];
  await api(`/api/projects/${pid}/placements/${c3.placement_id}`, { center_xz: spot, yaw_rad: 0, snap: false }, "PATCH");
  await reload();
  const c3now = await one(c3.placement_id);
  const p3 = await plan(c3.placement_id);
  check("아일랜드 위로 옮겨졌다", c3now.on === isl.placement_id, c3now.on);
  check("벽부형 후보가 따라오지 않는다", p3.candidate.state === "needs_change" && !p3.candidate.center_xz);
  check("화면에도 그 후보는 그려지지 않는다", !(await drawn()).includes(c3.placement_id));
  await select(c3now);
  await openSec("hood");
  check("카드가 방식 변경을 말한다", (await page.locator(".hood-card .hc-strip").innerText()).includes("천장형") && (await item("mount").innerText()).includes("방식"));
  await shot("8-wall-to-island.png");
  await press('.hood-card .hc-strip [data-act="kind"]');
  await until(async () => (await drawn()).includes(c3.placement_id));
  check("천장형으로 바꾸면 후보가 나온다", (await plan(c3.placement_id)).candidate.kind === "island" && (await drawn()).includes(c3.placement_id));

  // 14) 인덕션을 지우면 후보만 사라지고 놓은 후드는 남는다
  await page.keyboard.press("Escape");
  await select(cw);
  await press("#actDel");
  await until(async () => !(await state()).cooktops[cw.placement_id]);
  await settle(4000);
  hs = await hoods();
  const st = await state();
  check("벽 쪽 인덕션이 지워진다", !st.placements.some((q) => q.placement_id === cw.placement_id) && !st.cooktops[cw.placement_id]);
  check("놓은 후드는 남는다", hs.length === 1 && hs[0].placement_id === fixed.placement_id && dist(hs[0].center_xz, fixed.center_xz) < 1e-6 && !hs[0].over);
  await select(c3now);
  await press("#actDel");
  await until(async () => !(await state()).cooktops[c3.placement_id] && !(await drawn()).includes(c3.placement_id));
  check("후보만 있던 인덕션을 지우면 후보도 사라진다", !(await drawn()).includes(c3.placement_id) && !(await state()).cooktops[c3.placement_id] && (await hoods()).length === 1);
  await shot("9-after-delete.png");

  check("화면 오류 없음", errors.length === 0, errors[0] || "");
  await browser.close();
  console.log(failed ? `\n실패 ${failed}개` : "\n모두 통과");
  process.exit(failed ? 1 : 0);
})();
