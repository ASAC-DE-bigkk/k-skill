# seoul-urban-analytics

`seoul-urban-analytics`는 ASK 서울의 대표 데이터 제품 6개를 하나의 읽기 전용 K-Skill로 탐색하기 위한 fixture-first 구현이다.

## 현재 단계

- synthetic fixture만 사용한다.
- 운영 API를 호출하지 않는다.
- 여섯 제품 모두 통합 목록에 유지한다.
- `registration_ready=false`는 통합 범위 제외가 아니라 live 등록 전 상태를 뜻한다.
- synthetic 결과를 현재 서울 현황으로 해석하지 않는다.

## V1 exact-set

| 도메인 | product_id |
|---|---|
| Weather | `weather_place_forecast_change_daily` |
| Traffic | `traffic_incident_x_weather_current_hourly` |
| Citydata | `citydata_purchasing_power_daily` |
| Commerce | `commerce_flow_monthly` |
| Culture | `culture_activity_by_dong` |
| Transit | `transit_parking_full_risk` |

## 다음 단계의 전제

live client는 Marketplace의 공식 HTTPS origin, Key 발급 URL, Bearer 인증, bounded query, cursor, 오류 코드와 publication identity가 확정된 뒤 추가한다. live 호출 실패를 synthetic fixture로 자동 대체하지 않는다.
