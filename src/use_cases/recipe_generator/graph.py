from typing import Any

from langchain.chat_models import BaseChatModel
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.constants import END, START
from langgraph.graph.state import CompiledStateGraph, StateGraph

from ...config import get_prompt_loader
from ...domain.ports import MealRepositoryPort, RecipeRepositoryPort
from .nodes import GenerateNewRecipe, GetPreviousRecipes, ValidateUserInstruction
from .state import RecipeGenerationState

type Graph = CompiledStateGraph[RecipeGenerationState, None, RecipeGenerationState, RecipeGenerationState]


def build_graph(
    judge_llm: BaseChatModel,
    llm: BaseChatModel,
    meal_repository: MealRepositoryPort,
    recipe_repository: RecipeRepositoryPort,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
) -> Graph:
    prompt_loader = get_prompt_loader()

    validate_instruction = ValidateUserInstruction(llm=judge_llm, prompt_loader=prompt_loader)
    get_previous_recipes = GetPreviousRecipes(
        meal_repository=meal_repository,
        recipe_repository=recipe_repository,
    )
    generate_recipe = GenerateNewRecipe(llm=llm, prompt_loader=prompt_loader)

    builder = StateGraph(RecipeGenerationState)

    builder.add_node(validate_instruction.NAME, validate_instruction)
    builder.add_node(get_previous_recipes.NAME, get_previous_recipes)
    builder.add_node(generate_recipe.NAME, generate_recipe)

    builder.add_edge(START, validate_instruction.NAME)

    builder.add_conditional_edges(
        validate_instruction.NAME,
        validate_instruction.route_after_validation,
        [get_previous_recipes.NAME, generate_recipe.NAME, END],
    )

    builder.add_edge(get_previous_recipes.NAME, generate_recipe.NAME)

    builder.add_conditional_edges(
        generate_recipe.NAME,
        generate_recipe.should_retry,
        [generate_recipe.NAME, END],
    )

    return builder.compile(checkpointer=checkpointer)
