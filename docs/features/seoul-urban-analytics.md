# ASK 서울 도시 분석 데이터 조회 가이드

## 이 기능으로 할 수 있는 일

`seoul-urban-analytics`는 ASK 서울 Marketplace가 발행한 여섯 분석용 데이터 상품을 한 catalog로 탐색·설명하고, 준비된 상품만 제한된 read-only 조회로 확인한다.

- 각 상품의 grain, 공개 time axis, `publication_id`, 공개 columns 확인
- 출처·이용권리·attribution, freshness, quality/coverage, caveat 확인
- 제한된 기간·행 수·cursor 기반 data 조회
- 미준비 상품의 `registration_ready`와 `blockers` 설명

실시간 날씨, 실시간 혼잡도, 지하철 도착처럼 현재 상태를 알려 주는 전용 스킬은 이 범위에 포함하지 않는다.

## V1의 고정된 여섯 상품

| `product_id` | 대표 활용 |
| --- | --- |
| `weather_place_forecast_change_daily` | 장소별 예보 변경 추적 |
| `traffic_incident_x_weather_current_hourly` | 교통 돌발과 당시 날씨 맥락 확인 |
| `citydata_purchasing_power_daily` | 유동인구 대비 소비 전환 비교 |
| `commerce_flow_monthly` | 지역·업종별 개업·폐업 흐름 비교 |
| `culture_activity_by_dong` | 행정동·일자별 문화활동 공급량 조회 |
| `transit_parking_full_risk` | 주차 여유와 평시 만차 위험 비교 |

bundle이 정확히 이 집합을 주지 않으면 일부만 골라 계속하지 않는다.

## 필요한 구성

- 신뢰할 수 있는 endpoint base URL: `ASK_SEOUL_SKILL_API_BASE_URL`
- 사용자별 Marketplace API Key의 vault alias: `KSKILL_SEOUL_URBAN_ANALYTICS_API_KEY`

둘 중 하나가 없으면 host를 추측하거나 공용 proxy로 우회하지 않는다. vault profile의 안전한 credential resolution을 사용하며 key 원문을 채팅, URL, fixture, 로그에 넣지 않는다.

## 권장 조회 순서

1. `npx -y @nomadamas/k-skill@0 exec seoul-urban-analytics scripts/seoul_urban_analytics.py -- preflight`로 환경만 확인한다. 이 단계는 네트워크를 호출하지 않는다.
2. 같은 helper의 `catalog`로 `/skill/v1/bundles/seoul-urban-analytics`를 읽고 여섯 상품의 `registration_ready`와 `blockers`를 확인한다.
3. `describe --product-id <exact-six product_id>`로 공개 schema·time axis·source evidence·quality·caveat를 읽는다.
4. 준비된 상품만 `query --product-id <id>`로 `/skill/v1/products/{product_id}/data`를 조회한다. `limit`(1~500, 기본 100), `from`, `to`, `cursor`와 detail에 있는 공개 컬럼의 등호 filter만 보낸다. cursor는 opaque 값이므로 수정·decode·재발급하지 않는다.
5. 결과에는 `publication_id`와 source/rights/attribution, freshness, quality/coverage, caveat를 함께 적는다.

임의 SQL, raw table, private column, 미정의 filter는 사용하지 않는다.

## 오류 처리

| 상태 | 의미와 다음 행동 |
| --- | --- |
| `401` | 키가 invalid 또는 revoked일 수 있다. 평문 key를 표시하지 않고 vault 상태를 확인한다. |
| `403` | 권한 부족이다. 우회하지 않는다. |
| `404` | exact-six 밖의 product 또는 허용되지 않은 path다. 상품을 다시 선택한다. |
| `409` | 재게시로 stale cursor가 되었다. bundle부터 다시 시작한다. |
| `429` | quota/burst 제한이다. 서버의 재시도 안내를 존중한다. |
| `503` | `product_not_ready` 또는 evidence 부족이다. 빈 결과나 fixture로 바꾸지 않고 blocker를 설명한다. |

malformed response, publication mismatch, exact-six drift와 redirect도 fail-closed로 중단한다. 인증 헤더는 redirect 대상에 전달하지 않는다. API가 주지 않는 수치·권리·품질은 추측하지 않는다.

## Fixture-first 검증 상태

이 저장소의 `npx -y @nomadamas/k-skill@0 read seoul-urban-analytics references/contract-fixture.json`은 synthetic local contract fixture다. exact-six, 허용 query, 공개 projection, opaque cursor, 오류 형태를 회귀 검증하지만 실제 Marketplace 데이터나 배포 상태를 나타내지 않는다.

- local fixture contract: 소스 정합성 검증 대상
- remote smoke: NOT_RUN (live not verified)

따라서 fixture 결과를 live 응답으로 표현하거나 live 호출 실패 시 fallback으로 쓰지 않는다.
