"""Tests for the position of posts (order on an entity)."""

from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from mcp_kanka.operations import KankaOperations
from mcp_kanka.service import KankaService

from .helpers import install, item_routes


@pytest.fixture(autouse=True)
def _stop_patches():
    yield
    patch.stopall()


@pytest.fixture
def service(monkeypatch: pytest.MonkeyPatch) -> KankaService:
    monkeypatch.setenv("KANKA_TOKEN", "test-token")
    monkeypatch.setenv("KANKA_CAMPAIGN_ID", "287131")
    return KankaService()


def post_answer(**overrides):
    data = {
        "id": 77,
        "entity_id": 500,
        "name": "Session 12",
        "entry": "<p>Recap</p>",
        "created_by": 1,
        "created_at": "2026-11-01T10:00:00.000000Z",
        "updated_at": "2026-11-01T10:00:00.000000Z",
        "visibility_id": 1,
    }
    data.update(overrides)
    return {"data": data}


class TestCreatePost:
    def test_position_is_sent(self, service):
        routes = item_routes()
        routes[("POST", "entities/500/posts")] = post_answer(position=1)
        fake = install(service, routes)

        result = service.create_post(500, "Session 12", "Recap", position=1)

        assert fake.sent("POST", "entities/500/posts")["position"] == 1
        assert result == {"post_id": 77, "entity_id": 500}

    def test_without_position_nothing_is_sent(self, service):
        routes = item_routes()
        routes[("POST", "entities/500/posts")] = post_answer()
        fake = install(service, routes)

        service.create_post(500, "Session 12", "Recap")

        assert "position" not in fake.sent("POST", "entities/500/posts")

    def test_position_zero_is_sent(self, service):
        routes = item_routes()
        routes[("POST", "entities/500/posts")] = post_answer()
        fake = install(service, routes)

        service.create_post(500, "Session 12", "Recap", position=0)

        assert fake.sent("POST", "entities/500/posts")["position"] == 0


class TestUpdatePost:
    def test_position_is_sent(self, service):
        routes = item_routes()
        routes[("PATCH", "entities/500/posts/77")] = post_answer(position=3)
        fake = install(service, routes)

        assert service.update_post(500, 77, "Session 12", position=3) is True

        body = fake.sent("PATCH", "entities/500/posts/77")
        assert body["position"] == 3
        assert body["name"] == "Session 12"

    def test_without_position_nothing_is_sent(self, service):
        routes = item_routes()
        routes[("PATCH", "entities/500/posts/77")] = post_answer()
        fake = install(service, routes)

        service.update_post(500, 77, "Session 12", entry="neu")

        assert "position" not in fake.sent("PATCH", "entities/500/posts/77")


class TestPostToDict:
    def test_position_is_reported_when_kanka_sends_one(self, service):
        post = SimpleNamespace(
            id=1, name="A", entry="<p>x</p>", visibility_id=1, position=4
        )
        assert service._post_to_dict(post)["position"] == 4

    def test_no_position_attribute_means_no_key(self, service):
        post = SimpleNamespace(id=1, name="A", entry="<p>x</p>", visibility_id=1)
        assert "position" not in service._post_to_dict(post)

    def test_bool_and_mock_values_are_not_positions(self, service):
        flagged = SimpleNamespace(
            id=1, name="A", entry=None, visibility_id=1, position=True
        )
        mocked = Mock(id=1, entry=None, visibility_id=1)
        mocked.name = "A"
        assert "position" not in service._post_to_dict(flagged)
        assert "position" not in service._post_to_dict(mocked)


class TestOperations:
    async def test_create_posts_passes_position_through(self):
        svc = Mock()
        svc.create_post.return_value = {"post_id": 1, "entity_id": 500}
        ops = KankaOperations(service=svc)

        await ops.create_posts(
            [{"entity_id": 500, "name": "A", "entry": "x", "position": 1}]
        )

        assert svc.create_post.call_args.kwargs["position"] == 1

    async def test_update_posts_passes_position_through(self):
        svc = Mock()
        svc.update_post.return_value = True
        ops = KankaOperations(service=svc)

        await ops.update_posts(
            [{"entity_id": 500, "post_id": 7, "name": "A", "position": 2}]
        )

        assert svc.update_post.call_args.kwargs["position"] == 2

    async def test_position_defaults_to_none(self):
        svc = Mock()
        svc.create_post.return_value = {"post_id": 1, "entity_id": 500}
        ops = KankaOperations(service=svc)

        await ops.create_posts([{"entity_id": 500, "name": "A"}])

        assert svc.create_post.call_args.kwargs["position"] is None
