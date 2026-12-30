"""Each container gets its own database password and nobody else's, also when `.env` holds all of them."""

from __future__ import annotations

from typing import Any

import pytest
import yaml

from app.core.settings import ROOT

PASSWORDS = {"POSTGRES_PASSWORD", "APP_ROLE_PASSWORD", "WORKER_ROLE_PASSWORD"}


def services(path: str) -> dict[str, Any]:
    found: dict[str, Any] = yaml.safe_load((ROOT / path).read_text())["services"]
    return found


@pytest.mark.parametrize(("service", "its_own"), [("api", "APP_ROLE_PASSWORD"), ("worker", "WORKER_ROLE_PASSWORD")])
def test_a_service_can_only_see_its_own_password(service: str, its_own: str) -> None:
    base = services("docker-compose.yml")[service]["environment"]
    public = services("deploy/docker-compose.public.yml")[service]["environment"]
    given = base | public  # Compose merges them this way, and both win over `.env`.
    assert {name for name in PASSWORDS if given.get(name) != ""} == {its_own}
    assert "@" not in given["OWNER_DATABASE_URL"], "the owner's address must not carry a password here"


def test_a_public_server_refuses_to_start_with_the_passwords_from_this_repository() -> None:
    setup = services("deploy/docker-compose.public.yml")["setup"]["environment"]
    owner = services("deploy/docker-compose.public.yml")["postgres"]["environment"]
    for name in PASSWORDS:
        assert (setup | owner)[name].startswith(f"${{{name}:?")
