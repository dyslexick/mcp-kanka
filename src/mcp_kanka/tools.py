"""MCP tool implementations for Kanka operations."""

import logging
from typing import Any

from .operations import get_operations
from .types import (
    CheckEntityUpdatesResult,
    CreateEntityResult,
    CreatePostResult,
    DeleteEntityResult,
    DeletePostResult,
    GetEntityResult,
    UpdateEntityResult,
    UpdatePostResult,
)

logger = logging.getLogger(__name__)


async def handle_find_entities(**params: Any) -> dict[str, Any]:
    """
    Find entities by search and/or filtering.

    Args:
        **params: Parameters from FindEntitiesParams

    Returns:
        Dictionary with entities and sync_info
    """
    operations = get_operations()

    # Delegate to operations layer
    return await operations.find_entities(
        query=params.get("query"),
        entity_type=params.get("entity_type"),
        name=params.get("name"),
        name_exact=params.get("name_exact", False),
        name_fuzzy=params.get("name_fuzzy", False),
        type=params.get("type"),
        tags=params.get("tags", []),
        date_range=params.get("date_range"),
        include_full=params.get("include_full", True),
        page=params.get("page", 1),
        limit=params.get("limit", 25),
        last_synced=params.get("last_synced"),
        category_id=params.get("category_id"),
        entry_filter=params.get("entry_filter", "all"),
    )


async def handle_create_entities(**params: Any) -> list[CreateEntityResult]:
    """
    Create one or more entities.

    Args:
        **params: Parameters from CreateEntitiesParams

    Returns:
        List of creation results
    """
    entities = params.get("entities", [])
    operations = get_operations()

    # Delegate to operations layer
    return await operations.create_entities(entities)


async def handle_update_entities(**params: Any) -> list[UpdateEntityResult]:
    """
    Update one or more entities.

    Args:
        **params: Parameters from UpdateEntitiesParams

    Returns:
        List of update results
    """
    updates = params.get("updates", [])
    operations = get_operations()

    # Delegate to operations layer
    return await operations.update_entities(updates)


async def handle_get_entities(**params: Any) -> list[GetEntityResult]:
    """
    Retrieve specific entities by ID.

    Args:
        **params: Parameters from GetEntitiesParams

    Returns:
        List of entity results
    """
    entity_ids = params.get("entity_ids", [])
    include_posts = params.get("include_posts", False)
    operations = get_operations()

    # Delegate to operations layer
    return await operations.get_entities(entity_ids, include_posts)


async def handle_archive_entities(**params: Any) -> list[dict[str, Any]]:
    """
    Archive or unarchive entities.

    Args:
        **params: entity_ids and optional archived (default True)

    Returns:
        List of results with the resulting archived state
    """
    operations = get_operations()
    return await operations.archive_entities(
        params.get("entity_ids", []), params.get("archived", True)
    )


async def handle_get_attributes(**params: Any) -> list[dict[str, Any]]:
    """List the attributes of one or more entities."""
    operations = get_operations()
    return await operations.get_attributes(params.get("entity_ids", []))


async def handle_manage_attributes(**params: Any) -> list[dict[str, Any]]:
    """Create, update or delete attributes of one entity."""
    operations = get_operations()
    return await operations.manage_attributes(
        int(params["entity_id"]), params.get("attributes", [])
    )


async def handle_get_relations(**params: Any) -> list[dict[str, Any]]:
    """List the relations (Connections) that start at one or more entities."""
    operations = get_operations()
    return await operations.get_relations(params.get("entity_ids", []))


async def handle_manage_relations(**params: Any) -> list[dict[str, Any]]:
    """Create, update or delete relations that start at one entity."""
    operations = get_operations()
    return await operations.manage_relations(
        int(params["entity_id"]), params.get("relations", [])
    )


async def handle_delete_entities(**params: Any) -> list[DeleteEntityResult]:
    """
    Delete one or more entities.

    Args:
        **params: Parameters from DeleteEntitiesParams

    Returns:
        List of deletion results
    """
    entity_ids = params.get("entity_ids", [])
    operations = get_operations()

    # Delegate to operations layer
    return await operations.delete_entities(entity_ids)


async def handle_create_posts(**params: Any) -> list[CreatePostResult]:
    """
    Create posts on entities.

    Args:
        **params: Parameters from CreatePostsParams

    Returns:
        List of creation results
    """
    posts = params.get("posts", [])
    operations = get_operations()

    # Delegate to operations layer
    return await operations.create_posts(posts)


async def handle_update_posts(**params: Any) -> list[UpdatePostResult]:
    """
    Update existing posts.

    Args:
        **params: Parameters from UpdatePostsParams

    Returns:
        List of update results
    """
    updates = params.get("updates", [])
    operations = get_operations()

    # Delegate to operations layer
    return await operations.update_posts(updates)


async def handle_delete_posts(**params: Any) -> list[DeletePostResult]:
    """
    Delete posts from entities.

    Args:
        **params: Parameters from DeletePostsParams

    Returns:
        List of deletion results
    """
    deletions = params.get("deletions", [])
    operations = get_operations()

    # Delegate to operations layer
    return await operations.delete_posts(deletions)


async def handle_check_entity_updates(**params: Any) -> CheckEntityUpdatesResult:
    """
    Check which entity_ids have been modified since last sync.

    Args:
        **params: Parameters from CheckEntityUpdatesParams

    Returns:
        Check result with modified and deleted entity IDs
    """
    entity_ids = params.get("entity_ids", [])
    last_synced = params.get("last_synced")

    # Validate last_synced is provided
    if not last_synced:
        raise ValueError("last_synced parameter is required")

    operations = get_operations()

    # Delegate to operations layer
    return await operations.check_entity_updates(entity_ids, last_synced)


async def handle_list_categories(**_params: Any) -> list[dict[str, Any]]:
    """
    List the campaign's categories, including custom ones.

    Returns:
        List of categories with category_id, code, names and is_custom
    """
    operations = get_operations()
    return await operations.list_categories()
