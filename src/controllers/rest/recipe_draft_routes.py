"""
API routes for recipe drafts.
"""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from starlette.responses import StreamingResponse

from ...di import get_event_bus, get_recipe_draft_use_cases, get_recipe_use_cases, run_generation_background_task
from ...domain.entities.recipe_draft import RecipeDraft, RecipeDraftStatus
from ...domain.ports.draft_event_bus import DraftEventBusPort
from ...use_cases.recipe_draft_use_cases import RecipeDraftUseCases
from ...use_cases.recipe_use_cases import RecipeUseCases
from .schemas import (
    RecipeDraftActionResponse,
    RecipeDraftGenerateRequest,
    RecipeDraftListResponse,
    RecipeDraftResponse,
    RecipeDraftStatsResponse,
    RecipeResponse,
)

router = APIRouter(prefix="/recipe-drafts", tags=["recipe-drafts"])

RecipeDraftUseCasesDep = Annotated[RecipeDraftUseCases, Depends(get_recipe_draft_use_cases)]
RecipeUseCasesDep = Annotated[RecipeUseCases, Depends(get_recipe_use_cases)]

_PING_INTERVAL_SECONDS = 15
_TERMINAL_EVENTS = {"done", "failed"}


def _draft_entity_to_response(draft: Any) -> RecipeDraftResponse:
    """Convert domain RecipeDraft entity to RecipeDraftResponse schema."""
    if isinstance(draft, RecipeDraft):
        return RecipeDraftResponse(
            id=draft.id,
            user_instruction=draft.user_instruction or "",
            generated_content=draft.generated_content or {},
            status=draft.status.value if draft.status else "draft",
            created_at=draft.created_at,
            updated_at=draft.updated_at,
            recipe_id=draft.recipe_id,
            error_message=draft.error_message,
            last_step=draft.last_step,
        )
    # This should not happen in normal operation, but we need to satisfy mypy
    raise ValueError(f"Expected RecipeDraft, got {type(draft)}")


@router.post(
    "/generate",
    response_model=RecipeDraftResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Start generating a recipe draft from an instruction",
    description="Creates a generating draft and returns it immediately; generation runs in the background",
)
async def generate_draft_endpoint(
    request: RecipeDraftGenerateRequest,
    background_tasks: BackgroundTasks,
    use_cases: RecipeDraftUseCasesDep,
) -> RecipeDraftResponse:
    """Create a generating draft and schedule the background generation task."""
    draft = await use_cases.create_generating_draft(
        user_instruction=request.instruction,
        include_meal_context=request.include_meal_context,
    )
    if draft.id is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create draft",
        )
    background_tasks.add_task(run_generation_background_task, draft.id)
    return _draft_entity_to_response(draft)


@router.get(
    "/",
    response_model=RecipeDraftListResponse,
    summary="List all recipe drafts",
    description="List all recipe drafts with optional status filtering",
)
async def list_drafts_endpoint(
    use_cases: RecipeDraftUseCasesDep,
    skip: int = Query(0, ge=0, description="Number of items to skip"),
    limit: int = Query(100, ge=1, le=1000, description="Maximum number of items to return"),
    status_filter: str | None = Query(
        None, alias="status", description="Filter by status: draft, validated, rejected, generating, failed"
    ),
) -> RecipeDraftListResponse:
    """List all recipe drafts with optional filtering."""
    try:
        # Convert status string to enum if provided
        status_enum = None
        if status_filter:
            try:
                status_enum = RecipeDraftStatus(status_filter)
            except ValueError as e:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Invalid status: {status_filter}. "
                        "Must be one of: draft, validated, rejected, generating, failed"
                    ),
                ) from e

        drafts = await use_cases.list_drafts(skip=skip, limit=limit, status=status_enum)
        total = await use_cases.count_drafts(status=status_enum)

        return RecipeDraftListResponse(
            drafts=[_draft_entity_to_response(d) for d in drafts],
            total=total,
            skip=skip,
            limit=limit,
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to list drafts: {str(e)}",
        ) from e


@router.get(
    "/stats",
    response_model=RecipeDraftStatsResponse,
    summary="Get recipe draft statistics",
    description="Get counts of drafts by status",
)
async def get_draft_stats_endpoint(
    use_cases: RecipeDraftUseCasesDep,
) -> RecipeDraftStatsResponse:
    """Get statistics about recipe drafts."""
    try:
        stats = await use_cases.get_draft_stats()
        return RecipeDraftStatsResponse(
            total=stats["total"],
            draft=stats["draft"],
            validated=stats["validated"],
            rejected=stats["rejected"],
            generating=stats["generating"],
            failed=stats["failed"],
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get draft stats: {str(e)}",
        ) from e


@router.get(
    "/{draft_id}",
    response_model=RecipeDraftResponse,
    summary="Get a specific recipe draft",
    description="Get details of a specific recipe draft by ID",
)
async def get_draft_endpoint(
    draft_id: int,
    use_cases: RecipeDraftUseCasesDep,
) -> RecipeDraftResponse:
    """Get a specific recipe draft by ID."""
    draft = await use_cases.get_draft(draft_id)
    if draft is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Recipe draft with id {draft_id} not found",
        )
    return _draft_entity_to_response(draft)


@router.post(
    "/{draft_id}/validate",
    response_model=RecipeDraftActionResponse,
    status_code=status.HTTP_200_OK,
    summary="Validate a recipe draft",
    description="Validate a draft and create an actual recipe from it",
)
async def validate_draft_endpoint(
    draft_id: int,
    use_cases: RecipeDraftUseCasesDep,
) -> RecipeDraftActionResponse:
    """Validate a draft and create a recipe from it."""
    try:
        # Get the draft first to return in response
        draft = await use_cases.get_draft(draft_id)
        if draft is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Recipe draft with id {draft_id} not found",
            )

        # Validate the draft (creates recipe)
        recipe = await use_cases.validate_draft(draft_id)

        if recipe is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to create recipe from draft",
            )

        # Get updated draft
        updated_draft = await use_cases.get_draft(draft_id)

        return RecipeDraftActionResponse(
            success=True,
            message="Draft validated and recipe created successfully",
            draft=_draft_entity_to_response(updated_draft) if updated_draft else None,
            recipe=RecipeResponse(
                id=recipe.id,
                title=recipe.title,
                creation_date=recipe.creation_date,
                last_updated=recipe.last_updated,
                summary=recipe.summary,
                ingredients=recipe.ingredients or [],
                instructions=recipe.instructions or [],
                servings=recipe.servings or 4,
                prep_time=recipe.prep_time or "0 minutes",
                cook_time=recipe.cook_time or "0 minutes",
                difficulty=recipe.difficulty or "Medium",
            )
            if recipe
            else None,
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to validate draft: {str(e)}",
        ) from e


@router.post(
    "/{draft_id}/reject",
    response_model=RecipeDraftActionResponse,
    status_code=status.HTTP_200_OK,
    summary="Reject a recipe draft",
    description="Mark a draft as rejected",
)
async def reject_draft_endpoint(
    draft_id: int,
    use_cases: RecipeDraftUseCasesDep,
) -> RecipeDraftActionResponse:
    """Reject a recipe draft."""
    try:
        draft = await use_cases.get_draft(draft_id)
        if draft is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Recipe draft with id {draft_id} not found",
            )

        rejected_draft = await use_cases.reject_draft(draft_id)

        if rejected_draft is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to reject draft",
            )

        return RecipeDraftActionResponse(
            success=True,
            message="Draft rejected successfully",
            draft=_draft_entity_to_response(rejected_draft),
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to reject draft: {str(e)}",
        ) from e


@router.delete(
    "/{draft_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a recipe draft",
    description="Delete a recipe draft by ID",
)
async def delete_draft_endpoint(
    draft_id: int,
    use_cases: RecipeDraftUseCasesDep,
) -> None:
    """Delete a recipe draft."""
    success = await use_cases.delete_draft(draft_id)
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Recipe draft with id {draft_id} not found",
        )


def _sse_format(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


async def _sse_event_stream(
    draft_id: int, use_cases: RecipeDraftUseCases, bus: DraftEventBusPort
) -> AsyncIterator[str]:
    """SSE stream: state replay on connect, then live events from the bus, 15s ping."""
    draft = await use_cases.get_draft(draft_id)
    if draft is None:
        yield _sse_format("error", {"detail": f"Recipe draft {draft_id} not found"})
        return

    yield _sse_format("state", _draft_entity_to_response(draft).model_dump(mode="json"))

    if draft.status not in (RecipeDraftStatus.GENERATING,):
        yield _sse_format(draft.status.value, {"id": draft.id, "status": draft.status.value})
        return

    queue = await bus.subscribe(draft_id)
    try:
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=_PING_INTERVAL_SECONDS)
                event_type = event.get("type", "progress")
                yield _sse_format(event_type, event)
                if event_type in _TERMINAL_EVENTS:
                    return
            except TimeoutError:
                yield ": ping\n\n"
    finally:
        await bus.unsubscribe(draft_id, queue)


@router.get(
    "/{draft_id}/events",
    summary="Stream draft progress events over SSE",
    description="Server-sent events: state replay on connect, then progress/done/failed, 15s ping",
)
async def stream_draft_events_endpoint(
    draft_id: int,
    use_cases: RecipeDraftUseCasesDep,
    bus: Annotated[DraftEventBusPort, Depends(get_event_bus)],
) -> StreamingResponse:
    """Stream SSE progress events for a draft."""
    draft = await use_cases.get_draft(draft_id)
    if draft is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Recipe draft with id {draft_id} not found",
        )
    return StreamingResponse(
        _sse_event_stream(draft_id, use_cases, bus),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
