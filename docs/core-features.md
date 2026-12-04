# LG HouseTwin 핵심 기능 명세표

> 우리 집을 3D로 만들고, 그 안에 LG 가전을 놓아 보고, 들어가는지·어울리는지·살기 좋은지 미리 확인하는 서비스

- 기준일: 2026-12-04 (저장소 main 기준, 코드에 있는 기능만 적었다)
- 바로 써 보기: https://housetwin.pages.dev
- 폼보드에 옮길 때는 **1. 한눈에 보기** 표를 그대로 쓰고, 기능별 자세한 내용은 **3. 기능 명세**에서 골라 쓴다.

**상태 표시**

| 표시 | 뜻 |
|---|---|
| ● 운영 중 | 웹(housetwin.pages.dev)과 서버에 모두 반영돼 지금 쓸 수 있다 |
| ◐ 반영 대기 | main에는 들어갔고 웹 화면은 바뀌었지만, 서버 업데이트가 남았다 |
| ○ 진행 중 | 만들고 있거나 아직 안 된 부분 |

---

## 1. 한눈에 보기 (판넬용)

| # | 핵심 기능 | 한 줄 소개 | 고객이 얻는 것 |
|---|---|---|---|
| 1 | 우리 집 3D 만들기 | 도면 사진이나 아이폰 스캔 한 번으로 우리 집이 3D가 된다 | 줄자 없이, 방문 없이 우리 집 그대로 |
| 2 | LG 가전 놓아 보기 | 실제 판매 중인 LG 가전 436개 모델을 3D로 놓고 문까지 열어 본다 | 매장에 가지 않아도 우리 집에 둔 모습 |
| 3 | 설치 판정 | 놓는 순간 들어가는지, 안 들어가면 무엇을 얼마나 띄워야 하는지 한 문장으로 | 사고 나서 "안 들어가요"가 없다 |
| 4 | 빌트인 주방 설계 | 벽과 가전만 고르면 하부장·상부장·키큰장 배치안을 자동으로 | 맞춤 주방을 직접 그려 볼 수 있다 |
| 5 | 하우니 AI 추천 | 말로 취향을 적으면 가전·벽지·바닥 조합을 3D에 한 번에 | 고민하는 시간을 줄여 준다 |
| 6 | 살아 보기 | 실사 사진, 1인칭 걸어 보기, 채광·와이파이·동선 | 살기 전에 살아 본다 |
| 7 | 저장·신청·혜택 | 저장하고, 할인 반영한 가격으로 구매·설치 신청 | 고른 그대로 바로 신청까지 |

---

## 2. 서비스 구조와 사용 기술

```
 고객 (웹 · 휴대폰 홈 화면 앱)          Claude Code · Codex (대화로 꾸미기)
        │                                       │
   웹 화면 (three.js 3D)                    MCP 서버 (표준 MCP 도구 20개)
        │                                       │
        └──────────────► FastAPI 서버 ◄──────────┘
                          │  모든 상태 변경은 core.Service 한 곳에서 (웹 ↔ 대화 동기화)
        ┌─────────────────┼──────────────────┬──────────────────┐
   변환기(worker)      판정·추천(recommender)   시뮬레이션(sim)       생성형 AI
   USDZ·도면 → 3D      설치 판정·맞춤장·조합     채광·와이파이·동선     도면 읽기·말 해석·실사
```

| 구분 | 사용 기술 |
|---|---|
| 웹 | 빌드 없는 정적 SPA, three.js 0.160.0(내장, 오프라인 가능), PWA(서비스 워커) |
| 서버 | Python 3.11+, FastAPI, SQLite, uv |
| 3D 변환 | usd-core(pxr)로 USDZ 읽기, glb 생성, Blender 5 헤드리스 렌더 |
| 생성형 AI | OpenAI(도면 읽기 gpt-5-mini, 말 해석, 실사 이미지 gpt-image), Claude 키가 있으면 Claude도 쓸 수 있게 |
| AI 연결 | MCP(stdio, Streamable HTTP + 토큰) — Claude Code·Codex에서 같은 집을 대화로 꾸미기 |
| 배포 | 웹 Cloudflare Pages(main 자동 배포), API 서버 AWS Lightsail |
| 품질 | 서버 테스트 3,525개(pytest), 웹 테스트 303개(node) |

**원칙**: 판정·점수·가격 계산은 전부 코드가 한다. AI는 그림을 읽거나 말을 조건으로 옮기는 일만 하고, 키가 없거나 실패하면 규칙으로 대신한다. 제품 값은 LGE.COM에서 확인한 것만 쓰고 모르면 비워 둔다.

---

## 3. 기능 명세

### A. 우리 집 3D 만들기

| ID | 기능 | 설명 | 고객 가치 | 기술 구현 (파일 · API) | 상태 |
|---|---|---|---|---|---|
| F-A1 | 도면만으로 3D | 도면 사진(JPG·PNG·PDF) 한 장으로 벽·문·창을 치수대로 세운다. 방 이름, 발코니 통창, 문 열림 방향까지 | 집 도면만 있으면 바로 시작 | AI(OpenAI 비전)는 도면에서 벽·문·창 좌표와 치수 글자만 읽고, 벽 곧게 펴기·모서리 맞추기·치수 맞추기는 Python이 계산 · `core/plan_read.py`, `worker/plan_room.py`, `plan_dims.py`, `plan_doors.py`, `plan_spaces.py` · `POST /api/projects/from-plan` | ● 운영 중<br>◐ 방 이름·통창·문 방향(12/04)<br>○ 정확도 추가 개선 중 |
| F-A2 | 스캔만으로 3D | 아이폰 LiDAR 스캔(UGScan, USDZ)을 올리면 벽·문·창·가구가 3D로. 방 이름, 바닥 모양, 가전 모양까지 | 측정 없이 실제 집 그대로 | usd-core로 USDZ 요소를 분류해 내부 표준 `room.json`(m 단위)으로 바꾸고 glb 생성 · `worker/converter.py`, `glb.py`, `rooms.py` · `POST /api/projects` | ● 운영 중<br>◐ 방 이름·바닥·가전 모양(12/04) |
| F-A3 | 도면 + 스캔 합치기 | 도면은 집 뼈대(벽·문·창·바닥), 스캔은 가구·실제 모습·천장 높이. 스캔이 도면 어디인지 자동으로 찾고, 틀리면 끌어서 맞춘다 | 집 전체 구조와 실제 모습을 한 번에 | 겹치기·벽 길이 보정은 서버 계산 · `recommender/planfit.py`, `apps/web/js/planfit.js` · `PUT /api/projects/{pid}/floorplan/place` | ● 운영 중<br>◐ 도면 방 이름·문 방향(12/04) |
| F-A4 | 도면과 스캔이 다를 때 | 크게 다른 벽은 스캔대로 먼저 맞추고 3D 위에 한 줄씩 알려 준다. '도면대로'로 되돌릴 수 있다 | 어느 쪽이 맞는지 고객이 고른다 | `recommender/plandiff.py`, `apps/web/js/plandiff.js` · `PUT /api/projects/{pid}/floorplan/choice` | ● 운영 중 |
| F-A5 | 3D로 만들기 흐름 | 올리는 동안 우리 집 설문(가족·보유 가전)을 먼저 묻고, 끝나면 모형 작업대 위에 집이 지어지는 그림과 진행 게이지 | 기다리는 시간도 의미 있게 | 게이지는 실제 신호만 따라감(올린 바이트 → 서버 단계) · `apps/web/js/makeflow.js`, `makescene.js`(아이소메트릭 그림) · `GET /api/progress/{job}` | ● 운영 중 (12/04) |
| F-A6 | 벽 재기 | 벽 하나만 줄자로 재서 넣으면 집 전체 크기가 그 값에 맞춰진다 | 정확도가 더 필요할 때만, 한 번만 | `apps/web/js/measure.js`, `core/service.py` · `PUT /api/projects/{pid}/walls/{wid}/measured` | ● 운영 중 |
| F-A7 | 샘플 집 체험 | 스캔·도면 없이 샘플 집으로 바로 써 본다 | 처음 와도 바로 체험 | `data/samples/*.usdz` · `GET /api/samples/{name}` | ● 운영 중 |

### B. LG 가전 고르고 놓기

| ID | 기능 | 설명 | 고객 가치 | 기술 구현 (파일 · API) | 상태 |
|---|---|---|---|---|---|
| F-B1 | LG 가전 카탈로그 | 냉장고·김치냉장고·세탁기·인덕션·식기세척기·TV 등 21개 품목, 436개 모델. 대분류(주방/세탁·의류/TV·거실/공기·청소) → 품목 → 단계별 필터 | 쇼핑몰처럼 익숙하게 고른다 | 치수·가격·에너지 등급·판매 상태는 LGE.COM에서 확인한 값만(출처 URL·확인일 기록) · `data/catalog/products.json`, `apps/web/js/options.js`, `filters.js` · `GET /api/catalog`, `/api/catalog/find` | ● 운영 중 |
| F-B2 | 3D에 놓고 옮기기 | 눌러서 놓기, 1 cm 단위 끌기, 회전 링(45° 자석), 벽에 붙이기, 벽걸이, 여러 개 선택·묶기, 고정, 되돌리기 | 큰 회사 플래너처럼 쉬운 조작 | three.js · `apps/web/js/snap.js`, `rotring.js`, `wallsnap.js`, `wallmount.js`, `collide.js`, `surfmove.js` · `POST·PATCH /api/projects/{pid}/placements`, `/groups`, `/move-many` | ● 운영 중 |
| F-B3 | 문·서랍 열어 보기 | 냉장고 문, 식기세척기 문·랙, 김치냉장고 서랍·뚜껑, 오븐 문·트레이, 세탁기 문을 하나씩 닫힘·중간·완전 열림으로 | 문 열 공간이 충분한지 눈으로 확인 | 모델의 문 부품(rig)을 돌리거나 당김, 간섭 판정은 기존 판정 코드 결과만 표시 · `apps/web/js/doorpanel.js`, `apps/web/js/rigs/`, `kitchen.js` | ● 운영 중 |
| F-B4 | 실제 모양 3D 모델 | 제품마다 실제 모양·색에 맞춘 3D 모델 | 우리 집에 둔 모습이 진짜처럼 | 전달받은 모델 묶음(glb)을 SKU별로 연결, 사진 보고 색·모양 맞춤(LG 공식 3D는 아님) · `apps/web/models/products/handoff.json` | ● 운영 중 |
| F-B5 | 에너지 등급·재질 | 에너지 등급 라벨 배지, 금속·유리 반사 | 상세 페이지 없이 바로 비교 | LGE.COM 스펙 표 값만 · `apps/web/js/energy.js` | ● 운영 중 |

### C. 설치 판정

| ID | 기능 | 설명 | 고객 가치 | 기술 구현 (파일 · API) | 상태 |
|---|---|---|---|---|---|
| F-C1 | 들어가는지 판정 | 놓는 순간 판정. 치수, 설치 여유, 문 열림, 통로, 겹침까지 본다. 안 들어가면 무엇을 얼마나 띄워야 하는지 한 문장으로 | 사고 나서 안 들어가는 일이 없다 | 결정론적 규칙(같은 입력이면 같은 결과), AI는 계산하지 않음 · `recommender/fit.py`, `gaps.py`, `collide.py`, `docs/specs/fit-rules.md` · `POST /api/projects/{pid}/pose-check`, `GET /install-check` | ● 운영 중 |
| F-C2 | 설비 확인 | 콘센트·급수·배수 위치를 찍고, 보유 가전 위치와 함께 연결 조건을 따로 판정. 설치 전 확인 목록(확인됨·확인 필요·안 들어감) | 기사 방문 전에 미리 알 수 있다 | 공간 판정과 설비 판정을 분리 · `recommender/utility.py`, `install.py`, `apps/web/js/homeinfo.js` · `/pins`, `GET /utility-check` | ● 운영 중 |
| F-C3 | 구매 및 설치 신청 | 오른쪽 패널에 판정 + 가격 합계 + 신청 버튼. 기사가 신청을 받아 확인 | 고른 그대로 바로 신청 | `POST /api/projects/{pid}/install-request`, `GET /api/requests` | ● 운영 중 |

### D. 빌트인 주방·맞춤가구

| ID | 기능 | 설명 | 고객 가치 | 기술 구현 (파일 · API) | 상태 |
|---|---|---|---|---|---|
| F-D1 | 가전 맞춤장 | 놓은 가전을 감싸는 장을 공식 설치 기준으로 먼저 만들고, 항목별 검토 카드로 보여 준다 | 빌트인 가전이 장에 딱 맞는지 확인 | `recommender/bay.py`, `cabinet.py`, `fronts.py`, `data/catalog/install_rules.json` · `POST /api/projects/{pid}/cabinets` | ● 운영 중 |
| F-D2 | 벽면 맞춤가구 자동 설계 | 범위 → 벽 → 가전 여러 개 → 배치안 미리보기 → 적용. 하부장·상부장·키큰장, 연속 상판·걸레받이, 늘이기 핸들, 되돌리기 50번 | 주방 설계를 직접, 몇 번의 선택으로 | 서버 규칙 엔진(같은 입력이면 같은 결과) · `recommender/assembly.py`, `runs.py`, `autofill.py`, `layout_score.py`, `data/rules/builtin_layout.json`, `apps/web/js/planflow.js`, `wallrun.js` · `POST /assembly/plans`, `/runs/preview` | ● 일자형 운영 중<br>○ ㄱ·ㄷ·11자·코너 연결 |
| F-D3 | 쿡탑·후드·아일랜드 | 인덕션을 놓으면 맞는 후드 후보, 아일랜드와 상판 색 | 주방 핵심 조합을 한 번에 | `recommender/cooktop_install.py` · `POST /cooktops/{plid}/hood` | ● 운영 중<br>○ 싱크볼·인덕션·천장 마감 다듬는 중 |
| F-D4 | 우리 집 추천 조합 | 주방 탭 맨 위에 서버 규칙으로 만든 조합 카드. 미리보기 → 적용 | 처음부터 그리지 않아도 된다 | `apps/web/js/homecombos.js` · `/assembly/candidates`, `/kitchen/cases` | ● 운영 중 |

### E. 하우니 AI 추천

| ID | 기능 | 설명 | 고객 가치 | 기술 구현 (파일 · API) | 상태 |
|---|---|---|---|---|---|
| F-E1 | 하우니 | LG 도우미 봇. 첫 안내 투어, 내게 맞는 가전 묻기(눌러서 답하기), 꾸민 집에 더하면 좋은 것 | 처음 써도 길을 잃지 않는다 | 대화 해석은 규칙, 제품·자리·가격은 서버 코드 · `apps/web/js/hauni.js`, `tour.js` | ● 운영 중 |
| F-E2 | 말로 꾸미기 | "화이트 우드 톤 미니멀"처럼 말로 적으면 벽지·바닥·가전 색을 맞춰 준다 | 전문 용어 없이 취향대로 | AI는 말을 스타일 키워드로만 옮기고, 어울림 점수는 코드 · `core/ai_style.py`, `recommender/finishes.py`, `cmf.py` · `POST /api/projects/{pid}/style/ai` (키 없으면 규칙) | ● 운영 중 |
| F-E3 | 조합 추천·자동 배치 | 가전 종류 + 목표 가격 + 분위기 → 가구·가전·벽지가 다 들어간 조합 2~3개 → 누르면 3D에 한 번에 | 여러 개를 한 번에 놓아 본다 | AI는 컨셉(이름·이유·색)만, 제품 고르기·자리·가격 합계는 코드 · `core/combos.py`, `recommender/layout.py` · `POST /combos`, `/auto-place` | ● 운영 중 |
| F-E4 | 생활에 맞는 용량 | "맞벌이 4인 가족, 장은 주말에"처럼 적으면 맞는 용량을 계산 | 우리 가족에 맞는 크기 | AI는 사실만 뽑고, 용량은 LGE.COM 가이드 숫자로 계산 · `core/ai_life.py`, `recommender/lifestyle.py` | ● 운영 중 |
| F-E5 | 대화로 꾸미기(MCP) | Claude Code·Codex에서 말로 시키면 같은 집이 바뀌고 웹 화면도 2초 안에 갱신 | 어떤 AI 도구에서도 같은 집 | 표준 MCP 도구 20개(방 보기·제품 찾기·판정·배치·채광·와이파이·동선·렌더) · `services/mcp-server` | ● 운영 중 (로컬·토큰 필요) |

### F. 꾸미고 살아 보기

| ID | 기능 | 설명 | 고객 가치 | 기술 구현 (파일 · API) | 상태 |
|---|---|---|---|---|---|
| F-F1 | 벽·바닥 꾸미기 | 방마다 벽 색 칠하기, 바닥재 고르기, 실제 같은 질감 | 리모델링 전후를 비교 | 질감은 캔버스로 직접 그림(사진 미사용) · `apps/web/js/finishes.js` · `PUT /walls/{wid}/material`, `POST /finishes` | ● 운영 중 |
| F-F2 | 가구 놓기·치우기 | 소파·침대·수납·가벽 같은 일반 가구, 스캔된 가구는 치우고 되돌리기 | 이사 후 모습까지 그려 본다 | LG 가전과 같은 판정 사용 · `core/decor.py` · `GET /api/decor`, `POST /furniture/clear` | ● 운영 중 |
| F-F3 | 실사로 보기 | 지금 3D 화면을 사진처럼 바꾼다. LG 제품은 실제 색·모양 그대로 | 완성된 집을 사진으로 | 이미지 AI(gpt-image) + 제품 자리 마스크로 3D 색 다시 얹기, 실패하면 서버 Blender 렌더 · `core/photoreal.py` · `POST /photoreal`, `/render` | ● 운영 중 |
| F-F4 | 걸어 보기 | 1인칭으로 집 안을 걷는다. 키보드·끌어서 둘러보기, 벽·가구 충돌, 방 사이 이동, 옆에 평면도 | 실제 동선 느낌 그대로 | `apps/web/js/walk.js`, `stops.js` | ● 운영 중 |
| F-F5 | 채광 | 주소를 넣으면 위치·방향을 잡아 시간대별로 볕 드는 자리와 그림자를 보여 준다 | 해가 어디로 드는지 미리 | 태양 위치 계산 + 창 투영 · `sim/solar.py`, `daylight.py`, `geocode.py`(OpenStreetMap) · `PUT /site`, `GET /sim/daylight` | ● 운영 중 |
| F-F6 | 와이파이 | 공유기를 놓으면 방마다 신호 세기, 가장 좋은 자리 추천 | 공유기 자리 고민 끝 | 거리·벽·금속 가전 감쇠 모델 · `sim/wifi.py` · `GET /sim/wifi`, `/sim/wifi/best` | ● 운영 중 |
| F-F7 | 동선 | 현관에서 각 공간까지 최단 경로, 좁은 통로 표시, 3D 사람이 직접 걷는다 | 가전 놓은 뒤에도 지나다닐 수 있는지 | 바닥 격자 A* 경로 · `sim/flow.py`, `apps/web/js/walker.js` · `GET /sim/flow` | ● 운영 중 |

### G. 저장·계정·보안·혜택

| ID | 기능 | 설명 | 고객 가치 | 기술 구현 (파일 · API) | 상태 |
|---|---|---|---|---|---|
| F-G1 | 저장·불러오기 | 저장은 덮어쓰기, 다른 이름으로 저장은 새로. 자동 저장, 최근 집, 지우면 5초 되돌리기 | 여러 안을 만들어 비교 | `apps/web/js/account.js` · `/api/projects/{pid}/saves`, `/saves/{sid}/restore` | ● 운영 중 |
| F-G2 | 계정·구글 로그인 | 고객은 바로 가입, 기사는 서비스센터·사번을 받아 관리자 승인 후 사용. 구글 로그인(같은 이메일이면 기존 계정과 연결) | 고객과 기사가 같은 집을 본다 | 비밀번호 scrypt 저장, 로그인 토큰은 해시만 저장, 구글 ID 토큰 확인 · `core/accounts.py`, `google_auth.py` · `/api/auth/*`, `/api/admin/technicians` | ● 운영 중<br>○ 구글 로그인 일반 공개 전 |
| F-G3 | 집 링크 잠금 | 집을 바꾸는 요청은 그 집 링크를 가진 사람이나 주인·기사·관리자만. 도면 AI 읽기는 시간당 횟수 제한. 최근 집은 로그인한 사람 것만 | 내 집 설계를 남이 못 바꾼다 | API 앞단 문지기 · `api/gate.py`(SHARE_GATE) | ◐ 반영 대기 |
| F-G4 | 할인 혜택 | 쿠폰가·단짝 번들가는 합계에 반영, 카드·간편결제 할인은 "○○로 결제 시 최대 ○○원 더"로 따로, 다품목 혜택은 목록으로 | 실제로 낼 금액을 바로 안다 | LGE.COM 할인 시트 값만, 금액 계산은 코드 · `recommender/benefits.py`, `apps/web/js/benefit.js`, `data/catalog/discounts.json` · `GET /api/catalog/benefits` | ● 운영 중 |
| F-G5 | 앱처럼 설치 | 휴대폰·PC 홈 화면에 설치, 새 버전은 알아서 반영 | 앱 스토어 없이 앱처럼 | PWA, 서비스 워커 · `apps/web/js/install.js`, `apps/web/sw.js` | ● 운영 중 |

---

## 4. 아직 안 된 것 (12/04 기준)

| 구분 | 내용 |
|---|---|
| 3D 만들기 | 도면만으로 만든 집의 정확도를 단계별로 더 다듬는 중 |
| 빌트인 주방 | ㄱ·ㄷ·11자·아일랜드형 자동 설계와 코너 연결, 팬트리·오븐장 자동 배치, 상판 타공을 3D에 그리기, 천장 단차 |
| 빌트인 주방 | 싱크볼·인덕션·천장 마감 다듬는 중 |
| 서버 반영 | 집 링크 잠금, 도면·스캔 방 이름과 문 열림 방향은 main에만 있고 서버 업데이트가 남았다 |
| 계정 | 구글 로그인은 테스트 모드라 일반 공개 전(개인정보 처리방침 페이지 필요) |
| 스캔 앱 | 자체 아이폰 스캔 앱은 아이디어 단계(지금은 UGScan으로 스캔) |

## 5. 참고 문서

- 기획: `기획.md` · 구현 계획: `plan.md`
- 구성요소 스펙: `docs/specs/` (판정 규칙 `fit-rules.md`, API `api.md`, MCP `mcp-tools.md`, 화면 `web.md`)
- 빌트인 자동 설계: `docs/builtin-layout/`
- 배포: `docs/deploy.md`
