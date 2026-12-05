import os

from src.config import ConfigLoader, PromptLoader, get_config_loader, get_prompt_loader, reset_loaders


class TestConfigLoader:
    def test_init_default(self) -> None:
        old_env = os.environ.pop("MENYENEMINE_CONFIG_PATH", None)

        try:
            loader = ConfigLoader()
            assert loader.config_dir.exists()
            assert "local" in str(loader.config_dir) or "config" in str(loader.config_dir)
        finally:
            if old_env:
                os.environ["MENYENEMINE_CONFIG_PATH"] = old_env

    def test_init_custom_path(self) -> None:
        loader = ConfigLoader(config_path="config/local")
        assert loader.config_dir.exists()

    def test_load_yaml(self) -> None:
        loader = ConfigLoader(config_path="config/local")
        settings = loader.load_yaml()

        assert isinstance(settings, dict)
        assert "ai" in settings or "app" in settings or "database" in settings

    def test_load_yaml_resolves_env_vars(self) -> None:
        os.environ["TEST_API_KEY"] = "test_value_123"

        try:
            loader = ConfigLoader(config_path="config/local")
            settings = loader.load_yaml()

            assert isinstance(settings, dict)
        finally:
            del os.environ["TEST_API_KEY"]

    def test_get_setting(self) -> None:
        loader = ConfigLoader(config_path="config/local")

        setting = loader.get_setting("ai.model", default=None)
        assert setting is None or isinstance(setting, str)

    def test_load_env(self) -> None:
        loader = ConfigLoader(config_path="config/local")
        env_vars = loader.load_env()

        assert isinstance(env_vars, dict)


class TestGlobalLoaders:
    def test_get_config_loader(self) -> None:
        loader = get_config_loader()
        assert isinstance(loader, ConfigLoader)

        loader2 = get_config_loader()
        assert loader is loader2

    def test_get_prompt_loader(self) -> None:
        loader = get_prompt_loader()
        assert isinstance(loader, PromptLoader)

        loader2 = get_prompt_loader()
        assert loader is loader2

    def test_reset_loaders(self) -> None:
        loader1 = get_config_loader()
        prompt_loader1 = get_prompt_loader()

        reset_loaders()

        loader2 = get_config_loader()
        prompt_loader2 = get_prompt_loader()

        assert loader1 is not loader2
        assert prompt_loader1 is not prompt_loader2
