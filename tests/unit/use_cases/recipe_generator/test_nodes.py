from datetime import date
from unittest.mock import AsyncMock

import pytest
from langgraph.constants import END

from src.config.prompt_loader import PromptLoader
from src.domain.entities.meal import Meal, MealMoment
from src.domain.entities.recipe import Recipe
from src.domain.exceptions import InvalidInstructionError
from src.use_cases.recipe_generator.models import InstructionValidationResult
from src.use_cases.recipe_generator.nodes import GenerateNewRecipe, GetPreviousRecipes, ValidateUserInstruction

from .conftest import LLMMaker, make_generated_recipe


class TestValidateUserInstruction:
    @pytest.mark.asyncio
    async def test_should_return_empty_update_when_instruction_is_valid(
        self, llm_factory: LLMMaker, prompt_loader: PromptLoader
    ) -> None:
        # Given
        llm = llm_factory(response=InstructionValidationResult(status="valid"))
        node = ValidateUserInstruction(llm=llm, prompt_loader=prompt_loader)

        # When
        result = await node({"instruction": "Make a pasta"})

        # Then
        assert result == {}

    @pytest.mark.asyncio
    async def test_should_store_error_when_instruction_is_empty(
        self, llm_factory: LLMMaker, prompt_loader: PromptLoader
    ) -> None:
        # Given
        node = ValidateUserInstruction(llm=llm_factory(), prompt_loader=prompt_loader)

        # When
        result = await node({"instruction": "   "})

        # Then
        assert isinstance(result["error"], InvalidInstructionError)

    @pytest.mark.asyncio
    async def test_should_store_error_when_instruction_is_invalid(
        self, llm_factory: LLMMaker, prompt_loader: PromptLoader
    ) -> None:
        # Given
        llm = llm_factory(response=InstructionValidationResult(status="invalid", reason="Too vague"))
        node = ValidateUserInstruction(llm=llm, prompt_loader=prompt_loader)

        # When
        result = await node({"instruction": "Cook something"})

        # Then
        assert isinstance(result["error"], InvalidInstructionError)
        assert str(result["error"]).startswith("Your instruction is a bit vague")

    @pytest.mark.asyncio
    async def test_should_store_error_when_llm_call_fails(
        self, llm_factory: LLMMaker, prompt_loader: PromptLoader
    ) -> None:
        # Given
        llm = llm_factory(side_effect=RuntimeError("LLM down"))
        node = ValidateUserInstruction(llm=llm, prompt_loader=prompt_loader)

        # When
        result = await node({"instruction": "Make a pasta"})

        # Then
        assert isinstance(result["error"], InvalidInstructionError)
        assert "LLM down" in str(result["error"])

    def test_should_route_to_end_when_error_in_state(self, llm_factory: LLMMaker, prompt_loader: PromptLoader) -> None:
        # Given
        node = ValidateUserInstruction(llm=llm_factory(), prompt_loader=prompt_loader)

        # When / Then
        assert node.route_after_validation({"error": InvalidInstructionError("nope")}) == END

    def test_should_route_to_previous_recipes_when_valid_with_meal_context(
        self, llm_factory: LLMMaker, prompt_loader: PromptLoader
    ) -> None:
        # Given
        node = ValidateUserInstruction(llm=llm_factory(), prompt_loader=prompt_loader)

        # When / Then
        assert node.route_after_validation({"include_meal_context": True}) == GetPreviousRecipes.NAME

    def test_should_route_to_generate_when_valid_without_meal_context(
        self, llm_factory: LLMMaker, prompt_loader: PromptLoader
    ) -> None:
        # Given
        node = ValidateUserInstruction(llm=llm_factory(), prompt_loader=prompt_loader)

        # When / Then
        assert node.route_after_validation({"include_meal_context": False}) == GenerateNewRecipe.NAME


class TestGetPreviousRecipes:
    @pytest.mark.asyncio
    async def test_should_fetch_recipes_of_recent_meals(
        self, meal_repository: AsyncMock, recipe_repository: AsyncMock
    ) -> None:
        # Given
        meal = Meal(id=1, date=date.today(), moment=MealMoment.LUNCH, recipe_id=5)
        meal_repository.get_meals_for_date_range.return_value = [meal]
        recipe = Recipe(id=5, title="Soup")
        recipe_repository.get_by_ids.return_value = [recipe]
        node = GetPreviousRecipes(meal_repository=meal_repository, recipe_repository=recipe_repository)

        # When
        result = await node({})

        # Then
        assert result["recent_meals"] == [recipe]
        recipe_repository.get_by_ids.assert_called_once_with([5])

    @pytest.mark.asyncio
    async def test_should_return_empty_list_when_no_recent_meals(
        self, meal_repository: AsyncMock, recipe_repository: AsyncMock
    ) -> None:
        # Given
        recipe_repository.get_by_ids.return_value = []
        node = GetPreviousRecipes(meal_repository=meal_repository, recipe_repository=recipe_repository)

        # When
        result = await node({})

        # Then
        assert result["recent_meals"] == []
        recipe_repository.get_by_ids.assert_called_once_with([])


class TestGenerateNewRecipe:
    @pytest.mark.asyncio
    async def test_should_return_recipe_and_increment_attempts(
        self, llm_factory: LLMMaker, prompt_loader: PromptLoader
    ) -> None:
        # Given
        generated = make_generated_recipe()
        node = GenerateNewRecipe(llm=llm_factory(response=generated), prompt_loader=prompt_loader)

        # When
        result = await node({"instruction": "Make a pasta", "attempts": 0})

        # Then
        assert result["recipe"] == generated
        assert result["attempts"] == 1
        assert result["error"] is None

    @pytest.mark.asyncio
    async def test_should_store_error_when_llm_call_fails(
        self, llm_factory: LLMMaker, prompt_loader: PromptLoader
    ) -> None:
        # Given
        node = GenerateNewRecipe(llm=llm_factory(side_effect=RuntimeError("boom")), prompt_loader=prompt_loader)

        # When
        result = await node({"instruction": "Make a pasta", "attempts": 1, "max_attempts": 3})

        # Then
        assert result["recipe"] is None
        assert result["attempts"] == 2
        assert isinstance(result["error"], RuntimeError)

    def test_should_retry_when_error_and_attempts_left(
        self, llm_factory: LLMMaker, prompt_loader: PromptLoader
    ) -> None:
        # Given
        node = GenerateNewRecipe(llm=llm_factory(), prompt_loader=prompt_loader)

        # When / Then
        assert (
            node.should_retry({"error": RuntimeError("boom"), "attempts": 1, "max_attempts": 3})
            == GenerateNewRecipe.NAME
        )

    def test_should_end_when_no_error(self, llm_factory: LLMMaker, prompt_loader: PromptLoader) -> None:
        # Given
        node = GenerateNewRecipe(llm=llm_factory(), prompt_loader=prompt_loader)

        # When / Then
        assert node.should_retry({"attempts": 1, "max_attempts": 3}) == END

    def test_should_end_when_attempts_exhausted(self, llm_factory: LLMMaker, prompt_loader: PromptLoader) -> None:
        # Given
        node = GenerateNewRecipe(llm=llm_factory(), prompt_loader=prompt_loader)

        # When / Then
        assert node.should_retry({"error": RuntimeError("boom"), "attempts": 3, "max_attempts": 3}) == END
