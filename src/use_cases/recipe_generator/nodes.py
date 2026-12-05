from datetime import date, timedelta
from typing import Protocol

from langchain.chat_models import BaseChatModel
from langchain.messages import HumanMessage, SystemMessage
from langchain_core.messages.base import BaseMessage
from langgraph.constants import END

from ...config.prompt_loader import PromptLoader
from ...domain.exceptions import InvalidInstructionError
from ...domain.ports import MealRepositoryPort, RecipeRepositoryPort
from .models import GeneratedRecipe, InstructionValidationResult
from .state import RecipeGenerationState


class Node(Protocol):
    NAME: str

    async def __call__(self, state: RecipeGenerationState) -> RecipeGenerationState: ...


class GetPreviousRecipes:
    NAME = "get_previous_recipes"

    def __init__(
        self,
        meal_repository: MealRepositoryPort,
        recipe_repository: RecipeRepositoryPort,
        nb_days: int = 7,
    ) -> None:
        self._meal_repository = meal_repository
        self._recipe_repository = recipe_repository
        self._nb_days = nb_days

    async def __call__(self, state: RecipeGenerationState) -> RecipeGenerationState:
        end_date = date.today()
        start_date = end_date - timedelta(days=self._nb_days)
        meals = await self._meal_repository.get_meals_for_date_range(start_date, end_date, unique_recipes=True)

        # Sequential: all lookups share one request-scoped session (asyncpg forbids concurrent use).
        recipes = [await self._recipe_repository.get_by_id(meal.recipe_id) for meal in meals if meal.recipe_id]

        return {
            "recent_meals": [r for r in recipes if r],
        }


class ValidateUserInstruction:
    NAME = "validate_user_instruction"

    def __init__(self, llm: BaseChatModel, prompt_loader: PromptLoader, strict_mode: bool = False) -> None:
        self._strict_mode = strict_mode
        self._llm = llm
        self._instruction_validation_template = prompt_loader.load("instruction_validation")

    async def __call__(self, state: RecipeGenerationState) -> RecipeGenerationState:
        instruction = state.get("instruction", "")

        if not instruction.strip():
            return {"error": InvalidInstructionError("Please enter a recipe instruction")}

        validation_prompt = self._instruction_validation_template.render(
            instruction=instruction,
            strict_mode=self._strict_mode,
        )

        messages: list[BaseMessage] = [
            SystemMessage(content="You are a strict recipe instruction validator."),
            HumanMessage(content=validation_prompt),
        ]

        try:
            llm_with_structured_output = self._llm.with_structured_output(InstructionValidationResult)
            validation_result = await llm_with_structured_output.ainvoke(messages)
        except Exception as e:
            return {"error": InvalidInstructionError(f"Failed to validate instruction: {e}")}

        if not isinstance(validation_result, InstructionValidationResult):
            return {"error": InvalidInstructionError("Invalid response from validation service. Please try again.")}

        if validation_result.status.lower() == "valid":
            return {}

        reason = validation_result.reason or "Invalid instruction"
        return {"error": InvalidInstructionError(self._invalid_reason_message(reason))}

    def route_after_validation(self, state: RecipeGenerationState) -> str:
        if state.get("error") is not None:
            return END
        if state.get("include_meal_context", True):
            return GetPreviousRecipes.NAME
        return GenerateNewRecipe.NAME

    def _invalid_reason_message(self, reason: str) -> str:
        if "vague" in reason.lower() or "not specific" in reason.lower():
            return (
                "Your instruction is a bit vague. Try adding more details like: "
                "'Make a quick vegetarian pasta with tomatoes and basil' or "
                "'Create a spicy Thai curry with chicken and coconut milk'"
            )
        if "not about" in reason.lower() or "not recipe" in reason.lower():
            return "Please enter a recipe instruction. For example: 'Make a chocolate cake' or 'Create a healthy salad'"
        return reason


class GenerateNewRecipe:
    NAME = "generate_new_recipe"

    def __init__(self, llm: BaseChatModel, prompt_loader: PromptLoader) -> None:
        self._llm = llm
        self._system_template = prompt_loader.load("system")
        self._generation_template = prompt_loader.load("recipe_generation")

    async def __call__(self, state: RecipeGenerationState) -> RecipeGenerationState:
        attempts = state.get("attempts", 0) + 1

        try:
            system_prompt = self._system_template.render()
            generation_prompt = self._generation_template.render(
                instruction=state.get("instruction", ""),
                recent_meals=state.get("recent_meals") or [],
            )

            messages: list[BaseMessage] = [
                SystemMessage(content=system_prompt),
                HumanMessage(content=generation_prompt),
            ]

            llm_with_structured_output = self._llm.with_structured_output(GeneratedRecipe)
            recipe = await llm_with_structured_output.ainvoke(messages)

            if not isinstance(recipe, GeneratedRecipe):
                raise ValueError("Invalid response from generation service")

            return {"recipe": recipe, "attempts": attempts, "error": None}
        except Exception as e:
            return {"recipe": None, "attempts": attempts, "error": e}

    def should_retry(self, state: RecipeGenerationState) -> str:
        if state.get("error") is None:
            return END
        if state.get("attempts", 0) < state.get("max_attempts", 3):
            return self.NAME
        return END
