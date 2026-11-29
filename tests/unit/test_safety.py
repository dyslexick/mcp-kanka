"""Tests for the safety switches: delete protection, campaign allowlist and
confirmation of writes."""

import json
from unittest.mock import AsyncMock, patch

import pytest

from mcp_kanka import safety
from mcp_kanka.__main__ import call_tool, list_tools
from mcp_kanka.service import KankaService


@pytest.fixture(autouse=True)
def _stop_patches():
    yield
    patch.stopall()


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """The defaults of a freshly started server: nothing configured."""
    for name in (
        "KANKA_ALLOW_DELETE",
        "KANKA_CAMPAIGN_ALLOWLIST",
        "KANKA_CONFIRM_WRITES",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("KANKA_TOKEN", "test-token")
    monkeypatch.setenv("KANKA_CAMPAIGN_ID", "287131")
    return monkeypatch


@pytest.fixture
def guarded(clean_env):
    """A service whose real request guard sits in front of a recording fake."""
    calls: list[tuple[str, str]] = []

    def fake(method, endpoint, **_kwargs):
        calls.append((method, endpoint))
        return {"data": {}}

    with patch("kanka.client.KankaClient._request", side_effect=fake):
        yield KankaService(), calls


class TestDeleteSwitch:
    @pytest.mark.parametrize("value", [None, "", "0", "false", "no", "off", "bogus"])
    def test_off_unless_explicitly_enabled(self, clean_env, value):
        if value is not None:
            clean_env.setenv("KANKA_ALLOW_DELETE", value)
        assert safety.delete_allowed() is False
        with pytest.raises(safety.SafetyError, match="KANKA_ALLOW_DELETE=1"):
            safety.require_delete_allowed()

    @pytest.mark.parametrize("value", ["1", "true", "TRUE", "yes", "on", " 1 "])
    def test_enabled_values(self, clean_env, value):
        clean_env.setenv("KANKA_ALLOW_DELETE", value)
        assert safety.delete_allowed() is True
        safety.require_delete_allowed()

    def test_error_points_to_archiving(self, clean_env):
        with pytest.raises(safety.SafetyError, match="archive_entities"):
            safety.require_delete_allowed()


class TestAllowlist:
    def test_no_list_means_no_restriction(self, clean_env):
        assert safety.campaign_allowlist() is None
        assert safety.writes_allowed(287131) is True

    def test_empty_list_means_no_restriction(self, clean_env):
        clean_env.setenv("KANKA_CAMPAIGN_ALLOWLIST", " , ")
        assert safety.campaign_allowlist() is None

    def test_comma_and_space_separated(self, clean_env):
        clean_env.setenv("KANKA_CAMPAIGN_ALLOWLIST", "309818, 287131 111")
        assert safety.campaign_allowlist() == {"309818", "287131", "111"}

    def test_listed_campaign_may_be_written(self, clean_env):
        clean_env.setenv("KANKA_CAMPAIGN_ALLOWLIST", "309818,287131")
        assert safety.writes_allowed(287131) is True
        assert safety.writes_allowed("309818") is True

    def test_other_campaign_is_read_only(self, clean_env):
        clean_env.setenv("KANKA_CAMPAIGN_ALLOWLIST", "309818")
        assert safety.writes_allowed(287131) is False
        with pytest.raises(
            safety.SafetyError, match="287131.*KANKA_CAMPAIGN_ALLOWLIST"
        ):
            safety.require_write_allowed(287131)


class TestRequestGuard:
    """The guard sits in front of every client request."""

    def test_reads_always_pass(self, guarded, clean_env):
        service, calls = guarded
        clean_env.setenv("KANKA_CAMPAIGN_ALLOWLIST", "1")
        service.client._request("GET", "entities")
        assert calls == [("GET", "entities")]

    def test_write_to_listed_campaign_passes(self, guarded, clean_env):
        service, calls = guarded
        clean_env.setenv("KANKA_CAMPAIGN_ALLOWLIST", "287131")
        service.client._request("POST", "notes", json={})
        service.client._request("PATCH", "notes/1", json={})
        assert [c[0] for c in calls] == ["POST", "PATCH"]

    @pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
    def test_write_to_unlisted_campaign_is_blocked(self, guarded, clean_env, method):
        service, calls = guarded
        clean_env.setenv("KANKA_CAMPAIGN_ALLOWLIST", "309818")
        clean_env.setenv("KANKA_ALLOW_DELETE", "1")
        with pytest.raises(safety.SafetyError, match="not allowed"):
            service.client._request(method, "notes/1")
        assert calls == []

    def test_method_names_are_case_insensitive(self, guarded, clean_env):
        service, calls = guarded
        with pytest.raises(safety.SafetyError, match="KANKA_ALLOW_DELETE"):
            service.client._request("delete", "notes/1")
        assert calls == []

    def test_delete_is_blocked_by_default(self, guarded):
        service, calls = guarded
        with pytest.raises(safety.SafetyError, match="KANKA_ALLOW_DELETE"):
            service.client._request("DELETE", "notes/1")
        assert calls == []

    def test_delete_passes_when_enabled(self, guarded, clean_env):
        service, calls = guarded
        clean_env.setenv("KANKA_ALLOW_DELETE", "1")
        service.client._request("DELETE", "notes/1")
        assert calls == [("DELETE", "notes/1")]

    def test_switches_are_read_at_call_time(self, guarded, clean_env):
        """No restart needed to see a changed setting in tests, and no stale copy."""
        service, calls = guarded
        service.client._request("POST", "notes")
        clean_env.setenv("KANKA_CAMPAIGN_ALLOWLIST", "1")
        with pytest.raises(safety.SafetyError):
            service.client._request("POST", "notes")
        assert len(calls) == 1

    def test_service_methods_stop_before_any_request(self, guarded):
        service, calls = guarded
        for call in (
            lambda: service.delete_entity(1),
            lambda: service.delete_post(1, 2),
            lambda: service.delete_attribute(1, 2),
            lambda: service.delete_relation(1, 2),
        ):
            with pytest.raises(safety.SafetyError):
                call()
        assert calls == []


class TestConfirmMode:
    @pytest.mark.parametrize("value", [None, "", "0", "false", "no", "off", "OFF"])
    def test_off(self, clean_env, value):
        if value is not None:
            clean_env.setenv("KANKA_CONFIRM_WRITES", value)
        assert safety.confirm_mode() == "off"

    def test_deletes(self, clean_env):
        clean_env.setenv("KANKA_CONFIRM_WRITES", "Deletes")
        assert safety.confirm_mode() == "deletes"

    @pytest.mark.parametrize("value", ["1", "true", "all", "yes", "on"])
    def test_all(self, clean_env, value):
        clean_env.setenv("KANKA_CONFIRM_WRITES", value)
        assert safety.confirm_mode() == "all"

    def test_a_typo_makes_it_stricter_not_off(self, clean_env):
        clean_env.setenv("KANKA_CONFIRM_WRITES", "delets")
        assert safety.confirm_mode() == "all"


class TestDestructive:
    @pytest.mark.parametrize("name", ["delete_entities", "delete_posts"])
    def test_delete_tools(self, name):
        assert safety.is_destructive(name, {}) is True

    def test_manage_attributes_only_with_delete_flag(self):
        plain = {"attributes": [{"name": "A", "value": "1"}]}
        flagged = {"attributes": [{"name": "A"}, {"id": 3, "delete": True}]}
        assert safety.is_destructive("manage_attributes", plain) is False
        assert safety.is_destructive("manage_attributes", flagged) is True

    def test_manage_relations_only_with_delete_flag(self):
        plain = {"relations": [{"target_id": 2, "relation": "x"}]}
        flagged = {"relations": [{"id": 3, "delete": True}]}
        assert safety.is_destructive("manage_relations", plain) is False
        assert safety.is_destructive("manage_relations", flagged) is True

    def test_other_tools_are_not_destructive(self):
        assert safety.is_destructive("create_entities", {"entities": []}) is False
        assert safety.is_destructive("archive_entities", {"entity_ids": [1]}) is False

    def test_missing_or_null_lists_do_not_crash(self):
        assert safety.is_destructive("manage_attributes", {"attributes": None}) is False
        assert safety.is_destructive("manage_relations", {}) is False


class TestNeedsConfirmation:
    def test_nothing_when_off(self, clean_env):
        assert safety.needs_confirmation("delete_entities", {}) is False
        assert safety.needs_confirmation("create_entities", {}) is False

    def test_all_covers_every_write_tool_but_no_reads(self, clean_env):
        clean_env.setenv("KANKA_CONFIRM_WRITES", "all")
        for name in safety.WRITE_TOOLS:
            assert safety.needs_confirmation(name, {}) is True
        for name in (
            "find_entities",
            "get_entities",
            "get_relations",
            "list_categories",
        ):
            assert safety.needs_confirmation(name, {}) is False

    def test_deletes_covers_only_destructive_calls(self, clean_env):
        clean_env.setenv("KANKA_CONFIRM_WRITES", "deletes")
        assert safety.needs_confirmation("delete_entities", {}) is True
        assert safety.needs_confirmation("create_entities", {}) is False
        assert (
            safety.needs_confirmation(
                "manage_relations", {"relations": [{"id": 1, "delete": True}]}
            )
            is True
        )
        assert (
            safety.needs_confirmation(
                "manage_relations", {"relations": [{"target_id": 1, "relation": "x"}]}
            )
            is False
        )


class TestTokens:
    ARGS = {"entities": [{"entity_type": "note", "name": "A"}], "x": 1}

    def test_same_call_same_token(self):
        assert safety.make_confirm_token("create_entities", self.ARGS) == (
            safety.make_confirm_token(
                "create_entities", dict(reversed(self.ARGS.items()))
            )
        )

    def test_token_validates_its_own_call(self):
        token = safety.make_confirm_token("create_entities", self.ARGS)
        assert safety.token_valid("create_entities", self.ARGS, token) is True

    def test_changed_arguments_invalidate_the_token(self):
        token = safety.make_confirm_token("create_entities", self.ARGS)
        changed = {**self.ARGS, "x": 2}
        assert safety.token_valid("create_entities", changed, token) is False

    def test_other_tool_invalidates_the_token(self):
        token = safety.make_confirm_token("create_entities", self.ARGS)
        assert safety.token_valid("update_entities", self.ARGS, token) is False

    def test_token_field_itself_does_not_change_the_token(self):
        token = safety.make_confirm_token("create_entities", self.ARGS)
        with_token = {**self.ARGS, "confirm_token": token}
        assert safety.make_confirm_token("create_entities", with_token) == token
        assert safety.token_valid("create_entities", with_token, token) is True

    @pytest.mark.parametrize("token", [None, "", "abc", "0" * 24])
    def test_wrong_or_missing_token_is_invalid(self, token):
        assert safety.token_valid("create_entities", self.ARGS, token) is False

    def test_describe_reports_the_settings(self, clean_env):
        clean_env.setenv("KANKA_CAMPAIGN_ALLOWLIST", "2 1")
        clean_env.setenv("KANKA_CONFIRM_WRITES", "deletes")
        assert safety.describe() == {
            "delete_allowed": False,
            "campaign_allowlist": ["1", "2"],
            "confirm_writes": "deletes",
        }


class TestServerGate:
    """call_tool: preview first, run only with the matching token."""

    ENTITIES = {"entities": [{"entity_type": "note", "name": "Neu"}]}

    @pytest.fixture
    def handler(self, clean_env):
        with patch(
            "mcp_kanka.__main__.handle_create_entities",
            new=AsyncMock(return_value=[{"success": True}]),
        ) as mock:
            yield mock

    async def test_runs_directly_when_confirmation_is_off(self, handler):
        result = await call_tool("create_entities", dict(self.ENTITIES))

        handler.assert_awaited_once_with(**self.ENTITIES)
        assert "success" in result[0].text

    async def test_returns_a_preview_and_does_not_run(self, handler, clean_env):
        clean_env.setenv("KANKA_CONFIRM_WRITES", "all")

        result = await call_tool("create_entities", dict(self.ENTITIES))

        handler.assert_not_awaited()
        text = result[0].text
        assert text.startswith("PREVIEW ONLY, nothing was changed")
        assert "create_entities" in text
        assert "confirm_token=" in text
        assert "DELETES" not in text

    async def test_runs_with_the_matching_token(self, handler, clean_env):
        clean_env.setenv("KANKA_CONFIRM_WRITES", "all")
        token = safety.make_confirm_token("create_entities", self.ENTITIES)

        result = await call_tool(
            "create_entities", {**self.ENTITIES, "confirm_token": token}
        )

        # The token belongs to the gate and is not handed on to the tool.
        handler.assert_awaited_once_with(**self.ENTITIES)
        assert "success" in result[0].text

    async def test_token_for_other_arguments_gives_a_new_preview(
        self, handler, clean_env
    ):
        clean_env.setenv("KANKA_CONFIRM_WRITES", "all")
        token = safety.make_confirm_token("create_entities", self.ENTITIES)
        other = {"entities": [{"entity_type": "note", "name": "Anders"}]}

        result = await call_tool("create_entities", {**other, "confirm_token": token})

        handler.assert_not_awaited()
        assert result[0].text.startswith("PREVIEW ONLY")

    async def test_preview_token_is_the_one_that_works(self, handler, clean_env):
        clean_env.setenv("KANKA_CONFIRM_WRITES", "all")

        preview = (await call_tool("create_entities", dict(self.ENTITIES)))[0].text
        token = preview.split("confirm_token='")[1].split("'")[0]
        await call_tool("create_entities", {**self.ENTITIES, "confirm_token": token})

        handler.assert_awaited_once_with(**self.ENTITIES)

    async def test_delete_preview_says_so(self, clean_env):
        clean_env.setenv("KANKA_CONFIRM_WRITES", "deletes")
        with patch(
            "mcp_kanka.__main__.handle_delete_entities", new=AsyncMock()
        ) as delete:
            result = await call_tool("delete_entities", {"entity_ids": [5]})

        delete.assert_not_awaited()
        assert "This call DELETES data" in result[0].text

    async def test_deletes_mode_leaves_other_writes_alone(self, handler, clean_env):
        clean_env.setenv("KANKA_CONFIRM_WRITES", "deletes")

        await call_tool("create_entities", dict(self.ENTITIES))

        handler.assert_awaited_once()

    async def test_reads_are_never_held_back(self, clean_env):
        clean_env.setenv("KANKA_CONFIRM_WRITES", "all")
        with patch(
            "mcp_kanka.__main__.handle_find_entities",
            new=AsyncMock(return_value={"entities": []}),
        ) as find:
            await call_tool("find_entities", {"entity_type": "note"})

        find.assert_awaited_once()

    async def test_blocked_delete_comes_back_as_an_error_text(self, clean_env):
        with patch(
            "mcp_kanka.__main__.handle_delete_entities",
            new=AsyncMock(side_effect=safety.SafetyError("Deleting is disabled")),
        ):
            result = await call_tool("delete_entities", {"entity_ids": [5]})

        assert result[0].text == "Error: Deleting is disabled"


class TestToolSchemas:
    async def test_write_tools_declare_confirm_token(self):
        tools = {t.name: t for t in await list_tools()}

        for name in safety.WRITE_TOOLS:
            assert name in tools, name
            assert "confirm_token" in tools[name].inputSchema["properties"], name

    async def test_read_tools_do_not(self):
        tools = {t.name: t for t in await list_tools()}

        for name in (
            "find_entities",
            "get_entities",
            "get_relations",
            "get_attributes",
        ):
            assert "confirm_token" not in tools[name].inputSchema["properties"], name

    async def test_new_options_are_in_the_schemas(self):
        tools = {t.name: t for t in await list_tools()}

        find = tools["find_entities"].inputSchema["properties"]
        assert find["entry_filter"]["enum"] == ["all", "empty", "filled"]
        for tool, key in (("create_posts", "posts"), ("update_posts", "updates")):
            post = tools[tool].inputSchema["properties"][key]["items"]["properties"]
            assert post["position"]["type"] == "integer"

    async def test_listing_twice_does_not_stack_state(self):
        first = [t.model_dump() for t in await list_tools()]
        second = [t.model_dump() for t in await list_tools()]
        assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)
