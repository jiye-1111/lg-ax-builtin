# 벽면 기반 빌트인 자동 설계 — 전체 계획

HouseTwin을 "장 하나씩 놓는 프로그램"에서 "공간에 맞는 빌트인 조합을 먼저 만들어 주고 고객은 고치기만 하는 서비스"로 바꾼다.
규칙과 근거는 [RULES.md](RULES.md), 단계별 진행은 [PROGRESS.md](PROGRESS.md)에 적는다. 이 문서는 단계가 끝날 때마다 고친다.

## 원칙

- 설계 엔진은 LLM 없이 돈다. 같은 공간·제품·조건·설정이면 같은 결과가 나온다 (`recommender/autofill.py`, 순수 함수).
- 좌표·치수·설치 가능 여부·충돌·가격·할인은 코드와 데이터가 정한다. 하우니는 요구사항을 뽑아 엔진을 부르고 결과를 설명만 한다.
- 제조사 설치 기준은 `data/catalog/install_rules.json`(모델별, LGE.COM 확인)만 쓴다. 모르면 `확인 필요`. 설계 기본값은 `data/rules/builtin_layout.json`에 근거와 같이 모으고 언제든 바꿀 수 있다.
- 가전 3D 모델과 크기는 건드리지 않는다. 장만 파라메트릭으로 만든다 (이미 `cabinet.js`·`cabinet3d.js`가 상자 부재로 만든다).
- 기존 독립 배치·벽면 맞춤가구 편집기·저장 데이터는 그대로 쓴다. 새 구조는 그 위에 얹는다.
- 특정 샘플 집에만 맞춘 배치를 만들지 않는다. 테스트는 합성 벽 여러 개와 실제 스캔 한 집으로 한다.

## 지금 있는 것 (Phase 0 분석)

| 영역 | 위치 | 이번에 쓰는 방식 |
|---|---|---|
| 배포 | Cloudflare Pages(정적 `apps/web`) + Lightsail FastAPI | 엔진은 서버 Python. 웹은 결과를 그린다 |
| 장면 저장 | 서버 SQLite `project.scene_state` | `scene_state.kitchen_assembly` 추가 (schema_version 1) |
| 벽면 세트 | `recommender/runs.py`, `core/service_runs.py`, `apps/web/js/wallrun.js` | 자동 채움 결과를 이 세트(`cab_runs`)로 만든다 → 편집기·판정·되돌리기가 그대로 동작 |
| 파라메트릭 장 | `recommender/cabinet.py`(KINDS·부재), `apps/web/js/cabinet.js`(부재 배치), `cabinet3d.js`(상자 메시) | 그대로. 폭이 바뀌면 문짝 수만 다시 정한다 |
| 가전 매입부 | `recommender/bay.py`, `niche.py`, `install_rules.json`, `_run_cfg → suggest` | 가전 장 치수는 모델별 공식 기준으로만 |
| 천장 마감 | `runs._fills` (`top_fill_mm`) | 그대로. 상부장은 천장을 알면 키운다 |
| 주방 케이스 | `core/service_kitchen.py` (`_base_row`, `_layouts`) | Phase 3에서 이 케이스를 새 엔진으로 바꾼다 |
| 판정 | `_rejudge_all`, `cab_check`, 문 열림 `kitchen.js doorReport` | 그대로 |
| 가격·할인 | `service_kitchen` 케이스 (`discounts.json`) | Phase 4 추천 카드에서 그대로 쓴다 |
| 하우니 | `kitchenplan.js` → `/kitchen/*`, 정규식 해석(`kitchen_say`). MCP 도구 20개에 장·벽 도구는 없음 | Phase 5 |

### 위험과 대응

- 세트를 손으로 고치면 설계안과 어긋날 수 있다 → 세트가 바뀔 때마다(`_run_apply`, `_runs_sync`, 세트 삭제) 상판·걸레받이를 지금 장 자리로 다시 계산한다(`_asm_refresh`).
- 같은 벽에 손으로 만든 세트가 있으면 → 자동 채움은 미리보기만 보여 주고, 적용하면 그 세트를 설계안으로 바꾼다. 미리보기는 저장하지 않는다.
- 카탈로그에 빌트인 설치 치수가 거의 비어 있다 (빌트인 104개 중 `required_space_mm` 0개, 타공 4개). 기준 있는 모델만 장 치수를 맞추고 나머지는 `확인 필요`로 둔다.

## 데이터 (설계 기준)

`scene_state.kitchen_assembly`가 기준 데이터다. 3D 장은 여기서 만든 벽면 세트의 결과다.

```
KitchenAssembly {schema_version, assembly_id, layout: straight|…, style, status, locks[],
  runs: [WallRun]}
WallRun {run_id(= cab_runs의 세트), wall_id, tall_side, span_mm, ends{l,r}, ceiling{state, mm}, fill_rate, apps,
  cabinets: [CabinetModule], slots: [ApplianceSlot], finishes: FinishComponent, issues}
CabinetModule {module_id, placement_id, type, kind, preset, tier, s0, w, h, d, variable, min_w, max_w, doors, locked, fill}
ApplianceSlot {slot_id, module_id, placement_id, appliance, sku, recommended, required_space_mm, status}
FinishComponent {countertops[{s0, s1, thk, overhang, depth, y0, joints[], cutouts[], box}],
  plinths[{s0, s1, h, appliance, state, box}], fillers[], end_panels[], ceiling_fills[]}
```

- 단위 mm, 정면도 좌표 s는 그 벽 왼쪽 안쪽 모서리가 0 (`runs.py`와 같음). `box`는 3D로 그릴 세계 좌표 상자(m).
- 상판·걸레받이를 맡은 장에는 `cab.asm = {id, counter, plinth}`를 붙이고, 그 장의 상판·걸레받이는 3D에서 숨긴다(`cabinet.js layout`). 장 치수와 판정은 그대로다. 연속 상판·걸레받이는 `viewer.setAssembly`가 그린다.
- 예전 저장본은 `kitchen_assembly`가 없고 그대로 열린다. 스키마가 바뀌면 `assembly.migrate`에서 올린다.

## API

| 요청 | 하는 일 |
|---|---|
| `GET /api/projects/{pid}/assembly` | 설계안 (없으면 null) |
| `POST /api/projects/{pid}/assembly/autofill/preview` | `{wall_id, tall_side?, apps?}` 사본에 채워 보고 결과·사본 장면을 돌려준다. 저장 안 함 |
| `POST /api/projects/{pid}/assembly/autofill` | 확정 |
| `POST /api/projects/{pid}/assembly/swap/preview` | `{run_id, slot_id, sku}` 가전 교체 후 재조정 미리보기 |
| `POST /api/projects/{pid}/assembly/swap` | 확정. 안 맞으면 저장하지 않고 까닭과 대안(반대쪽 배치)을 돌려준다 |
| `POST /api/projects/{pid}/assembly/candidates` | `{apps?}` 이 집 기본 조합 최대 4개 (유형·레이아웃·점수·근거·확인 필요·벽마다 구성). 저장 안 함 |
| `POST /api/projects/{pid}/assembly/candidates/preview` | `{spec, apps?}` 고른 조합을 사본에 적용한 장면 |
| `POST /api/projects/{pid}/assembly/candidates/apply` | 확정. 조합이 쓰는 벽의 세트만 바꾸고 독립 설계안으로 저장 |

`apps`를 안 주면 카탈로그 후보 맨 앞 모델(공식 기준 있는 모델 먼저)을 `recommended: true`로 쓴다. 지어낸 모델·가격은 없다.

## 화면

- 벽면 맞춤가구 편집기에 `이 벽 자동 채우기` 버튼. 누르면 미리보기(저장 안 함)와 요약(가전·하부 구성·상판·걸레받이·틈막이판·채움률·천장·확인 필요), `이대로 적용` / `키큰장을 반대쪽으로` / `취소`.
- 설계안 벽이면 `빌트인 조합 가전` 카드에서 냉장고·식기세척기·인덕션을 바꾼다. 미리보기 → 적용.

## 단계

| 단계 | 내용 | 상태 |
|---|---|---|
| 0 | 기존 코드 분석, 재사용 범위, 위험 | 완료 |
| 1 | KitchenAssembly·WallRun·CabinetModule·ApplianceSlot·FinishComponent, 파라메트릭 가변 모듈(폭 → 문짝 수), 연속 상판·걸레받이 계산 | 완료 |
| 2 | 일자형 벽 자동 채움, 천장 마감, 틈막이판·측면 마감, 가전 교체 재조정, 편집기 버튼, 연속 상판 3D | 완료 (검증은 PROGRESS) |
| 3 | ㄱ·ㄷ·11자·아일랜드, 코너 연결, 후보 평가(동선 35·작업대 20·수납 20·구조 유지 15·디자인 10), 기본 조합 3~4개, 중복 제거 (반도형은 다음) | 엔진·API 완료 |
| 4 | 추천 조합 사이드바, 미리보기·독립 저장, 모듈 폭·종류·삭제·잠금, 설계안 전체 색, 되돌리기 | 대부분 완료 (상하부 다른 색·손잡이는 다음) |
| 5 | 레퍼런스 분석 스키마·검증, 사진 분석 모델 분리, 기본 레퍼런스 5개(사진 분석), 우리 집 구조로 변환, 반영·변경·제외 표시 | 완료 (하우니 명령 연결·사진 분석 API 실제 호출은 다음) |
| 6 | 통합 검증·회귀·성능 | |

### Phase 3 이후 메모

- 레이아웃 탐색은 지금 `autofill.zones()`(높이 구간별 빈 구간)를 벽마다 돌리고 이어진 벽(코너)을 묶어 시작한다. 코너장(`corner` kind)은 이미 있다.
- 평가는 계산되는 지표만 쓴다: 동선은 `service_kitchen._flow`(walk_flow), 작업대는 연속 상판 길이, 수납은 장 부피, 디자인은 앞선 정렬·빈틈·마감 일관성. 계산 못 하는 항목은 점수를 비운다.
- 후보 다양성: 가전 순서·키큰장 쪽·레이아웃이 같은 후보는 하나로 본다 (색만 다른 것은 같은 후보).
