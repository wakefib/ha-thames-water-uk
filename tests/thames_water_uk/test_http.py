"""Exercise requests' real encoding, cookie jar and redirects without a network."""

import json
import sys
from datetime import date
from pathlib import Path
from unittest import TestCase
from urllib.parse import parse_qs, urlencode, urlsplit
from http.client import HTTPMessage
from types import SimpleNamespace

import requests

sys.path.insert(
    0,
    str(
        Path(__file__).resolve().parents[2] / "custom_components/thames_water_uk"
    ),
)
from client import Client, RETURN, PortalError


class Fixture(requests.adapters.BaseAdapter):
    def __init__(self, check, redirect=None):
        self.check = check
        self.redirect = redirect
        self.logins = []

    def close(self):
        pass

    def send(self, request, **kwargs):
        parts = urlsplit(request.url)
        path = parts.path
        fields = parse_qs(request.body or "", keep_blank_values=True)
        response = requests.Response()
        response.url = request.url
        response.request = request
        response.status_code = 200
        headers = HTTPMessage()
        response.raw = SimpleNamespace(_original_response=SimpleNamespace(msg=headers))
        body = {}

        def go(target):
            response.status_code = 302
            response.headers["Location"] = target

        if path.endswith("/authorize"):
            self.state = parse_qs(parts.query)["state"][0]
            for name in ("csrf", "trans"):
                headers.add_header(
                    "Set-Cookie", f"x-ms-cpim-{name}=abc; Secure; Path=/"
                )
        elif path.endswith("/SelfAsserted"):
            self.check.assertIn("x-ms-cpim-csrf=abc", request.headers["Cookie"])
            self.check.assertEqual(fields["password"], ["fixture&="])
            body = {"status": "200"}
        elif path.endswith("/confirmed"):
            go(
                self.redirect
                or RETURN + "#" + urlencode({"code": "exchange+=", "state": self.state})
            )
        elif path.endswith("/token"):
            self.check.assertEqual(fields["code"], ["exchange+="])
            body = {"id_token": "identity+", "refresh_token": "renew"}
        elif path == "/login":
            self.logins.append(fields)
            if len(self.logins) == 1:
                go("https://login.thameswater.co.uk/form?state=form%3D")
            else:
                headers.add_header("Set-Cookie", "account=valid; Secure; Path=/")
                go("https://example.invalid/unused-landing")
        elif path == "/form":
            body = "<input type='hidden' id='id_token' value='second&amp;token'>"
        elif path in ("/mydashboard", "/mydashboard/my-meters-usage"):
            self.check.assertIn("account=valid", request.headers["Cookie"])
        elif path.endswith("/getSmartWaterMeterConsumptions"):
            self.check.assertIn("account=valid", request.headers["Cookie"])
            self.check.assertEqual(parse_qs(parts.query)["meter"], ["001"])
            body = {"Lines": [{"Label": "02:00", "Usage": 0}]}
        else:
            self.check.fail("Unexpected route")
        response._content = (
            body if isinstance(body, str) else json.dumps(body)
        ).encode()
        response._content_consumed = True
        return response


class SignIn(TestCase):
    def setUp(self):
        self.c = Client(
            {
                "username": "dummy@example.invalid",
                "password": "fixture&=",
                "account_number": "002",
                "meter_id": "001",
            }
        )
        self.addCleanup(self.c.close)
        self.fixture = Fixture(self)
        for scheme in ("https://", "http://"):
            self.c.session.mount(scheme, self.fixture)

    def test_full_exchange(self):
        self.assertEqual(
            self.c.fetch(date(2026, 12, 14)), [{"Label": "02:00", "Usage": 0}]
        )
        self.assertEqual(
            self.fixture.logins,
            [
                {"id_token": ["identity+"], "state": [""]},
                {"id_token": ["second&token"], "state": ["form="]},
            ],
        )

    def test_untrusted_destination(self):
        self.fixture.redirect = "https://example.invalid/landing"
        with self.assertRaisesRegex(PortalError, "confirmation_redirect"):
            self.c.login()
        self.assertFalse(self.fixture.logins)

    def test_mismatched_state(self):
        self.fixture.redirect = RETURN + "#code=x&state=unrelated"
        with self.assertRaisesRegex(PortalError, "confirmation_changed"):
            self.c.login()
        self.assertFalse(self.fixture.logins)
