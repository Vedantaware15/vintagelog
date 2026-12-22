"""Credentials in a source URL never reach the store, a run record or an error message."""

from __future__ import annotations

import http.client
import json
import tempfile
import time
import unittest
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from tests.fixtures import make_test_registry, snapshot_metrics_body
from vintagelog import collect
from vintagelog.http import Attempt, FetchResult, fetch
from vintagelog.redact import redact_text, redact_url, scrub, url_secrets
from vintagelog.sources import Registry, RequestSpec, Source, load_config
from vintagelog.store import Store

VECTORS = json.loads(
    (Path(__file__).resolve().parents[1] / "worker" / "redaction-vectors.json").read_text(encoding="utf-8")
)
KEY = "s3cr3t-k3y-0123456789"
URL = f"https://data.example.test/v1/snapshot/latest?api_key={KEY}&series=all"
STORED = "https://data.example.test/v1/snapshot/latest?api_key=REDACTED&series=all"
T0 = datetime(2026, 11, 6, 0, 10, tzinfo=UTC)


def _source(**changes: Any) -> Source:
    return replace(make_test_registry()["demo_metrics"], url=URL, **changes)


def _ok(url: str) -> FetchResult:
    return FetchResult(
        url=url,
        status=200,
        body=snapshot_metrics_body("2026-11-06T00:00:00.000Z"),
        received_at=T0,
        server_date=T0,
        attempts=[Attempt(at="2026-11-06T00:10:00.000Z", status=200, error=None, waited_s=0.0)],
    )


class RedactUrlTests(unittest.TestCase):
    def test_shared_cases(self) -> None:
        params = tuple(name.strip() for name in VECTORS["redact_params"])
        for case in VECTORS["cases"]:
            with self.subTest(url=case["url"]):
                self.assertEqual(redact_url(case["url"], params), case["stored"])
                self.assertEqual(redact_url(case["stored"], params), case["stored"])
        for case in VECTORS["texts"]:
            with self.subTest(text=case["text"]):
                self.assertEqual(redact_text(case["text"], params), case["stored"])

    def test_secrets_are_found_as_written_and_decoded(self) -> None:
        found = url_secrets("https://api.example.test/v1?token=ab%2Bcd+ef&x=1&secret=abc")
        self.assertEqual(found, {"ab%2Bcd+ef", "ab+cd+ef", "ab+cd ef"})
        text = scrub("failed: /v1?token=ab%2Bcd+ef (ab+cd ef)", found)
        self.assertEqual(text, "failed: /v1?token=REDACTED (REDACTED)")


    def test_secrets_are_found_wherever_a_url_is_redacted(self) -> None:
        for url in (
            "https://api.example.test/v1?series=GDP;token=abcd efgh",
            "https://api.example.test/v1?next=https://x.example.test/?token=abcd efgh&page=2",
            "https://api.example.test/v1;token=abcd efgh",
        ):
            with self.subTest(url):
                self.assertNotIn("efgh", redact_url(url))
                self.assertNotIn("efgh", scrub(f"InvalidURL: {url!r}", url_secrets(url)))

    def test_escaped_forms_of_a_credential_are_replaced(self) -> None:
        for value in ("ab\ncdefgh", "ab\\cdefgh", "ab'cd\"efgh", "ab'cdefgh", 'ab"cdefgh', "ab\u00e9\tefgh"):
            url = f"https://api.example.test/v1?token={value}&q=\"x\""
            for text in (url, repr(url), json.dumps(url), json.dumps(url, ensure_ascii=False)):
                with self.subTest(text):
                    self.assertNotIn("efgh", scrub(f"InvalidURL: {text}", url_secrets(url)))


    def test_a_long_text_takes_no_long_time(self) -> None:
        # Quadratic work needs minutes for this text, linear work a fraction of a second.
        text = "https://api.example.test/v1?x=" + ";a=" * 100_000
        for redact in (redact_text, redact_url):
            started = time.perf_counter()
            self.assertEqual(redact(text), text)
            self.assertEqual(redact(f"{text};token=abcd"), f"{text};token=REDACTED")
            self.assertLess(time.perf_counter() - started, 10)


class CollectTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "store"
        self.store = Store(self.root)

    def collect(self, spec: Source, fetcher: Any, **kwargs: Any) -> dict[str, Any]:
        options: dict[str, Any] = {"run_id": "20261106T001000Z-abcdef", "backfill": False, **kwargs}
        return collect.collect_source(self.store, spec, fetcher=fetcher, collector_commit=None, **options)

    def assert_key_not_stored(self, *records: Any) -> None:
        for record in records:
            self.assertNotIn(KEY, json.dumps(record))
        for path in self.root.rglob("*"):
            if path.is_file():
                self.assertNotIn(KEY.encode(), path.read_bytes(), path)

    def test_the_request_keeps_the_key_and_the_store_does_not(self) -> None:
        asked: list[str] = []

        def fetcher(url: str, **_kwargs: Any) -> FetchResult:
            asked.append(url)
            return _ok(url)

        entry = self.collect(_source(), fetcher)
        self.assertEqual(asked, [URL])
        self.assertIsNone(entry["error"])
        self.assertEqual(entry["url"], STORED)
        endpoints = {row["endpoint"] for row in self.store.observations()}
        self.assertEqual(endpoints, {STORED})
        self.assert_key_not_stored(entry)

    def test_every_page_and_receipt_is_redacted(self) -> None:
        def next_page(_body: bytes, url: str) -> tuple[str | None, dict[str, Any] | None]:
            return (None if "page=2" in url else f"{url}&page=2"), None

        spec = _source(next_page=next_page, max_pages=2)
        first = self.collect(spec, lambda url, **_kw: _ok(url))
        again = self.collect(spec, lambda url, **_kw: _ok(url), run_id="20261106T011000Z-abcdef")
        self.assertEqual([p["url"] for p in first["raw_pages"]], [STORED, f"{STORED}&page=2"])
        self.assertGreater(again["n_same"], 0)
        self.assert_key_not_stored(first, again)

    def test_a_named_parameter_is_redacted(self) -> None:
        url = f"https://data.example.test/v1?user_code={KEY}"
        for name in ("user_code", " User_Code ", "user-code"):
            with self.subTest(name):
                spec = replace(make_test_registry()["demo_metrics"], url=url, redact_params=(name,))
                entry = self.collect(spec, lambda url, **_kw: _ok(url))
                self.assertEqual(entry["url"], "https://data.example.test/v1?user_code=REDACTED")
                self.assert_key_not_stored(entry)

    def test_errors_do_not_name_the_key(self) -> None:
        def broken(req: Any, _timeout: float) -> Any:
            raise http.client.InvalidURL(f"URL can't contain control characters. {req.full_url!r}")

        def transport(url: str, **_kwargs: Any) -> FetchResult:
            return fetch(url, attempts=1, opener=broken)

        def refused(url: str, **_kwargs: Any) -> FetchResult:
            raise ValueError(f"cannot fetch {url}")

        def next_page(_body: bytes, url: str) -> tuple[str | None, dict[str, Any] | None]:
            raise RuntimeError(f"no next page after {url}")

        def request_builder(_backfill: bool) -> RequestSpec:
            return RequestSpec(url=URL.replace("https:", "http:"))

        for name, spec, fetcher in (
            ("transport", _source(), transport),
            ("fetcher", _source(), refused),
            ("pagination", _source(next_page=next_page, max_pages=2), lambda url, **_kw: _ok(url)),
            ("builder", _source(request_builder=request_builder), refused),
        ):
            with self.subTest(name):
                entry = self.collect(spec, fetcher)
                self.assertIn("REDACTED", entry["error"])
                self.assert_key_not_stored(entry)

    def test_errors_do_not_name_a_key_seen_nowhere_else(self) -> None:
        """The key is in the message only, so just its parameter's name can give it away."""
        named = f"https://data.example.test/v1?page=2&user_code={KEY}"
        plain = replace(make_test_registry()["demo_metrics"], redact_params=())

        def request_builder(_backfill: bool) -> RequestSpec:
            raise RuntimeError(f"cannot sign {URL}")

        def next_page(_body: bytes, url: str) -> tuple[str | None, dict[str, Any] | None]:
            raise RuntimeError(f"unexpected link {named!r}")

        def older_worker(url: str, **_kwargs: Any) -> FetchResult:
            attempt = Attempt(at="2026-11-06T00:10:00.000Z", status=None, error=f"at {URL}", waited_s=0.0)
            return FetchResult(url=url, error=f"TypeError: cannot reach {URL}", attempts=[attempt])

        with self.assertWarnsRegex(UserWarning, "user_code"):
            paginated = replace(plain, next_page=next_page, max_pages=2, redact_params=("user_code",))
        for name, spec, fetcher in (
            ("builder", replace(plain, request_builder=request_builder), older_worker),
            ("pagination", paginated, lambda url, **_kw: _ok(url)),
            ("older worker", plain, older_worker),
        ):
            with self.subTest(name):
                entry = self.collect(spec, fetcher)
                self.assertIn("REDACTED", entry["error"])
                self.assert_key_not_stored(entry)

    def test_a_very_long_next_link_is_refused(self) -> None:
        # Each credential in the link is searched for in the error text, which quotes the link here.
        link = f"{URL}&x= " + ";token=".join(str(n) for n in range(10**4, 6 * 10**4))

        def refused(url: str, **_kwargs: Any) -> FetchResult:
            return _ok(url) if url == URL else FetchResult(url=url, error=f"cannot fetch {url}")

        for length, error in ((len(link), "longer than 8192"), (8192, "page 2: cannot fetch")):
            with self.subTest(length):
                spec = _source(next_page=lambda _body, _url, n=length: (link[:n], None), max_pages=3)
                started = time.perf_counter()
                entry = self.collect(spec, refused)
                self.assertLess(time.perf_counter() - started, 5)
                self.assertIn(error, entry["error"])
                self.assert_key_not_stored(entry)

    def test_worker_records_match_with_and_without_the_key(self) -> None:
        for url in (STORED, URL):
            res = _ok(url)
            replayed = collect._replayed(res, spec=_source(), worker_url=url)
            self.assertIs(replayed(URL), res)
        other = collect._replayed(_ok(STORED), spec=_source(), worker_url=STORED.replace("all", "one"))
        self.assertEqual(other(URL).error, "worker: URL differs from configured source")

    def test_worker_record_is_refused_when_redaction_hides_a_parameter(self) -> None:
        # A server that separates parameters with ";" sees another series here.
        base = "https://api.example.test/v1?token=abcd"
        for ours, theirs, error in (
            (f"{base};series=a", f"{base};series=b", "cannot check"),
            (f"{base}%3Bx&series=a", f"{base}&series=a", None),
        ):
            with self.subTest(ours):
                spec = replace(_source(), url=ours)
                self.assertEqual(redact_url(ours), redact_url(theirs))
                replayed = collect._replayed(_ok(theirs), spec=spec, worker_url=redact_url(theirs))(ours)
                if error is None:
                    self.assertIsNone(replayed.error)
                else:
                    self.assertIn(error, replayed.error)
                    self.assertIsNone(replayed.body)
        # A Worker of 0.3.0 or earlier reports its full URL.
        res = _ok(f"{base};series=b")
        replayed = collect._replayed(res, spec=replace(_source(), url=base), worker_url=res.url)(base)
        self.assertIn("cannot check", replayed.error)

    def test_unsupported_worker_runs_are_redacted(self) -> None:
        record = collect._record_unsupported_worker_run(
            self.store,
            Registry([_source()]),
            {"run_id": "20261106T001000Z-abcdef", "sources": ["demo_metrics"]},
            collector_commit=None,
            worker_version=None,
            now=T0,
        )
        self.assertEqual(record["sources"][0]["url"], STORED)
        self.assert_key_not_stored(record)


class ConfigTests(unittest.TestCase):
    TEXT = """
[[sources]]
id = "demo"
provider = "demo"
url = "https://data.example.test/v1?user_code=x&pin=y"
terms_url = "https://data.example.test/terms"
attribution = "demo"
parser = "altme_fng"
redact_params = {}
[[sources.series]]
id = "s"
asset = "a"
unit = "u"
"""

    def load(self, value: str) -> Source:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "vintagelog.toml"
            path.write_text(self.TEXT.format(value), encoding="utf-8")
            return load_config(path).registry["demo"]

    def test_redact_params(self) -> None:
        self.assertEqual(self.load('["User_Code", " pin "]').redact_params, ("User_Code", "pin"))
        for bad in ('"user_code"', "[1]", '[""]', "7", '["usr_code"]', '["pin", "user"]'):
            with self.subTest(bad), self.assertRaisesRegex(ValueError, "redact_params"):
                self.load(bad)


if __name__ == "__main__":
    unittest.main()
