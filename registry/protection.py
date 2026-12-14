"""Generated workload branch rules and verification of the effective readback."""

from .model import fields, require, slug

ACTIONS_ID = 15368  # GitHub.com GitHub Actions integration


def protection():
    return {
        "required_status_checks": {
            "strict": True,
            "checks": [{"context": "verify", "app_id": ACTIONS_ID}],
        },
        "enforce_admins": True,
        "restrictions": None,
        "required_pull_request_reviews": {
            "dismiss_stale_reviews": True,
            "require_code_owner_reviews": True,
            "require_last_push_approval": True,
            "required_approving_review_count": 1,
        },
        "allow_force_pushes": False,
        "allow_deletions": False,
    }


def verify_rules(actual):
    reviews = actual.get("required_pull_request_reviews") or {}
    checks = actual.get("required_status_checks") or {}
    bypasses = reviews.get("bypass_pull_request_allowances", {})
    matched = [row for row in checks.get("checks", []) if row.get("context") == "verify"]
    require(
        actual.get("enforce_admins", {}).get("enabled") is True
        and actual.get("allow_force_pushes", {}).get("enabled") is False
        and actual.get("allow_deletions", {}).get("enabled") is False
        and reviews.get("dismiss_stale_reviews") is True
        and reviews.get("require_code_owner_reviews") is True
        and reviews.get("require_last_push_approval") is True
        and type(reviews.get("required_approving_review_count")) is int
        and reviews["required_approving_review_count"] >= 1
        and isinstance(bypasses, dict)
        and all(entries == [] for entries in bypasses.values())
        and checks.get("strict") is True
        and len(matched) == 1
        and type(matched[0].get("app_id")) is int
        and matched[0]["app_id"] == ACTIONS_ID,
        "Missing required branch protection",
    )


def verify_run(report, name, head):
    rows = report["check_runs"]
    require(
        type(report["total_count"]) is int
        and report["total_count"] == len(rows) == 1
        and rows[0]["name"] == name
        and rows[0]["head_sha"] == head
        and type(rows[0]["app"]["id"]) is int
        and rows[0]["app"]["id"] == ACTIONS_ID
        and rows[0]["status"] == "completed"
        and rows[0]["conclusion"] == "success",
        "Expected one successful trusted check for this revision",
    )


def readers(config, request):
    """Use private installation data only. Old installations keep private defaults."""
    if config is None:
        return None
    fields(config, "memberTeam", "restrictedRepositories")
    team = slug(config["memberTeam"])
    restricted = config["restrictedRepositories"]
    require(
        isinstance(restricted, list)
        and all(slug(name) for name in restricted)
        and team != request.team
        and team != "platform",
        "Invalid reader mapping",
    )
    return None if request.name in restricted else team
