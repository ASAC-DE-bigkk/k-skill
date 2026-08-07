#!/usr/bin/env python3
"""Read-only HTTPS client for the ASK Seoul exact-six skill API."""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass
from typing import Any, Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener


SKILL_BUNDLE_ID = "seoul-urban-analytics"
API_BASE_URL_ENV = "ASK_SEOUL_SKILL_API_BASE_URL"
API_KEY_ENV = "KSKILL_SEOUL_URBAN_ANALYTICS_API_KEY"
EXACT_PRODUCT_IDS = frozenset({
    "weather_place_forecast_change_daily",
    "traffic_incident_x_weather_current_hourly",
    "citydata_purchasing_power_daily",
    "commerce_flow_monthly",
    "culture_activity_by_dong",
    "transit_parking_full_risk",
})
STATUS_CODES = {
    401: "unauthorized",
    403: "forbidden",
    404: "unknown_product",
    409: "cursor_expired",
    429: "rate_limited",
    503: "product_not_ready",
}


class SkillError(RuntimeError):
    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


class _NoRedirect(HTTPRedirectHandler):
    """Never forward the bearer credential to a redirected location."""

    def redirect_request(self, _req: Request, _fp: Any, _code: int, _msg: str, _headers: Any, _newurl: str) -> None:
        return None


@dataclass(frozen=True)
class ApiConfig:
    base_url: str
    api_key: str


def _api_config(environ: Mapping[str, str] | None = None) -> ApiConfig:
    values = os.environ if environ is None else environ
    base_url = values.get(API_BASE_URL_ENV, "").strip().rstrip("/")
    api_key = values.get(API_KEY_ENV, "").strip()
    if not base_url:
        raise SkillError("missing_api_base_url", f"{API_BASE_URL_ENV} must be configured")
    if not api_key:
        raise SkillError("missing_api_key", f"{API_KEY_ENV} must be configured")

    parsed = urlparse(base_url)
    local_http = parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost", "::1"}
    if (
        (parsed.scheme != "https" and not local_http)
        or not parsed.netloc
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
        or parsed.username
        or parsed.password
    ):
        raise SkillError("invalid_api_base_url", "API base URL must be an HTTPS origin")
    return ApiConfig(base_url=base_url, api_key=api_key)


def _problem_payload(raw: bytes) -> dict[str, Any]:
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _problem_error(status: int, raw: bytes, headers: Any) -> SkillError:
    payload = _problem_payload(raw)
    code = payload.get("code") if isinstance(payload.get("code"), str) else STATUS_CODES.get(status, "api_error")
    message = payload.get("detail") if isinstance(payload.get("detail"), str) else payload.get("title")
    if not isinstance(message, str) or not message:
        message = f"ASK Seoul API returned HTTP {status}"
    details: dict[str, Any] = {"status": status}
    for name in ("type", "title", "product_id", "publication_id", "blockers", "request_id"):
        if name in payload:
            details[name] = payload[name]
    retry_after = headers.get("Retry-After") if headers else None
    if retry_after:
        details["retry_after"] = retry_after
    return SkillError(code, message, details)


def _request_json(config: ApiConfig, path: str, query: dict[str, str] | None = None) -> dict[str, Any]:
    url = f"{config.base_url}{path}"
    if query:
        url = f"{url}?{urlencode(query)}"
    request = Request(url, headers={
        "Accept": "application/json",
        "Authorization": f"Bearer {config.api_key}",
        "User-Agent": "k-skill-seoul-urban-analytics/1",
    })
    try:
        with build_opener(_NoRedirect).open(request, timeout=15) as response:
            raw = response.read()
            content_type = response.headers.get_content_type()
    except HTTPError as exc:
        raise _problem_error(exc.code, exc.read(), exc.headers) from exc
    except URLError as exc:
        raise SkillError("network_error", "ASK Seoul API could not be reached") from exc

    if content_type != "application/json":
        raise SkillError("malformed_response", "Successful API response was not JSON")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SkillError("malformed_response", "Successful API response was not valid JSON") from exc
    if not isinstance(payload, dict):
        raise SkillError("malformed_response", "Successful API response was not an object")
    return payload


def _contract_error(message: str) -> SkillError:
    return SkillError("response_contract_invalid", message)


def _require(payload: dict[str, Any], field: str, expected: type | tuple[type, ...]) -> Any:
    value = payload.get(field)
    if not isinstance(value, expected):
        raise _contract_error(f"Response field '{field}' did not match the V1 contract")
    return value


def _integer(payload: dict[str, Any], field: str) -> int:
    value = _require(payload, field, int)
    if isinstance(value, bool):
        raise _contract_error(f"Response field '{field}' did not match the V1 contract")
    return value


def _validate_bundle(payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("bundle_id") != SKILL_BUNDLE_ID:
        raise _contract_error("Bundle ID did not match the requested skill")
    _require(payload, "registration_ready", bool)
    products = _require(payload, "products", list)
    product_ids: list[str] = []
    for product in products:
        if not isinstance(product, dict):
            raise _contract_error("Bundle product was not an object")
        product_ids.append(_require(product, "product_id", str))
        _require(product, "registration_ready", bool)
        blockers = _require(product, "blockers", list)
        if not all(isinstance(blocker, str) for blocker in blockers):
            raise _contract_error("Bundle blockers did not match the V1 contract")
    if set(product_ids) != EXACT_PRODUCT_IDS or len(product_ids) != len(EXACT_PRODUCT_IDS):
        raise _contract_error("Bundle product set drifted from V1 exact-six")
    return payload


def _validate_product(payload: dict[str, Any], product_id: str) -> dict[str, Any]:
    if payload.get("bundle_id") != SKILL_BUNDLE_ID or payload.get("product_id") != product_id:
        raise _contract_error("Product identity did not match the requested V1 resource")
    _require(payload, "registration_ready", bool)
    blockers = _require(payload, "blockers", list)
    if not all(isinstance(blocker, str) for blocker in blockers):
        raise _contract_error("Product blockers did not match the V1 contract")
    metadata = _require(payload, "metadata", dict)
    columns = metadata.get("columns", [])
    if not isinstance(columns, list) or any(not isinstance(column, dict) or not isinstance(column.get("name"), str) for column in columns):
        raise _contract_error("Product metadata.columns did not match the V1 contract")
    return payload


def _validate_data(payload: dict[str, Any], product_id: str, requested_limit: int) -> dict[str, Any]:
    if payload.get("bundle_id") != SKILL_BUNDLE_ID or payload.get("product_id") != product_id:
        raise _contract_error("Data identity did not match the requested V1 resource")
    publication_id = _require(payload, "publication_id", str)
    row_count = _integer(payload, "row_count")
    limit = _integer(payload, "limit")
    has_more = _require(payload, "has_more", bool)
    rows = _require(payload, "rows", list)
    next_cursor = payload.get("next_cursor")
    if not publication_id or row_count < 0 or row_count != len(rows) or limit != requested_limit or not 1 <= limit <= 500:
        raise _contract_error("Data page count, publication, or limit did not match the V1 contract")
    if next_cursor is not None and not isinstance(next_cursor, str):
        raise _contract_error("Data page cursor did not match the V1 contract")
    if has_more != (next_cursor is not None) or not all(isinstance(row, dict) for row in rows):
        raise _contract_error("Data page rows or cursor did not match the V1 contract")
    return payload


def _validate_product_id(product_id: str) -> None:
    if product_id not in EXACT_PRODUCT_IDS:
        raise SkillError("unknown_product", f"Product is not in V1 exact-six: {product_id}")


def _filters(values: list[str]) -> dict[str, str]:
    filters: dict[str, str] = {}
    for value in values:
        if "=" not in value:
            raise SkillError("invalid_filter", "Filter must use COLUMN=VALUE")
        column, expected = value.split("=", 1)
        column = column.strip()
        if not column or column in filters:
            raise SkillError("invalid_filter", "Filter column cannot be empty or repeated")
        filters[column] = expected
    return filters


def _bundle(config: ApiConfig) -> dict[str, Any]:
    return _validate_bundle(_request_json(config, f"/skill/v1/bundles/{SKILL_BUNDLE_ID}"))


def _detail(config: ApiConfig, product_id: str) -> dict[str, Any]:
    _validate_product_id(product_id)
    return _validate_product(_request_json(config, f"/skill/v1/products/{product_id}"), product_id)


def _data(config: ApiConfig, product_id: str, query: dict[str, str], limit: int) -> dict[str, Any]:
    _validate_product_id(product_id)
    return _validate_data(_request_json(config, f"/skill/v1/products/{product_id}/data", query), product_id, limit)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="ASK Seoul exact-six HTTPS client")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("preflight", help="Validate local configuration without a network request")
    commands.add_parser("catalog", help="Read and validate the V1 exact-six bundle")
    describe = commands.add_parser("describe", help="Read one product's metadata")
    describe.add_argument("--product-id", required=True)
    query = commands.add_parser("query", help="Read one product's public data page")
    query.add_argument("--product-id", required=True)
    query.add_argument("--filter", action="append", default=[], metavar="COLUMN=VALUE")
    query.add_argument("--from", dest="from_value")
    query.add_argument("--to", dest="to_value")
    query.add_argument("--limit", type=int, default=100)
    query.add_argument("--cursor")
    return parser


def run(argv: list[str]) -> int:
    args = _parser().parse_args(argv)
    try:
        config = _api_config()
        if args.command == "preflight":
            result: dict[str, Any] = {"status": "ok", "mode": "live_https", "live_network": False}
        elif args.command == "catalog":
            result = _bundle(config)
        elif args.command == "describe":
            _bundle(config)
            result = _detail(config, args.product_id)
        else:
            if not 1 <= args.limit <= 500:
                raise SkillError("invalid_limit", "Limit must be between 1 and 500")
            _bundle(config)
            detail = _detail(config, args.product_id)
            filters = _filters(args.filter)
            allowed_columns = {column["name"] for column in detail["metadata"]["columns"]}
            unknown = sorted(set(filters) - allowed_columns)
            if unknown:
                raise SkillError("unknown_filter", f"Filter is not in the public projection: {', '.join(unknown)}")
            request_query = {**filters, "limit": str(args.limit)}
            for parameter, value in (("from", args.from_value), ("to", args.to_value), ("cursor", args.cursor)):
                if value is not None:
                    request_query[parameter] = value
            result = _data(config, args.product_id, request_query, args.limit)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except SkillError as exc:
        error: dict[str, Any] = {"code": exc.code, "message": exc.message}
        if exc.details:
            error["details"] = exc.details
        print(json.dumps({"error": error}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
