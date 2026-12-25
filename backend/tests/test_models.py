"""Using other OpenAI models than the usual ones."""

from types import SimpleNamespace

import httpx2 as httpx
import openai
import pytest
from nora import openai_client
from nora.openai_client import AssistantError, ask_model, check_models


@pytest.fixture(autouse=True)
def forget(monkeypatch):
    """What is learned about a model in one test must not reach the next."""
    monkeypatch.setattr(openai_client, "_refused", {})


def refusal(kind, status: int, param: str | None = None, code: str = "unsupported_parameter"):
    """An error as the OpenAI library raises it."""
    request = httpx.Request("POST", "https://example.test")
    body = {"message": "no", "param": param, "code": code}
    return kind("no", response=httpx.Response(status, request=request), body=body)


class OlderModel:
    """Refuses the newer options one at a time, as gpt-4.1 does."""

    def __init__(self):
        """Start with nothing recorded."""
        self.requests = []
        self.responses = SimpleNamespace(parse=self._parse)

    async def _parse(self, **request):
        """Refuse the first newer option it finds."""
        self.requests.append(request)
        for name, param in {"reasoning": "reasoning.effort", "text": "text.verbosity"}.items():
            if name in request:
                raise refusal(openai.BadRequestError, 400, param)
        if "prompt_cache_breakpoint" in str(request["input"]):
            raise refusal(
                openai.BadRequestError, 400, "prompt_cache_breakpoint", "invalid_parameter"
            )
        return SimpleNamespace(output_parsed="fine", usage=None)


ASK = {
    "model": "older",
    "input": [{"role": "user", "content": [{"text": "hi", "prompt_cache_breakpoint": {}}]}],
    "reasoning": {"effort": "low"},
    "text": {"verbosity": "low"},
    "store": False,
}


async def test_options_an_older_model_refuses_are_left_out(settings):
    """Swapping the model name must be enough. It is learned once, not on every question."""
    model = OlderModel()
    assert (await ask_model(model, settings, None, "answer", **ASK)).output_parsed == "fine"
    assert len(model.requests) == 4
    await ask_model(model, settings, None, "answer", **ASK)
    assert len(model.requests) == 5
    assert model.requests[-1]["store"] is False  # privacy options are never dropped
    assert "prompt_cache_breakpoint" in ASK["input"][0]["content"][0]  # the original is untouched


async def test_other_bad_requests_are_still_errors(settings):
    """Only options Nora can do without may be dropped."""

    async def parse(**_):
        """Refuse an option Nora can't do without."""
        raise refusal(openai.BadRequestError, 400, "store")

    client = SimpleNamespace(responses=SimpleNamespace(parse=parse))
    with pytest.raises(AssistantError):
        await ask_model(client, settings, None, "answer", **ASK)


async def test_a_model_the_key_cannot_use_is_named_at_the_start(settings):
    """Say which feature stops and which setting changes it."""

    async def retrieve(model):
        """One model is missing, and one can't be reached."""
        if model == settings.live_model:
            raise refusal(openai.NotFoundError, 404, code="model_not_found")
        if model == settings.live_backend_model:
            raise openai.APIConnectionError(request=httpx.Request("GET", "https://example.test"))

    client = SimpleNamespace(models=SimpleNamespace(retrieve=retrieve))
    [problem] = await check_models(client, settings)  # being offline says nothing about a model
    assert settings.live_model in problem
    assert "voice and camera" in problem
    assert "NORA_LIVE_MODEL" in problem
