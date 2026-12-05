import pytest
from jinja2.exceptions import TemplateNotFound

from src.config import PromptLoader


class TestPromptLoader:
    def test_list_templates(self) -> None:
        # Given
        loader = PromptLoader()

        # When
        templates = loader.list_templates()

        # Then
        assert sorted(templates) == sorted(
            [
                "instruction_validation",
                "recipe_generation",
                "recipe_validation",
                "system",
            ]
        )

    def test_load_template(self) -> None:
        # Given
        loader = PromptLoader()

        # When
        template = loader.load("system")

        # Then
        assert template is not None
        assert template.name == "system.jinja"

    def test_render_template(self) -> None:
        # Given
        loader = PromptLoader()

        # When
        rendered_system = loader.render("system")
        rendered = loader.render("recipe_generation", instruction="Make a cake")

        # Then
        assert "expert chef" in rendered_system.lower()
        assert "Make a cake" in rendered
        assert "exactly ONE" in rendered

    def test_get_raw_template(self) -> None:
        # Given
        loader = PromptLoader()

        # When
        raw = loader.get_raw("system")

        # Then
        assert "expert chef" in raw.lower()
        assert "{%" in raw or "{{" in raw  # Should have Jinja syntax

    def test_template_not_found(self) -> None:
        # Given
        loader = PromptLoader()

        # Then / Then
        with pytest.raises(TemplateNotFound):
            loader.load("nonexistent")
