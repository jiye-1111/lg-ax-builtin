# 빌트인 자동 설계 진행 기록

단계가 끝날 때마다 아래 열 가지를 적는다. 계획은 [PLAN.md](PLAN.md), 규칙은 [RULES.md](RULES.md).

## 2026-12-02 · Phase 4 일부 (추천 조합 사이드바)

1. 구현: 주방 탭 맨 위 `우리 집 추천 조합`. 탭을 처음 열면 바로 조합을 만들고(카메라 이동·색 변경으로는 다시 만들지 않는다, `다시 만들기`만), 카드마다 유형·레이아웃·점수·벽별 구성·가전(추천 제품 표시)·예상 가전 금액(카탈로그 값만, 없으면 '가격 정보 없음', 할인 시트 쿠폰 적용 합계와 카드 결제일 할인 최대액)·추천 이유·확인할 것. `3D로 미리보기`(저장 안 함, 끄면 원래 장면) → `이 조합 적용`(독립 설계안 저장).
2. 바꾼 파일: 새로 `apps/web/js/homecombos.js`, `tests/web/homecombos.test.mjs`. 고침 `remodel.js`, `studio.css`, `sw.js`(v142, 셸에 homecombos.js).
4. 테스트: 웹 221 passed. 로컬 브라우저(새 테스트 집): 주방 탭 열면 카드 4장, ㄱ자 미리보기 → 끄기(원래 빈 집) → 다시 미리보기 → 적용, 서버에 layout l·벽 2개 저장 확인. 적용 뒤 카드가 미리보기 상태로 남던 것 고침.
5. 안 된 것(Phase 4 나머지): 카드 미리보기 썸네일 이미지(지금은 3D 미리보기 버튼), 벽면/모듈 선택 계층, 벽면 단위 재질 일괄 변경, 모듈 잠금, 모듈 삭제 후 채우기 선택지, 조합 단위 되돌리기.

## 2026-12-02 · Phase 3 (레이아웃 확장 + 기본 조합 추천)

1. 구현: 코너·마주 보는 벽 찾기, 일자·ㄱ자·ㄷ자·11자·일자+아일랜드 후보, 벽마다 맡는 기능(roles)·코너 자리 비우기·코너에서 시작하는 첫 작업대(lead), 후보를 사본에 실제로 채워 판정, 점수(계산 가능한 지표만), 구조 서명으로 중복 제거, 최대 4개(균형·수납·작업 공간·개방감), 미리보기·적용(독립 설계안, 임시 id → 저장 id).
2. 바꾼 파일: 새로 `core/service_layouts.py`, `recommender/layout_score.py`, `tests/unit/test_layout_score.py`, `tests/integration/test_layouts_api.py`. 고침 `recommender/autofill.py`(코너 끝·lead), `core/service_assembly.py`(벽별 spec), `core/service_runs.py`(미리보기 id가 여러 벽에서 겹치지 않게), `core/service.py`, `api/main.py`, `data/rules/builtin_layout.json`(평가 기본값·가중치), 문서.
3. 다시 쓴 코드: 일자형 자동 채움 전부, 벽면 세트·판정, 가전 후보, 정면도 좌표.
4. 테스트: `test_layout_score.py`, `test_autofill.py`, `test_assembly.py`, `test_layouts_api.py`, `test_assembly_api.py`, `test_runs_api.py`, `test_hauni_kitchen.py` → 54 passed. 실제 스캔 샘플: 후보 14개 시도, 유효 7개, 추천 4개(일자 균형형, ㄱ자 수납 중심형, 일자 반대쪽 작업 공간 중심형, 일자+아일랜드 개방감 중심형). 로컬 브라우저에서 ㄱ자 조합 적용 결과 확인.
5. 안 된 것: 반도형, 코너장(코너 안 데드 스페이스를 쓰는 장)·코너 상부장, 레이아웃별 팬트리 배치, 추천 사이드바 화면(Phase 4).
6. 확인된 문제: 코너 상부는 비어 있다(옆 벽 상부장 깊이만큼만 차고 나머지 235 mm 빈칸). 긴 벽은 수납장이 많이 생겨 '개방감' 기준이 장 수뿐이라 거칠다.
7. 공식 기준 확인 필요: 없음(새로 쓴 공식 값 없음). 작업 삼각형·통로 폭은 권장값.
8. 임의로 정한 값: `triangle_*`, `prep_target`, `galley_aisle_min`, `island_aisle_min`, `island_w/d`, 코너 판정 0.3 m, 최소 벽 구간 1.8 m.
9. 기존 기능 영향: 편집기 미리보기 id는 한 벽만 쓸 때 예전과 같다(`run_new`, `newN`). 조합 적용은 그 조합이 쓰는 벽 세트만 바꾼다.
10. 다음: Phase 4 추천 조합 사이드바(카드·미리보기·적용), 벽면/모듈 선택, 잠금, 재질 일괄 변경.

## 2026-12-02 · Phase 0 ~ 2 (일자형 벽 자동 채움)

### 1. 구현한 것
- 설계 데이터: `KitchenAssembly → WallRun → CabinetModule · ApplianceSlot · FinishComponent` (`recommender/assembly.py`), `scene_state.kitchen_assembly`에 schema_version 1로 저장, `migrate`.
- 파라메트릭 가변 모듈: 수납장·상부장 폭을 300~900 안에서 같은 폭으로 나누고, 폭이 바뀌면 문짝 수를 다시 정한다. 가전 장은 모델 공식 기준 치수 그대로.
- 일자형 자동 채움 (`recommender/autofill.py`): 높이 구간별 빈 구간(하부·키큰장·상부), 키큰장 블록 → 싱크·식기세척기 → 손질 작업대 → 조리기기 → 나머지 수납, 상부장·후드장, 창·문 피하기, 남는 폭 처리, 키큰장 쪽 자동 선택, 안 되면 까닭.
- 천장: 확인한 천장이면 상부장을 최대 1000 mm까지 키우고 위는 기존 천장 마감판. 모르면 가설계 표시.
- 마감: 연속 상판(키큰장·빈 곳에서 끊고 3000 mm 넘으면 장 경계에 이음부), 연속 걸레받이(식기세척기 앞은 따로), 옆 벽 쪽 틈막이판(하부는 장, 상부는 장 부재), 열린 끝과 키큰장 옆면 측면 마감판, 조리기기·싱크 타공 상태.
- 가전 교체: 같은 조합을 지키고 가전 장 폭만 새 모델 기준으로 바꾼 뒤 옆 가변 장·상판·걸레받이를 다시 맞춘다. 같은 역할의 장은 그대로 이어 써서 마감 색이 남는다. 안 맞으면 저장하지 않고 까닭과 반대쪽 배치 대안.
- 세트를 편집기에서 고치거나 지우면 상판·걸레받이를 다시 계산(`_asm_refresh`).
- 화면: 벽면 맞춤가구 편집기의 `이 벽 자동 채우기`(미리보기 → 적용 / 키큰장 반대쪽 / 취소), 설계안 벽의 `빌트인 조합 가전` 바꾸기, 3D 연속 상판·걸레받이(`viewer.setAssembly`), 장마다 따로 있던 상판·걸레받이는 숨김.

### 2. 바꾼 파일
- 새로: `data/rules/builtin_layout.json`, `services/recommender/recommender/assembly.py`, `services/recommender/recommender/autofill.py`, `services/core/core/service_assembly.py`, `tests/unit/test_assembly.py`, `tests/unit/test_autofill.py`, `tests/integration/test_assembly_api.py`, `docs/builtin-layout/*`
- 고침: `services/core/core/service.py`(믹스인), `service_runs.py`(세트 바뀔 때 다시 계산), `services/api/api/main.py`(API 5개), `apps/web/js/wallrun.js`, `viewer.js`, `cabinet.js`, `remodel.js`, `apps/web/studio.css`, `apps/web/sw.js`(v141), `tests/web/cabinet.test.mjs`

### 3. 다시 쓴 기존 코드
- 벽면 세트(`runs.layout`, `_run_apply`, `_run_report`, 편집기 되돌리기·저장), 장 부재(`cabinet.py`·`cabinet.js`·`cabinet3d.js`), 가전 장 공식 치수(`_run_cfg → suggest`, `install_rules.json`), 천장 마감판(`runs._fills`), 판정(`_rejudge_all`, `cab_check`), 가전 후보(`service_kitchen._candidates`), 정면도 좌표(`frame`, `from_s`).

### 4. 실제로 돌린 테스트
- `uv run pytest tests/unit/test_assembly.py tests/unit/test_autofill.py tests/integration/test_assembly_api.py` → 38 passed.
- `node --test tests/web/*.test.mjs` → 217 passed.
- 전체 `uv run pytest` (배포 스크립트 테스트 1개 제외) → 3066 passed, 1 failed. 실패 1개는 `test_ai_style.py::test_without_api_key_uses_rules`: 이 PC 환경에 OpenAI 키가 있어 엔진이 openai로 잡힌다(이번 변경과 무관). 제외한 `test_deploy.py::test_pages_build_writes_api_base`는 이 PC에 WSL bash가 없어 돌지 않는다.
- 브라우저(로컬 서버, 실제 스캔 샘플로 만든 새 테스트 집): 창 많은 벽(벽 1)은 "991 mm 구간에 2,803 mm가 더 필요" 안내만 하고 아무것도 만들지 않음 / 벽 8(10.7 m) 자동 채움 미리보기 → 적용 / 천장 2,780 mm 확인 뒤 다시 채움 → 상부장 1000 mm + 위 마감판 330 mm / 냉장고를 Z386GBB281로 교체 → 냉장고장 폭이 줄고 옆 수납장·상부장 폭이 늘어남, 겹침 없음.
- 브라우저에서 찾아 고친 것: 냉장고장에 측면 마감판을 붙이면 외경이 36 mm 커져 옆 장과 겹치던 것(두 번 채워 폭 반영), 상부 줄 틈막이판이 바닥으로 내려가 겹치던 것(상부장 부재로), 틈막이판 앞선이 장과 달라 보이던 것(옆 장 깊이로).

### 5. 아직 안 된 것
- ㄱ·ㄷ·11자·아일랜드·반도형, 코너 연결, 후보 평가·추천 3~4개(Phase 3).
- 팬트리·오븐장 자동 배치(지금은 냉장고 블록만), 김치냉장고 두 대 이상 조합 화면.
- 추천 조합 사이드바, 모듈 잠금, 벽면 단위 재질 일괄 변경, 모듈 삭제 후 채우기 선택지(Phase 4).
- 상판 타공 구멍은 3D에 아직 안 그린다(연속 상판 한 장으로 그림). 상태만 데이터에 있다.
- 천장 단차(벽마다 하나의 천장 높이만 씀).

### 6. 확인된 문제
- 식기세척기 공식 장 높이(850)가 하부장(910)보다 낮아 연속 상판 아래 60 mm가 빈다. 상판은 `확인 필요`로 표시하고 까닭을 적는다(제품 다리 높이·설치 설명서 확인 필요).
- 첫 상부장 왼쪽(냉장고장 옆) 측면 마감 안내가 키큰장 옆이어도 뜬다 (`runs.layout` 기존 안내 규칙).

### 7. 추가로 확인해야 할 공식 설치 기준
- 식기세척기 빌트인 장 높이·걸레받이 높이 범위(모델별), 인덕션 타공 치수(카탈로그 4개 모델만 있음), 싱크볼 타공, 후드 배기·설치 높이, 냉장고 상부·후면 방열 여유(모델별).

### 8. 임의로 정한 설계 조건
- `data/rules/builtin_layout.json`의 설계 기본값 전부 (RULES.md 표). 특히 손질 작업대 600, 상판 한 장 3000, 옆 벽 틈막이판 50, 상부장 최대 1000.
- 기본 가전: 카탈로그 후보 맨 앞 모델(공식 기준 있는 모델 먼저). 추천 제품으로 표시.

### 9. 기존 기능에 미치는 영향
- 예전 저장본은 `kitchen_assembly`가 없어 그대로 열린다. 손으로 만든 세트·장은 바뀌지 않는다(자동 채움을 적용한 벽만 그 세트가 바뀐다).
- 설계안 벽의 장은 상판·걸레받이를 장마다 그리지 않고 연속 상판으로 그린다. 판정·치수는 같다.

### 10. 다음 단계
- Phase 3: 벽마다 `zones`를 돌려 ㄱ·ㄷ·11자 후보를 만들고 코너장으로 잇기, 아일랜드 통로 판정(`islandPassage` 600), 평가 지표 계산, 3~4개 추천.
- Phase 5용 레퍼런스 사진 5장 업로드 필요.
