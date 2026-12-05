"""Use cases for getting resource statistics."""

import asyncio

from ..domain.entities.stats import AppStats, GroceryStats, RecipeStats
from ..domain.ports.grocery_repository import GroceryRepositoryPort
from ..domain.ports.recipe_draft_repository import RecipeDraftRepositoryPort
from ..domain.ports.recipe_repository import RecipeRepositoryPort


class StatsUseCases:
    """Use cases for getting resource statistics."""

    def __init__(
        self,
        recipe_repository: RecipeRepositoryPort,
        draft_repository: RecipeDraftRepositoryPort,
        grocery_repository: GroceryRepositoryPort,
    ) -> None:
        self._recipe_repository = recipe_repository
        self._draft_repository = draft_repository
        self._grocery_repository = grocery_repository

    async def get_all_stats(self) -> AppStats:
        """Get statistics for all resources."""
        # Concurrent: DI gives each repository its own pooled session, and each
        # repository fans out its own queries on separate sessions, so a single
        # asyncpg connection is never used concurrently.
        search_result, draft_stats, grocery_counts = await asyncio.gather(
            self._recipe_repository.list_all(skip=0, limit=1),
            self._draft_repository.get_status_counts(),
            self._grocery_repository.get_counts(),
        )

        return AppStats(
            recipes=RecipeStats(total_count=search_result.total),
            drafts=draft_stats,
            groceries=GroceryStats(
                total_count=grocery_counts.total,
                active_count=grocery_counts.total - grocery_counts.completed,
                completed_count=grocery_counts.completed,
            ),
        )
