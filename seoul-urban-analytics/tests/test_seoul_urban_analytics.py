import contextlib
import importlib.util
import io
import json
import os
import pathlib
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse


ROOT = pathlib.Path(__file__).resolve().parents[2]
MODULE_PATH = ROOT / "seoul-urban-analytics" / "scripts" / "seoul_urban_analytics.py"
SPEC = importlib.util.spec_from_file_location("seoul_urban_analytics", MODULE_PATH)
client = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules[SPEC.name] = client
SPEC.loader.exec_module(client)


PRODUCT_ID = "weather_place_forecast_change_daily"
PRODUCT_IDS = sorted(client.EXACT_PRODUCT_IDS)


def bundle(product_ids=PRODUCT_IDS):
    return {"bundle_id": client.SKILL_BUNDLE_ID, "registration_ready": True, "products": [
        {"product_id": product_id, "publication_id": "pub-1", "registration_ready": True, "blockers": []}
        for product_id in product_ids
    ]}


def detail():
    return {"bundle_id": client.SKILL_BUNDLE_ID, "product_id": PRODUCT_ID, "publication_id": "pub-1",
            "registration_ready": True, "blockers": [],
            "metadata": {"columns": [{"name": "place_id"}, {"name": "forecast_date"}]}}


def page(limit=100):
    return {"bundle_id": client.SKILL_BUNDLE_ID, "product_id": PRODUCT_ID, "publication_id": "pub-1",
            "row_count": 1, "limit": limit, "has_more": False, "next_cursor": None,
            "rows": [{"place_id": "place-a", "forecast_date": "2026-08-05"}]}


class MockApi:
    def __init__(self):
        self.responses = {}
        self.requests = []
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self.handler())
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def handler(self):
        api = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                parsed = urlparse(self.path)
                api.requests.append({"path": parsed.path, "query": parse_qs(parsed.query), "authorization": self.headers.get("Authorization")})
                status, content_type, body, headers = api.responses.get(parsed.path, (404, "application/problem+json", {"code": "unknown_product"}, {}))
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(body if isinstance(body, bytes) else json.dumps(body).encode("utf-8"))

            def log_message(self, *_args):
                return

        return Handler

    @property
    def base_url(self):
        return f"http://127.0.0.1:{self.server.server_port}/"

    def start(self):
        self.thread.start()
        return self

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.api = MockApi().start()
        self.previous = {name: os.environ.get(name) for name in (client.API_BASE_URL_ENV, client.API_KEY_ENV)}
        os.environ[client.API_BASE_URL_ENV] = self.api.base_url
        os.environ[client.API_KEY_ENV] = "test-api-key"
        self.api.responses = {
            "/skill/v1/bundles/seoul-urban-analytics": (200, "application/json", bundle(), {}),
            f"/skill/v1/products/{PRODUCT_ID}": (200, "application/json", detail(), {}),
            f"/skill/v1/products/{PRODUCT_ID}/data": (200, "application/json", page(), {}),
        }

    def tearDown(self):
        self.api.close()
        for name, value in self.previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value

    def test_query_uses_exact_paths_bearer_and_public_column_filter(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = client.run(["query", "--product-id", PRODUCT_ID, "--filter", "place_id=place-a", "--from", "2026-08-01", "--to", "2026-08-05", "--limit", "100", "--cursor", "cursor-1"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output.getvalue())["row_count"], 1)
        self.assertEqual([request["path"] for request in self.api.requests], ["/skill/v1/bundles/seoul-urban-analytics", f"/skill/v1/products/{PRODUCT_ID}", f"/skill/v1/products/{PRODUCT_ID}/data"])
        self.assertEqual(self.api.requests[-1]["query"], {"place_id": ["place-a"], "from": ["2026-08-01"], "to": ["2026-08-05"], "limit": ["100"], "cursor": ["cursor-1"]})
        self.assertTrue(all(request["authorization"] == "Bearer test-api-key" for request in self.api.requests))

    def test_contract_drift_and_malformed_json_fail_closed(self):
        self.api.responses["/skill/v1/bundles/seoul-urban-analytics"] = (200, "application/json", bundle(PRODUCT_IDS[:-1]), {})
        error = io.StringIO()
        with contextlib.redirect_stderr(error):
            self.assertEqual(client.run(["catalog"]), 2)
        self.assertEqual(json.loads(error.getvalue())["error"]["code"], "response_contract_invalid")
        self.api.responses["/skill/v1/bundles/seoul-urban-analytics"] = (200, "application/json", b"not-json", {})
        error = io.StringIO()
        with contextlib.redirect_stderr(error):
            self.assertEqual(client.run(["catalog"]), 2)
        self.assertEqual(json.loads(error.getvalue())["error"]["code"], "malformed_response")

    def test_problem_statuses_are_typed_and_redirect_is_not_followed(self):
        endpoint = "/skill/v1/bundles/seoul-urban-analytics"
        for status, code in ((401, "api_key_missing"), (403, "api_key_forbidden"), (404, "unknown_product"), (409, "cursor_expired"), (429, "rate_limited"), (503, "product_not_ready")):
            with self.subTest(status=status):
                self.api.responses[endpoint] = (status, "application/problem+json", {"code": code, "detail": "safe"}, {})
                error = io.StringIO()
                with contextlib.redirect_stderr(error):
                    self.assertEqual(client.run(["catalog"]), 2)
                self.assertEqual(json.loads(error.getvalue())["error"]["code"], code)
        self.api.responses[endpoint] = (302, "application/problem+json", {"detail": "blocked"}, {"Location": f"{self.api.base_url}redirect"})
        error = io.StringIO()
        with contextlib.redirect_stderr(error):
            self.assertEqual(client.run(["catalog"]), 2)
        self.assertEqual(json.loads(error.getvalue())["error"]["code"], "api_error")
        self.assertEqual([request["path"] for request in self.api.requests][-1:], [endpoint])

    def test_credentials_are_required_but_never_echoed_and_base_must_be_origin(self):
        os.environ.pop(client.API_KEY_ENV)
        error = io.StringIO()
        with contextlib.redirect_stderr(error):
            self.assertEqual(client.run(["preflight"]), 2)
        self.assertNotIn("test-api-key", error.getvalue())
        self.assertEqual(json.loads(error.getvalue())["error"]["code"], "missing_api_key")
        with self.assertRaisesRegex(client.SkillError, "HTTPS origin"):
            client._api_config({client.API_BASE_URL_ENV: "https://api.example.test/path", client.API_KEY_ENV: "key"})


if __name__ == "__main__":
    unittest.main()
