import os
from typing import Any

from src.config import (
    resolve_env_vars,
    resolve_env_vars_in_dict,
)


class TestEnvVarResolution:
    def test_resolve_simple_var(self) -> None:
        os.environ["TEST_VAR"] = "test_value"

        try:
            result = resolve_env_vars("Hello $TEST_VAR world")
            assert result == "Hello test_value world"
        finally:
            del os.environ["TEST_VAR"]

    def test_resolve_braced_var(self) -> None:
        os.environ["TEST_VAR"] = "test_value"

        try:
            result = resolve_env_vars("Hello ${TEST_VAR} world")
            assert result == "Hello test_value world"
        finally:
            del os.environ["TEST_VAR"]

    def test_resolve_missing_var(self) -> None:
        result = resolve_env_vars("Hello $MISSING_VAR world")
        assert result == "Hello $MISSING_VAR world"

    def test_resolve_in_dict(self) -> None:
        os.environ["API_KEY"] = "secret123"

        try:
            config: dict[str, Any] = {
                "ai": {
                    "api_key": "$API_KEY",
                    "model": "mistral-medium",
                }
            }
            result = resolve_env_vars_in_dict(config)
            assert result["ai"]["api_key"] == "secret123"
            assert result["ai"]["model"] == "mistral-medium"
        finally:
            del os.environ["API_KEY"]
