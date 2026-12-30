"""The demo's people. Access tiers are this project's own labels on public handbook pages."""

from __future__ import annotations

from dataclasses import dataclass

EVERYONE = "everyone"
GROUPS = (EVERYONE, "people", "finance", "engineering", "security", "support")
ADMIN_ONLY = "admin"  # held by the admin alone, and not one a page can be added to


@dataclass(frozen=True)
class User:
    id: str
    name: str
    title: str
    groups: tuple[str, ...]
    is_admin: bool = False


DEMO_USERS: tuple[User, ...] = (
    User("new_hire", "Noor", "New hire, week one", ("everyone",)),
    User("support_engineer", "Sam", "Support engineer", ("everyone", "support")),
    User("infra_engineer", "Ines", "Infrastructure engineer", ("everyone", "engineering")),
    User("security_engineer", "Seo", "Security engineer", ("everyone", "engineering", "security")),
    User("people_partner", "Paz", "People partner", ("everyone", "people")),
    User("finance_analyst", "Fen", "Finance analyst", ("everyone", "finance")),
    User("admin", "Ada", "Knowledge admin", GROUPS, is_admin=True),
)
