import json
from types import SimpleNamespace

from google import genai
from google.genai import types
from PIL import Image

from sofia.gemini import GeminiProvider


def test_visual_verification_sends_image_and_parses_strict_result(monkeypatch, tmp_path):
    screenshot = tmp_path / "both-monitors.png"
    Image.new("RGB", (4, 3), "white").save(screenshot)
    calls = []

    class FakeModels:
        def generate_content(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(text=json.dumps({
                "step_succeeded": True,
                "goal_complete": True,
                "blocked": False,
                "user_message": "Listo, encontré resultados.",
                "next_action": None,
            }))

    class FakeClient:
        def __init__(self, api_key):
            self.models = FakeModels()

    monkeypatch.setattr(genai, "Client", FakeClient)
    provider = GeminiProvider(api_key="test-key", model="test-vision-model")

    result = provider.verify_step(
        "Busca teclados en Mercado Libre",
        {"tool": "keyboard_type", "arguments": {"text": "teclados"}},
        {"ok": True},
        [],
        str(screenshot),
    )

    assert result["goal_complete"] is True
    assert calls[0]["model"] == "test-vision-model"
    assert isinstance(calls[0]["contents"][1], types.Part)


def test_plan_accepts_wrapped_json_and_normalizes_steps(monkeypatch):
    calls = []

    class FakeModels:
        def generate_content(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(text="""```json
{"plan":{"description":"Abrir Firefox","tool":"open_application","arguments":{"application":"firefox"}},"message":"","final":false}
```""")

    class FakeClient:
        def __init__(self, api_key):
            self.models = FakeModels()

    monkeypatch.setattr(genai, "Client", FakeClient)
    provider = GeminiProvider(api_key="test-key", model="missing-model")

    result = provider.plan("Abre Firefox", {"previous_actions": []})

    assert result["plan"] == [{
        "description": "Abrir Firefox",
        "tool": "open_application",
        "arguments": {"application": "firefox"},
        "id": None,
    }]
    assert calls[0]["model"] == "missing-model"
