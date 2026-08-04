#!/usr/bin/env python3
"""Deterministic synthetic fixture helper for the seoul-urban-analytics skill."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import pathlib
import sys
from typing import Any


DEFAULT_FIXTURE = pathlib.Path(__file__).resolve().parents[1] / "references" / "products.json"
EXACT_PRODUCT_IDS = {
    "weather_place_forecast_change_daily",
    "traffic_incident_x_weather_current_hourly",
    "citydata_purchasing_power_daily",
    "commerce_flow_monthly",
    "culture_activity_by_dong",
    "transit_parking_full_risk",
}


class SkillError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _load_contract(path: pathlib.Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SkillError("fixture_contract_invalid", "synthetic fixture를 읽을 수 없습니다.") from exc

    products = payload.get("products")
    if payload.get("synthetic") is not True or not isinstance(products, dict):
        raise SkillError("fixture_contract_invalid", "fixture 표시 또는 products 객체가 올바르지 않습니다.")
    if set(products) != EXACT_PRODUCT_IDS:
        raise SkillError("fixture_contract_invalid", "제품 목록이 seoul-urban-analytics V1 exact-set과 다릅니다.")

    for product_id, product in products.items():
        columns = product.get("columns")
        primary_key = product.get("primary_key")
        filters = product.get("allowed_filters")
        rows = product.get("rows")
        if not all(isinstance(value, list) for value in (columns, primary_key, filters, rows)):
            raise SkillError("fixture_contract_invalid", f"{product_id} 계약 배열이 올바르지 않습니다.")
        if not set(primary_key).issubset(columns) or not set(filters).issubset(columns):
            raise SkillError("fixture_contract_invalid", f"{product_id} 기본키 또는 필터가 schema 밖에 있습니다.")

        seen: set[tuple[Any, ...]] = set()
        for row in rows:
            if not isinstance(row, dict) or set(row) != set(columns):
                raise SkillError("fixture_contract_invalid", f"{product_id} synthetic 행에 schema drift가 있습니다.")
            key = tuple(row.get(name) for name in primary_key)
            if any(value is None for value in key) or key in seen:
                raise SkillError("fixture_contract_invalid", f"{product_id} synthetic 기본키가 비었거나 중복됐습니다.")
            seen.add(key)
    return payload


def _product(contract: dict[str, Any], product_id: str) -> dict[str, Any]:
    product = contract["products"].get(product_id)
    if product is None:
        raise SkillError("unknown_product", f"지원하지 않는 product_id입니다: {product_id}")
    return product


def _filters(values: list[str]) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for value in values:
        if "=" not in value:
            raise SkillError("invalid_filter", "필터는 column=value 형식이어야 합니다.")
        name, expected = value.split("=", 1)
        name = name.strip()
        if not name or name in parsed:
            raise SkillError("invalid_filter", "필터 이름은 비어 있거나 중복될 수 없습니다.")
        parsed[name] = expected
    return parsed


def _query_hash(product_id: str, filters: dict[str, str]) -> str:
    payload = {"product_id": product_id, "filters": sorted(filters.items())}
    return hashlib.sha256(_json(payload).encode("utf-8")).hexdigest()


def _encode_cursor(payload: dict[str, Any]) -> str:
    encoded = base64.urlsafe_b64encode(_json(payload).encode("utf-8")).decode("ascii")
    return encoded.rstrip("=")


def _decode_cursor(value: str) -> dict[str, Any]:
    try:
        padding = "=" * (-len(value) % 4)
        decoded = base64.urlsafe_b64decode(value + padding)
        payload = json.loads(decoded.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SkillError("invalid_cursor", "cursor 형식을 해석할 수 없습니다.") from exc
    if not isinstance(payload, dict):
        raise SkillError("invalid_cursor", "cursor payload가 객체가 아닙니다.")
    return payload


def _matches(row: dict[str, Any], filters: dict[str, str]) -> bool:
    for name, expected in filters.items():
        value = row.get(name)
        actual = "null" if value is None else str(value)
        if actual != expected:
            return False
    return True


def _catalog(contract: dict[str, Any]) -> dict[str, Any]:
    products = []
    for product_id in sorted(contract["products"]):
        product = contract["products"][product_id]
        products.append({
            "product_id": product_id,
            "domain": product["domain"],
            "title": product["title"],
            "question": product["question"],
            "registration_ready": product["registration_ready"],
        })
    return {
        "fixture": True,
        "schema_version": contract["schema_version"],
        "publication_id": contract["publication_id"],
        "product_count": len(products),
        "products": products,
    }


def _describe(contract: dict[str, Any], product_id: str) -> dict[str, Any]:
    product = dict(_product(contract, product_id))
    product.pop("rows", None)
    return {
        "fixture": True,
        "schema_version": contract["schema_version"],
        "publication_id": contract["publication_id"],
        "product_id": product_id,
        **product,
    }


def _query(contract: dict[str, Any], args: argparse.Namespace) -> dict[str, Any]:
    if not 1 <= args.limit <= 100:
        raise SkillError("invalid_limit", "limit은 1부터 100 사이여야 합니다.")
    product = _product(contract, args.product_id)
    filters = _filters(args.filter)
    unknown = sorted(set(filters) - set(product["allowed_filters"]))
    if unknown:
        raise SkillError("unknown_filter", f"허용되지 않은 필터입니다: {', '.join(unknown)}")

    query_hash = _query_hash(args.product_id, filters)
    offset = 0
    if args.cursor:
        cursor = _decode_cursor(args.cursor)
        expected = {
            "v": 1,
            "product_id": args.product_id,
            "publication_id": contract["publication_id"],
            "schema_version": contract["schema_version"],
            "query_hash": query_hash,
        }
        if any(cursor.get(name) != value for name, value in expected.items()):
            raise SkillError("invalid_cursor", "cursor가 현재 제품·query·publication·schema와 일치하지 않습니다.")
        offset = cursor.get("offset")
        if not isinstance(offset, int) or offset < 0:
            raise SkillError("invalid_cursor", "cursor offset이 올바르지 않습니다.")

    rows = [row for row in product["rows"] if _matches(row, filters)]
    rows.sort(key=lambda row: tuple(str(row[name]) for name in product["primary_key"]))
    page = rows[offset : offset + args.limit]
    next_offset = offset + len(page)
    next_cursor = None
    if next_offset < len(rows):
        next_cursor = _encode_cursor({
            "v": 1,
            "product_id": args.product_id,
            "publication_id": contract["publication_id"],
            "schema_version": contract["schema_version"],
            "query_hash": query_hash,
            "offset": next_offset,
        })

    return {
        "fixture": True,
        "registration_ready": product["registration_ready"],
        "product_id": args.product_id,
        "publication_id": contract["publication_id"],
        "schema_version": contract["schema_version"],
        "filters": filters,
        "count": len(page),
        "total_matched": len(rows),
        "rows": page,
        "next_cursor": next_cursor,
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="seoul-urban-analytics synthetic fixture helper")
    parser.add_argument("--fixture", default=str(DEFAULT_FIXTURE), help="synthetic contract JSON path")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("preflight", help="fixture-only 계약 확인")
    commands.add_parser("catalog", help="V1 exact-set 목록")

    describe = commands.add_parser("describe", help="제품 계약 확인")
    describe.add_argument("--product-id", required=True)

    query = commands.add_parser("query", help="synthetic 행 제한 조회")
    query.add_argument("--product-id", required=True)
    query.add_argument("--filter", action="append", default=[], metavar="COLUMN=VALUE")
    query.add_argument("--limit", type=int, default=20)
    query.add_argument("--cursor")
    return parser


def run(argv: list[str]) -> int:
    args = _parser().parse_args(argv)
    try:
        contract = _load_contract(pathlib.Path(args.fixture).expanduser())
        if args.command == "preflight":
            result = {
                "status": "ok",
                "mode": "fixture_only",
                "live_network": False,
                "credential_required": False,
                "product_count": len(contract["products"]),
                "exact_set_valid": True,
            }
        elif args.command == "catalog":
            result = _catalog(contract)
        elif args.command == "describe":
            result = _describe(contract, args.product_id)
        else:
            result = _query(contract, args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except SkillError as exc:
        print(json.dumps({"error": {"code": exc.code, "message": exc.message}}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
