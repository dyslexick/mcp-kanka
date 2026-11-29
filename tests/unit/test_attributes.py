"""Tests for the attribute tools (get_attributes, manage_attributes)."""

from unittest.mock import patch

import pytest

from mcp_kanka.operations import KankaOperations
from mcp_kanka.safety import SafetyError
from mcp_kanka.service import KankaService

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


class TestAttributePayload:
    def test_text_is_the_default_conversion(self):
        payload = KankaService._attribute_payload({"name": "Alter", "value": 42})
        assert payload == {"name": "Alter", "value": "42"}

    def test_checkbox_values_become_1_and_0(self):
        on = KankaService._attribute_payload({"type": "checkbox", "value": True})
        off = KankaService._attribute_payload({"type": "checkbox", "value": False})
        assert on == {"type_id": 3, "value": "1"}
        assert off == {"type_id": 3, "value": "0"}

    def test_none_value_clears_the_attribute(self):
        assert KankaService._attribute_payload({"value": None}) == {"value": ""}

    def test_pinned_hidden_and_order(self):
        payload = KankaService._attribute_payload(
            {"is_pinned": True, "is_hidden": False, "default_order": "7"}
        )
        assert payload == {"is_pinned": 1, "is_private": 0, "default_order": 7}

    def test_unknown_type_is_rejected_with_the_valid_names(self):
        with pytest.raises(ValueError, match="Unknown attribute type 'bogus'.*text"):
            KankaService._attribute_payload({"type": "bogus"})

    def test_missing_keys_are_not_sent(self):
        assert KankaService._attribute_payload({}) == {}


class TestListAttributes:
    def test_rows_are_ordered_and_typed(self, service):
        install(
            service,
            {
                ("GET", "entities/10/attributes"): {
                    "data": [
                        {"id": 3, "name": "C", "type_id": 6, "default_order": 2},
                        {"id": 1, "name": "A", "type_id": 4, "default_order": 1},
                        {"id": 2, "name": "B", "default_order": 1, "is_star": True},
                    ]
                }
            },
        )

        rows = service.list_attributes(10)

        assert [r["id"] for r in rows] == [1, 2, 3]
        assert [r["type"] for r in rows] == ["section", "text", "number"]
        assert rows[1]["is_pinned"] is True

    def test_garbage_type_id_falls_back_to_text(self, service):
        install(
            service,
            {
                ("GET", "entities/10/attributes"): {
                    "data": [{"id": 1, "name": "A", "type_id": "kaputt"}]
                }
            },
        )
        assert service.list_attributes(10)[0]["type"] == "text"

    def test_no_data_key_gives_empty_list(self, service):
        install(service, {("GET", "entities/10/attributes"): {}})
        assert service.list_attributes(10) == []


class TestCreateUpdateDelete:
    def test_create_requires_a_name(self, service):
        install(service, {})
        with pytest.raises(ValueError, match="needs a name"):
            service.create_attribute(10, {"value": "x"})

    def test_create_posts_text_by_default(self, service):
        fake = install(
            service,
            {
                ("POST", "entities/10/attributes"): {
                    "data": {"id": 9, "name": "Ruf", "value": "gut", "type_id": 1}
                }
            },
        )

        row = service.create_attribute(10, {"name": "Ruf", "value": "gut"})

        assert fake.sent("POST", "entities/10/attributes") == {
            "name": "Ruf",
            "value": "gut",
            "type_id": 1,
        }
        assert row["id"] == 9

    def test_update_keeps_the_current_name_when_none_is_given(self, service):
        fake = install(
            service,
            {
                ("GET", "entities/10/attributes"): {
                    "data": [{"id": 4, "name": "Ruf", "value": "gut", "type_id": 1}]
                },
                ("PATCH", "entities/10/attributes/4"): {
                    "data": {"id": 4, "name": "Ruf", "value": "schlecht", "type_id": 1}
                },
            },
        )

        row = service.update_attribute(10, 4, {"value": "schlecht"})

        assert fake.sent("PATCH", "entities/10/attributes/4") == {
            "value": "schlecht",
            "name": "Ruf",
        }
        assert row["value"] == "schlecht"

    def test_update_of_unknown_attribute_fails_clearly(self, service):
        install(service, {("GET", "entities/10/attributes"): {"data": []}})
        with pytest.raises(ValueError, match="Attribute 4 not found on entity 10"):
            service.update_attribute(10, 4, {"value": "x"})

    def test_delete_calls_the_endpoint(self, service):
        fake = install(service, {("DELETE", "entities/10/attributes/4"): {}})
        assert service.delete_attribute(10, 4) is True
        assert fake.find("DELETE", "entities/10/attributes/4")

    def test_delete_is_blocked_by_default(self, service, monkeypatch):
        monkeypatch.delenv("KANKA_ALLOW_DELETE", raising=False)
        fake = install(service, {("DELETE", "entities/10/attributes/4"): {}})
        with pytest.raises(SafetyError):
            service.delete_attribute(10, 4)
        assert fake.calls == []


class TestManageAttributes:
    async def test_mixed_batch_reports_each_item(self, service):
        install(
            service,
            {
                ("POST", "entities/10/attributes"): {
                    "data": {"id": 11, "name": "Neu", "value": "x", "type_id": 1}
                },
                ("GET", "entities/10/attributes"): {
                    "data": [{"id": 4, "name": "Ruf", "type_id": 1}]
                },
                ("PATCH", "entities/10/attributes/4"): {
                    "data": {"id": 4, "name": "Ruf", "value": "y", "type_id": 1}
                },
                ("DELETE", "entities/10/attributes/5"): {},
            },
        )
        ops = KankaOperations(service=service)

        results = await ops.manage_attributes(
            10,
            [
                {"name": "Neu", "value": "x"},
                {"id": 4, "value": "y"},
                {"id": 5, "delete": True},
                {"value": "ohne Namen"},
            ],
        )

        assert [r["action"] for r in results] == [
            "created",
            "updated",
            "deleted",
            "failed",
        ]
        assert [r["success"] for r in results] == [True, True, True, False]
        assert "needs a name" in results[3]["error"]

    async def test_delete_item_fails_when_deleting_is_off(self, service, monkeypatch):
        monkeypatch.delenv("KANKA_ALLOW_DELETE", raising=False)
        install(service, {("DELETE", "entities/10/attributes/5"): {}})
        ops = KankaOperations(service=service)

        results = await ops.manage_attributes(10, [{"id": 5, "delete": True}])

        assert results[0]["success"] is False
        assert "KANKA_ALLOW_DELETE" in results[0]["error"]

    async def test_get_attributes_collects_errors_per_entity(self, service):
        def boom(_kwargs):
            raise RuntimeError("Kanka down")

        install(
            service,
            {
                ("GET", "entities/10/attributes"): {
                    "data": [{"id": 1, "name": "A", "type_id": 1}]
                },
                ("GET", "entities/11/attributes"): boom,
            },
        )
        ops = KankaOperations(service=service)

        results = await ops.get_attributes([10, 11])

        assert results[0]["success"] is True
        assert results[1]["success"] is False
        assert results[1]["error"] == "Kanka down"
