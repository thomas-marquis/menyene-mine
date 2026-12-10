"""
Use cases for Recipe Draft operations.
"""

from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

from ..domain.entities.recipe import Recipe
from ..domain.entities.recipe_draft import RecipeDraft, RecipeDraftContent, RecipeDraftStatus
from ..domain.exceptions import DomainException
from ..domain.ports.recipe_draft_repository import RecipeDraftRepositoryPort
from ..domain.ports.recipe_repository import RecipeRepositoryPort
from .recipe_generator import RecipeGenerator
from .recipe_generator.models import GeneratedRecipe

ProgressCallback = Callable[[int, str], Awaitable[None]]


class RecipeDraftUseCases:
    """Use cases for RecipeDraft operations."""

    def __init__(
        self,
        draft_repository: RecipeDraftRepositoryPort,
        recipe_repository: RecipeRepositoryPort,
        recipe_generator: RecipeGenerator,
        progress_callback: ProgressCallback | None = None,
    ) -> None:
        self._draft_repository = draft_repository
        self._recipe_repository = recipe_repository
        self._recipe_generator = recipe_generator
        self._progress_callback = progress_callback

    async def create_generating_draft(
        self,
        user_instruction: str,
        include_meal_context: bool = True,
    ) -> RecipeDraft:
        """Create a draft with status=generating so the POST can return immediately."""
        draft = RecipeDraft(
            user_instruction=user_instruction,
            generated_content={},
            status=RecipeDraftStatus.GENERATING,
            include_meal_context=include_meal_context,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        return await self._draft_repository.create(draft)

    async def run_generation(self, draft_id: int, resume: bool = False) -> None:
        """Run the generation graph for a draft, streaming progress, and update the row.

        Per node update the progress callback fires (last_step + pg_notify in the
        same transaction). On success the draft becomes DRAFT with content; on
        failure it becomes FAILED with error_message. When resume=True the graph
        continues from its checkpoint (thread_id=draft-{id}).
        """
        draft = await self._draft_repository.get_by_id(draft_id)
        if draft is None:
            return

        thread_id = f"draft-{draft_id}"
        final_state: dict[str, Any] = {}
        last_node: str | None = None
        try:
            async for node_name, state in self._recipe_generator.astream_updates(
                draft.user_instruction or "",
                include_meal_context=draft.include_meal_context,
                thread_id=thread_id,
                resume=resume,
            ):
                final_state = dict(state)
                last_node = node_name
                if self._progress_callback is not None:
                    await self._progress_callback(draft_id, node_name)

            error = final_state.get("error")
            generated = final_state.get("recipe")
            if error is not None:
                if isinstance(error, DomainException):
                    raise error
                raise Exception(str(error))
            if generated is None:
                raise Exception("No recipe was generated")

            if isinstance(generated, GeneratedRecipe):
                draft.generated_content = Recipe(
                    title=generated.title,
                    summary=generated.summary,
                    ingredients=generated.ingredients,
                    instructions=generated.instructions,
                    servings=generated.servings,
                    prep_time=generated.prep_time,
                    cook_time=generated.cook_time,
                    difficulty=generated.difficulty,
                )
            draft.status = RecipeDraftStatus.DRAFT
            draft.error_message = None
        except DomainException as e:
            draft.status = RecipeDraftStatus.FAILED
            draft.error_message = e.message
        except Exception as e:
            draft.status = RecipeDraftStatus.FAILED
            draft.error_message = str(e)

        if last_node is not None:
            draft.last_step = last_node
        draft.updated_at = datetime.now()
        await self._draft_repository.update(draft)

    async def get_draft(self, draft_id: int) -> RecipeDraft | None:
        """Get a specific recipe draft by ID."""
        return await self._draft_repository.get_by_id(draft_id)

    async def list_drafts(
        self, skip: int = 0, limit: int = 100, status: RecipeDraftStatus | None = None
    ) -> list[RecipeDraft]:
        """List all recipe drafts with optional filtering."""
        return await self._draft_repository.list_all(skip=skip, limit=limit, status=status)

    async def count_drafts(self, status: RecipeDraftStatus | None = None) -> int:
        """Count recipe drafts by status."""
        return await self._draft_repository.count_by_status(status)

    async def validate_draft(self, draft_id: int) -> Recipe | None:
        """
        Validate a draft and create an actual recipe from it.

        Args:
            draft_id: The ID of the draft to validate

        Returns:
            The created Recipe entity, or None if draft not found
        """
        # Get the draft
        draft = await self._draft_repository.get_by_id(draft_id)
        if draft is None:
            return None

        # Extract recipe data from generated content
        if isinstance(draft.generated_content, Recipe):
            recipe_entity = draft.generated_content
            title = recipe_entity.title or "Untitled Recipe"
            summary = recipe_entity.summary or ""
            ingredients = recipe_entity.ingredients or []
            instructions = recipe_entity.instructions or []
            servings = recipe_entity.servings or 4
            prep_time = recipe_entity.prep_time or "0 minutes"
            cook_time = recipe_entity.cook_time or "0 minutes"
            difficulty = recipe_entity.difficulty or "Medium"
        else:
            content: RecipeDraftContent = draft.generated_content or {}
            title = content.get("title") or "Untitled Recipe"
            summary = content.get("summary") or ""
            ingredients = content.get("ingredients") or []
            instructions = content.get("instructions") or []
            servings = content.get("servings") or 4
            prep_time = content.get("prep_time") or "0 minutes"
            cook_time = content.get("cook_time") or "0 minutes"
            difficulty = content.get("difficulty") or "Medium"

        # Create the actual recipe
        recipe = Recipe(
            title=title,
            summary=summary,
            ingredients=ingredients,
            instructions=instructions,
            servings=servings,
            prep_time=prep_time,
            cook_time=cook_time,
            difficulty=difficulty,
        )
        created_recipe = await self._recipe_repository.create(recipe)

        # Update the draft to mark it as validated and link to the recipe
        draft.status = RecipeDraftStatus.VALIDATED
        draft.recipe_id = created_recipe.id
        draft.updated_at = datetime.now()
        await self._draft_repository.update(draft)

        return created_recipe

    async def reject_draft(self, draft_id: int) -> RecipeDraft | None:
        """
        Reject a draft.

        Args:
            draft_id: The ID of the draft to reject

        Returns:
            The updated RecipeDraft entity, or None if not found
        """
        draft = await self._draft_repository.get_by_id(draft_id)
        if draft is None:
            return None

        draft.status = RecipeDraftStatus.REJECTED
        draft.updated_at = datetime.now()
        return await self._draft_repository.update(draft)

    async def delete_draft(self, draft_id: int) -> bool:
        """Delete a recipe draft."""
        return await self._draft_repository.delete(draft_id)

    async def get_draft_stats(self) -> dict[str, Any]:
        """Get statistics about recipe drafts."""
        total = await self.count_drafts()
        draft_count = await self.count_drafts(RecipeDraftStatus.DRAFT)
        validated_count = await self.count_drafts(RecipeDraftStatus.VALIDATED)
        rejected_count = await self.count_drafts(RecipeDraftStatus.REJECTED)
        generating_count = await self.count_drafts(RecipeDraftStatus.GENERATING)
        failed_count = await self.count_drafts(RecipeDraftStatus.FAILED)

        return {
            "total": total,
            "draft": draft_count,
            "validated": validated_count,
            "rejected": rejected_count,
            "generating": generating_count,
            "failed": failed_count,
        }
