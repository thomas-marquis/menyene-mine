from typing import TypedDict

from ...domain.entities.recipe import Recipe
from .models import GeneratedRecipe


class RecipeGenerationState(TypedDict, total=False):
    instruction: str
    include_meal_context: bool
    recent_meals: list[Recipe]
    attempts: int
    max_attempts: int
    error: Exception | None
    recipe: GeneratedRecipe | None
