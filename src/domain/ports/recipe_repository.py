from abc import ABC, abstractmethod

from ..entities.recipe import Recipe
from ..entities.search_result import SearchResult


class RecipeRepositoryPort(ABC):
    """Port interface for Recipe repository."""

    @abstractmethod
    async def create(self, recipe: Recipe) -> Recipe:
        """Create a new recipe."""
        ...

    @abstractmethod
    async def get_by_id(self, recipe_id: int) -> Recipe | None:
        """Get a recipe by its ID."""
        ...

    @abstractmethod
    async def get_by_ids(self, recipe_ids: list[int]) -> list[Recipe]:
        """Get recipes by their IDs, running the lookups concurrently on separate sessions."""
        ...

    @abstractmethod
    async def update(self, recipe: Recipe) -> Recipe | None:
        """Update an existing recipe."""
        ...

    @abstractmethod
    async def delete(self, recipe_id: int) -> bool:
        """Delete a recipe by its ID."""
        ...

    @abstractmethod
    async def list_all(self, skip: int = 0, limit: int = 100) -> SearchResult:
        """List all recipes with pagination."""
        ...

    @abstractmethod
    async def search(self, keyword: str, skip: int = 0, limit: int = 100) -> SearchResult:
        """Search recipes by keyword in title or content."""
        ...

    @abstractmethod
    async def update_instructions(self, recipe_id: int, instructions: list[str]) -> Recipe | None:
        """Update only the instructions for a recipe."""
        ...
