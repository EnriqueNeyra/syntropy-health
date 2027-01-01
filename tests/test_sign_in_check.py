"""scripts/check_sign_in.py against made-up health systems (no network)."""

import asyncio
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Callable

import httpx
import pytest

from scripts.check_sign_in import RECORDED, check_server

BASE = "https://fhir.example.org/api/FHIR/R4"
AUTHORIZE = "https://fhir.example.org/oauth2/authorize"
RELAY = "https://health.syntropylabs.io/callback"
LOGIN = '<html><head><title>MyChart - Login Page</title></head><body><input type="password" name="pw"></body></html>'


def run(pages: Callable[[httpx.Request], httpx.Response]):
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/.well-known/smart-configuration"):
            return httpx.Response(200, json={"authorization_endpoint": AUTHORIZE, "token_endpoint": AUTHORIZE + "/token"})
        return pages(request)
    return asyncio.run(check_server(BASE, "client", RELAY, httpx.MockTransport(handle)))


def portal(start_status: int = 302, start_body: str = ""):
    def pages(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/oauth2/authorize":
            return httpx.Response(302, headers={"Location": "https://mychart.example.org/MyChart/Authentication/OAuth/Start?x=1"})
        if path == "/MyChart/Authentication/OAuth/Start":
            if start_status != 302:
                return httpx.Response(start_status, text=start_body)
            return httpx.Response(302, headers={"Location": "/MyChart/Authentication/Login"})
        if path.lower() == "/mychart/authentication/oauth/start":
            return httpx.Response(302, headers={"Location": "/MyChart/Authentication/Login"})
        if path == "/MyChart/Authentication/Login":
            return httpx.Response(200, text=LOGIN)
        return httpx.Response(404)
    return pages


def test_a_health_system_that_reaches_its_sign_in_passes():
    result = run(portal())
    assert result.status == "ok", result
    assert result.hops == ["302 fhir.example.org/oauth2/authorize", "302 mychart.example.org/MyChart/Authentication/OAuth/Start",
                           "200 mychart.example.org/MyChart/Authentication/Login"]


def test_a_failing_page_on_the_way_is_caught_like_kaisers():
    result = run(portal(500, "<title>Page Not Found</title>"))
    assert result.status == "portal_error"
    assert result.detail == ("HTTP 500 at mychart.example.org/MyChart/Authentication/OAuth/Start (Page Not Found); "
                             "the lowercase path answers 302")


def test_an_error_page_that_answers_200_is_not_a_pass():
    assert run(portal(200, "<title>Error</title><p>Something went wrong.</p>")).status == "error_page"


def test_a_health_system_that_doesnt_know_our_client_id_yet():
    def pages(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<title>OAuth2 Error</title><p>Invalid client.</p>")
    assert run(pages).status == "client_unknown"


def test_an_oauth_error_sent_to_our_redirect_address():
    def pages(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": f"{RELAY}?error=unauthorized_client&state=sign-in-check"})
    result = run(pages)
    assert result.status == "rejected" and "unauthorized_client" in result.detail


def test_script_redirects_are_followed_as_a_browser_would():
    def pages(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth2/authorize":
            return httpx.Response(302, headers={"Location": "https://mychart.example.org/bye.asp"})
        if request.url.path == "/bye.asp":
            return httpx.Response(200, text="<script>top.location='./inside.asp?mode=oauthlogin';</script>")
        return httpx.Response(200, text=LOGIN)
    result = run(pages)
    assert result.status == "ok"
    assert result.hops[-1] == "200 mychart.example.org/inside.asp"


def test_fallbacks_for_browsers_without_scripts_are_not_followed():
    def pages(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth2/authorize":
            return httpx.Response(302, headers={"Location": "https://mychart.example.org/OpenId"})
        if request.url.path == "/OpenId":
            return httpx.Response(200, text='<noscript><meta http-equiv="refresh" content="0;url=/nojs.asp" /></noscript>'
                                            '<script src="/openid.js"></script>')
        return httpx.Response(302, headers={"Location": "https://mychart.example.org/OpenId"})
    result = run(pages)
    assert result.status == "unclear" and result.hops[-1] == "200 mychart.example.org/OpenId"


def test_a_sign_in_site_that_turns_scripts_away_is_blocked_not_broken():
    def pages(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth2/authorize":
            return httpx.Response(302, headers={"Location": "https://mychart.example.org/MyChart/Authentication/OAuth/Start"})
        return httpx.Response(403, text="<title>Access Denied</title>")
    result = run(pages)
    assert (result.status, result.detail) == ("blocked", "HTTP 403 at mychart.example.org/MyChart/Authentication/OAuth/Start (Access Denied)")


def test_an_unreachable_server_is_reported_after_retrying(monkeypatch):
    from scripts import check_sign_in
    monkeypatch.setattr(check_sign_in, "RETRY_DELAYS", (0, 0))
    attempts = []

    def handle(request: httpx.Request) -> httpx.Response:
        attempts.append(request.url.path)
        raise httpx.ConnectError("offline", request=request)
    result = asyncio.run(check_server(BASE, "client", RELAY, httpx.MockTransport(handle)))
    assert result.status == "unreachable" and "ConnectError" in result.detail
    assert len(attempts) == 3


def test_an_error_page_titled_mychart_is_not_a_sign_in():
    def pages(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth2/authorize":
            return httpx.Response(302, headers={"Location": "https://mychart.example.org/app/error"})
        return httpx.Response(200, text="<title>MyChart - Application Error Page</title><p>Please log in again.</p>")
    assert run(pages).status == "error_page"


def test_pages_chrome_ends_on_are_classified():
    from scripts.check_sign_in import classify_page

    def page(**overrides):
        args = {"status": 200, "url": "https://mychart.example.org/MyChart/Authentication/Login", "title": "MyChart - Login",
                "has_password": True, "text": "", "redirect_host": "health.syntropylabs.io", **overrides}
        return classify_page(**args)[0]

    assert page() == "ok"
    assert page(title="Log in to Mayo Clinic", url="https://account.mayoclinic.org/login") == "ok"
    assert page(status=403, title="Access Denied", has_password=False) == "blocked"
    assert page(status=404, title="", has_password=False) == "portal_error"
    assert page(title="MyChart - Application Error Page", has_password=False) == "error_page"
    assert page(url="https://health.syntropylabs.io/callback?error=access_denied") == "rejected"
    assert page(title="", has_password=False, text="<div id=app></div>") == "unclear"
    assert page(title="Loading https://idp.example.org/saml2/sso/redirect", has_password=False,
                text="<script>if (error) showError()</script>") == "unclear"


def test_the_status_file_records_failures_since_first_seen_and_working_listings():
    from scripts.check_sign_in import Result, sign_in_status

    entries = [{"id": "upmc", "name": "UPMC", "fhir_base_url": "https://broken.example.org/FHIR/"},
               {"id": "upmc-portal", "name": "UPMC Patient Portal", "fhir_base_url": "https://works.example.org/FHIR"},
               {"id": "upmc-central", "name": "UPMC Central PA", "fhir_base_url": "https://pending.example.org/FHIR"},
               {"id": "mayo", "name": "Mayo Clinic", "fhir_base_url": "https://mayo.example.org/FHIR"}]
    results = [Result("portal_error", "404", "https://broken.example.org/FHIR"),
               Result("ok", "", "https://works.example.org/FHIR"),
               Result("client_unknown", "", "https://pending.example.org/FHIR"),
               Result("blocked", "403", "https://mayo.example.org/FHIR")]
    previous = {"servers": {"https://broken.example.org/fhir": {"status": "portal_error", "since": "2026-09-28"},
                            "https://pending.example.org/fhir": {"status": "unreachable", "since": "2026-09-28"}}}
    assert sign_in_status(results, entries, previous, "2026-10-05") == {"checked": "2026-10-05", "servers": {
        "https://broken.example.org/fhir": {"status": "portal_error", "since": "2026-09-28", "instead": ["upmc-portal"]},
        "https://pending.example.org/fhir": {"status": "client_unknown", "since": "2026-10-05"},
    }, "watching": {}}


def test_a_server_that_does_not_answer_is_recorded_the_second_week():
    """One bad night at a hospital, or for the runner, shouldn't warn everyone for a week."""
    from scripts.check_sign_in import Result, sign_in_status

    entries = [{"id": "a", "name": "A", "fhir_base_url": "https://a.example.org/r4"}]
    down = [Result("unreachable", "timeout", "https://a.example.org/r4")]
    first = sign_in_status(down, entries, {"servers": {}}, "2026-10-05")
    assert first["servers"] == {} and first["watching"] == {"https://a.example.org/r4": {"status": "unreachable", "since": "2026-10-05"}}
    second = sign_in_status(down, entries, first, "2026-10-12")
    assert second["servers"] == {"https://a.example.org/r4": {"status": "unreachable", "since": "2026-10-05"}} and second["watching"] == {}
    third = sign_in_status(down, entries, second, "2026-10-19")
    assert third["servers"] == second["servers"]
    back = [Result("ok", "", "https://a.example.org/r4")]
    assert sign_in_status(back, entries, first, "2026-10-12") == {"checked": "2026-10-12", "servers": {}, "watching": {}}


def test_a_refusal_at_smart_discovery_is_blocked_not_unreachable(monkeypatch):
    """A hospital firewall turning away cloud addresses says nothing about what happens from someone's home."""
    monkeypatch.setattr("scripts.check_sign_in.RETRY_DELAYS", (0, 0))
    for status in (401, 403, 429):
        def handle(request, status=status):
            return httpx.Response(status)
        result = asyncio.run(check_server(BASE, "client", RELAY, httpx.MockTransport(handle)))
        assert result.status == "blocked" and str(status) in result.detail and result.status not in RECORDED


def test_other_errors_at_smart_discovery_are_a_broken_server(monkeypatch):
    monkeypatch.setattr("scripts.check_sign_in.RETRY_DELAYS", ())
    for status in (404, 500):
        def handle(request, status=status):
            return httpx.Response(status)
        result = asyncio.run(check_server(BASE, "client", RELAY, httpx.MockTransport(handle)))
        assert result.status == "portal_error" and str(status) in result.detail


def test_write_status_only_fails_when_the_check_itself_breaks(monkeypatch, tmp_path):
    import scripts.check_sign_in as check
    status_file = tmp_path / "status.json"
    monkeypatch.setattr(check, "STATUS_FILE", status_file)
    monkeypatch.setattr(check, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(check, "health_system_servers", lambda *a: {"https://a.example.org": ("epic", ["A"])})
    async def fails(servers, redirect):
        return [check.Result("portal_error", "500", "https://a.example.org", ["A"], platform="epic")]
    monkeypatch.setattr(check, "check_all", fails)
    monkeypatch.setattr(check, "_entries", lambda *a: [{"id": "a", "name": "A", "fhir_base_url": "https://a.example.org"}])
    assert check.main(["--write-status", "--no-browser"]) == 0
    saved = json.loads(status_file.read_text())
    assert saved["checked"] and saved["servers"].get("https://a.example.org") is not None
    assert check.main(["--no-browser"]) == 1       # asked by hand, a failure is still reported


def test_oracle_health_s_script_page_moves_on_to_its_session_service():
    props = ('{&#34;sessionServiceUri&#34;:&#34;https://fhir.example.org/session-api/realm/t-ch?to=x&amp;forceAuthn=true&#34;,'
             '&#34;clientId&#34;:&#34;client&#34;}')

    def pages(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth2/authorize":
            return httpx.Response(200, text=f'<title>Loading...</title><script id="bootstrap-app" '
                                            f'data-page-id="IdentityProviderRedirectPage" data-page-properties="{props}">'
                                            '</script><div id="reactRoot">Loading...</div>')
        if request.url.path == "/session-api/realm/t-ch":
            assert request.url.params["forceAuthn"] == "true"
            return httpx.Response(303, headers={"Location": "https://idp.example.org/saml2/sso/login"})
        return httpx.Response(200, text="<title>Example Hospital - Sign In</title><input type=password>")
    result = run(pages)
    assert result.status == "ok" and result.hops[-1] == "200 idp.example.org/saml2/sso/login"


def test_oracle_health_s_redirect_for_a_client_it_does_not_know():
    def pages(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth2/authorize":
            return httpx.Response(303, headers={"Location": "/errors/urn%3Acerner%3Aerror%3Aauthorization-server%3Aoauth2"
                                                            "%3Agrant%3Aunknown-client/instances/1"})
        return httpx.Response(200, text="<title>Authorization Server</title>")
    assert run(pages).status == "client_unknown"


def test_an_eclinicalworks_practice_without_patient_access_is_an_error_page():
    def pages(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth2/authorize":
            return httpx.Response(302, headers={"Location": "https://connect4.example.org/apps/jsp/fhir/error.jsp"})
        return httpx.Response(200, text="<title>healow - Invalid Request</title><p>The page you are looking for cannot be "
                                        "displayed because of an invalid request.</p>")
    assert run(pages).status == "error_page"


def test_error_words_in_a_page_s_script_dont_make_it_an_error_page():
    """Oracle Health's sign-in page carries its whole script, "An error occurred while setting a property" included,
    and draws the form with it; Chrome showed every one of 423 such pages was a sign-in."""
    page = ('<html><head><title>Example General Hospital</title></head><body><div id="root"></div>'
            '<div data=\'{"authenticationRequestId":"1","allowCustomUsername":true}\'></div>'
            '<script>try{x()}catch(t){log("An error occurred while setting a property of a Configurable",t)}</script>'
            '<script src="/packs/login_framed.js"></script></body></html>')

    def pages(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth2/authorize":
            return httpx.Response(302, headers={"Location": "https://example.consumeridp.us-1.example.com/saml2/sso/login"})
        return httpx.Response(200, text=page)
    result = run(pages)
    assert result.status == "ok", result
    shown = page.replace("<script>try", "<p>An error occurred.</p><script>try")
    assert run(lambda r: httpx.Response(200, text=shown) if r.url.path != "/oauth2/authorize" else pages(r)).status == "error_page"


def test_chrome_isn_t_asked_again_about_a_practice_without_patient_access():
    from scripts.check_sign_in import Result, browser_pass
    settled = Result("error_page", "connect4.healow.com/apps/jsp/fhir/error.jsp: healow - Invalid Request", BASE,
                     hops=["302 oauthserver.eclinicalworks.com/oauth/oauth2/authorize",
                           "307 connect4.healow.com/apps/api/v1/fhir/oauth/authenticate",
                           "200 connect4.healow.com/apps/jsp/fhir/error.jsp"], start_url=AUTHORIZE)
    assert asyncio.run(browser_pass([settled], RELAY)) is None and settled.browser == ""     # nothing to open

    from scripts.check_sign_in import _settled
    elsewhere = Result("error_page", "mychart.example.org/error: Error", BASE, hops=["200 mychart.example.org/error"])
    assert not _settled(elsewhere)


def test_a_vendor_rate_limiting_the_check_is_waited_for_then_blocked(monkeypatch):
    monkeypatch.setattr("scripts.check_sign_in.RETRY_DELAYS", (0, 0))
    asked = []

    def pages(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth2/authorize":
            return httpx.Response(302, headers={"Location": "https://mychart.example.org/MyChart/Authentication/Login"})
        asked.append(1)
        return httpx.Response(429, headers={"Retry-After": "0"}, text="<title>Too Many Requests</title>")
    result = run(pages)
    assert (result.status, len(asked)) == ("blocked", 3)       # not a broken portal: nothing is recorded

    asked.clear()
    def once(request: httpx.Request) -> httpx.Response:
        if request.url.path != "/oauth2/authorize" and not asked:
            asked.append(1)
            return httpx.Response(429, headers={"Retry-After": "0"})
        return portal()(request)
    assert run(once).status == "ok"


def test_a_shared_host_gets_more_turns_and_doesn_t_hold_up_the_others(monkeypatch):
    import scripts.check_sign_in as check
    for name, value in (("CONCURRENCY", 3), ("PER_HOST", 1), ("SHARED_HOST", 2), ("SHARED_AT", 5)):
        monkeypatch.setattr(check, name, value)
    busy = {f"https://vendor.example.org/r4/{i}": ("epic", [f"Practice {i}"]) for i in range(10)}
    servers = {**busy, "https://hospital.example.org/r4": ("epic", ["Hospital"])}      # listed last
    at_once: dict[str, int] = {}
    most: dict[str, int] = {}
    finished: list[str] = []

    async def handle(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if request.url.path.endswith("/.well-known/smart-configuration"):
            at_once[host] = at_once.get(host, 0) + 1
            most[host] = max(most.get(host, 0), at_once[host])
            await asyncio.sleep(0.02)
            at_once[host] -= 1
            return httpx.Response(200, json={"authorization_endpoint": f"https://{host}/oauth2/authorize"})
        finished.append(host)
        return httpx.Response(200, text=LOGIN)

    results = asyncio.run(check.check_all(servers, RELAY, httpx.MockTransport(handle)))
    assert [r.status for r in results] == ["ok"] * 11
    assert most == {"vendor.example.org": 2, "hospital.example.org": 1}
    assert finished.index("hospital.example.org") < 3      # it didn't wait behind the vendor's queue


def test_the_shared_pool_outlives_each_server_s_client():
    from scripts.check_sign_in import _SharedPool
    closed = []

    class Pool(httpx.MockTransport):
        async def aclose(self):
            closed.append(1)
    pool = Pool(lambda request: httpx.Response(200, text=LOGIN))

    async def two_clients():
        for _ in range(2):
            async with httpx.AsyncClient(transport=_SharedPool(pool)) as client:
                assert (await client.get("https://a.example.org/")).status_code == 200
    asyncio.run(two_clients())
    assert closed == []


def test_write_status_keeps_the_last_warnings_when_a_vendor_turned_the_check_away(monkeypatch, tmp_path):
    import scripts.check_sign_in as check
    status_file = tmp_path / "status.json"
    status_file.write_text('{"checked": "2026-11-02", "servers": {}, "watching": {}}')
    monkeypatch.setattr(check, "STATUS_FILE", status_file)
    monkeypatch.setattr(check, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(check, "health_system_servers", lambda *a: {})

    async def throttled(servers, redirect):
        return ([check.Result("blocked", "HTTP 429", f"https://p{i}.example.org", [f"P{i}"], platform="healow") for i in range(30)]
                + [check.Result("ok", "", f"https://q{i}.example.org", [f"Q{i}"], platform="healow") for i in range(970)]
                + [check.Result("blocked", "HTTP 403", "https://mayo.example.org", ["Mayo"], platform="epic")])
    monkeypatch.setattr(check, "check_all", throttled)
    monkeypatch.setattr(check, "_entries", lambda *a: [])
    assert check.main(["--write-status", "--no-browser"]) == 1
    assert json.loads(status_file.read_text())["checked"] == "2026-11-02"
    assert check.too_many_blocked(asyncio.run(throttled({}, RELAY))) == ["healow: 30 of 1000 blocked, 970 ok"]      # not Mayo's one


# ---------------------------------------------------------------------------
# The check asks for what the app asks for
# ---------------------------------------------------------------------------

def _registered():
    from app.core import settings
    return sorted(p for p, cfg in settings.EHR_PLATFORMS.items() if (cfg.get("default_client_ids") or {}).get("production"))


def test_every_vendor_the_app_signs_in_to_is_checked():
    from scripts.check_sign_in import DIRECTORIES, health_system_servers
    assert sorted(DIRECTORIES) == _registered()
    for platform in DIRECTORIES:
        servers = health_system_servers([platform])
        assert servers and {p for p, _ in servers.values()} == {platform}


@pytest.mark.parametrize("platform", _registered())
def test_the_check_sends_the_request_the_app_sends(platform, monkeypatch):
    """healow turned every sign-in away over a permission that the check, which asked for four of its own, never sent."""
    from app.connectors import smart
    from app.services import connect
    from scripts.check_sign_in import check_all, health_system_servers

    base = next(iter(health_system_servers([platform])))
    offered = {"authorization_endpoint": AUTHORIZE, "token_endpoint": AUTHORIZE + "/token",
               "scopes_supported": ["openid", "patient/Patient.read", "patient/Observation.read", "patient/Condition.read"]}
    sent = []

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/.well-known/smart-configuration"):
            return httpx.Response(200, json=offered)
        sent.append(dict(request.url.params))
        return httpx.Response(200, text=LOGIN)
    asyncio.run(check_all({base: (platform, ["A"])}, RELAY, httpx.MockTransport(handle)))

    async def discover(*_a, **_k):
        return offered
    monkeypatch.setattr(smart, "discover", discover)
    monkeypatch.setattr(connect.connections, "save_pending", lambda *a, **k: None)
    monkeypatch.setattr(connect, "plan_ehr_connection", lambda *a, **k: {
        "platform": platform, "mode": "production", "institution_id": "x", "fhir_base_url": base, "client_id": sent[0]["client_id"],
        "redirect_uri": RELAY, "display_name": "A", "scopes": connect.directory.PLATFORMS[platform]["scopes"], "simulated": False,
        "dynamic_registration": False, "hint": None})
    app = dict(httpx.URL(asyncio.run(connect.start_ehr("p", "http://localhost:8000", institution_id="x"))["auth_url"]).params)
    ours = ("state", "code_challenge")       # new for each sign-in
    assert {k: v for k, v in app.items() if k not in ours} == {k: v for k, v in sent[0].items() if k not in ours}


def test_healow_is_not_asked_to_stay_connected():
    """Its authorize page answered invalid_scope to offline_access, and to nothing else the app asks for (29 December 2026)."""
    from app import directory
    healow = directory.PLATFORMS["healow"]
    assert healow["one_time"] and set(directory.USCDI_SCOPES.split()) - set(healow["scopes"].split()) == {"offline_access"}


def test_a_vendor_that_turns_the_app_away_fails_the_check_and_blames_no_health_system(monkeypatch, tmp_path, capsys):
    import scripts.check_sign_in as check
    status_file = tmp_path / "status.json"
    status_file.write_text('{"checked": "2026-12-21", "servers": {}, "watching": {}}')
    monkeypatch.setattr(check, "STATUS_FILE", status_file)
    monkeypatch.setattr(check, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(check, "health_system_servers", lambda *a: {})
    monkeypatch.setattr(check, "_entries", lambda *a: [])
    said = "sent back to our redirect address: https://health.syntropylabs.io/callback?error=invalid_scope"

    def answers(refused: int):
        async def found(servers, redirect):
            return ([check.Result("rejected", said, f"https://p{i}.example.org", [f"P{i}"], platform="healow", start_url=AUTHORIZE) for i in range(refused)]
                    + [check.Result("error_page", "", f"https://q{i}.example.org", [f"Q{i}"], platform="healow") for i in range(4)]
                    + [check.Result("client_unknown", "", "https://e0.example.org", ["E0"], platform="epic")]
                    + [check.Result("ok", "", f"https://e{i}.example.org", [f"E{i}"], platform="epic") for i in range(1, 4)])
        return found
    monkeypatch.setattr(check, "check_all", answers(6))
    # Chrome too, as every week: it would find nothing wrong with our own page, and open eighteen thousand of them.
    monkeypatch.setattr(check, "_open_in_browser", lambda *a: pytest.fail("a refusal was opened in Chrome"))
    assert check.main(["--write-status"]) == 1
    assert json.loads(status_file.read_text())["checked"] == "2026-12-21"
    err = capsys.readouterr().err
    assert "healow: 6 of 10" in err and "error=invalid_scope" in err and "epic" not in err
    monkeypatch.setattr(check, "check_all", answers(2))      # two practices of six are about those two
    assert check.main(["--write-status", "--no-browser"]) == 0
    assert len(json.loads(status_file.read_text())["servers"]) == 7


def test_a_sample_says_whether_each_vendor_lets_the_app_in(monkeypatch, capsys):
    import scripts.check_sign_in as check
    everywhere = {f"https://{p}{i}.example.org": (p, [f"{p}{i}"]) for p, n in (("healow", 40), ("epic", 40), ("athena", 1)) for i in range(n)}
    monkeypatch.setattr(check, "health_system_servers", lambda *a: everywhere)
    said: dict = {}

    async def found(servers, redirect):
        assert Counter(p for p, _ in servers.values()) == {"healow": 12, "epic": 12, "athena": 1}
        return [check.Result(said.get(p, "ok"), "said", base, names, platform=p)
                for base, (p, names) in servers.items()]
    monkeypatch.setattr(check, "check_all", found)
    refused: dict = {}

    async def asked(servers):
        return refused
    monkeypatch.setattr(check, "ask_for_records", asked)
    run = ["--sample", "12", "--no-browser"]
    assert check.main(run) == 0
    refused["healow"] = ["Device"]
    assert check.main(run) == 3 and "healow refuses searches" in capsys.readouterr().err, "someone should look, and a release can go out"
    refused["healow"] = [q for q in check.smart.QUERY_NAMES if q not in ("Patient", *check.smart.OPTIONAL_QUERIES)]
    assert check.main(run) == 1, "people would sign in and get nothing"
    refused.clear()
    said["healow"] = "rejected"
    assert check.main(run) == 1 and "healow: 12 of 12" in capsys.readouterr().err
    said["healow"], said["athena"] = "ok", "unreachable"      # down, which nobody here can put right
    assert check.main(run) == 3 and "athena: 1 unreachable" in capsys.readouterr().err
    said["healow"] = "rejected"
    assert check.main(run) == 1


def test_a_vendor_that_refuses_what_a_sync_asks_is_noticed(monkeypatch):
    """healow answered 400 to all of them, before it looked at who was asking, and this check only ever went as far as the sign-in."""
    from scripts import check_sign_in as check
    asked = []

    def server(refuses):
        def handle(request: httpx.Request) -> httpx.Response:
            assert "authorization" not in request.headers
            asked.append(request.url)
            no = [p for p in request.url.params if p in refuses] or request.url.path.rsplit("/", 1)[1] in refuses
            return httpx.Response(400, text=f"Unsupported query parameter(s): {no if isinstance(no, list) else 'patient'}") if no else httpx.Response(401)
        return httpx.MockTransport(handle)
    assert asyncio.run(check.searches_refused(BASE, server(()))) == []
    assert asyncio.run(check.searches_refused(BASE, server(("_count", "_sort")))) == [], "the app asks again without them"
    assert asyncio.run(check.searches_refused(BASE, server(("Device",)))) == ["Device"]
    assert len(asyncio.run(check.searches_refused(BASE, server(("patient", "beneficiary"))))) > 10
    down = httpx.MockTransport(lambda _: httpx.Response(500))
    monkeypatch.setattr(check.smart, "RETRY_ATTEMPTS", 1)
    assert asyncio.run(check.searches_refused(BASE, down)) is None, "nobody answered, so nothing is known"
    plain = httpx.MockTransport(lambda _: httpx.Response(400, text="Bad Request"))
    assert asyncio.run(check.searches_refused(BASE, plain)) == ["every one, without saying why"], "someone should look, and a release can go out"
    only_labs = httpx.MockTransport(lambda r: httpx.Response(400 if "Observation" in r.url.path else 401, text="Bad Request"))
    assert asyncio.run(check.searches_refused(BASE, only_labs)) == [], "that may be trouble of its own, and says nothing about what was asked"
    # One practice's trouble isn't the vendor's rule.
    one = {"https://a.example.org/r4": ("healow", ["A"]), "https://b.example.org/r4": ("healow", ["B"])}
    def only_a(request: httpx.Request) -> httpx.Response:      # noqa: E306
        return httpx.Response(400, text="Unsupported query parameter(s): patient") if request.url.host == "a.example.org" and "Device" in request.url.path else httpx.Response(elsewhere)
    for elsewhere in (401, 500):
        assert asyncio.run(check.ask_for_records(one, httpx.MockTransport(only_a))) == {}
    elsewhere, alone = 401, {"https://a.example.org/r4": ("healow", ["A"])}
    assert asyncio.run(check.ask_for_records(alone, httpx.MockTransport(only_a))) == {"healow": ["Device"]}


def test_a_server_in_trouble_isnt_a_vendor_that_turns_the_app_away():
    from scripts.check_sign_in import _sent_back, check_all, turned_away
    assert _sent_back(f"{RELAY}?error=temporarily_unavailable&state=x")[0] == "portal_error" == _sent_back(f"{RELAY}?error=server_error")[0]
    assert _sent_back(f"{RELAY}?error=invalid_scope")[0] == "rejected" == _sent_back(RELAY)[0]
    # One place says it, for the first pass and for Chrome, which opens every failed one again.
    assert (Path(__file__).parent.parent / "scripts/check_sign_in.py").read_text().count("sent back to our redirect address") == 1

    def vendor(code):
        def handle(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/.well-known/smart-configuration"):
                return httpx.Response(200, json={"authorization_endpoint": AUTHORIZE, "token_endpoint": AUTHORIZE})
            return httpx.Response(code, text="<title>No</title>")
        found = asyncio.run(check_all({"https://h.example.org/r4": ("healow", ["H"])}, RELAY, httpx.MockTransport(handle)))
        return turned_away(found)
    assert vendor(401) and not vendor(400) and not vendor(500) and not vendor(503)


def test_a_release_isnt_held_back_by_a_vendor_that_is_only_down():
    """tag-release.yml starts a release's run by hand, so its event is the same as someone's trying the check."""
    steps = (Path(__file__).parent.parent / ".github/workflows/sign-ins.yml").read_text()
    assert "github.event_name == 'workflow_dispatch' && !startsWith(github.ref, 'refs/tags/')" in steps and '"$said" = 3' in steps
    assert "gh workflow run" in (Path(__file__).parent.parent / ".github/workflows/tag-release.yml").read_text()


def test_a_vendor_that_fails_everywhere_isnt_opened_page_by_page_or_recorded(monkeypatch):
    """healow answered nothing usable to one of GitHub's computers, and 18,272 pages went to Chrome, 3 at a time."""
    from scripts import check_sign_in as check
    opened = Counter()

    async def look(browser, user_agent, url, redirect_host):
        opened[url.split("/")[2]] += 1
        return "portal_error", "HTTP 400"
    monkeypatch.setattr(check, "_open_in_browser", look)

    class Anything:
        def __getattr__(self, name):
            async def call(*args, **kwargs):
                return "HeadlessChrome" if name == "evaluate" else self
            return self if name == "chromium" else call

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return None
    module = type(sys)("playwright.async_api")
    module.async_playwright = Anything
    monkeypatch.setitem(sys.modules, "playwright", type(sys)("playwright"))
    monkeypatch.setitem(sys.modules, "playwright.async_api", module)

    def failed(host, platform, n, status="portal_error"):
        return [check.Result(status, "HTTP 400", f"https://{host}/{i}", start_url=f"https://{host}/{i}", platform=platform) for i in range(n)]
    results = failed("healow.example.com", "healow", 5000) + failed("epic.example.org", "epic", 12) + failed("epic.example.org", "epic", 400, "ok")
    assert asyncio.run(check.browser_pass(results, RELAY)) is None
    assert opened == {"healow.example.com": check.MOST_IN_CHROME, "epic.example.org": 12}
    assert check.too_many_blocked(results) == ["healow: 0 of 5000 blocked, 0 ok"], "its practices would each be marked as broken in the app"
    part = failed("healow.example.com", "healow", 40) + failed("healow.example.com", "healow", 60, "ok")
    usual = failed("healow.example.com", "healow", 7) + failed("healow.example.com", "healow", 93, "ok")
    assert check.too_many_blocked(part) and not check.too_many_blocked(usual)
