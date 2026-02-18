import os
import pytest

from app.llm import ollama_generate, LLMError


@pytest.mark.skipif(os.getenv("RUN_OLLAMA_TESTS") != "1", reason="Set RUN_OLLAMA_TESTS=1")
@pytest.mark.asyncio
async def test_ollama_generate_smoke():
    model = os.getenv("OLLAMA_MODEL", "llama3.1:8b")
    base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    try:
        out = await ollama_generate(
            model=model,
            prompt="Скажи слово OK.",
            system="Ответь одним словом: OK",
            base_url=base_url,
            timeout_s=30.0,
        )
    except LLMError as exc:
        pytest.fail(f"OLLAMA error: {exc}")

    assert isinstance(out, str)
    assert out
