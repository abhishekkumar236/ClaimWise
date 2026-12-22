import pytest
from pydantic import SecretStr, ValidationError

from claimwise.core.config import ChatProvider, Settings


@pytest.mark.parametrize("name", ["Asia/Kolkatta", "../etc/passwd", ""])
def test_an_unknown_business_timezone_stops_the_app_at_startup(name: str) -> None:
    with pytest.raises(ValidationError, match="unknown time zone"):
        Settings(business_timezone=name)


def test_gemini_without_its_key_stops_the_app_at_startup() -> None:
    with pytest.raises(ValidationError, match="GEMINI_API_KEY is needed when CHAT_PROVIDER is gemini"):
        Settings(chat_provider=ChatProvider.GEMINI, gemini_api_key=None)


def test_openrouter_needs_no_gemini_key() -> None:
    settings = Settings(chat_provider=ChatProvider.OPENROUTER, gemini_api_key=None, openrouter_api_key="or-test-key")
    assert settings.chat_api_key() == "or-test-key"


def test_the_chat_key_is_the_providers_own() -> None:
    settings = Settings(
        chat_provider=ChatProvider.GEMINI, gemini_api_key=SecretStr("gemini-test-key"), openrouter_api_key="or-test-key"
    )
    assert settings.chat_api_key() == "gemini-test-key"
    assert "gemini-test-key" not in repr(settings)  # SecretStr: never printed with the settings


def test_an_unknown_chat_provider_stops_the_app_at_startup() -> None:
    with pytest.raises(ValidationError, match="chat_provider"):
        Settings(chat_provider="anthropic")


def test_the_answer_settings_have_the_designed_defaults() -> None:
    settings = Settings()
    assert settings.answer_enabled is True
    assert settings.answer_timeout_seconds == 30
    assert settings.answer_max_tokens == 1000
    assert settings.answer_context_tokens == 12_000
    assert settings.max_previous_questions == 3


def test_answer_settings_out_of_range_stop_the_app_at_startup() -> None:
    with pytest.raises(ValidationError, match="answer_timeout_seconds"):
        Settings(answer_timeout_seconds=0)
    with pytest.raises(ValidationError, match="answer_max_tokens"):
        Settings(answer_max_tokens=50)
    with pytest.raises(ValidationError, match="answer_context_tokens"):
        Settings(answer_context_tokens=10)
    with pytest.raises(ValidationError, match="max_previous_questions"):
        Settings(max_previous_questions=6)
