import os
from typing import Any

import pytest

from config import get_config_path
from src.config import (
    reset_loaders,
)


@pytest.fixture(autouse=True)
def reset_config() -> Any:
    """Reset config loaders before each test."""
    reset_loaders()
    yield


class TestConfigPaths:
    """Tests for config path utilities."""

    def test_default_config_path(self) -> None:
        """Test that default config path is config/local."""
        # Unset the environment variable
        old_env = os.environ.pop("MENYENEMINE_CONFIG_PATH", None)

        try:
            config_path = get_config_path()
            assert str(config_path).endswith("config/local")
        finally:
            if old_env:
                os.environ["MENYENEMINE_CONFIG_PATH"] = old_env

    def test_custom_config_path_env_var(self) -> None:
        """Test that MENYENEMINE_CONFIG_PATH environment variable is respected."""
        os.environ["MENYENEMINE_CONFIG_PATH"] = "/custom/path"

        try:
            config_path = get_config_path()
            assert str(config_path) == "/custom/path"
        finally:
            del os.environ["MENYENEMINE_CONFIG_PATH"]

    def test_relative_config_path(self) -> None:
        """Test that relative config paths are resolved correctly."""
        os.environ["MENYENEMINE_CONFIG_PATH"] = "custom/config"

        try:
            config_path = get_config_path()
            # Should be resolved relative to project root
            assert "custom/config" in str(config_path)
        finally:
            del os.environ["MENYENEMINE_CONFIG_PATH"]
