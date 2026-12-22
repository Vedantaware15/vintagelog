"""Header values from environment variables reach the provider and nothing else."""

from __future__ import annotations

import contextlib
import gzip
import io
import json
import os
import tempfile
import unittest
import urllib.error
import urllib.request
from dataclasses import replace
from datetime import UTC, datetime
from email.message import Message
from pathlib import Path
from typing import Any
from unittest import mock

from tests.fixtures import make_test_registry, snapshot_metrics_body
from tests.test_landing import worker_run
from vintagelog import cli, collect
from vintagelog import http as vhttp
from vintagelog.http import FetchResult
from vintagelog.redact import header_secrets
from vintagelog.sources import HeaderValueError, Registry, RequestSpec, Source, load_config
from vintagelog.store import Store

KEY = "s3cr3t-k3y-0123456789"
PLAIN_KEY = "abcdef0123456789abcdef0123456789"
VARIABLE = "VINTAGELOG_TEST_API_KEY"
URL = "https://data.example.test/v1/index"
T0 = datetime(2026, 11, 6, 0, 10, tzinfo=UTC)
CONFIG = """
[[sources]]
id = "demo"
provider = "demo"
url = "https://data.example.test/v1/index"
terms_url = "https://data.example.test/terms"
attribution = "demo"
parser = "json_records"
{}
[sources.parser_options]
data_path = "data"
event_time_field = "at"
event_time_format = "iso"
[[sources.series]]
id = "demo.index"
asset = "DEMO"
unit = "index"
field = "value"
"""
HEADERS = f"""headers = {{ Accept = "application/json" }}
headers_env = {{ X-Api-Key = "{VARIABLE}" }}"""


def _environment(value: str | None) -> Any:
    kept = {name: text for name, text in os.environ.items() if name != VARIABLE}
    return mock.patch.dict(os.environ, kept if value is None else {**kept, VARIABLE: value}, clear=True)


def _source(**changes: Any) -> Source:
    changes = {"headers_env": (("X-Api-Key", VARIABLE),), **changes}
    return replace(make_test_registry()["demo_metrics"], **changes)


def _ok(url: str) -> FetchResult:
    body = snapshot_metrics_body("2026-11-06T00:00:00.000Z")
    return FetchResult(url=url, status=200, body=body, received_at=T0, server_date=T0)


class Response(io.BytesIO):
    """The part of an HTTP response that ``fetch`` reads."""

    status = 200
    headers = Message()


class BuildRequestTests(unittest.TestCase):
    def test_the_value_is_read_for_each_request(self) -> None:
        spec = _source(headers=(("Accept", "text/csv"),))
        for value in (KEY, f"  {KEY}\n", "another-key"):
            with self.subTest(value), _environment(value):
                self.assertEqual(
                    spec.build_request().headers, {"Accept": "text/csv", "X-Api-Key": value.strip()}
                )
        self.assertNotIn(KEY, repr(spec))

    def test_a_missing_or_unusable_value_is_an_error_without_the_value(self) -> None:
        for value, problem in (
            (None, "is not set or empty"),
            ("", "is not set or empty"),
            (" \n", "is not set or empty"),
            (f"{KEY}\r\nX-Other: 1", "line break"),
            (f"{KEY}\x7f", "not allowed"),
            (f"{KEY}\u2026", "not allowed"),
        ):
            with self.subTest(value), _environment(value):
                with self.assertRaises(HeaderValueError) as caught:
                    _source().build_request()
                for part in ("'demo_metrics'", VARIABLE, "'X-Api-Key'", problem):
                    self.assertIn(part, str(caught.exception))
                self.assertNotIn(KEY, str(caught.exception))

    def test_bearer_credentials_are_found_with_and_without_the_scheme(self) -> None:
        self.assertEqual(header_secrets([f"Bearer {KEY}"]), {f"Bearer {KEY}", KEY})
        self.assertEqual(header_secrets([KEY, "abc", ""]), {KEY})


class CollectTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name) / "store")

    def collect(self, spec: Source, fetcher: Any) -> dict[str, Any]:
        return collect.collect_source(
            self.store,
            spec,
            run_id="20261106T001000Z-abcdef",
            backfill=False,
            fetcher=fetcher,
            collector_commit=None,
        )

    def test_errors_do_not_hold_the_value(self) -> None:
        def refused(_url: str, *, headers: dict[str, str]) -> FetchResult:
            raise ValueError(f"cannot send {headers}")

        def parse(_body: bytes, _received_at: datetime) -> list[dict[str, Any]]:
            raise RuntimeError(f"no access with {KEY}")

        for value in (KEY, f"Bearer {KEY}"):
            for name, spec, fetcher in (
                ("fetcher", _source(), refused),
                ("parser", _source(parse=parse), lambda url, **_kw: _ok(url)),
            ):
                with self.subTest(name, value=value), _environment(value):
                    entry = self.collect(spec, fetcher)
                    self.assertIn("REDACTED", entry["error"])
                    self.assertNotIn(KEY, json.dumps(entry))

    def test_the_value_stays_on_the_configured_origin(self) -> None:
        asked: list[tuple[str, dict[str, str]]] = []

        def fetcher(url: str, *, headers: dict[str, str] | None = None) -> FetchResult:
            asked.append((url, dict(headers or {})))
            return _ok(url)

        links = [f"{URL}?page=2", "https://cdn.example.test/v1/index?page=3", None]
        spec = _source(url=URL, next_page=lambda _body, _url: (links.pop(0), None), max_pages=3)
        with _environment(KEY):
            self.assertIsNone(self.collect(spec, fetcher)["error"])
        sent = {"X-Api-Key": KEY}
        self.assertEqual(
            asked, [(URL, sent), (f"{URL}?page=2", sent), ("https://cdn.example.test/v1/index?page=3", {})]
        )

    def test_a_redirect_is_not_followed(self) -> None:
        asked: list[str] = []

        def redirecting(req: urllib.request.Request, _timeout: float) -> Any:
            asked.append(req.full_url)
            self.assertEqual(req.get_header("X-api-key"), KEY)
            target = Message()
            target["Location"] = "https://elsewhere.example.test/"
            raise urllib.error.HTTPError(req.full_url, 302, "Found", target, None)

        with _environment(KEY), mock.patch.object(vhttp, "_no_redirect_open", redirecting):
            entry = self.collect(_source(url=URL), vhttp.fetch)
        self.assertEqual((asked, entry["error"]), ([URL], "HTTP 302"))

    def test_a_worker_run_is_stored_without_the_variable(self) -> None:
        spec = _source()
        registry = Registry([spec])
        body = snapshot_metrics_body("2026-11-06T00:00:00.000Z")
        record = worker_run(registry, T0, {"demo_metrics": (200, body)})
        with _environment(None):
            stored = collect.ingest_worker_run(self.store, registry, record, collector_commit=None, now=T0)
        self.assertIsNone(stored["sources"][0]["error"])
        self.assertGreater(stored["sources"][0]["n_new"], 0)


class CommandLineTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.config = self.root / "vintagelog.toml"
        other = CONFIG.replace('"demo', '"other').format("")
        self.config.write_text(CONFIG.format(HEADERS) + other, encoding="utf-8")
        self.sent: list[str | None] = []

    def run_cli(self, *args: str) -> tuple[int, str]:
        def answer(req: urllib.request.Request, _timeout: float) -> Response:
            self.sent.append(req.get_header("X-api-key"))
            row = {"at": datetime.now(UTC).isoformat(), "value": 1.5}
            return Response(json.dumps({"data": [row]}).encode())

        out = io.StringIO()
        command = [args[0], "--store", str(self.root / "store"), *args[1:]]
        with (
            mock.patch.object(vhttp, "_no_redirect_open", answer),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(out),
        ):
            code = cli.main(command)
        return code, out.getvalue()

    def assert_key_nowhere(self, output: str) -> None:
        self.assertNotIn(KEY, output)
        files = [path for path in (self.root / "store").rglob("*") if path.is_file()]
        self.assertGreater(len(files), 3)
        for path in files:
            data = path.read_bytes()
            text = gzip.decompress(data) if path.suffix == ".gz" else data
            self.assertNotIn(KEY.encode(), text, path)

    def test_the_value_is_sent_and_not_kept(self) -> None:
        with _environment(KEY):
            code, output = self.run_cli("collect", "--config", str(self.config))
        self.assertEqual((code, self.sent), (0, [KEY, None]), output)
        self.assert_key_nowhere(output)
        with _environment(None):
            for command in (
                ["check", "--config", str(self.config)],
                ["asof", "--config", str(self.config), "--series", "demo.index", "--at", "2100-01-01T00:00Z"],
                ["revisions", "--series", "demo.index"],
                ["verify"],
            ):
                with self.subTest(command[0]):
                    code, output = self.run_cli(*command)
                    self.assertEqual(code, 0, output)

    def test_a_missing_variable_fails_only_its_source(self) -> None:
        with _environment(None):
            code, output = self.run_cli("collect", "--config", str(self.config))
        self.assertEqual((code, self.sent), (1, [None]))
        self.assertIn(f"config: Source 'demo': environment variable {VARIABLE}", output)
        self.assertIn("no usable data collected for source(s): demo\n", output)
        status = Store(self.root / "store").status()["sources"]
        self.assertIn(VARIABLE, json.dumps(status["demo"]))
        self.assertNotIn(VARIABLE, json.dumps(status["other"]))


class ConfigTests(unittest.TestCase):
    def load(self, lines: str) -> Source:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "vintagelog.toml"
            path.write_text(CONFIG.format(lines), encoding="utf-8")
            return load_config(path).registry["demo"]

    def test_loading_does_not_need_the_variable(self) -> None:
        with _environment(None):
            self.assertEqual(self.load(HEADERS).headers_env, (("X-Api-Key", VARIABLE),))
            self.assertEqual(self.load("headers_env = {}").headers_env, ())

    def test_invalid_tables_are_refused(self) -> None:
        for lines, problem in (
            (HEADERS.replace("Accept", "x-api-key"), "'X-Api-Key' is set more than once"),
            ('headers_env = { X-Key = "A", x-key = "B" }', "'x-key' is set more than once"),
            ('headers_env = "X-Api-Key"', "must be a table"),
            ("headers_env = []", "must be a table"),
            ('headers_env = { "X Api Key" = "A" }', "invalid header name"),
            ('headers_env = { "X-Api-Key\\n" = "A" }', "invalid header name"),
            ('headers_env = { X-Api-Key = "" }', "needs the name of an environment variable"),
            ("headers_env = { X-Api-Key = 7 }", "needs the name of an environment variable"),
            (f'headers_env = {{ X-Api-Key = "{KEY}" }}', "needs the name of an environment variable"),
            # Only letters and digits, like the keys of some providers.
            (f'headers_env = {{ X-Api-Key = "{PLAIN_KEY}" }}', "needs the name of an environment variable"),
        ):
            with self.subTest(lines), self.assertRaises(ValueError) as caught:
                self.load(lines)
            self.assertIn(problem, str(caught.exception))
            self.assertIn("'demo'", str(caught.exception))
            self.assertNotIn(KEY, str(caught.exception))
            self.assertNotIn(PLAIN_KEY, str(caught.exception))

    def test_a_request_builder_sets_its_own_headers(self) -> None:
        with self.assertRaisesRegex(ValueError, "no effect with a request builder"):
            _source(request_builder=lambda _backfill: RequestSpec(url=URL))

    def test_headers_of_a_plugin_may_be_a_dict(self) -> None:
        spec = _source(headers={"Accept": "text/csv"})
        with _environment(KEY):
            self.assertEqual(spec.build_request().headers, {"Accept": "text/csv", "X-Api-Key": KEY})


if __name__ == "__main__":
    unittest.main()
