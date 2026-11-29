"""Tests for the relation (Connections) tools."""

from unittest.mock import AsyncMock, patch

import pytest

from mcp_kanka.__main__ import list_tools
from mcp_kanka.operations import KankaOperations
from mcp_kanka.safety import SafetyError
from mcp_kanka.service import KankaService
from mcp_kanka.tools import handle_get_relations, handle_manage_relations

from .helpers import install


@pytest.fixture(autouse=True)
def _stop_patches():
    yield
    patch.stopall()


@pytest.fixture
def service(monkeypatch: pytest.MonkeyPatch) -> KankaService:
    monkeypatch.setenv("KANKA_TOKEN", "test-token")
    monkeypatch.setenv("KANKA_CAMPAIGN_ID", "287131")
    return KankaService()


def relation_row(**overrides):
    row = {
        "id": 7,
        "owner_id": 100,
        "target_id": 200,
        "relation": "Verbündeter von",
        "attitude": 60,
        "colour": "#2ecc71",
        "is_pinned": False,
        "visibility_id": 1,
    }
    row.update(overrides)
    return row


class TestRelationPayload:
    def test_all_fields_are_translated(self):
        payload = KankaService._relation_payload(
            {
                "target_id": "200",
                "relation": "Feind von",
                "attitude": -80,
                "colour": "#c0392b",
                "is_pinned": True,
                "two_way": True,
                "is_hidden": True,
            }
        )
        assert payload == {
            "target_id": 200,
            "relation": "Feind von",
            "attitude": -80,
            "colour": "#c0392b",
            "is_pinned": True,
            "two_way": True,
            "visibility_id": 2,
        }

    def test_visible_relation_gets_visibility_1(self):
        assert KankaService._relation_payload({"is_hidden": False}) == {
            "visibility_id": 1
        }

    def test_omitted_visibility_is_not_sent(self):
        payload = KankaService._relation_payload({"relation": "x"})
        assert "visibility_id" not in payload

    @pytest.mark.parametrize("attitude", [-101, 101, 1000])
    def test_attitude_outside_the_range_is_rejected(self, attitude):
        with pytest.raises(ValueError, match="between -100 and 100"):
            KankaService._relation_payload({"attitude": attitude})

    @pytest.mark.parametrize("attitude", [-100, 0, 100])
    def test_attitude_limits_are_accepted(self, attitude):
        payload = KankaService._relation_payload({"attitude": attitude})
        assert payload == {"attitude": attitude}


class TestListRelations:
    def test_rows_are_converted(self, service):
        fake = install(
            service,
            {
                ("GET", "entities/100/relations"): {
                    "data": [
                        relation_row(),
                        relation_row(
                            id=8, visibility_id=2, mirror_id=9, is_pinned=True
                        ),
                    ]
                }
            },
        )

        rows = service.list_relations(100)

        assert fake.find("GET", "entities/100/relations")
        assert rows[0] == {
            "id": 7,
            "owner_id": 100,
            "target_id": 200,
            "relation": "Verbündeter von",
            "attitude": 60,
            "colour": "#2ecc71",
            "is_pinned": False,
            "is_hidden": False,
        }
        assert rows[1]["is_hidden"] is True
        assert rows[1]["is_pinned"] is True
        assert rows[1]["mirror_id"] == 9

    def test_missing_data_gives_empty_list(self, service):
        install(service, {("GET", "entities/100/relations"): {}})
        assert service.list_relations(100) == []


class TestCreateRelation:
    def test_posts_to_the_owner_with_entity_ids(self, service):
        fake = install(
            service,
            {("POST", "entities/100/relations"): {"data": relation_row()}},
        )

        rows = service.create_relation(
            100, {"target_id": 200, "relation": "Verbündeter von", "attitude": 60}
        )

        assert fake.sent("POST", "entities/100/relations") == {
            "target_id": 200,
            "relation": "Verbündeter von",
            "attitude": 60,
            "owner_id": 100,
        }
        assert [r["id"] for r in rows] == [7]

    def test_two_way_returns_both_rows(self, service):
        install(
            service,
            {
                ("POST", "entities/100/relations"): {
                    "data": [
                        relation_row(id=7, mirror_id=8),
                        relation_row(id=8, owner_id=200, target_id=100, mirror_id=7),
                    ]
                }
            },
        )

        rows = service.create_relation(
            100, {"target_id": 200, "relation": "Geschwister von", "two_way": True}
        )

        assert [r["id"] for r in rows] == [7, 8]

    def test_target_is_required(self, service):
        install(service, {})
        with pytest.raises(ValueError, match="needs a target_id"):
            service.create_relation(100, {"relation": "Freund von"})

    def test_relation_text_is_required(self, service):
        install(service, {})
        with pytest.raises(ValueError, match="needs a relation text"):
            service.create_relation(100, {"target_id": 200})

    def test_empty_answer_falls_back_to_the_payload(self, service):
        install(service, {("POST", "entities/100/relations"): {}})
        rows = service.create_relation(
            100, {"target_id": 200, "relation": "Freund von"}
        )
        assert rows[0]["relation"] == "Freund von"
        assert rows[0]["target_id"] == 200


class TestUpdateDeleteRelation:
    def test_update_sends_only_the_given_fields(self, service):
        fake = install(
            service,
            {
                ("PATCH", "entities/100/relations/7"): {
                    "data": relation_row(attitude=-20)
                }
            },
        )

        row = service.update_relation(100, 7, {"attitude": -20})

        assert fake.sent("PATCH", "entities/100/relations/7") == {"attitude": -20}
        assert row["attitude"] == -20

    def test_update_without_fields_is_rejected(self, service):
        install(service, {})
        with pytest.raises(ValueError, match="Nothing to update"):
            service.update_relation(100, 7, {})

    def test_delete_calls_the_endpoint(self, service):
        fake = install(service, {("DELETE", "entities/100/relations/7"): {}})
        assert service.delete_relation(100, 7) is True
        assert fake.find("DELETE", "entities/100/relations/7")

    def test_delete_is_blocked_by_default(self, service, monkeypatch):
        monkeypatch.delenv("KANKA_ALLOW_DELETE", raising=False)
        fake = install(service, {("DELETE", "entities/100/relations/7"): {}})
        with pytest.raises(SafetyError, match="KANKA_ALLOW_DELETE"):
            service.delete_relation(100, 7)
        assert fake.calls == []


class TestManageRelations:
    async def test_mixed_batch(self, service):
        install(
            service,
            {
                ("POST", "entities/100/relations"): {
                    "data": [
                        relation_row(id=21, mirror_id=22),
                        relation_row(id=22, owner_id=200, target_id=100),
                    ]
                },
                ("PATCH", "entities/100/relations/7"): {"data": relation_row()},
                ("DELETE", "entities/100/relations/8"): {},
            },
        )
        ops = KankaOperations(service=service)

        results = await ops.manage_relations(
            100,
            [
                {"target_id": 200, "relation": "Geschwister von", "two_way": True},
                {"id": 7, "attitude": 60},
                {"id": 8, "delete": True},
                {"target_id": 200},
            ],
        )

        assert [r["action"] for r in results] == [
            "created",
            "updated",
            "deleted",
            "failed",
        ]
        assert results[0]["id"] == 21
        assert results[0]["mirror_ids"] == [22]
        assert results[3]["success"] is False
        assert "relation text" in results[3]["error"]

    async def test_get_relations_collects_errors_per_entity(self, service):
        def boom(_kwargs):
            raise RuntimeError("Kanka down")

        install(
            service,
            {
                ("GET", "entities/100/relations"): {"data": [relation_row()]},
                ("GET", "entities/101/relations"): boom,
            },
        )
        ops = KankaOperations(service=service)

        results = await ops.get_relations([100, 101])

        assert results[0]["success"] is True
        assert results[0]["relations"][0]["id"] == 7
        assert results[1] == {
            "entity_id": 101,
            "relations": [],
            "success": False,
            "error": "Kanka down",
        }


class TestToolsLayer:
    async def test_handlers_delegate_to_operations(self):
        with patch("mcp_kanka.tools.get_operations") as get_ops:
            ops = get_ops.return_value
            ops.get_relations = AsyncMock(return_value=[{"entity_id": 1}])
            ops.manage_relations = AsyncMock(return_value=[{"action": "created"}])

            got = await handle_get_relations(entity_ids=[1])
            managed = await handle_manage_relations(
                entity_id="5", relations=[{"target_id": 2, "relation": "x"}]
            )

        assert got == [{"entity_id": 1}]
        assert managed == [{"action": "created"}]
        ops.get_relations.assert_called_once_with([1])
        ops.manage_relations.assert_called_once_with(
            5, [{"target_id": 2, "relation": "x"}]
        )

    async def test_tools_are_listed_with_their_schema(self):
        tools = {t.name: t for t in await list_tools()}

        assert "get_relations" in tools
        assert "manage_relations" in tools
        item_props = tools["manage_relations"].inputSchema["properties"]["relations"][
            "items"
        ]["properties"]
        assert {"id", "target_id", "relation", "attitude", "delete"} <= set(item_props)
        assert tools["manage_relations"].inputSchema["required"] == [
            "entity_id",
            "relations",
        ]
