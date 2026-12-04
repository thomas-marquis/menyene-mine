from langchain.chat_models import BaseChatModel

from ...domain.entities.recipe import Recipe
from ...domain.exceptions import DomainException, RecipeGenerationError
from ...domain.ports import MealRepositoryPort, RecipeRepositoryPort
from .graph import Graph, build_graph
from .models import GeneratedRecipe
from .state import RecipeGenerationState


class RecipeGenerator:
    def __init__(
        self,
        judge_llm: BaseChatModel,
        llm: BaseChatModel,
        meal_repository: MealRepositoryPort,
        recipe_repository: RecipeRepositoryPort,
        max_attempts: int = 3,
    ) -> None:
        self._max_attempts = max_attempts
        self._graph: Graph = build_graph(
            judge_llm=judge_llm,
            llm=llm,
            meal_repository=meal_repository,
            recipe_repository=recipe_repository,
        )

    async def generate_recipe(self, instruction: str, include_meal_context: bool = True) -> Recipe:
        initial_state: RecipeGenerationState = {
            "instruction": instruction,
            "include_meal_context": include_meal_context,
            "attempts": 0,
            "max_attempts": self._max_attempts,
        }

        final_state = await self._graph.ainvoke(initial_state)

        error = final_state.get("error")
        if error is not None:
            if isinstance(error, DomainException):
                raise error
            raise RecipeGenerationError(str(error)) from None

        generated = final_state.get("recipe")
        if generated is None:
            raise RecipeGenerationError("No recipe was generated") from None

        return self._to_domain_entity(generated)

    def _to_domain_entity(self, generated: GeneratedRecipe) -> Recipe:
        return Recipe(
            title=generated.title,
            summary=generated.summary,
            ingredients=generated.ingredients,
            instructions=generated.instructions,
            servings=generated.servings,
            prep_time=generated.prep_time,
            cook_time=generated.cook_time,
            difficulty=generated.difficulty,
        )
