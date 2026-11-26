from typing import TypedDict

from ...domain.entities.recipe import Recipe
from .models import GeneratedRecipe


class RecipeGenerationState(TypedDict, total=False):
    instruction: str
    recent_meals: list[Recipe]
    attempts: int
    max_attempts: int
    error: Exception
    recipe: GeneratedRecipe
    is_valid: bool
