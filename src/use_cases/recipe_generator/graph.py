from typing import Literal

from langchain.chat_models import BaseChatModel
from langgraph.constants import END, START
from langgraph.errors import NodeError
from langgraph.graph.state import CompiledStateGraph, StateGraph
from langgraph.types import Checkpointer, Command

from ...config import get_prompt_loader
from ...domain.exceptions import DomainException
from ...domain.ports import MealRepositoryPort, RecipeRepositoryPort
from .nodes import GenerateNewRecipe, GetPreviousRecipes, ValidateUserInstruction
from .state import RecipeGenerationState

type Graph = CompiledStateGraph[RecipeGenerationState, None, RecipeGenerationState, RecipeGenerationState]


def _error_handler(stat: RecipeGenerationState, error: NodeError) -> Command[Literal[END]]:  # type: ignore[reportReturnType, reportInvalidTypeForm]
    err = error.error
    if isinstance(err, DomainException):
        return Command(goto=END, update={"error": err})


def build_graph(
    judge_llm: BaseChatModel,
    llm: BaseChatModel,
    meal_repository: MealRepositoryPort,
    recipe_repository: RecipeRepositoryPort,
    max_attempts: int = 3,
    checkpointer: Checkpointer = None,
) -> Graph:
    prompt_loader = get_prompt_loader()

    builder = StateGraph(RecipeGenerationState)

    validate_instruction = ValidateUserInstruction(
        llm=judge_llm,
        prompt_loader=prompt_loader,
    )

    get_passed_recipes = GetPreviousRecipes(
        meal_repository=meal_repository,
        recipe_repository=recipe_repository,
    )

    generate_recipe = GenerateNewRecipe(
        llm=llm,
        prompt_loader=prompt_loader,
    )

    builder.add_node(validate_instruction.NAME, validate_instruction)  # type: ignore[reportUnknownMemberType]
    builder.add_node(get_passed_recipes.NAME, get_passed_recipes)  # type: ignore[reportUnknownMemberType]
    builder.add_node(generate_recipe.NAME, generate_recipe)  # type: ignore[reportUnknownMemberType]

    builder.add_edge(START, validate_instruction.NAME)

    builder.add_conditional_edges(
        validate_instruction.NAME,
        validate_instruction.is_valid,
        [get_passed_recipes.NAME, END],
    )

    builder.add_edge(get_passed_recipes.NAME, generate_recipe.NAME)
    builder.add_edge(generate_recipe.NAME, END)

    return builder.compile(checkpointer)  # pyright: ignore[reportUnknownMemberType]


# class RecipeGraphGenerator:
#     def __init__(
#         self,
#         judge_llm: BaseChatModel,
#         llm: BaseChatModel,
#         meal_repository: MealRepositoryPort,
#         recipe_repository: RecipeRepositoryPort,
#         max_attempts: int = 3,
#     ) -> None:
#         self._judge_llm = judge_llm
#         self._llm = llm
#         self._max_attempts = max_attempts
#         self._meal_repository = meal_repository
#         self._recipe_repository = recipe_repository

#         self._prompt_loader = get_prompt_loader()

#         self._graph = self._build_graph()

#     def _build_graph(self) -> Graph:
#         builder = StateGraph(RecipeGenerationState)

#         validate_instruction = ValidateUserInstruction(
#             llm=self._judge_llm,
#             prompt_loader=self._prompt_loader,
#         )

#         get_passed_recipes = GetPreviousRecipes(
#             meal_repository=self._meal_repository,
#             recipe_repository=self._recipe_repository,
#         )

#         generate_recipe = GenerateNewRecipe(
#             llm=self._llm,
#             prompt_loader=self._prompt_loader,
#         )

#         builder.add_node(validate_instruction.NAME, validate_instruction)  # type: ignore[reportUnknownMemberType]
#         builder.add_node(get_passed_recipes.NAME, get_passed_recipes)  # type: ignore[reportUnknownMemberType]
#         builder.add_node(generate_recipe.NAME, generate_recipe)  # type: ignore[reportUnknownMemberType]

#         builder.add_edge(START, validate_instruction.NAME)

#         builder.add_conditional_edges(
#             validate_instruction.NAME,
#             validate_instruction.is_valid,
#             [get_passed_recipes.NAME, END],
#         )

#         builder.add_edge(get_passed_recipes.NAME, generate_recipe.NAME)
#         builder.add_edge(generate_recipe.NAME, END)

#         return builder.compile()
