"""Piccolo HTTP schema, responses and native SystemOne route binding."""

import asyncio
import math
import uuid
from contextlib import asynccontextmanager

import orjson
import torch
from fastapi import FastAPI, Request
from fastapi.responses import ORJSONResponse, StreamingResponse
from fastapi.routing import APIRoute
from sglang.srt.entrypoints.systemone.serving import (
    SystemOneServing,
    _choice_confidence,
    _normalized,
    _score_confidence,
)

from .encoding import PiccoloEncoder
from .models.piccolo.adapter import RATIONALE_RID_PREFIX
from .plugin import adapter_of


def answer(question, option_keys, probabilities, question_id):
    kind = question.type
    if kind == "choice":
        names = list(question.criteria)
    elif kind in ("noul", "multi-choice"):
        names = ["true", "false"]
    else:
        names = [str(i) for i in range(len(question.criteria))]
    if (
        len(probabilities) != len(option_keys)
        or len(option_keys) != len(names)
        or set(option_keys) != set(names)
        or not all(math.isfinite(p) for p in probabilities)
    ):
        raise RuntimeError(f"question {question_id!r} scored invalid values")
    by_key = dict(zip(option_keys, probabilities, strict=True))
    if kind in ("noul", "multi-choice"):
        return {"type": "noul", "noul": by_key["true"]}
    by_key = {key: by_key[key] for key in names}
    probabilities = list(by_key.values())
    result = {"type": kind, "probabilities": by_key}
    normalized = _normalized(probabilities)
    if kind == "choice":
        result.update(
            choice=names[probabilities.index(max(probabilities))],
            confidence=_choice_confidence(normalized),
        )
    else:
        result.update(
            score=math.fsum(i * p for i, p in enumerate(probabilities)),
            confidence=_score_confidence(normalized),
            legend=dict(zip(names, question.criteria, strict=True)),
        )
    return result


def _step_grounding(task, probabilities) -> None:
    if len(probabilities) != task.expected_options or not all(
        math.isfinite(p) for p in probabilities
    ):
        raise RuntimeError(f"question {task.question_id!r} scored invalid values")
    task.grid.step(torch.tensor(probabilities, dtype=torch.float32))


def grounding_answer(task):
    result = task.grid.result
    if not isinstance(result, dict):
        raise RuntimeError(f"question {task.question_id!r} did not finish grounding")
    status = result.get("status")
    if status != "found":
        if status not in ("not_found", "ambiguous"):
            raise RuntimeError(
                f"question {task.question_id!r} returned invalid status {status!r}"
            )
        return {"type": task.kind, task.kind: None, "status": status, "confidence": None}
    if task.kind == "point":
        point = result.get("point")
        if not point or len(point) != 2 or not all(math.isfinite(v) for v in point):
            raise RuntimeError(f"question {task.question_id!r} produced invalid point")
        return {
            "type": "point",
            "point": {"x": float(point[0]), "y": float(point[1])},
            "confidence": None,
        }
    box = result.get("box")
    keys = ("top", "bottom", "left", "right")
    if not isinstance(box, dict) or any(
        key not in box or not math.isfinite(box[key]) for key in keys
    ):
        raise RuntimeError(f"question {task.question_id!r} produced invalid box")
    return {"type": "box", "box": {key: float(box[key]) for key in keys}, "confidence": None}


def _normalize_finish_reason(raw_reason, question_id: str) -> str:
    reason = raw_reason.get("type") if isinstance(raw_reason, dict) else raw_reason
    if reason in ("stop", "matched"):
        return "stop"
    if reason == "length":
        return "length"
    raise RuntimeError(
        f"question {question_id!r} rationale ended with invalid finish reason {raw_reason!r}"
    )


class PiccoloServing(SystemOneServing):
    def __init__(self, chat_serving):
        super().__init__(chat_serving)
        self.encoder = PiccoloEncoder(self.tokenizer_manager)

    def _supports_rationale(self) -> bool:
        model_config = getattr(self.tokenizer_manager, "model_config", None)
        adapter = adapter_of(model_config)
        if adapter is not None:
            return adapter.supports_rationale()
        if model_config is None:
            return False
        hf_config = getattr(model_config, "hf_config", None)
        if getattr(hf_config, "model_type", None) == "piccolo_qwen3_5_loop":
            return False
        hf_text_config = getattr(model_config, "hf_text_config", None)
        return bool(getattr(hf_text_config, "is_causal", False))

    def _validate_request(self, request):
        if request.model != self.tokenizer_manager.served_model_name:
            return "Unknown served model"
        if any(getattr(question, "rationale", False) for question in request.questions.values()):
            if not self._supports_rationale():
                return (
                    "Rationale in SGLang requires a causal non-loop Piccolo checkpoint "
                    "(text_config.is_causal=true)"
                )
            if (
                self.encoder.rationale_guide_ids is None
                or self.encoder.rationale_stop_token_ids is None
            ):
                return "Use a checkpoint exported with rationale support"
        return None

    def _convert_to_internal_request(self, request, raw_request=None):
        encoded, standard_questions, grounding_tasks, rationale_tasks = (
            self.encoder.encode_request(request)
        )
        return encoded, (
            standard_questions,
            grounding_tasks,
            rationale_tasks,
            request.questions,
        )

    async def _score_questions(self, adapted_request, processed, raw_request):
        standard_questions, grounding_tasks, _, questions = processed
        temperature = (
            getattr(self.tokenizer_manager.model_config.hf_config, "decision_temperature", 1.0)
            if self.decision_config is None else self.decision_config["temperature"]
        )
        _, _, result = await self._score(
            adapted_request=adapted_request,
            raw_request=raw_request,
            temperature=temperature,
        )
        split = len(standard_questions)
        if len(result.scores) != split + len(grounding_tasks):
            raise RuntimeError("Scored batch length does not match encoded questions")
        answers = {}
        for (key, option, option_keys), probabilities in zip(
            standard_questions, result.scores[:split], strict=True
        ):
            scored = answer(questions[key], option_keys, probabilities, key)
            if option is None:
                answers[key] = scored
                continue
            group = answers.setdefault(key, {"type": "multi-choice", "probabilities": {}})
            group["probabilities"][option] = scored["noul"]
        for key, group in answers.items():
            if group["type"] == "multi-choice":
                group["choices"] = questions[key].select(group["probabilities"])
        return result, answers, temperature

    async def _handle_non_streaming_request(self, adapted_request, processed, raw_request):
        scored = await self._score_questions(adapted_request, processed, raw_request)
        return await self._finish_request(processed, raw_request, *scored)

    async def _handle_streaming_request(self, adapted_request, processed, raw_request):
        result, answers, temperature = await self._score_questions(
            adapted_request, processed, raw_request
        )

        async def events():
            if answers:
                initial = {"model": self.tokenizer_manager.served_model_name, "answers": answers}
                yield b"event: answers\ndata: " + orjson.dumps(initial) + b"\n\n"
            try:
                response = await self._finish_request(
                    processed, raw_request, result, answers, temperature
                )
            except Exception as exc:
                error = self.create_streaming_error_response(str(exc), "InternalServerError", 500)
                yield f"event: error\ndata: {error}\n\n"
                return
            yield b"event: result\ndata: " + response.body + b"\n\n"

        return StreamingResponse(
            events(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    async def _finish_request(self, processed, raw_request, result, answers, temperature):
        standard_questions, grounding_tasks, rationale_tasks, questions = processed
        split = len(standard_questions)
        total_prompt_tokens = result.prompt_tokens
        total_output_tokens = 0
        if grounding_tasks:
            grounding_answers, extra_tokens = await self._run_grounding_rounds(
                grounding_tasks, result.scores[split:], raw_request, temperature
            )
            answers.update(grounding_answers)
            total_prompt_tokens += extra_tokens
        if rationale_tasks:
            rationale_results, extra_input_tokens, extra_output_tokens = (
                await self._run_rationale(
                    rationale_tasks, result.scores[:split], raw_request
                )
            )
            for question_id, (text, finish_reason) in rationale_results.items():
                answers[question_id]["rationale"] = text
                answers[question_id]["rationale_finish_reason"] = finish_reason
            total_prompt_tokens += extra_input_tokens
            total_output_tokens += extra_output_tokens

        return ORJSONResponse(
            content={
                "model": self.tokenizer_manager.served_model_name,
                "answers": {key: answers[key] for key in questions},
                "usage": {
                    "input_tokens": total_prompt_tokens,
                    "output_tokens": total_output_tokens,
                },
            }
        )

    async def _generate_one_rationale(self, task, selected_index, raw_request):
        from sglang.srt.managers.io_struct import GenerateReqInput

        full_ids, full_media = self.encoder.build_rationale_input(task, selected_index)
        gen_request = GenerateReqInput(
            input_ids=full_ids,
            image_data=full_media or None,
            sampling_params={
                "temperature": 0.0,
                "max_new_tokens": task.max_new_tokens,
                "stop_token_ids": self.encoder.rationale_stop_token_ids,
                "skip_special_tokens": True,
            },
            rid=f"{RATIONALE_RID_PREFIX}{uuid.uuid4().hex}",
            stream=False,
        )
        final = None
        async for chunk in self.tokenizer_manager.generate_request(gen_request, raw_request):
            final = chunk
        if not isinstance(final, dict):
            raise RuntimeError(f"question {task.question_id!r} rationale returned no output")
        text = final.get("text")
        if not isinstance(text, str):
            raise RuntimeError(f"question {task.question_id!r} rationale returned invalid text")
        meta = final.get("meta_info") or {}
        finish_reason = _normalize_finish_reason(meta.get("finish_reason"), task.question_id)
        prompt_tokens = int(meta.get("prompt_tokens", len(full_ids)))
        completion_tokens = int(meta.get("completion_tokens", 0))
        return task.question_id, text, finish_reason, prompt_tokens, completion_tokens

    async def _run_rationale(self, tasks, standard_scores, raw_request):
        selected_indices = []
        for task in tasks:
            probabilities = standard_scores[task.score_index]
            if len(probabilities) != len(task.candidate_token_ids):
                raise RuntimeError(f"question {task.question_id!r} scored invalid values")
            selected_indices.append(max(range(len(probabilities)), key=probabilities.__getitem__))
        outputs = await asyncio.gather(
            *(
                self._generate_one_rationale(task, selected_index, raw_request)
                for task, selected_index in zip(tasks, selected_indices, strict=True)
            )
        )
        results = {}
        extra_input_tokens = 0
        extra_output_tokens = 0
        for question_id, text, finish_reason, prompt_tokens, completion_tokens in outputs:
            results[question_id] = (text, finish_reason)
            extra_input_tokens += prompt_tokens
            extra_output_tokens += completion_tokens
        return results, extra_input_tokens, extra_output_tokens

    async def _run_grounding_rounds(self, tasks, initial_scores, raw_request, temperature):
        for task, probabilities in zip(tasks, initial_scores, strict=True):
            _step_grounding(task, probabilities)
        extra_prompt_tokens = 0
        active = [task for task in tasks if not task.grid.done]
        while active:
            next_batch = await asyncio.to_thread(self.encoder.encode_grids, active)
            _, _, round_result = await self._score(
                adapted_request=next_batch,
                raw_request=raw_request,
                temperature=temperature,
            )
            extra_prompt_tokens += round_result.prompt_tokens
            if len(round_result.scores) != len(active):
                raise RuntimeError("Scored grounding batch length does not match active questions")
            for task, probabilities in zip(active, round_result.scores, strict=True):
                _step_grounding(task, probabilities)
            active = [task for task in active if not task.grid.done]
        return {task.question_id: grounding_answer(task) for task in tasks}, extra_prompt_tokens


def bind_systemone_adapter(app: FastAPI, serving) -> None:
    async def decisions(request, raw_request: Request):
        return await raw_request.app.state.systemone_serving.handle_request(request, raw_request)

    decisions.__annotations__["request"] = serving.encoder.request_schema
    for index, route in enumerate(app.router.routes):
        if (
            isinstance(route, APIRoute)
            and route.path == "/v1/systemone"
            and "POST" in route.methods
        ):
            app.router.routes[index] = APIRoute(
                route.path,
                decisions,
                methods=route.methods,
                dependencies=route.dependencies,
                response_class=route.response_class,
                response_model=route.response_model,
                name=route.name,
                tags=route.tags,
                summary=route.summary,
                description=route.description,
                responses=route.responses,
                deprecated=route.deprecated,
                include_in_schema=route.include_in_schema,
                operation_id=route.operation_id,
                openapi_extra=route.openapi_extra,
            )
            app.state.systemone_serving = serving
            app.openapi_schema = None
            return
    raise RuntimeError("SGLang SystemOne route is unavailable")


def install_lifespan():
    from sglang.srt.entrypoints import http_server

    app = http_server.app
    if getattr(app.state, "_piccolo_lifespan_installed", False):
        return
    original = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(app):
        # Native startup creates chat serving and starts its warmup thread. That
        # thread waits for the HTTP listener, which starts only after we yield.
        async with original(app) as state:
            from .plugin import adapter_of

            adapter = adapter_of(http_server.get_global_state().tokenizer_manager.model_config)
            if adapter is not None:
                serving = adapter.create_serving(app.state.openai_serving_chat)
                bind_systemone_adapter(app, serving)
            yield state

    app.router.lifespan_context = lifespan
    app.state._piccolo_lifespan_installed = True
