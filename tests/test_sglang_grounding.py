"""Unit tests for Piccolo SGLang point/box grounding on /v1/systemone."""

from __future__ import annotations

import asyncio
import base64
import json
import sys
import types
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[1]
CHECKPOINT_SOURCE = ROOT / "scripts/checkpoints"
SGLANG_SOURCE = ROOT / "inference/sglang"


def _png_base64(color: str = "red", size: tuple[int, int] = (90, 90)) -> str:
    stream = BytesIO()
    Image.new("RGB", size, color).save(stream, format="PNG")
    return base64.b64encode(stream.getvalue()).decode("ascii")


def _one_hot(index: int, length: int = 12) -> list[float]:
    values = [0.01] * length
    values[index] = 0.89
    return values


def _install_fake_sglang(monkeypatch):
    """Register minimal sglang.srt.entrypoints.systemone.serving symbols for unit tests."""
    sglang_mod = types.ModuleType("sglang")
    srt_mod = types.ModuleType("sglang.srt")
    entrypoints_mod = types.ModuleType("sglang.srt.entrypoints")
    systemone_mod = types.ModuleType("sglang.srt.entrypoints.systemone")
    serving_mod = types.ModuleType("sglang.srt.entrypoints.systemone.serving")

    class FakeSystemOneServing:
        def __init__(self, chat_serving):
            self.tokenizer_manager = chat_serving.tokenizer_manager
            self.decision_config = getattr(chat_serving, "decision_config", None)

    serving_mod.SystemOneServing = FakeSystemOneServing
    serving_mod._normalized = lambda probs: [p / sum(probs) for p in probs]
    serving_mod._choice_confidence = lambda probs: max(probs)
    serving_mod._score_confidence = lambda probs: max(probs)

    for name, module in (
        ("sglang", sglang_mod),
        ("sglang.srt", srt_mod),
        ("sglang.srt.entrypoints", entrypoints_mod),
        ("sglang.srt.entrypoints.systemone", systemone_mod),
        ("sglang.srt.entrypoints.systemone.serving", serving_mod),
    ):
        monkeypatch.setitem(sys.modules, name, module)


def _make_fake_processor(monkeypatch, *, with_adaptive_grid: bool = True):
    torch = pytest.importorskip("torch")
    monkeypatch.syspath_prepend(str(CHECKPOINT_SOURCE))
    from piccolo_checkpoint import common_inputs, piccolo_grounding, piccolo_images

    class FakeProcessor:
        __module__ = "piccolo_checkpoint.piccolo_processing"

        def __init__(self):
            self.max_length = 32768
            self.encode_question_calls = []
            self.encode_request_calls = []
            self.prepare_media_calls = []
            self.adaptive_grid_calls = []

        def prepare_media(self, images, *, ocr=None):
            self.prepare_media_calls.append((dict(images), ocr))
            normalized = {
                key: piccolo_images.normalize_image(img, 1024) for key, img in images.items()
            }
            ocr_texts = {key: f"ocr:{key}" for key in images} if ocr is not None else None
            return normalized, ocr_texts

        def _fake_decision(self, decision):
            option_keys = tuple(candidate.key for candidate in decision.candidates)
            num_options = len(option_keys)
            inputs = {
                "input_ids": torch.tensor([[101, 102, 103]], dtype=torch.long),
                "candidate_token_ids": torch.tensor([list(range(1, num_options + 1))]),
            }
            if decision.prompt.asset_order:
                inputs["pixel_values"] = torch.zeros((2, 4), dtype=torch.float32)
                inputs["image_grid_thw"] = torch.tensor([[1, 2, 2]], dtype=torch.long)
            return SimpleNamespace(
                question_id=decision.prompt.question_key,
                option_keys=option_keys,
                inputs=inputs,
            )

        def encode_request(self, payload, *, question_keys=None, images=None, ocr=None):
            request = (
                payload
                if isinstance(payload, common_inputs.PreparedRequest)
                else common_inputs.prepare_request(payload)
            )
            self.encode_request_calls.append((request, images, ocr))
            keys = request.payload["questions"] if question_keys is None else question_keys
            return [
                self._fake_decision(common_inputs.prepare_decision(request, key))
                for key in keys
            ]

        def encode_question(self, payload, question_key, *, images=None, ocr=None):
            request = (
                payload
                if isinstance(payload, common_inputs.PreparedRequest)
                else common_inputs.prepare_request(payload)
            )
            self.encode_question_calls.append((request, question_key, images, ocr))
            return self._fake_decision(common_inputs.prepare_decision(request, question_key))

        def load_ocr(self, **kwargs):
            return SimpleNamespace(kwargs=kwargs)

    if with_adaptive_grid:

        def adaptive_grid(self, image, instruction, *, prior_actions=None, history=None):
            self.adaptive_grid_calls.append(
                {
                    "image": image,
                    "format": image.format,
                    "size": image.size,
                    "instruction": instruction,
                    "prior_actions": prior_actions,
                    "history": history,
                }
            )
            return piccolo_grounding.AdaptiveGrid(
                self, image, instruction, prior_actions=prior_actions, history=history
            )

        FakeProcessor.adaptive_grid = adaptive_grid

    return FakeProcessor()


def _make_serving(monkeypatch, *, processor=None, score_rounds=None):
    pytest.importorskip("torch")
    pytest.importorskip("fastapi")
    pytest.importorskip("orjson")
    _install_fake_sglang(monkeypatch)
    monkeypatch.syspath_prepend(str(SGLANG_SOURCE))
    for name in list(sys.modules):
        if name == "piccolo_serving" or name.startswith("piccolo_serving."):
            monkeypatch.delitem(sys.modules, name, raising=False)

    from piccolo_serving import encoding, serving

    fake_processor = processor or _make_fake_processor(monkeypatch)
    manager = SimpleNamespace(
        model_path="/fake/piccolo",
        served_model_name="piccolo-test",
        model_config=SimpleNamespace(context_len=32768, hf_config=SimpleNamespace()),
        max_req_input_len=32768,
    )
    chat_serving = SimpleNamespace(tokenizer_manager=manager, decision_config=None)

    monkeypatch.setattr(
        serving,
        "PiccoloEncoder",
        lambda mgr: encoding.PiccoloEncoder(mgr, processor=fake_processor),
    )
    instance = serving.PiccoloServing(chat_serving)

    rounds = list(score_rounds or [])
    calls = []

    async def fake_score(*, adapted_request, raw_request, temperature):
        batch = list(adapted_request)
        calls.append({"batch_size": len(batch), "temperature": temperature, "batch": batch})
        scores, prompt_tokens = rounds.pop(0)
        return None, None, SimpleNamespace(scores=scores, prompt_tokens=prompt_tokens)

    instance._score = fake_score
    return instance, fake_processor, calls


def _run_request(serving_instance, payload):
    request = serving_instance.encoder.request_schema.model_validate(payload)
    adapted, processed = serving_instance._convert_to_internal_request(request)
    response = asyncio.run(
        serving_instance._handle_non_streaming_request(adapted, processed, raw_request=None)
    )
    return json.loads(response.body)


def test_multi_choice_with_other_questions(monkeypatch):
    instance, processor, calls = _make_serving(
        monkeypatch,
        score_rounds=[([[0.1, 0.9], [0.8, 0.2], [0.5, 0.5], [0.3, 0.7], [1, 0]], 130)],
    )
    body = _run_request(instance, {
        "model": "piccolo-test",
        "state": "The bag contains a pen and a book.",
        "questions": {
            "items": {
                "type": "multi-choice",
                "instructions": "Which items are in the bag?",
                "criteria": {"A": "pen", "B": "key", "C": "book"},
            },
            "items:0": {"type": "noul", "instructions": "Is there a pen?"},
            "other": {"type": "multi-choice", "criteria": {"umbrella": None}},
        },
    })
    assert [call["batch_size"] for call in calls] == [5]
    questions = processor.encode_request_calls[0][0].payload["questions"]
    assert all(q["type"] == "noul" for q in questions.values())
    assert next(iter(questions.values()))["instructions"].endswith("A: pen")
    assert body["answers"] == {
        "items": {
            "type": "multi-choice",
            "choices": ["A", "C"],
            "probabilities": {"A": 0.9, "B": 0.2, "C": 0.5},
        },
        "items:0": {"type": "noul", "noul": 0.7},
        "other": {"type": "multi-choice", "choices": [], "probabilities": {"umbrella": 0}},
    }


def test_point_and_box_multi_round_batching(monkeypatch):
    # cell_5 -> CLICK_CENTER (2 rounds); cell_1 -> cell_9 -> CLICK_CENTER (3 rounds)
    serving_instance, processor, calls = _make_serving(
        monkeypatch,
        score_rounds=[
            ([_one_hot(4), _one_hot(0)], 120),
            ([_one_hot(9), _one_hot(8)], 110),
            ([_one_hot(9)], 60),
        ],
    )
    payload = {
        "model": "piccolo-test",
        "state": {"photo": "6e1d0b7c-kitchen"},
        "assets": {
            "6e1d0b7c-kitchen": {
                "type": "image",
                "format": "png",
                "data_base64": _png_base64("blue", (90, 90)),
            }
        },
        "questions": {
            "mug": {
                "type": "point",
                "instructions": "the coffee mug in `photo`",
            },
            "mug-box": {
                "type": "box",
                "instructions": "the coffee mug in `photo`",
            },
        },
    }

    body = _run_request(serving_instance, payload)

    assert body["model"] == "piccolo-test"
    assert list(body["answers"]) == ["mug", "mug-box"]
    assert body["answers"]["mug"] == {
        "type": "point",
        "confidence": None,
        "point": {"x": pytest.approx(0.5), "y": pytest.approx(0.5)},
    }
    assert body["answers"]["mug-box"] == {
        "type": "box",
        "confidence": None,
        "box": {
            "left": pytest.approx(2 / 9),
            "right": pytest.approx(1 / 3),
            "top": pytest.approx(2 / 9),
            "bottom": pytest.approx(1 / 3),
        },
    }
    assert body["usage"] == {"input_tokens": 290, "output_tokens": 0}
    assert [call["batch_size"] for call in calls] == [2, 2, 1]
    assert len(processor.adaptive_grid_calls) == 2
    assert all(call["format"] == "PNG" for call in processor.adaptive_grid_calls)


def test_mixed_standard_and_grounding_preserves_order_and_skips_grid_ocr(monkeypatch):
    monkeypatch.setenv("PICCOLO_OCR_ENABLED", "1")
    serving_instance, processor, calls = _make_serving(
        monkeypatch,
        score_rounds=[
            # round 0: standard noul + grounding point (cell_5)
            ([[0.2, 0.8], _one_hot(4)], 100),
            # round 1: grounding point (CLICK_CENTER)
            ([_one_hot(9)], 50),
        ],
    )
    payload = {
        "model": "piccolo-test",
        "state": {
            "photo": "img-1",
            "prior_actions": ["open kitchen view"],
            "history": [{"step": 1}],
        },
        "assets": {
            "img-1": {
                "type": "image",
                "format": "png",
                "data_base64": _png_base64("green", (60, 60)),
            }
        },
        "questions": {
            "mug": {"type": "point", "instructions": "find the mug"},
            "has-mug": {"type": "noul", "instructions": "Is there a mug?"},
        },
    }

    body = _run_request(serving_instance, payload)

    assert list(body["answers"]) == ["mug", "has-mug"]
    assert body["answers"]["mug"] == {
        "type": "point",
        "confidence": None,
        "point": {"x": pytest.approx(0.5), "y": pytest.approx(0.5)},
    }
    assert body["answers"]["has-mug"] == {"type": "noul", "noul": pytest.approx(0.8)}
    assert body["usage"] == {"input_tokens": 150, "output_tokens": 0}
    assert [call["batch_size"] for call in calls] == [2, 1]

    # Standard question received OCR; grounding questions did not and preserved context + raw image.
    assert len(processor.encode_request_calls) == 1
    assert processor.encode_request_calls[0][2] == {"img-1": "ocr:img-1"}
    assert all(ocr is None for _, _, _, ocr in processor.encode_question_calls)
    grid_call = processor.adaptive_grid_calls[0]
    assert grid_call["prior_actions"] == ["open kitchen view"]
    assert grid_call["history"] == [{"step": 1}]
    assert grid_call["size"] == (60, 60)
    assert grid_call["format"] == "PNG"


def test_grounding_not_found_and_ambiguous(monkeypatch):
    serving_instance, _, calls = _make_serving(
        monkeypatch,
        score_rounds=[
            # index 10 = NOT_FOUND, index 11 = AMBIGUOUS
            ([_one_hot(10), _one_hot(11)], 88),
        ],
    )
    payload = {
        "model": "piccolo-test",
        "state": "screen",
        "assets": {
            "screen": {
                "type": "image",
                "format": "png",
                "data_base64": _png_base64("white", (40, 40)),
            }
        },
        "questions": {
            "missing": {"type": "point", "instructions": "missing button"},
            "unclear": {"type": "box", "instructions": "some button"},
        },
    }

    body = _run_request(serving_instance, payload)

    assert body["answers"]["missing"] == {
        "type": "point",
        "confidence": None,
        "point": None,
        "status": "not_found",
    }
    assert body["answers"]["unclear"] == {
        "type": "box",
        "confidence": None,
        "box": None,
        "status": "ambiguous",
    }
    assert body["usage"] == {"input_tokens": 88, "output_tokens": 0}
    assert [call["batch_size"] for call in calls] == [2]


def test_multi_asset_binding_rules_and_validation(monkeypatch):
    serving_instance, processor, _ = _make_serving(
        monkeypatch,
        score_rounds=[([_one_hot(9), _one_hot(9), _one_hot(9)], 90)],
    )
    assets = {
        "img-a": {"type": "image", "format": "png", "data_base64": _png_base64("red", (30, 30))},
        "img-b": {"type": "image", "format": "png", "data_base64": _png_base64("blue", (40, 40))},
    }
    payload = {
        "model": "piccolo-test",
        "state": {"first": "img-a"},
        "assets": assets,
        "questions": {
            "by-explicit": {"type": "point", "instructions": "button", "asset": "img-b"},
            "by-instruction": {"type": "point", "instructions": "find button in img-b"},
            "by-state": {"type": "point", "instructions": "find button"},
        },
    }

    _run_request(serving_instance, payload)
    assert [call["size"] for call in processor.adaptive_grid_calls] == [
        (40, 40),
        (40, 40),
        (30, 30),
    ]

    # Ambiguous multi-asset request with no references must fail.
    ambiguous = serving_instance.encoder.request_schema.model_validate(
        {
            "model": "piccolo-test",
            "state": "no asset id mentioned",
            "assets": assets,
            "questions": {"q": {"type": "point", "instructions": "click button"}},
        }
    )
    with pytest.raises(ValueError, match="explicit image asset"):
        serving_instance.encoder.encode_request(ambiguous)

    # Missing assets for grounding question must fail.
    no_assets = serving_instance.encoder.request_schema.model_validate(
        {
            "model": "piccolo-test",
            "state": "no image",
            "questions": {"q": {"type": "point", "instructions": "click button"}},
        }
    )
    with pytest.raises(ValueError, match="at least one image asset"):
        serving_instance.encoder.encode_request(no_assets)

    # Blank instructions must fail schema validation.
    with pytest.raises(ValidationError):
        serving_instance.encoder.request_schema.model_validate(
            {
                "model": "piccolo-test",
                "state": "screen",
                "assets": {"img-a": assets["img-a"]},
                "questions": {"q": {"type": "point", "instructions": "   "}},
            }
        )

    # Multipart 'part' asset remains rejected.
    part_request = serving_instance.encoder.request_schema.model_validate(
        {
            "model": "piccolo-test",
            "state": {"photo": "k"},
            "assets": {"k": {"type": "image", "part": "kitchen-photo"}},
            "questions": {"q": {"type": "point", "instructions": "mug"}},
        }
    )
    with pytest.raises(ValueError, match="multipart"):
        serving_instance.encoder.encode_request(part_request)


def test_checkpoint_without_adaptive_grid_supports_standard_and_rejects_grounding(monkeypatch):
    legacy_processor = _make_fake_processor(monkeypatch, with_adaptive_grid=False)
    serving_instance, _, calls = _make_serving(
        monkeypatch,
        processor=legacy_processor,
        score_rounds=[([[0.1, 0.9]], 42)],
    )

    body = _run_request(
        serving_instance,
        {
            "model": "piccolo-test",
            "state": "The sky is blue.",
            "questions": {"q": {"type": "noul", "instructions": "Is the sky blue?"}},
        },
    )
    assert body["answers"]["q"] == {"type": "noul", "noul": pytest.approx(0.9)}
    assert body["usage"] == {"input_tokens": 42, "output_tokens": 0}
    assert [call["batch_size"] for call in calls] == [1]

    grounding_req = serving_instance.encoder.request_schema.model_validate(
        {
            "model": "piccolo-test",
            "state": "screen",
            "assets": {
                "screen": {
                    "type": "image",
                    "format": "png",
                    "data_base64": _png_base64(),
                }
            },
            "questions": {"p": {"type": "point", "instructions": "mug"}},
        }
    )
    with pytest.raises(ValueError, match="grounding support"):
        serving_instance.encoder.encode_request(grounding_req)


def test_fastapi_route_binding_and_openapi_schema(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    serving_instance, _, _ = _make_serving(
        monkeypatch,
        score_rounds=[([_one_hot(4), _one_hot(9)], 120), ([_one_hot(9)], 50)],
    )
    from piccolo_serving.serving import bind_systemone_adapter

    async def handle_request(request, raw_request):
        error = serving_instance._validate_request(request)
        assert error is None
        adapted, processed = serving_instance._convert_to_internal_request(request, raw_request)
        return await serving_instance._handle_non_streaming_request(
            adapted, processed, raw_request
        )

    serving_instance.handle_request = handle_request

    app = FastAPI()

    @app.post("/v1/systemone")
    async def placeholder():
        return {}

    bind_systemone_adapter(app, serving_instance)
    schema = app.openapi()
    assert "/v1/systemone" in schema["paths"]
    schema_text = json.dumps(schema)
    assert "SystemOnePointQuestion" in schema_text
    assert "SystemOneBoxQuestion" in schema_text

    client = TestClient(app)
    response = client.post(
        "/v1/systemone",
        json={
            "model": "piccolo-test",
            "state": {"photo": "kitchen"},
            "assets": {
                "kitchen": {
                    "type": "image",
                    "format": "png",
                    "data_base64": _png_base64("red", (90, 90)),
                }
            },
            "questions": {
                "mug": {"type": "point", "instructions": "the coffee mug in `photo`"},
                "mug-box": {"type": "box", "instructions": "the coffee mug in `photo`"},
            },
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["answers"]["mug"] == {
        "type": "point",
        "confidence": None,
        "point": {"x": pytest.approx(0.5), "y": pytest.approx(0.5)},
    }
    assert body["answers"]["mug-box"] == {
        "type": "box",
        "confidence": None,
        "box": {"top": 0.0, "bottom": 1.0, "left": 0.0, "right": 1.0},
    }
    assert body["usage"] == {"input_tokens": 170, "output_tokens": 0}


def test_prepare_decision_rejects_grounding_and_multiline_instructions_allowed(monkeypatch):
    monkeypatch.syspath_prepend(str(CHECKPOINT_SOURCE))
    from piccolo_checkpoint import common_inputs

    payload = {
        "state": {"photo": "img-1"},
        "assets": {
            "img-1": {
                "type": "image",
                "format": "png",
                "data_base64": _png_base64(),
            }
        },
        "questions": {
            "p": {"type": "point", "instructions": "line 1\nclick the mug"},
        },
    }
    prepared = common_inputs.prepare_request(payload)
    spec = common_inputs.prepare_grounding(prepared, "p")
    assert spec.asset_id == "img-1"
    assert spec.instructions == "line 1\nclick the mug"
    with pytest.raises(ValueError, match="AdaptiveGrid"):
        common_inputs.prepare_decision(prepared, "p")
