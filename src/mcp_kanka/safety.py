"""Safety switches for the Kanka MCP server.

Three independent protections, all controlled by environment variables:

``KANKA_ALLOW_DELETE``
    Deleting (entities, posts, attributes, relations) is **off by default**.
    Set it to ``1`` to allow it. Archiving an entity is not affected.

``KANKA_CAMPAIGN_ALLOWLIST``
    Comma or space separated campaign ids. When set, this server may only
    write to campaigns on the list; reading stays possible. Unset means no
    restriction.

``KANKA_CONFIRM_WRITES``
    ``off`` (default), ``deletes`` or ``all``. When active, a write tool call
    first returns a preview and a ``confirm_token`` that is bound to the exact
    arguments. The call only runs when it is repeated with the same arguments
    and that token. The token is stateless (an HMAC over the arguments with a
    secret that lives only in this process), so a restart invalidates tokens.
"""

import hashlib
import hmac
import json
import os
import secrets
from typing import Any

_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"", "0", "false", "no", "off"}

# Tools that change data in Kanka.
WRITE_TOOLS = frozenset(
    {
        "create_entities",
        "update_entities",
        "archive_entities",
        "delete_entities",
        "create_posts",
        "update_posts",
        "delete_posts",
        "manage_attributes",
        "manage_relations",
    }
)

# Tools that always delete. manage_attributes and manage_relations delete only
# for items flagged with ``delete: true``; see ``is_destructive``.
DELETE_TOOLS = frozenset({"delete_entities", "delete_posts"})

# Per-process secret for confirmation tokens.
_SECRET = secrets.token_bytes(32)


class SafetyError(PermissionError):
    """Raised when a protection blocks an operation."""


def _env(name: str) -> str:
    return os.getenv(name, "").strip().lower()


def delete_allowed() -> bool:
    """Whether deleting is enabled (``KANKA_ALLOW_DELETE``)."""
    return _env("KANKA_ALLOW_DELETE") in _TRUE


def require_delete_allowed() -> None:
    """Raise SafetyError unless deleting is enabled."""
    if not delete_allowed():
        raise SafetyError(
            "Deleting is disabled on this server. Set KANKA_ALLOW_DELETE=1 "
            "to enable it, or use archive_entities (reversible) instead."
        )


def campaign_allowlist() -> set[str] | None:
    """Return the allowed campaign ids, or None when there is no restriction."""
    raw = os.getenv("KANKA_CAMPAIGN_ALLOWLIST", "")
    items = {part for part in raw.replace(",", " ").split() if part}
    return items or None


def writes_allowed(campaign_id: int | str) -> bool:
    """Whether writing to the given campaign is allowed."""
    allowed = campaign_allowlist()
    return allowed is None or str(campaign_id) in allowed


def require_write_allowed(campaign_id: int | str) -> None:
    """Raise SafetyError when the campaign is not on the allowlist."""
    if not writes_allowed(campaign_id):
        raise SafetyError(
            f"Writing to campaign {campaign_id} is not allowed: it is not in "
            "KANKA_CAMPAIGN_ALLOWLIST. This server is read-only for it."
        )


def confirm_mode() -> str:
    """Return ``off``, ``deletes`` or ``all`` (``KANKA_CONFIRM_WRITES``).

    Unknown values count as ``all``, so a typo makes the server stricter
    instead of silently switching the protection off.
    """
    value = _env("KANKA_CONFIRM_WRITES")
    if value in _FALSE:
        return "off"
    if value == "deletes":
        return "deletes"
    return "all"


def is_destructive(name: str, arguments: dict[str, Any]) -> bool:
    """Whether this call deletes something."""
    if name in DELETE_TOOLS:
        return True
    if name == "manage_attributes":
        items = arguments.get("attributes") or []
    elif name == "manage_relations":
        items = arguments.get("relations") or []
    else:
        return False
    return any(isinstance(item, dict) and item.get("delete") for item in items)


def needs_confirmation(name: str, arguments: dict[str, Any]) -> bool:
    """Whether the call must go through the two-step confirmation."""
    if name not in WRITE_TOOLS:
        return False
    mode = confirm_mode()
    if mode == "all":
        return True
    if mode == "deletes":
        return is_destructive(name, arguments)
    return False


def _canonical(name: str, arguments: dict[str, Any]) -> bytes:
    payload = {k: v for k, v in arguments.items() if k != "confirm_token"}
    return json.dumps(
        {"tool": name, "arguments": payload}, sort_keys=True, default=str
    ).encode("utf-8")


def make_confirm_token(name: str, arguments: dict[str, Any]) -> str:
    """Create the token that confirms exactly this call."""
    digest = hmac.new(_SECRET, _canonical(name, arguments), hashlib.sha256)
    return digest.hexdigest()[:24]


def token_valid(name: str, arguments: dict[str, Any], token: str | None) -> bool:
    """Check a confirmation token against the call's arguments."""
    if not token:
        return False
    return hmac.compare_digest(str(token), make_confirm_token(name, arguments))


def describe() -> dict[str, Any]:
    """Current state of the protections, for logging at startup."""
    allowed = campaign_allowlist()
    return {
        "delete_allowed": delete_allowed(),
        "campaign_allowlist": sorted(allowed) if allowed else None,
        "confirm_writes": confirm_mode(),
    }
