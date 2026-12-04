from collections.abc import Callable
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.language_models.chat_models import BaseChatModel

from src.config.prompt_loader import PromptLoader
from src.domain.ports.meal_repository import MealRepositoryPort
from src.domain.ports.recipe_repository import RecipeRepositoryPort
from src.use_cases.recipe_generator.models import GeneratedRecipe

type LLMMaker = Callable[..., MagicMock]


def make_generated_recipe() -> GeneratedRecipe:
    return GeneratedRecipe(
        title="Tomato pasta",
        summary="A simple tomato pasta",
        ingredients=["pasta", "tomato"],
        instructions=["Boil the pasta", "Add the sauce"],
        servings=2,
        prep_time="5 minutes",
        cook_time="15 minutes",
        difficulty="Easy",
    )


@pytest.fixture
def llm_factory() -> LLMMaker:
    def make_llm(response: Any = None, side_effect: Any = None) -> MagicMock:
        llm = MagicMock(spec=BaseChatModel)
        runnable = MagicMock()
        if side_effect is not None:
            runnable.ainvoke = AsyncMock(side_effect=side_effect)
        else:
            runnable.ainvoke = AsyncMock(return_value=response)
        llm.with_structured_output.return_value = runnable
        return llm

    return make_llm


@pytest.fixture
def prompt_loader() -> PromptLoader:
    return PromptLoader(config_path="config/local")


@pytest.fixture
def meal_repository() -> AsyncMock:
    repo = AsyncMock(spec=MealRepositoryPort)
    repo.get_meals_for_date_range.return_value = []
    return repo


@pytest.fixture
def recipe_repository() -> AsyncMock:
    return AsyncMock(spec=RecipeRepositoryPort)
