// 첫 화면 '도면' 칸을 눌러 jpg 도면을 고르면 잡히는지 점검 (파일 선택 창을 거쳐서).
// 지예: "홈 화면에서 도면 등록 눌렀을 때 jpg 파일 감지 못해" — 확장자만 적힌 accept는 폰·사진 앱에서 jpg를 거르거나
// .jfif·이름만 있는 사진을 못 고른다. 그림 전체를 받고 올릴 때 확장자를 맞춘다.
//   uv run lgb-api            (다른 창)
//   node tests/e2e/plan_jpg.js [http://localhost:8000]
const { chromium } = require("playwright");

const BASE = process.argv[2] || "http://localhost:8000";
let failed = 0;
const check = (name, ok, info = "") => { if (!ok) failed += 1; console.log(`${ok ? "PASS" : "FAIL"}  ${name}${info ? "  · " + info : ""}`); };
const JPG = Buffer.from([0xff, 0xd8, 0xff, 0xe0, 0, 0x10, 0x4a, 0x46, 0x49, 0x46, 0, 1, 1, 0, 0, 1, 0, 1, 0, 0, 0xff, 0xd9]);

(async () => {
  const browser = await chromium.launch();
  const page = await (await browser.newContext({ viewport: { width: 1280, height: 860 } })).newPage();
  await page.addInitScript(() => { try { localStorage.setItem("lgb.tour.v1", "1"); } catch { /* 계속 */ } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto(BASE + "/#/");
  await page.waitForSelector('[data-slot="plan"]');

  const accept = await page.getAttribute('[data-slot="plan"] input', "accept");
  check("도면 칸은 그림 전체(image/*)를 받는다", accept.split(",").includes("image/*"), accept);

  const pick = async (file) => {
    const [chooser] = await Promise.all([page.waitForEvent("filechooser"), page.click('[data-slot="plan"]')]);
    await chooser.setFiles(file);
    await page.waitForTimeout(300);
    return page.evaluate(() => ({ name: document.querySelector('[data-slot="plan"] .slot-name').textContent,
      has: document.querySelector('[data-slot="plan"]').classList.contains("has"), go: !document.getElementById("go").disabled }));
  };
  for (const [label, file, want] of [
    ["도면.jpg", { name: "도면.jpg", mimeType: "image/jpeg", buffer: JPG }, "도면.jpg"],
    ["대문자 IMG_5191.JPG", { name: "IMG_5191.JPG", mimeType: "image/jpeg", buffer: JPG }, "IMG_5191.JPG"],
    ["윈도에서 받은 .jfif", { name: "도면.jfif", mimeType: "image/jpeg", buffer: JPG }, "도면.jpg"],
    ["확장자 없는 사진", { name: "image", mimeType: "image/jpeg", buffer: JPG }, "image.jpg"],
  ]) {
    const r = await pick(file);
    check(`${label}를 고르면 도면 칸에 잡힌다`, r.has && r.go && r.name === want, JSON.stringify(r));
    if (r.has) await page.click('[data-slot="plan"] .slot-x');
  }
  check("페이지 오류 없음", !errors.length, errors.join("\n"));
  await browser.close();
  console.log(failed ? `${failed}개 실패` : "모두 통과");
  process.exit(failed ? 1 : 0);
})();
