from unittest.mock import AsyncMock

import pytest

from src.domain.exceptions import InvalidInstructionError, RecipeGenerationError
from src.use_cases.recipe_generator import RecipeGenerator
from src.use_cases.recipe_generator.models import InstructionValidationResult

from .conftest import LLMMaker, make_generated_recipe


class TestRecipeGenerator:
    @pytest.mark.asyncio
    async def test_should_return_recipe_entity_for_valid_instruction(
        self, llm_factory: LLMMaker, meal_repository: AsyncMock, recipe_repository: AsyncMock
    ) -> None:
        # Given
        generator = RecipeGenerator(
            judge_llm=llm_factory(response=InstructionValidationResult(status="valid")),
            llm=llm_factory(response=make_generated_recipe()),
            meal_repository=meal_repository,
            recipe_repository=recipe_repository,
            max_attempts=3,
        )

        # When
        recipe = await generator.generate_recipe("Make a pasta")

        # Then
        assert recipe.title == "Tomato pasta"
        assert recipe.ingredients == ["pasta", "tomato"]
        assert recipe.instructions == ["Boil the pasta", "Add the sauce"]
        assert recipe.servings == 2

    @pytest.mark.asyncio
    async def test_should_raise_invalid_instruction_error_when_instruction_rejected(
        self, llm_factory: LLMMaker, meal_repository: AsyncMock, recipe_repository: AsyncMock
    ) -> None:
        # Given
        generator = RecipeGenerator(
            judge_llm=llm_factory(response=InstructionValidationResult(status="invalid", reason="Not about food")),
            llm=llm_factory(response=make_generated_recipe()),
            meal_repository=meal_repository,
            recipe_repository=recipe_repository,
            max_attempts=3,
        )

        # When / Then
        with pytest.raises(InvalidInstructionError):
            await generator.generate_recipe("What is the weather?")

    @pytest.mark.asyncio
    async def test_should_raise_generation_error_after_max_attempts(
        self, llm_factory: LLMMaker, meal_repository: AsyncMock, recipe_repository: AsyncMock
    ) -> None:
        # Given
        generator = RecipeGenerator(
            judge_llm=llm_factory(response=InstructionValidationResult(status="valid")),
            llm=llm_factory(side_effect=RuntimeError("LLM down")),
            meal_repository=meal_repository,
            recipe_repository=recipe_repository,
            max_attempts=2,
        )

        # When / Then
        with pytest.raises(RecipeGenerationError, match="LLM down"):
            await generator.generate_recipe("Make a pasta")
