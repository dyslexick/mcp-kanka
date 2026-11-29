"""Tests for check_entity_updates and timestamp comparison."""

from unittest.mock import Mock

import pytest

from mcp_kanka.operations import KankaOperations
from mcp_kanka.utils import is_newer_timestamp


class TestIsNewerTimestamp:
    @pytest.mark.parametrize(
        ("updated", "since", "expected"),
        [
            # fractional seconds and Z, as Kanka sends them
            ("2026-11-01T10:00:01.000000Z", "2026-11-01T10:00:00Z", True),
            ("2026-11-01T10:00:00.000000Z", "2026-11-01T10:00:00Z", False),
            ("2026-11-01T09:59:59.999999Z", "2026-11-01T10:00:00Z", False),
            # other offsets are compared as moments in time
            ("2026-11-01T10:30:00+00:00", "2026-11-01T11:00:00+01:00", True),
            ("2026-11-01T10:30:00Z", "2026-11-01T12:00:00+02:00", True),
            ("2026-11-01T09:30:00Z", "2026-11-01T11:00:00+01:00", False),
            # no timezone counts as UTC
            ("2026-11-01T10:00:01", "2026-11-01T10:00:00Z", True),
            ("2026-11-01T10:00:00", "2026-11-01T10:00:00+00:00", False),
        ],
    )
    def test_compares_moments(self, updated, since, expected):
        assert is_newer_timestamp(updated, since) is expected

    def test_unparseable_values_fall_back_to_string_comparison(self):
        assert is_newer_timestamp("zzz", "aaa") is True
        assert is_newer_timestamp("aaa", "zzz") is False


def batch(ids, updated_at):
    return [{"id": i, "updated_at": updated_at} for i in ids]


def ops_with_pages(pages, max_pages=None):
    service = Mock()
    service.client.entities.side_effect = lambda page, limit: (
        pages[page - 1] if page <= len(pages) else []
    )
    ops = KankaOperations(service=service)
    if max_pages is not None:
        ops.CHECK_UPDATES_MAX_PAGES = max_pages
    return ops


class TestCheckEntityUpdates:
    async def test_modified_deleted_and_untouched(self):
        ops = ops_with_pages(
            [
                [
                    {"id": 1, "updated_at": "2026-11-02T10:00:00.000000Z"},
                    {"id": 2, "updated_at": "2026-10-01T10:00:00.000000Z"},
                ]
            ]
        )

        result = await ops.check_entity_updates([1, 2, 3], "2026-11-01T00:00:00Z")

        assert result["modified_entity_ids"] == [1]
        assert result["deleted_entity_ids"] == [3]
        assert "unverified_entity_ids" not in result

    async def test_offset_timestamps_do_not_confuse_the_comparison(self):
        ops = ops_with_pages([[{"id": 1, "updated_at": "2026-11-01T10:30:00Z"}]])

        result = await ops.check_entity_updates([1], "2026-11-01T11:00:00+01:00")

        assert result["modified_entity_ids"] == [1]

    async def test_entities_beyond_the_page_limit_are_not_called_deleted(self):
        # One full page of 100, limit of one page: the end was never reached.
        first_page = batch(range(1, 101), "2026-10-01T10:00:00Z")
        ops = ops_with_pages([first_page, batch([101], "2026-11-05T10:00:00Z")], 1)

        result = await ops.check_entity_updates([5, 101], "2026-11-01T00:00:00Z")

        assert result["deleted_entity_ids"] == []
        assert result["unverified_entity_ids"] == [101]
        assert result["modified_entity_ids"] == []

    async def test_full_pages_followed_by_an_empty_page_count_as_complete(self):
        first_page = batch(range(1, 101), "2026-10-01T10:00:00Z")
        ops = ops_with_pages([first_page], 5)

        result = await ops.check_entity_updates([5, 999], "2026-11-01T00:00:00Z")

        assert result["deleted_entity_ids"] == [999]
        assert "unverified_entity_ids" not in result

    async def test_last_synced_is_required(self):
        with pytest.raises(ValueError, match="last_synced"):
            await ops_with_pages([]).check_entity_updates([1], "")
