import asyncio
from datetime import date, timedelta

from langchain.chat_models import BaseChatModel
from langchain.messages import HumanMessage, SystemMessage
from langchain_core.messages.base import BaseMessage
from langgraph.constants import END
from langgraph.errors import NodeError

from ...config.prompt_loader import PromptLoader
from ...domain.exceptions import InvalidInstructionError
from ...domain.ports import MealRepositoryPort, RecipeRepositoryPort
from .models import GeneratedRecipe, InstructionValidationResult
from .state import RecipeGenerationState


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

        coros = [self._recipe_repository.get_by_id(meal.recipe_id) for meal in meals if meal.recipe_id]
        recipes = await asyncio.gather(*coros)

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
            raise InvalidInstructionError("Please enter a recipe instruction")

        validation_prompt = self._instruction_validation_template.render(
            instruction=instruction,
            strict_mode=self._strict_mode,
        )

        messages: list[BaseMessage] = [
            SystemMessage(content="You are a strict recipe instruction validator."),
            HumanMessage(content=validation_prompt),
        ]

        llm_with_structured_output = self._llm.with_structured_output(InstructionValidationResult)

        try:
            response = await llm_with_structured_output.ainvoke(messages)
            validation_result: InstructionValidationResult = response  # type: ignore[assignment]

            if not hasattr(validation_result, "status"):
                raise InvalidInstructionError("Invalid response from validation service. Please try again.")

            if validation_result.status.lower() == "valid":
                return {}
            else:
                reason = validation_result.reason or "Invalid instruction"
                if "vague" in reason.lower() or "not specific" in reason.lower():
                    raise InvalidInstructionError(
                        "Your instruction is a bit vague. Try adding more details like: "
                        "'Make a quick vegetarian pasta with tomatoes and basil' or "
                        "'Create a spicy Thai curry with chicken and coconut milk'"
                    )
                elif "not about" in reason.lower() or "not recipe" in reason.lower():
                    raise InvalidInstructionError(
                        "Please enter a recipe instruction. For example: "
                        "'Make a chocolate cake' or 'Create a healthy salad'"
                    )
                else:
                    raise InvalidInstructionError(reason)
        except Exception as e:
            raise InvalidInstructionError(f"Failed to validate instruction: {str(e)}") from None

    def is_valid(self, state: RecipeGenerationState, error: NodeError) -> str:
        if isinstance(error.error, InvalidInstructionError):
            return END
        return GetPreviousRecipes.NAME


class GenerateNewRecipe:
    NAME = "generate_new_recipe"

    def __init__(self, llm: BaseChatModel, prompt_loader: PromptLoader) -> None:
        self._llm = llm
        self._system_template = prompt_loader.load("system")
        self._generation_template = prompt_loader.load("recipe_generation")

    async def __call__(self, state: RecipeGenerationState) -> RecipeGenerationState:
        try:
            system_prompt = self._system_template.render()
            generation_prompt = self._generation_template.render(
                instruction=state.instruction,
                recent_meals=state.recent_meals or [],
            )

            messages: list[BaseMessage] = [
                SystemMessage(content=system_prompt),
                HumanMessage(content=generation_prompt),
            ]

            llm_with_structured_output = self._llm.with_structured_output(GeneratedRecipe)

            response = await llm_with_structured_output.ainvoke(messages)
            recipe: GeneratedRecipe = response  # type: ignore[assignment]

            return RecipeGenerationState(
                instruction=state.instruction,
                recent_meals=state.recent_meals,
                attempts=state.attempts + 1,
                max_attempts=state.max_attempts,
                error=None,
                recipe=recipe,
            )
        except Exception as e:
            return RecipeGenerationState(
                instruction=state.instruction,
                recent_meals=state.recent_meals,
                attempts=state.attempts + 1,
                max_attempts=state.max_attempts,
                error=str(e),
                recipe=None,
            )
