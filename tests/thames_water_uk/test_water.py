"""Offline contract tests for the smart meter client and hourly ledger."""

import json
from datetime import date, datetime, UTC, timedelta
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[2]
COMPONENT = ROOT / "custom_components/thames_water_uk"
sys.path.insert(0, str(COMPONENT))
import client
import usage

NOW = datetime(2026, 12, 16, 18, tzinfo=UTC)
TODAY = NOW.date()


def lines(n=24):
    return [{"Label": f"{i:02}:00", "Usage": i, "extra": "unused"} for i in range(n)]


class Meter(unittest.TestCase):
    def test_missing_estimated_duplicated_future(self):
        rows = lines()
        rows[1]["IsEstimated"] = True
        rows[2]["Usage"] = None
        rows[3]["Usage"] = -3
        result = usage.parse_day(TODAY, rows + [rows[4]], NOW)
        self.assertEqual(len(result), 14)
        info = usage.summary(result, NOW, 0.003)
        self.assertIsNone(info["possible_leak"])
        self.assertIsNone(info["overnight"])
        self.assertEqual(info["hour"], 17)
        self.assertIsNone(info["day"])

    def test_zeros(self):
        rows = [{"Label": f"{i}:00", "Usage": 0} for i in range(1, 5)]
        d = usage.summary(usage.parse_day(TODAY, rows, NOW), NOW, 0.003)
        self.assertIs(d["possible_leak"], False)
        self.assertEqual(d["overnight"], 0)

    def test_costs_and_leak(self):
        readings = {}
        for i in range(31):
            readings.update(usage.parse_day(TODAY - timedelta(days=i), lines(), NOW))
        d = usage.summary(readings, NOW, 0.003)
        self.assertEqual(d["week"], 7 * 276)
        self.assertEqual(d["month_cost"], 24.84)
        self.assertEqual(d["overnight"], 10)
        self.assertTrue(d["possible_leak"])
        self.assertFalse(d["missing"])

    def test_dst(self):
        for day, count in [(date(2026, 3, 29), 23), (date(2026, 10, 25), 25)]:
            rows = [
                {"Label": h.astimezone(usage.UK).strftime("%H:%M"), "Usage": 1}
                for h in usage.hours(day)
            ]
            self.assertEqual(len(usage.parse_day(day, rows, NOW)), count)
        self.assertEqual(len(usage.parse_day(day, lines(), NOW)), 23)

    def test_repaired_sum(self):
        items = {7200: 3, 0: 4, 3600: 2}
        self.assertEqual([r["sum"] for r in usage.series(items, 3600)], [6, 9])

    def test_skip_only_complete_dates(self):
        for day in (TODAY, date(2026, 3, 29), date(2026, 10, 25)):
            complete = {int(h.timestamp()): 0 for h in usage.hours(day)}
            days, cursor = usage.plan(day + timedelta(days=1), 31, 0, complete)
            self.assertEqual(len(days), 6)
            self.assertNotIn(day, days)
            complete.popitem()
            self.assertIn(day, usage.plan(day + timedelta(days=1), 31, 0, complete)[0])

    def test_rotation(self):
        cursor, found = 0, set()
        for _ in range(10):
            days, cursor = usage.plan(TODAY, 31, cursor)
            found.update(days)
        self.assertEqual(len(found), 32)

    def test_packaging(self):
        manifest = json.loads((COMPONENT / "manifest.json").read_text())
        self.assertEqual(manifest["domain"], COMPONENT.name)
        self.assertEqual(
            (COMPONENT / "strings.json").read_bytes(),
            (COMPONENT / "translations/en.json").read_bytes(),
        )
        for path in COMPONENT.glob("*.py"):
            compile(path.read_text(encoding="utf8"), path.name, "exec")


class Portal(unittest.TestCase):
    def setUp(self):
        self.c = client.Client(
            dict(
                username="example",
                password="fixture",
                account_number="0001",
                meter_id="012",
            )
        )
        self.addCleanup(self.c.close)

    def test_form(self):
        r = SimpleNamespace(
            url="https://example.org/?state=a%3D%3D",
            text='<input value="test&amp;x" type="hidden" name="id_token">',
        )
        self.assertEqual(client.read_form(r), {"state": "a==", "id_token": "test&x"})
        r.text = ""
        with self.assertRaisesRegex(client.PortalError, "account_form_changed"):
            client.read_form(r)

    def test_portal(self):
        stages = []

        def request(stage, url, **kw):
            stages.append(stage)
            r = SimpleNamespace(url=url, text="", json=lambda: {"status": "200"})
            if stage == "authorize":
                self.state = kw["params"]["state"]
                for key in ("trans", "csrf"):
                    self.c.session.cookies.set("x-ms-cpim-" + key, "fixture")
            if stage == "confirmation":
                r.url = (
                    client.RETURN
                    + "#"
                    + urlencode({"state": self.state, "code": "opaque=="})
                )
            if stage == "exchange":
                r.json = lambda: {"id_token": "first", "refresh_token": "fixture"}
            if stage == "account_login":
                self.assertEqual(kw["data"], {"state": "form", "id_token": "token"})
            if stage == "account_form":
                self.assertEqual(url, client.ACCOUNT + "/login")
                self.assertEqual(kw["data"], {"state": "", "id_token": "first"})
                r.text = "<input id='id_token' value='token'><input name='state' value='form'>"
            if stage == "meter":
                self.assertEqual(kw["params"]["meter"], "012")
                r.json = lambda: {
                    "Lines": lines(),
                    "IsConsumptionAvailable": False,
                    "IsDataAvailable": True,
                    "new_field": 123,
                }
            return r

        with patch.object(self.c, "request", request):
            self.assertEqual(self.c.fetch(TODAY), lines())
            self.c.fetch(TODAY)
        self.assertEqual(stages.count("credentials"), 1)
        self.assertLess(stages.index("account_login"), stages.index("account"))

    def test_refusal(self):
        with patch.object(
            self.c.session,
            "request",
            return_value=SimpleNamespace(status_code=403, ok=False, is_redirect=False),
        ):
            with self.assertRaisesRegex(client.PortalError, "account_http_403"):
                self.c.request("account", "https://example.org")

    def test_refresh_rotates_without_password(self):
        self.c._refresh = "old"
        response = SimpleNamespace(
            json=lambda: {"id_token": "fresh", "refresh_token": "rotated"}
        )
        with (
            patch.object(self.c, "request", return_value=response) as request,
            patch.object(self.c, "_start_account_session") as start,
        ):
            self.c.login()
            request.assert_called_once()
            self.assertEqual(request.call_args.kwargs["data"]["refresh_token"], "old")
            self.assertEqual(self.c._refresh, "rotated")
            start.assert_called_once_with("fresh")

    def test_cookie_scopes(self):
        self.c._refresh = "old"
        jar = self.c.session.cookies
        jar.set("login", "fixture", domain="login.thameswater.co.uk")
        jar.set("account", "old", domain="myaccount.thameswater.co.uk")
        jar.set("expired", "old", domain="login.thameswater.co.uk", expires=1)
        response = SimpleNamespace(json=lambda: {"id_token": "fresh"})
        with (
            patch.object(self.c, "request", return_value=response),
            patch.object(self.c, "_start_account_session"),
        ):
            self.c.login()
        self.assertEqual(jar.get_dict(), {"login": "fixture"})

    def test_session_expiry_only_one_fresh_grant(self):
        self.c._refresh = "old"
        token = SimpleNamespace(json=lambda: {"id_token": "first"})
        prompt = SimpleNamespace(
            url=client.IDENTITY + "authorize?state=form", text="<html></html>"
        )
        with (
            patch.object(self.c, "request", side_effect=[token, prompt, prompt]),
            patch.object(
                self.c, "_password_grant", return_value={"id_token": "second"}
            ) as grant,
        ):
            with self.assertRaisesRegex(client.PortalError, "identity_session_expired"):
                self.c.login()
            grant.assert_called_once()
        self.assertFalse(self.c.connected)

    def test_expired_identity_recovers(self):
        self.c._refresh = "old"
        token = SimpleNamespace(json=lambda: {"id_token": "first"})
        prompt = SimpleNamespace(
            url=client.IDENTITY + "authorize?state=form", text="<html></html>"
        )
        accepted = SimpleNamespace(
            url=client.IDENTITY + "authorize?state=form",
            text="<input name=id_token value=valid>",
        )
        with (
            patch.object(
                self.c, "request", side_effect=[token, prompt, accepted, None, None]
            ),
            patch.object(
                self.c,
                "_password_grant",
                return_value={"id_token": "second", "refresh_token": "latest"},
            ) as grant,
        ):
            self.c.login()
            grant.assert_called_once()
        self.assertTrue(self.c.connected)
        self.assertEqual(self.c._refresh, "latest")

    def test_no_password_on_throttle_or_refusal(self):
        for error in (
            client.RateLimited("3600"),
            client.PortalError("account_form_http_403"),
            client.PortalError("account_form_changed"),
        ):
            self.c._refresh = "old"
            token = SimpleNamespace(json=lambda: {"id_token": "first"})
            with (
                patch.object(self.c, "request", side_effect=[token, error]),
                patch.object(self.c, "_password_grant") as grant,
            ):
                with self.assertRaises(client.PortalError):
                    self.c.login()
                grant.assert_not_called()

    def test_missing_identity(self):
        with (
            patch.object(self.c, "_password_grant", return_value={}),
            patch.object(self.c, "request") as req,
        ):
            with self.assertRaisesRegex(client.PortalError, "missing_identity"):
                self.c.login()
            req.assert_not_called()

    def test_meter_refusal_does_not_trigger_new_login(self):
        self.c.connected = True
        with patch.object(
            self.c.session,
            "request",
            return_value=SimpleNamespace(status_code=403, ok=False, is_redirect=False),
        ) as req:
            with self.assertRaisesRegex(client.PortalError, "meter_http_403"):
                self.c.fetch(TODAY)
            req.assert_called_once()

    def test_expired(self):
        self.c.connected = True
        with patch.object(
            self.c, "request", return_value=SimpleNamespace(json=lambda: None)
        ):
            with self.assertRaisesRegex(client.PortalError, "session_expired"):
                self.c.fetch(TODAY)
            self.assertFalse(self.c.connected)


if __name__ == "__main__":
    unittest.main()
