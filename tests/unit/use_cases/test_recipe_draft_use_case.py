from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.domain.entities.recipe import Recipe
from src.domain.entities.recipe_draft import RecipeDraft, RecipeDraftStatus
from src.domain.exceptions import InvalidInstructionError, RecipeGenerationError
from src.infra.repositories.recipe_draft_repository import RecipeDraftRepositoryImpl
from src.use_cases.recipe_draft_use_cases import RecipeDraftUseCases
from src.use_cases.recipe_generator import RecipeGenerator


def get_mock_generator() -> MagicMock:
    """Helper to get a mock recipe generator for tests."""
    return MagicMock(spec=RecipeGenerator)


class TestCreateGeneratingDraft:
    """Tests for create_generating_draft."""

    @pytest.mark.asyncio
    async def test_should_create_draft_with_generating_status(self) -> None:
        # Given
        mock_draft_repo = AsyncMock(spec=RecipeDraftRepositoryImpl)
        mock_draft_repo.create.return_value = RecipeDraft(
            id=1,
            user_instruction="Test instruction",
            status=RecipeDraftStatus.GENERATING,
            include_meal_context=True,
        )

        use_cases = RecipeDraftUseCases(
            draft_repository=mock_draft_repo,
            recipe_repository=AsyncMock(),
            recipe_generator=get_mock_generator(),
        )

        # When
        result = await use_cases.create_generating_draft("Test instruction", include_meal_context=True)

        # Then
        assert result.status == RecipeDraftStatus.GENERATING
        assert result.include_meal_context is True
        mock_draft_repo.create.assert_called_once()
        created = mock_draft_repo.create.call_args[0][0]
        assert created.status == RecipeDraftStatus.GENERATING
        assert created.include_meal_context is True


def _async_gen(items: list[tuple[str, dict[str, Any]]]) -> AsyncIterator[tuple[str, dict[str, Any]]]:
    async def gen() -> AsyncIterator[tuple[str, dict[str, Any]]]:
        for item in items:
            yield item

    return gen()


class TestRunGeneration:
    """Tests for run_generation background task logic."""

    @pytest.mark.asyncio
    async def test_should_set_draft_status_and_content_when_generation_succeeds(self) -> None:
        # Given
        from src.use_cases.recipe_generator.models import GeneratedRecipe

        mock_draft_repo = AsyncMock(spec=RecipeDraftRepositoryImpl)
        mock_generator = get_mock_generator()
        mock_recipe = GeneratedRecipe(
            title="Recipe 1",
            summary="A delicious summary for testing",
            ingredients=["ingredient 1"],
            instructions=["step 1"],
        )
        mock_generator.astream_updates = MagicMock(
            return_value=_async_gen([("generate_new_recipe", {"recipe": mock_recipe, "error": None})])
        )

        draft = RecipeDraft(
            id=1,
            user_instruction="Test instruction",
            status=RecipeDraftStatus.GENERATING,
            include_meal_context=True,
        )
        mock_draft_repo.get_by_id.return_value = draft

        progress_calls: list[tuple[int, str]] = []

        async def cb(did: int, step: str) -> None:
            progress_calls.append((did, step))

        use_cases = RecipeDraftUseCases(
            draft_repository=mock_draft_repo,
            recipe_repository=AsyncMock(),
            recipe_generator=mock_generator,
            progress_callback=cb,
        )

        # When
        await use_cases.run_generation(1)

        # Then
        mock_draft_repo.update.assert_called_once()
        updated = mock_draft_repo.update.call_args[0][0]
        assert updated.status == RecipeDraftStatus.DRAFT
        assert updated.error_message is None
        assert progress_calls == [(1, "generate_new_recipe")]

    @pytest.mark.asyncio
    async def test_should_set_failed_status_with_error_message_when_domain_exception(self) -> None:
        # Given
        mock_draft_repo = AsyncMock(spec=RecipeDraftRepositoryImpl)
        mock_generator = get_mock_generator()
        mock_generator.astream_updates = MagicMock(
            return_value=_async_gen(
                [
                    (
                        "validate_user_instruction",
                        {"error": InvalidInstructionError("Please enter a recipe instruction")},
                    ),
                ]
            )
        )

        draft = RecipeDraft(
            id=1,
            user_instruction="bogus",
            status=RecipeDraftStatus.GENERATING,
        )
        mock_draft_repo.get_by_id.return_value = draft

        use_cases = RecipeDraftUseCases(
            draft_repository=mock_draft_repo,
            recipe_repository=AsyncMock(),
            recipe_generator=mock_generator,
        )

        # When
        await use_cases.run_generation(1)

        # Then
        updated = mock_draft_repo.update.call_args[0][0]
        assert updated.status == RecipeDraftStatus.FAILED
        assert updated.error_message == "Please enter a recipe instruction"

    @pytest.mark.asyncio
    async def test_should_set_failed_status_when_unexpected_exception(self) -> None:
        # Given
        mock_draft_repo = AsyncMock(spec=RecipeDraftRepositoryImpl)
        mock_generator = get_mock_generator()
        mock_generator.astream_updates = MagicMock(
            return_value=_async_gen(
                [
                    ("generate_new_recipe", {"error": RecipeGenerationError("LLM unreachable")}),
                ]
            )
        )

        draft = RecipeDraft(id=1, user_instruction="Test", status=RecipeDraftStatus.GENERATING)
        mock_draft_repo.get_by_id.return_value = draft

        use_cases = RecipeDraftUseCases(
            draft_repository=mock_draft_repo,
            recipe_repository=AsyncMock(),
            recipe_generator=mock_generator,
        )

        # When
        await use_cases.run_generation(1)

        # Then
        updated = mock_draft_repo.update.call_args[0][0]
        assert updated.status == RecipeDraftStatus.FAILED
        assert updated.error_message == "LLM unreachable"

    @pytest.mark.asyncio
    async def test_should_do_nothing_when_draft_not_found(self) -> None:
        # Given
        mock_draft_repo = AsyncMock(spec=RecipeDraftRepositoryImpl)
        mock_draft_repo.get_by_id.return_value = None

        use_cases = RecipeDraftUseCases(
            draft_repository=mock_draft_repo,
            recipe_repository=AsyncMock(),
            recipe_generator=get_mock_generator(),
        )

        # When
        await use_cases.run_generation(999)

        # Then
        mock_draft_repo.update.assert_not_called()


class TestRecipeDraftUseCases:
    """Tests for Recipe Draft Use Cases."""

    @pytest.mark.asyncio
    async def test_should_get_draft_by_id(self) -> None:
        # Given
        mock_draft_repo = AsyncMock(spec=RecipeDraftRepositoryImpl)
        mock_recipe_repo = AsyncMock()

        mock_draft = RecipeDraft(
            id=1,
            user_instruction="Test instruction",
            generated_content={"title": "Test"},
            status=RecipeDraftStatus.DRAFT,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        mock_draft_repo.get_by_id.return_value = mock_draft

        use_cases = RecipeDraftUseCases(
            draft_repository=mock_draft_repo,
            recipe_repository=mock_recipe_repo,
            recipe_generator=get_mock_generator(),
        )

        # When
        result = await use_cases.get_draft(1)

        # Then
        assert result is not None
        assert result.id == 1
        mock_draft_repo.get_by_id.assert_called_once_with(1)

    @pytest.mark.asyncio
    async def test_should_return_none_when_draft_not_found(self) -> None:
        # Given
        mock_draft_repo = AsyncMock(spec=RecipeDraftRepositoryImpl)
        mock_recipe_repo = AsyncMock()

        mock_draft_repo.get_by_id.return_value = None

        use_cases = RecipeDraftUseCases(
            draft_repository=mock_draft_repo,
            recipe_repository=mock_recipe_repo,
            recipe_generator=get_mock_generator(),
        )

        # When
        result = await use_cases.get_draft(999)

        # Then
        assert result is None
        mock_draft_repo.get_by_id.assert_called_once_with(999)

    @pytest.mark.asyncio
    async def test_should_list_all_drafts(self) -> None:
        # Given
        mock_draft_repo = AsyncMock(spec=RecipeDraftRepositoryImpl)
        mock_recipe_repo = AsyncMock()

        mock_drafts = [
            RecipeDraft(
                id=1,
                user_instruction="Instruction 1",
                generated_content={},
                status=RecipeDraftStatus.DRAFT,
                created_at=datetime.now(),
                updated_at=datetime.now(),
            ),
            RecipeDraft(
                id=2,
                user_instruction="Instruction 2",
                generated_content={},
                status=RecipeDraftStatus.VALIDATED,
                created_at=datetime.now(),
                updated_at=datetime.now(),
            ),
        ]
        mock_draft_repo.list_all.return_value = mock_drafts
        mock_draft_repo.count_by_status.return_value = 2

        use_cases = RecipeDraftUseCases(
            draft_repository=mock_draft_repo,
            recipe_repository=mock_recipe_repo,
            recipe_generator=get_mock_generator(),
        )

        # When
        result = await use_cases.list_drafts()

        # Then
        assert len(result) == 2
        mock_draft_repo.list_all.assert_called_once_with(skip=0, limit=100, status=None)

    @pytest.mark.asyncio
    async def test_should_filter_drafts_by_status(self) -> None:
        # Given
        mock_draft_repo = AsyncMock(spec=RecipeDraftRepositoryImpl)
        mock_recipe_repo = AsyncMock()

        mock_draft = RecipeDraft(
            id=1,
            user_instruction="Test instruction",
            generated_content={},
            status=RecipeDraftStatus.DRAFT,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        mock_draft_repo.list_all.return_value = [mock_draft]
        mock_draft_repo.count_by_status.return_value = 1

        use_cases = RecipeDraftUseCases(
            draft_repository=mock_draft_repo,
            recipe_repository=mock_recipe_repo,
            recipe_generator=get_mock_generator(),
        )

        # When
        result = await use_cases.list_drafts(status=RecipeDraftStatus.DRAFT)

        # Then
        assert len(result) == 1
        mock_draft_repo.list_all.assert_called_once_with(skip=0, limit=100, status=RecipeDraftStatus.DRAFT)

    @pytest.mark.asyncio
    async def test_should_validate_draft_and_create_recipe(self) -> None:
        # Given
        mock_draft_repo = AsyncMock(spec=RecipeDraftRepositoryImpl)
        mock_recipe_repo = AsyncMock()

        mock_draft = RecipeDraft(
            id=1,
            user_instruction="Test instruction",
            generated_content=Recipe(
                title="Test Recipe",
                summary="Test summary",
                ingredients=["ingredient 1"],
                instructions=["step 1"],
                servings=4,
                prep_time="10 minutes",
                cook_time="20 minutes",
                difficulty="Medium",
            ),
            status=RecipeDraftStatus.DRAFT,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        mock_draft_repo.get_by_id.return_value = mock_draft

        mock_recipe = Recipe(
            id=100,
            title="Test Recipe",
            summary="Test summary",
            ingredients=["ingredient 1"],
            instructions=["step 1"],
            servings=4,
            prep_time="10 minutes",
            cook_time="20 minutes",
            difficulty="Medium",
        )
        mock_recipe_repo.create.return_value = mock_recipe

        mock_updated_draft = RecipeDraft(
            id=1,
            user_instruction="Test instruction",
            generated_content=mock_draft.generated_content,
            status=RecipeDraftStatus.VALIDATED,
            created_at=mock_draft.created_at,
            updated_at=datetime.now(),
            recipe_id=100,
        )
        mock_draft_repo.update.return_value = mock_updated_draft

        use_cases = RecipeDraftUseCases(
            draft_repository=mock_draft_repo,
            recipe_repository=mock_recipe_repo,
            recipe_generator=get_mock_generator(),
        )

        # When
        result = await use_cases.validate_draft(1)

        # Then
        assert result is not None
        assert result.id == 100
        assert result.title == "Test Recipe"
        mock_draft_repo.get_by_id.assert_called_once_with(1)
        mock_recipe_repo.create.assert_called_once()
        mock_draft_repo.update.assert_called_once()

    @pytest.mark.asyncio
    async def test_should_return_none_when_validating_nonexistent_draft(self) -> None:
        # Given
        mock_draft_repo = AsyncMock(spec=RecipeDraftRepositoryImpl)
        mock_recipe_repo = AsyncMock()

        mock_draft_repo.get_by_id.return_value = None

        use_cases = RecipeDraftUseCases(
            draft_repository=mock_draft_repo,
            recipe_repository=mock_recipe_repo,
            recipe_generator=get_mock_generator(),
        )

        # When
        result = await use_cases.validate_draft(999)

        # Then
        assert result is None
        mock_draft_repo.get_by_id.assert_called_once_with(999)
        mock_recipe_repo.create.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_reject_draft(self) -> None:
        # Given
        mock_draft_repo = AsyncMock(spec=RecipeDraftRepositoryImpl)
        mock_recipe_repo = AsyncMock()

        mock_draft = RecipeDraft(
            id=1,
            user_instruction="Test instruction",
            generated_content={},
            status=RecipeDraftStatus.DRAFT,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        mock_draft_repo.get_by_id.return_value = mock_draft

        mock_updated_draft = RecipeDraft(
            id=1,
            user_instruction="Test instruction",
            generated_content={},
            status=RecipeDraftStatus.REJECTED,
            created_at=mock_draft.created_at,
            updated_at=datetime.now(),
        )
        mock_draft_repo.update.return_value = mock_updated_draft

        use_cases = RecipeDraftUseCases(
            draft_repository=mock_draft_repo,
            recipe_repository=mock_recipe_repo,
            recipe_generator=get_mock_generator(),
        )

        # When
        result = await use_cases.reject_draft(1)

        # Then
        assert result is not None
        assert result.status == RecipeDraftStatus.REJECTED
        mock_draft_repo.get_by_id.assert_called_once_with(1)
        mock_draft_repo.update.assert_called_once()

    @pytest.mark.asyncio
    async def test_should_return_none_when_rejecting_nonexistent_draft(self) -> None:
        # Given
        mock_draft_repo = AsyncMock(spec=RecipeDraftRepositoryImpl)
        mock_recipe_repo = AsyncMock()

        mock_draft_repo.get_by_id.return_value = None

        use_cases = RecipeDraftUseCases(
            draft_repository=mock_draft_repo,
            recipe_repository=mock_recipe_repo,
            recipe_generator=get_mock_generator(),
        )

        # When
        result = await use_cases.reject_draft(999)

        # Then
        assert result is None
        mock_draft_repo.get_by_id.assert_called_once_with(999)

    @pytest.mark.asyncio
    async def test_should_delete_draft(self) -> None:
        # Given
        mock_draft_repo = AsyncMock(spec=RecipeDraftRepositoryImpl)
        mock_recipe_repo = AsyncMock()

        mock_draft_repo.delete.return_value = True

        use_cases = RecipeDraftUseCases(
            draft_repository=mock_draft_repo,
            recipe_repository=mock_recipe_repo,
            recipe_generator=get_mock_generator(),
        )

        # When
        result = await use_cases.delete_draft(1)

        # Then
        assert result is True
        mock_draft_repo.delete.assert_called_once_with(1)

    @pytest.mark.asyncio
    async def test_should_return_false_when_deleting_nonexistent_draft(self) -> None:
        # Given
        mock_draft_repo = AsyncMock(spec=RecipeDraftRepositoryImpl)
        mock_recipe_repo = AsyncMock()

        mock_draft_repo.delete.return_value = False

        use_cases = RecipeDraftUseCases(
            draft_repository=mock_draft_repo,
            recipe_repository=mock_recipe_repo,
            recipe_generator=get_mock_generator(),
        )

        # When
        result = await use_cases.delete_draft(999)

        # Then
        assert result is False
        mock_draft_repo.delete.assert_called_once_with(999)

    @pytest.mark.asyncio
    async def test_should_get_draft_stats(self) -> None:
        # Given
        mock_draft_repo = AsyncMock(spec=RecipeDraftRepositoryImpl)
        mock_recipe_repo = AsyncMock()

        mock_draft_repo.count_by_status.side_effect = [10, 5, 3, 2, 1, 0]

        use_cases = RecipeDraftUseCases(
            draft_repository=mock_draft_repo,
            recipe_repository=mock_recipe_repo,
            recipe_generator=get_mock_generator(),
        )

        # When
        stats = await use_cases.get_draft_stats()

        # Then
        assert stats["total"] == 10
        assert stats["draft"] == 5
        assert stats["validated"] == 3
        assert stats["rejected"] == 2
        assert stats["generating"] == 1
        assert stats["failed"] == 0
