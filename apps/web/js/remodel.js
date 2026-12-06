// 화면: 우리 집 가상 리모델링 (제품 배치, 색·재질, 살아 보기)
import { ringRadius } from "./rotring.js";
import { $app, cleanup, LABEL, shownVerdict, PURPOSE, CATEGORY, CATEGORY_GROUP, DIM, OBJ, NOTE, esc, mm, api, apiUrl, post, put, toast, guard,
  rememberHome, forgetHome, uiState, saveUiState, saveHomeThumb } from "./core.js";
import { makeViewer, setProductSurfaces } from "./viewer.js";
import { setCabinetKinds } from "./cabinet3d.js";
import { doorPanelHtml, wireDoorPanel } from "./doorpanel.js";
import { doorSupport } from "./rigs/parts.js";
import { CAB_PREFIX, cabKindOf, cabPanelHtml, doorReport, islandPassage, kitchenLibHtml, wireCabPanel } from "./kitchen.js";
import { mountHomeCombos } from "./homecombos.js";
import { cartHtml, cartOf, needsCheck, payPref, priceTagHtml } from "./benefit.js";
import { isOwnedPlacement, purchasePlacements } from "./purchasing.js";
import { nearWalls, openRunEditor } from "./wallrun.js";
import { APP_CATS } from "./planflow.js";
import { gapNotes } from "./gapnote.js";
import { energyBadge } from "./energy.js";
import { materialLabel } from "./surface.js";
import { buildWorld } from "./walk.js";
import { tourStops, findPath, lookYaw, nearestStop, nearFree } from "./stops.js";
import { planView, placedSvg } from "./plan.js";
import { renderPlanDiff } from "./plandiff.js";
import { floorplanBox, installRequestBox } from "./pages.js";
import { openPlanFit, resultSentence } from "./planfit.js";
import { homeMarks, openHomePanel, openOnboarding, utilityOrderHtml, utilitySideHtml, wireUtilityOrder } from "./homeinfo.js";
import { readLength, fmtMm, cardSpot } from "./measure.js";
import { swatchUrl, TEXTURE_KO } from "./finishes.js";
import { mountSaveBar } from "./account.js";
import { fitCardHtml, VERDICT_LABEL } from "./guide.js";
import { cabExtras, dimsBasis, dimsHtml } from "./dimsbasis.js";
import { hoodCardHtml, wireHoodCard } from "./hoodcard.js";
import { optionSteps, priceScale } from "./options.js";
import { SIZE_W, SIZE_H, appliedFilters, clearFilter, detailCount, groupOf as catGroupOf, installCounts, matchesQuery, parseManwon, scopeAfter, scopeRestore, wonText } from "./filters.js";
import { startTour, tourSeen } from "./tour.js";
import { snapPose } from "./snap.js";
import { bodiesFrom, body as colBody, sweep } from "./collide.js";
import { slotPose, DOOR_BACK_M } from "./slot.js";
import { stretchTo, handlesFor } from "./stretch.js";
import { hangAtRay, hangNear, defaultBase, clampBase } from "./wallmount.js";
import { partsOf, partOfMaterial, partColours, lookOf, runOf } from "./furncolors.js";
import { straighten, snapStart } from "./wallsnap.js";
import { comboPopHtml, comboCardsHtml, bindComboCards, mountComboPop } from "./combos.js";
import { personaHtml, bindPersona, addonsHtml } from "./hauni.js";
import { kitchenFlow, kitchenTalk } from "./kitchenplan.js";
import { wifiClient } from "./wifi/client.js";
import { ANTENNA_UP_M } from "./wifi/scene.js";
import { contourLabels } from "./wifi/contours.js";
import { colorAt, diffColorAt } from "./wifi/palette.js";
import { ENCLOSURE, WIDTHS_MHZ, DEFAULT_WIDTH_MHZ, MATERIALS as WIFI_MATERIALS, WALL_CHOICES as WIFI_WALL_CHOICES } from "./wifi/materials.js";
import { CAUSES as WIFI_CAUSES, MODES as WIFI_MODES, RANGES as WIFI_RANGES, labelText as wifiLabel, legendHtml as wifiLegend, summarize as wifiSummary,
  summaryHtml as wifiSumHtml, probeHtml as wifiProbeHtml, probeBadges as wifiBadges, mbpsValue } from "./wifi/ui.js";

// 이 폭 이하(폰·태블릿·작은 앱 창)는 앱 배치: 3D 꽉 차게, 제품은 아래 서랍
const APP_MAX_W = 1100;
const MAX_DOTS = 5; // 카드에 보이는 색 동그라미 수 (나머지는 상세 창에서)
const WALL_SKUS = new Set(["decor:window", "decor:glassdoor"]); // 벽에 끼우는 창·유리문은 벽 방향 그대로라 회전 고리를 안 띄운다
const DOOR_SKU = "decor:door"; // 벽에 다는 문: 앞이 비어야 열린다 (서버 판정 front_blocked)
const GRP_ICON = {
  kitchen: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><rect x="6" y="2.5" width="12" height="19" rx="2"/><path d="M6 9.5h12M9 5.5v2M9 12.5v3"/></svg>',
  laundry: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><rect x="4.5" y="2.5" width="15" height="19" rx="2"/><circle cx="12" cy="13.5" r="4.5"/><path d="M7.5 5.5h2"/></svg>',
  living: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><rect x="2.5" y="4.5" width="19" height="12" rx="1.5"/><path d="M8 20.5h8M12 16.5v4"/></svg>',
  air: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 8h11a3 3 0 1 0-3-3M3 12h15a3 3 0 1 1-3 3M3 16h7"/></svg>',
};
const CATS_CLIP_PX = 72; // 품목 칩 두 줄 높이 (studio.css .cat-row .cat-chips.clip과 같은 값)

export async function customer(pid) {
  const token = new URLSearchParams(location.hash.split("?")[1] || "").get("t");
  const saved = uiState(pid); // 다른 화면에 다녀와도 보던 그대로
  let leaveProbe = () => {}; // 화면이 다 준비되기 전에 마우스가 3D 밖으로 나가도 오류가 나지 않게 (준비가 끝나면 아래에서 바꾼다)
  $app.innerHTML = `
    <div class="studio" data-view="3d">
      <header class="studio-head">
        <div class="studio-title"><h1>우리 집 가상 리모델링</h1><p class="sub" id="sub">불러오는 중…</p></div>
        <div class="file-bar" role="toolbar" aria-label="파일">
          <span class="save-note" id="savebar" aria-live="polite"></span>
          <button class="fbtn app-only" id="extraBtn2">도면·실측</button>
          <a class="fbtn" id="newBtn" href="#/new" title="지금 집은 그대로 두고, 다른 집을 새로 스캔해 올려요"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M12 11v6M9 14h6"/></svg>새로 만들기</a>
          <button class="fbtn" id="loadBtn" title="저장해 둔 집을 불러와요"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>불러오기</button>
          <button class="fbtn" id="saveAsBtn" title="새 이름으로 따로 저장해요 (Ctrl+Shift+S)"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 3h11l3 3v5M12 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2"/><path d="M7 3v6h8V3M15 21l1-3 4.5-4.5a1.4 1.4 0 0 1 2 2L18 20z"/></svg>다른 이름으로 저장</button>
          <button class="fbtn primary" id="saveBtn" title="지금 열린 집에 덮어써요 (Ctrl+S)"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 3h11l3 3v13a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/><path d="M7 3v6h8V3M7 21v-7h10v7"/></svg>저장</button>
        </div>
      </header>

      <aside class="lib" data-panel="lib" aria-label="공간 꾸미기 라이브러리">
        <div class="lib-side">
          <!-- 카테고리 → 설치 방식 → 품목 → 가격 범위 → 상세 필터 순서 -->
          <nav class="lib-tabs" id="libTabs" role="tablist" aria-label="카테고리">
            <button role="tab" data-tab="all">전체</button><button role="tab" data-tab="lg">LG 가전</button><button role="tab" data-tab="furniture">가구</button><button role="tab" data-tab="storage">수납</button><button role="tab" data-tab="kitchen" title="빌트인 주방">주방</button><button role="tab" data-tab="decor">소품</button><button role="tab" data-tab="finish">벽지·바닥</button></nav>
          <section class="decor-lib" id="decorLib" aria-label="벽체·가구·수납·소품·벽지·바닥"></section>
          <!-- 대분류(주방·세탁·TV·공기)를 먼저 고르고, 그 안의 품목을 바로 아래 줄에서 고른다 (LGE.COM·삼성닷컴·다나와와 같은 순서) -->
          <section class="grp-pick lg-part" id="grpPick" aria-label="가전 대분류"></section>
          <div class="cat-row lg-part" id="catRow" hidden><div class="chips cat-chips" id="cats" aria-label="가전 종류"></div>
            <button class="linklike cats-more" id="catsMore" aria-expanded="false" hidden>품목 더 보기</button></div>
          <div class="lib-head lg-part"><h2>LG 가전</h2>
            <button class="primary small app-only" id="orderMini" hidden>구매·설치 신청</button>
            <button class="ghost small app-only" id="libMore" aria-expanded="false">전체 보기</button></div>
          <input id="q" class="lg-part" type="search" placeholder="이름·모델명 검색" aria-label="제품 검색">
          <details class="fbox lg-part" id="filterBox">
            <summary><span class="fbox-t"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/></svg>필터</span><span class="fbox-n" id="filterN" hidden></span><span class="fbox-arrow" aria-hidden="true"></span></summary>
            <section class="fsec" aria-labelledby="fInstall"><h3 id="fInstall">설치 방식</h3>
              <div class="seg2" id="installSeg" role="group" aria-label="설치 방식"></div></section>
            <section class="fsec budget" id="budget" hidden aria-labelledby="fPrice"><h3 id="fPrice">가격 범위</h3>
              <div class="budget-io">
                <label><span>최소 가격</span><span class="won-in"><input id="pLoIn" type="text" inputmode="numeric" autocomplete="off" aria-label="최소 가격 (만 원)"><i>만원</i></span></label>
                <label><span>최대 가격</span><span class="won-in"><input id="pHiIn" type="text" inputmode="numeric" autocomplete="off" aria-label="최대 가격 (만 원)"><i id="pHiUnit">만원</i></span></label>
              </div>
              <div class="budget-rail" id="budgetRail"><input type="range" id="pLo" aria-label="최저 가격"><input type="range" id="pHi" aria-label="최고 가격"></div>
            </section>
            <details class="more-filter fsec" id="moreFilter"><summary><h3>상세 필터</h3><span class="fbox-n ok" id="filterOn" hidden></span><span class="fbox-arrow" aria-hidden="true"></span></summary>
              <div class="fsub"><h4>크기</h4>
                <div class="filters" aria-label="크기 필터">
                  <select id="fW" aria-label="폭"><option value="">폭 전체</option>${SIZE_W.map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}</select>
                  <select id="fH" aria-label="높이"><option value="">높이 전체</option>${SIZE_H.map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}</select>
                </div></div>
              <ol class="opt-steps" id="steps" aria-label="옵션을 차례로 골라 좁히기"></ol>
              <p class="hint-sm steps-hint" id="stepsHint" hidden>품목을 고르면 색상·용량·도어 같은 조건을 더 고를 수 있어요.</p>
            </details>
            <div class="fact"><button class="linklike" id="resetFilter">필터 초기화</button><button class="primary" id="applyFilter">적용하기</button></div>
          </details>
          <div class="applied lg-part" id="applied" aria-label="적용된 필터" hidden></div>
          <section class="sugg" id="sugg" aria-label="이 집에 들어가는 제품" hidden></section>
          <div class="list-head lg-part"><span id="libCount"></span>
            <select id="sortBy" aria-label="정렬"><option value="">추천순</option><option value="price">낮은 가격순</option><option value="size">작은 크기순</option></select></div>
        </div>
        <ul class="list lg-part" id="lib" aria-label="LG 제품 목록. 누른 뒤 3D 바닥을 누르면 놓여요"></ul>
      </aside>
      <button class="lib-fold" id="libFold" aria-expanded="true" aria-label="제품 패널 접기" title="제품 패널 접기"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="m14 6-6 6 6 6"/></svg></button>

      <section class="stage" aria-label="우리 집">
        <section class="pd-modal" id="pdModal" role="dialog" aria-label="제품 상세" hidden></section>
        <section class="order-sheet" id="orderSheet" role="dialog" aria-label="구매 및 설치 신청" hidden></section>
        <section class="run-ed" id="runEd" aria-label="벽면 맞춤가구 편집" hidden></section>
        <div class="toolbar">
          <button class="furn-btn combo-btn" id="comboBtn" aria-expanded="false" aria-controls="comboPop" title="가전과 목표 가격을 고르면 이 집에 맞춘 조합을 놓아 봐요">추천 배치</button>
          <button class="furn-btn live-btn" id="liveBtn" aria-pressed="false" title="실제로 살아 보듯 둘러보고, 볕·와이파이·동선을 봐요"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 11 12 4l9 7v9H3z"/><path d="M9 20v-6h6v6"/></svg>살아 보기</button>
          <button class="furn-btn" id="extraBtn" aria-expanded="false" aria-controls="extraPop" title="도면을 올리거나 줄자로 잰 벽 길이를 넣어요">도면·실측</button>
          <button class="furn-btn" id="pinBtn" title="도면에 콘센트·급수·배수와 지금 쓰는 가전 자리를 표시해요"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 21s-6-5.5-6-11a6 6 0 0 1 12 0c0 5.5-6 11-6 11z"/><circle cx="12" cy="10" r="2.2"/></svg>설비·기존 가전</button>
          <button class="furn-btn" id="homeBtn" title="가구 인원·가진 가전·공간별 공사 계획을 다시 고쳐요"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 11 12 4l9 7v9H3z"/><path d="M9 20v-5h6v5"/></svg>우리 집 정보</button>
          <span class="spacer"></span>
          <div class="icon-row" role="group" aria-label="되돌리기">
            <button class="icon-btn" id="undo" disabled aria-label="되돌리기" title="되돌리기 (Ctrl+Z)"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 14 4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/></svg></button>
            <button class="icon-btn" id="redo" disabled aria-label="다시 실행" title="다시 실행 (Ctrl+Shift+Z)"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="m15 14 5-5-5-5"/><path d="M20 9H10a6 6 0 0 0 0 12h3"/></svg></button>
            <button class="icon-btn" id="furn" data-l="가구 치우기" aria-pressed="false" aria-label="가구 치우기" title="가구 치우기: 가구나 창문에 마우스를 올리면 뜨는 ✕를 눌러요"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12V8a2 2 0 0 1 2-2h4M4 12h9a2 2 0 0 1 2 2v3H4zM5 17v2M14 17v2"/><path d="m16 4 5 5M21 4l-5 5"/></svg></button>
            <button class="icon-btn" id="measureBtn" data-l="벽 재기" aria-pressed="false" aria-label="벽 길이 재기" title="벽 재기: 줄자로 잰 벽 길이를 넣으면 집 전체 치수를 바로잡아요"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="m3 16 13-13 5 5L8 21z"/><path d="m7 12 2 2M10 9l2 2M13 6l2 2"/></svg></button>
            <button class="icon-btn" id="planFitBtn" data-l="도면 맞추기" aria-label="도면에 맞추기" title="도면에 맞추기: 스캔한 곳이 도면 어디인지 겹쳐 보고 끌어서 바로잡아요" hidden><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 4h12v12H3z"/><path d="M9 8h12v12H9z" stroke-dasharray="2.5 2"/></svg></button>
            <button class="icon-btn" id="beforeBtn" data-l="처음 모습" aria-pressed="false" aria-label="처음 모습 보기" title="누르고 있는 동안 처음 모습을 보여 줘요"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M12 3v18"/><path d="m7.5 10-2 2 2 2M16.5 10l2 2-2 2"/></svg></button>
            <button class="icon-btn" id="fullBtn" data-l="전체 화면" aria-label="전체 화면" title="전체 화면"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/></svg></button>
            <button class="icon-btn" id="tourBtn" data-l="안내" aria-label="화면 안내 다시 보기" title="화면 안내 다시 보기"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6v.6M12 17h.01"/></svg></button>
            <button class="icon-btn" id="keysBtn" data-l="조작키" aria-expanded="false" aria-controls="keysPop" aria-label="조작키" title="마우스·키보드 조작 방법"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><rect x="2" y="6" width="20" height="12" rx="2"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M7 14h10"/></svg></button>
          </div>
        </div>
        <div class="live-bar" id="liveBar" role="group" aria-label="살아 보기" hidden>
          <span class="live-tag">살아 보기</span>
          <div class="seg sims">
</div>
          <button class="ghost small" id="liveEnd">끝내기</button>
        </div>
        <div class="diff-bar" id="diffBar" role="status" aria-label="도면과 다른 벽" hidden></div>
        <div class="canvas">
          <div class="pane plan-pane"><svg class="plan" id="plan" aria-label="평면도"></svg>
            <button class="pip-swap" data-swap="plan" title="평면도를 크게 보기">평면도 보기</button></div>
          <div class="pane view-pane"><div class="viewer" id="viewer"><span class="hud" id="hud"></span></div><div class="kit-bar" id="kitBar" role="region" aria-label="하우니 주방 미리 보기" hidden></div><img class="tour-photo" id="tourPhoto" alt="지금 선 곳의 실사 이미지" hidden>
            <button class="pip-swap" data-swap="3d" title="3D를 크게 보기">3D 보기</button>
            <div class="view-stack" role="group" aria-label="보기 바꾸기">
              <button class="vbtn on" id="viewTop" aria-pressed="true" title="위에서 내려다봐요"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3 3 8l9 5 9-5zM3 12l9 5 9-5M3 16l9 5 9-5"/></svg><span>위에서</span></button>
              <button class="vbtn" id="walk" aria-pressed="false" title="집 안에 들어가 눈높이로 걸어 봐요 (W A S D)"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="5" r="2.5"/><path d="M8.5 21l1.5-6-2-2.5V10a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2.5L14 15l1.5 6"/></svg><span>걸어 보기</span></button>
              <button class="vbtn" id="render" title="지금 보는 장면을 사진처럼 만들어요"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="6" width="18" height="13" rx="2"/><circle cx="12" cy="12.5" r="3.5"/><path d="M8 6l1.5-2h5L16 6"/></svg><span>실사</span></button>
            </div>
            <div class="before-pane" id="beforePane" hidden><div class="viewer" id="beforeViewer"></div><span class="before-tag">스캔했을 때 모습</span></div></div>
          <div class="keys-pop" id="keysPop" role="dialog" aria-label="조작키" hidden>
            <div class="keys-head"><b>조작키</b><button class="ghost small" id="keysClose">닫기</button></div>
            <h4>제품</h4>
            <p class="hint-sm">제품이나 가구를 한 번 눌러 고르면 위에 메뉴가 떠요. 고른 것만 끌어서 옮길 수 있어요. 다 꾸몄으면 메뉴의 고정을 눌러 두세요.</p>
            <ul class="keys"><li>고른 물건을 <kbd>누른 채 끌기</kbd> 잡아서 옮기기 · 놓으면 내려놓기</li><li>고른 물건 둘레 <kbd>고리</kbd>를 끌어 돌리기 (45°에 착 붙어요, <kbd>Shift</kbd> 15°씩, <kbd>Alt</kbd> 안 붙게)</li><li>잡은 채 <kbd>휠</kbd> 또는 <kbd>E</kbd> 누르고 마우스 돌리기 (<kbd>Shift</kbd> 45°)</li><li><kbd>R</kbd> 45° 돌리기 (<kbd>Shift</kbd> 반대, <kbd>Alt</kbd> 15°)</li>
              <li><kbd>←↑↓→</kbd> 10 cm 옮기기 (<kbd>Shift</kbd> 1 cm)</li><li><kbd>Delete</kbd> 지우기</li><li><kbd>Ctrl</kbd><kbd>Z</kbd> 되돌리기 · <kbd>Ctrl</kbd><kbd>Shift</kbd><kbd>Z</kbd> 다시 실행</li><li><kbd>Esc</kbd> 취소</li></ul>
            <h4>화면</h4>
            <ul class="keys"><li><kbd>빈 곳 끌기</kbd> 시점 돌리기</li><li><kbd>휠</kbd> 커서 쪽으로 확대·축소</li><li><kbd>오른쪽 끌기</kbd> 또는 <kbd>휠 누르고 끌기</kbd> 화면 옮기기</li><li><kbd>W</kbd><kbd>A</kbd><kbd>S</kbd><kbd>D</kbd> 카메라 이동 · <kbd>Q</kbd><kbd>E</kbd> 돌기</li></ul>
            <h4>둘러보기</h4>
            <ul class="keys"><li><kbd>W</kbd><kbd>A</kbd><kbd>S</kbd><kbd>D</kbd> 걷기 · <kbd>Shift</kbd> 빠르게</li><li><kbd>←</kbd><kbd>→</kbd><kbd>↑</kbd><kbd>↓</kbd> 둘러보기 (화면을 끌어도 돼요)</li></ul>
            <h4>저장 (로그인하면)</h4>
            <ul class="keys"><li><kbd>Ctrl</kbd><kbd>S</kbd> 지금 열린 집에 덮어쓰기 (맥 <kbd>⌘</kbd><kbd>S</kbd>) · 10초마다 자동 저장</li><li><kbd>Ctrl</kbd><kbd>Shift</kbd><kbd>S</kbd> 다른 이름으로 저장</li></ul>
          </div>
          ${comboPopHtml()}
          <section class="extra-pop" id="extraPop" role="dialog" aria-label="도면·실측" hidden>
            <div class="keys-head"><b>도면·실측 <span class="muted">선택</span></b><button class="ghost small" id="extraClose">닫기</button></div>
            <p class="hint-sm">스캔만으로도 판정해요. 도면이나 잰 값이 있으면 더 정확해져요.</p>
            <h3>도면</h3><div id="fpBox"></div>
            <h3 class="gap">벽 길이 재기</h3>
            <p class="hint-sm">벽 하나만 바닥 쪽을 줄자로 재서 넣으면, 그 값에 맞춰 집 전체 치수를 바로잡아요.</p>
            <button class="small" id="measureGo">잴 벽 고르기</button>
            <ul class="measured-list" id="measuredList"></ul>
          </section>
          <form class="measure-card" id="measureCard" aria-label="벽 길이 재기" hidden>
            <p class="mc-ask" id="measureAsk">줄자로 잴 벽을 눌러 주세요. 벽 하나만 재도 그 비율로 집 전체를 고쳐요.</p>
            <label for="measureMm">이 벽 바닥 쪽 길이</label>
            <div class="mc-row"><span class="mc-in"><input id="measureMm" inputmode="decimal" autocomplete="off"><i>mm</i></span>
              <button class="primary small" type="submit">맞추기</button>
              <button class="ghost small" type="button" id="measureClear" hidden>지우기</button></div>
            <button class="mc-x" type="button" id="measureCancel" aria-label="벽 재기 끝내기"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button>
          </form>
          <p class="render-wait" id="renderWait" role="status" hidden><i aria-hidden="true"></i>실사 사진을 만들고 있어요</p>
          <nav class="walk-tour" id="walkTour" aria-label="둘러보기" hidden>
            <div class="wt-head"><b id="wtName" aria-live="polite"></b>
              <button type="button" class="wt-play" id="wtPlay" aria-pressed="false"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path class="wt-go" d="M8 5.5v13l10.5-6.500z"/><path class="wt-halt" d="M8 6v12M16 6v12"/></svg><span>한 번에 둘러보기</span></button></div>
            <ol class="wt-line" id="wtLine"></ol>
          </nav>
          <figure class="render-shot" id="renderBox" hidden><img id="renderImg" alt="실사 이미지">
            <figcaption id="renderCap" class="hint-sm"></figcaption>
            <span class="render-act"><a class="ghost small btn" id="renderSave" download="우리집-실사.png">저장</a><button class="ghost small" id="renderClose">닫기</button></span></figure>
          <div class="sim-switches" role="group" aria-label="살아 보기"><button class="simsw" data-sim="daylight" role="switch" aria-checked="false"><span class="sw-track" aria-hidden="true"><i></i></span>채광</button><button class="simsw" data-sim="wifi" role="switch" aria-checked="false"><span class="sw-track" aria-hidden="true"><i></i></span>와이파이</button><button class="simsw" data-sim="flow" role="switch" aria-checked="false"><span class="sw-track" aria-hidden="true"><i></i></span>동선</button></div>
          <section class="minimap" id="minimap" aria-label="도면" hidden></section>
          <p class="hint" id="hint" aria-live="polite"></p>
          <p class="fit-badge" id="fitBadge" aria-live="polite" hidden></p>
          <button class="need-banner" id="needBanner" hidden></button>
          <div class="act-bar" id="actBar" role="toolbar" aria-label="고른 제품 조작" hidden></div>
          <div class="gap-tags" id="gapTags" aria-live="off"></div>
          <p class="need-tag" id="needTag" hidden><i aria-hidden="true"></i>점선 안은 제품과 문을 여는 데 필요한 공간이에요</p>
          <div class="flow-xs" id="flowX"></div>
          <div class="flow-xs" id="furnX"></div>
          <button class="furn-all" id="furnAll" hidden></button>
          <div class="sheet" id="simctl"></div>
          <button class="sheet-fold" id="simFold" aria-expanded="true" aria-controls="simctl">정보 접기</button>
        </div>
      </section>

      <!-- 오른쪽 작업 정보: 고르면 그 제품 상세, 안 고르면 놓은 제품·설치 체크·추천·도면, 맨 아래 신청 -->
      <aside class="side" aria-label="작업 정보">
        <div class="side-body">
          <section id="insp"></section>
          <div class="chk" id="chkBox" aria-label="설치 체크"></div>
          <div class="side-slot" id="mapSlot"></div>
          <div class="side-slot" id="suggSlot"></div>
          <details class="pl-box" id="plBox" aria-label="놓은 제품">
            <summary><h3>놓은 제품 <span class="count" id="plCount">0</span></h3><span class="muted">목록 보기</span></summary>
            <ul class="list" id="pls"></ul>
          </details>
        </div>
        <div class="order-bar"><p class="order-total" id="orderTotal" hidden></p><button class="primary" id="orderBtn">구매 및 설치 신청 <span aria-hidden="true">›</span></button></div>
      </aside>
      ${botHtml()}
    </div>`;
  const studio = $app.querySelector(".studio");
  // 앱(폰·작은 창): 3D를 꽉 채우고, 제품은 아래 서랍, 고른 제품은 아래 카드로. 덜 쓰는 버튼은 숨긴다
  const appMq = matchMedia(`(max-width: ${APP_MAX_W}px)`);
  const libMore = document.getElementById("libMore");
  const openLib = (on) => { studio.classList.toggle("lib-open", on); libMore.textContent = on ? "접기" : "전체 보기"; libMore.setAttribute("aria-expanded", on); };
  const syncApp = () => { studio.classList.toggle("app", appMq.matches); if (!appMq.matches) openLib(false); placeSlots(); };
  syncApp();
  // 큰 화면: 추천과 도면은 오른쪽 작업 정보에. 앱 배치: 추천은 아래 서랍, 도면은 숨김
  function placeSlots() {
    const app = studio.classList.contains("app");
    const sugg = document.getElementById("sugg"), mini = document.getElementById("minimap");
    if (app) { studio.querySelector(".list-head").before(sugg); studio.querySelector(".canvas").append(mini); }
    else { document.getElementById("suggSlot").append(sugg); studio.querySelector(".canvas").append(mini); } // 지예: 평면도는 3D 화면 구석에 작은 지도처럼
  }
  appMq.addEventListener("change", syncApp);
  cleanup.push(() => appMq.removeEventListener("change", syncApp));
  libMore.onclick = () => openLib(!studio.classList.contains("lib-open"));
  // 제품 패널 접기: 3D를 화면 가득 넓게 쓰고 싶을 때 (접은 상태는 기억해 둔다)
  const libFold = document.getElementById("libFold");
  const foldLib = (on) => {
    studio.classList.toggle("lib-folded", on);
    const label = on ? "제품 패널 펼치기" : "제품 패널 접기";
    libFold.setAttribute("aria-expanded", !on); libFold.setAttribute("aria-label", label); libFold.title = label;
    saveUiState(pid, { libFolded: on });
  };
  libFold.onclick = () => foldLib(!studio.classList.contains("lib-folded"));
  // 3D 아래 채광·와이파이·동선 정보 칸도 접어 둘 수 있다
  const simFold = document.getElementById("simFold");
  simFold.onclick = () => {
    const on = !studio.classList.contains("sim-folded");
    studio.classList.toggle("sim-folded", on);
    simFold.textContent = on ? "정보 펼치기" : "정보 접기";
    simFold.setAttribute("aria-expanded", !on);
  };
  if (saved.libFolded) foldLib(true);
  studio.addEventListener("click", (e) => { if (e.target === studio) openLib(false); }); // 서랍 바깥 어두운 곳
  document.getElementById("q").addEventListener("focus", () => { if (studio.classList.contains("app")) openLib(true); });
  // 큰 화면이 아닌 쪽(평면 또는 3D)은 오른쪽 패널 아래 미니맵으로 옮겨서 시야를 가리지 않게 한다
  const canvasEl = studio.querySelector(".canvas"), minimap = document.getElementById("minimap");
  const planPane = studio.querySelector(".plan-pane"), viewPane = studio.querySelector(".view-pane");
  const placePanes = (v) => {
    const small = v === "3d" ? planPane : v === "plan" ? viewPane : null;
    canvasEl.prepend(planPane);
    planPane.after(viewPane);
    if (small) minimap.append(small);
    if (small && !minimap.querySelector(".mini-grow")) minimap.insertAdjacentHTML("afterbegin", `<button class="mini-grow" id="miniGrow" aria-pressed="false" title="도면 크게 보기">크게</button>`);
    minimap.hidden = !small;
    studio.classList.toggle("has-mini", !!small);
  };
  placePanes(studio.dataset.view);
  minimap.addEventListener("click", (e) => {
    const b = e.target.closest("#miniGrow");
    if (!b) return;
    const on = minimap.classList.toggle("big");
    b.setAttribute("aria-pressed", on); b.textContent = on ? "작게" : "크게";
  });
  const VIEWS = ["3d", "plan"];
  // 오른쪽은 탭 없이: 고른 제품 카드, 안 골랐으면 놓은 제품 목록. 벽지·바닥은 왼쪽 탭
  const setTab = (t) => {
    if (t === "list" && selPl) { selPl = null; selObj = null; draw(); renderInspector(); renderPlacements(); }
  };
  // 처음 모습: 스캔 그대로의 집을 같은 시점으로 3D 위에 겹쳐 보여 준다 (지금 꾸민 것은 건드리지 않는다)
  const beforeBtn = document.getElementById("beforeBtn"), beforePane = document.getElementById("beforePane");
  let beforeViewer = null;
  const showBefore = async (on) => {
    beforeBtn.setAttribute("aria-pressed", on);
    beforeBtn.classList.toggle("on", on);
    beforePane.hidden = !on;
    if (!on) { if (beforeViewer) viewer.setCamera(beforeViewer.camera()); beforeViewer?.dispose(); beforeViewer = null; return; }
    beforeViewer = makeViewer(document.getElementById("beforeViewer"));
    beforeViewer.setCamera(viewer.camera());
    const scan = await api(`/api/projects/${pid}/files/room.json`);
    if (!beforeViewer) return;
    beforeViewer.setObjects(scan.objects);
    beforeViewer.load(apiUrl(`/api/projects/${pid}/files/before.glb`));
  };
  // 사진 앱처럼: 누르고 있는 동안만 처음 모습, 떼면 지금 모습
  const holdBefore = (on) => { if (on === beforePane.hidden) showBefore(on).catch(() => {}); };
  beforeBtn.onpointerdown = (e) => { beforeBtn.setPointerCapture?.(e.pointerId); holdBefore(true); };
  ["pointerup", "pointercancel", "lostpointercapture", "blur"].forEach((ev) => beforeBtn.addEventListener(ev, () => holdBefore(false)));
  beforeBtn.onkeydown = (e) => { if ((e.key === " " || e.key === "Enter") && !e.repeat) { e.preventDefault(); holdBefore(true); } };
  beforeBtn.onkeyup = (e) => { if (e.key === " " || e.key === "Enter") holdBefore(false); };
  cleanup.push(() => beforeViewer?.dispose());
  // 조작키 창: 버튼으로 열고 닫는다
  const keysPop = document.getElementById("keysPop"), keysBtn = document.getElementById("keysBtn");
  const showKeys = (on) => { keysPop.hidden = !on; keysBtn.classList.toggle("on", on); keysBtn.setAttribute("aria-expanded", on); };
  keysBtn.onclick = () => showKeys(keysPop.hidden);
  document.getElementById("keysClose").onclick = () => showKeys(false);
  // 도면·실측: 탭 대신 버튼 하나로 여는 창
  const extraPop = document.getElementById("extraPop"), extraBtn = document.getElementById("extraBtn");
  const showExtra = (on) => {
    extraPop.hidden = !on; extraBtn.classList.toggle("on", on); extraBtn.setAttribute("aria-expanded", on); if (on) showKeys(false);
    if (studio.classList.contains("app")) document.getElementById("botBtn")?.toggleAttribute("hidden", on); // 폰에서 하우니 얼굴이 닫기 버튼을 가리지 않게
  };
  extraBtn.onclick = () => showExtra(extraPop.hidden);
  document.getElementById("extraBtn2").onclick = () => showExtra(true);
  document.getElementById("extraClose").onclick = () => showExtra(false);
  extraPop.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.stopPropagation(); showExtra(false); extraBtn.focus(); } });
  // 전체 화면: 3D 쪽만 크게
  const fullBtn = document.getElementById("fullBtn");
  fullBtn.onclick = () => {
    if (document.fullscreenElement) document.exitFullscreen?.();
    else studio.querySelector(".stage").requestFullscreen?.().catch(() => toast("이 브라우저는 전체 화면을 지원하지 않아요", true));
  };
  const onFull = () => { fullBtn.classList.toggle("on", !!document.fullscreenElement); viewer?.reframe(true); };
  document.addEventListener("fullscreenchange", onFull);
  cleanup.push(() => document.removeEventListener("fullscreenchange", onFull));
  const setView = (v, keepCamera = false) => {
    if (v === "plan" && walking) setWalking(false); // 평면만 볼 때는 둘러보기를 끝낸다
    studio.dataset.view = v;
    placePanes(v);
    saveUiState(pid, { view: v });
    studio.querySelectorAll(".toolbar [data-view]").forEach((b) => b.classList.toggle("on", b.dataset.view === v));
    viewer?.reframe(keepCamera);
  };
  // ---- 1인칭 둘러보기: 눈높이에서 걸어 보기. 켜져 있는 동안 집어 들기·배치·건축 키는 꺼진다 ----
  let walking = false;
  const walkWorld = () => buildWorld(room, project.scene_state.placements, project.scene_state.hidden_objects, project.scene_state); // 문 자리로 방 사이를 오간다
  // 둘러보기 줄: 현관·창 앞·가구 앞·놓은 가전 앞을 차례로. 누르면 걸어서 가고, '한 번에 둘러보기'는 끝까지 이어서 간다
  const TOUR_STAY_MS = 2200; // 한 곳에서 머무는 시간
  const TOUR_DECOR = new Set(["decor:sofa", "decor:bed", "decor:sink", "decor:island"]);
  const tourBar = document.getElementById("walkTour"), wtLine = document.getElementById("wtLine"), wtPlay = document.getElementById("wtPlay");
  let stops = [], stopAt = -1, touring = false, tourTimer = 0;
  const stopNames = { objects: OBJ, placement: (x) => (isDecor(x.sku) ? (TOUR_DECOR.has(x.sku) ? decorOf(x.sku)?.name : null) : CATEGORY[prodOf(x.sku)?.category]) || null };
  const markStop = (i) => {
    stopAt = i;
    wtLine.querySelectorAll("button").forEach((b, j) => {
      b.classList.toggle("on", j === i); b.classList.toggle("done", i >= 0 && j < i);
      if (j === i) { b.setAttribute("aria-current", "step"); b.scrollIntoView?.({ block: "nearest", inline: "nearest" }); } else b.removeAttribute("aria-current");
    });
    wtLine.style.setProperty("--p", i > 0 && stops.length > 1 ? i / (stops.length - 1) : 0);
    document.getElementById("wtName").textContent = i >= 0 ? stops[i].name : "걸어 보는 중";
  };
  const drawStopDots = () => {
    const g = document.getElementById("stopDots");
    if (g && pv) g.innerHTML = walking ? stops.map((x) => `<circle class="stop-dot" cx="${x.pos[0]}" cy="${x.pos[1]}" r="${pv.sw(4)}"/>`).join("") : "";
  };
  const loadStops = () => {
    const was = stops[stopAt]?.id;
    stops = tourStops(room, project.scene_state.placements, project.scene_state.hidden_objects, walkWorld(), stopNames);
    wtLine.innerHTML = stops.map((x, i) => `<li><button type="button" data-stop="${i}"><i aria-hidden="true"></i><span>${esc(x.name)}</span></button></li>`).join("");
    markStop(stops.findIndex((x) => x.id === was));
    drawStopDots();
  };
  const setTouring = (on) => {
    touring = !!on;
    clearTimeout(tourTimer);
    wtPlay.classList.toggle("on", touring); wtPlay.setAttribute("aria-pressed", touring);
    wtPlay.querySelector("span").textContent = touring ? "멈추기" : "한 번에 둘러보기";
  };
  const herePos = () => { const w = viewer.walkInfo(); return [w.pos[0], w.pos[2]]; };
  const goStop = (i, then) => {
    const x = stops[i];
    if (!x || !walking) return;
    const path = findPath(herePos(), x.pos, walkWorld());
    const arrive = () => { markStop(i); then?.(); };
    if (path) viewer.walkTo(path, x.yaw, arrive, x.pitch);
    else { viewer.walkPlace(x.pos, x.yaw, x.pitch); arrive(); } // 걸어서 갈 길이 없으면 바로 그 자리로
  };
  const tourNext = (i) => {
    if (!touring || !walking) return;
    if (i >= stops.length) { setTouring(false); return; }
    goStop(i, async () => {
      if (photoOn) await showPhoto(stops[i]).catch(() => {}); // 실사는 다 뜬 뒤부터 머문다
      if (touring) tourTimer = setTimeout(() => tourNext(i + 1), TOUR_STAY_MS * (photoOn ? 1.6 : 1));
    });
  };
  wtLine.onclick = (e) => { const b = e.target.closest("[data-stop]"); if (!b) return; setTouring(false); goStop(+b.dataset.stop); };
  wtPlay.onclick = () => {
    if (touring) { viewer.walkStop(); setTouring(false); return; }
    setTouring(true);
    // 실사를 켠 채 시작하면 지금 선 곳부터 실사로 보고 넘어간다
    tourNext(stopAt < 0 || stopAt >= stops.length - 1 ? 0 : photoOn ? stopAt : stopAt + 1);
  };
  // 실사로 둘러보기: 걸어 보는 중에 실사를 켜면, 들르는 곳에 설 때마다 그 장면을 실사 사진으로 바꿔 보여 준다.
  // 한 번 만든 곳은 서버에 남아서(장면이 그대로면) 다시 갈 때 바로 뜬다.
  const tourPhoto = document.getElementById("tourPhoto");
  let photoOn = false, photoAt = null, spotPhotos = {}; // photoAt: 지금 사진을 보여 주는(만드는) 곳 id
  const photoJobs = new Map(); // 곳 id → 만드는 중인 약속 (같은 곳을 두 번 만들지 않게)
  const hidePhoto = () => { photoAt = null; tourPhoto.classList.remove("on"); document.getElementById("renderWait").hidden = true; };
  const setPhotoOn = (on) => {
    photoOn = !!on;
    const b = document.getElementById("render");
    b.classList.toggle("on", photoOn); b.setAttribute("aria-pressed", photoOn);
    if (!photoOn) hidePhoto();
  };
  const spotPhoto = (x) => {
    const had = spotPhotos[x.id];
    if (had && had.version === project.version) return Promise.resolve(apiUrl(had.url));
    const key = `${x.id}@${project.version}`;
    if (!photoJobs.has(key)) {
      const version = project.version;
      photoJobs.set(key, post(`/api/projects/${pid}/photoreal`, { ...takeShot(), spot: x.id })
        .then((r) => { spotPhotos = { ...spotPhotos, [x.id]: { url: r.url, version } }; return apiUrl(r.url); })
        .finally(() => photoJobs.delete(key)));
    }
    return photoJobs.get(key);
  };
  /** 그 곳에 서 있을 때 실사를 띄운다. 만드는 동안 자리를 뜨면 버린다. 끝나면(띄웠든 아니든) 돌아온다 */
  let photoRun = null; // 지금 띄우는 중인 일 (같은 곳을 또 부르면 그 일이 끝나기를 같이 기다린다)
  const showPhoto = (x) => {
    if (photoAt === x.id && photoRun) return photoRun;
    photoRun = runPhoto(x);
    return photoRun;
  };
  const runPhoto = async (x) => {
    photoAt = x.id;
    const waitEl = document.getElementById("renderWait");
    waitEl.hidden = !!(spotPhotos[x.id]?.version === project.version);
    try {
      const url = await spotPhoto(x);
      if (photoAt !== x.id || !photoOn) return;
      await new Promise((ok) => { tourPhoto.onload = tourPhoto.onerror = ok; tourPhoto.src = url; });
      if (photoAt !== x.id || !photoOn) return;
      tourPhoto.hidden = false;
      requestAnimationFrame(() => tourPhoto.classList.add("on"));
    } catch (err) {
      setPhotoOn(false); setTouring(false);
      if (err.status !== 503 && err.status !== 429) throw err;
      toast(err.message, true);
    } finally { if (photoAt === x.id || !photoAt) waitEl.hidden = true; }
  };
  const setWalking = (on) => {
    walking = !!(on && room && viewer);
    setTouring(false);
    setPhotoOn(false);
    if (walking) {
      if (studio.dataset.view === "plan") setView("3d");
      armed = null; ghost(null); renderLib();
      viewer.setWalk(walkWorld());
      loadStops();
      if (stops[0]) { viewer.walkPlace(stops[0].pos, stops[0].yaw, stops[0].pitch); markStop(0); } // 현관에서 시작
      api(`/api/projects/${pid}/photoreal/spots`).then((r) => { spotPhotos = r.spots || {}; }).catch(() => { /* 없으면 새로 만든다 */ });
    } else { viewer?.setWalk(null); stops = []; stopAt = -1; }
    tourBar.hidden = !walking;
    drawStopDots();
    setTimeout(() => { if (project) draw(); }, 320); // 도면 칸 크기가 바뀌니 글자·선 굵기를 다시 맞춘다
    const b = document.getElementById("walk");
    b.classList.toggle("on", walking);
    studio.classList.toggle("walking", walking);
    b.setAttribute("aria-pressed", walking);
    const top = document.getElementById("viewTop"); top.classList.toggle("on", !walking); top.setAttribute("aria-pressed", !walking);
    setHint();
    if (walking) document.getElementById("hint").textContent = "둘러보기: 아래에서 가고 싶은 곳을 누르면 걸어가요 · 직접 걸으려면 W A S D · 둘러보려면 방향키나 화면 끌기";
  };
  // 작은 도면을 누르면 그 자리로 걸어간다
  minimap.addEventListener("pointerdown", (e) => {
    if (!walking || !pv || e.target.closest("#miniGrow")) return;
    e.stopPropagation(); e.preventDefault();
    const world = walkWorld(), from = herePos(), to = nearFree(pv.toWorld(e), world); // 가구 위를 눌렀으면 그 옆으로
    if (!to) return;
    const path = findPath(from, to, world);
    if (!path) return;
    setTouring(false);
    viewer.walkTo(path, lookYaw(from, to));
  }, true);
  document.getElementById("walk").onclick = () => setWalking(true);
  document.getElementById("viewTop").onclick = () => setWalking(false);
  // 살아 보기: 버튼 하나로 들어가서 둘러보기·채광·와이파이·동선을 고른다 (켜고 끄는 토글 줄은 이 안에만)
  const liveBtn = document.getElementById("liveBtn"), liveBar = document.getElementById("liveBar");
  const setLive = (on) => {
    liveBar.hidden = !on; liveBtn.classList.toggle("on", on); liveBtn.setAttribute("aria-pressed", on);
    studio.classList.toggle("living", on);
  };
  liveBtn.onclick = () => (liveBar.hidden ? setLive(true) : endLive());
  const endLive = () => { if (walking) setWalking(false); if (sims.size) { sims.clear(); saveSims(); showSim(); } setLive(false); };
  document.getElementById("liveEnd").onclick = endLive;
  studio.querySelectorAll(".toolbar [data-view]").forEach((b) => (b.onclick = () => setView(b.dataset.view)));
  studio.querySelectorAll("[data-swap]").forEach((b) => (b.onclick = () => setView(b.dataset.swap)));
  // 3D 안에서 바로 놓기·옮기기·고르기 (plans/virtual-remodel.md S10)
  let drag3d = null, hovering = false; // hovering: 마우스가 3D 위에 있는지 (버튼 위로 나가면 늦게 온 미리 보기를 버린다)
  let wallPicking = false, removeWall = () => {}; // 벽 철거: 3D에서 벽을 눌러 고르는 중 (아래에서 채운다)
  let furnPick = false, furnHover = () => {}; // 가구 치우기: 마우스가 올라간 가구·창에만 ✕ (아래에서 채운다)
  let measuring = null, measureWall = () => {}; // 벽 길이 재기: {wall: 고른 벽 id 또는 null} (아래에서 채운다)
  let wallDraw = null, wallPoint = () => {}; // 벽 추가: 바닥에서 시작점 → 끝점 ({start} 또는 {})
  // 맞춤장 안에 넣은 가전을 누르면 장을 고른다 (장과 가전은 같이 움직인다)
  const cabHost = (hit) => {
    if (hit?.type !== "placement" || !project) return hit;
    const x = project.scene_state.placements.find((q) => q.placement_id === hit.id);
    return x?.in_cab ? { ...hit, id: x.in_cab } : hit;
  };
  const viewer = makeViewer(document.getElementById("viewer"), {
    onWalkStop: () => setTouring(false), // 직접 걷거나 화면을 누르면 이어 보기를 멈춘다
    canDrag: (id) => !runEd && !kitReal && mode === "move" && !armed && !armedRouter && !armedStart && id === selPl && !isLocked(id) && !hungId(id),
    // 고른 물건만 누른 채 끌면 잡힌다 (IKEA·Planner 5D처럼 먼저 눌러 고르고 옮긴다). 안 고른 물건 위에서 끌면 화면이 돈다
    // 고정한 물건은 끌어도 안 움직인다. 잡은 채 휠이나 E+마우스로 돌린다
    canGrab: (hit) => !runEd && !kitReal && mode === "move" && !armed && !armedRouter && !armedStart && !wallDraw && !wallPicking && !measuring && !furnPick
      && (hit.type === "placement" ? hit.id === selPl || (multi.size >= 2 && multi.has(cabHost(hit).id)) : hit.id === selObj) && !isLocked(hit.id),
    onGrab: (hit, point) => {
      hit = cabHost(hit);
      if (hit.type === "placement") { selPl = hit.id; selObj = null; } else { selObj = hit.id; selPl = null; }
      if (!(hit.type === "placement" && multi.size >= 2 && multi.has(hit.id))) multi = new Set(hit.type === "placement" ? groupOf(hit.id)?.ids || [] : []); // 여러 개 고른 채 끌면 같이
      pickUp(hit, point);
      if (viewer.held() && !moveSet(selPl)) setHint("놓으면 그 자리에 내려놓아요 · 휠을 굴리거나 E를 누른 채 마우스를 움직이면 돌아가요 (Shift 45°) · Esc 취소");
      renderAct();
    },
    // 공유기는 책상·선반 윗면에도, 전자레인지·정수기 같은 작은 가전은 식탁·아일랜드·하부장 윗면에도 놓인다
    onSurface: () => (armedRouter ? "router" : armed && hangs(armed) ? "wall" : armed && tabletop(armed) ? "product" : armed && slotOf(armed) ? "slot" : false),
    slots: (sku) => slotOf(sku),
    // 벽걸이 제품: 마우스가 가리키는 벽 자리 (놓기 전 미리 보기 / 들고 옮길 때)
    hangPoint: (o, d, p) => { lastHang = armed && hangs(armed) ? hangPose(armed, armedSize(armed), o, d, p, lastHang?.base) : null; return lastHang?.xz || p; },
    hang: (h, o, d, p) => {
      const x = h.kind === "placement" && project?.scene_state.placements.find((q) => q.placement_id === h.id);
      return x ? hangPose(x.sku, x.size_m, o, d, p, h.y) : null;
    },
    onHover: (p) => { hovering = true; follow(p); probeWifi(p); },
    wantHoverHit: () => furnPick,
    onHoverHit: (h) => furnHover(h),
    onLeave: () => { hovering = false; leaveProbe(); },
    // 문 열리는 모델이 늦게 도착했으면, 고른 그 제품(또는 그것을 넣은 장) 패널을 다시 그려 '문 열어 보기'를 띄운다
    onRig: (id) => { const x = selPl && project?.scene_state.placements.find((q) => q.placement_id === selPl); if (x && (x.placement_id === id || (x.cab && project.scene_state.placements.some((q) => q.placement_id === id && q.in_cab === x.placement_id)))) renderInspector(); },
    onClick: ({ hit, point, event }) => {
      if (!project || !room) return; // 집을 다 받기 전에 누른 것은 넘긴다
      if (measuring) { if (hit?.type === "wall") measureWall(hit.id); return; }
      if (kitReal) return; // 하우니 주방 미리 보기 중: 저장 안 된 장면이라 고치지 않는다 (아래 막대에서 적용·그만 보기)
      if (runEd) { // 벽면 맞춤가구 편집 중: 벽을 누르면 그 벽, 장이나 냉장고(장 안 냉장고도)를 누르면 그것을 고른다
        if (hit?.type === "wall" && runEd.picking()) runEd.pickWall(hit.id);
        else if (hit?.type === "placement" && runEd.has(hit.id)) runEd.select(hit.id);
        else if (hit?.type === "placement" && runEd.has(cabHost(hit).id)) runEd.select(cabHost(hit).id);
        return;
      }
      hit = cabHost(hit);
      if (wallPicking) { if (hit?.type === "wall") removeWall(hit.id); return; }
      if (wallMatPick) { if (hit?.type === "wall") chooseWallMat(hit.id); return; }
      if (roomPicking() && !armed && !viewer.held() && hit?.type !== "placement" && hit?.type !== "object") { // 벽지 탭: 바닥·벽을 누르면 그 방을 칠할 곳으로
        const r = roomAt(viewer.roomPointAt(event));
        if (r) { pickPaintRoom(r.room_id); return; }
      }
      if (point && floorAction(point)) return;
      if (hit?.type === "router") { if (mode === "move" && !armed) pickUp(hit, point); return; }
      if (hit?.type === "placement" || hit?.type === "object") { // 누른 곳(등받이·헤드·상판)을 기억해 두면 색 버튼이 그 부위부터 연다
        const same = hit.id === (hit.type === "placement" ? selPl : selObj), key = partHit(hit);
        if (key || !same) colourPart = key;
      }
      selOp = null;
      if ((event?.ctrlKey || event?.metaKey || event?.shiftKey) && hit?.type === "placement" && mode === "move" && !armed) {
        // Ctrl(⌘)·Shift+클릭: 고르기에 더하기·빼기. 고른 것은 끌거나 방향키로 같이 움직이고, Ctrl+G로 묶을 수 있다
        if (!multi.size && selPl) (groupOf(selPl)?.ids || [selPl]).forEach((i) => multi.add(i));
        if (multi.has(hit.id)) multi.delete(hit.id); else multi.add(hit.id);
        selPl = multi.has(hit.id) ? hit.id : [...multi].pop() || null; selObj = null;
        setTab("sel"); draw(); renderInspector(); renderPlacements();
        return;
      }
      multi = new Set(hit?.type === "placement" ? groupOf(hit.id)?.ids || [] : []); // 그룹 가구를 누르면 그룹이 같이 골라진다
      if (hit?.type === "placement") { selPl = hit.id; selObj = null; setTab("sel"); }
      else if (hit?.type === "object") { selObj = hit.id; selPl = null; setTab("sel"); }
      else { selPl = null; selObj = null; if (hit?.type === "opening" && mode === "move" && !armed && !furnPick) selOp = hit.id; }
      draw(); renderInspector(); renderPlacements();
      // 누르면 고르기만 한다. 옮기기는 끌거나 아래 '이동' 버튼으로 (키보드 없이도 되게)
    },
    onHoldMove: (h, xz) => {
      if (h.kind === "router") { if (simOn("wifi")) { hideProbe(); guard(runWifi)(true, { xz, surfaceY: viewer.held()?.y }); } return; }
      if (h.kind !== "placement") return;
      const x = project.scene_state.placements.find((q) => q.placement_id === h.id);
      fitBadge.hidden = true;
      if (x) preview({ sku: x.sku, center_xz: xz, yaw_rad: h.yaw, snap: false, placement_id: h.id, ...sizeArgs(x), ...slotArg(x.sku, x.size_m, xz, h.yaw, h.id), ...(h.surface === "wall" ? { base_m: Math.max(0, h.y) } : {}) }, (r) => { viewer.holdVerdict(r.verdict); showGaps(r); });
    },
    // 끄는 길에 다른 가구·벽이 있으면 닿는 자리에서 멈춘다 (그룹이면 구성원 모두의 실제 형상으로)
    block: (h, from, to, yaw) => {
      if (h.kind !== "placement") return to;
      const g = h.group && moveSet(h.id), mate = h.group && !g && pairOf(h.id);
      const r = blockMove(g ? [h.id, ...g.ids.filter((i) => i !== h.id)] : mate ? [h.id, mate] : [h.id], yaw, from, to, h.surface === "wall" ? h.y : undefined);
      blockNote(r.hit, r.normal);
      return r.xz;
    },
    // 들고 옮기거나 끌 때 벽·가전 옆에 착 붙는 자리 (없으면 null)
    snap: (h, xz, yaw) => {
      if (h.kind !== "placement") return null;
      const x = project?.scene_state.placements.find((q) => q.placement_id === h.id);
      return x ? snapAt(x.sku, x.size_m, xz, yaw ?? x.yaw_rad, x.placement_id, !!h.turned || turnedIds.has(x.placement_id)) : null;
    },
    onHoldClick: () => putDown(),
    onDragMove: (id, c, yaw) => {
      const x = project.scene_state.placements.find((q) => q.placement_id === id);
      if (!x) return;
      drag3d = id; selPl = id; selObj = null;
      fitBadge.hidden = true; // 옮기는 동안에는 전 자리 판정 문구를 치운다 (바닥 색이 지금 자리를 말해 준다)
      preview({ sku: x.sku, center_xz: c, yaw_rad: yaw ?? x.yaw_rad, snap: false, placement_id: id, ...sizeArgs(x), ...slotArg(x.sku, x.size_m, c, yaw ?? x.yaw_rad, id) }, (r) => { viewer.setDragVerdict(id, r.verdict); showGaps(r); });
    },
    onDragEnd: (id, c, baseY, yaw) => {
      const x = project.scene_state.placements.find((q) => q.placement_id === id);
      drag3d = null;
      setTab("sel");
      if (x && baseY !== undefined) x.base_m = baseY; // 저장 응답이 오기 전에도 올려 둔 높이 그대로
      // 붙는 물건은 화면에서 본 자리 그대로 저장한다 (서버가 다시 벽에 맞추면 본 것과 달라진다)
      if (x) patch(id, { center_xz: c, yaw_rad: yaw ?? x.yaw_rad, check: "end", ...(snappable(x.sku) ? { snap: false } : {}), ...slotArg(x.sku, x.size_m, c, yaw ?? x.yaw_rad, id) });
    },
    onDropSku: (sku, p) => placeAt(sku, p),
    // 회전 고리: 돌리는 동안 판정만 다시 보고, 놓으면 저장
    onRingMove: (it) => {
      if (it.kind !== "placement") return;
      const x = project.scene_state.placements.find((q) => q.placement_id === it.id);
      if (!x) return;
      drag3d = it.id;
      preview({ sku: x.sku, center_xz: it.xz, yaw_rad: it.yaw, snap: false, placement_id: it.id, slot: false, ...sizeArgs(x) }, (r) => { viewer.setDragVerdict(it.id, r.verdict); showGaps(r); });
    },
    // 장 끝 손잡이: 끄는 동안 화면에서 바로 늘리고, 놓으면 저장
    stretch: (base, side, want, free, axis = "w") => {
      const x = project.scene_state.placements.find((q) => q.placement_id === base.id);
      return x ? stretchTo(base, side, want, stretchStops(base.id), { min: STRETCH_MIN_M[axis], max: SIZE_MAX[axis] / 1000, free }) : null;
    },
    onStretchMove: (id, r, axis = "w") => {
      const x = project.scene_state.placements.find((q) => q.placement_id === id);
      if (!x) return;
      x.center_xz = [...r.xz]; x.size_m = axis === "d" ? [x.size_m[0], x.size_m[1], r.w] : [r.w, x.size_m[1], x.size_m[2]];
      viewer.setPlacements(project.scene_state.placements, selPl);
    },
    onStretchEnd: (base, r, axis = "w") => stretchSave(base, r, axis),
    onRingEnd: (it) => { drag3d = null; markTurned(it); savePose(it); },
  });
  const saveCamera = () => { try { saveUiState(pid, { cam: viewer.camera() }); } catch { /* 이미 닫힌 화면 */ } };
  // 첫 화면 ‘최근에 만든 집’ 카드에 쓸 미리보기. 3D가 다 뜬 뒤와 화면을 떠날 때 찍는다
  let thumbT = 0;
  const saveThumb = () => { try { if (project && room && !viewer.walking()) saveHomeThumb(pid, viewer.thumb()); } catch { /* 미리보기는 없어도 된다 */ } };
  const thumbSoon = () => { clearTimeout(thumbT); thumbT = setTimeout(saveThumb, 4000); };
  cleanup.push(() => clearTimeout(thumbT), saveThumb, saveCamera, () => viewer.dispose()); // 화면을 떠나기 전에 미리보기와 카메라부터 적어 둔다
  window.addEventListener("pagehide", saveCamera);
  cleanup.push(() => window.removeEventListener("pagehide", saveCamera));
  const restoredCam = viewer.setCamera(saved.cam);
  if (VIEWS.includes(saved.view) && saved.view !== "3d") setView(saved.view, restoredCam);
  const svg = document.getElementById("plan");
  let mode = "move", draft = [], dragging = null, version = -1, zoneSel = null, project, room, zones, pv;
  let homeInfo = null, onbShown = false, tourLater = null; // 우리 집 정보 (온보딩·보유 가전·설비 핀)
  const popupOpen = () => !!document.querySelector(".pf, .onb");
  // 도면을 붙였는데 아직 맞추기 창을 안 보여 준 집 (그 창이 먼저다)
  const fitPending = () => { const at = project?.floorplan?.uploaded_at; return !!(project?.floorplan?.place && at && uiState(pid).planFitAsked !== at); };
  // 앞 창이 닫히면: 도면 맞춘 결과를 한 문장으로 알리고, 아직 안 물은 우리 집 질문 → 둘러보기 안내 차례로 연다
  const afterPopup = (saved) => {
    // 저장하지 않고 닫으면 처음 맞춘 결과가 어디에도 안 보이니 한 문장으로 알린다 (저장했으면 이미 알렸다)
    if (!saved && project?.floorplan?.applied) toast(resultSentence(project.floorplan));
    if (homeInfo?.pending && !onbShown) { onbShown = true; setTimeout(() => openOnb(), 300); return; }
    if (tourLater) { const t = tourLater; tourLater = null; setTimeout(t, 400); }
  };
  let tabletop = () => false; // 카탈로그를 받은 뒤 채운다
  let mountOf = () => null;   // 설치 방식: wall(벽에 건다) · flush(뒷면을 벽에) · builtin(벽이나 장에). 서버가 정한다
  let slotOf = () => false;   // 하부장·키큰장 칸에 끼워 넣는 빌트인인지 (서버가 정한다)
  const hangs = (sku) => mountOf(sku) === "wall" || !!decorOf(sku)?.hang; // 벽걸이 제품과 벽 후드
  const hungId = (id) => hangs(project?.scene_state.placements.find((q) => q.placement_id === id)?.sku);
  let lastHang = null; // 벽걸이 제품을 들고 있을 때 마지막으로 가리킨 벽 자리 {xz, yaw, base, wall}
  let selOp = null; // 고른 스캔 문·창 (폭·높이 바꾸기)
  let armed = null, selPl = null, selObj = null, drag = null, cat = typeof saved.cat === "string" ? saved.cat : "", catalog = [];
  const sims = new Set(); // 켜 둔 살아 보기 (채광·와이파이·동선을 같이 켤 수 있다)
  const SIM_ORDER = ["daylight", "wifi", "flow"], SIM_KO = { daylight: "채광", wifi: "와이파이", flow: "동선" };
  const simOn = (k) => sims.has(k);
  const saveSims = () => saveUiState(pid, { sims: [...sims] });
  const secOf = (k) => document.querySelector(`#simctl [data-sec="${k}"]`);
  const ctlOf = (k) => secOf(k)?.querySelector(".sim-ctl"), resOf = (k) => secOf(k)?.querySelector(".sim-res");
  let overlay = "", simState = { date: new Date().toISOString().slice(0, 10), time: "12:00" };
  const prodOf = (sku) => catalog.find((p) => p.sku === sku);
  // 공간 꾸미기 가구 (제품 정보 없이 모양만, sku = "decor:종류"). 주문·설치 신청에는 넣지 않는다
  let decorList = [];
  const isDecor = (sku) => typeof sku === "string" && sku.startsWith("decor:");
  const decorOf = (sku) => decorList.find((d) => d.sku === sku);
  const nameOf = (sku) => prodOf(sku)?.name || decorOf(sku)?.name || sku;
  // 받침 있으면 "을", 없으면 "를" (한글이 아니면 "을(를)")
  const eul = (w) => { const c = w.charCodeAt(w.length - 1) - 0xac00; return c < 0 || c > 11171 ? "을(를)" : c % 28 ? "을" : "를"; };
  const gwa = (w) => { const c = w.charCodeAt(w.length - 1) - 0xac00; return c < 0 || c > 11171 ? "와(과)" : c % 28 ? "과" : "와"; };
  // ---- 벽·가전 옆에 착 붙기 (js/snap.js). 장·소파·침대·책상과 바닥에 세우는 LG 가전만 붙는다 ----
  const SNAP_MORE = new Set(["decor:sofa", "decor:bed", "decor:desk"]);
  const HOOD_SKUS = new Set(["decor:hood", "decor:islandhood"]); // 인덕션 위에 다는 것: 바닥 가구처럼 벽·옆에 붙이지 않는다
  const MOUNT_REACH_M = 0.6; // 벽에 붙여 설치하는 제품(월핏·핏 앤 맥스·빌트인)은 더 멀리서도 벽으로 끌려간다 (서버 mount.py와 같은 값)
  const SNAP_MARGIN_M = 0.03; // 가전은 벽에서 뒤 여유 + 이만큼 띄운다 (서버 '벽에 붙이기'와 같은 값)
  const isPurifier = (sku) => prodOf(sku)?.category === "water_purifier";
  const snappable = (sku) => (isDecor(sku)
    ? (decorOf(sku)?.group === "storage" && sku !== "decor:island" && !HOOD_SKUS.has(sku)) || SNAP_MORE.has(sku)
    : !!prodOf(sku) && !tabletop(sku) && !isPurifier(sku) && !hangs(sku));
  const sideNeed = (sku) => (isDecor(sku) ? 0 : (prodOf(sku)?.clearance_mm?.side || 0) / 1000);
  // 빌트인을 하부장·키큰장 줄 가까이 가져가면 줄에 끼운 자리 (js/slot.js, 서버와 같은 계산). 장은 놓을 때 서버가 칸을 내준다
  const slotAt = (sku, size, xz, skipId = null) => {
    if (!size || !project || !slotOf(sku)) return null;
    const c = prodOf(sku)?.clearance_mm || {};
    const cabs = project.scene_state.placements.filter((q) => q.sku in DOOR_BACK_M && q.size_m && q.placement_id !== skipId)
      .map((q) => ({ id: q.placement_id, sku: q.sku, xz: q.center_xz, yaw: q.yaw_rad, w: q.size_m[0], h: q.size_m[1], d: q.size_m[2], hex: q.hex, topHex: q.top_hex, keep: isLocked(q.placement_id) || !!q.host_of }));
    // 스캔한 낮은 수납장도 하부장처럼 칸을 내준다 (앞뒤는 서버가 정해 준다)
    const gone = project.scene_state.hidden_objects || [];
    for (const h of project.scene_state.scan_hosts || []) {
      if (!gone.includes(h.placement_id)) cabs.push({ id: h.placement_id, sku: "decor:basecab", xz: h.center_xz, yaw: h.yaw_rad, w: h.size_m[0], h: h.size_m[1], d: h.size_m[2], door: 0, scanned: true });
    }
    const side = (c.side || 0) / 1000;
    const sl = slotPose({ w: size[0], h: size[1], d: size[2], side, back: (c.back || 0) / 1000 }, xz, cabs);
    if (!sl) return null;
    // 끄는 동안 3D에 보여 줄 모습: 칸을 내준 장 조각과 위를 덮는 상판
    const by = Object.fromEntries(cabs.map((q) => [q.id, q]));
    const ids = [...new Set(sl.edits.map((e) => e.id || e.like))];
    sl.carve = {
      hide: ids.filter((id) => !by[id].scanned), hideObjects: ids.filter((id) => by[id].scanned),
      pieces: sl.edits.filter((e) => e.xz).map((e, i) => { const q = by[e.id || e.like];
        return { placement_id: `carve-${i}`, sku: q.sku, center_xz: e.xz, yaw_rad: q.yaw, size_m: [e.w, q.h, q.d], hex: q.hex, top_hex: q.topHex, verdict: "fit" }; }),
      lid: sl.cover && { xz: sl.xz, yaw: sl.yaw, size_m: [...size],
        slot: { top_m: sl.cover.top, depth_m: sl.cover.depth, off_m: sl.cover.off, look: sl.cover.look, hex: sl.cover.hex, top_hex: sl.cover.topHex, left_m: side, right_m: side, back_m: sl.cover.seat } },
    };
    return sl;
  };
  // 저장·판정에 같이 보낸다: 화면에서 장 줄에 끼워 둔 자리일 때만 서버가 장을 자른다 (Alt로 그냥 둔 자리는 그대로)
  const slotArg = (sku, size, xz, yaw, skipId = null) => {
    const sl = slotAt(sku, size, xz, skipId);
    return { slot: !!sl && Math.hypot(sl.xz[0] - xz[0], sl.xz[1] - xz[1]) < 2e-3 && Math.abs(Math.atan2(Math.sin(sl.yaw - yaw), Math.cos(sl.yaw - yaw))) < 1e-3 };
  };
  // 직접 돌린 제품·가구: 벽에 붙을 때 방향을 다시 돌려놓지 않는다 (팀원 의견: 붙일 때 멋대로 가로로 돌아가서 불편)
  const turnedIds = new Set(Array.isArray(saved.turned) ? saved.turned : []);
  const markTurned = (it) => { if (it?.kind !== "placement" || turnedIds.has(it.id)) return; turnedIds.add(it.id); saveUiState(pid, { turned: [...turnedIds].slice(-200) }); };
  const snapAt = (sku, size, xz, yaw, skipId = null, keepYaw = false) => {
    if (!size || !room || !project || !snappable(sku)) return null;
    const sl = slotAt(sku, size, xz, skipId);
    if (sl) return { xz: sl.xz, yaw: sl.yaw, wall: true, slot: true, carve: sl.carve };
    const gone = new Set(project.scene_state.hidden_walls || []);
    const walls = room.walls.filter((w) => !gone.has(w.wall_id)).map((w) => ({ start: w.start, end: w.end, t: w.thickness_m || 0.1 }));
    const others = project.scene_state.placements
      .filter((q) => q.placement_id !== skipId && q.size_m && !(q.base_m > 0) && q.sku !== "decor:rug" && !isPurifier(q.sku))
      .map((q) => ({ xz: q.center_xz, yaw: q.yaw_rad, w: q.size_m[0], d: q.size_m[2], side: sideNeed(q.sku) }));
    const mid = walls.reduce((a, w) => [a[0] + (w.start[0] + w.end[0]) / 2 / walls.length, a[1] + (w.start[1] + w.end[1]) / 2 / walls.length], [0, 0]);
    const back = isDecor(sku) ? 0 : (prodOf(sku)?.clearance_mm?.back || 0) / 1000 + SNAP_MARGIN_M;
    const r = snapPose({ xz, yaw, w: size[0], d: size[2], side: sideNeed(sku), backOff: back, keepYaw, ...(mountOf(sku) ? { reach: MOUNT_REACH_M, mustBack: true } : {}) }, walls, others, mid);
    const sl2 = r.wall ? slotAt(sku, size, r.xz, skipId) : null; // 벽에 붙고 보니 장 줄 안이면 줄에 맞춘다
    if (sl2) return { xz: sl2.xz, yaw: sl2.yaw, wall: true, slot: true, carve: sl2.carve };
    return r.wall || r.side || r.yaw !== yaw ? r : null;
  };
  // 벽걸이 제품을 걸 수 있는 벽: 서 있는 스캔 벽(방 안쪽 면)과 놓은 가벽(양쪽 면)
  const hangWalls = () => {
    const gone = new Set(project.scene_state.hidden_walls || []);
    const out = room.walls.filter((w) => !gone.has(w.wall_id)).map((w) => ({ id: w.wall_id, start: w.start, end: w.end, t: w.thickness_m || 0.1, h: w.measured?.height_m || w.scanned.height_m }));
    for (const q of project.scene_state.placements) {
      if (q.sku !== "decor:wall" || !q.size_m) continue;
      const u = q.yaw_rad - Math.PI / 2, hx = (Math.cos(u) * q.size_m[0]) / 2, hz = (Math.sin(u) * q.size_m[0]) / 2;
      out.push({ id: q.placement_id, start: [q.center_xz[0] - hx, q.center_xz[1] - hz], end: [q.center_xz[0] + hx, q.center_xz[1] + hz], t: q.size_m[2], h: q.size_m[1], both: true });
    }
    return out;
  };
  // 가리키는 벽 자리. 벽을 안 가리키면(바닥·평면도) 가장 가까운 벽에, 높이는 지금 높이(없으면 기본 높이) 그대로
  const hangPose = (sku, size, o, d, floorP, base) => {
    if (!size || !room || !project) return null;
    const walls = hangWalls(), item = { w: size[0], h: size[1], d: size[2] };
    const mid = walls.reduce((a, w) => [a[0] + (w.start[0] + w.end[0]) / 2 / walls.length, a[1] + (w.start[1] + w.end[1]) / 2 / walls.length], [0, 0]);
    const hit = o && hangAtRay(o, d, walls, item, mid);
    if (hit) return hit;
    const near = floorP && hangNear(floorP, walls, item, mid);
    return near ? { ...near, base: base != null ? clampBase(base, item.h, near.h) : defaultBase(HOOD_SKUS.has(sku) ? "hood" : prodOf(sku)?.category, item.h, near.h) } : null;
  };
  const sizeArgs = (x) => (isDecor(x?.sku) && x.size_m ? { size_m: [...x.size_m] } : {});
  const lgOnly = (pls) => pls.filter((x) => !isDecor(x.sku));
  const HINT = {
    move: "제품이나 가구를 누르면 고를 수 있어요. 제품 위에 뜨는 메뉴로 옮기고 돌려 보세요",
    rect: "평면도에서 드래그해 영역을 그리세요 (5cm 단위).",
    poly: "꼭짓점을 차례로 누르고, 첫 점을 다시 누르거나 더블클릭하면 완성됩니다.",
  };
  let renderAct = () => {}; // 3D 아래 조작 버튼 (아래에서 채운다)
  // 고정: 다 꾸민 물건은 고정해 두면 끌어도, 키보드로도 안 움직인다 (scene_state.locked)
  const isLocked = (id) => !!id && (project?.scene_state.locked || []).includes(id);
  // ---- 여러 개 고르기·그룹 (docs/specs/collide.md) ----
  // Ctrl(⌘)+클릭으로 고르기에 더하거나 빼고, Ctrl+G로 묶는다. 그룹은 가구 id만 묶는다 (형상·색은 각자 그대로)
  let multi = new Set();
  const groupOf = (id) => (id && (project?.scene_state.groups || []).find((g) => g.ids.includes(id))) || null;
  // 빌트인 정수기와 같이 놓인 하부장은 늘 한 묶음 (들면 같이 들리고, 서버도 한쪽을 옮기면 다른 쪽을 같이 옮긴다)
  const pairOf = (id) => {
    const pls = project?.scene_state.placements || [];
    const x = id && pls.find((q) => q.placement_id === id);
    if (!x) return null;
    const y = x.host_of ? pls.find((q) => q.placement_id === x.host_of) : pls.find((q) => q.host_of === id);
    const wp = x.host_of ? y : x;
    return y && prodOf(wp?.sku)?.category === "water_purifier" ? y.placement_id : null;
  };
  // 같이 움직일 묶음: Ctrl·Shift로 여러 개 골랐으면 고른 것 전부(묶지 않아도), 아니면 그 가구의 그룹
  // 고른 것 중 그룹에 든 가구가 있으면 그 그룹 구성원도 같이 (그룹은 늘 함께 움직인다)
  const moveSet = (id) => {
    if (!id) return null;
    if (multi.size >= 2 && multi.has(id)) {
      const ids = new Set([id, ...multi]);
      [...ids].forEach((i) => groupOf(i)?.ids.forEach((j) => ids.add(j)));
      const g = groupOf(id);
      if (g && ids.size === g.ids.length) return g;
      return { group_id: null, ids: [...ids].filter((i) => plOf(i)) };
    }
    return groupOf(id);
  };
  const plOf = (id) => project?.scene_state.placements.find((q) => q.placement_id === id);
  // 옮기는 길에 다른 가구·벽이 있으면 처음 닿는 자리에서 멈춘다. 서버(recommender/collide.py)와 같은 계산
  // ids[0]이 끄는 것, 나머지는 같이 움직이는 그룹 구성원 (지금 간격 그대로)
  const blockMove = (ids, yaw, from, to, baseY) => {
    const lead = plOf(ids[0]);
    if (!project || !room || !lead?.size_m || lead.tabletop) return { xz: to, hit: null, normal: null };
    const movers = ids.map(plOf).filter((q) => q?.size_m).map((q) => {
      const b = colBody(q);
      if (q === lead) {
        b.xz = [...from];
        if (yaw !== undefined) b.yaw = yaw;
        if (baseY !== undefined) { b.y1 = baseY + (b.y1 - b.y0); b.y0 = baseY; }
      } else b.xz = [q.center_xz[0] + from[0] - lead.center_xz[0], q.center_xz[1] + from[1] - lead.center_xz[1]];
      return b;
    });
    const slotIn = ids.length === 1 && !isDecor(lead.sku) && slotOf(lead.sku); // 장 칸에 끼우는 빌트인은 끼우기 규칙이 따로 본다
    const ss = project.scene_state;
    const obs = bodiesFrom(ss.placements, room.walls, room.objects, ids, {
      flat: decorList.filter((d) => d.flat).map((d) => d.sku), hidden: [...(ss.hidden_objects || []), ...(ss.hidden_walls || [])],
      slot_hosts: slotIn ? Object.keys(DOOR_BACK_M) : [], scan_hosts: (ss.scan_hosts || []).map((c) => c.placement_id) });
    const r = sweep(movers, [to[0] - from[0], to[1] - from[1]], obs);
    return { xz: [from[0] + r.delta[0], from[1] + r.delta[1]], hit: r.hit, normal: r.normal };
  };
  // 닿은 것을 한 줄로: '오른쪽 서랍장과 닿았어요'. 같은 것에 닿아 있는 동안은 되풀이하지 않는다
  let lastBlock = null;
  const wa = (w) => { const c = w.charCodeAt(w.length - 1); return c >= 0xac00 && c <= 0xd7a3 && (c - 0xac00) % 28 ? "과" : "와"; };
  const blockNote = (hit, normal) => {
    if (!hit) { lastBlock = null; return; }
    if (lastBlock === hit) return;
    lastBlock = hit;
    const x = plOf(hit), o = !x && room.objects.find((q) => q.object_id === hit);
    const name = x ? (decorOf(x.sku)?.name || prodOf(x.sku)?.name || "가구") : o ? OBJ[o.category] || "기존 가구" : "벽";
    let side = "";
    if (normal && viewer) { // 닿은 쪽 = 빼내는 쪽의 반대. 지금 화면 기준으로 말한다
      const { fwd, right } = viewer.screenAxes(), dx = -normal[0], dz = -normal[1];
      const a = dx * right[0] + dz * right[1], b = dx * fwd[0] + dz * fwd[1];
      side = Math.abs(a) >= Math.abs(b) ? (a > 0 ? "오른쪽 " : "왼쪽 ") : b > 0 ? "안쪽 " : "앞쪽 ";
    }
    toast(`${side}${name}${wa(name)} 닿았어요`);
  };
  const setLocked = guard(async (id, on) => {
    const ss = project.scene_state;
    ss.locked = on ? [...(ss.locked || []).filter((i) => i !== id), id] : (ss.locked || []).filter((i) => i !== id);
    renderAct();
    await put(`/api/projects/${pid}/locked`, { id, locked: on });
    toast(on ? "고정했어요. 이제 끌어도 안 움직여요" : "고정을 풀었어요");
  });
  let trackFurnX = () => {}; // 가구 치우기에서 가구마다 뜨는 ✕ 자리
  let trackFlowX = () => {}; // 동선에서 길이 막힌 제품의 ✕ 자리 (아래에서 채운다)
  const setHint = (msg) => {
    renderAct();
    if (msg) { document.getElementById("hint").textContent = msg; return; }
    document.getElementById("hint").innerHTML = armed ? (hangs(armed) ? `<b>벽</b>을 가리키면 그 자리에 걸려요. 위아래로 움직여 높이를 맞추고 누르세요` : tabletop(armed)
      ? `바닥이나 <b>식탁·아일랜드·하부장 위</b>를 누르면 그 자리에 놓여요. 아래 <b>알맞은 자리에 놓기</b>도 돼요`
      : `3D 바닥에서 놓을 자리를 누르거나, 아래 <b>알맞은 자리에 놓기</b>를 눌러 보세요`) : HINT[mode];
    const u = document.getElementById("unarm");
    if (u) u.onclick = (e) => { e.preventDefault(); armed = null; ghost(null); setHint(); renderLib(); };
  };

  // ---- 제품 서랍 ----
  catalog = await api("/api/catalog");
  setProductSurfaces(catalog); // 재질대로 반짝이고 비치게
  decorList = (await api("/api/decor").catch(() => ({ items: [] }))).items;
  // 빌트인 주방 맞춤장: 종류·마감·공식 기준이 있는 모델 (마감 색은 LG 가전 색과 따로)
  const cabInfo = await api("/api/cabinet/kinds").catch(() => ({ kinds: [], finishes: {}, rules: [] }));
  setCabinetKinds(cabInfo);
  const ruleSkus = new Set(cabInfo.rules.flatMap((r) => r.skus));
  const cabKind = (k) => cabInfo.kinds.find((q) => q.kind === k);
  // 벽면 맞춤가구: 프리셋(IKEA 공개 치수 / HouseTwin 시작값)과 시작 세트
  const cabPresets = await api("/api/cabinet/presets").catch(() => null);
  let runEd = null, realState = null; // 편집 중인 세트와 편집 전 장면 (취소하면 이것으로 돌아간다)
  let cabSku = null; // 제품 상세에서 '맞춤장 만들기'로 고른 가전: 장을 놓으면 그 안에 넣는다
  let cabAlso = []; // 마감을 같이 바꿀 다른 장
  const doorReports = new Map(); // 장 id → 문 열림 3D 근사 검사 (그릴 때마다 다시)
  // 설치 방식이 built_in·built_in_look인 냉장고·김치냉장고·식기세척기만 맞춤장에 넣는다
  const cabHostKind = (p) => (!p || !["built_in", "built_in_look"].includes(p.install_type) ? null
    : cabInfo.kinds.find((k) => k.stage === 1 && k.host.includes(p.category))?.kind || null);
  const cabCandidates = (kind) => {
    const hosts = cabKind(kind)?.host || [];
    return catalog.filter((p) => hosts.includes(p.category) && ["built_in", "built_in_look"].includes(p.install_type) && p.sale_status !== "discontinued" && p.product_dims_mm?.w)
      .map((p) => ({ sku: p.sku, name: p.name, rule: ruleSkus.has(p.sku) }))
      .sort((a, b) => b.rule - a.rule || a.name.localeCompare(b.name, "ko"));
  };
  // 구매 예정 가전 → 맞춤가구 배치안 가전 목록 (모델을 고른 빌트인만 미리 담고, 종류만 고른 건 그 종류 목록부터 연다)
  const plannedForFlow = () => {
    const cats = APP_CATS.map(([c]) => c), mine = (homeInfo?.profile?.planned || []).filter((x) => cats.includes(x.category));
    const skus = mine.filter((x) => x.sku && ["built_in", "built_in_look"].includes(prodOf(x.sku)?.install_type)).map((x) => x.sku);
    return { skus, cat: (mine.find((x) => !x.sku) || mine[0])?.category };
  };
  // ---- 벽면 맞춤가구 편집기 (wallrun.js): 미리보기는 화면에만, 확정해야 저장 ----
  const BAY_PRESET = { fridge: "bay_fridge", dishwasher: "bay_dishwasher", oven_tall: "bay_oven", cooktop_base: "bay_cooktop", tvwall: "tvwall" };
  // 브라우저 점검(tests/e2e)용: 지금 화면 장면과 고르기
  window.__lgbScene = () => project?.scene_state.placements || [];
  window.__lgbWallSpot = (id) => viewer.wallSpot(id);
  window.__lgbRunPick = (wid) => { if (runEd?.picking()) runEd.pickWall(wid); }; // 3D 벽 클릭과 같은 경로
  window.__lgbCam = (c) => viewer.setCamera(c);
  window.__lgbSelect = (id) => { if (!project) return; selPl = id; selObj = null; draw(); renderInspector(); };
  const endRun = () => { runEd = null; realState = null; viewer.markWall(null); studio.classList.remove("run-on"); setHint(); syncUndo(); };
  const openRun = (start = {}) => {
    if (!cabPresets || !project || !room) { toast("맞춤가구 목록을 아직 못 불러왔어요", true); return; }
    if (runEd) runEd.cancel();
    if (walking) setWalking(false);
    realState = project.scene_state;
    selPl = null; selObj = null;
    studio.classList.add("run-on");
    renderInspector();
    runEd = openRunEditor(document.getElementById("runEd"), {
      pid, room, presets: cabPresets, finishes: cabInfo.finishes, kinds: Object.fromEntries(cabInfo.kinds.map((k) => [k.kind, k])),
      api, toast, nameOf, candidates: cabCandidates, category: (sku) => prodOf(sku)?.category,
      planned: plannedForFlow, // 온보딩에서 고른 구매 예정 가전을 배치안 가전 목록에 미리 담는다
      builtIn: (sku) => ["built_in", "built_in_look"].includes(prodOf(sku)?.install_type), // 빌트인·빌트인 핏만 맞춤장에 넣는다
      placed: () => (realState || project.scene_state).placements,
      preview: (ss) => { project.scene_state = ss; viewer.setHomeMarks(homeMarks(homeInfo, ss.placements)); draw(); },
      restore: (end) => { if (realState) project.scene_state = realState; viewer.setHomeMarks(homeMarks(homeInfo, project.scene_state.placements)); draw(); if (end) endRun(); },
      // 모듈 하나를 놓거나 저장할 때마다: 저장된 장면을 원래 장면으로 삼는다 (취소해도 이미 놓은 것은 남는다)
      saved: (resp) => { realState = resp.scene_state; project.scene_state = resp.scene_state; document.dispatchEvent(new Event("lgb:changed")); },
      runs: () => (realState || project.scene_state).cab_runs || [],
      assembly: () => (realState || project.scene_state).kitchen_assembly || null,
      confirmed: async (_resp, msg) => {
        if (realState) project.scene_state = realState;
        endRun();
        toast(msg || "배치를 확정했어요");
        await refresh(true);
      },
      // 미리보기 장면으로 그린 뒤의 문 열림 근사 (장 안 가전 문 · 아일랜드 서랍)
      doors: (ss) => ss.placements.filter((x) => x.cab && doorReports.has(x.placement_id)).map((x) => {
        const app = ss.placements.find((q) => q.in_cab === x.placement_id);
        return { id: x.placement_id, label: `${nameOf(app?.sku)} 문`, ...doorReports.get(x.placement_id) };
      }),
      wallPick: (on) => { viewer.setWallPick(on, "hover"); setHint(on ? "3D에서 맞춤가구를 만들 벽을 눌러 주세요" : undefined); },
      lookWall: (wid) => { const w = room.walls.find((q) => q.wall_id === wid); if (w) viewer.lookAt([(w.start[0] + w.end[0]) / 2, (w.start[1] + w.end[1]) / 2]); },
      markWall: (wid) => { const w = wid && room.walls.find((q) => q.wall_id === wid); viewer.markWall(w ? { start: w.start, end: w.end } : null); },
      // 배치안에 넣을 가전 고르기: 빌트인·빌트인 핏, 판매 중, 치수 있는 모델 (색은 카탈로그 cmf 값 그대로)
      planProducts: (cats) => catalog.filter((p) => cats.includes(p.category) && ["built_in", "built_in_look"].includes(p.install_type) && p.sale_status !== "discontinued" && p.product_dims_mm?.w)
        .map((p) => ({ sku: p.sku, name: p.name, category: p.category, color: (p.cmf_options || []).map((c) => c.color).filter(Boolean).join(" / ") || null })),
      look: (xz) => viewer.lookAt(xz),
      onHist: () => syncUndo(),
    }, start);
    syncUndo();
  };
  // 제품 상세의 '맞춤장 만들기': 이미 놓은 가전이면 그 자리에서 감싸고(새로 놓지 않음), 아니면 벽을 골라 같이 미리 본다
  const cabForProduct = (p) => {
    const kind = cabHostKind(p), preset = BAY_PRESET[kind];
    if (!preset) { toast("이 제품은 맞춤장을 만들 수 없어요", true); return; }
    const pls = project.scene_state.placements;
    const mine = pls.find((q) => q.sku === p.sku && !q.in_cab);
    const held = pls.find((q) => q.sku === p.sku && q.in_cab);
    if (!mine && held) { // 이미 장에 들어 있으면 그 장을 고른다
      selPl = held.in_cab; draw(); renderInspector(); viewer.lookAt(held.center_xz);
      toast("이미 맞춤장 안에 있어요. 그 장을 골랐어요");
      return;
    }
    if (mine) {
      // 놓인 가전 그대로 연결하고(새로 만들지 않음), 장 가운데를 그 가전 자리에 맞춘다(anchor_app). 가까운 벽이 둘 비슷하면 고르게 한다
      const rows = { base: [{ uid: "fridge0", preset, gap_mm: 0, app: { id: mine.placement_id } }], wall: [] };
      const near = nearWalls(room, mine.center_xz);
      const sure = near.length === 1 || (near.length > 1 && near[1].d - near[0].d > 0.25);
      openRun({ ...(sure ? { wall_id: near[0].w.wall_id } : {}), room: "kitchen", rows, anchor_app: mine.placement_id,
        note: sure ? `이미 놓은 ${p.name}${eul(p.name)} 그 자리에서 감싸요. 새로 놓지 않아요`
          : `${p.name} ${near.length ? "옆에 벽이 둘이라" : "가까이에 벽이 없어"} 어느 벽에 붙일지 골라 주세요. 가전은 새로 놓지 않아요` });
      return;
    }
    openRun({ room: kind === "tvwall" ? "living" : "kitchen", rows: { base: [{ uid: "fridge0", preset, gap_mm: 0, app: { sku: p.sku } }], wall: [] },
      note: `벽을 고르면 ${p.name}${gwa(p.name)} 맞춤장을 같이 미리 보여 줘요` });
  };
  // ---- 공간 꾸미기 라이브러리: 전체 / LG 가전 / 가구 / 수납 / 소품. 벽체·구조 변경은 전체 맨 위 ----
  // 벽지·바닥 색 (탭을 집이 다 열리기 전에 눌러도 되게 탭보다 먼저 둔다)
  let FIN = [];
  const finById = (id) => FIN.find((f) => f.id === id);
  const curFinish = (kind) => project?.scene_state.finish_ids?.[kind] || null;
  // 방마다 벽지: 벽으로 닫힌 칸이 방 (GET /rooms). paintRoom = 지금 칠할 방 (null이면 집 전체)
  let ROOMS = { rooms: [], sides: {} }, paintRoom = null;
  const roomFin = () => project?.scene_state.room_finishes || {};
  const finishSet = () => {
    const out = Object.fromEntries(["wall", "floor"].map((k) => [k, finById(curFinish(k)?.id)]).filter(([, f]) => f));
    const rooms = Object.fromEntries(Object.entries(roomFin()).map(([rid, v]) => [rid, finById(v.id) ? { finish: finById(v.id), tone: v.tone } : null]).filter(([, v]) => v));
    if (Object.keys(rooms).length) Object.assign(out, { rooms, sides: ROOMS.sides });
    return out;
  };
  const inPoly = ([x, y], poly) => { let c = false; for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) { const [ax, ay] = poly[i], [bx, by] = poly[j]; if ((ay > y) !== (by > y) && x < ax + ((y - ay) * (bx - ax)) / (by - ay)) c = !c; } return c; };
  const roomAt = (p) => (p ? ROOMS.rooms.filter((r) => inPoly(p, r.polygon)).sort((a, b) => a.area_m2 - b.area_m2)[0] || null : null);
  const roomPicking = () => libTab === "finish" && ROOMS.rooms.length > 1;
  const markPaintRoom = () => viewer.markRoom(roomPicking() && paintRoom ? ROOMS.rooms.find((r) => r.room_id === paintRoom)?.polygon : null);
  const FIN_KIND = [["wall", "벽지"], ["floor", "바닥"]];
  const toneLabel = (f, t) => `${TEXTURE_KO[f.texture]} ${t.name.replace(/ 톤$/, "")}`;
  const finChip = (f, t) => {
    const cur = f.kind === "wall" && paintRoom ? roomFin()[paintRoom] || curFinish("wall") : curFinish(f.kind), on = cur?.id === f.id && cur.tone === t.hex, label = toneLabel(f, t);
    return `<button class="fin-sw${on ? " on" : ""}" data-fin="${esc(f.id)}" data-tone="${esc(t.hex)}" role="radio" aria-checked="${on}" aria-label="${esc(label)}" title="${esc(label)}"><img src="${swatchUrl(f, t.hex, 96)}" alt="" width="48" height="48" draggable="false"></button>`;
  };
  const libAside = studio.querySelector(".lib");
  const TABS = ["all", "lg", "furniture", "storage", "kitchen", "decor", "finish"];
  let libTab = TABS.includes(saved.libTab) ? saved.libTab : "lg"; // 가전을 사러 온 사람이 먼저 보는 것은 가전
  const SECTION = [["structure", "벽체 & 구조 변경"], ["furniture", "가구"], ["storage", "수납 & 선반"], ["decor", "인테리어 소품"]];
  const tileHtml = (d) => `<button class="dtile" data-decor="${esc(d.sku)}" draggable="true" title="${esc(d.label)} 놓기">
      <span class="dimg"><img src="img/decor/${esc(d.model)}.webp" alt="" loading="lazy" decoding="async" draggable="false" onerror="this.remove()"></span><span>${esc(d.label)}</span></button>`;
  const wallTile = () => `<button class="dtile ${wallPicking ? "on" : ""}" id="wallRm" aria-pressed="${wallPicking}" title="3D에서 철거할 벽을 눌러요">
      <span class="dimg"><img src="img/decor/wall-remove.webp" alt="" loading="lazy" decoding="async" draggable="false" onerror="this.remove()"></span><span>${wallPicking ? "벽 고르는 중" : "벽 제거"}</span></button>`;
  function renderDecorLib() {
    const box = document.getElementById("decorLib");
    if (libTab === "finish") { renderFinishes(); return; }
    const groups = libTab === "all" ? SECTION : SECTION.filter(([g]) => g === libTab);
    const kitchenHtml = libTab === "kitchen" || libTab === "all" ? kitchenLibHtml(cabInfo.kinds) : "";
    box.innerHTML = libTab === "lg" ? "" : libTab === "kitchen" ? kitchenHtml : (libTab === "all" ? `<button class="dsec-lg" data-go="lg">LG 가전 고르러 가기 <span aria-hidden="true">›</span></button>` : "") + groups.map(([g, title]) => {
      const items = decorList.filter((d) => d.group === g && d.listed !== false);
      const tiles = (g === "structure" ? [items.find((d) => d.sku === "decor:wall")].filter(Boolean).map(tileHtml).join("") + wallTile() + items.filter((d) => d.sku !== "decor:wall").map(tileHtml).join("") : items.map(tileHtml).join(""));
      return `<section class="dsec"><h3>${esc(title)}</h3><div class="dgrid">${tiles}</div></section>`;
    }).join("") + (libTab === "all" ? kitchenHtml : "");
    box.querySelectorAll("[data-decor]").forEach((b) => {
      b.classList.toggle("on", b.dataset.decor === "decor:wall" ? !!wallDraw : b.dataset.decor === armed);
      b.onclick = () => {
        if (wallPicking) setWallPick(false);
        openLib(false);
        if (b.dataset.decor === "decor:wall") { setWallDraw(!wallDraw); return; } // 벽은 바닥에 직접 그린다
        if (!b.closest("[data-cab-keep]")) cabSku = null; // 타일로 고른 장은 가전 없이 놓고, 놓은 뒤 오른쪽에서 고른다
        arm(b.dataset.decor); // 누르면 손에 들고, 바닥을 누르면 놓는다
      };
      b.ondragstart = (e) => e.dataTransfer.setData("text/sku", b.dataset.decor);
    });
    const wr = document.getElementById("wallRm");
    if (wr) wr.onclick = () => { openLib(false); if (wallDraw) setWallDraw(false); setWallPick(!wallPicking); };
    box.querySelector("[data-go]")?.addEventListener("click", () => setLibTab("lg"));
    if (["all", "furniture", "kitchen"].includes(libTab) && cabPresets) {
      box.insertAdjacentHTML("afterbegin", `<button class="run-cta" data-run-new><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 20h18M4 20V11h7v9M13 20V4h7v16M4 15h7M16 9v2M7 13v1"/></svg><span><b>벽면 맞춤가구 만들기</b><small>벽을 고르고 주방장·TV장·수납장을 늘어놓아요</small></span></button>`);
      box.querySelector("[data-run-new]").onclick = () => { openLib(false); openRun(); };
    }
    if (libTab === "kitchen" && cabPresets) mountHomeCombos(box, homeCtx, homeSt); // 우리 집 추천 조합 (맨 위)
  }
  // 우리 집 추천 조합 (homecombos.js): 미리보기는 화면에만, '이 조합 적용'해야 저장. 조합은 주방 탭을 처음 열 때 한 번 만든다
  let homeReal = null, benefitMeta = null;
  const homeSt = { auto: true };
  const homeCtx = {
    api, pid, toast, nameOf: (sku) => nameOf(sku), priceOf: (sku) => prodOf(sku)?.price_krw ?? null,
    benefitOf: (sku) => prodOf(sku)?.benefit ?? null, get benefitMeta() { return benefitMeta; },
    preview: (ss) => { if (!homeReal) homeReal = project.scene_state; selPl = null; selObj = null; multi = new Set(); project.scene_state = ss; draw(); renderInspector(); },
    restore: () => { if (homeReal) project.scene_state = homeReal; homeReal = null; draw(); },
    applied: async () => { homeReal = null; await refresh(true); },
  };
  const setLibTab = (t) => {
    libTab = t;
    libAside.dataset.tab = t;
    document.querySelectorAll("#libTabs [data-tab]").forEach((b) => { const on = b.dataset.tab === t; b.classList.toggle("on", on); b.setAttribute("aria-selected", on); });
    saveUiState(pid, { libTab: t });
    renderDecorLib();
    markPaintRoom(); // 벽지 탭을 떠나면 방 테두리를 지운다
    if (t === "lg") syncCatsMore(); // 탭이 가려져 있을 때는 칩 높이를 잴 수 없다
  };
  document.querySelectorAll("#libTabs [data-tab]").forEach((b) => (b.onclick = () => setLibTab(b.dataset.tab)));
  // 고른 꾸미기 가구: 위치·회전·크기 조절·주변 간격만 (가격·출처 같은 제품 정보는 없다)
  const LONG = new Set(["decor:wall", "decor:partition"]); // 길이만 바꾸는 것
  // 먼저 이 공간을 어떤 용도로 쓸지 묻고, 그 용도에 맞는 가전 종류부터 보여 준다 (카탈로그 zone_fit 기준)
  const ORDER = CATEGORY_GROUP.flatMap(([, , cs]) => cs);
  const rank = (c) => (ORDER.indexOf(c) < 0 ? 999 : ORDER.indexOf(c));
  const catsFor = (pu) => [...new Set(catalog.filter((p) => (p.demo_only || (p.listed !== false && (!catalog.some((x) => x.sale_status) || p.sale_status === "ACTIVE" || p.sale_status === "SOLD_OUT"))) && (!pu || (p.zone_fit || []).includes(pu))).map((p) => p.category))].sort((a, b) => rank(a) - rank(b));
  // 대분류(grp)와 품목(cat)은 늘 같은 쪽을 가리킨다: 다른 대분류의 품목을 고르면 대분류도 따라간다 (filters.js)
  let grp = "";
  ({ grp, cat } = scopeRestore({ grp: saved.grp, cat }, CATEGORY_GROUP)); // "": 대분류를 안 골랐으면 전체
  let sel = saved.sel && typeof saved.sel === "object" ? saved.sel : {};
  if (!catsFor("").includes(cat)) cat = "";
  const inGrp = (c) => !grp || catGroupOf(c, CATEGORY_GROUP) === grp;
  const inScope = (c) => (cat ? c === cat : inGrp(c));
  const setScope = (patch) => {
    const next = scopeAfter({ grp, cat }, patch, CATEGORY_GROUP);
    if (next.grp !== grp) catsOpen = false;
    if (next.grp !== grp || next.cat !== cat) sel = sel.install ? { install: sel.install } : {};
    ({ grp, cat } = next);
    saveUiState(pid, { grp, cat, sel });
    renderCats(); renderLib();
  };
  const renderCats = () => {
    // 대분류 타일: 다시 누르면 전체로. 파는 품목이 하나도 없는 분류는 누를 수 없다
    const sold = catsFor("");
    const gp = document.getElementById("grpPick");
    gp.innerHTML = `<div class="grp-grid" role="group" aria-label="가전 대분류">${CATEGORY_GROUP.map(([k, label, cs]) => `<button class="grp ${grp === k ? "on" : ""}" data-grp="${k}" aria-pressed="${grp === k}" ${cs.some((c) => sold.includes(c)) ? "" : "disabled"}>${GRP_ICON[k] || ""}<b>${esc(label)}</b></button>`).join("")}</div>`;
    gp.querySelectorAll("[data-grp]").forEach((b) => (b.onclick = () => setScope({ grp: grp === b.dataset.grp ? "" : b.dataset.grp })));
    document.getElementById("catRow").hidden = !grp;
    const inG = sold.filter(inGrp);
    document.getElementById("cats").innerHTML = (grp ? `<button class="chip ${cat ? "" : "on"}" data-cat="" aria-pressed="${!cat}">전체</button>` : "") + inG.map((c) => `<button class="chip ${cat === c ? "on" : ""}" data-cat="${esc(c)}" aria-pressed="${cat === c}">${esc(CATEGORY[c] || c)}</button>`).join("");
    document.querySelectorAll("#cats [data-cat]").forEach((b) => (b.onclick = () => setScope({ cat: cat === b.dataset.cat ? "" : b.dataset.cat })));
    syncCatsMore();
  };
  // 품목이 많으면 두 줄만 보이고 나머지는 '품목 더 보기'로 (고른 품목이 가려져 있으면 펼쳐 둔다)
  let catsOpen = false;
  const syncCatsMore = () => {
    const box = document.getElementById("cats"), more = document.getElementById("catsMore");
    const on = box.querySelector(".chip.on");
    box.classList.remove("clip");
    const tall = box.scrollHeight > CATS_CLIP_PX + 8;
    if (on && on.offsetTop - box.offsetTop > CATS_CLIP_PX - 8) catsOpen = true;
    box.classList.toggle("clip", tall && !catsOpen);
    more.hidden = !tall;
    more.textContent = catsOpen ? "품목 접기" : "품목 더 보기";
    more.setAttribute("aria-expanded", catsOpen);
  };
  document.getElementById("catsMore").onclick = () => { catsOpen = !catsOpen; syncCatsMore(); };
  // 같은 모델의 색·재질 다른 SKU는 한 줄로 묶고, 색·재질은 동그라미로 고른다
  const families = await api("/api/catalog/families");
  // 할인 시트 기준 시각·카드 결제일 할인 조건 (제품별 할인은 각 제품의 benefit). 못 받아도 판매가는 그대로 보인다
  benefitMeta = await api("/api/catalog/benefits").catch(() => null);
  const familyOf = (sku) => families.find((f) => f.variants.some((v) => v.sku === sku));
  const onTops = new Set(families.flatMap((f) => f.variants.filter((v) => v.tabletop).map((v) => v.sku)));
  tabletop = (sku) => onTops.has(sku); // 가구 위에 올려 둘 수 있는 가전 (서버가 정한다)
  const mounts = new Map(families.flatMap((f) => f.variants.filter((v) => v.mount).map((v) => [v.sku, v.mount])));
  mountOf = (sku) => mounts.get(sku) || null;
  const slots = new Set(families.flatMap((f) => f.variants.filter((v) => v.slot).map((v) => v.sku)));
  slotOf = (sku) => slots.has(sku);
  const pick = {}; // family_id → 고른 SKU
  const finishLabel = (v) => [v.color, v.material].filter(Boolean).join(" · ");
  // 목록 카드의 색 동그라미는 색마다 하나만
  // 색 점은 LGE.COM에 색 이름이 있는 것만 (hex_approx는 3D 근사색이라 색상 표시로 쓰지 않는다)
  const colorDots = (f) => f.variants.filter((x, i, a) => x.color && a.findIndex((y) => y.color === x.color && y.hex === x.hex) === i);
  // 단계별 옵션 필터: 종류를 고르면 설치 방식 → 종류 → 도어 수 → 용량 → … → 색상 순으로 좁힌다 (options.js)
  const inRange = (val, r) => { if (!r) return true; if (!val) return false; const [a, b] = r.split("-").map(Number); return val >= a && val <= b; };
  ["fW", "fH", "sortBy"].forEach((id) => (document.getElementById(id).onchange = () => renderLib()));
  // 지금 LGE.COM에서 파는 제품만 고를 수 있다 (판매중·일시품절). 비매품과 판매 여부를 확인 못 한 제품은 목록에 넣지 않는다
  // (API 서버가 아직 판매 여부를 안 주는 옛 버전이면 전부 보여 준다)
  const saleKnown = families.some((f) => f.variants.some((v) => v.sale_status));
  // 내놓는 모델(listed)만: 지금은 전달받은 3D 모델이 있는 제품만 목록에 나온다 (서버 data/catalog/lineup.json)
  const sellable = (v) => v.listed !== false && (!saleKnown || v.sale_status === "ACTIVE" || v.sale_status === "SOLD_OUT");
  const shop = families.map((f) => (f.demo_only ? f : { ...f, variants: f.variants.filter(sellable) })).filter((f) => f.variants.length);
  const stepsHtml = (steps) => steps.map((st) => `<li class="step ${st.picked ? "done" : ""}"><span class="step-l">${esc(st.label)}</span>
      <div class="chips">${st.values.map((v) => `<button class="chip ${st.picked === v.label ? "on" : ""}" data-step="${esc(st.key)}" data-val="${esc(v.label)}" aria-pressed="${st.picked === v.label}">${esc(v.label)} <i>${v.count}</i></button>`).join("")}</div></li>`).join("");
  const pickStep = (key, val) => {
    if (sel[key] === val) delete sel[key]; else sel[key] = val;
    saveUiState(pid, { sel });
    renderLib();
  };
  // 설치 방식(빌트인·일반)은 둘 중 하나를 고르는 버튼으로 늘 보이게, 나머지 옵션은 상세 필터 안에
  const renderInstall = (variants) => {
    const n = installCounts(variants), box = document.getElementById("installSeg");
    box.innerHTML = ["빌트인", "일반"].map((k) => `<button data-install="${k}" aria-pressed="${sel.install === k}" class="${sel.install === k ? "on" : ""}" ${n[k] || sel.install === k ? "" : "disabled"}>${k} <span class="n">(${n[k].toLocaleString("ko-KR")})</span></button>`).join("");
    box.querySelectorAll("[data-install]").forEach((b) => (b.onclick = () => pickStep("install", b.dataset.install)));
  };
  const renderSteps = (steps) => {
    const rest = steps.filter((st) => st.key !== "install");
    document.getElementById("steps").innerHTML = stepsHtml(rest);
    document.getElementById("stepsHint").hidden = !!cat || rest.length > 0;
    document.querySelectorAll("#steps [data-step]").forEach((b) => (b.onclick = () => pickStep(b.dataset.step, b.dataset.val)));
  };
  // 이 집에 들어가는 제품: 지금 목록 앞쪽 후보를 서버가 벽을 따라 놓아 보고(find_spot) 들어가는 것만 3개
  let recSkus = new Set(), suggItems = [], suggKey = "", suggTimer = 0, suggPool = [], suggReady = false;
  const isRec = (f) => f.variants.some((v) => recSkus.has(v.sku));
  const SUGG_POOL = 30, SUGG_WAIT_MS = 1200; // 연달아 놓는 동안에는 기다렸다가 한 번만
  const renderSugg = () => {
    const box = document.getElementById("sugg");
    box.hidden = !suggReady;
    // 들어가는 제품이 없으면 "없어요"로 끝내지 않고 다음에 볼 종류를 바로 고르게 한다
    const nextCats = catsFor("").filter((c) => c !== cat).slice(0, 3);
    box.innerHTML = suggItems.length ? `<div class="sugg-head"><h3>이 집에 들어가는 제품</h3><button class="ghost small" id="askBot">하우니에게 묻기</button></div>
      <ul>${suggItems.map((it) => {
        const f = familyOf(it.sku), v = f?.variants.find((x) => x.sku === it.sku) || {};
        return `<li><div class="sugg-card"><button class="sugg-main" data-sugg="${esc(it.sku)}" title="${esc(f?.name || it.sku)} 상세 보기">
          <span class="ph" style="background-color:${esc(v.hex || "#fff")}">${v.thumb ? `<img src="${esc(v.thumb)}" alt="" loading="lazy">` : ""}</span>
          <span class="nm">${esc(f?.name || it.sku)}</span>${typeof v.price_krw === "number" ? `<span class="vv">${v.price_krw.toLocaleString("ko-KR")}원</span>` : ""}</button>
          <button class="small sugg-place" data-splace="${esc(it.sku)}" aria-label="${esc(f?.name || it.sku)} 공간에 배치하기">배치</button></div></li>`;
      }).join("")}</ul>`
      : `<div class="sugg-head"><h3>현재 공간에 어울리는 제품을 찾아보세요</h3></div>
        <p class="sugg-empty">${cat ? `지금 고른 ${esc(CATEGORY[cat] || cat)} 중에는 이 집 벽에 들어가는 제품이 없어요.` : "이 집 벽을 따라 놓아 볼 제품을 골라 주세요."}</p>
        <div class="chips">${nextCats.map((c) => `<button class="chip" data-scat="${esc(c)}">${esc(CATEGORY[c] || c)} 추천 보기</button>`).join("")}
          <button class="chip" id="askBot">하우니에게 묻기</button></div>`;
    box.querySelectorAll("[data-sugg]").forEach((b) => (b.onclick = () => openDetail(b.dataset.sugg)));
    box.querySelectorAll("[data-splace]").forEach((b) => (b.onclick = () => { openLib(false); autoPlace(b.dataset.splace); }));
    box.querySelectorAll("[data-scat]").forEach((b) => (b.onclick = () => setScope({ cat: b.dataset.scat })));
    box.querySelector("#askBot")?.addEventListener("click", () => openBot(true));
  };
  const scheduleSuggest = () => {
    if (!project) return;
    // 추천은 LG 가전 자리만 본다. 가구·가벽을 놓거나 옮길 때마다 다시 계산하면 서버가 몇 초씩 막혀 버벅인다
    const key = JSON.stringify([suggPool, lgOnly(project.scene_state.placements).map((x) => x.placement_id), project.scene_state.hidden_objects]);
    if (key === suggKey) return;
    suggKey = key;
    clearTimeout(suggTimer);
    suggTimer = setTimeout(async () => {
      let got = [];
      try { got = suggPool.length ? (await post(`/api/projects/${pid}/suggest`, { skus: suggPool, limit: 3 })).items : []; }
      catch { got = []; } // 옛 API 서버면 줄을 숨긴다
      if (suggKey !== key) return;
      suggItems = got; suggReady = true;
      const next = new Set(got.map((x) => x.sku)), changed = next.size !== recSkus.size || [...next].some((x) => !recSkus.has(x));
      recSkus = next;
      renderSugg();
      if (changed) renderLib();
    }, SUGG_WAIT_MS);
  };
  // ---- 필터 상태: 적용된 조건은 목록 위 칩으로 보여 주고, ×로 하나씩 뺀다 ----
  const qEl = document.getElementById("q"), fWEl = document.getElementById("fW"), fHEl = document.getElementById("fH");
  const filterBox = document.getElementById("filterBox");
  const filterState = () => ({ cat, sel, budget, fW: fWEl.value, fH: fHEl.value, q: qEl.value.trim() });
  const setFilterState = (st) => {
    const catChanged = st.cat !== cat;
    ({ grp, cat } = scopeAfter({ grp, cat }, { cat: st.cat }, CATEGORY_GROUP));
    sel = st.sel; budget = st.budget; fWEl.value = st.fW; fHEl.value = st.fH; qEl.value = st.q;
    saveUiState(pid, { grp, cat, sel });
    if (catChanged) renderCats();
    renderLib();
  };
  const renderApplied = () => {
    const chips = appliedFilters(filterState(), { cat: CATEGORY }), box = document.getElementById("applied");
    box.hidden = !chips.length;
    box.innerHTML = chips.map((c) => `<button class="fchip" data-clear="${esc(c.key)}" aria-label="${esc(c.label)} 조건 빼기"><span>${esc(c.label)}</span><i aria-hidden="true">×</i></button>`).join("");
    box.querySelectorAll("[data-clear]").forEach((b) => (b.onclick = () => setFilterState(clearFilter(filterState(), b.dataset.clear))));
    const n = chips.length, fn = document.getElementById("filterN"), dn = detailCount(filterState()), fo = document.getElementById("filterOn");
    fn.hidden = !n; fn.textContent = n;
    fo.hidden = !dn; fo.textContent = `${dn}개 적용`;
    document.getElementById("applyFilter").textContent = n ? `적용하기 (${n})` : "적용하기";
    document.getElementById("resetFilter").disabled = !n;
  };
  document.getElementById("resetFilter").onclick = () => setFilterState({ cat: "", sel: {}, budget: null, fW: "", fH: "", q: "" });
  // 적용하기: 필터 칸을 접고 고른 조건의 제품 목록을 바로 보여 준다 (조건은 고르는 대로 이미 반영돼 있다)
  const openFilter = (on) => { filterBox.open = on; saveUiState(pid, { filterOpen: on }); };
  document.getElementById("applyFilter").onclick = () => {
    openFilter(false);
    libAside.scrollTo({ top: 0, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  };
  filterBox.addEventListener("toggle", () => { saveUiState(pid, { filterOpen: filterBox.open }); if (filterBox.open) syncCatsMore(); });
  if (saved.filterOpen === true) filterBox.open = true; // 처음에는 접어 둔다: 제품이 먼저 보이게
  // ---- 가격 범위: 지금 보이는 종류(예: 냉장고)의 실제 가격 범위 안에서 손잡이 두 개나 금액 입력으로 예산을 맞춘다 ----
  let budget = null, budgetScope = "", scale = null; // budget: {lo, hi} (원), 범위 전체면 null. scale: 눈금 {lo, hi, step, open}
  const pLo = document.getElementById("pLo"), pHi = document.getElementById("pHi"), pLoIn = document.getElementById("pLoIn"), pHiIn = document.getElementById("pHiIn");
  const rail = document.getElementById("budgetRail");
  const man = (v) => Math.round(v / 1e4).toLocaleString("ko-KR");
  const pricesOf = (f) => f.variants.filter((v) => typeof v.price_krw === "number" && (f.demo_only || sellable(v))).map((v) => v.price_krw);
  const paintBudget = () => {
    const lo = +pLo.value, hi = +pHi.value, span = scale.hi - scale.lo || 1;
    rail.style.setProperty("--a", (lo - scale.lo) / span);
    rail.style.setProperty("--b", (hi - scale.lo) / span);
    if (document.activeElement !== pLoIn) pLoIn.value = man(lo);
    if (document.activeElement !== pHiIn) pHiIn.value = man(hi);
    document.getElementById("pHiUnit").textContent = scale.open && hi >= scale.hi ? "만원 이상" : "만원";
    pLo.setAttribute("aria-valuetext", wonText(lo)); pHi.setAttribute("aria-valuetext", wonText(hi));
  };
  const setupBudget = (list) => {
    const ps = list.flatMap(pricesOf), box = document.getElementById("budget");
    box.hidden = ps.length < 2;
    if (box.hidden) { budget = null; return; }
    scale = priceScale(ps);
    const key = `${cat}|${grp}`;
    if (key !== budgetScope) { budgetScope = key; budget = null; } // 종류가 바뀌면 그 종류의 전체 범위로
    for (const r of [pLo, pHi]) Object.assign(r, { min: scale.lo, max: scale.hi, step: scale.step });
    // 끝에 닿아 있던 손잡이는 범위가 바뀌어도 끝에 둔다 (그쪽은 제한이 없다는 뜻이니까)
    pLo.value = budget && !budget.atMin ? Math.min(scale.hi, Math.max(scale.lo, budget.lo)) : scale.lo;
    pHi.value = budget && !budget.atMax ? Math.max(scale.lo, Math.min(scale.hi, budget.hi)) : scale.hi;
    paintBudget();
  };
  const inBudget = (f) => !budget || pricesOf(f).some((v) => (budget.atMin || v >= budget.lo) && (budget.atMax || v <= budget.hi));
  let budgetTimer = 0;
  const commitBudget = (lo, hi) => {
    pLo.value = lo; pHi.value = hi;
    budget = lo <= scale.lo && hi >= scale.hi ? null : { lo, hi, atMin: lo <= scale.lo, atMax: hi >= scale.hi };
    paintBudget();
    clearTimeout(budgetTimer); budgetTimer = setTimeout(renderLib, 120); // 끄는 동안은 숫자만, 손을 멈추면 목록
  };
  const onBudget = (e) => {
    let lo = +pLo.value, hi = +pHi.value;
    if (lo > hi) { if (e.target === pLo) lo = hi; else hi = lo; }
    commitBudget(lo, hi);
  };
  pLo.oninput = onBudget; pHi.oninput = onBudget;
  // 금액을 직접 넣기 (만 원). 범위를 벗어나면 가장 가까운 값으로 맞춘다
  const onBudgetType = (e) => {
    if (!scale) return;
    const v = parseManwon(e.target.value, scale);
    let lo = +pLo.value, hi = +pHi.value;
    if (v != null) { if (e.target === pLoIn) lo = Math.min(v, hi); else hi = Math.max(v, lo); }
    e.target.blur();
    commitBudget(lo, hi);
  };
  for (const el of [pLoIn, pHiIn]) {
    el.onchange = onBudgetType;
    el.onfocus = () => el.select();
  }
  const renderLib = () => {
    const q = qEl.value.trim();
    const fW = fWEl.value, fH = fHEl.value;
    const scope = shop.filter((f) => inScope(f.category));
    const all = scope.flatMap((f) => f.variants.map((v) => ({ ...v, fam: f.family_id }))); // 칩의 숫자를 모델 수로 세려고 모델을 달아 둔다
    const found = (f) => matchesQuery(q, { words: [CATEGORY[f.category], f.name, ...f.variants.flatMap((v) => [v.sku, v.color, v.options?.kind, v.options?.door_type])],
      liters: f.variants.map((v) => v.options?.capacity_l).filter(Boolean) });
    // 종류를 아직 안 골랐으면 설치 방식(빌트인/일반)만, 골랐으면 그 종류의 옵션을 차례로
    const narrowed = optionSteps(all, sel, cat ? null : ["install"]);
    sel = narrowed.sel;
    renderInstall(optionSteps(all, { ...sel, install: undefined }, cat ? null : ["install"]).remaining);
    renderSteps(narrowed.steps);
    const left = new Set(narrowed.remaining.map((v) => v.sku));
    scope.forEach((f) => { // 고른 옵션에 맞는 SKU를 그 모델의 대표로
      if (!left.has(pick[f.family_id] || f.variants[0].sku)) { const v = f.variants.find((x) => left.has(x.sku)); if (v) pick[f.family_id] = v.sku; }
    });
    const pre = scope.filter((f) => f.variants.some((v) => left.has(v.sku)) && found(f)
      && inRange(f.product_dims_mm?.w, fW) && inRange(f.product_dims_mm?.h, fH));
    setupBudget(pre);
    const items = pre.filter(inBudget);
    if (budget) items.forEach((f) => { // 카드에 보이는 대표 모델도 고른 가격 범위 안의 것으로
      const ok = (v) => typeof v?.price_krw === "number" && (budget.atMin || v.price_krw >= budget.lo) && (budget.atMax || v.price_krw <= budget.hi);
      const cur = f.variants.find((v) => v.sku === pick[f.family_id]) || f.variants[0];
      if (!ok(cur)) { const v = f.variants.find((x) => left.has(x.sku) && ok(x)); if (v) pick[f.family_id] = v.sku; }
    });
    suggPool = items.filter((f) => !f.demo_only && f.product_dims_mm?.w && f.product_dims_mm?.h && f.product_dims_mm?.d)
      .slice(0, SUGG_POOL).map((f) => pick[f.family_id] || f.variants[0].sku);
    scheduleSuggest();
    const sortBy = document.getElementById("sortBy").value;
    const priceOf = (f) => (f.variants.find((v) => v.sku === pick[f.family_id]) || f.variants[0]).price_krw ?? Infinity;
    const sizeOf = (f) => { const d = f.product_dims_mm || {}; return d.w && d.d ? d.w * d.d : Infinity; };
    items.sort((a, b) => a.demo_only - b.demo_only || (sortBy === "price" ? priceOf(a) - priceOf(b) : sortBy === "size" ? sizeOf(a) - sizeOf(b) : 0)
      || isRec(b) - isRec(a)); // 기본: 이 집에 들어가는 제품을 위로
    renderApplied();
    document.getElementById("libCount").innerHTML = `<b>${items.length.toLocaleString("ko-KR")}</b>개 모델`;
    document.getElementById("lib").innerHTML = items.map((f) => {
      const d = f.product_dims_mm || {}, sized = d.w && d.h && d.d;
      const sku = pick[f.family_id] || f.variants[0].sku, v = f.variants.find((x) => x.sku === sku);
      const dots = colorDots(f), many = dots.length > 1;
      return `<li class="prod ${f.variants.some((x) => x.sku === armed) ? "armed" : ""} ${sized ? "" : "nosize"}" draggable="${sized ? "true" : "false"}" data-sku="${esc(sku)}">
        <i class="dot tile thumb" style="--tint:${esc(v.hex || "#fff")}${v.thumb ? "" : `;background:${esc(v.hex || "#fff")}`}">${v.thumb ? `<img src="${esc(v.thumb)}" alt="${esc(f.name)} ${esc(finishLabel(v))}" loading="lazy" decoding="async" draggable="false">` : ""}<span>${esc(CATEGORY[f.category] || f.category)}</span></i>
        <div class="body"><div class="name">${esc(f.name)}</div>
          ${f.demo_only ? "" : `<div class="model">${esc(sku)}</div>`}
          ${sized ? "" : `<div class="cat">치수 정보 없음</div>`}
          ${typeof v.price_krw === "number" ? `<div class="price">${priceTagHtml(v.price_krw, v.benefit)}</div>` : ""}
          ${f.demo_only ? `<span class="badge demo">가상 데이터 · 실제 제품 아님</span>` : ""}</div>
        <div class="card-foot">
          ${v.color ? `<div class="color-row"><span class="vk">색상</span>${many ? `<span class="variants" role="radiogroup" aria-label="색상 고르기">${dots.slice(0, MAX_DOTS).map((x) => { const on = x.color === v.color && x.hex === v.hex; return `<button class="vsw ${on ? "on" : ""}" data-fam="${esc(f.family_id)}" data-pick="${esc(on ? sku : x.sku)}" title="${esc(finishLabel(x))}" aria-label="${esc(finishLabel(x))}" role="radio" aria-checked="${on}"><i style="background:${esc(x.hex || "#fff")}"></i></button>`; }).join("")}${dots.length > MAX_DOTS ? `<span class="more-dots" title="상세에서 색상 ${dots.length}가지를 모두 볼 수 있어요">+${dots.length - MAX_DOTS}</span>` : ""}</span>` : `<span class="one-color">${esc(v.color)}</span>`}</div>` : `<span></span>`}
          ${sized && !f.demo_only ? `<button class="small place-btn" data-place="${esc(sku)}" aria-label="${esc(f.name)} 공간에 배치하기" title="공간에 배치하기">배치하기</button>` : ""}</div></li>`;
    }).join("") || `<li class="muted">해당 제품이 없습니다.</li>`;
    document.querySelectorAll("#lib [data-pick]").forEach((b) => {
      b.onclick = (e) => {
        e.stopPropagation();
        const was = pick[b.dataset.fam];
        pick[b.dataset.fam] = b.dataset.pick;
        if (armed && familyOf(armed)?.family_id === b.dataset.fam && armed !== b.dataset.pick) armed = b.dataset.pick; // 든 채로 색만 바꾸기
        if (was !== b.dataset.pick) renderLib();
        setHint();
      };
    });
    document.querySelectorAll("#lib [data-place]").forEach((b) => (b.onclick = (e) => { e.stopPropagation(); openLib(false); autoPlace(b.dataset.place); }));
    document.querySelectorAll("#lib [data-sku]").forEach((li) => {
      li.onclick = () => {
        if (armed && armed === li.dataset.sku) { armed = null; ghost(null); setHint(); renderLib(); return; }
        openDetail(li.dataset.sku);
      };
      li.ondragstart = (e) => e.dataTransfer.setData("text/sku", li.dataset.sku);
    });
  };
  // ---- 제품 상세 창: 사진·모델명·크기·색상 ----
  // 카탈로그 spec_notes(근거)·필요 공간 같은 숫자는 판정에만 쓰고 화면에는 내지 않는다
  const pdModal = document.getElementById("pdModal");
  // 지예: 색 칩에 모델 번호가 붙어 20개 넘게 늘어지면 보기 싫다 → 칩은 색마다 하나, 같은 색 안의 모델은 작은 목록에서 고른다
  const pdOptions = (f, sku) => {
    const opts = f.variants.filter((x) => f.demo_only || sellable(x) || x.sku === sku);
    const cur = opts.find((x) => x.sku === sku) || f.variants.find((x) => x.sku === sku) || {};
    const groups = [];
    opts.forEach((x) => { const k = finishLabel(x); const g = groups.find((y) => y.k === k); if (g) g.items.push(x); else groups.push({ k, items: [x] }); });
    const mine = groups.find((g) => g.k === finishLabel(cur)) || { items: [cur] };
    const chips = groups.length > 1 || groups[0]?.k
      ? `<div class="pd-variants" role="radiogroup" aria-label="색상 옵션">${groups.filter((g) => g.k).map((g) => { const on = g === mine, to = on ? sku : g.items[0].sku, x = g.items[0];
        return `<button class="swatch ${on ? "on" : ""}" data-pd-variant="${esc(to)}" title="${esc(g.k)}" aria-label="${esc(g.k)}" role="radio" aria-checked="${on}"><i style="background:${esc(x.hex || "#fff")}"></i>${esc(g.k)}</button>`; }).join("")}</div>`
      : "";
    const models = mine.items.length > 1
      ? `<label class="pd-model"><span>모델</span><select id="pdModel" aria-label="모델 고르기">${mine.items.map((x) => `<option value="${esc(x.sku)}" ${x.sku === sku ? "selected" : ""}>${x.note ? esc(x.note) + " · " : ""}${esc(x.sku)}</option>`).join("")}</select></label>`
      : "";
    return chips + models;
  };
  const closeDetail = () => { pdModal.hidden = true; pdModal.innerHTML = ""; };
  // 지예: 들어가는지는 넣고 나서 3D에서 판단한다 (초록/빨강). 상세 창에는 판정 줄을 두지 않는다
  const openDetail = (sku, pl = null) => { // pl: 3D 메뉴 '상세'로 연 배치 → 그 배치의 검사 치수도 보여 준다 (⑥)
    const p = prodOf(sku), f = familyOf(sku);
    if (!p || !f) return;
    pick[f.family_id] = sku;
    const v = f.variants.find((x) => x.sku === sku) || {};
    const d = p.product_dims_mm || {}, sized = d.w && d.h && d.d;
    // 지예: 상세 창이 조잡하다 → 크기·색만 짧게 (설치 방식·옵션·모델명 표는 뺀다, 모델명은 제목 아래에)
    const o = p.options || {};
    const cap = o.capacity_l ? `${mm(o.capacity_l)} L` : o.capacity || [o.wash_kg && `세탁 ${o.wash_kg} kg`, o.dry_kg && `건조 ${o.dry_kg} kg`].filter(Boolean).join(" · ");
    const price = typeof v.price_krw === "number" ? v.price_krw : p.price_krw;
    // 살지 말지 정하려면 가격과 용량은 있어야 한다. 그 밖의 표는 넣지 않는다
    const rows = [
      ["용량", cap ? esc(String(cap)) : ""],
      ["크기", sized ? `${mm(d.w)} × ${mm(d.h)} × ${mm(d.d)} mm <span class="muted">(폭 × 높이 × 깊이)</span>` : ""],
      ["색상", esc(v.color || "")],
      ["재질", esc(materialLabel(p))],
      ["에너지 효율", energyBadge(p.energy_grade, p.energy_parts)],
    ].filter(([, val]) => val);
    pdModal.innerHTML = `
      <div class="pd-top">
        <div class="pd-photo${v.thumb ? " has-photo" : ""}" style="background-color:${esc(v.hex || "#fff")}${v.thumb ? `;background-image:url('${esc(v.thumb)}')` : ""}" role="img" aria-label="${esc(f.name)} ${esc(finishLabel(v))}"><span>${esc(CATEGORY[p.category] || p.category)}</span></div>
        <div class="pd-title">
          <h2>${esc(f.name)}</h2>
          <p class="muted">${esc(CATEGORY[p.category] || p.category)} · ${esc(sku)}</p>
          ${typeof price === "number" ? `<p class="pd-price">${priceTagHtml(price, v.benefit ?? p.benefit)}</p>${needsCheck(v.benefit ?? p.benefit) ? `<p class="hint-sm">${esc((v.benefit ?? p.benefit).reason)}</p>` : ""}` : ""}
          ${f.demo_only ? `<span class="badge demo">가상 데이터 · 실제 제품 아님</span>` : ""}
          ${pdOptions(f, sku)}
        </div>
        <button class="ghost small pd-close" id="pdClose" aria-label="상세 창 닫기">닫기</button>
      </div>
      <table class="pd-spec"><tbody>${rows.map(([k, val]) => `<tr><th>${k}</th><td>${val}</td></tr>`).join("")}</tbody></table>
      ${pl?.sku === sku ? dimsHtml(dimsBasis(pl, p, viewer.drawnBox?.(pl.placement_id))) : ""}
      <div class="pd-actions">
        <button class="primary" id="pdPlace" ${sized ? "" : "disabled"}>${sized ? "넣어 보기" : "치수가 없어 놓을 수 없어요"}</button>
        ${sized && cabHostKind(p) && cabPresets ? `<button class="ghost" id="pdCab" title="${ruleSkus.has(sku) ? "LG 공식 설치 기준으로 판정해요" : "공식 설치 기준이 없어 외형만 견줘요"}">맞춤장 만들기</button>` : ""}
        ${p.source_url ? `<a class="btn ghost" href="${esc(p.source_url)}" target="_blank" rel="noopener">LGE.COM에서 보기</a>` : ""}
      </div>`;
    pdModal.hidden = false;
    pdModal.querySelectorAll("[data-pd-variant]").forEach((b) => (b.onclick = () => { openDetail(b.dataset.pdVariant); renderLib(); }));
    const pdModel = document.getElementById("pdModel");
    if (pdModel) pdModel.onchange = () => { openDetail(pdModel.value); renderLib(); };
    document.getElementById("pdClose").onclick = closeDetail;
    const place = document.getElementById("pdPlace");
    if (sized) place.onclick = () => {
      closeDetail();
      if (walking) setWalking(false);
      openLib(false); // 앱에서는 서랍을 내려 3D 바닥이 보이게
      autoPlace(sku); // 목록의 배치하기와 똑같이: 알맞은 자리에 바로 놓고, 옮기는 건 그다음에
    };
    const pdCab = document.getElementById("pdCab");
    if (pdCab) pdCab.onclick = () => {
      closeDetail();
      if (walking) setWalking(false);
      openLib(false);
      cabForProduct(p);
    };
    place.focus({ preventScroll: true });
    pdModal.scrollTop = 0;
  };
  pdModal.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.stopPropagation(); closeDetail(); } });
  document.getElementById("q").oninput = renderLib;
  renderCats(); renderLib();

  // ---- 미리 보기(저장 없이 판정) ----
  const ghost = (res) => {
    const g = document.getElementById("ghost");
    if (!g) return;
    g.innerHTML = res ? placedSvg({ center_xz: res.pose.center_xz, yaw_rad: res.pose.yaw_rad, size_m: res.size_m, verdict: res.verdict }, pv.sw, false, true) : "";
    viewer.setGhost(res && { ...res, sku: armed, hex: prodOf(armed)?.cmf_options[0]?.hex_approx });
  };
  // ---- 손에 든 물건이 마우스를 따라온다 (심즈 건축 모드처럼) ----
  // 자리는 서버를 기다리지 않고 바로 옮기고, 들어가는지 색만 서버 판정이 오면 바꾼다. 누르면 그 자리에 놓인다
  let armedYaw = Math.PI / 2, armedVerdict = "unknown", lastHover = null, armedTurned = false;
  const armedSize = (sku) => {
    const d = isDecor(sku) ? decorOf(sku)?.size_mm : prodOf(sku)?.product_dims_mm;
    return d?.w && d?.h && d?.d ? [d.w / 1000, d.h / 1000, d.d / 1000] : null;
  };
  const showFollow = (center_xz, yaw_rad, size_m, verdict, sku, base_m = 0, carve = null) => {
    const res = { pose: { center_xz, yaw_rad }, size_m, verdict, base_m };
    const g = document.getElementById("ghost");
    if (g && pv) g.innerHTML = placedSvg({ center_xz, yaw_rad, size_m, verdict }, pv.sw, false, true);
    viewer.setGhost({ ...res, sku, hex: prodOf(sku)?.cmf_options[0]?.hex_approx, surface: tabletop(sku) ? "product" : null, carve });
  };
  // 벽을 그리는 동안 Shift를 누르고 있으면 기존 벽과 나란하거나 직각으로, 가까운 벽에 딱 붙게 맞춘다
  let shiftDown = false;
  const standingWalls = () => { const gone = new Set(project.scene_state.hidden_walls || []); return room.walls.filter((w) => !gone.has(w.wall_id)); };
  const wallAt = (p) => (!shiftDown || !wallDraw ? p : wallDraw.start ? straighten(wallDraw.start, p, standingWalls()) : snapStart(p, standingWalls()));
  const onShift = (e) => { if (e.key !== "Shift" || shiftDown === (e.type === "keydown")) return; shiftDown = e.type === "keydown"; if (wallDraw && lastHover) follow(lastHover); };
  document.addEventListener("keydown", onShift); document.addEventListener("keyup", onShift);
  cleanup.push(() => { document.removeEventListener("keydown", onShift); document.removeEventListener("keyup", onShift); });
  const follow = (p) => {
    lastHover = p;
    if (armedRouter && !armed) { viewer.routerFollow(p); if (simOn("wifi")) guard(runWifi)(true, { xz: p, surfaceY: viewer.routerInfo?.().y }); return; }
    if (armedStart && !armed) { viewer.personFollow(p); return; }
    if (mode !== "move" || wallPicking) return;
    if (wallDraw) { // 가벽: 시작점 전에는 기둥 하나, 시작점을 찍은 뒤에는 시작점부터 마우스까지 벽
      const a = wallDraw.start;
      p = wallAt(p);
      if (!a) { showFollow(p, Math.PI / 2, [WALL_T, WALL_H, WALL_T], "fit", "decor:wall"); return; }
      const len = Math.hypot(p[0] - a[0], p[1] - a[1]), ang = Math.atan2(p[1] - a[1], p[0] - a[0]);
      showFollow([(a[0] + p[0]) / 2, (a[1] + p[1]) / 2], ang + Math.PI / 2, [Math.max(len, WALL_T), WALL_H, WALL_T], len < WALL_MIN ? "no_fit" : "fit", "decor:wall");
      return;
    }
    if (!armed) return;
    const size = armedSize(armed);
    if (hangs(armed)) { // 벽걸이: 가리키는 벽에 걸린 모습으로 따라온다 (평면도에서는 가장 가까운 벽)
      const cur = () => (lastHang && lastHang.xz === lastHover ? lastHang : hangPose(armed, size, null, null, lastHover, lastHang?.base));
      const h = cur();
      if (!h) return;
      showFollow(h.xz, h.yaw, size, armedVerdict, armed, h.base);
      preview({ sku: armed, center_xz: h.xz, yaw_rad: h.yaw, snap: false, base_m: h.base }, (r) => {
        if (!armed || !hovering) return;
        armedVerdict = r.verdict;
        const b = lastHover && cur();
        if (b) showFollow(b.xz, b.yaw, size, armedVerdict, armed, b.base);
        showGaps(null);
      });
      return;
    }
    const at = () => { // 벽·가전 옆에 가까우면 붙은 자리, 아니면 마우스 그대로
      const sn = lastHover && snapAt(armed, size, lastHover, armedYaw, null, armedTurned);
      return sn ? { xz: sn.xz, yaw: sn.yaw, snap: false, carve: sn.carve } : { xz: lastHover, yaw: armedYaw };
    };
    const a = at();
    if (size) showFollow(a.xz, a.yaw, size, armedVerdict, armed, 0, a.carve);
    preview({ sku: armed, center_xz: a.xz, yaw_rad: a.yaw, snap: false, ...(a.snap === false ? slotArg(armed, size, a.xz, a.yaw) : {}) }, (r) => { // 판정 색과 남는 틈
      if (!armed || !hovering) return;
      armedVerdict = r.verdict;
      const b = lastHover && at();
      if (b) showFollow(b.xz, b.yaw, size || r.size_m, armedVerdict, armed, 0, b.carve);
      if (a.snap === false) showGaps(r); else showGaps(null);
    });
  };
  const arm = (sku) => {
    if (wallPicking) setWallPick(false);
    if (wallDraw) setWallDraw(false);
    armed = sku; armedYaw = Math.PI / 2; armedVerdict = "unknown"; armedTurned = false; mode = "move";
    selPl = null; selObj = null;
    syncMode(); setHint(); renderLib(); renderDecorLib(); renderInspector();
    if (lastHover && hovering) follow(lastHover);
  };
  let busy = false, queued = null, lastPreview = null;
  const preview = async (args, onRes) => {
    if (busy) { queued = [args, onRes]; return; }
    busy = true;
    try {
      lastPreview = await post(`/api/projects/${pid}/pose-check`, args);
      if (onRes) onRes(lastPreview);
      else if (lastPreview.size_m && ((armed && hovering) || drag)) ghost(lastPreview);
    } catch { /* 미리 보기 실패는 무시 */ }
    busy = false;
    if (queued) { const [a, cb] = queued; queued = null; preview(a, cb); }
  };

  // ---- 되돌리기: 놓기·옮기기·돌리기·빼기·가구 치우기를 한 단계씩 되돌린다 ----
  const UNDO_MAX = 50; // 되돌리기·다시 하기는 50번까지 (벽면 맞춤가구 편집기도 같은 수)
  const undoStack = [], undoIds = {}; // 뺐다가 되돌린 제품은 번호가 새로 붙으므로 옛 번호 → 새 번호
  const undoBtn = document.getElementById("undo");
  const liveId = (id) => { while (undoIds[id]) id = undoIds[id]; return id; };
  const remember = (step) => { undoStack.push(step); if (undoStack.length > UNDO_MAX) undoStack.shift(); redoStack.length = 0; syncUndo(); };
  // 되돌리기는 그 자리로 그대로 (길 검사 없이: 원래 있던 자리다)
  const poseStep = (x) => ({ kind: "pose", id: x.placement_id, body: { center_xz: [...x.center_xz], yaw_rad: x.yaw_rad, ...(isDecor(x.sku) ? sizeArgs(x) : { sku: x.sku }), ...(x.hung ? { base_m: x.base_m || 0 } : {}), snap: false, slot: false, check: "off" } });
  const rememberPlacement = (plid) => {
    const x = project.scene_state.placements.find((q) => q.placement_id === plid);
    if (x && !x.zone_id) remember(poseStep(x));
  };
  // 빌트인을 장 칸에 끼우면서 서버가 장을 줄이거나 갈랐으면, 되돌릴 때 그 장들도 같이 되돌린다 (한 단계로 묶는다)
  const withSlot = (step, r) => {
    const ch = r?.slot_changes;
    if (!ch) return step;
    const yawOf = (id) => project.scene_state.placements.find((q) => q.placement_id === id)?.yaw_rad;
    return { kind: "multi", steps: [step,
      ...ch.added.map((id) => ({ kind: "remove", id })),
      ...(ch.hidden || []).map((id) => ({ kind: "objShow", id })), // 칸을 내주느라 치운 스캔 장
      ...ch.resized.map((c) => ({ kind: "pose", id: c.id, body: { center_xz: c.center_xz, yaw_rad: yawOf(c.id), size_m: c.size_m, snap: false, slot: false } })),
      ...ch.removed.map((c, i) => ({ kind: "add", id: `gone-${Date.now()}-${i}`, body: { sku: c.sku, center_xz: c.center_xz, yaw_rad: c.yaw_rad, size_m: c.size_m, snap: false, slot: false, ...(c.color ? { color: c.color } : {}) }, hex: c.hex, top_hex: c.top_hex })),
    ] };
  };
  const cabAddStep = (x) => {
    const c = x.cab, app = project.scene_state.placements.find((q) => q.in_cab === x.placement_id);
    return { kind: "cabAdd", id: x.placement_id, body: { kind: c.kind, mode: c.mode, center_xz: [...x.center_xz], yaw_rad: x.yaw_rad, outer_mm: c.outer_mm,
      ...(c.mode === "existing" && c.measured_mm ? { measured_mm: c.measured_mm } : {}), parts: c.parts, finish: c.finish, ...(c.glass ? { glass: c.glass } : {}), ...(app ? { sku: app.sku } : {}) } };
  };
  const rememberRemoval = (plid) => {
    const x = project.scene_state.placements.find((q) => q.placement_id === plid);
    if (x?.cab) { remember(cabAddStep(x)); return; }
    if (x && !x.zone_id) remember({ kind: "add", id: plid, body: { sku: x.sku, center_xz: [...x.center_xz], yaw_rad: x.yaw_rad, snap: false, slot: false, ...sizeArgs(x), ...(x.hung ? { base_m: x.base_m || 0 } : {}), ...(x.color ? { color: x.color } : {}) } });
  };
  // 단계 하나를 되돌리고, 그 반대 단계를 돌려준다 (되돌리기 ↔ 다시 실행)
  const applyStep = async (step) => {
    if (step.kind === "multi") { // 묶인 단계는 차례로 되돌리고, 다시 할 때는 거꾸로
      const back = [];
      for (const one of step.steps) { const b = await applyStep(one); if (b) back.unshift(b); }
      return { kind: "multi", steps: back };
    }
    const id = liveId(step.id);
    if (step.kind === "groupMake") { // 묶기 (되돌리면 풀기)
      const r = await post(`/api/projects/${pid}/groups`, { ids: step.ids.map(liveId) });
      if (step.gid) undoIds[step.gid] = r.group.group_id;
      return { kind: "groupDrop", id: r.group.group_id, gid: r.group.group_id };
    }
    if (step.kind === "groupDrop") {
      const g = (project.scene_state.groups || []).find((q) => q.group_id === id);
      if (!g) return null;
      await api(`/api/projects/${pid}/groups/${id}`, { method: "DELETE" });
      return { kind: "groupMake", ids: [...g.ids], gid: step.id };
    }
    if (step.kind === "cabAdd") {
      const r = await post(`/api/projects/${pid}/cabinets`, step.body);
      undoIds[step.id] = r.placement.placement_id; selPl = r.placement.placement_id; selObj = null;
      return { kind: "remove", id: r.placement.placement_id };
    }
    if (step.kind === "remove") {
      const x = project.scene_state.placements.find((q) => q.placement_id === id);
      const back = x?.cab ? cabAddStep(x) : null;
      await api(`/api/projects/${pid}/placements/${id}`, { method: "DELETE" });
      if (selPl === id) selPl = null;
      if (back) return back;
      return x && { kind: "add", id, body: { sku: x.sku, center_xz: [...x.center_xz], yaw_rad: x.yaw_rad, snap: false, slot: false, ...sizeArgs(x), ...(x.hung ? { base_m: x.base_m || 0 } : {}), ...(x.color ? { color: x.color } : {}) }, ...(isDecor(x.sku) && x.hex ? { hex: x.hex } : {}), ...(isDecor(x.sku) && x.part_colors ? { parts: { ...x.part_colors } } : {}), ...(x.top_hex ? { top_hex: x.top_hex } : {}) };
    }
    if (step.kind === "pose") {
      const x = project.scene_state.placements.find((q) => q.placement_id === id);
      await api(`/api/projects/${pid}/placements/${id}`, { method: "PATCH", body: JSON.stringify(step.body) });
      return x && poseStep(x);
    }
    if (step.kind === "add") {
      const r = await post(`/api/projects/${pid}/placements`, step.body);
      if (step.hex || step.top_hex) await api(`/api/projects/${pid}/placements/${r.placement.placement_id}`, { method: "PATCH", body: JSON.stringify({ ...(step.hex ? { hex: step.hex } : {}), ...(step.top_hex ? { top_hex: step.top_hex } : {}) }) }); // 칠해 둔 장 색·상판 색
      for (const [part, hex] of Object.entries(step.parts || {})) await api(`/api/projects/${pid}/placements/${r.placement.placement_id}`, { method: "PATCH", body: JSON.stringify({ hex, part }) });
      undoIds[step.id] = r.placement.placement_id; selPl = r.placement.placement_id; selObj = null;
      return { kind: "remove", id: r.placement.placement_id };
    }
    if (step.kind === "objPose") {
      const o = objOf(id), had = (project.scene_state.object_poses || {})[id];
      if (step.pose) await put(`/api/projects/${pid}/objects/${id}/pose`, step.pose);
      else await api(`/api/projects/${pid}/objects/${id}/pose`, { method: "DELETE" });
      return { kind: "objPose", id, pose: had && o ? { center_xz: [o.position[0], o.position[2]], yaw_rad: o.yaw_rad } : null };
    }
    if (step.kind === "opSize") {
      const op = room.openings.find((q) => q.opening_id === step.id);
      await put(`/api/projects/${pid}/openings/${step.id}/size`, step.body);
      return op && { kind: "opSize", id: step.id, body: { width_m: op.width_m, height_m: op.height_m } };
    }
    if (step.kind === "furnClear") { // 모두 치우기 되돌리기: 치운 그대로(번호·색·그룹) 다시 놓는다
      const ok = await post(`/api/projects/${pid}/furniture/restore`, { token: step.token }).then(() => true, () => false);
      return ok ? { kind: "furnReclear" } : null;
    }
    if (step.kind === "furnReclear") {
      const r = await post(`/api/projects/${pid}/furniture/clear`, {}).catch(() => null);
      return r ? { kind: "furnClear", token: r.cleared.token } : null;
    }
    if (step.kind === "winHide" || step.kind === "winShow") {
      const on = step.kind === "winHide";
      await put(`/api/projects/${pid}/openings/${step.id}/hidden`, { hidden: on });
      return { kind: on ? "winShow" : "winHide", id: step.id };
    }
    if (step.kind === "wallHide" || step.kind === "wallShow") {
      const on = step.kind === "wallHide";
      await put(`/api/projects/${pid}/walls/${step.id}/hidden`, { hidden: on });
      return { kind: on ? "wallShow" : "wallHide", id: step.id };
    }
    const hide = step.kind === "objHide";
    await put(`/api/projects/${pid}/objects/${id}/hidden`, { hidden: hide });
    return { kind: hide ? "objShow" : "objHide", id };
  };
  const redoStack = [];
  const redoBtn = document.getElementById("redo");
  const syncUndo = () => {
    const h = runEd?.hist?.(); // 벽면 맞춤가구 편집 중에는 편집기 안의 되돌리기를 쓴다
    undoBtn.disabled = h ? !h.undo : !undoStack.length; redoBtn.disabled = h ? !h.redo : !redoStack.length;
  };
  const travel = (from, to, msg) => guard(async () => {
    if (runEd) { if (from === undoStack) runEd.undo(); else runEd.redo(); return; }
    const step = from.pop();
    syncUndo();
    if (!step) return;
    viewer.cancelHold();
    const back = await applyStep(step);
    if (back) { to.push(back); if (to.length > UNDO_MAX) to.shift(); }
    syncUndo();
    toast(msg);
    setHint();
    await refresh(true);
  });
  const undo = travel(undoStack, redoStack, "되돌렸어요");
  const redo = travel(redoStack, undoStack, "다시 했어요");
  undoBtn.onclick = undo;
  redoBtn.onclick = redo;

  // 문 앞을 막는 자리에는 놓지 않는다 (지예: 문을 못 여는 곳에는 가전·가구를 못 놓게, 한 줄로 알려 주기)
  const DOOR_SHUT = "여기 두면 문을 열 수 없어요";
  const shutsDoor = (pl) => (pl?.reasons || []).some((r) => r.code === "door_blocked" && r.verdict === "no_fit");
  // 맞춤장 놓기: 장을 놓고, 제품 상세에서 고른 가전이 있으면 그 안에 넣는다 (새 장은 공식 권장 안쪽 치수로)
  const placeCab = async (sku, at) => {
    const body = { kind: cabKindOf(sku), ...(at ? { center_xz: at.xz, yaw_rad: at.yaw } : {}), ...(cabSku ? { sku: cabSku } : {}) };
    editSeq++; // 그사이 읽던 옛 상태가 새 장을 지우고 선택을 풀지 않게
    const r = await post(`/api/projects/${pid}/cabinets`, body);
    editSeq++;
    remember({ kind: "remove", id: r.placement.placement_id });
    selPl = r.placement.placement_id; selObj = null; armed = null; cabSku = null; lastHang = null; ghost(null); setTab("sel");
    const chk = r.placement.cab_check;
    toast(chk ? `${nameOf(sku)}: LG 공식 기준 ${{ fit: "적합", conditional: "조건부", no_fit: "불가", unknown: "판정 불가" }[chk.verdict]}` : `${nameOf(sku)}${eul(nameOf(sku))} 놓았어요`);
    setHint(); renderLib(); renderDecorLib();
    await refresh(true);
    return r;
  };
  const placeAt = guard(async (sku, p) => {
    const yaw0 = armed === sku ? armedYaw : Math.PI / 2;
    if (cabKindOf(sku)) {
      showGaps(null);
      if (hangs(sku)) {
        const h = lastHang && lastHang.xz === p ? lastHang : hangPose(sku, armedSize(sku), null, null, p, null);
        await placeCab(sku, h ? { xz: h.xz, yaw: h.yaw } : { xz: p, yaw: yaw0 });
      } else {
        const sn = snapAt(sku, armedSize(sku), p, yaw0, null, armed === sku && armedTurned);
        await placeCab(sku, sn ? { xz: sn.xz, yaw: sn.yaw } : { xz: p, yaw: yaw0 });
      }
      return;
    }
    if (hangs(sku)) { // 벽걸이: 미리 보기에서 걸려 있던 그 자리·높이에 건다
      const h = lastHang && lastHang.xz === p ? lastHang : hangPose(sku, armedSize(sku), null, null, p, null);
      showGaps(null);
      const r = await post(`/api/projects/${pid}/placements`, h ? { sku, center_xz: h.xz, yaw_rad: h.yaw, snap: false, base_m: h.base } : { sku, center_xz: p, yaw_rad: yaw0 });
      remember({ kind: "remove", id: r.placement.placement_id });
      selPl = r.placement.placement_id; selObj = null; armed = null; lastHang = null; ghost(null); setTab("sel");
      toast(`${nameOf(sku)}: ${LABEL[r.placement.verdict]}`);
      setHint(); renderLib();
      await refresh(true);
      return;
    }
    const sn = snapAt(sku, armedSize(sku), p, yaw0, null, armed === sku && armedTurned); // 미리 보기에서 붙어 있던 그 자리에 놓는다
    showGaps(null);
    // 붙은 자리든 아니든 미리 보기에 보이던 자리 그대로 놓는다 (서버가 다시 벽에 붙이면 본 자리와 달라진다)
    const r = await post(`/api/projects/${pid}/placements`, sn ? { sku, center_xz: sn.xz, yaw_rad: sn.yaw, snap: false, slot: !!sn.slot } : { sku, center_xz: p, yaw_rad: yaw0, snap: false });
    if (shutsDoor(r.placement)) { // 놓지 않고 그대로 들고 있게 한다
      await applyStep(withSlot({ kind: "remove", id: r.placement.placement_id }, r));
      toast(`${DOOR_SHUT}. 문 앞을 비워 주세요`);
      await refresh(true);
      return;
    }
    remember(withSlot({ kind: "remove", id: r.placement.placement_id }, r));
    if (armed === sku && armedTurned) markTurned({ kind: "placement", id: r.placement.placement_id }); // 돌려서 놓은 것도 그 방향을 지킨다
    selPl = r.placement.placement_id; selObj = null; armed = null; ghost(null); setTab("sel");
    toast(`${nameOf(sku)}: ${LABEL[r.placement.verdict]}`);
    setHint(); renderLib();
    await refresh(true);
  });
  const patch = guard(async (plid, body) => {
    const kept = undoStack.length;
    rememberPlacement(plid);
    const was = project.scene_state.placements.find((q) => q.placement_id === plid);
    const r = await api(`/api/projects/${pid}/placements/${plid}`, { method: "PATCH", body: JSON.stringify(body) });
    if (r?.slot_changes) undoStack.push(withSlot(undoStack.pop(), r));
    if (body.center_xz && shutsDoor(r?.placement) && !shutsDoor(was) && undoStack.length > kept) { // 문 앞으로 옮기면 원래 자리로 돌려놓는다
      await applyStep(undoStack.pop()); syncUndo();
      toast(`${DOOR_SHUT}. 원래 자리로 돌려놨어요`);
    }
    await refresh(true);
  });

  // ---- 평면도 조작 ----
  const syncMode = () => document.querySelectorAll("[data-mode]").forEach((x) => x.classList.toggle("on", x.dataset.mode === mode));
  document.querySelectorAll("[data-mode]").forEach((b) => (b.onclick = () => {
    mode = b.dataset.mode; draft = []; armed = null; ghost(null);
    if (mode !== "move") setView("plan"); // 영역 그리기는 평면에서
    syncMode(); setHint(); renderLib(); drawDraft();
  }));
  const drawDraft = () => {
    const g = document.getElementById("draft");
    if (!g || !pv) return;
    let pts = draft;
    if (mode === "rect" && dragging) { const [a, b] = dragging; pts = [a, [b[0], a[1]], b, [a[0], b[1]]]; }
    g.innerHTML = pts.length ? `<polygon class="draft" points="${pts.map((p) => p.join(",")).join(" ")}" stroke-width="${pv.sw(1.5)}"/>` + pts.map((p) => `<circle cx="${p[0]}" cy="${p[1]}" r="${pv.sw(4)}" fill="#a50034"/>`).join("") : "";
  };
  const createZone = guard(async (poly) => {
    const purpose = "kitchen";
    const n = zones.filter((z) => z.purpose === purpose).length;
    const z = await post(`/api/projects/${pid}/zones`, { purpose, polygon_m: poly, name: PURPOSE[purpose] + (n ? ` ${n + 1}` : "") });
    zoneSel = z.zone_id; draft = [];
    toast(`${z.name} 영역을 만들었어요. ‘추천’ 탭에서 들어가는 제품을 확인하세요`); setTab("zones");
    await refresh(true);
  });
  // 바닥을 눌렀을 때 할 일 (평면·3D 공통): 동선 출발 자리, 공유기 놓기, 제품 놓기
  const floorAction = (p) => {
    if (mode !== "move") return false;
    if (armedStart && !armed) { // "어디서 출발할까요?" (제품을 들고 있으면 제품 놓기가 먼저): 누른 자리에 사람을 세우고 거기서 걷기 시작
      armedStart = false;
      viewer.personFollow(null);
      guard(async () => {
        try { project = await put(`/api/projects/${pid}/marks/start`, { center_xz: p }); }
        finally { if (simOn("flow")) await flowCtl(); } // 저장이 안 됐으면 flowCtl이 다시 묻는다
      })();
      return true;
    }
    if (armedRouter && !armed) {
      armedRouter = false;
      viewer.routerFollow(null); // 서버가 높이까지 정해 돌려주면 그 자리로 (실패하면 원래 자리)
      guard(async () => { project = await put(`/api/projects/${pid}/router`, { center_xz: p, band }); wifiKey = ""; if (simOn("wifi")) await wifiCtl(); })();
      return true;
    }
    if (wallDraw) { wallPoint(wallAt(p)); return true; }
    if (armed) { placeAt(armed, p); return true; }
    return false;
  };
  svg.onpointerdown = (e) => {
    if (!pv) return;
    const p = pv.toWorld(e);
    if (mode === "move") {
      if (floorAction(p)) return;
      const g = e.target.closest("[data-pl]");
      if (g && (e.ctrlKey || e.metaKey || e.shiftKey) && !armed) { // 도면에서도 Ctrl·Shift+클릭으로 여러 개 고르기
        const id = g.dataset.pl;
        if (!multi.size && selPl) (groupOf(selPl)?.ids || [selPl]).forEach((i) => multi.add(i));
        if (multi.has(id)) multi.delete(id); else multi.add(id);
        selPl = multi.has(id) ? id : [...multi].pop() || null; selObj = null;
        setTab("sel"); draw(); renderInspector(); renderPlacements();
        return;
      }
      if (g) {
        const x = project.scene_state.placements.find((q) => q.placement_id === g.dataset.pl);
        if (!(multi.size >= 2 && multi.has(x.placement_id))) multi = new Set(groupOf(x.placement_id)?.ids || []);
        drag = { plid: x.placement_id, sku: x.sku, start: p, orig: x.center_xz, yaw: x.yaw_rad, moved: false, set: moveSet(x.placement_id) };
        selPl = x.placement_id; selObj = null;
        svg.setPointerCapture(e.pointerId);
        setTab("sel"); renderInspector();
        return;
      }
      const o = e.target.closest("[data-obj]");
      selObj = o ? o.dataset.obj : null;
      selPl = null;
      if (selObj) setTab("sel");
      draw(); renderInspector();
      return;
    }
    if (mode === "rect") { dragging = [p, p]; svg.setPointerCapture(e.pointerId); }
    else {
      if (draft.length >= 3 && Math.hypot(p[0] - draft[0][0], p[1] - draft[0][1]) < 0.15) { createZone(draft); return; }
      draft.push(p);
    }
    drawDraft();
  };
  svg.onpointermove = (e) => {
    if (!pv) return;
    const p = pv.toWorld(e);
    if (drag) {
      const c = [drag.orig[0] + p[0] - drag.start[0], drag.orig[1] + p[1] - drag.start[1]];
      if (Math.hypot(p[0] - drag.start[0], p[1] - drag.start[1]) > 0.04) drag.moved = true;
      if (drag.moved) {
        svg.querySelector(`[data-pl="${drag.plid}"]`)?.classList.add("dragging");
        preview({ sku: drag.sku, center_xz: c, yaw_rad: drag.yaw, placement_id: drag.plid });
      }
      return;
    }
    if (armed && mode === "move") { hovering = true; preview({ sku: armed, center_xz: p, yaw_rad: Math.PI / 2 }); return; }
    if (dragging) { dragging[1] = p; drawDraft(); }
  };
  svg.onpointerup = (e) => {
    if (drag) {
      const d = drag; drag = null; ghost(null);
      if (d.moved) {
        const p = pv.toWorld(e);
        if (d.set) { if (!d.set.ids.some(isLocked)) saveGroupMove(d.set, [p[0] - d.start[0], p[1] - d.start[1]]); else draw(); return; } // 고른 것·그룹은 같이
        patch(d.plid, { center_xz: [d.orig[0] + p[0] - d.start[0], d.orig[1] + p[1] - d.start[1]], yaw_rad: d.yaw });
      } else draw();
      return;
    }
    if (!dragging) return;
    const [a, b] = dragging; dragging = null;
    if (Math.abs(a[0] - b[0]) < 0.3 || Math.abs(a[1] - b[1]) < 0.3) { drawDraft(); return; }
    const x0 = Math.min(a[0], b[0]), x1 = Math.max(a[0], b[0]), y0 = Math.min(a[1], b[1]), y1 = Math.max(a[1], b[1]);
    createZone([[x0, y0], [x1, y0], [x1, y1], [x0, y1]]);
  };
  svg.onpointerleave = () => { hovering = false; if (armed) ghost(null); };
  svg.ondblclick = () => { if (mode === "poly" && draft.length >= 3) createZone(draft); };
  svg.ondragover = (e) => e.preventDefault();
  svg.ondrop = (e) => { e.preventDefault(); const sku = e.dataTransfer.getData("text/sku"); if (sku && pv) placeAt(sku, pv.toWorld(e)); };
  // ---- 건축 모드: 집어 들기 · 내려놓기 · 키보드 ----
  const ROT_STEP = 45, ROT_FINE = 15, NUDGE = 0.1, NUDGE_FINE = 0.01;
  const objOf = (id) => room.objects.find((o) => o.object_id === id);
  const poseOf = (hit) => {
    if (hit.type === "router") {
      const rt = project.scene_state.router;
      return rt && { kind: "router", id: "router", xz: [...rt.center_xz], yaw: rt.yaw_rad ?? 0, surface: "router" };
    }
    if (hit.type === "placement") {
      const x = project.scene_state.placements.find((q) => q.placement_id === hit.id);
      return x && { kind: "placement", id: x.placement_id, xz: [...x.center_xz], yaw: x.yaw_rad, surface: hangs(x.sku) ? "wall" : x.tabletop ? "product" : null, ...(hangs(x.sku) ? { baseY: x.base_m || 0 } : {}) };
    }
    const o = objOf(hit.id);
    return o && { kind: "object", id: o.object_id, xz: [o.position[0], o.position[2]], yaw: o.yaw_rad };
  };
  const HANG_HINT = "들고 있어요: 벽을 가리키면 그 자리에 걸려요 · 위아래로 움직이면 높이가 바뀌어요 · Esc 취소 · Delete 지우기";
  const pickUp = (hit, point) => {
    const item = poseOf(hit);
    const g = hit.type === "placement" && moveSet(hit.id);
    if (g && g.ids.some(isLocked)) { toast(g.group_id ? "그룹 안에 고정한 가구가 있어요. 고정을 풀거나 그룹을 해제하면 옮길 수 있어요" : "고른 것 중에 고정한 가구가 있어요. 고정을 풀면 같이 옮길 수 있어요"); return; }
    if (g && item && viewer.hold(item, point, g.ids.filter((i) => i !== hit.id).map((id) => ({ kind: "placement", id })))) {
      setHint(`${g.group_id ? "그룹을" : `고른 ${g.ids.length}개를`} 들고 있어요: 놓을 곳을 누르세요 · 간격과 방향 그대로 같이 움직여요 · Esc 취소`); return;
    }
    const mate = !g && hit.type === "placement" && pairOf(hit.id);
    if (mate && item && viewer.hold(item, point, [{ kind: "placement", id: mate }])) {
      setHint("정수기와 하부장을 같이 들고 있어요: 놓을 곳을 누르세요 · R 돌리기 · Esc 취소"); return;
    }
    if (item && viewer.hold(item, point)) setHint(item.surface === "wall" ? HANG_HINT : item.surface === "product"
      ? "들고 있어요: 식탁·아일랜드·하부장 위를 가리키면 그 위로 올라가요 · 바닥을 누르면 내려놓기 · R 돌리기 · Esc 취소 · Delete 지우기"
      : "들고 있어요: 놓을 곳을 누르세요 · R 돌리기(Shift 반대, Alt 15°) · 방향키 살짝 옮기기 · Esc 취소 · Delete 지우기");
  };
  // 저장 응답을 기다리지 않고 화면 상태부터 바꾼다 (바로 다시 집어도 새 자리에서 시작)
  let editSeq = 0; // 화면에서 바꾼 횟수: 읽는 도중 바뀌면 그 응답은 버리고 다시 읽는다
  const applyLocal = (it) => {
    editSeq++;
    if (it.kind === "router") {
      const rt = project.scene_state.router;
      if (rt) { rt.center_xz = [...it.xz]; rt.yaw_rad = it.yaw; }
    } else if (it.kind === "placement") {
      const x = project.scene_state.placements.find((q) => q.placement_id === it.id);
      if (x) { x.center_xz = [...it.xz]; x.yaw_rad = it.yaw; if (it.baseY !== undefined) x.base_m = it.baseY; }
    } else {
      const o = objOf(it.id);
      if (o) { o.position = [it.xz[0], o.position[1], it.xz[1]]; o.yaw_rad = it.yaw; }
    }
  };
  const savePose = guard(async (it) => {
    const kept = undoStack.length, wasShut = it.kind === "placement" && shutsDoor(project.scene_state.placements.find((q) => q.placement_id === it.id));
    if (it.kind === "placement") rememberPlacement(it.id);
    else { const o = objOf(it.id); if (o) remember({ kind: "objPose", id: it.id, pose: (project.scene_state.object_poses || {})[it.id] ? { center_xz: [o.position[0], o.position[2]], yaw_rad: o.yaw_rad } : null }); }
    applyLocal(it);
    if (it.kind === "router") {
      // 공유기를 내려놓으면 그 자리에서 신호를 다시 계산한다
      project = await put(`/api/projects/${pid}/router`, { center_xz: it.xz, yaw_rad: it.yaw, band });
      wifiKey = "";
      if (simOn("wifi")) await runWifi();
      return;
    }
    if (it.kind === "placement") {
      const x = project.scene_state.placements.find((q) => q.placement_id === it.id);
      const r = await api(`/api/projects/${pid}/placements/${it.id}`, { method: "PATCH", body: JSON.stringify({ center_xz: it.xz, yaw_rad: it.yaw, snap: false, check: "end", ...(x ? slotArg(x.sku, x.size_m, it.xz, it.yaw, it.id) : {}), ...(hungId(it.id) && it.baseY !== undefined ? { base_m: Math.max(0, it.baseY) } : {}) }) });
      if (r?.slot_changes) undoStack.push(withSlot(undoStack.pop(), r));
      if (shutsDoor(r?.placement) && !wasShut && undoStack.length > kept) { // 문 앞으로 옮기면 원래 자리로 돌려놓는다
        await applyStep(undoStack.pop()); syncUndo();
        toast(`${DOOR_SHUT}. 원래 자리로 돌려놨어요`);
      }
    }
    else await put(`/api/projects/${pid}/objects/${it.id}/pose`, { center_xz: it.xz, yaw_rad: it.yaw });
    await refresh(true);
  });
  // 그룹: 구성원 모두를 같은 만큼. 화면이 끄는 동안 길을 검사해 왔으니 서버는 도착 자리만 다시 본다
  const saveGroupMove = guard(async (g, d) => {
    if (Math.hypot(d[0], d[1]) < 1e-5) { await refresh(true); return; }
    remember({ kind: "multi", steps: g.ids.map(plOf).filter(Boolean).map(poseStep) });
    editSeq++;
    for (const id of g.ids) { const x = plOf(id); if (x) x.center_xz = [x.center_xz[0] + d[0], x.center_xz[1] + d[1]]; } // 저장 응답 전에도 그 자리
    const r = g.group_id ? await post(`/api/projects/${pid}/groups/${g.group_id}/move`, { delta_xz: d, check: "end" })
      : await post(`/api/projects/${pid}/move-many`, { ids: g.ids, delta_xz: d, check: "end" }); // 묶지 않고 여러 개 고른 것
    if (r?.blocked) blockNote(r.blocked.id, null);
    await refresh(true);
  });
  const putDown = () => {
    const it = viewer.dropHold(); setHint(); lastBlock = null;
    const set = it?.group && moveSet(it.id);
    if (set) { saveGroupMove(set, [it.xz[0] - it.start[0], it.xz[1] - it.start[1]]); return; }
    if (it?.turned) markTurned(it);
    const mate = it?.kind === "placement" && pairOf(it.id);
    if (mate) { // 같이 든 하부장(또는 정수기)도 저장 응답 전에 그 자리로 (서버도 같은 만큼 옮긴다)
      const a = plOf(it.id), b = plOf(mate);
      if (a && b) {
        const t = it.yaw - a.yaw_rad, c = Math.cos(t), n = Math.sin(t), dx = b.center_xz[0] - a.center_xz[0], dz = b.center_xz[1] - a.center_xz[1];
        b.center_xz = [it.xz[0] + dx * c - dz * n, it.xz[1] + dx * n + dz * c]; b.yaw_rad += t;
      }
    }
    if (it) savePose(it);
  };
  // 여러 개 고른 것 지우기: 되돌리기 한 번에 다 돌아온다
  const removeMany = guard(async (ids) => {
    viewer.cancelHold();
    const before = undoStack.length;
    ids.forEach(rememberRemoval);
    const steps = undoStack.splice(before);
    if (steps.length) remember({ kind: "multi", steps });
    for (const id of ids) if (plOf(id)) await api(`/api/projects/${pid}/placements/${id}`, { method: "DELETE" }).catch(() => null); // 장과 같이 빠진 것은 이미 없다
    selPl = null; selObj = null; multi = new Set();
    toast(`${ids.length}개를 뺐어요 · 되돌리기로 한 번에 다시 놓을 수 있어요`);
    setHint();
    await refresh(true);
  });
  const removeSelected = guard(async () => {
    viewer.cancelHold();
    if (selPl) { rememberRemoval(selPl); await api(`/api/projects/${pid}/placements/${selPl}`, { method: "DELETE" }); selPl = null; toast("제품을 뺐어요"); }
    else if (selObj) { remember({ kind: "objShow", id: selObj }); await put(`/api/projects/${pid}/objects/${selObj}/hidden`, { hidden: true }); toast("가구를 치웠어요 (놓은 제품 탭에서 되돌리기)"); selObj = null; }
    setHint();
    await refresh(true);
  });
  // 고른 것(들고 있지 않을 때)을 키보드로 바꾸면 잠깐 모았다가 한 번에 저장
  let pendingKey = null, keyTimer = 0, nudgeUp = 0; // nudgeUp: 벽에 건 것을 위아래 방향키로 옮길 높이
  // 그룹 방향키: 구성원 모두 같은 만큼, 하나라도 닿으면 다 같이 멈춘다. 잠깐 모았다가 한 번에 저장
  let groupKey = null, groupTimer = 0;
  const nudgeGroup = (g, dx, dz) => {
    if (g.ids.some(isLocked)) { toast(g.group_id ? "그룹 안에 고정한 가구가 있어요. 고정을 풀거나 그룹을 해제하면 옮길 수 있어요" : "고른 것 중에 고정한 가구가 있어요. 고정을 풀면 같이 옮길 수 있어요"); return; }
    const lead = plOf(selPl);
    if (!lead) return;
    const cur = groupKey?.at || [...lead.center_xz];
    const r = blockMove([selPl, ...g.ids.filter((i) => i !== selPl)], undefined, cur, [cur[0] + dx, cur[1] + dz]);
    blockNote(r.hit, r.normal);
    groupKey = { g, start: groupKey?.start || [...lead.center_xz], at: r.xz };
    const d = [groupKey.at[0] - groupKey.start[0], groupKey.at[1] - groupKey.start[1]];
    viewer.setPlacements(project.scene_state.placements.map((q) => (g.ids.includes(q.placement_id) ? { ...q, center_xz: [q.center_xz[0] + d[0], q.center_xz[1] + d[1]] } : q)), selPl);
    clearTimeout(groupTimer);
    groupTimer = setTimeout(() => { const k = groupKey; groupKey = null; lastBlock = null; saveGroupMove(k.g, [k.at[0] - k.start[0], k.at[1] - k.start[1]]); }, 350);
  };
  const nudgeSelected = (dx, dz, dyaw) => {
    if (isLocked(selPl || selObj)) { toast("고정한 물건이에요. 메뉴에서 고정 풀기를 누르면 옮길 수 있어요"); return; }
    const grp = selPl && moveSet(selPl);
    if (grp) { if (dyaw) toast(grp.group_id ? "그룹은 돌릴 수 없어요. 그룹을 해제하면 하나씩 돌릴 수 있어요" : "여러 개 고른 채로는 돌릴 수 없어요. 하나만 골라 돌려 주세요"); else nudgeGroup(grp, dx, dz); return; }
    const it = pendingKey || (selPl ? poseOf({ type: "placement", id: selPl }) : selObj ? poseOf({ type: "object", id: selObj }) : null);
    if (!it) return;
    if (it.surface === "wall") { // 벽에 건 것: 돌리지 않고, 좌우는 벽을 따라, 위아래는 높이
      const x = project.scene_state.placements.find((q) => q.placement_id === it.id);
      if (dyaw || !x?.size_m) return;
      const ux = Math.sin(it.yaw), uz = -Math.cos(it.yaw), along = dx * ux + dz * uz;
      const h = hangPose(x.sku, x.size_m, null, null, [it.xz[0] + ux * along, it.xz[1] + uz * along], (it.baseY ?? 0) + nudgeUp);
      if (!h) return;
      const r = blockMove([it.id], h.yaw, it.xz, h.xz, h.base);
      blockNote(r.hit, r.normal);
      pendingKey = { ...it, xz: r.xz, yaw: h.yaw, baseY: h.base };
    } else {
      // 방향키도 같은 검사: 다른 가구·벽에 닿으면 그 자리에서 멈춘다 (돌리기만 할 때는 길이 없다)
      const to = [it.xz[0] + dx, it.xz[1] + dz];
      const r = it.kind === "placement" && (dx || dz) ? blockMove([it.id], it.yaw, it.xz, to) : { xz: to, hit: null };
      blockNote(r.hit, r.normal);
      pendingKey = { ...it, xz: r.xz, yaw: it.yaw + dyaw };
    }
    if (dyaw) markTurned(it);
    clearTimeout(keyTimer);
    keyTimer = setTimeout(() => { const p = pendingKey; pendingKey = null; savePose(p); }, 350);
  };
  const rotate = (deg) => {
    const d = (deg * Math.PI) / 180;
    if (viewer.held()) viewer.rotateHeld(d); else nudgeSelected(0, 0, d);
  };
  const CAM_KEYS = ["w", "a", "s", "d", "q", "e"];
  const onKeyUp = (e) => { const k = e.key.length === 1 ? e.key.toLowerCase() : e.key; if (CAM_KEYS.includes(k)) viewer?.camKey(k, false); if (k === "e") viewer?.spinKey(false); };
  const camKeysOff = () => viewer?.camKeysOff();
  document.addEventListener("keyup", onKeyUp);
  window.addEventListener("blur", camKeysOff);
  cleanup.push(() => { document.removeEventListener("keyup", onKeyUp); window.removeEventListener("blur", camKeysOff); });
  const onKey = (e) => {
    if (["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName) || document.activeElement?.isContentEditable) return; // 채팅·검색·치수 입력 중에는 단축키 없음
    if (viewer.walking()) return; // 둘러보기 중에는 걷기 키만 (뷰어가 받는다)
    const k = e.key.length === 1 ? e.key.toLowerCase() : e.key;
    if (k === "z" && (e.ctrlKey || e.metaKey) && !e.shiftKey && wallDraw?.start) { // 그리던 벽의 시작점만 되돌린다 (앞서 한 일까지 되돌리지 않게)
      e.preventDefault(); wallDraw = {}; setHint("벽을 세울 시작점을 바닥에서 누르세요 · Esc 취소"); if (lastHover) follow(lastHover); return;
    }
    if (k === "z" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); if (e.shiftKey) redo(); else undo(); return; }
    if (k === "y" && e.ctrlKey) { e.preventDefault(); redo(); return; }
    if (k === "g" && (e.ctrlKey || e.metaKey) && !runEd) { e.preventDefault(); if (e.shiftKey) ungroupSel(); else makeGroup(); return; } // Ctrl+G 묶기 · Ctrl+Shift+G 풀기
    if (k === "Escape" && wallMatPick) { setWallMatPick(false); return; }
    if (k === "Escape" && multi.size) { multi = new Set(); draw(); renderAct(); }
    if (k === "Escape") { if (armedRouter && project.scene_state.router) { armedRouter = false; viewer.routerFollow(null); wifiCtl(); } if (armedStart && project.scene_state.marks?.start) { armedStart = false; viewer.personFollow(null); flowCtl(); } viewer.cancelHold(); armed = null; ghost(null); if (wallPicking) setWallPick(false); if (measuring) setMeasuring(false); if (wallDraw) setWallDraw(false); setHint(); renderLib(); return; }
    const in3d = studio.dataset.view !== "plan";
    // 카메라: WASD 이동, Q/E 돌기 (3D가 보일 때)
    if (k === "e" && viewer.held()) { viewer.spinKey(true); e.preventDefault(); return; } // 잡은 물건 돌리기
    if (in3d && !e.ctrlKey && !e.metaKey && CAM_KEYS.includes(k)) { viewer.camKey(k, true); e.preventDefault(); return; } // 누르고 있는 동안 움직인다
    if (armed && hangs(armed) && (k === "r" || k === "." || k === ",")) { e.preventDefault(); return; } // 벽걸이는 벽 방향 그대로
    if (armed && (k === "r" || k === "." || k === ",")) { // 들고 있는 물건 돌리기
      armedYaw += (k === "," || e.shiftKey ? -1 : 1) * (e.altKey ? ROT_FINE : ROT_STEP);
      armedTurned = true; // 직접 돌린 방향은 벽이 다시 돌려놓지 않는다
      if (lastHover && hovering) follow(lastHover);
      e.preventDefault(); return;
    }
    const held = viewer.held();
    if (!held && !selPl && !selObj) return;
    // 돌리기: R / . 오른쪽, Shift+R / , 왼쪽, Alt를 같이 누르면 15°
    const step = e.altKey ? ROT_FINE : ROT_STEP;
    if (k === "r") { rotate(e.shiftKey ? -step : step); e.preventDefault(); return; }
    if (k === "." || k === ",") { rotate(k === "." ? step : -step); e.preventDefault(); return; }
    // 방향키: 화면 기준으로 10 cm (Shift 1 cm)
    const dir = { ArrowUp: [0, 1], ArrowDown: [0, -1], ArrowLeft: [-1, 0], ArrowRight: [1, 0] }[k];
    if (dir) {
      const { fwd, right } = viewer.screenAxes(), n = e.shiftKey ? NUDGE_FINE : NUDGE;
      const dx = (right[0] * dir[0] + fwd[0] * dir[1]) * n, dz = (right[1] * dir[0] + fwd[1] * dir[1]) * n;
      nudgeUp = !held && selPl && hungId(selPl) ? dir[1] * n : 0; // 벽에 건 것은 위아래 키가 높이
      if (held) viewer.moveHeld(dx, dz); else nudgeSelected(nudgeUp ? 0 : dx, nudgeUp ? 0 : dz, 0);
      nudgeUp = 0;
      e.preventDefault();
      return;
    }
    if (k === "Enter" && held) { putDown(); return; }
    if (k === "Delete" || k === "Backspace") { e.preventDefault(); removeSelected(); }
  };
  document.addEventListener("keydown", onKey);
  cleanup.push(() => document.removeEventListener("keydown", onKey));

  const makeGroup = guard(async () => {
    const ids = [...multi].filter(plOf);
    if (ids.length < 2) { toast("Ctrl을 누른 채 가구를 두 개 이상 눌러 고른 뒤 묶어 주세요"); return; }
    viewer.cancelHold();
    const r = await post(`/api/projects/${pid}/groups`, { ids });
    remember({ kind: "groupDrop", id: r.group.group_id, gid: r.group.group_id });
    toast(`${ids.length}개를 그룹으로 묶었어요. 하나를 끌면 같이 움직여요`);
    await refresh(true);
    multi = new Set(ids); draw(); renderAct();
  });
  const ungroupSel = guard(async () => {
    const g = groupOf(selPl);
    if (!g) { toast("그룹으로 묶인 가구를 골라 주세요"); return; }
    viewer.cancelHold();
    await api(`/api/projects/${pid}/groups/${g.group_id}`, { method: "DELETE" });
    remember({ kind: "groupMake", ids: [...g.ids], gid: g.group_id });
    toast("그룹을 해제했어요. 자리와 색은 그대로, 이제 하나씩 옮길 수 있어요");
    await refresh(true);
    multi = new Set(); draw(); renderAct();
  });
  // 여러 개 고른 것·그룹 윤곽 (그룹은 진한 빨강)
  const syncOutlines = () => {
    if (!viewer || !project) return;
    multi = new Set([...multi].filter(plOf));
    const ids = new Set(multi);
    groupOf(selPl)?.ids.forEach((i) => ids.add(i));
    viewer.setOutlines(ids.size >= 2 ? [...ids].map(plOf).filter((q) => q?.size_m).map((q) => ({ id: q.placement_id, xz: q.center_xz, yaw: q.yaw_rad,
      w: q.size_m[0], h: q.size_m[1], d: q.size_m[2], y0: q.base_m || 0, group: !!groupOf(q.placement_id) })) : []);
  };

  // ---- 오른쪽 패널 ----
  // 3D 위: 고른 제품의 판정 한 줄, 아래 조작 버튼 (키보드 없이 다 되게)
  const actBar = document.getElementById("actBar"), fitBadge = document.getElementById("fitBadge");
  const BADGE = { fit: "공간 배치 기준을 충족해요", conditional: "추가 조건 확인이 필요해요", no_fit: "이 자리에는 안 들어가요", unknown: "판정할 정보가 부족해요" };
  const autoPlace = guard(async (sku, size_m = null) => {
    if (cabKindOf(sku)) { const r = await placeCab(sku, null); viewer.lookAt(r.placement.center_xz); return; }
    const r = await post(`/api/projects/${pid}/auto-place`, { sku, ...(size_m ? { size_m } : {}) });
    remember(withSlot({ kind: "remove", id: r.placement.placement_id }, r));
    selPl = r.placement.placement_id; selObj = null; armed = null; ghost(null);
    toast(`${nameOf(sku)}${eul(nameOf(sku))} 공간에 놓았어요. 위에 뜬 메뉴로 옮기거나 돌릴 수 있어요`);
    setHint(); renderLib();
    await refresh(true);
    viewer.lookAt(r.placement.center_xz); // 놓인 자리로 시점을 옮겨서 어디 놓였는지 바로 보이게
  });
  const copyPlacement = guard(async (plid) => {
    const r = await post(`/api/projects/${pid}/placements/${plid}/copy`, {});
    remember({ kind: "remove", id: r.placement.placement_id });
    selPl = r.placement.placement_id; selObj = null;
    toast(`${nameOf(r.placement.sku)}${eul(nameOf(r.placement.sku))} 하나 더 놓았어요`);
    await refresh(true);
  });
  // 크기 조절 (꾸미기 가구만): 슬라이더를 놓으면 저장
  const resizePlacement = guard(async (plid, size_m) => {
    rememberPlacement(plid);
    await api(`/api/projects/${pid}/placements/${plid}`, { method: "PATCH", body: JSON.stringify({ size_m, snap: false }) });
    await refresh(true);
  });
  // 장 끝 손잡이로 늘릴 수 있는 것: 수납장·하부장·키큰장 같은 장과 가벽
  // 아일랜드·아일랜드 식탁은 벽에서 떨어져 있어 앞뒤(깊이)로도 늘린다
  // 식탁·테이블·소파·침대·러그도 같은 손잡이로 늘린다 (어떤 가구인지는 js/stretch.js handlesFor)
  const STRETCH_MIN_M = { w: 0.1, d: 0.3 };
  const stretchOf = (sku) => handlesFor(sku, decorOf(sku)?.group);
  // 늘리다가 닿으면 멈출 것: 벽과 바닥에 놓인 다른 가구·가전 (가전은 옆 여유만큼 띄운다)
  const stretchStops = (skipId) => {
    const gone = new Set(project.scene_state.hidden_walls || []);
    const box = (c, yaw, w, d) => { const u = [Math.cos(yaw - Math.PI / 2), Math.sin(yaw - Math.PI / 2)], f = [Math.cos(yaw), Math.sin(yaw)];
      return [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([a, b]) => [c[0] + (u[0] * a * w) / 2 + (f[0] * b * d) / 2, c[1] + (u[1] * a * w) / 2 + (f[1] * b * d) / 2]); };
    const out = room.walls.filter((w) => !gone.has(w.wall_id)).map((w) => {
      const len = Math.hypot(w.end[0] - w.start[0], w.end[1] - w.start[1]);
      return { pts: box([(w.start[0] + w.end[0]) / 2, (w.start[1] + w.end[1]) / 2], Math.atan2(w.end[1] - w.start[1], w.end[0] - w.start[0]) + Math.PI / 2, len, w.thickness_m || 0.1) };
    });
    if (project.scene_state.placements.find((q) => q.placement_id === skipId)?.sku === "decor:rug") return out; // 러그는 가구 밑으로 들어가도 된다
    for (const q of project.scene_state.placements) {
      if (q.placement_id === skipId || !q.size_m || q.base_m > 0 || q.sku === "decor:rug" || isPurifier(q.sku)) continue;
      out.push({ pts: box(q.center_xz, q.yaw_rad, q.size_m[0], q.size_m[2]), pad: sideNeed(q.sku) });
    }
    return out;
  };
  const stretchSave = guard(async (base, r, axis = "w") => {
    const x = project.scene_state.placements.find((q) => q.placement_id === base.id);
    if (!x) return;
    const sized = (len) => (axis === "d" ? [x.size_m[0], x.size_m[1], len] : [len, x.size_m[1], x.size_m[2]]);
    const size_m = sized(r.w);
    remember({ kind: "pose", id: base.id, body: { center_xz: [...base.xz], yaw_rad: x.yaw_rad, size_m: sized(base.w), snap: false, slot: false } });
    await api(`/api/projects/${pid}/placements/${base.id}`, { method: "PATCH", body: JSON.stringify({ center_xz: r.xz, yaw_rad: x.yaw_rad, size_m, snap: false }) });
    await refresh(true);
  });
  const setWallPick = (on) => {
    if (on && measuring) setMeasuring(false);
    wallPicking = on;
    viewer.setWallPick(on);
    if (on) { selPl = null; selObj = null; armed = null; ghost(null); renderInspector(); setHint("철거할 벽을 3D에서 누르세요 · Esc 취소"); }
    else setHint();
    renderDecorLib();
  };
  // 벽 길이 재기: 벽을 누르면 발치에 줄자 선이 그어지고, 잰 길이를 넣으면 그 벽을 기준으로 집 전체 치수를 바로잡는다
  const measureCard = document.getElementById("measureCard"), measureMm = document.getElementById("measureMm");
  const MEASURE_HINT = "줄자로 잴 벽을 3D에서 누르세요 · Esc 취소";
  // 도면이 붙어 있으면 재기 전에 도면 치수로 먼저 맞춰 보라고 권한다 (줄자 없이 집 전체가 맞춰진다)
  // 도면이 붙었는지, 도면에서 자리를 찾았는지에 따라 할 일을 다르게 알린다 (못 찾았는데 '먼저 맞추면 된다'고 하지 않게)
  const MEASURE_ASK = () => {
    const fp = project.floorplan;
    if (fp?.applied?.by === "plan") return "도면 치수로 집을 만들었어요. 줄자로 잰 값은 이 벽에 적어 두고, 도면을 빼면 그 비율로 집 전체를 고쳐요.";
    if (fp?.place && !fp.place.found && project.scan?.source !== "floorplan_image") return "도면에서 이 집 자리를 아직 못 찾았어요. 벽 하나를 줄자로 재면 그 비율로 집 전체를 고쳐요.";
    return "줄자로 잴 벽을 눌러 주세요. 벽 하나만 재도 그 비율로 집 전체를 고쳐요. 더 재면 평균을 써요.";
  };
  const tapedBy = (w) => w.measured?.length_m != null && (w.measured.by === "customer" || w.measured.by === "technician");
  const measureBtn = document.getElementById("measureBtn");
  const setMeasuring = (on) => {
    measuring = on ? { wall: null } : null;
    viewer.setWallPick(false); // 철거 고르기에서 넘어왔으면 붉은 물부터 뺀다
    viewer.setWallPick(!!on, false);
    viewer.setTape(null);
    measureCard.hidden = !on;
    measureCard.classList.remove("at-wall");
    measureCard.style.left = ""; measureCard.style.top = "";
    measureBtn.classList.toggle("on", !!on);
    measureBtn.setAttribute("aria-pressed", !!on);
    if (on) {
      if (wallPicking) { wallPicking = false; renderDecorLib(); }
      if (wallMatPick) setWallMatPick(false);
      if (wallDraw) setWallDraw(false);
      if (walking) setWalking(false);
      if (studio.dataset.view === "plan") setView("3d");
      selPl = null; selObj = null; armed = null; ghost(null); renderInspector(); showExtra(false); setHint(MEASURE_HINT);
      document.getElementById("measureAsk").textContent = MEASURE_ASK();
    } else setHint();
  };
  let measureAsked = null; // 30% 넘게 달라 한 번 물어본 '벽:길이'
  measureWall = (wid) => {
    const w = room.walls.find((q) => q.wall_id === wid);
    if (!w) return;
    measuring.wall = wid;
    viewer.setTape(w);
    measureAsked = null; measureCard.querySelector("button[type=submit]").textContent = "맞추기"; measureCard.classList.remove("asking"); document.getElementById("botBtn")?.toggleAttribute("hidden", false);
    document.getElementById("measureAsk").textContent = MEASURE_ASK();
    measureMm.value = tapedBy(w) ? fmtMm(w.measured.length_m) : "";
    measureMm.placeholder = `${room.source === "floorplan_image" ? "도면" : "스캔"} ${fmtMm(w.scanned.length_m)}`;
    document.getElementById("measureClear").hidden = !tapedBy(w);
    measureCard.classList.add("at-wall");
    trackMeasure();
    setHint("줄자로 잰 길이를 넣어 주세요 · 다른 벽을 눌러 바꿀 수 있어요 · Esc 취소");
    measureMm.focus({ preventScroll: true });
  };
  const trackMeasure = () => {
    if (!measuring?.wall) return;
    const w = room.walls.find((q) => q.wall_id === measuring.wall);
    if (!w) return;
    const r = canvasEl.getBoundingClientRect(), [sx, sy] = viewer.toScreen([(w.start[0] + w.end[0]) / 2, (w.start[1] + w.end[1]) / 2], 0);
    const at = cardSpot([sx - r.left, sy - r.top], r, { width: measureCard.offsetWidth, height: measureCard.offsetHeight });
    measureCard.style.left = `${at.left}px`; measureCard.style.top = `${at.top}px`;
  };
  measureCard.onsubmit = guard(async (e) => {
    e.preventDefault();
    const w = room.walls.find((q) => q.wall_id === measuring?.wall);
    if (!w) return;
    const length_m = readLength(measureMm.value, w.scanned.length_m);
    if (length_m == null) { toast("잰 길이를 숫자로 넣어 주세요", true); measureMm.focus(); return; }
    const key = `${w.wall_id}:${length_m}`, go = measureCard.querySelector("button[type=submit]");
    try {
      await put(`/api/projects/${pid}/walls/${w.wall_id}/measured`, { length_m, by: "customer", confirm: measureAsked === key });
    } catch (e) {
      if (e.status !== 409) throw e;
      // 스캔과 30% 넘게 다르면 벽을 제대로 골랐는지 한 번만 묻는다. 같은 값으로 한 번 더 누르면 그대로 고친다
      measureAsked = key;
      document.getElementById("measureAsk").textContent = e.message;
      measureCard.classList.add("asking");
      document.getElementById("botBtn")?.toggleAttribute("hidden", true); // 하우니 얼굴이 묻는 말 끝을 가리지 않게
      go.textContent = "이 벽이 맞아요";
      measureMm.focus();
      return;
    }
    measureAsked = null; go.textContent = "맞추기"; measureCard.classList.remove("asking"); document.getElementById("botBtn")?.toggleAttribute("hidden", false);
    setMeasuring(false);
    await refresh(true);
    const k = project.scene_state.house_scale || 1;
    toast(Math.abs(k - 1) >= 0.0005 ? `잰 벽에 맞춰 집 전체를 ${Math.abs(Math.round((k - 1) * 1000) / 10)}% ${k > 1 ? "늘렸어요" : "줄였어요"}`
      : room.walls.some((q) => q.measured?.by === "reference") ? "잰 벽에 맞춰 집 전체 치수를 바로잡았어요"
      : "이 벽 길이만 고쳤어요. 다른 잰 벽들과 차이가 커서 집 전체 비율에는 쓰지 않았어요");
  });
  measureCard.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.stopPropagation(); setMeasuring(false); } });
  document.getElementById("measureCancel").onclick = () => setMeasuring(false);
  document.getElementById("measureGo").onclick = () => setMeasuring(true);
  measureBtn.onclick = () => setMeasuring(!measuring);
  document.getElementById("planFitBtn").onclick = guard(() => openPlanFit(pid, () => refresh(true)));
  document.getElementById("measureClear").onclick = guard(async () => {
    const wid = measuring?.wall;
    if (!wid) return;
    await api(`/api/projects/${pid}/walls/${wid}/measured`, { method: "DELETE" });
    setMeasuring(false);
    await refresh(true);
    toast("잰 값을 지웠어요");
  });
  const renderMeasured = () => {
    const list = document.getElementById("measuredList"), done = room.walls.filter(tapedBy);
    list.innerHTML = done.map((w) => `<li><span>잰 벽 <b>${fmtMm(w.measured.length_m)} mm</b></span><button class="ghost small" data-unmeasure="${esc(w.wall_id)}">지우기</button></li>`).join("");
    list.querySelectorAll("[data-unmeasure]").forEach((b) => (b.onclick = guard(async () => {
      await api(`/api/projects/${pid}/walls/${b.dataset.unmeasure}/measured`, { method: "DELETE" });
      await refresh(true);
      toast("잰 값을 지웠어요");
    })));
    document.getElementById("measureGo").textContent = done.length ? "다른 벽도 재기" : "잴 벽 고르기";
  };
  removeWall = guard(async (wid) => {
    await put(`/api/projects/${pid}/walls/${wid}/hidden`, { hidden: true });
    remember({ kind: "wallShow", id: wid }); // 성공한 뒤에만 되돌리기에 쌓는다
    setWallPick(false);
    // 구조벽인지는 스캔으로 알 수 없다: 화면에서만 바꿔 보는 것이고, 실제 철거는 현장 확인이 필요하다
    toast("벽을 철거해 봤어요 (가상 체험). 실제 철거 가능 여부는 현장에서 확인해요");
    await refresh(true);
  });
  // 벽 추가: 바닥에서 시작점과 끝점을 차례로 누르면 그 사이에 가벽을 세운다
  const WALL_H = 2.4, WALL_T = 0.1, WALL_MIN = 0.3;
  const setWallDraw = (on) => {
    wallDraw = on ? {} : null;
    if (on) { selPl = null; selObj = null; armed = null; ghost(null); renderInspector(); setHint("벽을 세울 시작점을 바닥에서 누르세요 · Shift를 누르고 있으면 벽에 딱 붙어요 · Esc 취소"); }
    else setHint();
    renderDecorLib();
  };
  wallPoint = guard(async (p) => {
    if (!wallDraw.start) { wallDraw.start = p; setHint("끝점을 누르세요 · Shift를 누르고 있으면 반듯하게 맞춰져요 · Ctrl+Z 시작점 다시 · Esc 취소"); return; }
    const [a, b] = [wallDraw.start, p], len = Math.hypot(b[0] - a[0], b[1] - a[1]);
    if (len < WALL_MIN) { toast("벽이 너무 짧아요. 30 cm 넘게 떨어진 곳을 눌러 주세요", true); return; }
    const ang = Math.atan2(b[1] - a[1], b[0] - a[0]);
    setWallDraw(false);
    const r = await post(`/api/projects/${pid}/placements`, {
      sku: "decor:wall", center_xz: [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2], yaw_rad: ang + Math.PI / 2, snap: false, size_m: [len, WALL_H, WALL_T] });
    remember({ kind: "remove", id: r.placement.placement_id });
    selPl = r.placement.placement_id; selObj = null;
    toast(`벽을 세웠어요 (길이 ${mm(len * 1000)} mm). '크기 조절'에서 mm로 바꿀 수 있어요`);
    await refresh(true);
  });
  const autoAlign = guard(async (plid) => {
    rememberPlacement(plid);
    await post(`/api/projects/${pid}/placements/${plid}/auto-align`, {});
    toast("벽에 맞춰 정렬했어요");
    await refresh(true);
  });
  const ICON = {
    door: '<path d="M6 3h8v18H6zM14 5l5 2v12l-5 2"/><path d="M11 11v2"/>',
    move: '<path d="M12 3v18M3 12h18M12 3l-3 3M12 3l3 3M12 21l-3-3M12 21l3-3M3 12l3-3M3 12l3 3M21 12l-3-3M21 12l-3 3"/>',
    rotate: '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 4v7h-7"/>',
    align: '<path d="M4 4v16"/><rect x="8" y="6" width="10" height="5" rx="1"/><rect x="8" y="13" width="7" height="5" rx="1"/>',
    del: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5h.01"/>',
    copy: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/>',
    size: '<path d="M4 9V4h5M20 15v5h-5M4 4l7 7M20 20l-7-7"/>',
    color: '<path d="M12 3.5c3 3.6 5.5 6.4 5.5 9.6a5.5 5.5 0 0 1-11 0c0-3.2 2.5-6 5.5-9.6z"/>',
    fill: '<path d="M4 4v16M20 4v16M8 12h8M8 12l3-3M8 12l3 3M16 12l-3-3M16 12l-3 3"/>',
    lock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
    group: '<rect x="3" y="3" width="8" height="8" rx="1.5"/><rect x="13" y="13" width="8" height="8" rx="1.5"/><path d="M11 7h4a2 2 0 0 1 2 2v4"/>',
    ungroup: '<rect x="3" y="3" width="8" height="8" rx="1.5"/><rect x="13" y="13" width="8" height="8" rx="1.5"/><path d="m14 6 4 4m0-4-4 4"/>',
    unlock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 7.5-2"/>',
    close: '<path d="M6 6l12 12M18 6L6 18"/>',
  };
  // 조작 메뉴는 고른 제품 바로 위에 따라붙는다 (큰 화면). 앱 배치는 아래 고정
  let actRaf = 0;
  // 도면 위에 지금 3D에서 보고 있는 방향을 부채꼴로
  let camSeen = "";
  // 보는 쪽으로 퍼지는 시야: 선 자리에서 진하고 멀어질수록 옅어진다 (테두리 선 없이)
  const FAN_M = 2.6, FAN_HALF = 0.55, FAN_STEPS = 8;
  const viewFan = (x, z, a) => {
    const g = document.getElementById("camFade");
    if (g) { g.setAttribute("cx", x); g.setAttribute("cy", z); g.setAttribute("r", FAN_M); }
    const arc = Array.from({ length: FAN_STEPS + 1 }, (_, i) => { const t = a - FAN_HALF + (2 * FAN_HALF * i) / FAN_STEPS; return `${x + FAN_M * Math.cos(t)},${z + FAN_M * Math.sin(t)}`; });
    return `${x},${z} ${arc.join(" ")}`;
  };
  const trackCam = () => {
    const m = document.getElementById("camMark"), d = document.getElementById("camDot");
    if (!m || !viewer || studio.dataset.view !== "3d") return;
    if (walking) { // 걸어 보기: 지금 선 자리에서 보는 쪽으로 부채꼴, 들를 곳 가까이 가면 줄에도 표시
      const w = viewer.walkInfo(), x = w.pos[0], z = w.pos[2], a = Math.atan2(-Math.cos(w.yaw), -Math.sin(w.yaw));
      camSeen = "";
      m.setAttribute("points", viewFan(x, z, a));
      d.setAttribute("cx", x); d.setAttribute("cy", z);
      if (!w.gliding) { const n = nearestStop(stops, [x, z]); if (n !== stopAt) markStop(n); }
      if (photoOn) { // 들르는 곳에 그 방향 그대로 서 있을 때만 실사. 움직이거나 고개를 돌리면 3D로 돌아간다
        const st = stops[stopAt], turn = st ? Math.abs(Math.atan2(Math.sin(w.yaw - st.yaw), Math.cos(w.yaw - st.yaw))) : 9;
        const still = st && !w.gliding && Math.hypot(st.pos[0] - x, st.pos[1] - z) < 0.06 && turn < 0.06;
        if (still) showPhoto(st).catch((e) => toast(e.message, true)); else if (photoAt) hidePhoto();
      }
      return;
    }
    const c = viewer.camera(), key = `${c.pos}|${c.target}`;
    if (key === camSeen && m.getAttribute("points") !== "0,0 0,0 0,0") return;
    camSeen = key;
    // 궤도 시점은 카메라가 방 밖에 있으니, 보는 곳 바로 앞에 꼭짓점을 두고 보는 쪽으로 부채꼴을 편다
    const [cx, , cz] = c.pos, [tx, , tz] = c.target;
    const a = Math.atan2(tz - cz, tx - cx);
    const px = tx - Math.cos(a) * 1.1, pz = tz - Math.sin(a) * 1.1;
    m.setAttribute("points", viewFan(px, pz, a));
    d.setAttribute("cx", px); d.setAttribute("cy", pz);
  };
  // 제품 옆에 붙어 있던 메뉴를 3D 아래 가운데로 되돌린다. 자리(left/top)를 남겨 두면 들고 있을 때
  // 메뉴가 그 자리부터 아래까지 길게 늘어나 바닥 클릭을 가로채서 물건이 안 놓였다.
  // ---- 남는 틈: 숫자는 띄우지 않는다. 설치 여유가 모자란 곳에만 그 자리에 한 문장 (gapnote.js). 잘 들어가면 초록 테두리뿐 ----
  const gapBox = document.getElementById("gapTags");
  let gapInfo = null;
  const showGaps = (r) => {
    const g = r?.gaps, size = r?.size_m;
    gapInfo = null;
    if (g && size) {
      const base = r.base_m || 0, c = r.pose.center_xz;
      const mid = (ln) => [(ln[0][0] + ln[1][0]) / 2, (ln[0][1] + ln[1][1]) / 2];
      const tags = gapNotes(g).map((n) => ({ text: n.text, xz: n.line ? mid(n.line) : c,
        y: base + (n.key === "top" ? size[1] + 0.1 : n.key === "back" ? size[1] : Math.min(size[1] * 0.55, 1.0)) }));
      if (tags.length) gapInfo = tags;
    }
    gapBox.innerHTML = (gapInfo || []).map((t) => `<span class="gap-tag bad">${esc(t.text)}</span>`).join("");
  };
  const trackGaps = () => {
    const off = !gapInfo || walking || studio.dataset.view !== "3d";
    gapBox.hidden = off;
    if (off) return;
    const r = canvasEl.getBoundingClientRect();
    [...gapBox.children].forEach((el, i) => {
      const [sx, sy] = viewer.toScreen(gapInfo[i].xz, gapInfo[i].y);
      el.style.transform = `translate(${Math.round(sx - r.left)}px, ${Math.round(sy - r.top)}px) translate(-50%, -50%)`;
    });
  };
  const unNear = () => { if (actBar.classList.contains("near")) { actBar.classList.remove("near", "under"); actBar.style.left = ""; actBar.style.top = ""; } };
  const trackAct = () => {
    actRaf = requestAnimationFrame(trackAct);
    trackCam();
    trackGaps();
    trackFlowX();
    trackFurnX();
    trackMeasure();
    if (!actBar.hidden && studio.classList.contains("app")) { // 폰: 버튼이 화면 밖으로 나가지 않게 3D 칸 폭 안에서 두 줄로
      const cw = canvasEl.getBoundingClientRect().width;
      Object.assign(actBar.style, { width: "max-content", maxWidth: `${Math.max(220, cw - 16)}px`, flexWrap: "wrap", justifyContent: "center", rowGap: "6px" });
    }
    if (actBar.hidden || armed || studio.classList.contains("app") || studio.dataset.view !== "3d") { unNear(); return; }
    const x = selPl && project?.scene_state.placements.find((q) => q.placement_id === selPl);
    const o = !x && selObj && room?.objects.find((q) => q.object_id === selObj);
    const held = viewer.held?.();
    const opAt = !x && !o && !held && selOp ? winTop(room.openings.find((q) => q.opening_id === selOp) || {}) : null;
    const xz = held ? held.xz : x ? x.center_xz : o ? [o.position[0], o.position[2]] : opAt ? [opAt[0], opAt[2]] : null;
    if (!xz) { unNear(); return; }
    const top = x ? (x.size_m?.[1] ?? 1) : o ? o.bbox_m.h : opAt ? opAt[1] : 1;
    // 가구 위에 올려 둔 것은 그 높이만큼 위에 (안 그러면 메뉴가 물건을 가려 놓을 자리를 못 누른다)
    const base = held ? (held.kind === "placement" ? held.y : 0) : x ? x.base_m || 0 : 0;
    const [sx, sy] = viewer.toScreen(xz, top + base), r = canvasEl.getBoundingClientRect();
    const w = actBar.offsetWidth, h = actBar.offsetHeight;
    const left = Math.min(Math.max(sx - r.left, w / 2 + 8), r.width - w / 2 - 8);
    // 위에 자리가 없으면(물건이 화면 위쪽에 있을 때) 물건을 덮지 않게 발밑으로 내린다
    // 회전 고리도 가리지 않게: 고리의 화면 위·아래 끝을 같이 본다
    const sz = x ? [x.size_m?.[0], x.size_m?.[2]] : o ? [o.bbox_m.w, o.bbox_m.d] : null;
    const ringYs = !held && sz?.[0] ? [0, 1, 2, 3, 4, 5, 6, 7].map((i) => { const a = (i * Math.PI) / 4, rr = ringRadius(sz[0], sz[1]);
      return viewer.toScreen([xz[0] + rr * Math.sin(a), xz[1] + rr * Math.cos(a)], base)[1]; }) : [];
    const above = Math.min(sy, ...ringYs) - r.top - h - 14, below = Math.max(viewer.toScreen(xz, base)[1], ...ringYs) - r.top + 14;
    const under = above < 8 && below + h <= r.height - 8;
    const topPx = under ? below : Math.min(Math.max(above, 8), r.height - h - 8);
    actBar.classList.add("near");
    actBar.classList.toggle("under", under);
    actBar.style.left = `${left}px`; actBar.style.top = `${topPx}px`;
  };
  actRaf = requestAnimationFrame(trackAct);
  cleanup.push(() => cancelAnimationFrame(actRaf));
  const actBtn = (id, icon, label, cls = "") => `<button class="act ${cls}" id="${id}"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true">${ICON[icon]}</svg><span>${label}</span></button>`;
  // 크기 조절: 3D 메뉴가 치수 입력으로 바뀐다. 폭·높이·깊이를 mm로 바로 적거나, 실제 제품 치수(프리셋)를 누른다
  let sizing = null;
  const SIZE_MIN = { w: 100, h: 100, d: 20 }, SIZE_MAX = { w: 8000, h: 3000, d: 3000 };
  const sizeBar = (x) => {
    const d = decorOf(x.sku), long = LONG.has(x.sku);
    const cur = { w: Math.round(x.size_m[0] * 1000), h: Math.round(x.size_m[1] * 1000), d: Math.round(x.size_m[2] * 1000) };
    const names = long ? { w: "길이", h: "높이", d: "두께" } : { w: "폭", h: "높이", d: "깊이" };
    const dims = x.sku === DOOR_SKU || WALL_SKUS.has(x.sku) ? ["w", "h"] : ["w", "h", "d"]; // 문·창은 두께가 벽을 따라간다
    const same = (p) => p.size_mm.w === cur.w && p.size_mm.h === cur.h && p.size_mm.d === cur.d;
    const presets = d?.presets || [];
    actBar.classList.add("sizing");
    actBar.innerHTML = `${presets.length ? `<div class="sz-presets" role="group" aria-label="실제 제품 치수">${presets.map((p, i) =>
      `<button class="chip${same(p) ? " on" : ""}" data-preset="${i}" title="${mm(p.size_mm.w)} × ${mm(p.size_mm.h)} × ${mm(p.size_mm.d)} mm (폭 × 높이 × 깊이)">${esc(p.label)}</button>`).join("")}</div>` : ""}
      <div class="sz-row">${dims.map((k) => `<label class="sz-f">${names[k]}<input type="number" inputmode="numeric" data-dim="${k}" min="${SIZE_MIN[k]}" max="${SIZE_MAX[k]}" step="10" value="${cur[k]}" aria-label="${names[k]} (mm)"></label>`).join("")}
        <span class="sz-unit">mm</span><button class="primary small" id="szDone">완료</button></div>`;
    const apply = (v) => resizePlacement(x.placement_id, [v.w / 1000, v.h / 1000, v.d / 1000]);
    actBar.querySelectorAll("[data-dim]").forEach((inp) => {
      inp.onchange = () => {
        const k = inp.dataset.dim, n = Math.round(+inp.value);
        if (!Number.isFinite(n) || !inp.value) { inp.value = cur[k]; return; }
        const v = Math.min(Math.max(n, SIZE_MIN[k]), SIZE_MAX[k]);
        inp.value = v;
        if (v !== cur[k]) apply({ ...cur, [k]: v });
      };
      inp.onkeydown = (e) => { e.stopPropagation(); if (e.key === "Enter") inp.blur(); };
    });
    actBar.querySelectorAll("[data-preset]").forEach((b) => (b.onclick = () => apply(presets[+b.dataset.preset].size_mm)));
    document.getElementById("szDone").onclick = () => { sizing = null; renderAct(); };
  };
  // 스캔·도면에서 읽은 문·창: 눌러 고르면 폭·높이를 mm로 적어 바꾼다 (가운데는 그대로, 옆 문·창에 닿으면 조금 비켜난다)
  const OP_MIN = { w: 400, h: 300 }, OP_MAX = { w: 6000, h: 3000 };
  const resizeOpening = guard(async (op, v) => {
    const before = { width_m: op.width_m, height_m: op.height_m };
    await put(`/api/projects/${pid}/openings/${op.opening_id}/size`, { width_m: v.w / 1000, height_m: v.h / 1000 });
    remember({ kind: "opSize", id: op.opening_id, body: before });
    await refresh(true);
  });
  const opBar = (op) => {
    const cur = { w: Math.round(op.width_m * 1000), h: Math.round(op.height_m * 1000) }, names = { w: "폭", h: "높이" };
    actBar.classList.add("sizing");
    actBar.innerHTML = `<div class="sz-row"><span class="act-tag">${op.type === "window" ? "창" : "문"}</span>${["w", "h"].map((k) => `<label class="sz-f">${names[k]}<input type="number" inputmode="numeric" data-dim="${k}" min="${OP_MIN[k]}" max="${OP_MAX[k]}" step="10" value="${cur[k]}" aria-label="${names[k]} (mm)"></label>`).join("")}
        <span class="sz-unit">mm</span><button class="primary small" id="szDone">완료</button></div>`;
    actBar.querySelectorAll("[data-dim]").forEach((inp) => {
      inp.onchange = () => {
        const k = inp.dataset.dim, n = Math.round(+inp.value);
        if (!Number.isFinite(n) || !inp.value) { inp.value = cur[k]; return; }
        const v = Math.min(Math.max(n, OP_MIN[k]), OP_MAX[k]);
        inp.value = v;
        if (v !== cur[k]) resizeOpening(op, { ...cur, [k]: v });
      };
      inp.onkeydown = (e) => { e.stopPropagation(); if (e.key === "Enter") inp.blur(); };
    });
    document.getElementById("szDone").onclick = () => { selOp = null; renderAct(); };
  };
  // 색 고르기: 3D 메뉴가 색 점 줄로 바뀐다. 누르면 바로 입혀진다 (놓은 가구도, 스캔한 가구도)
  let colouring = null;
  let dooring = null; // 문 열어 보기 막대를 띄운 배치 id (3D 위 메뉴의 '문 열기')
  const paintOf = (x, o) => (x ? x.sku.slice(x.sku.indexOf(":") + 1) : o ? lookOf(o.category, o.bbox_m.h) : null);
  // 설치한 LG 가전의 색: 그 모델에 실제로 있는 색만 (같은 사양에서 색만 다른 모델로 바꾼다)
  const lgColours = (x) => {
    const f = x && !isDecor(x.sku) && familyOf(x.sku);
    if (!f) return [];
    const mine = f.variants.find((v) => v.sku === x.sku), same = (v) => JSON.stringify(v.options || {}) === JSON.stringify(mine?.options || {});
    const pool = f.variants.filter((v) => v.color && v.hex && (v.sku === x.sku || f.demo_only || sellable(v)));
    const names = [...new Set(pool.map((v) => v.color))];
    const list = names.map((n) => { const v = pool.find((q) => q.color === n && q.sku === x.sku) || pool.find((q) => q.color === n && same(q)) || pool.find((q) => q.color === n); return { name: n, hex: v.hex, sku: v.sku }; });
    return list.length > 1 ? list : [];
  };
  // 가구는 부위별로 고른다 (상판·다리·쿠션 등). 3D에서 그 부위를 눌러도 바뀐다
  let colourPart = null;
  const savedColours = (x, o) => (x ? partColours(paintOf(x, null), x.hex, x.part_colors, x.top_hex)
    : partColours(paintOf(null, o), (project.scene_state.object_colors || {})[o.object_id], (project.scene_state.object_part_colors || {})[o.object_id]));
  const colourBar = (x, o) => {
    const lg = lgColours(x);
    const parts = lg.length ? [] : partsOf(paintOf(x, o));
    const part = parts.find((q) => q.key === colourPart) || parts[0];
    const saved = lg.length ? {} : savedColours(x, o);
    const list = lg.length ? lg : part.colours;
    const cur = lg.length ? lg.find((c) => c.sku === x.sku)?.hex || null : saved[part.key] || null;
    actBar.classList.add("colouring");
    const tabs = parts.length > 1 ? `<div class="cl-parts" role="tablist" aria-label="색을 바꿀 곳">${parts.map((q) =>
      `<button class="cl-part${q === part ? " on" : ""}" data-part="${q.key}" role="tab" aria-selected="${q === part}">${saved[q.key] ? `<i style="--c:${esc(saved[q.key])}"></i>` : ""}${esc(q.label)}</button>`).join("")}</div>` : "";
    actBar.innerHTML = `${tabs}<div class="cl-row" role="radiogroup" aria-label="${esc(part ? part.label + " 색" : "색")}">${list.map((c) =>
      `<button class="cl-dot${cur === c.hex ? " on" : ""}${c.tex === "wood" ? " wood" : ""}${c.metal ? " metal" : ""}" data-hex="${c.hex}" role="radio" aria-checked="${cur === c.hex}" aria-label="${esc(c.name)}" title="${esc(c.name)}" style="--c:${c.hex}"></button>`).join("")}</div>
      <div class="cl-foot"><span class="cl-name">${esc(list.find((c) => c.hex === cur)?.name || (cur ? "고른 색" : "원래 색"))}</span><span class="spacer"></span>
        ${cur && !lg.length ? `<button class="ghost small" id="clReset">원래 색으로</button>` : ""}<button class="primary small" id="clDone">완료</button></div>`;
    const apply = guard(async (hex) => {
      const which = part && part !== parts[0] ? { part: part.key } : {}; // 맨 앞 부위는 대표 색 자리에 그대로
      if (lg.length) { // 색이 다른 같은 모델로 바꾼다 (가격이 다르면 합계도 바뀐다)
        const to = lg.find((c) => c.hex === hex);
        if (!to || to.sku === x.sku) return;
        rememberPlacement(x.placement_id);
        await api(`/api/projects/${pid}/placements/${x.placement_id}`, { method: "PATCH", body: JSON.stringify({ sku: to.sku }) });
        const vs = familyOf(x.sku).variants, was = vs.find((v) => v.sku === x.sku)?.price_krw, now = vs.find((v) => v.sku === to.sku)?.price_krw;
        if (typeof now === "number" && now !== was) toast(`${to.name}은 ${now.toLocaleString("ko-KR")}원이에요`); // 색에 따라 값이 다르면 알려 준다
      } else if (x) await api(`/api/projects/${pid}/placements/${x.placement_id}`, { method: "PATCH", body: JSON.stringify(part.field ? { [part.field]: hex || "" } : { hex: hex || "", ...which }) });
      else for (const oid of runOf(room.objects, o.object_id)) await put(`/api/projects/${pid}/objects/${oid}/color`, { hex: hex || null, ...which }); // 붙어 있는 한 줄은 같이
      await refresh(true);
    });
    actBar.querySelectorAll("[data-part]").forEach((b) => (b.onclick = () => { colourPart = b.dataset.part; renderAct(); }));
    actBar.querySelectorAll("[data-hex]").forEach((b) => (b.onclick = () => apply(b.dataset.hex)));
    document.getElementById("clReset")?.addEventListener("click", () => apply(null));
    document.getElementById("clDone").onclick = () => { colouring = null; colourPart = null; renderAct(); };
  };
  // 3D에서 누른 면이 어느 부위인지 (의자 등받이, 침대 헤드 등). 색을 고르는 중이면 그 부위로 바로 넘어간다
  const partHit = (hit) => {
    const x = hit.type === "placement" && project.scene_state.placements.find((q) => q.placement_id === hit.id);
    const o = hit.type === "object" && room.objects.find((q) => q.object_id === hit.id);
    if ((x && !isDecor(x.sku)) || (!x && !o)) return null;
    return partOfMaterial(paintOf(x || null, o), hit.mat)?.key || null;
  };
  // 빈틈에 맞추기: 장·가벽을 양옆 벽·가전 사이에 꽉 차게 (가전이 요구하는 옆 여유는 남긴다)
  const fitGap = guard(async (plid) => {
    rememberPlacement(plid);
    const r = await post(`/api/projects/${pid}/placements/${plid}/fit-gap`, {});
    toast(`빈틈에 맞췄어요 (폭 ${mm(Math.round(r.placement.size_m[0] * 1000))} mm)`);
    await refresh(true);
  });
  const canFill = (sku) => ["storage", "structure"].includes(decorOf(sku)?.group) && sku !== "decor:island" && sku !== "decor:door" && !HOOD_SKUS.has(sku);
  renderAct = () => {
    if (!project) return;
    const x = selPl && project?.scene_state.placements.find((q) => q.placement_id === selPl);
    fitBadge.hidden = !x || walking;
    if (x) {
      // 안 들어가면 왜 안 되는지와 고치는 방법까지 한 줄로 (벽·가구·다른 제품과 겹칠 때 등)
      const r = x.verdict === "no_fit" ? badReasons(x)[0] : null;
      fitBadge.className = `fit-badge v-${shownVerdict(x.verdict)}`;
      const doorShut = x.sku === DOOR_SKU && r?.code === "front_blocked"; // 문은 열리는지부터 말해 준다
      const blocksDoor = r?.code === "door_blocked";
      const head = x.sku === DOOR_SKU && !r ? "문이 잘 열려요" : doorShut ? "문이 안 열려요" : blocksDoor ? DOOR_SHUT : BADGE[x.verdict] || BADGE.unknown;
      const why = doorShut ? "앞에 문짝만큼 비워 주세요. R로 돌리면 반대쪽으로 열려요" : blocksDoor ? FIX.door_blocked : r ? `${r.label} · ${FIX[r.code] || "다른 자리로 옮겨 보세요"}` : "";
      fitBadge.innerHTML = `<b>${esc(head)}</b>${why ? `<span>${esc(why)}</span>` : ""}`;
      // 인덕션은 자리가 맞아도 설치 조건이 남아 있으면 초록으로 말하지 않는다
      const cook = x.verdict !== "no_fit" && project.scene_state.cooktops?.[x.placement_id]?.review;
      if (cook && cook.verdict !== "candidate") {
        fitBadge.className = `fit-badge v-${cook.verdict === "fail" ? "no_fit" : "unknown"}`;
        fitBadge.innerHTML = `<b>놓을 자리는 괜찮아요</b><span>설치 조건은 ${esc(cook.verdict_ko)} · 오른쪽 카드를 봐 주세요</span>`;
      }
    }
    actBar.classList.remove("sizing", "colouring", "dooring");
    if (walking) { actBar.hidden = true; showRing(null); return; }
    if (armed) {
      showRing(null);
      actBar.hidden = false;
      actBar.innerHTML = `<span class="act-tag">${esc(nameOf(armed))}</span>
        <button class="primary small" id="actAuto">알맞은 자리에 놓기</button><button class="ghost small" id="actCancel">취소</button>`;
      document.getElementById("actAuto").onclick = () => autoPlace(armed);
      document.getElementById("actCancel").onclick = () => { armed = null; ghost(null); setHint(); renderLib(); };
      return;
    }
    const target = x ? { type: "placement", id: x.placement_id } : selObj ? { type: "object", id: selObj } : null;
    const op = !target && selOp && !(project.scene_state.hidden_openings || []).includes(selOp) && room.openings.find((q) => q.opening_id === selOp);
    actBar.hidden = !target && !op;
    const locked = target && isLocked(target.id);
    const grp = x && groupOf(x.placement_id), set = x && moveSet(x.placement_id);
    showRing(locked || set ? null : target, x); // 그룹·여러 개는 돌리지 않는다 (간격·방향 그대로 평행 이동만)
    if (!target) { sizing = null; colouring = null; dooring = null; if (op) opBar(op); else selOp = null; return; }
    if (set && !set.group_id) { // Ctrl·Shift로 여러 개 고름: 같이 옮기기·묶기·지우기만
      const anyLocked = set.ids.some(isLocked);
      actBar.innerHTML = `<span class="act-tag">${set.ids.length}개 고름</span>` + actBtn("actGroup", "group", "그룹 만들기")
        + (anyLocked ? "" : actBtn("actMove", "move", "같이 이동")) + actBtn("actDel", "del", `${set.ids.length}개 삭제`, "danger") + actBtn("actUnsel", "close", "고르기 해제");
      document.getElementById("actGroup").onclick = () => makeGroup();
      if (!anyLocked) document.getElementById("actMove").onclick = () => pickUp(target);
      document.getElementById("actDel").onclick = () => removeMany(set.ids);
      document.getElementById("actUnsel").onclick = () => { multi = new Set(); draw(); renderInspector(); renderAct(); };
      return;
    }
    if (x && isDecor(x.sku) && sizing === x.placement_id) { sizeBar(x); return; }
    const deco = x && isDecor(x.sku), hung = x && hangs(x.sku);
    const obj = !x && room.objects.find((q) => q.object_id === selObj);
    const paintable = x && !deco ? lgColours(x).length > 0 : (deco || obj) && partsOf(paintOf(deco ? x : null, obj)).length > 0;
    if (paintable && colouring === target.id) { colourBar(x || null, obj); return; }
    if (colouring !== target.id) colouring = null;
    if (x && dooring === target.id) { doorBar(x); return; }
    if (dooring !== target.id) dooring = null;
    const doorKind = x && !deco ? doorSupport(prodOf(x.sku)?.category, !!viewer.doorsOf(x.placement_id)) : "none";
    // 고정한 물건은 옮기는 버튼을 빼고 '고정 풀기'만 앞에 둔다
    const canGroup = multi.size >= 2 && !(grp && multi.size === grp.ids.length && [...multi].every((i) => grp.ids.includes(i)));
    actBar.innerHTML = (canGroup ? actBtn("actGroup", "group", `그룹 만들기 (${multi.size})`) : "") + (grp ? `<span class="act-tag">그룹 ${grp.ids.length}개</span>` + actBtn("actUngroup", "ungroup", "그룹 해제") : "")
      + (locked ? actBtn("actLock", "unlock", "고정 풀기") : actBtn("actMove", "move", "이동") + (hung || grp ? "" : actBtn("actRot", "rotate", "회전")))
      + (paintable ? actBtn("actColor", "color", "색") : "")
      + (locked ? "" : deco ? actBtn("actSize", "size", "크기 조절") + (canFill(x.sku) ? actBtn("actFill", "fill", "빈틈 맞춤") : "") : x && !hung ? actBtn("actAlign", "align", "벽에 붙이기") : "")
      + (doorKind !== "none" ? actBtn("actDoor", "door", viewer.doorsOf(x.placement_id)?.open ? "문 닫기" : "문 열기") : "")
      + (x ? actBtn("actCopy", "copy", "복사") : "") + (x && !deco ? actBtn("actInfo", "info", "상세") : "")
      + (locked ? "" : actBtn("actLock", "lock", "고정")) + actBtn("actDel", "del", "삭제", "danger");
    document.getElementById("actLock").onclick = () => setLocked(target.id, !locked);
    document.getElementById("actGroup")?.addEventListener("click", () => makeGroup());
    document.getElementById("actUngroup")?.addEventListener("click", () => ungroupSel());
    document.getElementById("actInfo")?.addEventListener("click", () => openDetail(x.sku, x));
    document.getElementById("actDoor")?.addEventListener("click", () => { dooring = target.id; renderAct(); });
    document.getElementById("actCopy")?.addEventListener("click", () => copyPlacement(x.placement_id));
    document.getElementById("actSize")?.addEventListener("click", () => { sizing = x.placement_id; renderAct(); actBar.querySelector("[data-dim]")?.select(); });
    document.getElementById("actColor")?.addEventListener("click", () => { colouring = target.id; renderAct(); });
    document.getElementById("actFill")?.addEventListener("click", () => fitGap(x.placement_id));
    if (!locked) document.getElementById("actMove").onclick = () => { const it = poseOf(target); if (it && viewer.hold(it)) setHint(it.surface === "wall" ? HANG_HINT : it.surface === "product" ? "옮길 자리를 누르세요 · 식탁·아일랜드·하부장 위를 가리키면 그 위로 올라가요 · Esc 취소" : "옮길 자리를 누르세요 · Esc 취소"); };
    if (!locked && !hung && !grp) document.getElementById("actRot").onclick = () => rotate(90); // 버튼은 직각으로. 조금씩 돌리는 건 키보드(R)로
    document.getElementById("actAlign")?.addEventListener("click", () => autoAlign(x.placement_id));
    document.getElementById("actDel").onclick = () => removeSelected();
  };
  // 고른 물건 둘레 회전 고리 (문·창처럼 벽에 붙은 것과 공유기는 빼고)
  const showRing = (target, x) => {
    const it = target && poseOf(target);
    const o = target?.type === "object" && objOf(target.id);
    const size = x ? [x.size_m?.[0], x.size_m?.[2]] : o?.bbox_m ? [o.bbox_m.w, o.bbox_m.d] : null;
    const onWall = x && (WALL_SKUS.has(x.sku) || hangs(x.sku));
    viewer.setRotateRing(it && size?.[0] && !onWall ? { kind: it.kind, id: it.id, xz: it.xz, yaw: it.yaw, r: +ringRadius(size[0], size[1]).toFixed(3), y: x?.base_m || 0 } : null);
    viewer.setStretch(it && x && stretchOf(x.sku) && !(x.base_m > 0) ? { id: x.placement_id, xz: [...x.center_xz], yaw: x.yaw_rad, w: x.size_m[0], d: x.size_m[2], y: 0, deep: stretchOf(x.sku).deep } : null);
  };
  const OPT_SHORT = (p) => {
    const o = p.options || {};
    return o.capacity_l ? `${o.capacity_l}L` : o.wash_kg ? `세탁 ${o.wash_kg}kg` : o.screen_cm ? `${o.screen_cm}cm` : o.capacity ? `${o.capacity}` : "";
  };
  // 맞춤장 패널: 만드는 방법 · 넣을 가전 · LG 공식 판정 · 3D 문 열림 · 치수·부재 · 마감
  const cabCall = guard(async (fn, msg) => { editSeq++; await fn(); editSeq++; if (msg) toast(msg); await refresh(true); });
  // 문 열어 보기 (doorpanel.js): 전달받은 냉장고 25개·식기세척기 21개는 문·서랍마다, 문 있는 다른 모델은 '준비 중', 문 없는 제품은 안 보인다.
  // 맞춤장 안 가전이면 그 장의 문 간섭 근사 결과(doorReports)를 같이 보여 준다
  const doorCtx = (id) => {
    const q = project?.scene_state.placements.find((z) => z.placement_id === id);
    return { category: q && prodOf(q.sku)?.category, report: (q?.in_cab && doorReports.get(q.in_cab)) || null };
  };
  const doorRowHtml = (id) => (id ? doorPanelHtml({ ...doorCtx(id), doors: viewer.doorsOf(id) }) : "");
  const wireDoorRow = (box, id) => wireDoorPanel(box, id, viewer, { ...doorCtx(id), after: renderAct });
  // 3D 위 메뉴의 '문 열기': 메뉴 자리에 문·서랍별 단추를 띄운다 (색 바꾸기와 같은 방식). 완료를 누르면 메뉴로 돌아간다
  const doorBar = (x) => {
    const id = x.placement_id;
    actBar.classList.add("dooring");
    actBar.innerHTML = doorRowHtml(id) + `<div class="dp-foot"><span class="spacer"></span><button class="primary small" id="dpDone">완료</button></div>`;
    wireDoorPanel(actBar, id, viewer, { ...doorCtx(id) });
    document.getElementById("dpDone").onclick = () => { dooring = null; renderAct(); renderInspector(); };
  };
  const renderCabPanel = (box, x) => {
    document.getElementById("plBox").hidden = true;
    document.getElementById("chkBox").hidden = true;
    studio.classList.add("has-sel", "cab-sel");
    const pls = project.scene_state.placements;
    const app = pls.find((q) => q.in_cab === x.placement_id) || null;
    const product = app ? prodOf(app.sku) : null;
    const others = pls.filter((q) => q.cab && q.placement_id !== x.placement_id).map((q) => ({ id: q.placement_id, label: cabKind(q.cab.kind)?.label || q.cab.kind }));
    cabAlso = cabAlso.filter((id) => others.some((o) => o.id === id));
    const report = doorReports.get(x.placement_id) || null;
    const scroller = box.closest(".side-body"), keep = scroller && scroller.dataset.cab === x.placement_id ? scroller.scrollTop : 0;
    const open = [...box.querySelectorAll("details")].map((d) => d.open);
    box.innerHTML = cabPanelHtml({ x, app, product, kind: cabKind(x.cab.kind), finishes: cabInfo.finishes, candidates: cabCandidates(x.cab.kind), others, report, pick: cabAlso });
    if (app) { box.querySelector(".cab-head")?.insertAdjacentHTML("afterend", doorRowHtml(app.placement_id)); wireDoorRow(box, app.placement_id); }
    // 검사 치수: 장 본체와 본체 밖 부재(손잡이·천장 마감판·수전), 장에 든 가전은 그 모델과 견준다 (⑥)
    box.querySelector(".cab-head")?.insertAdjacentHTML("afterend", dimsHtml(dimsBasis(x, null, null), cabExtras(x.cab))
      + (app ? dimsHtml(dimsBasis(app, product, viewer.drawnBox?.(app.placement_id))).replace("<b>검사 치수</b>", `<b>${esc(nameOf(app.sku))} 검사 치수</b>`) : ""));
    wireCabPanel(box, x, {
      close: () => { selPl = null; draw(); renderInspector(); renderPlacements(); },
      patch: (body) => cabCall(() => { rememberPlacement(x.placement_id); return api(`/api/projects/${pid}/cabinets/${x.placement_id}`, { method: "PATCH", body: JSON.stringify(body) }); }),
      appliance: (sku, resize) => cabCall(() => put(`/api/projects/${pid}/cabinets/${x.placement_id}/appliance`, { sku, resize }), sku ? `${nameOf(sku)}${eul(nameOf(sku))} 장에 넣었어요` : "가전을 뺐어요"),
      appSku: () => app?.sku || null,
      finish: (part, finish) => cabCall(() => post(`/api/projects/${pid}/cabinets/finish`, { ids: [x.placement_id, ...cabAlso], part, finish })),
      also: (ids) => { cabAlso = ids; },
    });
    // 벽면 세트 장이면 세트 편집으로, 아일랜드면 서랍을 연 통로를 같이 보여 준다
    const run = x.cab.run && (project.scene_state.cab_runs || []).find((r) => r.run_id === x.cab.run.id);
    const head = box.querySelector(".cab-head");
    if (run && head) {
      head.insertAdjacentHTML("afterend", `<button class="run-cta slim" id="cabRunEdit"><span><b>벽면 세트 편집</b><small>순서·폭·색을 정면도에서 바꿔요</small></span></button>`);
      box.querySelector("#cabRunEdit").onclick = () => openRun({ run });
    }
    if (x.cab.kind === "island_storage" && head) {
      const r = islandPassage(x, pls, room, { walls: project.scene_state.hidden_walls || [], objects: project.scene_state.hidden_objects || [] });
      if (r) head.insertAdjacentHTML("afterend", `<section class="cab-door ${r.ok ? "ok" : "bad"}" aria-label="서랍을 연 통로"><h3>서랍을 연 통로 <span>${r.ok ? "지나갈 수 있음" : "좁음"}</span></h3>
        <p>${esc(r.text)}</p><small>서랍을 끝까지 뺀 끝에서 벽·가구까지 잰 3D 근사예요. 통로 ${r.need_mm} mm는 일반 기준값이에요</small></section>`);
    }
    // 숫자를 고칠 때마다 다시 그려도 보던 자리·펼친 칸은 그대로 (같은 장일 때만)
    if (scroller) {
      if (keep) box.querySelectorAll("details").forEach((d, i) => { if (open[i] !== undefined) d.open = open[i]; });
      scroller.scrollTop = keep; scroller.dataset.cab = x.placement_id;
    }
  };
  const renderInspector = () => {
    renderAct();
    studio.classList.remove("cab-sel"); // 맞춤장 패널을 띄웠을 때만 다시 붙인다
    const box = document.getElementById("insp");
    const sel0 = selPl && project.scene_state.placements.find((q) => q.placement_id === selPl);
    // 지예: 가구·가벽을 골라도 오른쪽은 그대로. 조절은 3D 위 메뉴에서만 (이동·회전·크기·복사·삭제)
    const x = sel0 && !isDecor(sel0.sku) ? sel0 : null;
    document.getElementById("plBox").hidden = !!(x || selObj);
    document.getElementById("chkBox").hidden = !!(x || selObj);
    studio.classList.toggle("has-sel", !!(x || selObj));
    if (sel0?.cab) { renderCabPanel(box, sel0); return; }
    if (sel0 && !x) { box.innerHTML = ""; return; }
    if (x) {
      const p = prodOf(x.sku) || { name: x.sku, cmf_options: [] };
      const fv = familyOf(x.sku)?.variants.find((q) => q.sku === x.sku);
      box.innerHTML = `
        <div class="insp-photo" style="background-color:${esc(x.hex || fv?.hex || "#fff")}">${fv?.thumb ? `<img src="${esc(fv.thumb)}" alt="${esc(p.name)}">` : ""}
          <button class="ghost small insp-close" id="inspClose" aria-label="선택 풀기">닫기</button></div>
        <h2 class="insp-name">${esc(p.name)}</h2>
        ${p.demo_only ? `<p class="insp-meta"><span class="badge demo">가상 데이터 · 실제 제품 아님</span></p>` : ""}
        ${typeof fv?.price_krw === "number" ? `<p class="insp-price">${priceTagHtml(fv.price_krw, fv.benefit)} <span class="muted">LGE.COM 판매가${fv.benefit?.status === "적용" ? " · 쿠폰 적용" : ""}</span></p>${needsCheck(fv.benefit) ? `<p class="hint-sm">${esc(fv.benefit.reason)}</p>` : ""}` : ""}
        ${project.scene_state.cooktops?.[x.placement_id] && x.verdict !== "no_fit" ? "" : fitCardHtml(x)}
        ${dimsHtml(dimsBasis(x, p, viewer.drawnBox?.(x.placement_id)))}
        ${doorRowHtml(x.placement_id)}
        <p class="insp-links"><button class="linklike" id="inspDetail">제품 상세</button>${p.source_url && !p.demo_only ? `<a href="${esc(p.source_url)}" target="_blank" rel="noopener">LGE.COM에서 보기 ↗</a>` : ""}</p>`;
      box.querySelector("#inspDetail").onclick = () => openDetail(x.sku);
      wireDoorRow(box, x.placement_id);
      box.querySelector("#inspClose").onclick = () => { selPl = null; draw(); renderInspector(); renderPlacements(); };
      const cook = project.scene_state.cooktops?.[x.placement_id];
      if (cook) renderHoodCard(box, x, cook);
      return;
    }
    const o = selObj && room.objects.find((q) => q.object_id === selObj);
    if (o) {
      const gone = (project.scene_state.hidden_objects || []).includes(o.object_id);
      const moved = !!(project.scene_state.object_poses || {})[o.object_id];
      box.innerHTML = `<div class="verdict-strip v-object"><span>스캔된 가구</span><em>${esc(o.object_id)}${moved ? " · 옮김" : ""}</em></div>
        <h2 class="insp-name">${esc(OBJ[o.category] || o.category)}</h2>
        <p class="insp-meta">${o.bbox_m.w.toFixed(2)} × ${o.bbox_m.d.toFixed(2)} m · 높이 ${o.bbox_m.h.toFixed(2)} m</p>
        <div class="tool-row">${gone ? "" : `<button class="small ghost" id="orl" title="왼쪽으로 45° (Shift+R)">⟲ 45°</button><button class="small ghost" id="orr" title="오른쪽으로 45° (R)">⟳ 45°</button>`}
          ${moved ? `<button class="small ghost" id="oreset">원래 자리로</button>` : ""}<span class="spacer"></span><button class="small danger" id="hide" title="Delete">${gone ? "되돌리기" : "치우기"}</button></div>
        <p class="hint-sm">누르면 집어 들고 다시 누르면 내려놔요. 옮기거나 치운 가구는 판정·동선에도 반영되고, 원래 스캔은 그대로 남습니다.</p>`;
      box.querySelector("#hide").onclick = guard(async () => {
        viewer.cancelHold(); setHint();
        await put(`/api/projects/${pid}/objects/${o.object_id}/hidden`, { hidden: !gone });
        if (!gone) selObj = null;
        await refresh(true);
      });
      box.querySelector("#orl")?.addEventListener("click", () => rotate(-ROT_STEP));
      box.querySelector("#orr")?.addEventListener("click", () => rotate(ROT_STEP));
      box.querySelector("#oreset")?.addEventListener("click", guard(async () => { await api(`/api/projects/${pid}/objects/${o.object_id}/pose`, { method: "DELETE" }); await refresh(true); }));
      return;
    }
    box.innerHTML = "";
  };
  // ---- 구매 및 설치 신청: 놓은 제품과 판정을 모아 보여 주고, 구매는 LGE.COM, 설치는 방문 신청으로 잇는다 ----
  const orderSheet = document.getElementById("orderSheet");
  const closeOrder = () => { orderSheet.hidden = true; orderSheet.innerHTML = ""; };
  const openOrder = () => {
    const all = lgOnly(project.scene_state.placements), pls = purchasePlacements(all);
    const owned = all.filter(isOwnedPlacement);
    const linked = new Set(owned.map((x) => x.source_owned_id));
    const retained = (homeInfo?.owned || []).filter((x) => !linked.has(x.id));
    const bad = pls.filter((x) => x.verdict === "no_fit").length;
    const priceOf = (x) => (prodOf(x.sku) || {}).price_krw;
    const known = pls.map(priceOf).filter((n) => typeof n === "number");
    const sum = known.reduce((a, b) => a + b, 0);
    orderSheet.innerHTML = `
      <div class="order-head"><h2>구매 및 설치 신청</h2><button class="ghost small" id="orderClose">닫기</button></div>
      ${all.length || retained.length ? `<p class="order-sum">새 구매 <b>${pls.length}개</b> · 보유품 <b>${owned.length + retained.length}개 (금액 제외)</b>${bad ? ` · <b class="bad">${bad}개는 지금 자리에 설치하기 어려워요</b>` : ""}</p>
      ${owned.length ? `<ul class="order-owned">${owned.map((x) => `<li>${esc(nameOf(x.sku))} · 보유품 재사용 · 구매 금액 제외</li>`).join("")}</ul>` : ""}
      ${retained.length ? `<ul class="order-owned">${retained.map((x) => `<li>${esc(x.sku ? nameOf(x.sku) : CATEGORY[x.category] || x.category)} · 등록된 보유품 · 구매 금액 제외${!x.place ? " · 위치 미확인" : ""}</li>`).join("")}</ul><p class="hint-sm">기존 위치에 둔 보유품의 설치 조건은 별도 확인해 주세요.</p>` : ""}
      <p class="hint-sm">제품마다 공간 판정과 전원·급배수 판정을 따로 보여 드려요. 눌러서 남은 확인 항목을 볼 수 있어요.</p>
      <div id="ucBox"><p class="hint-sm">연결 조건을 확인하는 중…</p></div>
      <ul class="order-list">${pls.map((x) => { const p = prodOf(x.sku) || { name: x.sku }; return `<li class="${x.verdict === "no_fit" ? "nofit" : ""}">
        <i class="dot" style="background:${esc(x.hex || "#fff")}"></i>
        <span class="nm">${esc(p.name)}<small>${esc(x.sku)}${x.color ? ` · ${esc(x.color)}` : ""}</small></span>
        ${typeof p.price_krw === "number" ? `<b class="order-price">${priceTagHtml(p.price_krw, p.benefit)}</b>` : ""}
        ${x.verdict === "no_fit" ? `<button class="btn small order-fix" data-fix="${esc(x.placement_id)}">자리 옮기기</button>` : ""}
        ${p.source_url && !p.demo_only ? `<a class="btn ghost small" href="${esc(p.source_url)}" target="_blank" rel="noopener">LGE.COM에서 구매</a>` : ""}</li>`; }).join("")}</ul>
      ${!pls.length ? `<p class="order-all"><span>새 구매 합계</span><b>0원</b></p>` : known.length ? `<p class="order-all"><span>${known.length === pls.length ? "새 구매 합계 (판매가)" : "새 구매 확인된 금액 소계"}</span><b>${sum.toLocaleString("ko-KR")}원</b></p>${cartHtml(cartOf(pls.map((x) => ({ sku: x.sku, price: priceOf(x), b: prodOf(x.sku)?.benefit, cat: prodOf(x.sku)?.category })), benefitMeta, payPref), benefitMeta, { full: true })}` : `<p>새 구매 가격 확인 필요</p>`}
      <p class="order-note">구매는 LGE.COM 제품 페이지에서 해요. 공사 여부와 비용은 현장 확인 뒤 정해져요. 지금 있는 가전(보유 가전)은 합계에 넣지 않았어요.</p>
      <div class="order-actions ir-box" id="irBox"></div>`
      : `<p class="order-sum">아직 놓은 제품이 없어요.</p><p class="order-note">왼쪽 목록에서 제품을 골라 3D에 놓으면, 설치할 수 있는 자리인지 검사한 결과와 함께 신청할 수 있어요.</p>`}`;
    orderSheet.hidden = false;
    const ucBox = document.getElementById("ucBox");
    if (ucBox) api(`/api/projects/${pid}/utility-check`).then((chk) => {
      if (!ucBox.isConnected) return;
      ucBox.innerHTML = utilityOrderHtml(chk, nameOf);
      wireUtilityOrder(ucBox, chk, nameOf);
    }).catch((e) => { if (ucBox.isConnected) ucBox.innerHTML = `<p class="hint-sm bad">연결 조건을 못 불러왔어요: ${esc(e.message)}</p>`; });
    // 방문 설치 신청: 놓은 제품과 설치 전 확인 목록을 그대로 기사에게 넘긴다
    const irBox = document.getElementById("irBox");
    if (irBox) installRequestBox(irBox, pid, project, () => refresh(true).then(() => { if (!orderSheet.hidden) openOrder(); }));
    document.getElementById("orderClose").onclick = closeOrder;
    orderSheet.querySelectorAll("[data-fix]").forEach((b) => (b.onclick = () => { closeOrder(); focusPlacement(b.dataset.fix); }));
    // 결제 수단·제휴카드를 바꾸면 신청 창과 오른쪽 합계를 같은 기준으로 다시 그린다
    const repay = (sel) => { openOrder(); renderPlacements(); orderSheet.querySelector(sel)?.focus({ preventScroll: true }); };
    const pm = orderSheet.querySelector("[data-bn-method]"), pa = orderSheet.querySelector("[data-bn-aff]");
    if (pm) pm.onchange = () => { payPref.method = pm.value; repay("[data-bn-method]"); };
    if (pa) pa.onchange = () => { payPref.affiliate = pa.checked; repay("[data-bn-aff]"); };
    document.getElementById("orderClose").focus({ preventScroll: true });
  };
  orderSheet.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.stopPropagation(); closeOrder(); } });
  document.getElementById("orderBtn").onclick = openOrder;
  // ---- 우리 집 정보 · 설비·기존 가전 ----
  const openOnb = guard(async () => {
    const home = homeInfo || await api(`/api/projects/${pid}/home`);
    // 닫히면 다시 읽고(도면 맞추기 차례면 그 창이 뜬다), 아니면 둘러보기 안내
    openOnboarding({ pid, home, catalog, onDone: () => { refresh(true); if (tourLater && !fitPending()) { const t = tourLater; tourLater = null; setTimeout(t, 400); } } });
  });
  document.getElementById("homeBtn").onclick = openOnb;
  document.getElementById("pinBtn").onclick = () => {
    if (!room) return;
    openHomePanel({ pid, room, placements: project.scene_state.placements, onChange: () => refresh(true) });
  };
  document.getElementById("orderMini").onclick = openOrder;

  // 놓은 제품 하나를 골라 3D 시점을 그 자리로 (목록·체크리스트·도면에서 누를 때)
  const focusPlacement = (id) => {
    const x = project.scene_state.placements.find((q) => q.placement_id === id);
    if (!x) return;
    selPl = id; selObj = null; setTab("sel"); draw(); renderInspector(); renderPlacements();
    viewer.lookAt(x.center_xz);
  };
  // 설치 체크: 안 되는 것만, 왜 안 되는지와 어떻게 하면 되는지를 같이. 누르면 그 제품으로 간다
  const FIX = {
    hits_wall: "벽에서 조금 떼거나 '벽에 붙이기'를 눌러 보세요", outside_room: "방 안쪽으로 옮겨 주세요",
    overlaps_object: "가구를 옮기거나 '가구 치우기'로 치워 보세요", overlaps_placement: "다른 제품과 겹쳐요. 한쪽을 옮겨 주세요",
    not_on_wall: "벽이나 가벽 가까이를 누르면 벽에 달려요",
    no_window_wall: "창이 있던 벽으로 옮겨 주세요",
    needs_wall: "벽 가까이 가져가면 착 붙어요",
    surface_overhang: "올려 둔 가구보다 커서 밖으로 나와요. 더 넓은 가구 위나 바닥에 놓아 보세요",
    needs_counter: "인덕션은 주방 하부장이나 아일랜드 위에 놓아야 해요",
    front_blocked: "문을 열 앞 공간이 막혀요. 앞을 비우거나 돌려 보세요", passage_narrow: "지나갈 길이 좁아져요. 벽 쪽으로 붙여 보세요",
    door_blocked: "문 앞을 비우게 옆으로 옮겨 주세요", entry_narrow: "방문보다 제품이 커서 들여오기 어려워요",
    covers_window: "창을 가려요. 창이 없는 벽으로 옮겨 보세요", ceiling_low: "천장보다 높아요. 더 낮은 제품을 골라 보세요",
    clearance_blocked: "옆·뒤 여유가 모자라요. 조금 떼어 주세요", tight: "딱 맞아서 여유가 없어요. 조금 옮겨 보세요",
    dims_unknown: "치수 정보가 없어서 판정을 못 해요",
  };
  const badReasons = (x) => (x.reasons || []).filter((r) => r.verdict === "no_fit");
  // 도면에만 있는 벽 앞: 스캔이 못 본 곳이라 실제 길이를 재야 확정된다 (2026-12-03)
  const onPlanWall = (x) => (x.reasons || []).find((r) => r.code === "plan_only");
  const checkHtml = (pls) => {
    const need = pls.filter((x) => ["conditional", "unknown"].includes(x.verdict) || (x.verdict !== "no_fit" && onPlanWall(x)));
    return need.length ? `<p class="chk-head need"><span class="mk need" aria-hidden="true">!</span><b>확인이 필요한 제품 ${need.length}개</b></p>
      <ul class="chk-list need">${need.map((x) => `<li><button ${onPlanWall(x) ? `data-chk-measure="${esc(onPlanWall(x).ref || "")}" data-chk-pl="${esc(x.placement_id)}"` : `data-chk="${esc(x.placement_id)}"`}>
        <b>${esc(prodOf(x.sku)?.name || x.sku)}</b><span>${esc(onPlanWall(x)?.label || (x.reasons || []).find((r) => r.verdict !== "fit")?.label || LABEL[x.verdict])}</span>
        <em>${onPlanWall(x) ? "스캔하거나 벽을 재면 확정돼요" : "제품을 눌러 확인 항목을 봐 주세요"}</em><i aria-hidden="true">${onPlanWall(x) ? "벽 재기" : "확인하기"} ›</i></button></li>`).join("")}</ul>` : "";
  };
  // 배치 화면의 전원·급배수 연결: 놓거나 옮길 때마다 서버 판정을 다시 받는다 (늦게 온 예전 결과는 버린다)
  let ucSeq = 0;
  const refreshUtilitySide = () => {
    const seq = ++ucSeq;
    api(`/api/projects/${pid}/utility-check`).then((chk) => {
      const box = document.getElementById("ucSide");
      if (seq !== ucSeq || !box) return;
      box.innerHTML = utilitySideHtml(chk, (sku) => prodOf(sku)?.name);
      box.querySelectorAll("[data-uc-pl]").forEach((li) => (li.onclick = () => focusPlacement(li.dataset.ucPl)));
    }).catch(() => { if (seq === ucSeq) document.getElementById("ucSide")?.replaceChildren(); });
  };
  const renderCheck = (pls) => {
    const box = document.getElementById("chkBox");
    if (!pls.length) { box.innerHTML = ""; return; }
    const bad = pls.filter((x) => x.verdict === "no_fit");
    const need = checkHtml(pls);
    box.innerHTML = (!bad.length
      ? (need ? "" : `<p class="chk-ok"><span class="mk" aria-hidden="true">✓</span><span><b>공간 배치 기준을 충족해요</b><small>전원·급배수·반입 조건은 별도 확인해 주세요</small></span></p>`)
      : `<p class="chk-head"><span class="mk bad" aria-hidden="true">✕</span><b>설치하기 어려운 제품 ${bad.length}개</b></p>
        <ul class="chk-list">${bad.map((x) => { const r = badReasons(x)[0]; return `<li><button data-chk="${esc(x.placement_id)}">
          <b>${esc(prodOf(x.sku)?.name || x.sku)}</b><span>${esc(r?.label || "이 자리에는 안 들어가요")}</span>
          <em>${esc(FIX[r?.code] || "다른 자리로 옮겨 보세요")}</em><i aria-hidden="true">찾아가기 ›</i></button></li>`; }).join("")}</ul>`) + need + `<div id="ucSide"></div>`;
    refreshUtilitySide();
    box.querySelectorAll("[data-chk]").forEach((b) => (b.onclick = () => focusPlacement(b.dataset.chk)));
    box.querySelectorAll("[data-chk-measure]").forEach((b) => (b.onclick = () => {
      focusPlacement(b.dataset.chkPl);
      if (!b.dataset.chkMeasure) return;
      setMeasuring(true);
      measureWall(b.dataset.chkMeasure);
    }));
  };
  const renderPlacements = () => {
    const every = project.scene_state.placements, all = lgOnly(every), pls = purchasePlacements(all);
    const linked = new Set(all.map((x) => x.source_owned_id));
    const ownedCount = all.length - pls.length + (homeInfo?.owned || []).filter((x) => !linked.has(x.id)).length;
    document.getElementById("plCount").textContent = every.length;
    document.getElementById("orderMini").hidden = !all.length && !ownedCount;
    renderCheck(all);
    // 신청 버튼 위에 합계를 같이: 놓은 제품이 있어야 버튼이 강조된다
    const price = (x) => familyOf(x.sku)?.variants.find((q) => q.sku === x.sku)?.price_krw;
    const known = pls.map(price).filter((v) => typeof v === "number"), tot = document.getElementById("orderTotal");
    tot.hidden = !all.length && !ownedCount;
    tot.innerHTML = all.length || ownedCount ? `<span>새 구매 ${pls.length}개 · 보유품 ${ownedCount}개 제외</span><b>${!pls.length ? "0원" : known.length ? `${known.reduce((a, b) => a + b, 0).toLocaleString("ko-KR")}원` : "가격 정보 없음"}</b>${known.length < pls.length ? `<small>가격 정보가 없는 ${pls.length - known.length}개는 빼고 더했어요</small>` : ""}`
      + (known.length ? cartHtml(cartOf(pls.map((x) => ({ sku: x.sku, price: price(x), b: familyOf(x.sku)?.variants.find((q) => q.sku === x.sku)?.benefit, cat: prodOf(x.sku)?.category })), benefitMeta, payPref), benefitMeta) : "") : "";
    const ob = document.getElementById("orderBtn");
    ob.classList.toggle("primary", pls.length > 0); ob.classList.toggle("ghost", !pls.length);
    document.getElementById("pls").innerHTML = every.length ? every.map((x) => `
      <li data-sel="${esc(x.placement_id || "")}" class="${x.placement_id === selPl ? "on" : ""}">
        <i class="dot" style="background:${esc(x.hex || "#fff")}"></i><span style="flex:1">${esc(nameOf(x.sku))}${isOwnedPlacement(x) ? " · 보유품 재사용" : ""}</span>${x.verdict !== "no_fit" && onPlanWall(x) ? `<span class="badge conditional">확인 필요</span>` : shownVerdict(x.verdict) === "fit" ? "" : `<span class="badge ${shownVerdict(x.verdict)}">${LABEL[x.verdict]}</span>`}</li>`).join("")
      : `<li class="muted">아직 없어요. 왼쪽에서 가전이나 가구를 골라 3D에 놓아 보세요.</li>`;
    document.querySelectorAll("#pls [data-sel]").forEach((li) => (li.onclick = () => focusPlacement(li.dataset.sel)));
    const gone = project.scene_state.hidden_objects || [];
    if (gone.length) document.getElementById("pls").insertAdjacentHTML("beforeend", `<li class="muted" style="font-size:12px">치운 기존 가구 ${gone.length}개 <span class="spacer"></span><button class="small ghost" id="restore">모두 되돌리기</button></li>`);
    const walls = project.scene_state.hidden_walls || [];
    if (walls.length) document.getElementById("pls").insertAdjacentHTML("beforeend", `<li class="muted" style="font-size:12px">철거한 벽 ${walls.length}개 <span class="spacer"></span><button class="small ghost" id="wallBack">모두 다시 세우기</button></li>`);
    const wins = project.scene_state.hidden_openings || [];
    if (wins.length) document.getElementById("pls").insertAdjacentHTML("beforeend", `<li class="muted" style="font-size:12px">없앤 창문 ${wins.length}개 <span class="spacer"></span><button class="small ghost" id="winBack">모두 되돌리기</button></li>`);
    const nb = document.getElementById("winBack");
    if (nb) nb.onclick = guard(async () => { for (const w of wins) await put(`/api/projects/${pid}/openings/${w}/hidden`, { hidden: false }); await refresh(true); });
    const wb = document.getElementById("wallBack");
    if (wb) wb.onclick = guard(async () => { for (const w of walls) await put(`/api/projects/${pid}/walls/${w}/hidden`, { hidden: false }); await refresh(true); });
    const rb = document.getElementById("restore");
    if (rb) rb.onclick = guard(async () => { await put(`/api/projects/${pid}/objects/hidden`, { hidden: false }); await refresh(true); });
    const furnEl = document.getElementById("furn");
    if (!furnEl) return; // 화면을 떠난 뒤 늦게 온 응답
    furnEl.hidden = room.objects.length === 0;
    drawFurnX();
  };
  // 실사로 보기: 지금 3D 시점 + LG 제품 마스크 → 서버의 이미지 AI가 벽·바닥·빛만 사진처럼 (제품은 3D 그대로)
  const showShot = (url, cap) => {
    const img = document.getElementById("renderImg");
    img.src = url;
    document.getElementById("renderSave").href = url;
    document.getElementById("renderCap").textContent = cap;
    document.getElementById("renderBox").hidden = false;
  };
  const takeShot = () => {
    viewer.cancelHold(); armed = null; ghost(null);
    const keepSel = selPl; selPl = null; draw(); // 고른 표시 없이 찍는다
    const shot = { ...viewer.snapshot(), camera: viewer.cameraPose() };
    // 실사도 채광과 같은 해로: 집 방향을 알면 채광 시간 바의 날짜·시각을 보낸다 (안 켰으면 오늘 정오 무렵)
    if (project.site?.north_deg != null) shot.daylight = { date: simState.date, time: simState.time };
    selPl = keepSel; draw();
    return shot;
  };
  document.getElementById("render").onclick = guard(async (e) => {
    const b = e.currentTarget;
    if (walking) { // 걸어 보는 중: 들르는 곳마다 실사로 바뀌는 둘러보기를 켜고 끈다
      setPhotoOn(!photoOn);
      if (photoOn && !viewer.walkInfo().gliding) { // 들르는 곳이 아니면 가장 가까운 곳으로 가서 보여 준다
        const here = herePos();
        let near = 0;
        stops.forEach((x, i) => { if (Math.hypot(x.pos[0] - here[0], x.pos[1] - here[1]) < Math.hypot(stops[near].pos[0] - here[0], stops[near].pos[1] - here[1])) near = i; });
        goStop(near);
      }
      return;
    }
    const shot = takeShot();
    const label = b.querySelector("span");
    b.disabled = true; b.classList.add("busy"); label.textContent = "만드는 중";
    const waitEl = document.getElementById("renderWait"); // 잠깐 뜨는 알림 대신 끝날 때까지 화면에 남긴다
    waitEl.hidden = false;
    try {
      const r = await post(`/api/projects/${pid}/photoreal`, shot);
      showShot(apiUrl(r.url), r.model === "blender" ? "지금 집과 놓은 제품을 치수 그대로 빛을 계산해 그린 이미지예요."
        : "AI가 만든 참고 이미지예요. LG 제품은 실제 제품 사진을 보고 그렸고 치수·색은 그대로예요.");
    } catch (err) {
      if (err.status !== 503 && err.status !== 429) throw err;
      toast(err.message, true);
    } finally { waitEl.hidden = true; b.disabled = false; b.classList.remove("busy"); label.textContent = "실사"; }
  });
  document.getElementById("renderClose").onclick = () => (document.getElementById("renderBox").hidden = true);

  // ---- 벽지·바닥: 색깔만 고른다 (왼쪽 ‘벽지·바닥’ 탭). 상표·품명은 보여 주지 않는다 ----
  function renderFinishes() {
    if (libTab !== "finish") return;
    const box = document.getElementById("decorLib");
    if (paintRoom && !ROOMS.rooms.some((r) => r.room_id === paintRoom)) paintRoom = null; // 벽을 헐어 방이 바뀌었다
    const many = ROOMS.rooms.length > 1, painted = roomFin();
    // 칠할 곳: 집 전체 / 방 하나. 방 칩에는 그 방 벽지 색을 작게 보여 준다
    const where = many ? `<div class="room-pick" role="radiogroup" aria-label="칠할 곳">
        <button class="chip${paintRoom ? "" : " on"}" data-room="" role="radio" aria-checked="${!paintRoom}">집 전체</button>
        ${ROOMS.rooms.map((r) => { const on = r.room_id === paintRoom, tone = painted[r.room_id]?.tone; return `<button class="chip${on ? " on" : ""}" data-room="${esc(r.room_id)}" role="radio" aria-checked="${on}">${tone ? `<i class="room-dot" style="background:${esc(tone)}"></i>` : ""}${esc(r.name)}</button>`; }).join("")}
      </div><p class="room-tip">${paintRoom ? `${esc(ROOMS.rooms.find((r) => r.room_id === paintRoom).name)} 벽만 칠해요` : "3D에서 방을 눌러도 골라져요"}</p>` : "";
    box.innerHTML = FIN_KIND.map(([kind, title]) => `<section class="dsec"><h3>${title}</h3>${kind === "wall" ? where : ""}
      <div class="fin-sws" role="radiogroup" aria-label="${title} 색깔">${FIN.filter((f) => f.kind === kind).flatMap((f) => f.tones.map((t) => finChip(f, t))).join("")}</div></section>`).join("");
    box.querySelectorAll("[data-room]").forEach((b) => (b.onclick = () => pickPaintRoom(b.dataset.room || null)));
    box.querySelectorAll("[data-fin]").forEach((b) => (b.onclick = guard(async () => {
      const f = finById(b.dataset.fin), rid = f.kind === "wall" ? paintRoom : null;
      await post(`/api/projects/${pid}/finishes`, { finish_id: f.id, tone: b.dataset.tone, ...(rid ? { room_id: rid } : {}) });
      const name = rid && ROOMS.rooms.find((r) => r.room_id === rid)?.name;
      toast(f.kind !== "wall" ? "바닥 색을 바꿨어요" : name ? `${name} 벽지 색을 바꿨어요` : many ? "집 전체 벽지 색을 바꿨어요" : "벽지 색을 바꿨어요");
      await refresh(true);
    })));
    markPaintRoom();
  }
  const pickPaintRoom = (rid) => {
    paintRoom = rid;
    renderFinishes();
    const r = ROOMS.rooms.find((q) => q.room_id === rid);
    if (r) viewer.lookAt([r.polygon.reduce((a, p) => a + p[0], 0) / r.polygon.length, r.polygon.reduce((a, p) => a + p[1], 0) / r.polygon.length]);
  };
  const AI_EX = ["따뜻한 오크 마루에 회벽 느낌", "대리석 바닥에 호텔처럼 차분하게", "밝은 화이트 미니멀", "린넨 느낌 벽에 그린 포인트", "어둡고 시크한 모던"];

  // ---- LG 봇: 구석의 도우미. 누르면 말로 꾸미기 대화창 ----
  const bot = document.getElementById("bot"), botBtn = document.getElementById("botBtn"), botLog = document.getElementById("botLog");
  const botForm = document.getElementById("botForm"), botIn = document.getElementById("botIn");
  const say = (who, html) => {
    botLog.insertAdjacentHTML("beforeend", `<div class="msg ${who}">${html}</div>`);
    botLog.scrollTop = botLog.scrollHeight;
    return botLog.lastElementChild;
  };
  // ---- 하우니로 주방 만들기 (kitchenplan.js): 미리 보기는 화면에만, '이 안 적용'해야 저장 ----
  let kitReal = null; // 미리 보기 전 장면
  const kitBar = document.getElementById("kitBar");
  const kit = kitchenFlow({
    pid, api, say, log: botLog, toast,
    thumb: (sku) => familyOf(sku)?.variants.find((v) => v.sku === sku)?.thumb || null,
    preview: (ss) => { if (!kitReal) kitReal = project.scene_state; selPl = null; selObj = null; multi = new Set(); project.scene_state = ss; viewer.setHomeMarks(homeMarks(homeInfo, ss.placements)); studio.classList.add("kit-on"); draw(); renderInspector(); },
    restore: () => { if (kitReal) project.scene_state = kitReal; kitReal = null; viewer.setHomeMarks(homeMarks(homeInfo, project.scene_state.placements)); studio.classList.remove("kit-on"); draw(); },
    applied: async () => { kitReal = null; studio.classList.remove("kit-on"); await refresh(true); },
    openRun: (start) => openRun(start),
    closeBot: () => openBot(false), openBot: () => openBot(true), bar: kitBar,
    look: (wid) => { const w = room?.walls.find((q) => q.wall_id === wid); if (w) viewer.lookAt([(w.start[0] + w.end[0]) / 2, (w.start[1] + w.end[1]) / 2]); },
  });
  kitBar.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.stopPropagation(); kit.cancel(); } });
  window.__lgbKit = () => ({ previewing: kit.previewing(), real: !!kitReal });
  let botClosed = null; // 대화창을 닫았을 때 할 일 (못 건넨 제안 띄우기)
  const openBot = (open) => {
    bot.classList.toggle("open", open);
    botBtn.setAttribute("aria-expanded", open);
    document.getElementById("botPanel").hidden = !open;
    if (open) { botIn.focus(); bot.classList.remove("nudge"); document.getElementById("botHint").hidden = true; }
    else botClosed?.();
  };
  botBtn.onclick = () => openBot(!bot.classList.contains("open"));
  document.getElementById("botClose").onclick = () => { openBot(false); botBtn.focus(); };
  bot.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.stopPropagation(); openBot(false); botBtn.focus(); } });
  // 하우니가 해 주는 세 가지를 바로 누를 수 있게: 배치 추천 · 내게 맞는 가전 · 더하면 좋은 것
  document.getElementById("botEx").innerHTML = `<button class="chip" data-act="kitchen">하우니로 주방 만들기</button><button class="chip" data-say="호텔 같은 침실로 꾸며 줘">배치 추천</button>
    <button class="chip" data-act="persona">내게 맞는 가전</button><button class="chip" data-act="addons">뭘 더할까?</button>`;
  document.querySelectorAll("[data-say]").forEach((b) => (b.onclick = () => { botIn.value = b.dataset.say; botForm.requestSubmit(); }));
  const DOTS = `<span class="dots" aria-label="생각하는 중"><i></i><i></i><i></i></span>`;
  // 추천 배치 미리보기: 조합을 놓았을 때의 모습을 3D에서 한 장 찍는다 (화면은 그대로)
  const shootCombo = (cb) => viewer.previewShot(
    [...project.scene_state.placements.filter((x) => !x.combo), ...cb.items.map((it, i) => ({ ...it, placement_id: `pv-${cb.combo_id}-${i}`, verdict: "fit" }))],
    cb.items.map((it) => it.center_xz), { wall: cb.finishes?.wall?.tone, floor: cb.finishes?.floor?.tone });
  let lastCombos = null; // 방금 보여 준 조합 카드 묶음 ("2번"이라고 말로 골라도 되게)
  const showCombos = (box, d) => {
    box.innerHTML = `<p>${esc(d.message)}</p>${comboCardsHtml(d)}`;
    bindComboCards(box, pid, () => refresh(true), { combos: d.combos, shoot: shootCombo });
    if (d.combos?.length) lastCombos = box;
  };
  // ---- 더하면 좋은 것: 꾸며 놓은 집을 보고 하우니가 먼저 권한다 ----
  const hint = document.getElementById("botHint");
  let addonItems = [], addonKey = "", addonTimer = 0, hintFor = null, waiting = null; // waiting = 대화창이 열려 있어 아직 못 건넨 말
  const passed = new Set(); // 이번에 닫은 제안은 다시 띄우지 않는다
  const addonThumb = (it) => (it.kind === "decor" ? `img/decor/${it.sku.slice(6)}.webp` : familyOf(it.sku)?.variants.find((v) => v.sku === it.sku)?.thumb || null);
  const showHint = (it) => {
    hintFor = it?.id || null;
    hint.hidden = !it;
    if (it) hint.querySelector("span").textContent = it.text;
  };
  const showAddons = (box, items) => {
    if (!items.length) { box.innerHTML = `<p>${project.scene_state.placements.length ? "지금은 더 권할 게 없어요. 잘 꾸미셨어요!" : "가구나 가전을 먼저 놓아 보세요. 놓인 것을 보고 어울리는 것을 권해 드릴게요."}</p>`; return; }
    box.innerHTML = `<p>지금 꾸민 집에는 이걸 더하면 좋아요.</p>${addonsHtml(items, addonThumb)}`;
    box.querySelectorAll("[data-addon]").forEach((b) => (b.onclick = guard(async () => {
      b.disabled = true; b.textContent = "놓는 중…";
      try {
        const r = await post(`/api/projects/${pid}/addons/${b.dataset.addon}/apply`, {});
        r.added.forEach((id) => remember({ kind: "remove", id }));
        b.textContent = "더했어요";
        toast(`${r.addon.name}${eul(r.addon.name)} 더했어요`);
        addonKey = "";
        await refresh(true);
        const at = project.scene_state.placements.find((x) => x.placement_id === r.added[0]);
        if (at) viewer.lookAt(at.center_xz);
      } catch (err) { b.disabled = false; b.textContent = "더하기"; throw err; }
    })));
  };
  const checkAddons = () => {
    const key = JSON.stringify(project.scene_state.placements.map((x) => [x.placement_id, x.sku]));
    if (key === addonKey) return;
    const first = !addonKey;
    addonKey = key;
    clearTimeout(addonTimer);
    addonTimer = setTimeout(async () => {
      try { addonItems = (await api(`/api/projects/${pid}/addons`)).items; } catch { return; }
      const top = addonItems.find((it) => !passed.has(it.id));
      // 처음 열었을 때는 조용히 있고, 무언가 놓거나 뺀 뒤에만 말을 건다
      waiting = !first && top ? top : null;
      showHint(bot.classList.contains("open") ? null : waiting);
    }, 1500);
  };
  botClosed = () => { if (waiting && !passed.has(waiting.id) && addonItems.some((it) => it.id === waiting.id)) showHint(waiting); };
  hint.querySelector("[data-open]").onclick = () => {
    showHint(null); waiting = null;
    openBot(true);
    showAddons(say("hb", ""), addonItems);
  };
  hint.querySelector("[data-pass]").onclick = () => { if (hintFor) passed.add(hintFor); waiting = null; showHint(null); };
  document.querySelectorAll("#botEx [data-act]").forEach((b) => (b.onclick = async () => {
    if (b.dataset.act === "kitchen") {
      await kit.start();
    } else if (b.dataset.act === "persona") {
      const box = say("hb", personaHtml());
      bindPersona(box, (text, budget) => ask(text, null, budget ? { budget } : {}));
    } else {
      const box = say("hb", DOTS);
      try { addonItems = (await api(`/api/projects/${pid}/addons`)).items; showAddons(box, addonItems); }
      catch { box.innerHTML = `<p>앗, 지금은 못 살펴봤어요. 잠시 뒤 다시 눌러 주세요.</p>`; }
    }
    botLog.scrollTop = botLog.scrollHeight;
  }));
  // 사진 한 장으로 꾸미기: 긴 변 1024px JPEG로 줄여서 보낸다 (서버는 AI에 한 번 보내고 버린다)
  const PHOTO_MAX = 1024, PHOTO_TYPES = ["image/jpeg", "image/png", "image/webp"];
  let botPhoto = null; // data URL
  const photoPrev = document.getElementById("botPhotoPrev"), photoIn = document.getElementById("botPhoto");
  const setPhoto = (url) => {
    botPhoto = url;
    photoPrev.hidden = !url;
    photoPrev.innerHTML = url ? `<img src="${url}" alt="붙인 사진"><span>이 사진 느낌으로 꾸며 볼게요</span><button type="button" class="bot-x" id="botPhotoX" aria-label="사진 빼기">×</button>` : "";
    if (url) document.getElementById("botPhotoX").onclick = () => { setPhoto(null); botIn.focus(); };
    botIn.placeholder = url ? "더 하고 싶은 말 (없어도 돼요)" : "예) 호텔 같은 침실, 가전은 300만 원 안";
  };
  const shrinkPhoto = async (file) => {
    if (!PHOTO_TYPES.includes(file.type)) throw new Error("jpg, png, webp 사진만 붙일 수 있어요");
    if (file.size > 20 * 1024 * 1024) throw new Error("사진이 너무 커요 (20MB 안)");
    const bmp = await createImageBitmap(file);
    const k = Math.min(1, PHOTO_MAX / Math.max(bmp.width, bmp.height));
    const cv = document.createElement("canvas");
    cv.width = Math.round(bmp.width * k); cv.height = Math.round(bmp.height * k);
    cv.getContext("2d").drawImage(bmp, 0, 0, cv.width, cv.height);
    bmp.close?.();
    return cv.toDataURL("image/jpeg", 0.85);
  };
  const takePhoto = async (file) => {
    if (!file) return;
    try { setPhoto(await shrinkPhoto(file)); botIn.focus(); } catch (err) { toast(err.message || "사진을 못 읽었어요", true); }
  };
  photoIn.onchange = () => { takePhoto(photoIn.files[0]); photoIn.value = ""; };
  botIn.addEventListener("paste", (e) => { const f = [...(e.clipboardData?.files || [])].find((x) => x.type.startsWith("image/")); if (f) { e.preventDefault(); takePhoto(f); } });
  document.getElementById("botPanel").addEventListener("dragover", (e) => e.preventDefault());
  document.getElementById("botPanel").addEventListener("drop", (e) => { const f = e.dataTransfer?.files?.[0]; if (f) { e.preventDefault(); takePhoto(f); } });
  botForm.onsubmit = (e) => {
    e.preventDefault();
    const prompt = botIn.value.trim(), image = botPhoto;
    if ((!prompt && !image) || botForm.dataset.busy) return;
    botIn.value = ""; setPhoto(null);
    // "2번", "2번으로 해 줘": 방금 보여 준 조합 가운데 그 번호를 바로 놓는다
    const no = !image && prompt.match(/^([1-3])\s*번?(\s*(으로|로))?(\s*(해|꾸며|놓아|배치)\S*(\s*(줘|주세요))?)?$/);
    const pickBtn = no && lastCombos?.querySelector(`[data-no="${no[1]}"]`);
    if (pickBtn) { say("me", esc(prompt)); pickBtn.click(); say("hb", `<p>${no[1]}번 배치로 놓을게요.</p>`); return; }
    // 주방 만들기 중 모델·품목 이야기: 카드로 고른 것과 같은 상태로 (서버가 말 → 고른 상태로만 바꾼다)
    if (!image && kit.active() && kitchenTalk(prompt)) {
      say("me", esc(prompt));
      kit.say(prompt).catch((err) => say("hb", `<p>${esc(err.message || "잠시 뒤 다시 말해 주세요")}</p>`));
      return;
    }
    ask(prompt, image);
  };
  const ask = async (prompt, image = null, extra = {}) => {
    if (botForm.dataset.busy) return;
    botForm.dataset.busy = "1"; bot.classList.add("thinking");
    say("me", `${image ? `<img class="msg-photo" src="${image}" alt="붙인 사진">` : ""}${prompt ? esc(prompt) : ""}`);
    const wait = say("hb", DOTS);
    try {
      // 하우니: 꾸미기·분위기를 말하거나 사진을 붙이면 조합, 제품만 물으면 이 집에 맞는 하나 + 대안 (서버가 계산)
      const d = await post(`/api/projects/${pid}/assist`, { prompt, ...(image ? { image } : {}), ...extra });
      if (d.type === "message") {
        wait.innerHTML = `<p>${esc(d.message)}</p>`;
      } else if (d.type === "combos") {
        showCombos(wait, d);
      } else if (d.type === "life") {
        // 생활 이야기: 가전마다 하나 + 한 줄 이유(LGE.COM 구매 가이드 기준) → 넣어 보기, 이어서 배치 추천
        const row = (it) => `<li class="best"><span class="ph">${it.thumb ? `<img src="${esc(it.thumb)}" alt="" loading="lazy">` : ""}</span>
          <span class="nm"><b>${esc(it.family_name || it.product.name)}</b>${it.product.price_krw ? `<small>${priceTagHtml(it.product.price_krw, prodOf(it.product.sku)?.benefit)}</small>` : ""}
          <small>${esc(it.need.why)}${it.need.source_url ? ` · <a href="${esc(it.need.source_url)}" target="_blank" rel="noopener">LGE.COM 기준</a>` : ""}</small></span>
          <button class="small primary" data-try="${esc(it.product.sku)}">넣어 보기</button></li>`;
        wait.innerHTML = `<p>${esc(d.message)}</p>${d.items.length ? `<ul class="bot-prods">${d.items.map(row).join("")}</ul>` : ""}
          ${d.extras?.length ? `<p class="bot-sub">함께 보면 좋은 가전</p><ul class="bot-prods">${d.extras.map(row).join("")}</ul>` : ""}
          ${d.items.length ? `<div class="chips"><button class="chip" data-life-combo>이 가전으로 배치 추천 받기</button></div>` : ""}`;
        wait.querySelectorAll("[data-try]").forEach((b) => (b.onclick = () => {
          const sku = b.dataset.try;
          if (!prodOf(sku)) return;
          openBot(false);
          if (walking) setWalking(false);
          arm(sku);
        }));
        const more = wait.querySelector("[data-life-combo]");
        if (more) more.onclick = async () => {
          more.disabled = true;
          const w2 = say("hb", `<span class="dots" aria-label="생각하는 중"><i></i><i></i><i></i></span>`);
          try {
            const c = await post(`/api/projects/${pid}/assist`, { prompt, categories: d.categories, life: d.life, ...(d.budget ? { budget: d.budget } : {}) });
            showCombos(w2, c);
          } catch { w2.innerHTML = `<p>앗, 지금은 배치를 못 만들었어요. 잠시 뒤 다시 눌러 주세요.</p>`; more.disabled = false; }
          botLog.scrollTop = botLog.scrollHeight;
        };
      } else {
        const [best, ...alt] = d.items || [];
        const row = (it, big) => `<li class="${big ? "best" : ""}"><span class="ph">${it.thumb ? `<img src="${esc(it.thumb)}" alt="" loading="lazy">` : ""}</span>
          <span class="nm"><b>${esc(it.family_name || it.product.name)}</b>${it.product.price_krw ? `<small>${priceTagHtml(it.product.price_krw, prodOf(it.product.sku)?.benefit)}</small>` : ""}
          ${big && it.reasons?.length ? `<small>${esc(it.reasons.slice(0, 2).join(" · "))}</small>` : ""}</span>
          <button class="small ${big ? "primary" : "ghost"}" data-try="${esc(it.product.sku)}">넣어 보기</button></li>`;
        wait.innerHTML = `<p>${esc(d.message)}</p>${best ? `<ul class="bot-prods">${row(best, true)}${alt.map((it) => row(it, false)).join("")}</ul>` : ""}`;
        wait.querySelectorAll("[data-try]").forEach((b) => (b.onclick = () => {
          const sku = b.dataset.try;
          if (!prodOf(sku)) return;
          openBot(false);
          if (walking) setWalking(false);
          arm(sku);
        }));
      }
    } catch (err) {
      wait.innerHTML = `<p>앗, 지금은 해석이 안 됐어요. 잠시 뒤 다시 말해 주세요.</p>`;
    } finally { delete botForm.dataset.busy; bot.classList.remove("thinking"); botLog.scrollTop = botLog.scrollHeight; }
  };
  mountComboPop(pid, () => refresh(true), shootCombo);
  if (!saved.botSeen) { bot.classList.add("nudge"); saveUiState(pid, { botSeen: true }); }
  // 첫 화면의 '하우니로 시작': 직접 놓지 않고 하우니와 주방을 만든다 (주소에서 start를 지워 새로 고침해도 다시 열리지 않게)
  const startQ = new URLSearchParams(location.hash.split("?")[1] || "");
  if (startQ.get("start") === "hauni") {
    startQ.delete("start");
    history.replaceState(null, "", `${location.hash.split("?")[0]}${startQ.size ? `?${startQ}` : ""}`);
    openBot(true);
    kit.start();
  }
  api("/api/finishes").then((r) => { FIN = r.finishes; renderFinishes(); lastSceneKey = null; refresh(true).catch(() => {}); }).catch(() => {});

  const draw = () => {
    syncOutlines();
    if (!project || !room) return; // 집을 다 받기 전에 3D를 누른 경우
    pv = planView(svg, room, { zones, placements: project.scene_state.placements, hidden: project.scene_state.hidden_objects, hiddenOpenings: project.scene_state.hidden_openings,
      selectedPl: selPl, selectedMany: multi.size >= 2 ? [...multi] : [], selectedObj: selObj, overlay, northDeg: simOn("daylight") ? project.site?.north_deg ?? 0 : null, hoodCandidates: hoodCands() });
    drawDraft();
    svg.insertAdjacentHTML("beforeend", `<g id="stopDots"></g><defs><radialGradient id="camFade" gradientUnits="userSpaceOnUse" cx="0" cy="0" r="1"><stop offset="0" stop-color="#a50034" stop-opacity=".5"/><stop offset=".55" stop-color="#a50034" stop-opacity=".2"/><stop offset="1" stop-color="#a50034" stop-opacity="0"/></radialGradient></defs><polygon class="cam-mark" id="camMark" points="0,0 0,0 0,0" style="fill:url(#camFade);stroke:none"/><circle class="cam-dot" id="camDot" r="${pv.sw(5)}"/>`);
    drawStopDots();
    if (!drag3d) viewer.setPlacements(project.scene_state.placements, selPl);
    viewer.setAssembly(project.scene_state.kitchen_assembly || null, project.scene_state.placements);
    viewer.setHoodCandidates(drag3d ? [] : hoodCands());
    syncBanner();
    syncDoors();
    syncNeed();
  };
  // ---- 인덕션과 후드 (docs/specs/cooktop-hood.md): 후보는 미리 보기만, '후드 추가'를 눌러야 놓인다 ----
  const CAND_KEY = "lgb.hoodcand.hide";
  let hideCand = false;
  try { hideCand = localStorage.getItem(CAND_KEY) === "1"; } catch { /* 저장소를 못 쓰면 켠 채로 */ }
  const cookPlans = () => Object.values(project?.scene_state.cooktops || {});
  const hoodCands = () => (hideCand ? [] : cookPlans().filter((c) => c.candidate?.state === "ok").map((c) => ({ id: c.cooktop_id, ...c.candidate })));
  const syncBanner = () => {
    const el = document.getElementById("needBanner");
    const miss = cookPlans().find((c) => c.review.banner);
    el.hidden = !miss || walking;
    if (miss) { el.textContent = miss.review.banner; el.onclick = () => focusPlacement(miss.cooktop_id); el.title = "후드가 필요한 인덕션 보기"; }
  };
  const hoodOpen = new Set(); // 펼쳐 둔 칸 (다시 그려도 그대로)
  const renderHoodCard = (box, x, plan) => {
    studio.classList.add("cab-sel");
    box.querySelector(".insp-photo")?.classList.add("slim"); // 카드가 길어서 사진은 낮게
    const scroller = box.closest(".side-body"), keep = scroller && scroller.dataset.cook === x.placement_id ? scroller.scrollTop : 0;
    box.insertAdjacentHTML("beforeend", hoodCardHtml(plan, { hidden: hideCand }));
    box.querySelectorAll(".hc-sec").forEach((d) => {
      d.open = hoodOpen.has(d.dataset.sec);
      d.addEventListener("toggle", () => { if (d.open) hoodOpen.add(d.dataset.sec); else hoodOpen.delete(d.dataset.sec); });
    });
    const cook = `projects/${pid}/cooktops/${x.placement_id}`;
    wireHoodCard(box, plan, {
      patch: (body) => cabCall(() => api(`/api/${cook}/install`, { method: "PATCH", body: JSON.stringify(body) })),
      add: (use) => cabCall(() => post(`/api/${cook}/hood`, use ? { use } : {}), use ? "이 후드를 인덕션의 후드로 정했어요" : "후드를 놓았어요"),
      hide: () => { hideCand = !hideCand; try { localStorage.setItem(CAND_KEY, hideCand ? "1" : "0"); } catch { /* 이번만 적용 */ } draw(); renderInspector(); },
      look: (id) => focusPlacement(id),
    });
    if (scroller) { scroller.scrollTop = keep; scroller.dataset.cook = x.placement_id; }
  };
  // 맞춤장 안 가전의 문 열림 3D 근사 검사 (3°마다). 걸리면 3D에 빨간 문짝, 고른 장이면 열린 모습도 옅게
  const syncDoors = () => {
    doorReports.clear();
    const pls = project.scene_state.placements, warn = [];
    const hidden = { walls: project.scene_state.hidden_walls || [], objects: project.scene_state.hidden_objects || [] };
    for (const cab of pls) {
      if (!cab.cab) continue;
      const app = pls.find((q) => q.in_cab === cab.placement_id);
      const r = app && doorReport({ cab, app, product: prodOf(app.sku), placements: pls, room, hidden });
      if (!r) continue;
      doorReports.set(cab.placement_id, r);
      warn.push(...r.warn);
      if (cab.placement_id === selPl && r.clear) warn.push(...r.show);
    }
    viewer.setDoorWarn(warn);
  };
  // 고른 제품이 차지하는 공간(본체 + 문 여는 공간)을 3D 바닥에 표시. 판정과 같은 계산(pose-check)을 그대로 쓴다
  let needKey = "";
  const syncNeed = async () => {
    const x = project.scene_state.placements.find((q) => q.placement_id === selPl);
    const key = x ? `${x.placement_id}|${x.sku}|${x.center_xz}|${x.yaw_rad}|${x.base_m || 0}|${x.size_m}|${project.scene_state.placements.length}` : "";
    if (key === needKey) return;
    needKey = key;
    document.getElementById("needTag").hidden = true;
    if (!x) { viewer.setNeed(null); showGaps(null); return; }
    try {
      const r = await post(`/api/projects/${pid}/pose-check`, { sku: x.sku, center_xz: x.center_xz, yaw_rad: x.yaw_rad, snap: false, placement_id: x.placement_id, size_m: x.size_m });
      if (needKey !== key) return;
      showGaps(r);
      // 가구·소품은 문 열 공간이 없으니 필요 공간 점선은 없다 (본체와 같아서 겹쳐 보이기만 한다)
      if (x.kind === "decor") { viewer.setNeed(null); return; }
      viewer.setNeed(r.required, r.base_m || 0);
      document.getElementById("needTag").hidden = true; // 점선 범례 글은 띄우지 않는다 (화면을 가볍게)
    } catch { viewer.setNeed(null); }
  };
  const overlays = { wifi: "", flow: "" }, planOnly = { wifi: "", flow: "" };
  // plan: 평면도에만 그릴 것 (3D 바닥에는 따로 그리는 와이파이 히트맵)
  const setOverlay = (key, html, plan = "") => {
    overlays[key] = html; planOnly[key] = plan;
    html = overlays.wifi + overlays.flow;
    overlay = planOnly.wifi + html;
    const g = document.getElementById("overlay");
    if (g) g.innerHTML = overlay;
    viewer.setOverlay(html, svg.getAttribute("viewBox")?.split(" ").map(Number));
  };

  // ---- 살아 보기: 채광 ----
  // 하루 해 경로(5분 간격)를 한 번 받아 두고 그 사이를 이어서 쓴다: 시간을 움직여도 서버를 기다리지 않고 바로, 끊김 없이
  let sunPath = { key: null, pts: null };
  const toMin = (t) => { const [h, m] = t.split(":").map(Number); return h * 60 + m; };
  const hhmm = (v) => `${String(Math.floor(v / 60)).padStart(2, "0")}:${String(Math.floor(v % 60)).padStart(2, "0")}`;
  let simMin = toMin(simState.time);
  const timeKo = (v) => { const h = Math.floor(v / 60), m = Math.floor(v % 60); return `${h < 12 ? "오전" : "오후"} ${h % 12 || 12}:${String(m).padStart(2, "0")}`; };
  // 시간 바는 해가 떠 있는 동안만 (해 뜰 때 ~ 질 때). 경로를 아직 못 받았으면 6시 ~ 19시
  const dayRange = () => {
    const up = (sunPath.pts || []).filter((q) => q.altitude_deg > 0).map((q) => q.minute);
    return up.length ? [Math.ceil(Math.min(...up) / 10) * 10, Math.floor(Math.max(...up) / 10) * 10] : [360, 1140];
  };
  const hexRgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
  const sunAt = (min) => {
    const pts = sunPath.pts;
    if (!pts?.length) return null;
    const step = pts[1].minute - pts[0].minute;
    const f = Math.max(0, Math.min(pts.length - 1, (min - pts[0].minute) / step));
    const i = Math.min(pts.length - 2, Math.floor(f)), t = f - i, a = pts[i], b = pts[i + 1];
    const mix = (x, y) => x + (y - x) * t;
    const dir = a.direction.map((v, k) => mix(v, b.direction[k]));
    const n = Math.hypot(...dir) || 1;
    const [ra, ga, ba] = hexRgb(a.color), [rb, gb, bb] = hexRgb(b.color);
    const alt = mix(a.altitude_deg, b.altitude_deg);
    let daz = b.azimuth_deg - a.azimuth_deg; if (daz > 180) daz -= 360; if (daz < -180) daz += 360;
    return { direction: dir.map((v) => v / n), up: alt > 0, altitude_deg: alt, azimuth_deg: (a.azimuth_deg + daz * t + 360) % 360,
      color: "#" + [mix(ra, rb), mix(ga, gb), mix(ba, bb)].map((v) => Math.round(v).toString(16).padStart(2, "0")).join(""),
      kelvin: Math.round(mix(a.kelvin, b.kelvin)), intensity: mix(a.intensity, b.intensity), sky: mix(a.sky, b.sky) };
  };
  let addrTyped = null; // 주소 칸에는 적은 말을 그대로 둔다 (찾은 곳의 긴 지도 이름으로 바꾸지 않는다)
  const runDaylight = async () => {
    const box = resOf("daylight");
    if (!box) return;
    if (project.site?.north_deg == null) { viewer.setSun(null); box.innerHTML = `<p class="sim-line">창이 없는 방이라 방향을 알 수 없어요. 주소를 넣으면 건물 방향으로 알려 드려요.</p>`; return; }
    const pathKey = JSON.stringify([simState.date, project.site]);
    const needPath = sunPath.key !== pathKey;
    const d = await api(`/api/projects/${pid}/sim/daylight?date=${simState.date}&time=${simState.time}&heatmap=false&path=${needPath}`);
    if (!simOn("daylight") || !box.isConnected) return;
    if (needPath && d.path) sunPath = { key: pathKey, pts: d.path };
    // 3D: 그 시각 해 방향·색·세기로 비추고 창으로 볕이 든다
    const [lo, hi] = dayRange();
    simMin = Math.max(lo, Math.min(hi, simMin)); simState.time = hhmm(simMin);
    viewer.setSun(sunAt(simMin) || d.sun);
    const main = (d.facings || [])[0];
    // 적은 곳을 지도에서 못 찾아 동네까지만 찾았으면 어디 기준인지 한 줄로 알려 준다
    const near = project.site?.approx ? `<p class="sim-line">${esc(project.site.area || String(project.site.address || "").split(",")[0])} 근처 기준이에요</p>` : "";
    // 향 한 줄 아래에 시간 바: 끌면 그 시각의 볕으로 바로 바뀐다
    box.innerHTML = (!main ? "" : project.site?.address ? `<p class="facing"><b>${esc(main.label)}</b> 집이에요</p>`
      : `<p class="facing guess">주소를 넣으면 실제 방향으로 맞춰요. 지금은 큰 창이 남쪽이라고 봤어요.</p>`) + near + `
      <div class="time-bar"><span class="tb-end">${timeKo(lo)}</span>
        <input type="range" id="sunTime" min="${lo}" max="${hi}" step="10" value="${Math.round(simMin / 10) * 10}" aria-label="시각" aria-valuetext="${timeKo(simMin)}">
        <span class="tb-end">${timeKo(hi)}</span><b class="tb-now" id="sunNow">${timeKo(simMin)}</b></div>`;
    const bar = document.getElementById("sunTime");
    const paint = () => bar.style.setProperty("--p", `${((bar.value - lo) / Math.max(1, hi - lo)) * 100}%`);
    paint();
    bar.oninput = () => {
      simMin = +bar.value; simState.time = hhmm(simMin);
      const sun = sunAt(simMin); if (sun) viewer.setSun(sun);
      document.getElementById("sunNow").textContent = timeKo(simMin); bar.setAttribute("aria-valuetext", timeKo(simMin));
      paint();
    };
  };
  // 채광: 주소만 넣으면 어느 향인지 한 줄로 알려 주고, 그 아래 시간 바로 하루 볕을 본다
  const daylightCtl = async () => {
    // 스캔에는 나침반이 없다 → 북쪽을 안 정했으면 가장 큰 창이 남쪽을 본다고 보고 먼저 잡아 준다 (주소를 넣으면 건물 방향으로 바뀐다)
    if (project.site?.north_deg == null) { try { project = await put(`/api/projects/${pid}/site`, { auto_north: true }); draw(); } catch { /* 창이 없으면 안내문 */ } }
    const site = project.site || {}, ctl = ctlOf("daylight");
    if (!ctl) return;
    ctl.innerHTML = `
      <div class="sim-row">
        <input type="search" id="addr" placeholder="우리 집 주소 (예: 서울 중구 세종대로 110)" value="${esc(addrTyped ?? site.address ?? "")}" maxlength="200" autocomplete="street-address" aria-label="우리 집 주소">
        <button class="small primary" id="addrGo">찾기</button>
      </div>`;
    // 주소 → 위도·경도 (서버가 찾는다). 건물 방향을 알면 북쪽도 같이 잡힌다
    const findAddr = guard(async () => {
      const q = document.getElementById("addr").value.trim();
      if (!q) { document.getElementById("addr").focus(); return; }
      const b = document.getElementById("addrGo"); b.disabled = true; b.textContent = "찾는 중…";
      try {
        project = await put(`/api/projects/${pid}/site`, { address: q });
        addrTyped = q;
        sunPath = { key: null, pts: null };
        draw(); await daylightCtl();
      } catch (e) {
        // 못 찾았으면 예전 결과를 그대로 두지 않고 그 자리에 알려 준다 (잠깐 떴다 사라지는 알림만으로는 놓친다)
        const box = resOf("daylight");
        if (box) box.innerHTML = `<p class="sim-line warn" role="alert">${esc(e.message)}</p>`;
      } finally { const x = document.getElementById("addrGo"); if (x) { x.disabled = false; x.textContent = "찾기"; } }
    });
    document.getElementById("addrGo").onclick = findAddr;
    document.getElementById("addr").onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); findAddr(); } };
    if (project.site?.north_deg == null) draw();
    await runDaylight();
  };
  // ---- 살아 보기: 와이파이 ----
  // 거리·벽 재질·문틈·가구·반사·회절·간섭까지 계산해서 (js/wifi/) 바닥에 끊김 없는 색과 등고선으로 보여 준다.
  // 계산은 Worker에서: 공유기를 끄는 동안 0.3 m 미리보기, 내려놓으면 0.1 m. 바닥에 마우스를 올리면 왜 약한지 막대로
  let armedRouter = false, band = "5", wallMatPick = false, wifiSpots = [], probeAt = null, probeRaf = 0;
  const WIFI_DEF = { mode: "dbm", causes: Object.fromEntries(WIFI_CAUSES.map(([k]) => [k, true])), rxH: 1.0, congestion: 0, microwaveOn: false };
  let wifiView = { ...WIFI_DEF, ...(saved.wifi || {}), causes: { ...WIFI_DEF.causes, ...(saved.wifi?.causes || {}) } };
  const saveWifi = () => saveUiState(pid, { wifi: wifiView });
  const wifiC = wifiClient();
  cleanup.push(() => wifiC.dispose());
  let wifiScn = null, wifiKey = "", wifiTurn = 0, lastWifi = null;
  const wifiTip = document.createElement("div");
  wifiTip.className = "wifi-tip"; wifiTip.hidden = true; wifiTip.setAttribute("role", "status");
  document.body.append(wifiTip); // 3D 위 다른 패널(주문 칸)보다 위에 뜨게
  cleanup.push(() => wifiTip.remove());
  let tipXY = [0, 0];
  const onTipMove = (e) => { tipXY = [e.clientX, e.clientY]; };
  document.getElementById("viewer").addEventListener("pointermove", onTipMove);
  const hideProbe = () => { probeAt = null; wifiTip.hidden = true; viewer.setWifiProbe(null); };
  // 집이 바뀌었을 때만 Worker에 다시 보낸다 (공유기만 옮기면 그대로)
  const ensureWifiScene = () => {
    const ss = project.scene_state;
    const key = JSON.stringify([room.walls.length, room.objects.map((o) => [o.object_id, o.position, o.yaw_rad]), ss.placements.map((x) => [x.placement_id, x.sku, x.center_xz, x.yaw_rad, x.size_m, x.base_m]),
      ss.hidden_walls, ss.hidden_openings, ss.hidden_objects, ss.wall_materials, ss.object_poses]);
    if (key === wifiKey && wifiScn) return wifiScn;
    wifiKey = key;
    const cats = {};
    for (const x of ss.placements) { const c = prodOf(x.sku)?.category; if (c) cats[x.sku] = c; }
    wifiScn = wifiC.setScene(room, ss, cats);
    return wifiScn;
  };
  const wifiOpts = (preview) => ({ rxH: wifiView.rxH, causes: wifiView.causes, interference: { microwaveOn: wifiView.microwaveOn, congestion: wifiView.congestion },
    cell: preview ? 0.3 : 0.1, preview, bounds: wifiScn.bounds });
  const routerNow = (over) => {
    const r = { ...wifiScn.router, ...(over || {}) };
    if (over?.surfaceY != null) r.h = over.surfaceY + ANTENNA_UP_M;
    return r;
  };
  // 평면도(작은 지도)에는 같은 결과를 그림으로 깐다
  const planHeat = (f, values, mode) => {
    const cv = document.createElement("canvas"); cv.width = f.nx; cv.height = f.ny;
    const g = cv.getContext("2d"), img = g.createImageData(f.nx, f.ny), r = WIFI_RANGES[mode];
    for (let k = 0; k < f.nx * f.ny; k++) {
      const v = values[k], c = mode === "diff" ? diffColorAt(v) : colorAt(mode === "mbps" ? -30 + ((v - r.top) / (r.bottom - r.top)) * -60 : v);
      img.data.set([c[0] * 255, c[1] * 255, c[2] * 255, 150], k * 4);
    }
    g.putImageData(img, 0, 0);
    const clip = wifiScn.outline ? `<clipPath id="wifiClip"><polygon points="${wifiScn.outline.map((p) => p.join(",")).join(" ")}"/></clipPath>` : "";
    return `${clip}<image href="${cv.toDataURL()}" x="${f.origin[0]}" y="${f.origin[1]}" width="${f.nx * f.cell}" height="${f.ny * f.cell}" preserveAspectRatio="none"${clip ? ' clip-path="url(#wifiClip)"' : ""}/>`;
  };
  const routerSym = (xz, yaw) => {
    const ants = [-0.1, -0.045, 0.045, 0.1].map((x) => `M${x} 0.06v0.05`).join("");
    return `<g class="router-sym" transform="translate(${xz[0]} ${xz[1]}) rotate(${(-(yaw ?? 0) * 180) / Math.PI})"><rect x="-0.1305" y="-0.0672" width="0.261" height="0.1345" rx="0.012"/><path d="${ants}" style="stroke-width:0.018px;stroke-linecap:round"/></g>`;
  };
  // preview: 끄는 중 (굵게 빨리), over: {xz, surfaceY} 아직 저장 안 한 자리
  const runWifi = async (preview = false, over = null) => {
    const box = resOf("wifi");
    if (!box) return;
    const rt = project.scene_state.router;
    if (!rt && !over) { setOverlay("wifi", ""); viewer.setRouter(null); viewer.setWifiHeat(null); box.innerHTML = ""; return; }
    ensureWifiScene();
    if (!wifiScn.router && !over) return;
    const turn = ++wifiTurn, mode = wifiView.mode;
    const router = over && !wifiScn.router ? { xz: over.xz, h: (over.surfaceY ?? 0) + ANTENNA_UP_M, band } : routerNow(over);
    if (mode === "diff") router.band = "5";
    const f = await wifiC.field(router, wifiOpts(preview), mode === "diff" ? "2.4" : null);
    if (!f || turn !== wifiTurn || !simOn("wifi") || !box.isConnected) return;
    const values = mode === "dbm" ? f.rssi : mode === "mbps" ? f.mbps.map(mbpsValue) : f.rssi.map((v, k) => v - f.alt[k]);
    const r = WIFI_RANGES[mode];
    const labels = preview ? [] : contourLabels(values, f.nx, f.ny, f.origin, f.cell, r.bold, { inside: wifiScn.inside }).map((l) => ({ xz: l.xz, text: wifiLabel(mode, l.level) }));
    viewer.setWifiHeat(f, values, { outline: wifiScn.outline, bounds: wifiScn.bounds, range: r, mode, opacity: simOn("daylight") ? 0.5 : 0.62, labels });
    if (preview) return;
    lastWifi = { f, router };
    setOverlay("wifi", "", planHeat(f, values, mode) + (rt ? routerSym(rt.center_xz, rt.yaw_rad) : ""));
    if (rt) viewer.setRouter(rt);
    const s = wifiSummary(f, wifiC.sc, wifiScn.walls, wifiScn.inside);
    box.innerHTML = `${wifiLegend(mode)}${wifiSumHtml(s, HOVERS)}
      <div class="sim-row wifi-row">
        <div class="seg3" role="group" aria-label="무엇을 볼까요">${WIFI_MODES.map(([k, t]) => `<button data-wmode="${k}" class="${mode === k ? "on" : ""}" aria-pressed="${mode === k}">${t}</button>`).join("")}</div>
        <button class="small ghost" id="wifiBest">좋은 자리 3곳</button>
      </div>
      ${wifiSpots.length ? `<div class="wifi-spots" role="group" aria-label="추천 자리">${wifiSpots.map((p, i) => `<button class="small ghost" data-spot="${i}">${i + 1}번 자리 · ${Math.round(p.share * 100)}%</button>`).join("")}</div>` : ""}
      <details class="wifi-more" id="wifiMore"${wifiMoreOpen ? " open" : ""}><summary>왜 약한지 · 설정</summary>
        <p class="sim-note">원인을 하나씩 꺼 보면 그게 얼마나 영향을 주는지 바로 보여요. 바닥에 마우스를 올리면 그 자리 이유가 나와요.</p>
        <div class="chips wifi-causes" role="group" aria-label="계산에 넣을 원인">${WIFI_CAUSES.map(([k, t]) => `<button class="chip ${wifiView.causes[k] ? "on" : ""}" data-cause="${k}" aria-pressed="${!!wifiView.causes[k]}">${t}</button>`).join("")}</div>
        <div class="wifi-set">
          <label>공유기 둔 곳<span class="seg3 sm" role="group">${Object.entries(ENCLOSURE).map(([k, v]) => `<button data-encl="${k}" class="${(rt?.enclosure || "open") === k ? "on" : ""}">${v.ko}</button>`).join("")}</span></label>
          <label>채널 폭<span class="seg3 sm" role="group">${WIDTHS_MHZ.map((w) => `<button data-width="${w}" class="${(rt?.channel_mhz || DEFAULT_WIDTH_MHZ[band]) === w ? "on" : ""}">${w}</button>`).join("")}</span></label>
          <label>휴대폰 높이 <output>${wifiView.rxH.toFixed(1)} m</output><input type="range" id="wRx" min="0.3" max="1.8" step="0.1" value="${wifiView.rxH}"></label>
          <label>이웃 와이파이 붐빔 <output>${wifiView.congestion ? `+${wifiView.congestion} dB` : "없음"}</output><input type="range" id="wBusy" min="0" max="10" step="1" value="${wifiView.congestion}"></label>
          <label class="wifi-mw"><span>전자레인지 켜 보기</span>${wifiScn.input.objects.some((o) => o.kind === "microwave") ? `<button class="simsw ${wifiView.microwaveOn ? "on" : ""}" id="wMw" role="switch" aria-checked="${wifiView.microwaveOn}"><span class="sw-track" aria-hidden="true"><i></i></span></button>` : `<span class="muted">전자레인지를 놓으면 켜 볼 수 있어요</span>`}</label>
          <button class="small ghost" id="wWall" aria-pressed="${wallMatPick}">${wallMatPick ? "바꿀 벽을 누르세요" : "벽 재질 바꾸기"}</button>
        </div>
        <p class="sim-note">공간 평균값이라 실제와 ±6 dB쯤 다를 수 있어요. 순간 흔들림·습도·문 여닫음은 넣지 않았어요. 벽 재질은 고르지 않으면 바깥벽 철근콘크리트, 안쪽 벽 콘크리트로 봐요.</p>
      </details>`;
    bindWifiPanel(box);
  };
  let wifiMoreOpen = false;
  const bindWifiPanel = (box) => {
    const more = box.querySelector("#wifiMore");
    if (more) more.ontoggle = () => { wifiMoreOpen = more.open; };
    box.querySelectorAll("[data-wmode]").forEach((b) => (b.onclick = () => { wifiView.mode = b.dataset.wmode; saveWifi(); guard(runWifi)(); }));
    box.querySelectorAll("[data-cause]").forEach((b) => (b.onclick = () => { wifiView.causes[b.dataset.cause] = !wifiView.causes[b.dataset.cause]; saveWifi(); hideProbe(); guard(runWifi)(); }));
    const setRt = guard(async (extra) => { const rt = project.scene_state.router; project = await put(`/api/projects/${pid}/router`, { center_xz: rt.center_xz, yaw_rad: rt.yaw_rad, band, ...extra }); wifiKey = ""; await runWifi(); });
    box.querySelectorAll("[data-encl]").forEach((b) => (b.onclick = () => setRt({ enclosure: b.dataset.encl })));
    box.querySelectorAll("[data-width]").forEach((b) => (b.onclick = () => setRt({ channel_mhz: +b.dataset.width })));
    const slide = (id, key, fmt) => {
      const el = box.querySelector(id);
      if (!el) return;
      el.oninput = () => { wifiView[key] = +el.value; el.previousElementSibling.textContent = fmt(+el.value); guard(runWifi)(true); };
      el.onchange = () => { saveWifi(); guard(runWifi)(); };
    };
    slide("#wRx", "rxH", (v) => `${v.toFixed(1)} m`);
    slide("#wBusy", "congestion", (v) => (v ? `+${v} dB` : "없음"));
    const mw = box.querySelector("#wMw");
    if (mw) mw.onclick = () => { wifiView.microwaveOn = !wifiView.microwaveOn; saveWifi(); if (wifiView.microwaveOn && band !== "2.4") toast("전자레인지 잡음은 2.4 GHz에만 영향을 줘요"); guard(runWifi)(); };
    box.querySelector("#wWall").onclick = () => setWallMatPick(!wallMatPick);
    box.querySelector("#wifiBest").onclick = guard(async () => {
      const b = box.querySelector("#wifiBest"); b.disabled = true; b.textContent = "찾는 중…";
      wifiSpots = await wifiC.best(routerNow(), { ...wifiOpts(false), bounds: wifiScn.bounds, inside: wifiScn.inside });
      viewer.setWifiPins(wifiSpots.map((p, i) => ({ xz: p.xz, text: `${i + 1} · ${Math.round(p.share * 100)}%` })));
      await runWifi();
    });
    box.querySelectorAll("[data-spot]").forEach((b) => (b.onclick = guard(async () => {
      const p = wifiSpots[+b.dataset.spot];
      project = await put(`/api/projects/${pid}/router`, { center_xz: p.xz, band });
      wifiSpots = []; viewer.setWifiPins([]);
      await runWifi();
    })));
  };
  const setWallMatPick = (on) => {
    if (on && measuring) setMeasuring(false);
    wallMatPick = on;
    viewer.setWallPick(on);
    setHint(on ? "재질을 바꿀 벽을 3D에서 누르세요 · Esc 취소" : undefined);
    const b = document.getElementById("wWall");
    if (b) { b.textContent = on ? "바꿀 벽을 누르세요" : "벽 재질 바꾸기"; b.setAttribute("aria-pressed", on); }
  };
  // 벽을 누르면 그 자리에 재질 고르기
  const chooseWallMat = (wid) => {
    setWallMatPick(false);
    const box = resOf("wifi");
    if (!box) return;
    const cur = wifiScn?.walls.find((w) => w.id === wid);
    box.querySelector(".wifi-wallpick")?.remove();
    const el = document.createElement("div");
    el.className = "wifi-wallpick";
    el.innerHTML = `<p class="sim-line">이 벽은 <b>${esc(WIFI_MATERIALS[cur?.material]?.ko || "콘크리트 벽")}</b>${cur?.guessed ? "으로 보고 있어요 (추정)" : "이에요"}. 실제 재질을 골라 주세요</p>
      <div class="chips">${WIFI_WALL_CHOICES.map((k) => `<button class="chip ${cur?.material === k && !cur?.guessed ? "on" : ""}" data-mat="${k}">${WIFI_MATERIALS[k].ko.replace(/ 벽$/, "")}</button>`).join("")}${cur && !cur.guessed ? `<button class="chip" data-mat="">모름</button>` : ""}</div>`;
    box.prepend(el);
    el.querySelectorAll("[data-mat]").forEach((b) => (b.onclick = guard(async () => {
      project = await put(`/api/projects/${pid}/walls/${wid}/material`, { material: b.dataset.mat || null });
      await runWifi();
    })));
  };
  // 커서 탐침: 그 점까지 직접 경로 + 가장 센 반사·회절 1~2개를 3D 선으로, 지나간 벽·가구에 배지, 옆에 막대
  const probeWifi = (p) => {
    if (!simOn("wifi") || !project.scene_state.router || !wifiScn?.router || armed || armedRouter || armedStart || wallMatPick || viewer.held() || mode !== "move") { if (probeAt) hideProbe(); return; }
    probeAt = p;
    if (probeRaf) return;
    probeRaf = requestAnimationFrame(() => {
      probeRaf = 0;
      if (!probeAt) return;
      const router = routerNow(), opts = wifiOpts(false);
      const t = wifiC.probe(router, probeAt, opts);
      if (!t) return;
      const extra = t.paths.slice(1).filter((x) => x.db > t.rssi - 15).slice(0, 2);
      viewer.setWifiProbe({ paths: [t.paths[0], ...extra], badges: wifiBadges(t), at: [probeAt[0], 0, probeAt[1]] });
      wifiTip.innerHTML = wifiProbeHtml(t, { tx: 20, band: router.band, width: router.width || DEFAULT_WIDTH_MHZ[router.band] });
      wifiTip.hidden = false;
      const w = wifiTip.offsetWidth, h = wifiTip.offsetHeight, W = innerWidth, H = innerHeight;
      let x = tipXY[0] + 18, y = tipXY[1] + 18;
      if (x + w > W - 8) x = tipXY[0] - w - 18;
      if (y + h > H - 8) y = Math.max(8, tipXY[1] - h - 18);
      wifiTip.style.transform = `translate(${Math.round(x)}px, ${Math.round(y)}px)`;
    });
  };
  const wifiCtl = async () => {
    const ctl = ctlOf("wifi");
    if (!ctl) return;
    if (project.scene_state.router?.band) band = project.scene_state.router.band;
    const BANDS = [["5", "빠름"], ["2.4", "멀리"], ["6", "최신"]];
    ctl.innerHTML = `
      <div class="sim-row">
        <div class="seg3 band" role="group" aria-label="공유기 주파수">${BANDS.map(([k, t]) => `<button data-band="${k}" class="${band === k ? "on" : ""}" aria-pressed="${band === k}">${k} GHz <span class="n">${t}</span></button>`).join("")}</div>
        <button class="small ${armedRouter ? "primary" : "ghost"}" id="putRouter" aria-pressed="${armedRouter}">${armedRouter ? "놓을 자리를 눌러 주세요" : project.scene_state.router ? "공유기 옮기기" : "공유기 놓기"}</button>
      </div>`;
    document.querySelectorAll("[data-band]").forEach((b) => (b.onclick = guard(async () => {
      band = b.dataset.band;
      const rt = project.scene_state.router;
      if (rt) { project = await put(`/api/projects/${pid}/router`, { center_xz: rt.center_xz, yaw_rad: rt.yaw_rad, band }); wifiKey = ""; }
      wifiCtl();
    })));
    document.getElementById("putRouter").onclick = () => {
      armedRouter = !armedRouter;
      if (!armedRouter) viewer.routerFollow(null);
      else if (armedStart) { armedStart = false; viewer.personFollow(null); if (simOn("flow")) flowCtl(); } // 손에는 하나만 든다
      armed = null; mode = "move"; syncMode(); hideProbe(); wifiCtl();
    };
    if (armedRouter) { armed = null; mode = "move"; syncMode(); }
    await runWifi();
  };
  // ---- 가구 치우기: 버튼을 켜고 가구나 창문에 마우스를 올리면 그것에만 ✕가 뜬다. 누르면 치운다 ----
  // (터치 화면은 올려 둘 마우스가 없어서 전부 띄운다)
  const X_SVG = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>`;
  const furnBtn = document.getElementById("furn"), furnX = document.getElementById("furnX"), furnAll = document.getElementById("furnAll");
  const HOVERS = globalThis.matchMedia?.("(hover: hover)").matches ?? true, X_LINGER_MS = 700;
  let furnShown = [], furnHot = null, furnCool = 0;
  const winTop = (op) => {
    const w = room.walls.find((x) => x.wall_id === op.wall_id);
    if (!w) return null;
    const L = Math.hypot(w.end[0] - w.start[0], w.end[1] - w.start[1]) || 1, u = (op.offset_m + op.width_m / 2) / L;
    return [w.start[0] + (w.end[0] - w.start[0]) * u, op.sill_m + op.height_m, w.start[1] + (w.end[1] - w.start[1]) * u];
  };
  // 치울 수 있는 놓은 가구: 가구·수납·소품 (서버 GroupMixin._clearable과 같게). 벽·문·창·파티션, 맞춤장 세트, 가전에 딸린 장, 고정한 것은 빼고
  const CLEAR_GROUPS = new Set(["furniture", "storage", "decor"]);
  const clearablePl = (x) => isDecor(x.sku) && CLEAR_GROUPS.has(decorOf(x.sku)?.group) && !isLocked(x.placement_id) && !x.cab && !x.run && !x.host_of && !x.in_cab && x.size_m;
  const clearables = () => {
    const gone = project.scene_state.hidden_objects || [], shut = project.scene_state.hidden_openings || [];
    return [...room.objects.filter((o) => !gone.includes(o.object_id)).map((o) => ({ type: "object", id: o.object_id, top: [o.position[0], o.position[1] * 2, o.position[2]] })),
      ...project.scene_state.placements.filter(clearablePl).map((x) => ({ type: "placement", id: x.placement_id, top: [x.center_xz[0], (x.base_m || 0) + x.size_m[1], x.center_xz[1]] })),
      ...room.openings.filter((o) => o.type === "window" && !shut.includes(o.opening_id)).map((o) => ({ type: "window", id: o.opening_id, top: winTop(o) })).filter((x) => x.top)];
  };
  const coolDown = () => { clearTimeout(furnCool); furnCool = setTimeout(() => { furnHot = null; drawFurnX(); }, X_LINGER_MS); };
  function drawFurnX() {
    const all = furnPick ? clearables() : [];
    if (furnHot && !all.some((x) => x.id === furnHot.id)) furnHot = null;
    furnShown = HOVERS ? (furnHot ? [all.find((x) => x.id === furnHot.id)] : []) : all;
    furnX.innerHTML = furnShown.map((x) => { const t = x.type === "window" ? "창문 없애기" : "가구 치우기";
      return `<button class="flow-x soft" data-id="${esc(x.id)}" data-type="${x.type}" title="${t}" aria-label="${t}">${X_SVG}</button>`; }).join("");
    furnX.querySelectorAll("button").forEach((b) => {
      b.onmouseenter = () => clearTimeout(furnCool);
      b.onmouseleave = coolDown;
      b.onclick = guard(async (e) => {
        e.stopPropagation();
        b.disabled = true;
        const id = b.dataset.id, win = b.dataset.type === "window";
        if (b.dataset.type === "placement") { // 놓은 가구는 뺀다 (되돌리기로 다시 놓인다)
          rememberRemoval(id);
          await api(`/api/projects/${pid}/placements/${id}`, { method: "DELETE" });
          if (selPl === id) selPl = null;
          multi.delete(id);
          furnHot = null;
          await refresh(true);
          return;
        }
        remember({ kind: win ? "winShow" : "objShow", id });
        await put(`/api/projects/${pid}/${win ? "openings" : "objects"}/${id}/hidden`, { hidden: true });
        if (selObj === id) selObj = null;
        furnHot = null;
        await refresh(true);
        if (win) toast("창문을 없앴어요. 되돌리기로 다시 살릴 수 있어요");
      });
    });
    // 모두 치우기: 스캔 가구 + 놓은 가구를 한 번에 (가전·벽·문·창은 남긴다). 되돌리기 한 번이면 그대로 돌아온다
    // 서버와 같게: 고정한 것, LG 가전이 올라앉은 장·스캔 가구는 모두 치우기에서 빠진다
    const hosts = new Set(project.scene_state.placements.filter((x) => x.on && !isDecor(x.sku)).map((x) => x.on));
    const stash = (project.scene_state.cleared || []).at(-1), left = all.some((x) => x.type !== "window" && !hosts.has(x.id) && !isLocked(x.id));
    furnAll.hidden = !furnPick || studio.dataset.view !== "3d" || (!left && !stash);
    furnAll.textContent = left ? "모두 치우기" : "모두 되돌리기";
    furnAll.onclick = guard(async () => {
      furnAll.disabled = true;
      try {
        if (left) {
          const r = await post(`/api/projects/${pid}/furniture/clear`, {});
          remember({ kind: "furnClear", token: r.cleared.token });
          if (selPl && !r.scene_state?.placements?.some((q) => q.placement_id === selPl)) selPl = null;
          selObj = null; multi = new Set();
          toast(`가구 ${r.cleared.placements + r.cleared.objects}개를 치웠어요. 가전과 벽·문·창은 그대로예요 · 되돌리기로 한 번에 돌아와요`);
        } else {
          await post(`/api/projects/${pid}/furniture/restore`, { token: stash.token });
          remember({ kind: "furnReclear" });
          toast("치운 가구를 다시 놓았어요");
        }
        await refresh(true);
      } finally { furnAll.disabled = false; }
    });
    trackFurnX();
  }
  furnHover = (h) => {
    if (!h) { if (furnHot) coolDown(); return; }
    clearTimeout(furnCool);
    if (furnHot?.id === h.id) return;
    furnHot = h;
    drawFurnX();
  };
  furnBtn.onclick = () => {
    furnPick = !furnPick; furnHot = null;
    furnBtn.classList.toggle("on", furnPick); furnBtn.setAttribute("aria-pressed", furnPick);
    if (furnPick && HOVERS) toast("치울 가구나 창문에 마우스를 올리면 ✕가 떠요 · 한 번에 비우려면 '모두 치우기'");
    drawFurnX();
  };
  trackFurnX = () => {
    if (!furnShown.length) return;
    const r = canvasEl.getBoundingClientRect();
    furnShown.forEach((x, i) => {
      const b = furnX.children[i];
      if (!b) return;
      const [sx, sy] = viewer.toScreen([x.top[0], x.top[2]], x.top[1]);
      b.style.transform = `translate(${Math.round(sx - r.left)}px, ${Math.round(sy - r.top)}px)`;
    });
  };

  // ---- 살아 보기: 동선 ----
  // 처음에 "어디서 출발할까요?"를 묻고, 마우스를 따라오는 사람을 놓은 자리에서 가전 앞까지 걸어 본다.
  // 길이 막혀 못 가는 제품에는 3D에 ✕가 뜨고, 누르면 그 제품을 뺀다. 싱크대는 가구(수납)에서 놓는다.
  let armedStart = false, flowBlocked = [];
  leaveProbe = () => { hideProbe(); if (armed) ghost(null); if (armedRouter) viewer.routerFollow(null); if (armedStart) viewer.personFollow(null); };
  const flowX = document.getElementById("flowX");
  const clearFlowX = () => { flowBlocked = []; flowX.innerHTML = ""; };
  const drawFlowX = (ids) => {
    flowBlocked = ids.map((id) => project.scene_state.placements.find((x) => x.placement_id === id)).filter(Boolean);
    flowX.innerHTML = flowBlocked.map((x) => `<button class="flow-x" data-id="${esc(x.placement_id)}" title="길이 막혀 못 가요. 누르면 빼요" aria-label="${esc(nameOf(x.sku))} 빼기"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button>`).join("");
    flowX.querySelectorAll(".flow-x").forEach((b) => (b.onclick = guard(async (e) => {
      e.stopPropagation();
      const id = b.dataset.id;
      b.disabled = true;
      rememberRemoval(id);
      await api(`/api/projects/${pid}/placements/${id}`, { method: "DELETE" });
      if (selPl === id) selPl = null;
      toast("길을 막던 제품을 뺐어요 · 되돌리기로 다시 놓을 수 있어요");
      await refresh(true);
    })));
  };
  // ✕는 제품 오른쪽 위 모서리를 따라다닌다 (매 프레임, trackAct에서 부른다)
  trackFlowX = () => {
    if (!flowBlocked.length) return;
    const r = canvasEl.getBoundingClientRect();
    flowBlocked.forEach((x, i) => {
      const b = flowX.children[i];
      if (!b) return;
      const [w, h] = x.size_m, u = x.yaw_rad - Math.PI / 2, top = (x.base_m || 0) + h;
      const ends = [1, -1].map((k) => viewer.toScreen([x.center_xz[0] + Math.cos(u) * k * w / 2, x.center_xz[1] + Math.sin(u) * k * w / 2], top));
      const [sx, sy] = ends[0][0] >= ends[1][0] ? ends[0] : ends[1];
      b.style.transform = `translate(${Math.round(sx - r.left)}px, ${Math.round(sy - r.top)}px)`;
    });
  };
  const runFlow = async () => {
    const box = resOf("flow");
    if (!box) return;
    if (armedStart || !project.scene_state.marks?.start) { setOverlay("flow", ""); viewer.setWalkers([]); clearFlowX(); box.innerHTML = ""; return; }
    const f = await api(`/api/projects/${pid}/sim/flow`);
    if (!simOn("flow") || armedStart || !box.isConnected) return;
    // 사람은 한 명: 가전마다 차례로 걸어가고, 바닥에는 지금 걷는 길 하나만 그린다 (여러 길이 겹치면 지저분하다)
    const legs = [], paths = [], blocked = [];
    const lw = pv.sw(2);
    for (const [k, r] of Object.entries(f.routes)) {
      if (!r.reachable) { if (k !== "sink") blocked.push(k); continue; }
      paths.push(r.path);
      const one = [`<polyline class="route" points="${r.path.map((p) => p.join(",")).join(" ")}" style="stroke-width:${lw}px;stroke-dasharray:${pv.sw(6)} ${pv.sw(5)}"/>`];
      // 좁은 곳: 바닥에 얇은 빨간 고리 (0.9 m보다 좁음)
      for (const n of r.narrow) one.push(`<circle class="narrow" cx="${n[0]}" cy="${n[1]}" r="0.18" style="stroke-width:0.03px"/>`);
      legs.push({ svg: one.join(""), name: CATEGORY[f.cats?.[k]] || f.names?.[k] || "" });
    }
    const dot = f.start ? `<circle class="start-dot" cx="${f.start[0]}" cy="${f.start[1]}" r="0.16"/>` : "";
    const showLeg = (i) => {
      if (!simOn("flow") || armedStart) return;
      setOverlay("flow", (legs[i]?.svg || "") + dot);
      const now = document.getElementById("flowNow");
      if (now && legs[i]?.name) now.textContent = `${legs[i].name} 앞까지 걸어가요`;
    };
    showLeg(0);
    viewer.setWalkers(paths, showLeg); // 실제 크기(170 cm) 사람 한 명이 출발 자리에서 가전 앞까지 차례로 걷는다
    drawFlowX(blocked);
    box.innerHTML = Object.keys(f.routes).length ? "" : `<p class="sim-line">가전을 놓으면 출발 자리에서 걸어가 볼게요.</p>`;
  };
  const flowCtl = async () => {
    const hasStart = !!project.scene_state.marks?.start, ctl = ctlOf("flow");
    if (!ctl) return;
    if (!hasStart && !armedRouter) armedStart = true; // 처음이면 바로 묻는다 (공유기를 들고 있으면 그것부터)
    ctl.innerHTML = `
      <div class="sim-row">
        ${armedStart ? `<p class="sim-ask"><b>어디서 출발할까요?</b><span>사람을 놓을 자리를 눌러 주세요</span></p>${hasStart ? `<button class="small ghost" id="reStart">취소</button>` : ""}`
          : `<p class="sim-ask"><span id="flowNow">${hasStart ? "출발 자리에서 가전 앞까지 걸어 봐요" : "사람이 출발할 자리를 정해 주세요"}</span></p><button class="small ghost" id="reStart">${hasStart ? "출발 자리 바꾸기" : "출발 자리 놓기"}</button>`}
      </div>`;
    const re = document.getElementById("reStart");
    if (re) re.onclick = () => {
      armedStart = !armedStart;
      if (!armedStart) viewer.personFollow(null);
      else if (armedRouter) { armedRouter = false; viewer.routerFollow(null); if (simOn("wifi")) wifiCtl(); } // 손에는 하나만 든다
      flowCtl();
    };
    if (armedStart) { armed = null; mode = "move"; syncMode(); if (lastHover) viewer.personFollow(lastHover); }
    await runFlow();
  };
  // 와이파이를 켰는데 공유기가 아직 없으면 바로 놓을 수 있게 마우스에 붙인다
  const SIMS = { daylight: daylightCtl, wifi: () => { if (!project.scene_state.router && !armedStart) armedRouter = true; return wifiCtl(); }, flow: flowCtl };
  const showSim = guard(async () => {
    document.querySelectorAll("[data-sim]").forEach((x) => { const on = simOn(x.dataset.sim); x.classList.toggle("on", on); x.setAttribute("aria-checked", on); });
    if (!simOn("daylight")) viewer.setSun(null); // 채광이 아니면 보기 좋은 기본 해
    if (!simOn("wifi")) { viewer.setRouter(null); viewer.setWifiHeat(null); hideProbe(); wifiSpots = []; if (wallMatPick) setWallMatPick(false); setOverlay("wifi", ""); if (armedRouter) { armedRouter = false; viewer.routerFollow(null); } }
    if (!simOn("flow")) { viewer.setWalkers([]); viewer.personFollow(null); armedStart = false; clearFlowX(); setOverlay("flow", ""); }
    // 켠 것마다 한 칸씩, 늘 같은 순서로 쌓는다. 이미 있는 칸은 그대로 둔다 (적던 주소가 지워지지 않게)
    const box = document.getElementById("simctl");
    const active = SIM_ORDER.filter(simOn);
    [...box.children].forEach((el) => { if (!simOn(el.dataset.sec)) el.remove(); });
    const fresh = [];
    active.forEach((k, i) => {
      let el = secOf(k);
      if (!el) {
        el = document.createElement("section");
        el.className = "sim-sec"; el.dataset.sec = k;
        el.innerHTML = `<h4>${SIM_KO[k]}</h4><div class="sim-ctl"></div><div class="sim-res"></div>`;
        fresh.push(k);
      }
      if (box.children[i] !== el) box.insertBefore(el, box.children[i] || null);
    });
    box.classList.toggle("many", active.length > 1);
    draw();
    for (const k of fresh) await SIMS[k]();
    if (simOn("wifi") && !fresh.includes("wifi")) await runWifi(); // 채광을 켜고 끄면 색 농도가 달라진다
  });
  document.querySelectorAll("[data-sim]").forEach((b) => (b.onclick = () => { const k = b.dataset.sim; if (simOn(k)) sims.delete(k); else sims.add(k); saveSims(); showSim(); }));
  let lastSceneKey = null;
  // 다시 읽기는 한 번에 하나씩 차례로: 겹치면 늦게 끝난 옛 응답이 새 상태를 덮는다
  let chain = Promise.resolve();
  const refresh = (force = false) => {
    if (force) document.dispatchEvent(new Event("lgb:changed")); // 저장 표시: 다음 자동 저장 전까지 '저장 안 된 변경'
    return (chain = chain.catch((e) => console.error("다시 읽기 실패", e)).then(() => load(force)));
  };
  const load = async (force) => {
    if (drag || drag3d || runEd) return; // 맞춤가구 미리보기 중에는 저장된 장면으로 덮지 않는다
    const seen = editSeq;
    const v = (await api(`/api/projects/${pid}/version`)).version;
    if (!force && v === version) return;
    const got = await Promise.all([api(`/api/projects/${pid}`), api(`/api/projects/${pid}/room`), api(`/api/projects/${pid}/zones`),
      api(`/api/projects/${pid}/rooms`).catch(() => ({ rooms: [], sides: {} })), api(`/api/projects/${pid}/home`).catch(() => null)]);
    if (seen !== editSeq) return; // 저장이 끝나면 다시 읽는다
    if (!studio.isConnected) return; // 화면을 떠난 뒤 늦게 온 응답은 그리지 않는다
    version = v;
    [project, room, zones, ROOMS, homeInfo] = got;
    viewer.setHomeMarks(homeMarks(homeInfo, project.scene_state.placements));
    // 창은 한 번에 하나만 (지예 고객 점검, 2026-12-04): 도면 맞추기 → 우리 집 질문 → 둘러보기 안내 차례로
    const fpAt = project.floorplan?.uploaded_at;
    const needFit = !!(project.floorplan?.place && fpAt && uiState(pid).planFitAsked !== fpAt);
    // 새 집을 만든 직후 한 번: 가구 인원 → 보유 가전 → 구매 예정 → 공사 계획 → 꾸밀 공간 → 공간별 질문
    if (homeInfo?.pending && !onbShown && !needFit && !popupOpen()) { onbShown = true; setTimeout(() => openOnb(), 300); }
    if (selPl && !project.scene_state.placements.some((q) => q.placement_id === selPl)) selPl = null;
    const n = project.scene_state.placements.length;
    document.getElementById("sub").textContent = n ? `놓은 제품 ${n}개` : "제품을 골라 우리 집에 놓아 보세요";
    draw();
    if (walking) { viewer.setWalk(walkWorld()); loadStops(); } // 옮긴 제품·치운 가구로 충돌과 들를 곳을 다시
    if (simOn("daylight") && resOf("daylight")) guard(runDaylight)();
    if (simOn("wifi") && resOf("wifi")) guard(runWifi)();
    if (simOn("flow") && resOf("flow")) guard(runFlow)();
    renderInspector();
    renderPlacements();
    renderFinishes();
    scheduleSuggest();
    checkAddons();
    floorplanBox(document.getElementById("fpBox"), pid, project, () => refresh(true));
    document.getElementById("planFitBtn").hidden = !project.floorplan?.place;
    // 도면을 처음 붙인 집: 스캔 평면을 도면 위에 놓는 화면을 한 번 바로 연다 (찾은 자리 확인, 못 찾았으면 직접 놓기)
    if (needFit && !popupOpen()) { // 우리 집 질문이 떠 있으면 그 창이 닫힌 뒤 다시 읽을 때 연다
      saveUiState(pid, { planFitAsked: fpAt });
      guard(() => openPlanFit(pid, () => refresh(true), { onClose: afterPopup }))();
    }
    renderMeasured();
    renderPlanDiff(document.getElementById("diffBar"), { pid, project, room, viewer, put, refresh: () => refresh(true), toast });
    // glb(벽·가구·색)는 바뀌었을 때만 다시 받는다. 놓은 제품은 화면에서 직접 그린다.
    const sceneKey = JSON.stringify([project.scene_state.materials, project.scene_state.finish, project.scene_state.finish_ids, project.scene_state.room_finishes, ROOMS.sides, FIN.length, project.scene_state.hidden_objects, project.scene_state.hidden_walls, project.scene_state.hidden_openings, project.scene_state.object_colors, project.scene_state.object_part_colors, project.scene_state.object_poses, room.walls.map((w) => [w.measured, w.start, w.end]), room.openings]); // 도면으로 벽선·문·창만 바뀌어도 3D를 다시 그린다
    thumbSoon();
    if (sceneKey !== lastSceneKey) { lastSceneKey = sceneKey; viewer.setObjects(room.objects, project.scene_state.object_colors, project.scene_state.object_part_colors); viewer.setFinishes(finishSet()); viewer.load(apiUrl(`/api/projects/${pid}/files/scene.glb`)); }
    document.getElementById("hud").textContent = `빈 곳 끌기 회전 · 휠 확대 · 휠 누르고 끌기 이동 · 누르면 집어 들기 · WASD 카메라 · ${project.scene.engine === "blender" ? "Blender 장면" : "스캔 치수 장면"}`;
  };
  setHint();
  setLibTab(libTab);
  try { await refresh(true); }
  catch (e) {
    // 지워졌거나 잘못된 주소: 기억해 둔 집도 지우고 새로 올리게 한다
    if (e.status === 404) {
      forgetHome(pid);
      $app.innerHTML = `<div class="panel"><h1>집을 찾을 수 없어요</h1><p class="sub">${esc(pid)} 프로젝트가 서버에 없습니다. 서버의 저장 폴더(STORAGE_DIR)가 바뀌었거나 지워졌을 수 있어요.</p><a class="btn" href="#/new">새로 스캔 올리기</a></div>`;
      return;
    }
    toast(e.message, true);
  }
  if (project) {
    rememberHome(pid, token || project.share_token);
    // 저장 · 불러오기: 로그인을 안 했으면 누를 때 로그인을 안내한다
    const file = mountSaveBar(document.getElementById("savebar"), pid, () => token || project.share_token);
    document.getElementById("saveBtn").onclick = file.save;
    document.getElementById("saveAsBtn").onclick = file.saveAs;
    document.getElementById("loadBtn").onclick = file.open;
  }
  (Array.isArray(saved.sims) ? saved.sims : [saved.sim]).filter((k) => SIM_ORDER.includes(k)).forEach((k) => sims.add(k));
  if (sims.size) { setLive(true); showSim(); }
  // ---- 첫 안내: 하우니가 스캔 결과를 알려 주고, 메뉴를 하나씩 짚은 뒤, 직접 놓아 보게 한다 ----
  const tryIt = guard(async () => {
    const pool = suggItems.length ? suggItems.map((x) => x.sku) : suggPool;
    const sku = pool[0];
    if (!sku) { toast("왼쪽 목록에서 제품을 하나 골라 3D 바닥을 눌러 보세요"); return; }
    await autoPlace(sku);
    setHint("놓은 제품 위 메뉴로 이동·회전·벽에 붙이기·삭제를 해 보세요. 오른쪽에서 설치 가능한지 바로 보여요");
  });
  const runTour = () => {
    if (popupOpen() || fitPending()) { tourLater = runTour; return; } // 다른 창이 떠 있거나 뜰 차례면 닫힌 뒤에
    if (!project || !room) return;
    // 바닥 넓이(m²): 벽으로 닫힌 방들의 넓이 합 (도면 벽은 끝점을 이어도 다각형이 아니다)
    const area = ROOMS.rooms.reduce((s, r) => s + (r.area_m2 || 0), 0);
    const objs = room.objects.length;
    const intro = { title: room.source === "floorplan_image" ? "도면을 3D로 바꿨어요!" : "집 스캔이 끝났어요!", text: `벽 ${room.walls.length}개${area > 1 ? `, 바닥 약 ${area.toFixed(1)}㎡` : ""}${objs ? `, 가구 ${objs}개` : ""}를 3D로 옮겨 왔어요. 이제 LG 가전을 직접 놓아 보면서 우리 집에 들어가는지 확인해 볼 수 있어요. 어떤 기능이 있는지 하나씩 알려 드릴게요.` };
    const outro = { title: "직접 체험해 볼까요?", text: "이 집에 들어가는 제품 하나를 알맞은 자리에 놓아 드릴게요. 놓은 뒤 제품 위 메뉴로 옮기거나 돌려 보세요.", cta: { label: "체험해 보기", run: tryIt } };
    openLib(false);
    // 앱(폰·작은 창)은 화면에 보이는 메뉴만 짧게
    const steps = studio.classList.contains("app") ? [
      intro,
      { sel: "#sugg", title: "이 집에 들어가는 제품", text: "우리 집 벽을 따라 실제로 놓아 보고, 들어가는 제품만 골라 드려요. 누르면 상세가 열리고 '넣어 보기'로 3D에 놓아요." },
      { sel: "#libMore", title: "전체 보기", text: "다른 제품을 찾거나 용량·색상·가격으로 좁히고 싶으면 여기를 눌러요." },
      { sel: ".canvas", title: "우리 집 3D", text: "놓은 제품을 누르면 아래에 이동·회전·벽에 붙이기·삭제 버튼이 나와요. 두 손가락으로 확대하고, 끌면 시점이 돌아가요." },
      { sel: "#liveBtn", title: "살아 보기", text: "눈높이로 걸어 보고, 볕·와이파이·동선을 봐요." },
      { sel: "#orderMini", title: "구매 및 설치 신청", text: "마음에 들면 LGE.COM에서 구매하고, 설치 기사 방문을 바로 신청할 수 있어요." },
      { sel: "#botBtn", title: "하우니에게 물어보기", text: "\"600리터 넘는 냉장고\"처럼 말로 물어보면 제가 골라 드려요." },
      outro,
    ] : [
      intro,
      { sel: ".lib-side", title: "제품 찾기", text: "LG 가전, 가구, 벽지·바닥을 탭으로 골라요. '필터'를 열면 품목·가격·색상으로 좁힐 수 있어요." },
      { sel: "#lib", title: "제품 목록", text: "제품을 누르면 상세가 열리고, '넣어 보기'를 누르면 3D에 놓을 수 있어요." },
      { sel: ".canvas", title: "우리 집 3D", text: "바닥을 누르면 제품이 놓여요. 놓은 제품을 누르면 아래에 이동·회전·벽에 붙이기·삭제 버튼이 나와요. 빈 곳을 끌면 시점이 돌아가요." },
      { sel: "#liveBtn", title: "살아 보기", text: "눈높이로 집 안을 걸어 보고, 하루 동안 볕이 어떻게 드는지, 와이파이가 어디까지 닿는지, 동선이 어떤지 봐요." },
      { sel: "#orderBtn", title: "구매 및 설치 신청", text: "마음에 들면 LGE.COM에서 구매하고, 설치 기사 방문을 바로 신청할 수 있어요." },
      { sel: "#botBtn", title: "하우니에게 물어보기", text: "\"밝은 우드에 호텔처럼\", \"600리터 넘는 냉장고\"처럼 말로 물어보면 제가 골라 드려요." },
      outro,
    ];
    startTour(steps, { face: BOT_SVG });
  };
  document.getElementById("tourBtn").onclick = runTour;
  if (project && !tourSeen()) { if (homeInfo?.pending) tourLater = runTour; else setTimeout(runTour, 600); }
  // 채팅(Claude·Codex) 쪽 변경을 2초마다 확인
  const timer = setInterval(() => refresh().catch(() => {}), 2000);
  cleanup.push(() => clearInterval(timer));
}

// LG 봇 ‘하우니’: HouseTwin 집 모양 오리지널 캐릭터 (웜그레이 몸, LG 레드 지붕)
const BOT_SVG = `<svg viewBox="0 0 64 64" aria-hidden="true" class="bot-art">
  <ellipse cx="32" cy="58" rx="16" ry="3" class="bot-shadow"/>
  <g class="bot-body">
    <path d="M12 30 L32 12 L52 30 V48 a7 7 0 0 1-7 7 H19 a7 7 0 0 1-7-7 Z" fill="#F4F0EA" stroke="#D9D2C7" stroke-width="1.5"/>
    <path d="M8 31 L32 9 L56 31" fill="none" stroke="#A50034" stroke-width="5.5" stroke-linecap="round" stroke-linejoin="round"/>
    <rect x="42" y="12" width="5" height="9" rx="1.5" fill="#A50034"/>
    <rect x="18" y="31" width="28" height="17" rx="8.5" fill="#3B3633"/>
    <g class="bot-eyes" fill="#FFFFFF"><rect x="24" y="36" width="4" height="6" rx="2"/><rect x="36" y="36" width="4" height="6" rx="2"/></g>
    <path d="M29.5 44.5 q2.5 2 5 0" fill="none" stroke="#FFFFFF" stroke-width="1.6" stroke-linecap="round"/>
    <circle cx="19" cy="50" r="2.4" fill="#F2B8C6"/><circle cx="45" cy="50" r="2.4" fill="#F2B8C6"/>
  </g></svg>`;
function botHtml() {
  return `<div class="bot" id="bot">
    <section class="bot-panel" id="botPanel" role="dialog" aria-label="LG 봇 하우니" hidden>
      <header class="bot-head">${BOT_SVG}<div><b>하우니</b><span>LG 봇 · 말로 꾸미기</span></div>
        <button class="bot-x" id="botClose" aria-label="닫기">×</button></header>
      <div class="bot-log" id="botLog" aria-live="polite">
        <div class="msg hb"><p>안녕하세요, 하우니예요! 어떻게 살고 싶은지 말해 주면 이 집에 맞춘 배치를 1·2·3번으로 보여 드려요. 마음에 드는 번호를 고르면 가구·LG 가전·벽지까지 한 번에 놓여요. 방 사진을 붙여도 돼요.</p></div>
      </div>
      <div class="chips bot-ex" id="botEx"></div>
      <div class="bot-photo-prev" id="botPhotoPrev" hidden></div>
      <form class="bot-form" id="botForm"><label class="bot-photo" title="사진 붙이기"><input type="file" id="botPhoto" accept="image/jpeg,image/png,image/webp" hidden>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 8h3l2-2.5h6L17 8h3v11H4z" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/><circle cx="12" cy="13" r="3.5" fill="none" stroke="currentColor" stroke-width="1.6"/></svg>
          <span class="sr">사진 붙이기</span></label><input id="botIn" maxlength="500" autocomplete="off" placeholder="예) 호텔 같은 침실, 가전은 300만 원 안" aria-label="하우니에게 말하기">
        <button class="primary" aria-label="보내기">보내기</button></form>
    </section>
    <div class="bot-hint" id="botHint" hidden><button class="bot-hint-main" data-open title="하우니 제안 보기"><span></span><b>보기</b></button><button class="bot-x" data-pass aria-label="제안 닫기">×</button></div>
    <button class="bot-btn" id="botBtn" aria-expanded="false" aria-controls="botPanel" title="하우니에게 말로 꾸미기">${BOT_SVG}<span class="bot-tip">말로 꾸며 볼까요?</span></button>
  </div>`;
}
