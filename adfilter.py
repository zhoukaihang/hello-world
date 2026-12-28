"""Cadence and its browser extension share one advertising host list."""

import json
from pathlib import Path

_RULES = Path(__file__).resolve().parent / "adblock" / "rules.json"
AD_HOSTS: tuple[str, ...] = tuple(
    domain.lower().rstrip(".")
    for rule in json.loads(_RULES.read_text(encoding="utf-8"))
    if rule["action"]["type"] == "block"
    for domain in rule["condition"]["requestDomains"]
)


def is_ad_host(hostname: str) -> bool:
    """Match listed hostnames and their subdomains, never partial labels."""
    host = hostname.lower().rstrip(".")
    return any(host == domain or host.endswith("." + domain) for domain in AD_HOSTS)
