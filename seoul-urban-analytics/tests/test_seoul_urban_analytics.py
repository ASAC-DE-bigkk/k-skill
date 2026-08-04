import argparse
import contextlib
import copy
import importlib.util
import io
import json
import pathlib
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[2]
MODULE_PATH = ROOT / "seoul-urban-analytics" / "scripts" / "seoul_urban_analytics.py"
FIXTURE_PATH = ROOT / "seoul-urban-analytics" / "references" / "products.json"
SPEC = importlib.util.spec_from_file_location("seoul_urban_analytics", MODULE_PATH)
seoul_urban_analytics = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(seoul_urban_analytics)


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.contract = seoul_urban_analytics._load_contract(FIXTURE_PATH)

    def write_contract(self, contract):
        temp_dir = tempfile.TemporaryDirectory()
        path = pathlib.Path(temp_dir.name) / "products.json"
        path.write_text(json.dumps(contract, ensure_ascii=False), encoding="utf-8")
        self.addCleanup(temp_dir.cleanup)
        return path

    def test_exact_six_product_set(self):
        self.assertEqual(set(self.contract["products"]), seoul_urban_analytics.EXACT_PRODUCT_IDS)
        self.assertEqual(len(self.contract["products"]), 6)

    def test_all_products_are_synthetic_and_not_registration_ready(self):
        self.assertTrue(self.contract["synthetic"])
        self.assertTrue(all(not item["registration_ready"] for item in self.contract["products"].values()))

    def test_missing_product_fails_closed(self):
        changed = copy.deepcopy(self.contract)
        changed["products"].pop("weather_place_forecast_change_daily")
        with self.assertRaisesRegex(seoul_urban_analytics.SkillError, "exact-set"):
            seoul_urban_analytics._load_contract(self.write_contract(changed))

    def test_schema_drift_fails_closed(self):
        changed = copy.deepcopy(self.contract)
        changed["products"]["transit_parking_full_risk"]["rows"][0].pop("avail_pct")
        with self.assertRaisesRegex(seoul_urban_analytics.SkillError, "schema drift"):
            seoul_urban_analytics._load_contract(self.write_contract(changed))

    def test_duplicate_primary_key_fails_closed(self):
        changed = copy.deepcopy(self.contract)
        rows = changed["products"]["weather_place_forecast_change_daily"]["rows"]
        rows[1]["product_row_id"] = rows[0]["product_row_id"]
        with self.assertRaisesRegex(seoul_urban_analytics.SkillError, "기본키"):
            seoul_urban_analytics._load_contract(self.write_contract(changed))

    def test_null_primary_key_fails_closed(self):
        changed = copy.deepcopy(self.contract)
        changed["products"]["transit_parking_full_risk"]["rows"][0]["parking_id"] = None
        with self.assertRaisesRegex(seoul_urban_analytics.SkillError, "기본키"):
            seoul_urban_analytics._load_contract(self.write_contract(changed))


class QueryTests(unittest.TestCase):
    def setUp(self):
        self.contract = seoul_urban_analytics._load_contract(FIXTURE_PATH)

    def args(self, **overrides):
        values = {
            "product_id": "weather_place_forecast_change_daily",
            "filter": [],
            "limit": 20,
            "cursor": None,
        }
        values.update(overrides)
        return argparse.Namespace(**values)

    def test_catalog_returns_exact_six_without_rows(self):
        payload = seoul_urban_analytics._catalog(self.contract)
        self.assertEqual(payload["product_count"], 6)
        self.assertTrue(payload["fixture"])
        self.assertTrue(all("rows" not in product for product in payload["products"]))

    def test_describe_omits_fixture_rows(self):
        payload = seoul_urban_analytics._describe(self.contract, "commerce_flow_monthly")
        self.assertEqual(payload["product_id"], "commerce_flow_monthly")
        self.assertNotIn("rows", payload)

    def test_unknown_product_is_not_guessed(self):
        with self.assertRaises(seoul_urban_analytics.SkillError) as context:
            seoul_urban_analytics._product(self.contract, "weather")
        self.assertEqual(context.exception.code, "unknown_product")

    def test_equality_filter_returns_only_matching_rows(self):
        payload = seoul_urban_analytics._query(
            self.contract,
            self.args(filter=["change_state=changed"]),
        )
        self.assertEqual(payload["count"], 1)
        self.assertEqual(payload["rows"][0]["change_state"], "changed")

    def test_unknown_filter_fails_closed(self):
        with self.assertRaisesRegex(seoul_urban_analytics.SkillError, "허용되지 않은"):
            seoul_urban_analytics._query(self.contract, self.args(filter=["gu=가상구"]))

    def test_filter_requires_name_value_shape(self):
        with self.assertRaisesRegex(seoul_urban_analytics.SkillError, "column=value"):
            seoul_urban_analytics._filters(["change_state"])

    def test_duplicate_filter_is_rejected(self):
        with self.assertRaisesRegex(seoul_urban_analytics.SkillError, "중복"):
            seoul_urban_analytics._filters(["change_state=changed", "change_state=unchanged"])

    def test_limit_bounds_are_enforced(self):
        for limit in (0, 101):
            with self.subTest(limit=limit), self.assertRaisesRegex(seoul_urban_analytics.SkillError, "limit"):
                seoul_urban_analytics._query(self.contract, self.args(limit=limit))

    def test_rows_are_sorted_by_primary_key(self):
        changed = copy.deepcopy(self.contract)
        changed["products"]["weather_place_forecast_change_daily"]["rows"].reverse()
        payload = seoul_urban_analytics._query(changed, self.args())
        keys = [row["product_row_id"] for row in payload["rows"]]
        self.assertEqual(keys, sorted(keys))

    def test_cursor_reads_second_page_for_same_query(self):
        first = seoul_urban_analytics._query(self.contract, self.args(limit=1))
        self.assertIsNotNone(first["next_cursor"])
        second = seoul_urban_analytics._query(
            self.contract,
            self.args(limit=1, cursor=first["next_cursor"]),
        )
        self.assertEqual(second["count"], 1)
        self.assertNotEqual(first["rows"][0]["product_row_id"], second["rows"][0]["product_row_id"])

    def test_cursor_is_bound_to_query(self):
        first = seoul_urban_analytics._query(self.contract, self.args(limit=1))
        with self.assertRaisesRegex(seoul_urban_analytics.SkillError, "일치하지"):
            seoul_urban_analytics._query(
                self.contract,
                self.args(filter=["change_state=changed"], cursor=first["next_cursor"]),
            )

    def test_cursor_is_bound_to_publication_and_schema(self):
        first = seoul_urban_analytics._query(self.contract, self.args(limit=1))
        for field in ("publication_id", "schema_version"):
            cursor = seoul_urban_analytics._decode_cursor(first["next_cursor"])
            cursor[field] = "different"
            with self.subTest(field=field), self.assertRaisesRegex(seoul_urban_analytics.SkillError, "일치하지"):
                seoul_urban_analytics._query(
                    self.contract,
                    self.args(limit=1, cursor=seoul_urban_analytics._encode_cursor(cursor)),
                )

    def test_malformed_cursor_is_rejected(self):
        with self.assertRaisesRegex(seoul_urban_analytics.SkillError, "cursor"):
            seoul_urban_analytics._query(self.contract, self.args(cursor="not-a-cursor"))


class CliTests(unittest.TestCase):
    def test_preflight_is_secret_free_and_offline(self):
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = seoul_urban_analytics.run(["preflight"])
        payload = json.loads(stdout.getvalue())
        self.assertEqual(code, 0)
        self.assertEqual(payload["mode"], "fixture_only")
        self.assertFalse(payload["live_network"])
        self.assertFalse(payload["credential_required"])

    def test_query_cli_returns_typed_fixture_response(self):
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = seoul_urban_analytics.run([
                "query",
                "--product-id",
                "commerce_flow_monthly",
                "--filter",
                "event_type=opened",
            ])
        payload = json.loads(stdout.getvalue())
        self.assertEqual(code, 0)
        self.assertTrue(payload["fixture"])
        self.assertFalse(payload["registration_ready"])
        self.assertEqual(payload["count"], 1)

    def test_cli_error_is_typed_json(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = seoul_urban_analytics.run(["describe", "--product-id", "unknown"])
        payload = json.loads(stderr.getvalue())
        self.assertEqual(code, 2)
        self.assertEqual(payload["error"]["code"], "unknown_product")

    def test_cli_has_no_key_or_live_transport_option(self):
        parser = seoul_urban_analytics._parser()
        option_strings = {
            option
            for action in parser._actions
            for option in action.option_strings
        }
        self.assertFalse(any("key" in option.lower() for option in option_strings))
        self.assertFalse(any("url" in option.lower() for option in option_strings))


if __name__ == "__main__":
    unittest.main()
