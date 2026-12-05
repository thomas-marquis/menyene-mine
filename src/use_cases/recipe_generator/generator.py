from collections.abc import AsyncIterator
from typing import Any

from langchain.chat_models import BaseChatModel
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.types import RunnableConfig  # type: ignore[attr-defined]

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
        checkpointer: BaseCheckpointSaver[Any] | None = None,
    ) -> None:
        self._max_attempts = max_attempts
        self._graph: Graph = build_graph(
            judge_llm=judge_llm,
            llm=llm,
            meal_repository=meal_repository,
            recipe_repository=recipe_repository,
            checkpointer=checkpointer,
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

    async def astream_updates(
        self,
        instruction: str | None,
        include_meal_context: bool = True,
        thread_id: str | None = None,
        resume: bool = False,
    ) -> AsyncIterator[tuple[str, RecipeGenerationState]]:
        """Stream graph node updates, yielding (node_name, state) per step.

        When thread_id is set, the graph runs with that checkpoint thread.
        When resume is True and thread_id is set, astream is called with None
        to resume from the latest checkpoint instead of a fresh input.
        """
        config: RunnableConfig = {}
        if thread_id is not None:
            config = {"configurable": {"thread_id": thread_id}}

        if resume and thread_id is not None:
            input_state: RecipeGenerationState | None = None
        else:
            input_state = {
                "instruction": instruction or "",
                "include_meal_context": include_meal_context,
                "attempts": 0,
                "max_attempts": self._max_attempts,
            }

        final_state: RecipeGenerationState = input_state or {}
        async for _mode, chunk in self._graph.astream(input_state, config=config, stream_mode="updates"):
            if isinstance(chunk, dict):
                for node_name, state_update in chunk.items():
                    if isinstance(state_update, dict):
                        final_state = {**final_state, **state_update}
                    yield node_name, final_state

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
