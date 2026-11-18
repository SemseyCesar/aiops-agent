import pytest
from pydantic import ValidationError
from yaml import YAMLError

from app.config import Settings


def test_defaults_need_no_external_configuration():
    settings = Settings()
    assert settings.app.name == "aiops-agent"
    assert settings.logging.level == "WARNING"
    assert settings.server.port == 8000
    assert settings.investigator.model.model_name is None
    assert settings.investigator.model.model_provider is None
    assert settings.investigator.model.base_url is None


def test_nested_yaml_configuration(tmp_path):
    config = tmp_path / "config.yaml"
    config.write_text(
        "app:\n  name: custom-agent\n  environment: production\n"
        "  allowed_namespaces: [sandbox, monitoring]\n"
        "logging:\n  level: DEBUG\n"
        "server:\n  port: 9000\n"
        "investigator:\n"
        "  model:\n"
        "    model_name: qwen3.5:4b\n"
        "    model_provider: ollama\n"
        "    base_url: http://localhost:11434\n"
        "  limits:\n    max_model_calls: 3\n    timeout_seconds: 12.5\n"
    )
    settings = Settings.from_yaml(config)
    assert settings.app.name == "custom-agent"
    assert settings.app.environment == "production"
    assert settings.logging.level == "DEBUG"
    assert settings.server.port == 9000
    assert settings.server.host == "0.0.0.0"
    assert settings.app.allowed_namespaces == {"sandbox", "monitoring"}
    assert settings.investigator.limits.max_model_calls == 3
    assert settings.investigator.limits.timeout_seconds == 12.5
    assert settings.investigator.model.model_name == "qwen3.5:4b"
    assert settings.investigator.model.model_provider == "ollama"
    assert settings.investigator.model.base_url == "http://localhost:11434"


@pytest.mark.parametrize("content", [
    "logging: {level: TRACE}",
    "app: {environment: unknown}",
    "app: {name: ''}",
    "server: {port: 70000}",
    "investigator: {limits: {max_model_calls: 0}}",
    "investigator: {limits: {max_model_calls: 1}}",
    "investigator: {model: {model_name: ''}}",
    "investigator: {model: {model_provider: ''}}",
    "investigator: {model: {base_url: ''}}",
    "investigator: {model: {unknown: true}}",
    "server: {prot: 8000}",
    "unknown: true",
    "- not-a-mapping",
])
def test_invalid_yaml_settings_fail_fast(tmp_path, content):
    config = tmp_path / "config.yaml"
    config.write_text(content)
    with pytest.raises(ValidationError):
        Settings.from_yaml(config)


def test_missing_config_fails_fast(tmp_path):
    with pytest.raises(FileNotFoundError):
        Settings.from_yaml(tmp_path / "missing.yaml")


def test_malformed_yaml_fails_fast(tmp_path):
    config = tmp_path / "config.yaml"
    config.write_text("server: [")
    with pytest.raises(YAMLError):
        Settings.from_yaml(config)


def test_empty_yaml_uses_defaults(tmp_path):
    config = tmp_path / "config.yaml"
    config.write_text("")
    assert Settings.from_yaml(config) == Settings()


def test_environment_does_not_override_yaml(tmp_path, monkeypatch):
    config = tmp_path / "config.yaml"
    config.write_text("logging: {level: INFO}")
    monkeypatch.setenv("AIOPS_LOG_LEVEL", "DEBUG")
    assert Settings.from_yaml(config).logging.level == "INFO"
