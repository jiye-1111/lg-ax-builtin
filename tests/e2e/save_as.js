// 저장 · 다른 이름으로 저장 점검: 저장은 열린 저장본에 덮어쓰고, 다른 이름으로 저장은 새 저장본을 만든다. 확인 문구 없이 바로.
//   uv run lgb-api            (다른 창)
//   node tests/e2e/save_as.js [http://localhost:8000] [스크린샷 폴더]
const { chromium } = require("playwright");
const path = require("path");

const BASE = process.argv[2] || "http://localhost:8000";
const SHOTS = process.argv[3] || "";
const ROOT = path.resolve(__dirname, "../..");
let failed = 0;
const check = (name, ok, info = "") => { if (!ok) failed += 1; console.log(`${ok ? "PASS" : "FAIL"}  ${name}${info ? "  · " + info : ""}`); };

(async () => {
  const email = `save${Date.now()}@example.com`;
  const auth = await (await fetch(BASE + "/api/auth/signup", { method: "POST", headers: { "content-type": "application/json" },
    body: JSON.stringify({ email, password: "pass-word-1", name: "지예", role: "customer" }) })).json();
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 });
  await ctx.addInitScript((a) => { try { localStorage.setItem("lgb.tour.v1", "1"); localStorage.setItem("lgb.auth", JSON.stringify(a)); } catch { /* 계속 */ } }, auth);
  const page = await ctx.newPage();
  const errors = [], dialogs = [];
  page.on("pageerror", (e) => errors.push(String(e.stack || e)));
  page.on("dialog", (d) => { dialogs.push(d.message()); d.dismiss(); });
  const shot = async (name) => { if (SHOTS) await page.screenshot({ path: path.join(SHOTS, name) }); };
  const api = (url, body, method = "GET") => page.evaluate(async ([u, b, m]) => {
    const a = JSON.parse(localStorage.getItem("lgb.auth"));
    const r = await fetch(u, { method: m, headers: { "Content-Type": "application/json", authorization: `Bearer ${a.token}` }, body: b ? JSON.stringify(b) : undefined });
    return r.status === 204 ? null : r.json();
  }, [url, body, method]);
  const manuals = async (pid) => (await api(`/api/projects/${pid}/saves`)).filter((s) => s.kind === "manual");
  const toastText = () => page.textContent("#toast");
  const settle = () => page.waitForFunction(() => !document.querySelector(".save-state.busy"), null, { timeout: 15000 });

  await page.goto(BASE + "/#/");
  await page.setInputFiles("#file", path.join(ROOT, "data/samples/ugscan_2026-11-18.usdz"));
  await page.click("#go");
  await page.waitForFunction(() => location.hash.startsWith("#/c/"), null, { timeout: 60000 });
  const pid = page.url().split("#/c/")[1].split("?")[0];
  await page.waitForFunction(() => document.querySelector(".save-state.live"), null, { timeout: 30000 });
  await page.waitForTimeout(1500);

  // 처음 저장: 열린 저장본이 없으니 새로 하나
  await page.click("#saveBtn"); await settle();
  let ms = await manuals(pid);
  check("처음 저장은 저장본 하나를 만든다", ms.length === 1, ms.map((s) => s.label).join(","));
  const first = ms[0];
  check("저장 막대에 열린 저장본 이름", (await page.innerText("#savebar")).includes(first.label), await page.innerText("#savebar"));

  // 바꾸고 다시 저장: 같은 저장본에 덮어쓰기
  await api(`/api/projects/${pid}/materials`, { target: "wall", hex_color: "#333333" }, "POST");
  await page.waitForTimeout(300);
  await page.click("#saveBtn"); await settle();
  const t1 = await toastText();
  ms = await manuals(pid);
  check("두 번째 저장은 덮어쓰기 (개수 그대로)", ms.length === 1 && ms[0].save_id === first.save_id && ms[0].project_version > first.project_version, t1);
  check("확인 창·'정말' 문구 없음", !dialogs.length && !(await page.$("dialog[open]")) && !t1.includes("정말"));

  // 다른 이름으로 저장: 이름 받고 새 저장본
  await page.click("#saveAsBtn");
  await page.waitForSelector("dialog.save-as[open]");
  await shot("save-as-dialog.png");
  await page.fill("dialog.save-as input", "다크 주방 2안");
  await page.keyboard.press("Enter");
  await page.waitForSelector("dialog.save-as", { state: "detached" }); await settle();
  ms = await manuals(pid);
  check("다른 이름으로 저장은 새 저장본", ms.length === 2 && ms.some((s) => s.label === "다크 주방 2안"), ms.map((s) => s.label).join(","));
  check("이제 열린 저장본은 새 이름", (await page.innerText("#savebar")).includes("다크 주방 2안"));
  await shot("save-bar-named.png");

  // 이후 저장(Ctrl+S)은 새 저장본에 덮어쓰기
  await api(`/api/projects/${pid}/materials`, { target: "wall", hex_color: "#EEEEEE" }, "POST");
  await page.click("#viewer", { position: { x: 5, y: 5 } }).catch(() => {});
  await page.keyboard.press("Control+s"); await settle(); await page.waitForTimeout(300);
  ms = await manuals(pid);
  const dark = ms.find((s) => s.label === "다크 주방 2안"), one = ms.find((s) => s.save_id === first.save_id);
  check("Ctrl+S도 열린 저장본에 덮어쓰기", ms.length === 2 && dark.saved_at > one.saved_at);

  // 불러오기: 한 번에 불러오고, 불러온 저장본이 열린 저장본이 된다
  await page.click("#loadBtn");
  await page.waitForSelector("dialog.saves[open] [data-restore]");
  check("불러오기 창에 '지금 열린 집' 표시", (await page.innerText("dialog.saves[open] li.on")).includes("다크 주방 2안"));
  await shot("load-list.png");
  await page.click(`dialog.saves[open] [data-restore="${first.save_id}"]`);
  await page.waitForSelector("dialog.saves", { state: "detached", timeout: 10000 });
  check("한 번 눌러 바로 불러오기", (await page.innerText("#savebar")).includes(first.label));
  await settle();
  await page.click("#saveBtn"); await settle();
  ms = await manuals(pid);
  check("불러온 뒤 저장은 불러온 저장본에 덮어쓰기", ms.length === 2 && ms.find((s) => s.save_id === first.save_id).saved_at > dark.saved_at);

  // 새로고침해도 열린 저장본 기억
  await page.reload();
  await page.waitForFunction(() => document.querySelector(".save-state.live"), null, { timeout: 30000 });
  check("새로고침해도 열린 저장본 기억", (await page.innerText("#savebar")).includes(first.label));

  // 지우기: 확인 없이 바로, 몇 초 동안 그 자리에서 되돌리기
  await page.click("#loadBtn");
  await page.waitForSelector(`dialog.saves[open] [data-del="${first.save_id}"]`);
  // 3D가 CPU로 그려지는 점검 환경은 느려서, 지우기 → 되돌리기를 페이지 안에서 한 번에 누른다
  const undo = await page.evaluate(async (sid) => {
    const t0 = performance.now(), q = (sel) => document.querySelector(sel);
    q(`dialog.saves[open] [data-del="${sid}"]`).click();
    while (!q("dialog.saves[open] li.undo [data-undo]")) await new Promise((r) => setTimeout(r, 20));
    const text = q("dialog.saves[open] li.undo").innerText;
    q("dialog.saves[open] li.undo [data-undo]").click();
    return { text, ms: Math.round(performance.now() - t0) };
  }, first.save_id);
  check("지우면 바로 '되돌리기'가 뜬다", undo.text.includes("지웠어요") && !dialogs.length, `${undo.ms}ms`);
  await page.waitForSelector(`dialog.saves[open] [data-del="${first.save_id}"]`);
  await page.waitForTimeout(5800);
  check("되돌리면 저장본이 남는다", (await manuals(pid)).length === 2);
  await page.click(`dialog.saves[open] [data-del="${first.save_id}"]`);
  await shot("delete-undo.png"); // 화면 찍는 사이에 시간이 지나도 이 단계 결과는 같다
  await page.waitForTimeout(5800);
  ms = await manuals(pid);
  check("되돌리지 않으면 몇 초 뒤 지워진다", ms.length === 1 && ms[0].label === "다크 주방 2안");
  await page.click(`dialog.saves[open] [data-del="${ms[0].save_id}"]`);
  await page.click("dialog.saves[open] .auth-x");
  await page.waitForTimeout(800);
  check("창을 닫으면 기다리던 것도 바로 지운다", (await manuals(pid)).length === 0);

  // 불러오기 창이 떠 있으면 Ctrl+S는 먹지 않는다 (지우기를 기다리는 저장본에 덮어쓰지 않게)
  await page.click("#saveBtn"); await settle();
  const kept = (await manuals(pid))[0];
  await page.click("#loadBtn");
  await page.waitForSelector("dialog.saves[open] [data-restore]");
  await page.keyboard.press("Control+s"); await page.waitForTimeout(800);
  check("불러오기 창이 떠 있을 땐 Ctrl+S 무시", (await manuals(pid))[0].saved_at === kept.saved_at);
  // 자동 저장본을 불러오면 열린 저장본이 없고, 다음 저장은 새 저장본
  const autoId = (await api(`/api/projects/${pid}/saves`)).find((s) => s.kind === "auto").save_id;
  await page.click(`dialog.saves[open] [data-restore="${autoId}"]`);
  await page.waitForSelector("dialog.saves", { state: "detached", timeout: 10000 }); await settle();
  check("자동 저장본을 불러오면 열린 저장본 이름이 없다", !(await page.$("#savebar .save-name")), await page.innerText("#savebar"));
  await page.click("#saveBtn"); await settle();
  check("그다음 저장은 새 저장본", (await manuals(pid)).length === 2);
  // 처음 여는 브라우저는 남의(최근) 저장본을 열린 것으로 잡지 않는다
  await page.evaluate(() => Object.keys(localStorage).filter((k) => k.startsWith("lgb.openSave.")).forEach((k) => localStorage.removeItem(k)));
  await page.reload();
  await page.waitForFunction(() => document.querySelector(".save-state.live"), null, { timeout: 30000 });
  check("기억 없는 브라우저는 열린 저장본 없음", !(await page.$("#savebar .save-name")), await page.innerText("#savebar"));

  check("페이지 오류 없음", !errors.length, errors.join("\n"));
  await browser.close();
  console.log(failed ? `${failed}개 실패` : "모두 통과");
  process.exit(failed ? 1 : 0);
})();
