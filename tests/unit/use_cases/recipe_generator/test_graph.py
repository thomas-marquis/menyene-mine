from unittest.mock import AsyncMock, MagicMock

import pytest

from src.domain.exceptions import InvalidInstructionError
from src.use_cases.recipe_generator.graph import build_graph
from src.use_cases.recipe_generator.models import InstructionValidationResult

from .conftest import LLMMaker, make_generated_recipe


@pytest.fixture
def valid_judge_llm(llm_factory: LLMMaker) -> MagicMock:
    return llm_factory(response=InstructionValidationResult(status="valid"))


class TestBuildGraph:
    @pytest.mark.asyncio
    async def test_should_generate_recipe_for_valid_instruction(
        self,
        llm_factory: LLMMaker,
        valid_judge_llm: MagicMock,
        meal_repository: AsyncMock,
        recipe_repository: AsyncMock,
    ) -> None:
        # Given
        llm = llm_factory(response=make_generated_recipe())
        graph = build_graph(
            judge_llm=valid_judge_llm, llm=llm, meal_repository=meal_repository, recipe_repository=recipe_repository
        )

        # When
        final_state = await graph.ainvoke(
            {"instruction": "Make a pasta", "include_meal_context": True, "attempts": 0, "max_attempts": 3}
        )

        # Then
        assert final_state["recipe"] is not None
        assert final_state["error"] is None
        assert final_state["attempts"] == 1
        meal_repository.get_meals_for_date_range.assert_called_once()

    @pytest.mark.asyncio
    async def test_should_end_with_error_for_invalid_instruction(
        self, llm_factory: LLMMaker, meal_repository: AsyncMock, recipe_repository: AsyncMock
    ) -> None:
        # Given
        judge_llm = llm_factory(response=InstructionValidationResult(status="invalid", reason="Not about food"))
        llm = llm_factory(response=make_generated_recipe())
        graph = build_graph(
            judge_llm=judge_llm, llm=llm, meal_repository=meal_repository, recipe_repository=recipe_repository
        )

        # When
        final_state = await graph.ainvoke(
            {"instruction": "What is the weather?", "include_meal_context": True, "attempts": 0, "max_attempts": 3}
        )

        # Then
        assert isinstance(final_state["error"], InvalidInstructionError)
        assert final_state.get("recipe") is None
        assert final_state["attempts"] == 0
        meal_repository.get_meals_for_date_range.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_skip_meal_context_when_disabled(
        self,
        llm_factory: LLMMaker,
        valid_judge_llm: MagicMock,
        meal_repository: AsyncMock,
        recipe_repository: AsyncMock,
    ) -> None:
        # Given
        llm = llm_factory(response=make_generated_recipe())
        graph = build_graph(
            judge_llm=valid_judge_llm, llm=llm, meal_repository=meal_repository, recipe_repository=recipe_repository
        )

        # When
        final_state = await graph.ainvoke(
            {"instruction": "Make a pasta", "include_meal_context": False, "attempts": 0, "max_attempts": 3}
        )

        # Then
        assert final_state["recipe"] is not None
        assert final_state["error"] is None
        meal_repository.get_meals_for_date_range.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_retry_generation_until_success(
        self,
        llm_factory: LLMMaker,
        valid_judge_llm: MagicMock,
        meal_repository: AsyncMock,
        recipe_repository: AsyncMock,
    ) -> None:
        # Given
        llm = llm_factory(side_effect=[RuntimeError("boom"), make_generated_recipe()])
        graph = build_graph(
            judge_llm=valid_judge_llm, llm=llm, meal_repository=meal_repository, recipe_repository=recipe_repository
        )

        # When
        final_state = await graph.ainvoke(
            {"instruction": "Make a pasta", "include_meal_context": True, "attempts": 0, "max_attempts": 3}
        )

        # Then
        assert final_state["recipe"] is not None
        assert final_state["error"] is None
        assert final_state["attempts"] == 2

    @pytest.mark.asyncio
    async def test_should_stop_after_max_attempts(
        self,
        llm_factory: LLMMaker,
        valid_judge_llm: MagicMock,
        meal_repository: AsyncMock,
        recipe_repository: AsyncMock,
    ) -> None:
        # Given
        llm = llm_factory(side_effect=RuntimeError("boom"))
        graph = build_graph(
            judge_llm=valid_judge_llm, llm=llm, meal_repository=meal_repository, recipe_repository=recipe_repository
        )

        # When
        final_state = await graph.ainvoke(
            {"instruction": "Make a pasta", "include_meal_context": True, "attempts": 0, "max_attempts": 2}
        )

        # Then
        assert final_state["recipe"] is None
        assert isinstance(final_state["error"], RuntimeError)
        assert final_state["attempts"] == 2
