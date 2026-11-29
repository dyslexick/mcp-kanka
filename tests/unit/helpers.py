"""Shared helpers for unit tests that replace only the HTTP layer of the client."""

from typing import Any
from unittest.mock import patch

TS = "2026-11-01T10:00:00.000000Z"


class FakeKanka:
    """Records requests and answers them from a routing table."""

    def __init__(self, routes: dict[tuple[str, str], Any]):
        self.routes = routes
        self.calls: list[tuple[str, str, dict[str, Any]]] = []

    def __call__(self, method: str, endpoint: str, **kwargs: Any) -> dict[str, Any]:
        self.calls.append((method, endpoint, kwargs))
        key = (method, endpoint)
        if key not in self.routes:
            raise AssertionError(f"Unexpected request {method} {endpoint}")
        answer = self.routes[key]
        return answer(kwargs) if callable(answer) else answer

    def find(self, method: str, endpoint: str) -> list[dict[str, Any]]:
        """Keyword arguments of every call to this method and endpoint."""
        return [kw for m, e, kw in self.calls if m == method and e == endpoint]

    def sent(self, method: str, endpoint: str) -> dict[str, Any]:
        """JSON body of the one call to this method and endpoint."""
        calls = self.find(method, endpoint)
        assert len(calls) == 1, f"expected one {method} {endpoint}, got {len(calls)}"
        return calls[0].get("json", {})


def install(service: Any, routes: dict[tuple[str, str], Any]) -> FakeKanka:
    """Answer the service's client requests from the routing table."""
    fake = FakeKanka(routes)
    patch.object(service.client, "_request", side_effect=fake).start()
    return fake


def item_routes(entity_id: int = 500, type_id: int = 5) -> dict[tuple[str, str], Any]:
    """Routes that let service.get_entity_by_id resolve an item."""
    return {
        ("GET", f"entities/{entity_id}"): {
            "data": {"id": entity_id, "type": "item", "child": {"id": type_id}}
        },
        ("GET", f"items/{type_id}"): {
            "data": {
                "id": type_id,
                "entity_id": entity_id,
                "name": "Dolch von Naparaja",
                "entry": "<p>Ein alter Dolch.</p>",
                "is_private": False,
                "tags": [],
                "created_at": TS,
                "created_by": 1,
                "updated_at": TS,
                "updated_by": 1,
                "type": "Waffe",
            }
        },
    }
