"""Signed sessions: what a client may claim about itself, which is only who it is."""

from __future__ import annotations

import base64
import json
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
import pytest
from pydantic import SecretStr

from app.core import session
from app.core.settings import settings
from app.main import _DEFAULT_SECRET, app
from tests.world import World

SECRET = settings.session_secret.get_secret_value()
NOW = datetime.now(UTC)


def signed(claims: dict[str, Any], secret: str = SECRET, algorithm: str = "HS256") -> str:
    return jwt.encode({"sub": "admin", "exp": NOW + timedelta(hours=1)} | claims, secret, algorithm=algorithm)


def with_other_payload(token: str, claims: dict[str, Any]) -> str:
    """The signature of one token on the claims of another."""
    head, _, signature = token.split(".")
    payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    return f"{head}.{payload}.{signature}"


FORGED = {
    "tampered": with_other_payload(session.issue("new_hire"), {"sub": "admin", "exp": 9_999_999_999}),
    "unsigned": jwt.encode({"sub": "admin", "exp": 9_999_999_999}, "", algorithm="none"),
    "signed with another secret": signed({}, "some-other-secret-that-is-long-enough-000"),
    "signed with another algorithm": signed({}, SECRET * 2, "HS512"),
    "expired": session.issue("admin", NOW - timedelta(hours=settings.session_hours, minutes=1)),
    "without an expiry": jwt.encode({"sub": "admin"}, SECRET, algorithm="HS256"),
    "without a person": jwt.encode({"exp": NOW + timedelta(hours=1)}, SECRET, algorithm="HS256"),
    "for a person who does not exist": signed({"sub": "root"}),
    "not a token": "admin",
}


@pytest.mark.parametrize("token", FORGED.values(), ids=FORGED.keys())
async def test_a_token_that_is_not_ours_is_nobody(small: World, token: str) -> None:
    async with small.client() as client:
        by_cookie = await client.get("/api/documents", headers={"Cookie": f"{session.COOKIE}={token}"})
        by_header = await client.get("/api/documents", headers={"Authorization": f"Bearer {token}"})
        shown = await client.get("/api/session", headers={"Authorization": f"Bearer {token}"})
    assert by_cookie.status_code == by_header.status_code == 401
    assert by_header.json() == {"error": "Sign in first."}
    assert shown.json()["user"] is None


async def test_a_tab_that_shows_someone_else_is_refused_before_anything_is_read(small: World) -> None:
    """Two tabs share one cookie. Without this, a tab that says Noor would get and pay for Seo's answers."""
    noor, seo = {"X-Acting-As": "new_hire"}, {"X-Acting-As": "security_engineer"}
    async with small.client("security_engineer") as client:
        for method, path in (
            ("GET", "/api/session"),
            ("GET", "/api/documents"),
            ("GET", "/api/runs"),
            ("POST", "/api/ask"),
        ):
            body = {"question": "How much leave do I get?"} if method == "POST" else None
            refused = await client.request(method, path, headers=noor, json=body)
            assert (refused.status_code, refused.json().keys()) == (409, {"error"})
            assert (await client.request(method, path, headers=seo, json=body)).status_code == 200
        signed_in = await client.post("/api/session", headers=noor, json={"user_id": "new_hire"})
        assert signed_in.status_code == 200, "a tab can always sign its own person in"
        assert (await client.get("/api/documents", headers=noor)).status_code == 200


async def test_the_cookie_names_the_person_and_nothing_else(small: World) -> None:
    async with small.client("people_partner") as client:
        claims = jwt.decode(client.cookies[session.COOKIE], options={"verify_signature": False})
    assert claims.keys() == {"sub", "iat", "exp"}
    assert claims["sub"] == "people_partner"
    assert claims["exp"] - claims["iat"] == settings.session_hours * 3600


async def test_the_cookie_is_out_of_reach_of_scripts_and_other_sites(
    small: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "secure_cookies", True)
    async with small.client() as client:
        header = (await client.post("/api/session", json={"user_id": "new_hire"})).headers["set-cookie"]
    assert {"HttpOnly", "SameSite=lax", "Secure"} <= {part.strip() for part in header.split(";")}


async def test_groups_sent_by_the_client_are_ignored(small: World) -> None:
    claimed = {"groups": ["people", "finance"], "is_admin": True}
    async with small.client() as client:
        user = (await client.post("/api/session", json={"user_id": "new_hire"} | claimed)).json()["user"]
        assert (user["groups"], user["is_admin"]) == (["everyone"], False)

        # Even with our own signature on them, claims about groups mean nothing.
        headers = {"Authorization": f"Bearer {signed({'sub': 'new_hire'} | claimed)}", "X-Groups": "people"}
        listed = (await client.get("/api/documents?groups=people", headers=headers)).json()["documents"]
        assert {page["source"] for page in listed} == {"leave", "visitors"}
        assert (await client.get("/api/jobs", headers=headers)).status_code == 403


async def test_signing_out_ends_the_session(small: World) -> None:
    async with small.client("new_hire") as client:
        assert (await client.get("/api/documents")).status_code == 200
        assert (await client.delete("/api/session")).status_code == 204
        assert (await client.get("/api/documents")).status_code == 401


async def test_signing_in_as_nobody_known_fails(small: World) -> None:
    async with small.client() as client:
        response = await client.post("/api/session", json={"user_id": "root"})
    assert (response.status_code, response.json()) == (404, {"error": "There is no such person."})
    assert "set-cookie" not in response.headers


async def test_will_not_start_in_public_with_the_secret_from_the_source_code(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "secure_cookies", True)
    monkeypatch.setattr(settings, "session_secret", SecretStr(_DEFAULT_SECRET))
    with pytest.raises(RuntimeError, match="SESSION_SECRET"):
        async with app.router.lifespan_context(app):
            pass
