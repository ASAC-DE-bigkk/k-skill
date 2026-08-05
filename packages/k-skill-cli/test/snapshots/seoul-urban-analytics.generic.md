# seoul-urban-analytics — assembled instructions

Runtime mode: generic

## Runtime rules

- Detect capabilities, not product names. Dolshoi credential mode is active only when `DOLSHOI_ACTION_BROKER_URL` is set and `vault-run` is available; CloakBrowser mode is active when the built-in browser tool identifies CloakBrowser or `CLOAKBROWSER_PEEK_TOKEN` is set.
- When the user asks for an action and the official surface supports it lawfully, continue beyond lookup through reversible preparation and execution. Do not declare completion at a result list, deep link, or handoff when the action can still be carried out.
- Immediately before an irreversible external side effect such as payment, message/email delivery, final submission, cancellation, account mutation, or public posting, call `clarify` with the exact target, amount/payload, and effect. Execute only after approval; do not ask again for already-approved reversible steps.
- Preserve hard boundaries for law, required physical presence, CAPTCHA, identity proofing, electronic signatures, and unsupported official surfaces. In those cases, complete the furthest lawful supported step and open or prepare the exact next official step for the user.
- Resolve credentials in this order: already-injected environment variables, then the host vault, then `~/.config/k-skill/secrets.env` (mode `0600`). If the value is missing, request it through the safest input surface the host provides and store it in the vault or dotenv; never echo it back.
- This skill is lookup-oriented. Completion means the requested data is retrieved, summarized with its source (table/endpoint, period, unit), and any requested follow-up action is connected to the official surface that supports it.

## Bundled asset access

- Execute bundled helpers only through `npx -y @nomadamas/k-skill@0 exec seoul-urban-analytics scripts/<file> -- <args>`; do not assume a repository-relative or installed-skill-relative path.
- Resolve an asset path with `npx -y @nomadamas/k-skill@0 path seoul-urban-analytics <relative-path>` only when another tool explicitly requires a filesystem path.
- Read bundled references through `npx -y @nomadamas/k-skill@0 read seoul-urban-analytics references/<file>`.

# ASK 서울 도시 분석 데이터 조회

## What this skill does

ASK 서울 Marketplace가 게시한 누적·집계·분석용 데이터 상품을 **읽기 전용**으로 탐색하고 조회한다. 현재 상태를 알려 주는 생활형 실시간 서비스가 아니라, 발행본에 결속된 분석 데이터 상품의 grain·시간축·출처·품질 상태를 함께 확인하는 스킬이다.

V1의 상품 집합은 다음 여섯 개로 고정한다. bundle이 일부 상품만 반환하거나 다른 상품을 포함하면 임의 subset을 선택하지 않고 중단한다.

1. `weather_place_forecast_change_daily`
2. `traffic_incident_x_weather_current_hourly`
3. `citydata_purchasing_power_daily`
4. `commerce_flow_monthly`
5. `culture_activity_by_dong`
6. `transit_parking_full_risk`

## When to use

- "행정동별 문화활동 공급량의 기간별 변화를 보여줘"
- "장소별 기상 예보 변경을 일별로 비교해줘"
- "지역·업종별 개업·폐업 흐름을 확인해줘"
- "이 데이터 상품의 출처, 최신성, 품질 상태와 주의사항을 설명해줘"

## When not to use

- 현재 날씨, 실시간 혼잡도, 지하철 도착처럼 즉시성 생활 정보를 묻는 경우
- 임의 SQL, table, join, sort, aggregate 또는 원시 비공개 컬럼을 요청하는 경우
- 투자·감정평가·세무·법률 판단을 요구하는 경우

## Prerequisites

- 신뢰할 수 있는 Marketplace base URL이 `ASK_SEOUL_SKILL_API_BASE_URL`에 명시적으로 구성되어 있어야 한다. 이 값이 없거나 접근할 수 없으면 host를 추측하거나 다른 API로 우회하지 말고 중단한다.
- 런타임 vault에서 논리 credential alias `KSKILL_SEOUL_URBAN_ANALYTICS_API_KEY`를 안전하게 해석해야 한다. 평문 key를 채팅, 파일, URL, fixture, 로그 또는 공용 proxy에 넣지 않는다.
- host가 제공하는 승인된 HTTP client만 사용하고, vault capability가 Authorization header를 내부적으로 구성하게 한다. key를 shell 인자나 query parameter로 옮기지 않는다.

## API paths

- `GET /skill/v1/bundles/seoul-urban-analytics`
- `GET /skill/v1/products/{product_id}`
- `GET /skill/v1/products/{product_id}/data`

base URL은 위 path 앞에 한 번만 붙인다. 이 문서는 배포 host를 하드코딩하지 않는다.

## Workflow

1. 질문이 ASK 서울의 누적·집계·분석용 데이터 상품 범위인지 확인한다. 실시간 생활형 질문이면 해당 전용 스킬을 안내한다.
2. `ASK_SEOUL_SKILL_API_BASE_URL`와 vault capability를 확인한다. 둘 중 하나라도 없으면 호출하지 않고 필요한 구성만 안내한다.
3. `/skill/v1/bundles/seoul-urban-analytics`를 먼저 조회한다. `bundle_id`와 여섯 `product_id`의 정확한 집합을 검증한다.
4. bundle 전체의 `registration_ready`와 각 상품의 `registration_ready`/`blockers`를 그대로 보여 준다. 준비되지 않은 상품을 숨기거나, 준비된 일부만으로 bundle을 축소하지 않는다.
5. 사용자가 고른 상품의 `/skill/v1/products/{product_id}`를 조회한다. grain, primary key, 공개 time axis, `publication_id`, 공개 columns, `source_evidence`, source rights, attribution, `quality_coverage`, freshness, coverage, caveat를 응답에서만 읽는다.
6. 상품이 `registration_ready: true`일 때에만 `/skill/v1/products/{product_id}/data`를 호출한다. 허용 query는 `limit`, `from`, `to`, `cursor`뿐이다.
   - `limit`은 1~500이며 기본값은 100이다.
   - `from`/`to`는 detail이 공개 time axis를 제공할 때만 사용한다.
   - `cursor`는 직전 응답의 `next_cursor`를 그대로 전달하는 opaque 값이다. 로컬에서 decode, encode, 수정하거나 재사용 가능한 새 cursor를 만들지 않는다.
7. data 응답의 `publication_id`가 detail과 bundle에서 확인한 발행본 문맥과 맞는지 확인한다. 공개 projection 행만 다루며 raw source, 비공개 column, SQL을 요구하거나 추론하지 않는다.
8. 결과에는 상품명, 기간/시간축, `publication_id`, 행 수, source/rights/attribution, freshness, quality/coverage, caveat를 함께 간결하게 적는다. 응답에 없는 권리·품질 수치를 추측하거나 보강하지 않는다.

## Failure modes

| 상태 | 처리 |
| --- | --- |
| base URL 또는 vault credential 없음 | 호출하지 않고 필요한 trusted configuration 또는 vault capability를 안내한다. |
| `401` | API Key가 invalid 또는 revoked일 수 있음을 알리고, key 원문을 요청하거나 표시하지 않는다. |
| `403` | 현재 key의 권한 거부임을 알리고 우회하지 않는다. |
| `404` | unknown `product_id` 또는 허용되지 않은 path임을 알리고 exact-six 중 하나로 다시 선택하게 한다. |
| `409` | stale publication cursor다. 이전 cursor를 버리고 bundle부터 다시 조회한다. |
| `429` | quota 또는 burst 제한이다. 응답의 재시도 정보를 존중하고 임의 반복 호출을 하지 않는다. |
| `503` | `product_not_ready` 또는 필요한 source/rights/quality/structure evidence 누락이다. 빈 data로 해석하거나 fixture로 대체하지 말고 blockers를 설명한다. |
| malformed response | `bundle_id`, `product_id`, `registration_ready`, `publication_id` 등 필요한 형태가 없으면 데이터를 합성하지 않고 중단한다. |
| exact-six drift 또는 publication mismatch | subset을 선택하거나 다른 발행본을 섞지 말고 중단하고 다시 bundle부터 확인한다. |

## Fixture-first validation boundary

`npx -y @nomadamas/k-skill@0 read seoul-urban-analytics references/contract-fixture.json`은 source 구조와 실패 처리를 회귀 검증하는 synthetic fixture다. 실제 Marketplace 응답·행·권리·품질·배포 상태를 뜻하지 않으며 live 경로의 fallback으로 절대 사용하지 않는다.

- local fixture contract: PASS 조건은 exact-six, 공개 projection, query 제한, opaque cursor, 실패 코드의 형태가 보존되는 것이다.
- remote smoke: 현재 base URL 배포와 authenticated call은 이 소스만으로 검증하지 않는다. live 검증이 필요하면 별도 승인된 환경에서 수행하고 결과를 fixture와 구분한다.

## Done when

- 여섯 상품과 각 `registration_ready`/`blockers`를 모두 확인했다.
- 요청한 상품의 detail을 먼저 읽고, 준비된 상품에 한해 허용 query만 사용했다.
- source, rights, attribution, freshness, quality, coverage, caveat, `publication_id`를 API 응답 기반으로 전달했다.
- 오류·미준비·schema drift를 데이터가 없는 성공으로 바꾸거나 fabricated 결과로 대체하지 않았다.
