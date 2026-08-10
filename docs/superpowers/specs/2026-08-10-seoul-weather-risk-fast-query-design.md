# `seoul-weather-risk` 빠른 질문 경로 설계

## 목적

설치 후 사용자가 행정동 기상 위험을 질문할 때 매번 반복되는 bundle·product metadata 조회를 제거해 실제 data 응답 지연을 줄인다. 데모 페이지의 readiness 검증 호출은 범위에서 제외한다.

## 근거

- 2026-08-10 KST 동일 조건 local-direct 기준선: `preflight 0.36초`, `catalog 1.53초`, `describe 2.76초`, `query 4.83초`, 합계 `9.62초`.
- 현재 `query`는 `bundle → product → data` 순서로 세 번 GET한다.
- 실제 자연어 질문은 행정동·기간·limit·cursor만 필요하고, data 응답에도 `bundle_id`, `product_id`, `publication_id`, 행 계약이 포함된다.

## 결정

### 빠른 경로

`query --fast`를 추가한다. 이 경로는 다음만 허용한다.

- `--product-id weather_place_risk_window`
- `--admin-dong`, 선택적 `--gu`
- `--from`, `--to`, `--limit`, `--cursor`

`--filter`가 함께 오면 로컬에서 `invalid_fast_query`로 거부한다. 따라서 임의 projection/filter가 upstream으로 전달되지 않는다. 위치명은 기존 결정적 reference mapping을 그대로 사용한다.

빠른 경로는 local-direct 또는 hosted mode의 data endpoint 한 곳만 호출한다. data 응답에 대해 기존 `_validate_data`를 적용하므로 제품 식별자·publication·페이지 계약을 계속 검증하고, 서버의 `401/403/404/409/429/503`도 그대로 실패로 노출한다. `catalog`와 `describe` 명령은 상세 계약 점검 및 디버깅용으로 보존한다.

### 문서 흐름

설치 직후 또는 운영 상태 점검 때만 `preflight → catalog → describe`를 수행한다. 실제 질문 예시는 `query --fast`를 사용한다. 전체 readiness 점검을 생략하는 대신 data route가 준비도와 publication을 authoritative하게 판정한다.

### 배포 경계

원본은 `k-skill` 저장소에서 변경하고, CLI 동기화 후 commit을 만든다. `ASK-Seoul-Serving`의 standalone artifact는 원본 commit과 hash를 provenance에 고정하므로 원본 PR 이후 artifact를 갱신하는 별도 PR을 만든다. 기존 serving worktree의 사용자 변경은 건드리지 않는다.

## 대안 검토

1. **메모리/파일 metadata cache**: 첫 질문에는 효과가 없고 stale publication·캐시 무효화·쓰기 경계가 추가되어 선택하지 않는다.
2. **gateway 통합 endpoint**: 서버 계약·배포까지 확장되어 현재 문제보다 범위가 크므로 선택하지 않는다.
3. **기존 query에서 metadata 호출을 무조건 삭제**: 임의 `--filter` 검증 경계를 약화시키므로, 명시적 `--fast`로 안전한 입력 집합을 제한한다.

## 검증

- fast query가 data endpoint만 호출하는 단위 테스트를 먼저 실패시킨다.
- `--filter` 거부, local-direct Authorization, 행정동 mapping, data contract 회귀를 테스트한다.
- 원본 helper의 기존 전체 테스트와 CLI sync/검증을 실행한다.
- 동일한 `.env`와 잠실본동·오늘·limit 조건으로 기존 4단계와 fast query 시간을 각각 재측정한다. 키 값과 응답 원문은 저장·출력하지 않는다.
