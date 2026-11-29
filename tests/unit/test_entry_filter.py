"""Tests for entry_filter and has_entry in find_entities."""

from unittest.mock import Mock

import pytest

from mcp_kanka.operations import KankaOperations
from mcp_kanka.utils import entity_has_entry, filter_entities_by_entry


def entity(entity_id, name, entry, **extra):
    data = {
        "id": entity_id,
        "entity_id": entity_id,
        "name": name,
        "entity_type": "character",
        "type": "NPC",
        "entry": entry,
        "tags": [],
        "is_hidden": False,
        "created_at": "2026-11-01T10:00:00+00:00",
        "updated_at": "2026-11-01T10:00:00+00:00",
    }
    data.update(extra)
    return data


ROSTER = [
    entity(1, "Alice", "Eine Kriegerin."),
    entity(2, "Bob", None),
    entity(3, "Carla", "   \n "),
    entity(4, "Dora", "", type="Händler"),
    entity(5, "Emil", "Ein Händler.", type="Händler"),
]


def ops_with(entities):
    service = Mock()
    service.list_entities.return_value = [Mock() for _ in entities]
    service._entity_to_dict.side_effect = list(entities)
    return KankaOperations(service=service)


class TestUtils:
    @pytest.mark.parametrize(
        ("entry", "expected"),
        [("text", True), ("  x ", True), ("", False), (None, False), (" \n\t", False)],
    )
    def test_entity_has_entry(self, entry, expected):
        assert entity_has_entry({"entry": entry}) is expected

    def test_entity_without_entry_key_has_no_entry(self):
        assert entity_has_entry({}) is False

    def test_empty_mode(self):
        names = [e["name"] for e in filter_entities_by_entry(ROSTER, "empty")]
        assert names == ["Bob", "Carla", "Dora"]

    def test_filled_mode(self):
        names = [e["name"] for e in filter_entities_by_entry(ROSTER, "filled")]
        assert names == ["Alice", "Emil"]

    def test_all_mode_keeps_everything(self):
        assert filter_entities_by_entry(ROSTER, "all") == ROSTER


class TestFindEntities:
    async def test_empty_returns_only_entities_without_text(self):
        result = await ops_with(ROSTER).find_entities(
            entity_type="character", entry_filter="empty"
        )

        assert [e["name"] for e in result["entities"]] == ["Bob", "Carla", "Dora"]
        assert result["sync_info"]["total_count"] == 3

    async def test_filled_returns_only_entities_with_text(self):
        result = await ops_with(ROSTER).find_entities(
            entity_type="character", entry_filter="filled"
        )

        assert [e["name"] for e in result["entities"]] == ["Alice", "Emil"]

    async def test_default_returns_everyone(self):
        result = await ops_with(ROSTER).find_entities(entity_type="character")
        assert len(result["entities"]) == 5

    async def test_minimal_results_carry_has_entry(self):
        result = await ops_with(ROSTER).find_entities(
            entity_type="character", include_full=False
        )

        assert result["entities"][0] == {
            "entity_id": 1,
            "name": "Alice",
            "entity_type": "character",
            "has_entry": True,
        }
        assert [e["has_entry"] for e in result["entities"]] == [
            True,
            False,
            False,
            False,
            True,
        ]

    async def test_filter_works_together_with_minimal_output(self):
        result = await ops_with(ROSTER).find_entities(
            entity_type="character", entry_filter="empty", include_full=False
        )

        assert [e["name"] for e in result["entities"]] == ["Bob", "Carla", "Dora"]
        assert all(e["has_entry"] is False for e in result["entities"])

    async def test_filter_combines_with_type_filter(self):
        result = await ops_with(ROSTER).find_entities(
            entity_type="character", entry_filter="empty", type="Händler"
        )

        assert [e["name"] for e in result["entities"]] == ["Dora"]

    async def test_invalid_value_is_rejected(self):
        with pytest.raises(ValueError, match="Invalid entry_filter 'leer'"):
            await ops_with(ROSTER).find_entities(
                entity_type="character", entry_filter="leer"
            )

    async def test_query_with_minimal_output_still_filters_by_type(self):
        """The type filter must see the full data, not the stripped result."""
        result = await ops_with(ROSTER).find_entities(
            query="Händler", entity_type="character", type="Händler", include_full=False
        )

        assert [e["name"] for e in result["entities"]] == ["Dora", "Emil"]
