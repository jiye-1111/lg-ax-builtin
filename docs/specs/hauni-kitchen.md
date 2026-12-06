# 하우니로 주방 만들기 (빌트인 주방 비교)

첫 화면 '최근에 만든 집' 제목 옆 '하우니로 시작'(집이 하나면 바로 열고, 여럿이면 카드를 눌러 고른다)이나 하우니 대화의 '하우니로 주방 만들기'로 시작한다. 벽을 고른다고 장이 생기지 않는다. 비교안은 여기서 고르고 비교를 눌렀을 때만 만든다.

```
무엇을 들일지(need) → 품목별 후보 카드 → 여러 모델 고르기(picks) → 비교안(케이스) → 미리 보기 → 이 안 적용
```

- 서버: `services/core/core/service_kitchen.py` (KitchenMixin), 계산: `services/recommender/recommender/kitchen_cases.py`
- 화면: `apps/web/js/kitchenplan.js` (하우니 대화 안 카드 + 3D 아래 미리 보기 막대)
- 상태: `scene_state.hauni_kitchen` = `{brief:{need, owned, purpose}, picks:{slot:[sku…]}, qty, cases, compare, home, applied}`. 새로 고쳐도 비교안을 다시 연다.

## 품목(slot)

| slot | 품목 | 카탈로그 category | 맞춤장 프리셋 |
| --- | --- | --- | --- |
| refrigerator | 냉장고 | refrigerator | bay_fridge |
| kimchi | 김치냉장고 | kimchi_refrigerator | bay_fridge |
| dishwasher | 식기세척기 | dishwasher | bay_dishwasher |
| cooktop | 인덕션 | cooktop | bay_cooktop |

## 묻는 것

공간·벽·문·창·스캔 가구는 집에서 읽는다 (`space.walls` = 2 m 넘는 벽, 긴 순서). 묻는 것은 '무엇을 들일지'(need) 하나뿐이고, 이미 정했으면 묻지 않는다. 온보딩의 구매 예정 품목·모델은 처음 시작할 때 가져오며, 이후에는 ‘구매 예정 목록 가져오기’로 추가한다. 보유 목록은 `owned_inventory`로 매번 읽어 보여 준다.

보유 모델과 같은 SKU를 고르더라도 기본은 새 구매다. 재사용할 때는 해당 보유품 id를 명시적으로 고른다 (`reuse: {SKU: [owned_id]}`). 빈 배열은 전량 새 구매다. 같은 모델의 보유 1대와 추가 구매 1대는 `qty: 2` + 보유품 id 1개로 표현한다. 현재 위치 유지 중인 보유품은 새 배치로 옮기지 않는다. 재배치를 원하면 우리 집 정보에서 이동 가능으로 바꿔야 한다.

## 후보 카드

품목마다 최대 6개. 판매 중(`on_sale`)이고 치수가 있는 카탈로그 모델만. 순서: 공식 설치 기준이 있는 모델 → 빌트인 → 핏(빌트인 룩) → 프리스탠딩 → 가격. 같은 제품군은 하나만(공식 기준 모델은 다). 카드에는 모델명·SKU·가격(없으면 '가격 확인 필요')·한 줄 이유·설치 기준 상태(공식 기준 / 기준 확인)를 보인다.

카드를 누르는 것과 하우니에게 말하는 것(`POST /kitchen/say`)은 같은 상태가 된다. 하우니의 말은 모델명(SKU)·품목·'두 대' 같은 말을 고른 상태로 바꾸기만 한다. 가격·판정·순위는 말에서 나오지 않는다.

## 비교안(케이스)

- 품목마다 한 모델씩 골라 곱집합: 냉장고 A·B × 인덕션 X·Y → A+X, A+Y, B+X, B+Y (4개). 같은 품목 후보는 한 주방에 같이 넣지 않는다. 두 대는 `qty`로 따로 말했을 때만.
- `case_id` = 품목·SKU·수량·옵션·명시적 보유품 id로 만든 해시 → 같은 조합은 한 번만, 같은 조합은 늘 같은 id.
- 품목마다 3개 모델까지 (케이스가 너무 많아지지 않게).

## 케이스마다 빌트인 배치

벽면 맞춤가구 세트(`docs/specs/wall-run.md`)를 그대로 쓴다. 판정·겹침·문 가림·창 가림은 그 코드(`_run_apply` → `_rejudge_all`)가 한다. 화면에서 고치는 것과 같은 검사다.

- 하부 줄: [냉장고장(들)] [3단 서랍장] [싱크 하부장 800 (스캔에 싱크가 없을 때만)] [식기세척기 자리 또는 여닫이 하부장] [인덕션 하부장] [여닫이 하부장]. 반대 순서(거울)도 본다.
- 상부 줄: 키큰장 위는 비우고, 인덕션 위는 후드장, 나머지는 600 mm 상부장. 창·문을 가리는 칸은 넣지 않는다.
- 벽마다 시작 자리 후보: 왼쪽 끝 · 오른쪽 끝 · 모서리에서 150 mm 띈 자리(키큰장 문이 옆 벽에 걸리지 않게) · 문·창 옆.
- 걸리는 것이 없는 배치를 2개까지 고른다. 없으면 가장 덜 걸리는 배치를 남겨 까닭을 보여 준다.
- 스캔한 싱크·가전·가구는 옮기지 않는다 (요청이 있을 때만).

## 순위: 배치 가능 → 동선 → 색상 (가중 평균 아님)

1. **배치 가능(tier)**: `blocked` = 문·창 가림, 벽 끝 넘음, 다른 것과 겹침, 공식 기준 불가 중 하나라도. `needs_check` = 공식 기준이 없거나 조건부(실측·설치 확인 필요). `ok` = 그 밖. 추천 칸(`compare.top`, 1~2개)에는 `ok`만 들어간다. `ok`가 없으면 '설치 가능'이라고 하지 않고 '실측·설치 확인이 필요한 대안'으로 보여 준다. 전부 `blocked`면 까닭과 바꿀 것을 보여 준다.
2. **동선**: 같은 단계 안에서만. 냉장고 앞 → 싱크 앞 → 인덕션 앞(장 앞면에서 0.45 m)을 10 cm 격자 위에서 실제로 걸어가는 길 (벽·아일랜드·가구를 가로지르지 않음). 지나가는 폭 0.6 m. 냉장고·식기세척기 문을 연 자리가 길을 막거나 0.5 m 넘게 돌아가게 하면 `door_blocks`. 공식 기준이 없어 '설계 비교용'으로 표시한다. 길이가 0.3 m 안으로 비슷하면 다음 단계로.
3. **색상**: 동선이 비슷할 때만. 지금은 색·구조 참고 자료가 없어 동점(`colour.score = null`)이고, 자리(`KitchenMixin._colour`)만 따로 둔다. 학습한 결과처럼 보이게 하지 않는다. 동점이면 `case_id` 순.

## 가격·할인

- 가격은 카탈로그의 LGE.COM 확인값(`price_krw`, `price_checked_at`, `source_url`)만. 없으면 '확인 필요'이고 합계 대신 '확인된 금액 소계'.
- 할인은 `data/catalog/discounts.json`에서 SKU·채널·기간·중복 가능·조건·출처·확인한 때가 다 있고 `verified`인 것만 계산에 넣는다. 나머지는 `discounts_unconfirmed`로 따로 보인다. 할인 시트에서 받은 LGE.COM 상품 쿠폰이 들어 있다(종료일 `상시` 가능). 시트 판매가가 지금 판매가와 다르면 계산에서 뺀다. 확인된 할인이 하나도 없는 케이스는 '확인된 할인 정보가 없어요 (확인 필요)' (docs/catalog-sources.md '할인').
- `owned_qty`와 `purchase_qty`를 구분하고 가격·할인은 새 구매 수량에만 적용한다. 전량 보유품이면 시장 가격을 몰라도 새 구매 합계는 0원이다. 구형 `brief.owned`는 SKU당 보유 1대로 해석하되, 명시적 `reuse`가 우선한다. 설치비는 확인된 자료가 생기면 따로 적는다 (지금 없음).
- 배치별 `purchase_source: owned | new`, `source_owned_id`를 저장한다. 구매 창·오른쪽 합계·다품목 혜택은 새 구매 배치만 집계한다. 같은 SKU라는 이유로 다른 새 제품을 제외하지 않는다. 설치 조건 검사는 보유품 재사용 배치에도 계속 적용한다.

## 미리 보기 → 적용

- `POST /kitchen/cases/{id}/preview` = 저장하지 않은 장면을 돌려준다. 화면은 3D에만 그리고, 미리 보는 동안 장을 고르거나 끌지 않는다.
- 비교한 뒤 집이 바뀌었으면(놓은 것·치운 것·철거한 벽) 그 케이스를 지금 집으로 다시 계산해 `stale: true`와 안내를 돌려준다. 예전 미리 보기를 덮어쓰지 않는다.
- 보유 목록 변경도 다시 검사한다. 선택 모델·배치 수량·재사용 선택이 바뀐 경우에는 이전 비교안을 적용하지 않고 다시 비교하도록 안내한다.
- '장 고쳐 보기'는 벽면 맞춤가구 편집기를 그 배치로 연다 (고칠 때마다 다시 미리 보고, 확정해야 저장).
- 보유품 id는 `RunApp.owned_id`로 수동 장 편집기에도 전달한다. 보유품 id 없이 SKU만 보유로 선언한 구형 비교안은 먼저 적용한 뒤 편집한다. 같은 모델로 장을 다시 설정해도 보유 출처를 유지한다. 보유품의 모델 변경은 새 제품 추가로 진행한다.
- 하우니에서 ‘장 고쳐 보기’를 누르면 서버 미리보기의 모듈 위치(`proposal_positions`)와 모든 하부·상부장을 전달한다. 제품 상세에서 장 하나를 만드는 기존 경로와 구분한다. 자동 설계안을 장 하나로 줄이지 않는다.
- `POST /kitchen/cases/{id}/apply` = 그 배치를 세트로 저장한다. 그 뒤에는 장·가전을 하나씩 옮기고 색을 바꿀 수 있다. 막힌 배치는 적용하지 않는다.

## API

| 메서드 | 경로 | 하는 일 |
| --- | --- | --- |
| GET | `/api/projects/{pid}/kitchen` | 지금 상태·묻는 것·후보·비교안 |
| PUT | `/api/projects/{pid}/kitchen/brief` | `{need, owned?, purpose?}` |
| PUT | `/api/projects/{pid}/kitchen/picks` | `{slot, skus(≤3), qty?(1~2), reuse?: {SKU: [owned_id]}}` |
| POST | `/api/projects/{pid}/kitchen/say` | `{text}` → `{reply, state}` |
| POST | `/api/projects/{pid}/kitchen/cases` | 비교안 계산·저장 |
| POST | `/api/projects/{pid}/kitchen/cases/{case_id}/preview` | `{layout}` → 저장 안 한 장면 |
| POST | `/api/projects/{pid}/kitchen/cases/{case_id}/apply` | `{layout}` → 저장 |

## 테스트

- `tests/unit/test_kitchen_cases.py`: 케이스·가격·할인·순위·동선
- `tests/integration/test_hauni_kitchen.py`: 묻기·후보·카드=말·4개 케이스와 새로 고침·추천 칸·가격·가진 가전·두 대·미리 보기/적용·낡은 미리 보기
- `tests/integration/test_kitchen_inventory.py`: 온보딩 연동·수량별 구매·고정/삭제/다른 집 보유품 차단·반전 배치·수동 장 편집·재열기
- `tests/web/installation-status.test.mjs`, `tests/web/purchasing.test.mjs`: 조건부·미확인 표시와 구매 대상 구분
- `tests/web/hauni-run-handoff.test.mjs`: 전체 설계안의 장 개수·위치·보유품 id를 수동 편집기로 전달
- `tests/e2e/hauni_kitchen.js`: 첫 화면부터 적용까지 실제 화면에서
