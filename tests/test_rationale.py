"""Unit tests for optional rationale in HF checkpoints and SGLang serving."""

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
HF_ADVANCED_SOURCE = ROOT / "inference/hf_advanced"


def _png_base64(color: str = "blue", size: tuple[int, int] = (64, 64)) -> str:
    stream = BytesIO()
    Image.new("RGB", size, color).save(stream, format="PNG")
    return base64.b64encode(stream.getvalue()).decode("ascii")


def _install_fake_sglang(monkeypatch):
    sglang_mod = types.ModuleType("sglang")
    srt_mod = types.ModuleType("sglang.srt")
    constants_mod = types.ModuleType("sglang.srt.constants")
    constants_mod.HEALTH_CHECK_RID_PREFIX = "HEALTH_CHECK-"
    entrypoints_mod = types.ModuleType("sglang.srt.entrypoints")
    systemone_mod = types.ModuleType("sglang.srt.entrypoints.systemone")
    serving_mod = types.ModuleType("sglang.srt.entrypoints.systemone.serving")
    managers_mod = types.ModuleType("sglang.srt.managers")
    io_struct_mod = types.ModuleType("sglang.srt.managers.io_struct")
    runtime_ctx_mod = types.ModuleType("sglang.srt.runtime_context")

    class FakeGenerateReqInput:
        def __init__(
            self,
            *,
            input_ids=None,
            image_data=None,
            sampling_params=None,
            rid=None,
            stream=False,
            token_ids_logprob=None,
            logprob_start_len=-1,
        ):
            self.input_ids = input_ids
            self.image_data = image_data
            self.sampling_params = sampling_params or {}
            self.rid = rid
            self.stream = stream
            self.token_ids_logprob = token_ids_logprob
            self.logprob_start_len = logprob_start_len

    class FakeSystemOneServing:
        def __init__(self, chat_serving):
            self.tokenizer_manager = chat_serving.tokenizer_manager
            self.decision_config = getattr(chat_serving, "decision_config", None)

    serving_mod.SystemOneServing = FakeSystemOneServing
    serving_mod._normalized = lambda probs: [p / sum(probs) for p in probs]
    serving_mod._choice_confidence = lambda probs: max(probs)
    serving_mod._score_confidence = lambda probs: max(probs)
    io_struct_mod.GenerateReqInput = FakeGenerateReqInput
    runtime_ctx_mod.get_schedule = lambda: SimpleNamespace(max_prefill_tokens=32768)

    for name, module in (
        ("sglang", sglang_mod),
        ("sglang.srt", srt_mod),
        ("sglang.srt.constants", constants_mod),
        ("sglang.srt.entrypoints", entrypoints_mod),
        ("sglang.srt.entrypoints.systemone", systemone_mod),
        ("sglang.srt.entrypoints.systemone.serving", serving_mod),
        ("sglang.srt.managers", managers_mod),
        ("sglang.srt.managers.io_struct", io_struct_mod),
        ("sglang.srt.runtime_context", runtime_ctx_mod),
    ):
        monkeypatch.setitem(sys.modules, name, module)
    return FakeGenerateReqInput


def _make_fake_processor(
    monkeypatch,
    *,
    with_rationale: bool = True,
    max_length: int = 32768,
    guide_ids: list[int] | None = None,
    stop_ids: list[int] | None = None,
):
    torch = pytest.importorskip("torch")
    monkeypatch.syspath_prepend(str(CHECKPOINT_SOURCE))
    from piccolo_checkpoint import common_inputs, piccolo_grounding, piccolo_images

    guide = [201, 202, 203] if guide_ids is None else list(guide_ids)
    stops = [248046, 248044] if stop_ids is None else list(stop_ids)

    class FakeProcessor:
        __module__ = "piccolo_checkpoint.piccolo_processing"

        def __init__(self):
            self.max_length = max_length

        def prepare_media(self, images, *, ocr=None):
            normalized = {
                key: piccolo_images.normalize_image(img, 1024) for key, img in images.items()
            }
            return normalized, None

        def _fake_decision(self, decision):
            option_keys = tuple(candidate.key for candidate in decision.candidates)
            num_options = len(option_keys)
            inputs = {
                "input_ids": torch.tensor([[101, 102, 103, 104]], dtype=torch.long),
                "candidate_token_ids": torch.tensor([list(range(10, 10 + num_options))]),
            }
            if decision.prompt.asset_order:
                inputs["pixel_values"] = torch.zeros((2, 4), dtype=torch.float32)
                inputs["image_grid_thw"] = torch.tensor([[1, 2, 2]], dtype=torch.long)
            return SimpleNamespace(
                question_id=decision.prompt.question_key,
                option_keys=option_keys,
                inputs=inputs,
                rationale=decision.rationale,
            )

        def encode_request(self, payload, *, question_keys=None, images=None, ocr=None):
            request = (
                payload
                if isinstance(payload, common_inputs.PreparedRequest)
                else common_inputs.prepare_request(payload)
            )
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
            return self._fake_decision(common_inputs.prepare_decision(request, question_key))

        def adaptive_grid(self, image, instruction, *, prior_actions=None, history=None):
            return piccolo_grounding.AdaptiveGrid(
                self, image, instruction, prior_actions=prior_actions, history=history
            )

    if with_rationale:
        def rationale_guide_token_ids(self):
            return list(guide)

        def rationale_stop_token_ids(self):
            return list(stops)

        def rationale_max_new_tokens(self, prompt_length, *, guide_length=None, max_length=None):
            limit = self.max_length if max_length is None else max_length
            extra = len(guide) if guide_length is None else guide_length
            remaining = limit - prompt_length - 1 - extra
            if remaining <= 0:
                raise ValueError("Piccolo prompt leaves no context budget for rationale")
            return min(2048, remaining)

        FakeProcessor.rationale_guide_token_ids = rationale_guide_token_ids
        FakeProcessor.rationale_stop_token_ids = rationale_stop_token_ids
        FakeProcessor.rationale_max_new_tokens = rationale_max_new_tokens

    return FakeProcessor()


def _make_sglang_serving(
    monkeypatch,
    *,
    is_causal: bool = True,
    loop: bool = False,
    processor=None,
    score_rounds=None,
    generate_outputs=None,
    context_len: int = 32768,
):
    pytest.importorskip("torch")
    pytest.importorskip("fastapi")
    pytest.importorskip("orjson")
    _install_fake_sglang(monkeypatch)
    monkeypatch.syspath_prepend(str(SGLANG_SOURCE))
    for name in list(sys.modules):
        if name == "piccolo_serving" or name.startswith("piccolo_serving."):
            monkeypatch.delitem(sys.modules, name, raising=False)

    from piccolo_serving import encoding, serving

    fake_processor = processor or _make_fake_processor(monkeypatch, max_length=context_len)
    model_config = SimpleNamespace(
        context_len=context_len,
        hf_config=SimpleNamespace(
            model_type="piccolo_qwen3_5_loop" if loop else "piccolo_qwen3_5"
        ),
        hf_text_config=SimpleNamespace(is_causal=is_causal),
    )

    generated_calls = []
    queued_outputs = list(generate_outputs or [])

    async def fake_generate_request(obj, raw_request=None):
        generated_calls.append(obj)
        yield queued_outputs.pop(0)

    manager = SimpleNamespace(
        model_path="/fake/piccolo",
        served_model_name="piccolo-test",
        max_req_input_len=context_len,
        model_config=model_config,
        generate_request=fake_generate_request,
    )
    chat_serving = SimpleNamespace(tokenizer_manager=manager, decision_config=None)
    monkeypatch.setattr(
        serving,
        "PiccoloEncoder",
        lambda mgr: encoding.PiccoloEncoder(mgr, processor=fake_processor),
    )
    instance = serving.PiccoloServing(chat_serving)

    rounds = list(score_rounds or [])

    async def fake_score(*, adapted_request, raw_request, temperature):
        list(adapted_request)
        scores, prompt_tokens = rounds.pop(0)
        return None, None, SimpleNamespace(scores=scores, prompt_tokens=prompt_tokens)

    instance._score = fake_score
    return instance, generated_calls


def test_question_schema_rationale_validation(monkeypatch):
    monkeypatch.syspath_prepend(str(CHECKPOINT_SOURCE))
    from piccolo_checkpoint import common_inputs

    valid = common_inputs.SystemOneTextRequest.model_validate(
        {
            "model": "piccolo",
            "state": "The sky is blue.",
            "questions": {
                "q_noul": {"type": "noul", "instructions": "Blue?", "rationale": True},
                "q_choice": {
                    "type": "choice",
                    "instructions": "Color?",
                    "criteria": {"blue": "Blue", "red": "Red"},
                    "rationale": False,
                },
                "q_score": {
                    "type": "score",
                    "instructions": "Clarity?",
                    "criteria": ["low", "high"],
                    "rationale": True,
                },
            },
        }
    )
    prepared = valid.prepare()
    assert common_inputs.prepare_decision(prepared, "q_noul").rationale is True
    assert common_inputs.prepare_decision(prepared, "q_choice").rationale is False
    assert common_inputs.prepare_decision(prepared, "q_score").rationale is True

    # StrictBool rejects non-boolean values such as strings or ints.
    for bad_value in ("true", 1, {"enabled": True}):
        with pytest.raises(ValidationError):
            common_inputs.SystemOneInputs.model_validate(
                {
                    "state": "s",
                    "questions": {"q": {"type": "noul", "rationale": bad_value}},
                }
            )

    # point and box do not support rationale.
    for kind in ("point", "box"):
        with pytest.raises(ValidationError):
            common_inputs.SystemOneInputs.model_validate(
                {
                    "state": "screen",
                    "assets": {
                        "screen": {
                            "type": "image",
                            "format": "png",
                            "data_base64": _png_base64(),
                        }
                    },
                    "questions": {
                        "g": {
                            "type": kind,
                            "instructions": "click button",
                            "rationale": True,
                        }
                    },
                }
            )


def test_processor_rationale_helpers_and_budget_clipping(monkeypatch):
    torch = pytest.importorskip("torch")
    monkeypatch.syspath_prepend(str(CHECKPOINT_SOURCE))
    from piccolo_checkpoint.piccolo_processing import (
        RATIONALE_GUIDE,
        RATIONALE_MAX_NEW_TOKENS,
        PiccoloProcessor,
    )

    class FakeTokenizer:
        unk_token_id = 0
        eos_token_id = [248044, 248046]

        def encode(self, text, add_special_tokens=False):
            assert text == RATIONALE_GUIDE
            assert add_special_tokens is False
            return [50, 51, 52]

        def convert_tokens_to_ids(self, token):
            return 248046 if token == "<|im_end|>" else 0

        def decode(self, ids, skip_special_tokens=True):
            assert skip_special_tokens is True
            return ",".join(str(x) for x in ids)

    proc = object.__new__(PiccoloProcessor)
    proc.tokenizer = FakeTokenizer()
    proc.max_length = 100

    assert RATIONALE_GUIDE == "\n\n接下来分析原因："
    assert RATIONALE_MAX_NEW_TOKENS == 2048
    assert proc.rationale_guide_token_ids() == [50, 51, 52]
    assert proc.rationale_stop_token_ids() == [248046, 248044]
    assert proc.rationale_max_new_tokens(prompt_length=10) == 86
    assert proc.rationale_max_new_tokens(prompt_length=10, max_length=5000) == 2048
    with pytest.raises(ValueError, match="no context budget"):
        proc.rationale_max_new_tokens(prompt_length=96)
    assert proc.decode_rationale(torch.tensor([7, 8, 9])) == "7,8,9"
    assert proc.decode_rationale(torch.tensor([[7, 8]])) == "7,8"


def test_sglang_stream_sends_answers_before_generation(monkeypatch):
    output = {"text": "Blue.", "meta_info": {"finish_reason": "stop", "completion_tokens": 2}}
    serving, calls = _make_sglang_serving(
        monkeypatch,
        score_rounds=[([[0.2, 0.8]], 4)] * 2,
        generate_outputs=[output, output],
    )
    payload = {
        "model": "piccolo-test",
        "state": "The sky is blue.",
        "questions": {
            "q": {
                "type": "choice",
                "instructions": "Pick a color",
                "criteria": {"a": "red", "b": "blue"},
                "rationale": True,
            }
        },
    }
    schema = serving.encoder.request_schema
    plain = schema.model_validate(payload)
    streamed = schema.model_validate({**payload, "stream": True})
    assert plain.stream is False
    assert streamed.stream is True
    assert streamed.prepare().payload == plain.prepare().payload

    async def check():
        args = serving._convert_to_internal_request(streamed)
        response = await serving._handle_streaming_request(*args, raw_request=None)
        assert response.media_type == "text/event-stream"
        events = response.body_iterator
        first = await anext(events)
        assert first.startswith(b"event: answers\ndata: ")
        answer = json.loads(first.split(b"data: ", 1)[1])["answers"]["q"]
        assert answer["choice"] == "b"
        assert "rationale" not in answer
        assert not calls

        final = await anext(events)
        assert len(calls) == 1
        assert await anext(events, None) is None
        args = serving._convert_to_internal_request(plain)
        expected = await serving._handle_non_streaming_request(*args, raw_request=None)
        assert final == b"event: result\ndata: " + expected.body + b"\n\n"

    asyncio.run(check())


def test_sglang_rationale_causal_multimodal_and_mixed_questions(monkeypatch):
    serving_instance, gen_calls = _make_sglang_serving(
        monkeypatch,
        is_causal=True,
        loop=False,
        context_len=20,
        score_rounds=[
            # q_reason (noul: true wins at index 1 -> token 11)
            # q_plain (choice: b wins at index 1 -> no rationale)
            # q_cut (score: level 0 wins at index 0 -> token 10)
            ([[0.15, 0.85], [0.2, 0.8], [0.9, 0.1]], 90),
        ],
        generate_outputs=[
            {
                "text": "The image is clearly blue.",
                "meta_info": {
                    "finish_reason": {"type": "stop"},
                    "prompt_tokens": 8,
                    "completion_tokens": 6,
                },
            },
            {
                "text": "Truncated rationale",
                "meta_info": {
                    "finish_reason": {"type": "length"},
                    "prompt_tokens": 8,
                    "completion_tokens": 12,
                },
            },
        ],
    )
    payload = {
        "model": "piccolo-test",
        "state": {"photo": "img-1"},
        "assets": {
            "img-1": {
                "type": "image",
                "format": "png",
                "data_base64": _png_base64(),
            }
        },
        "questions": {
            "q_reason": {
                "type": "noul",
                "instructions": "Is img-1 blue?",
                "rationale": True,
            },
            "q_plain": {
                "type": "choice",
                "instructions": "Pick color",
                "criteria": {"a": "red", "b": "blue"},
            },
            "q_cut": {
                "type": "score",
                "instructions": "Rate quality",
                "criteria": ["low", "high"],
                "rationale": True,
            },
        },
    }

    request = serving_instance.encoder.request_schema.model_validate(payload)
    assert serving_instance._validate_request(request) is None
    adapted, processed = serving_instance._convert_to_internal_request(request)
    response = asyncio.run(
        serving_instance._handle_non_streaming_request(adapted, processed, raw_request=None)
    )
    body = json.loads(response.body)

    assert list(body["answers"]) == ["q_reason", "q_plain", "q_cut"]
    assert body["answers"]["q_reason"] == {
        "type": "noul",
        "noul": pytest.approx(0.85),
        "rationale": "The image is clearly blue.",
        "rationale_finish_reason": "stop",
    }
    assert "rationale" not in body["answers"]["q_plain"]
    assert "rationale_finish_reason" not in body["answers"]["q_plain"]
    assert body["answers"]["q_plain"]["choice"] == "b"
    assert body["answers"]["q_cut"]["rationale"] == "Truncated rationale"
    assert body["answers"]["q_cut"]["rationale_finish_reason"] == "length"
    assert body["usage"] == {"input_tokens": 106, "output_tokens": 18}

    assert len(gen_calls) == 2
    first_call, second_call = gen_calls
    # prompt [101, 102, 103, 104] + selected candidate + guide [201, 202, 203]
    assert first_call.input_ids == [101, 102, 103, 104, 11, 201, 202, 203]
    assert second_call.input_ids == [101, 102, 103, 104, 10, 201, 202, 203]
    # Clipped budget: context_len(20) - prompt(4) - 1 - guide(3) = 12
    assert first_call.sampling_params["max_new_tokens"] == 12
    assert first_call.sampling_params["temperature"] == 0.0
    assert first_call.sampling_params["stop_token_ids"] == [248046, 248044]
    assert first_call.rid.startswith("piccolo-rationale-")
    assert first_call.image_data[0]["input_ids"].tolist() == [first_call.input_ids]


@pytest.mark.parametrize(
    ("is_causal", "loop"),
    [
        (False, False),
        (True, True),
        (False, True),
    ],
)
def test_sglang_rejects_rationale_for_bidirectional_or_loop(monkeypatch, is_causal, loop):
    serving_instance, _ = _make_sglang_serving(
        monkeypatch, is_causal=is_causal, loop=loop
    )
    req_with_pr = serving_instance.encoder.request_schema.model_validate(
        {
            "model": "piccolo-test",
            "state": "The sky is blue.",
            "questions": {
                "q": {"type": "noul", "instructions": "Blue?", "rationale": True}
            },
        }
    )
    error = serving_instance._validate_request(req_with_pr)
    assert error is not None
    assert "causal non-loop" in error

    req_plain = serving_instance.encoder.request_schema.model_validate(
        {
            "model": "piccolo-test",
            "state": "The sky is blue.",
            "questions": {"q": {"type": "noul", "instructions": "Blue?"}},
        }
    )
    assert serving_instance._validate_request(req_plain) is None


def test_sglang_rejects_legacy_checkpoint_without_rationale_support(monkeypatch):
    legacy = _make_fake_processor(monkeypatch, with_rationale=False)
    serving_instance, _ = _make_sglang_serving(
        monkeypatch, is_causal=True, loop=False, processor=legacy
    )
    req_with_pr = serving_instance.encoder.request_schema.model_validate(
        {
            "model": "piccolo-test",
            "state": "The sky is blue.",
            "questions": {
                "q": {"type": "noul", "instructions": "Blue?", "rationale": True}
            },
        }
    )
    error = serving_instance._validate_request(req_with_pr)
    assert error is not None
    assert "exported with rationale support" in error


def test_sglang_adapter_validate_request_allows_only_internal_causal_rationale(monkeypatch):
    FakeGenerateReqInput = _install_fake_sglang(monkeypatch)
    monkeypatch.syspath_prepend(str(SGLANG_SOURCE))
    for name in list(sys.modules):
        if name == "piccolo_serving" or name.startswith("piccolo_serving."):
            monkeypatch.delitem(sys.modules, name, raising=False)

    from piccolo_serving.models.piccolo.adapter import (
        RATIONALE_RID_PREFIX,
        PiccoloAdapter,
    )
    from piccolo_serving.models.piccolo_loop.adapter import PiccoloLoopAdapter

    manager = SimpleNamespace(model_config=SimpleNamespace(context_len=64), max_req_input_len=64)

    def _adapter(cls, is_causal):
        adapter = object.__new__(cls)
        adapter._model_config = SimpleNamespace(
            hf_text_config=SimpleNamespace(is_causal=is_causal)
        )
        return adapter

    causal_adapter = _adapter(PiccoloAdapter, True)
    bidir_adapter = _adapter(PiccoloAdapter, False)
    loop_adapter = _adapter(PiccoloLoopAdapter, True)

    internal_req = FakeGenerateReqInput(
        rid=f"{RATIONALE_RID_PREFIX}123",
        sampling_params={"max_new_tokens": 10},
    )
    causal_adapter.validate_request(manager, internal_req, [1] * 20)

    # Exceeding context_len fails.
    with pytest.raises(ValueError, match="context_len"):
        causal_adapter.validate_request(manager, internal_req, [1] * 55)

    # External generation without internal RID prefix remains blocked.
    external_req = FakeGenerateReqInput(
        rid="external-chat-1",
        sampling_params={"max_new_tokens": 10},
    )
    with pytest.raises(ValueError, match="/v1/systemone"):
        causal_adapter.validate_request(manager, external_req, [1] * 20)

    # Bidirectional and PiccoloLoop adapters reject rationale generation requests.
    for blocked in (bidir_adapter, loop_adapter):
        with pytest.raises(ValueError, match="/v1/systemone"):
            blocked.validate_request(manager, internal_req, [1] * 20)


def _tiny_hf_config(causal: bool, loop: bool, backend: str = "eager"):
    from piccolo_checkpoint.piccolo_configuration import PiccoloConfig
    from piccolo_checkpoint.piccolo_loop_configuration import PiccoloLoopConfig

    text_cfg = {
        "vocab_size": 32,
        "hidden_size": 32,
        "intermediate_size": 64,
        "num_hidden_layers": 2,
        "num_attention_heads": 4,
        "num_key_value_heads": 2,
        "head_dim": 8,
        "layer_types": ["linear_attention", "full_attention"],
        "linear_conv_kernel_dim": 4,
        "linear_key_head_dim": 8,
        "linear_value_head_dim": 8,
        "linear_num_key_heads": 2,
        "linear_num_value_heads": 4,
        "rope_parameters": {
            "rope_type": "default",
            "rope_theta": 10000.0,
            "partial_rotary_factor": 1.0,
            "mrope_section": [1, 1, 2],
        },
        "is_causal": causal,
    }
    vision_cfg = {
        "depth": 2,
        "hidden_size": 32,
        "intermediate_size": 64,
        "num_heads": 4,
        "out_hidden_size": 32,
        "patch_size": 2,
        "spatial_merge_size": 2,
        "temporal_patch_size": 1,
        "num_position_embeddings": 16,
    }
    if loop:
        cfg = PiccoloLoopConfig(
            text_config=text_cfg,
            vision_config=vision_cfg,
            loop_config={"text": {"blocks": [{"layers": [0, 2], "alphas": [1.0, 0.375]}]}},
        )
    else:
        cfg = PiccoloConfig(text_config=text_cfg, vision_config=vision_cfg)
    cfg.text_config._attn_implementation = backend
    return cfg


@pytest.mark.parametrize("causal", [False, True])
@pytest.mark.parametrize("loop", [False, True])
def test_hf_multi_choice_matches_individual_noul(monkeypatch, causal, loop):
    torch = pytest.importorskip("torch")
    pytest.importorskip("transformers", minversion="5.19.0")
    monkeypatch.syspath_prepend(str(CHECKPOINT_SOURCE))
    from piccolo_checkpoint import piccolo_processing as processing
    from piccolo_checkpoint.piccolo_loop_modeling import PiccoloLoopModel
    from piccolo_checkpoint.piccolo_modeling import PiccoloModel

    class Processor(processing.PiccoloProcessor):
        def __init__(self):
            self.tokenizer = SimpleNamespace(pad_token_id=0)

        def _encode_decision(self, decision, images, text_kwargs, ocr_texts):
            prompt = decision.prompt
            text = prompt.jev_request["questions"][prompt.question_key]["instructions"]
            ids = torch.tensor([[1, 2, 3] if text.endswith("A: pen") else [1, 4]])
            return processing.EncodedDecision(
                prompt.question_key,
                tuple(c.key for c in decision.candidates),
                processing.BatchFeature({
                    "input_ids": ids,
                    "attention_mask": torch.ones_like(ids),
                    "candidate_token_ids": torch.tensor([[6, 7]]),
                }),
            )

    monkeypatch.setattr(processing, "prompt_encoding_kwargs", lambda _: {"text_kwargs": {}})
    processor = Processor()
    payload = {"state": "bag", "questions": {
        "items": {"type": "multi-choice", "criteria": {"A": "pen", "B": "book"}},
    }}
    item, = processor.encode_request(payload)
    assert item.option_keys == ("A", "B")
    assert item.inputs["attention_mask"].tolist() == [[1, 1, 1], [1, 1, 0]]
    cls = PiccoloLoopModel if loop else PiccoloModel
    model = cls(_tiny_hf_config(causal, loop)).eval()
    with torch.inference_mode():
        result = model(**processor(payload).to("cpu"))
        rows = [
            model(input_ids=torch.tensor([ids]), candidate_token_ids=torch.tensor([[6, 7]]))
            for ids in ([1, 2, 3], [1, 4])
        ]
    expected = torch.cat([row.probabilities[:, 1:] for row in rows], dim=1)
    torch.testing.assert_close(result.probabilities, expected, atol=1e-5, rtol=1e-4)
    assert result.choices == [k for k, p in zip(item.option_keys, expected[0]) if p >= 0.5]


def _reference_prefix_lm_decode(
    model, input_ids, selected_token_id: int, guide_ids: list[int], stop_ids: set[int], max_new: int
):
    import torch

    prompt_len = input_ids.shape[1]
    suffix = [selected_token_id, *guide_ids]
    generated = []
    finish_reason = "length"
    prompt_lengths = torch.tensor([prompt_len], dtype=torch.long, device=input_ids.device)
    for _ in range(max_new):
        full_ids = torch.cat(
            [input_ids, torch.tensor([suffix], dtype=torch.long, device=input_ids.device)], dim=1
        )
        out = model.model.language_model(
            input_ids=full_ids,
            attention_mask=None,
            prompt_lengths=prompt_lengths,
            use_cache=False,
        )
        next_token = int(model.lm_head(out.last_hidden_state[0, -1].float()).argmax().item())
        if next_token in stop_ids:
            finish_reason = "stop"
            break
        generated.append(next_token)
        suffix.append(next_token)
    return generated, finish_reason


@pytest.mark.parametrize("backend", ["eager", "sdpa"])
@pytest.mark.parametrize("causal", [False, True])
def test_hf_piccolo_cached_rationale_matches_prefix_lm_reference(
    monkeypatch, causal, backend
):
    torch = pytest.importorskip("torch")
    pytest.importorskip("transformers", minversion="5.19.0")
    monkeypatch.syspath_prepend(str(CHECKPOINT_SOURCE))
    from piccolo_checkpoint.piccolo_modeling import PiccoloModel

    torch.manual_seed(42)
    model = PiccoloModel(_tiny_hf_config(causal=causal, loop=False, backend=backend)).eval()
    input_ids = torch.tensor([[1, 2, 3, 4, 5]], dtype=torch.long)
    candidates = torch.tensor([[6, 7, 8]], dtype=torch.long)
    guide_ids = [9, 10]

    with torch.inference_mode():
        baseline = model(input_ids=input_ids, candidate_token_ids=candidates)
        selected = int(candidates[0, baseline.probabilities[0].argmax()].item())

        # Case 1: runs to length limit.
        full = model(
            input_ids=input_ids,
            candidate_token_ids=candidates,
            rationale=True,
            rationale_guide_ids=guide_ids,
            rationale_stop_token_ids=[31],
            rationale_max_new_tokens=6,
        )
        torch.testing.assert_close(baseline.logits, full.logits, rtol=1e-5, atol=1e-6)
        torch.testing.assert_close(baseline.probabilities, full.probabilities, rtol=1e-5, atol=1e-6)

        ref_ids, ref_reason = _reference_prefix_lm_decode(
            model, input_ids, selected, guide_ids, {31}, 6
        )
        assert full.rationale_ids[0].tolist() == ref_ids
        assert full.rationale_finish_reason[0] == ref_reason

        # Case 2: hits stop token on step 3.
        if len(ref_ids) >= 3:
            stop_tok = ref_ids[2]
            stopped = model(
                input_ids=input_ids,
                candidate_token_ids=candidates,
                rationale=True,
                rationale_guide_ids=guide_ids,
                rationale_stop_token_ids=[stop_tok],
                rationale_max_new_tokens=6,
            )
            assert stopped.rationale_ids[0].tolist() == ref_ids[:2]
            assert stopped.rationale_finish_reason[0] == "stop"


@pytest.mark.parametrize("causal", [False, True])
def test_hf_piccolo_padded_batch_rationale_matches_unpadded(monkeypatch, causal):
    torch = pytest.importorskip("torch")
    pytest.importorskip("transformers", minversion="5.19.0")
    monkeypatch.syspath_prepend(str(CHECKPOINT_SOURCE))
    from piccolo_checkpoint.piccolo_modeling import PiccoloModel

    torch.manual_seed(7)
    model = PiccoloModel(_tiny_hf_config(causal=causal, loop=False)).eval()
    row0 = torch.tensor([[1, 2, 3, 4]], dtype=torch.long)
    row1 = torch.tensor([[5, 6, 7, 8, 9, 10]], dtype=torch.long)
    batched_ids = torch.tensor([[1, 2, 3, 4, 0, 0], [5, 6, 7, 8, 9, 10]], dtype=torch.long)
    batched_mask = torch.tensor([[1, 1, 1, 1, 0, 0], [1, 1, 1, 1, 1, 1]], dtype=torch.long)
    candidates = torch.tensor([[11, 12], [13, 14]], dtype=torch.long)

    with torch.inference_mode():
        batched = model(
            input_ids=batched_ids,
            attention_mask=batched_mask,
            candidate_token_ids=candidates,
            rationale=True,
            rationale_guide_ids=[15, 16],
            rationale_stop_token_ids=[31],
            rationale_max_new_tokens=4,
        )
        single0 = model(
            input_ids=row0,
            candidate_token_ids=candidates[0:1],
            rationale=True,
            rationale_guide_ids=[15, 16],
            rationale_stop_token_ids=[31],
            rationale_max_new_tokens=4,
        )
        single1 = model(
            input_ids=row1,
            candidate_token_ids=candidates[1:2],
            rationale=True,
            rationale_guide_ids=[15, 16],
            rationale_stop_token_ids=[31],
            rationale_max_new_tokens=4,
        )
        assert batched.rationale_ids[0].tolist() == single0.rationale_ids[0].tolist()
        assert batched.rationale_ids[1].tolist() == single1.rationale_ids[0].tolist()
        assert batched.rationale_finish_reason == (
            single0.rationale_finish_reason[0],
            single1.rationale_finish_reason[0],
        )


@pytest.mark.parametrize("causal", [False, True])
def test_hf_piccolo_loop_rationale_and_vision_reuse(monkeypatch, causal):
    torch = pytest.importorskip("torch")
    pytest.importorskip("transformers", minversion="5.19.0")
    monkeypatch.syspath_prepend(str(CHECKPOINT_SOURCE))
    from piccolo_checkpoint.piccolo_loop_modeling import PiccoloLoopModel

    torch.manual_seed(13)
    model = PiccoloLoopModel(_tiny_hf_config(causal=causal, loop=True)).eval()
    input_ids = torch.tensor([[1, 2, 3, 4, 5]], dtype=torch.long)
    candidates = torch.tensor([[6, 7]], dtype=torch.long)
    guide_ids = [8, 9]

    with torch.inference_mode():
        baseline = model(input_ids=input_ids, candidate_token_ids=candidates)
        selected = int(candidates[0, baseline.probabilities[0].argmax()].item())
        full = model(
            input_ids=input_ids,
            candidate_token_ids=candidates,
            rationale=True,
            rationale_guide_ids=guide_ids,
            rationale_stop_token_ids=[31],
            rationale_max_new_tokens=5,
        )
        torch.testing.assert_close(baseline.logits, full.logits, rtol=1e-5, atol=1e-6)
        ref_ids, ref_reason = _reference_prefix_lm_decode(
            model, input_ids, selected, guide_ids, {31}, 5
        )
        assert full.rationale_ids[0].tolist() == ref_ids
        assert full.rationale_finish_reason[0] == ref_reason


@pytest.mark.parametrize("loop", [False, True])
@pytest.mark.parametrize("causal", [False, True])
def test_hf_multimodal_rationale_runs_vision_once_and_preserves_mrope(
    monkeypatch, causal, loop
):
    torch = pytest.importorskip("torch")
    pytest.importorskip("transformers", minversion="5.19.0")
    monkeypatch.syspath_prepend(str(CHECKPOINT_SOURCE))
    from piccolo_checkpoint.piccolo_loop_modeling import PiccoloLoopModel
    from piccolo_checkpoint.piccolo_modeling import PiccoloModel

    torch.manual_seed(29)
    cfg = _tiny_hf_config(causal=causal, loop=loop, backend="sdpa")
    cfg.image_token_id = 30
    model = (PiccoloLoopModel if loop else PiccoloModel)(cfg).eval()

    vision_calls = 0
    original_get_image_features = model.model.get_image_features

    def counted_get_image_features(*args, **kwargs):
        nonlocal vision_calls
        vision_calls += 1
        return original_get_image_features(*args, **kwargs)

    monkeypatch.setattr(model.model, "get_image_features", counted_get_image_features)

    # One 4x4 patch grid -> 16 patches, spatial_merge_size=2 -> 4 image tokens (id=30).
    input_ids = torch.tensor([[1, 2, 30, 30, 30, 30, 3, 4]], dtype=torch.long)
    mm_token_type_ids = torch.tensor([[0, 0, 1, 1, 1, 1, 0, 0]], dtype=torch.int32)
    image_grid_thw = torch.tensor([[1, 4, 4]], dtype=torch.long)
    # Qwen3.5 vision patch_embed input dim = in_channels(3) * temporal_patch_size(1) * patch_size(2)^2 = 12.
    pixel_values = torch.randn((16, 12), dtype=torch.float32)
    candidates = torch.tensor([[5, 6]], dtype=torch.long)

    with torch.inference_mode():
        baseline = model(
            input_ids=input_ids,
            pixel_values=pixel_values,
            image_grid_thw=image_grid_thw,
            mm_token_type_ids=mm_token_type_ids,
            candidate_token_ids=candidates,
        )
        assert vision_calls == 1
        vision_calls = 0
        out = model(
            input_ids=input_ids,
            pixel_values=pixel_values,
            image_grid_thw=image_grid_thw,
            mm_token_type_ids=mm_token_type_ids,
            candidate_token_ids=candidates,
            rationale=True,
            rationale_guide_ids=[7, 8],
            rationale_stop_token_ids=[31],
            rationale_max_new_tokens=4,
        )
        assert vision_calls == 1
        torch.testing.assert_close(baseline.logits, out.logits, rtol=1e-5, atol=1e-6)
        torch.testing.assert_close(baseline.probabilities, out.probabilities, rtol=1e-5, atol=1e-6)
        assert out.rationale_ids is not None
        assert len(out.rationale_ids) == 1
        assert out.rationale_finish_reason[0] in ("stop", "length")


@pytest.mark.parametrize("loop", [False, True])
@pytest.mark.parametrize("causal", [False, True])
def test_hf_rationale_bfloat16_preserves_scoring_and_decodes(monkeypatch, causal, loop):
    torch = pytest.importorskip("torch")
    pytest.importorskip("transformers", minversion="5.19.0")
    monkeypatch.syspath_prepend(str(CHECKPOINT_SOURCE))
    from piccolo_checkpoint.piccolo_loop_modeling import PiccoloLoopModel
    from piccolo_checkpoint.piccolo_modeling import PiccoloModel

    torch.manual_seed(31)
    cfg = _tiny_hf_config(causal=causal, loop=loop, backend="sdpa")
    cfg.image_token_id = 30
    model = (PiccoloLoopModel if loop else PiccoloModel)(cfg).to(torch.bfloat16).eval()

    input_ids = torch.tensor([[1, 2, 30, 30, 30, 30, 3, 4]], dtype=torch.long)
    mm_token_type_ids = torch.tensor([[0, 0, 1, 1, 1, 1, 0, 0]], dtype=torch.int32)
    image_grid_thw = torch.tensor([[1, 4, 4]], dtype=torch.long)
    pixel_values = torch.randn((16, 12), dtype=torch.bfloat16)
    candidates = torch.tensor([[5, 6, 7]], dtype=torch.long)

    with torch.inference_mode():
        off = model(
            input_ids=input_ids,
            pixel_values=pixel_values,
            image_grid_thw=image_grid_thw,
            mm_token_type_ids=mm_token_type_ids,
            candidate_token_ids=candidates,
        )
        on = model(
            input_ids=input_ids,
            pixel_values=pixel_values,
            image_grid_thw=image_grid_thw,
            mm_token_type_ids=mm_token_type_ids,
            candidate_token_ids=candidates,
            rationale=True,
            rationale_guide_ids=[8, 9],
            rationale_stop_token_ids=[31],
            rationale_max_new_tokens=4,
        )
        torch.testing.assert_close(off.logits, on.logits, rtol=0, atol=1e-5)
        torch.testing.assert_close(off.probabilities, on.probabilities, rtol=0, atol=1e-5)
        assert on.logits.dtype == torch.float32
        assert on.probabilities.dtype == torch.float32
        assert on.rationale_ids is not None
        assert on.rationale_finish_reason[0] in ("stop", "length")


def test_hf_advanced_piccolo_inference_exposes_rationale(monkeypatch):
    torch = pytest.importorskip("torch")
    from transformers.feature_extraction_utils import BatchFeature

    monkeypatch.syspath_prepend(str(HF_ADVANCED_SOURCE))
    import piccolo_inference

    class DummyProcessor:
        def encode_request(self, payload, **options):
            return [
                SimpleNamespace(
                    question_id="q1",
                    option_keys=("false", "true"),
                    inputs=BatchFeature({"input_ids": torch.tensor([[1, 2, 3]])}),
                )
            ]

        def decode_rationale(self, token_ids):
            return f"decoded:{token_ids.tolist()}"

    class DummyModel:
        def __call__(self, **kwargs):
            return SimpleNamespace(
                logits=torch.tensor([[0.1, 0.9]]),
                probabilities=torch.tensor([[0.2, 0.8]]),
                rationale_ids=(torch.tensor([11, 12]),),
                rationale_finish_reason=("stop",),
            )

    runner = object.__new__(piccolo_inference.PiccoloInference)
    runner.device = torch.device("cpu")
    runner.ocr = None
    runner.merge_size = 2
    runner.processor = DummyProcessor()
    runner.model = DummyModel()

    preds = runner.predict({"state": "s", "questions": {"q1": {"type": "noul"}}})
    assert len(preds) == 1
    assert preds[0].rationale == "decoded:[11, 12]"
    assert preds[0].rationale_finish_reason == "stop"
