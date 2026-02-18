import httpx


class LLMError(RuntimeError):
    pass


async def ollama_generate(
    *,
    model: str,
    prompt: str,
    system: str,
    base_url: str = "http://localhost:11434",
    timeout_s: float = 120.0,
) -> str:
    payload = {
        "model": model,
        "prompt": prompt,
        "system": system,
        "stream": False,
    }

    try:
        async with httpx.AsyncClient(timeout=timeout_s) as client:
            resp = await client.post(f"{base_url}/api/generate", json=payload)
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:
        raise LLMError(str(exc)) from exc

    return (data.get("response") or "").strip()
