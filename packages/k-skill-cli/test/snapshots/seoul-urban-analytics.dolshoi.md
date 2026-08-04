# seoul-urban-analytics — assembled instructions

Runtime mode: dolshoi (CloakBrowser available)

## Runtime rules

<!-- mode:always -->
- Detect capabilities, not product names. Dolshoi credential mode is active only when `DOLSHOI_ACTION_BROKER_URL` is set and `vault-run` is available; CloakBrowser mode is active when the built-in browser tool identifies CloakBrowser or `CLOAKBROWSER_PEEK_TOKEN` is set.
- When the user asks for an action and the official surface supports it lawfully, continue beyond lookup through reversible preparation and execution. Do not declare completion at a result list, deep link, or handoff when the action can still be carried out.
- Immediately before an irreversible external side effect such as payment, message/email delivery, final submission, cancellation, account mutation, or public posting, call `clarify` with the exact target, amount/payload, and effect. Execute only after approval; do not ask again for already-approved reversible steps.
- Preserve hard boundaries for law, required physical presence, CAPTCHA, identity proofing, electronic signatures, and unsupported official surfaces. In those cases, complete the furthest lawful supported step and open or prepare the exact next official step for the user.
<!-- mode:dolshoi -->
- Never ask for, print, read, or store plaintext secrets in chat or files. Use a provisioned `vault-run` capability; if the needed credential is missing, call `request_vault_credential` and retry the intended action in the same turn when provisioned.
<!-- mode:generic -->
- Resolve credentials in this order: already-injected environment variables, then the host vault, then `~/.config/k-skill/secrets.env` (mode `0600`). If the value is missing, request it through the safest input surface the host provides and store it in the vault or dotenv; never echo it back.
<!-- mode:always -->
- This skill is lookup-oriented. Completion means the requested data is retrieved, summarized with its source (table/endpoint, period, unit), and any requested follow-up action is connected to the official surface that supports it.

## Bundled asset access

- Execute bundled helpers only through `npx -y @nomadamas/k-skill@0 exec seoul-urban-analytics scripts/<file> -- <args>`; do not assume a repository-relative or installed-skill-relative path.
- Resolve an asset path with `npx -y @nomadamas/k-skill@0 path seoul-urban-analytics <relative-path>` only when another tool explicitly requires a filesystem path.
- Read bundled references through `npx -y @nomadamas/k-skill@0 read seoul-urban-analytics references/<file>`.

# Seoul Urban Analytics

## What this skill does

ASK 서울의 Weather, Traffic, Citydata, Commerce, Culture, Transit 대표 데이터 제품 6개를 하나의 읽기 전용 스킬로 탐색한다.

현재 helper는 synthetic fixture만 읽으며 네트워크를 호출하지 않는다. fixture 결과를 현재 서울 데이터나 운영 API 응답으로 표현하지 않는다.

## Product selection

- 예보 발표 간 변화: `weather_place_forecast_change_daily`
- 돌발 상황과 같은 시각 날씨 맥락: `traffic_incident_x_weather_current_hourly`
- 장소별 유동인구 대비 소비 지표: `citydata_purchasing_power_daily`
- 지역·업종별 월간 개업·폐업 흐름: `commerce_flow_monthly`
- 행정동·날짜별 문화활동 공급: `culture_activity_by_dong`
- 주차장별 현재 여유와 만차 위험: `transit_parking_full_risk`

새 제품을 발견해도 이 exact-set에 자동 편입하지 않는다.

## Workflow

1. helper가 fixture-only 상태인지 확인한다.

```bash
npx -y @nomadamas/k-skill@0 exec seoul-urban-analytics scripts/seoul_urban_analytics.py -- preflight
```

2. 카탈로그에서 질문에 맞는 제품을 고른다.

```bash
npx -y @nomadamas/k-skill@0 exec seoul-urban-analytics scripts/seoul_urban_analytics.py -- catalog
```

3. 제품의 grain, 기본키, 시간축, 허용 필터를 확인한다.

```bash
npx -y @nomadamas/k-skill@0 exec seoul-urban-analytics scripts/seoul_urban_analytics.py -- describe --product-id weather_place_forecast_change_daily
```

4. 허용된 등호 필터와 `1..100` 범위의 limit으로 synthetic 행을 조회한다.

```bash
npx -y @nomadamas/k-skill@0 exec seoul-urban-analytics scripts/seoul_urban_analytics.py -- query \
  --product-id weather_place_forecast_change_daily \
  --filter change_state=changed \
  --limit 10
```

응답의 `fixture`, `registration_ready`, `publication_id`, `schema_version`을 먼저 확인한다. `next_cursor`가 있으면 같은 제품과 같은 필터에만 재사용한다.

## Boundaries

- table name, SQL, join, sort, aggregate를 입력받지 않는다.
- 알 수 없는 제품이나 필터를 추측해 보정하지 않는다.
- schema, publication, 제품, query와 맞지 않는 cursor는 거부한다.
- live 실패를 synthetic fixture로 대체하지 않는다.
- 운영 API origin과 Key 발급 URL이 확정되기 전에는 임의 URL을 만들지 않는다.
- 향후 live client의 사용자 Key 변수명은 `KSKILL_SEOUL_URBAN_ANALYTICS_API_KEY`로 고정하되, 현재 helper는 Key를 읽지 않는다.

## Done when

- 사용자의 질문에 맞는 제품을 골랐다.
- synthetic 결과라는 점과 제품의 기준 시각·단위를 함께 설명했다.
- 운영 현황을 묻는 질문에는 fixture를 사용하지 않고 live API 미구현 상태를 알렸다.

## Failure modes

- `unknown_product`: exact-set 밖의 제품
- `unknown_filter`: 제품에 허용되지 않은 필터
- `invalid_limit`: `1..100` 밖의 limit
- `invalid_cursor`: 손상됐거나 다른 제품·query·publication·schema에 속한 cursor
- `fixture_contract_invalid`: fixture의 제품 집합, 스키마 또는 기본키가 깨진 상태
- `live_not_available`: 운영 API 연결이 아직 구현되지 않은 상태
