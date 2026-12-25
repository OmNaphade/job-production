"""Public-worker source allowlist based on the recorded access review."""

from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True)
class SourcePolicy:
    source_id: str
    production_enabled: bool
    status: str
    attribution: str = ""
    minimum_interval_minutes: int = 120
    max_concurrency: int = 1
    daily_request_budget: int | None = None
    retention_days: int | None = None
    apply_link_rule: str = "Keep the source-provided application URL."


POLICIES = MappingProxyType({
    "himalayas": SourcePolicy(
        "himalayas", False, "current RSS adapter does not enforce the API applicationLink requirement",
        attribution="Jobs sourced from Himalayas", daily_request_budget=10_000, retention_days=30,
        apply_link_rule="Use the API-provided applicationLink, which routes through Himalayas.",
    ),
    "remoteok": SourcePolicy(
        "remoteok", True, "public feed; source credit and original job link required",
        attribution="Jobs sourced from Remote OK", retention_days=30,
    ),
    "arbeitnow": SourcePolicy(
        "arbeitnow", True, "public API; link back to Arbeitnow required and access is revocable",
        attribution="Jobs sourced from Arbeitnow", retention_days=30,
    ),
    "greenhouse": SourcePolicy("greenhouse", False, "third-party redistribution permission unresolved"),
    "lever": SourcePolicy("lever", False, "third-party redistribution permission unresolved"),
    "ashby": SourcePolicy("ashby", False, "third-party redistribution permission unresolved"),
    "adzuna": SourcePolicy("adzuna", False, "commercial licence required for signed-in listings"),
    "jooble": SourcePolicy("jooble", False, "multi-user commercial plan needs confirmation", daily_request_budget=100),
    "remotive": SourcePolicy("remotive", False, "public API cannot be used for signup-gated listings"),
    "weworkremotely": SourcePolicy("weworkremotely", False, "job-search use and storage need written clearance"),
    "jobspresso": SourcePolicy("jobspresso", False, "feed redistribution permission unresolved"),
    "nodesk": SourcePolicy("nodesk", False, "feed redistribution permission unresolved"),
    "linkedin": SourcePolicy("linkedin", False, "automated scraping and redistribution are prohibited"),
    "foundit": SourcePolicy("foundit", False, "endpoint is undocumented; access rights unresolved"),
    "unstop": SourcePolicy("unstop", False, "endpoint is undocumented; access rights unresolved"),
    "email_alerts": SourcePolicy(
        "email_alerts", False, "personal mailbox credentials are not a public-worker integration"
    ),
    "telegram": SourcePolicy("telegram", False, "channel redistribution and privacy permission unresolved"),
})


class SourcePolicyError(ValueError):
    """An enabled source has not passed the public-worker access review."""


def configured_source_ids(config: dict) -> set[str]:
    """Resolve enabled source IDs without requiring credentials to be present."""
    sources = config.get("sources", {})
    result = set()
    simple = ("linkedin", "email_alerts", "foundit", "unstop", "adzuna", "jooble")
    for source_id in simple:
        section = sources.get(source_id)
        if isinstance(section, dict) and section.get("enabled", True):
            result.add(source_id)

    remote = sources.get("remote_boards")
    if isinstance(remote, dict) and remote.get("enabled", True):
        names = remote.get("boards") or {
            "weworkremotely", "himalayas", "jobspresso", "nodesk", "remoteok", "remotive", "arbeitnow",
        }
        result.update(str(name).casefold() for name in names)

    company = sources.get("company_boards")
    if isinstance(company, dict) and company.get("enabled", True):
        for source_id in ("greenhouse", "lever", "ashby"):
            if company.get(source_id):
                result.add(source_id)

    telegram = sources.get("telegram_channels")
    if isinstance(telegram, dict) and telegram.get("enabled", True) and telegram.get("channels"):
        result.add("telegram")
    return result


def validate_public_sources(config: dict) -> None:
    """Fail closed when any configured source is not approved for the public worker."""
    source_ids = configured_source_ids(config)
    denied = sorted(source_id for source_id in source_ids
                    if source_id not in POLICIES or not POLICIES[source_id].production_enabled)
    if denied:
        details = "; ".join(f"{source_id}: {POLICIES[source_id].status if source_id in POLICIES else 'no policy'}"
                             for source_id in denied)
        raise SourcePolicyError(f"Public worker source review failed: {details}")
