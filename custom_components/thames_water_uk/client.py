"""Synchronous portal client. Call from an executor, never log HTTP bodies or URLs."""

import base64
import hashlib
import secrets
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

import requests

ACCOUNT = "https://myaccount.thameswater.co.uk"
POLICY = "B2C_1_tw_website_signin"
IDENTITY = "https://login.thameswater.co.uk/identity.thameswater.co.uk/"
AUTH = IDENTITY + POLICY.lower() + "/oauth2/v2.0/"
CLIENT_ID = "cedfde2d-79a7-44fd-9833-cae769640d3d"
RETURN = "https://www.thameswater.co.uk/login"


class PortalError(Exception):
    """Safe, categorical error with no request details."""


class RateLimited(PortalError):
    """Keep the server's requested delay without retaining its HTTP response."""

    def __init__(self, retry_after=None):
        super().__init__("rate_limited")
        self.seconds = 0
        if not retry_after:
            return
        try:
            if retry_after.isdecimal():
                self.seconds = int(retry_after)
            else:
                deadline = parsedate_to_datetime(retry_after)
                self.seconds = max(0, (deadline - datetime.now(UTC)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            self.seconds = 0


class LoginError(PortalError):
    """The portal explicitly refused the credentials."""


class Inputs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.fields = {}

    def handle_starttag(self, tag, attrs):
        if tag == "input":
            a = dict(attrs)
            self.fields[a.get("name") or a.get("id")] = a.get("value")


def read_form(response):
    form = Inputs()
    form.feed(response.text)
    params = parse_qs(urlsplit(response.url).query)
    state = form.fields.get("state") or params.get("state", [None])[0]
    token = form.fields.get("id_token")
    if not state or not token:
        raise PortalError("account_form_changed")
    return {"state": state, "id_token": token}


def payload(response, stage):
    try:
        value = response.json()
    except ValueError:
        raise PortalError(stage) from None
    if not isinstance(value, dict):
        raise PortalError(stage)
    return value


class Client:
    def __init__(self, settings):
        self.settings = settings
        self.session = requests.Session()
        self.session.trust_env = False
        self.session.headers["User-Agent"] = "HomeAssistant-ThamesWaterUK/0.1.5"
        self._refresh = None
        self.connected = False

    def close(self):
        self._refresh = None
        self.session.close()

    def request(self, stage, url, **kwargs):
        method = "POST" if "data" in kwargs else "GET"
        try:
            response = self.session.request(
                method, url, timeout=(8, 25), allow_redirects=False, **kwargs
            )
            for _ in range(10):
                if not response.is_redirect:
                    break
                if response.status_code in (307, 308) and method == "POST":
                    raise PortalError(stage + "_redirect")
                # The completed login sets the session cookie. Its landing page
                # can forward to unrelated services. Request our meter page directly.
                if stage == "account_login" and response.status_code in (302, 303):
                    return response
                target = response.next.url
                parts = urlsplit(target)
                if parts.scheme != "https" or parts.hostname not in {
                    "login.thameswater.co.uk",
                    "www.thameswater.co.uk",
                    "myaccount.thameswater.co.uk",
                    "identity.thameswater.co.uk",
                }:
                    raise PortalError(stage + "_redirect")
                if parts.fragment and stage == "confirmation":
                    response.url = target
                    return response
                method = "GET"
                response = self.session.get(
                    target, timeout=(8, 25), allow_redirects=False
                )
        except requests.RequestException:
            raise PortalError(stage + "_network") from None
        if response.status_code == 429:
            raise RateLimited(response.headers.get("Retry-After"))
        if stage == "meter" and response.status_code == 401:
            raise PortalError("session_expired")
        if not response.ok or response.is_redirect:
            raise PortalError(stage + "_http_" + str(response.status_code))
        return response

    def login(self):
        self.connected = False
        # Renew the account session without destroying the separate identity
        # session needed for the second sign-in form.
        jar = self.session.cookies
        jar.clear_expired_cookies()
        for domain in list(jar.list_domains()):
            if domain.lstrip(".") != urlsplit(IDENTITY).hostname:
                jar.clear(domain)
        tokens = None
        if self._refresh:
            try:
                response = self.request(
                    "refresh",
                    AUTH + "token",
                    data={
                        "client_id": CLIENT_ID,
                        "grant_type": "refresh_token",
                        "scope": "openid profile offline_access",
                        "refresh_token": self._refresh,
                    },
                )
                tokens = payload(response, "refresh_format")
            except PortalError as err:
                if str(err) != "refresh_http_400":
                    raise
                self._refresh = None
        if tokens is not None:
            try:
                self._finish_login(tokens)
                return
            except PortalError as err:
                if str(err) != "identity_session_expired":
                    raise
                # The grant was valid but the browser sign-in session has ended.
                # Do one fresh grant only. Never retry a refusal or rate limit.
                self._refresh = None
        jar.clear()
        self._finish_login(self._password_grant())

    def _finish_login(self, tokens):
        if tokens is None:
            raise PortalError("missing_identity")
        identity = tokens.get("id_token")
        if not isinstance(identity, str) or not identity:
            raise PortalError("missing_identity")
        self._refresh = tokens.get("refresh_token", self._refresh)
        self._start_account_session(identity)

    def _password_grant(self):
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        state = secrets.token_urlsafe(24)
        common = {
            "client_id": CLIENT_ID,
            "scope": "openid profile offline_access",
            "redirect_uri": RETURN,
        }
        self.request(
            "authorize",
            AUTH + "authorize",
            params=dict(
                common,
                response_type="code",
                response_mode="fragment",
                code_challenge=challenge.decode().rstrip("="),
                code_challenge_method="S256",
                nonce=secrets.token_urlsafe(24),
                state=state,
            ),
        )
        cookies = self.session.cookies.get_dict()
        csrf = cookies.get("x-ms-cpim-csrf")
        transaction = cookies.get("x-ms-cpim-trans")
        if not csrf or not transaction:
            raise PortalError("login_page_changed")
        params = {"tx": "StateProperties=" + transaction, "p": POLICY}
        result = payload(
            self.request(
                "credentials",
                IDENTITY + POLICY + "/SelfAsserted",
                params=params,
                headers={"x-csrf-token": csrf},
                data={
                    "request_type": "RESPONSE",
                    "email": self.settings["username"],
                    "password": self.settings["password"],
                },
            ),
            "login_response_changed",
        )
        if str(result.get("status")) != "200":
            if result.get("errorCode") in ("AADB2C90054", "AADB2C90225"):
                raise LoginError("invalid_auth")
            raise PortalError("sign_in_refused")
        response = self.request(
            "confirmation",
            IDENTITY + POLICY + "/api/CombinedSigninAndSignup/confirmed",
            params=dict(params, rememberMe="false", csrf_token=csrf),
        )
        fields = parse_qs(urlsplit(response.url).fragment)
        if fields.get("state") != [state] or not fields.get("code"):
            raise PortalError("confirmation_changed")
        response = self.request(
            "exchange",
            AUTH + "token",
            data=dict(
                common,
                grant_type="authorization_code",
                code_verifier=verifier,
                code=fields["code"][0],
                client_info="1",
            ),
        )
        return payload(response, "exchange_format")

    def _start_account_session(self, identity):
        # The account service initiates a second identity exchange. Its returned
        # form contains a separate token and a state bound to this session.
        page = self.request(
            "account_form", ACCOUNT + "/login", data={"state": "", "id_token": identity}
        )
        try:
            form = read_form(page)
        except PortalError:
            parts = urlsplit(page.url)
            if parts.hostname == urlsplit(IDENTITY).hostname and parse_qs(
                parts.query
            ).get("state"):
                raise PortalError("identity_session_expired") from None
            raise
        self.request("account_login", ACCOUNT + "/login", data=form)
        self.session.cookies.set(
            "b2cAuthenticated", "true", domain="myaccount.thameswater.co.uk"
        )
        # Establish the portal session before requesting the protected account page.
        self.request(
            "account",
            ACCOUNT + "/mydashboard/my-meters-usage",
            params={"contractAccountNumber": self.settings["account_number"]},
        )
        self.connected = True

    def fetch(self, day):
        if not self.connected:
            self.login()
        params = {
            "meter": self.settings["meter_id"],
            "granularity": "H",
            "premiseId": "",
            "isForC4C": "false",
        }
        for prefix in ("start", "end"):
            params.update(
                {
                    prefix + "Date": day.day,
                    prefix + "Month": day.month,
                    prefix + "Year": day.year,
                }
            )
        try:
            response = self.request(
                "meter",
                ACCOUNT + "/ajax/waterMeter/getSmartWaterMeterConsumptions",
                params=params,
                headers={
                    "X-Requested-With": "XMLHttpRequest",
                    "Referer": ACCOUNT + "/mydashboard/my-meters-usage",
                },
            )
            data = payload(response, "session_expired")
        except PortalError as err:
            if str(err) == "session_expired":
                self.connected = False
            raise
        if (
            data.get("IsError")
            or "Lines" not in data
            and data.get("IsDataAvailable") is not False
        ):
            raise PortalError("meter_error")
        # IsConsumptionAvailable may be false even with measured hourly lines.
        # Validate every individual Usage, label and estimate flag in parse_day.
        if data.get("IsDataAvailable") is False:
            return []
        lines = data.get("Lines")
        if lines is None:
            return []
        if not isinstance(lines, list):
            raise PortalError("meter_format")
        return lines
