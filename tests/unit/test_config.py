import pytest
from pydantic import ValidationError

from app.config import Settings


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for key in ("AIOPS_APP_NAME", "AIOPS_ENVIRONMENT", "AIOPS_LOG_LEVEL"):
        monkeypatch.delenv(key, raising=False)


def test_defaults_need_no_external_configuration():
    settings = Settings(_env_file=None)
    assert settings.app_name == "aiops-agent"
    assert settings.environment == "local"
    assert settings.log_level == "WARNING"


def test_environment_overrides_dotenv(monkeypatch, tmp_path):
    dotenv = tmp_path / ".env"
    dotenv.write_text("AIOPS_LOG_LEVEL=WARNING\nAIOPS_APP_NAME=from-file\n")
    monkeypatch.setenv("AIOPS_LOG_LEVEL", "DEBUG")
    settings = Settings(_env_file=dotenv)
    assert settings.log_level == "DEBUG"
    assert settings.app_name == "from-file"


@pytest.mark.parametrize(
    "overrides", [{"log_level": "TRACE"}, {"environment": "unknown"}, {"app_name": ""}]
)
def test_invalid_settings_fail_fast(overrides):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **overrides)
