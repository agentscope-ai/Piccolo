"""Piccolo HTTP schema, responses and native SystemOne route binding."""

import asyncio
import math
from contextlib import asynccontextmanager

import torch
from fastapi import FastAPI, Request
from fastapi.responses import ORJSONResponse
from fastapi.routing import APIRoute
from sglang.srt.entrypoints.systemone.serving import (
    SystemOneServing,
    _choice_confidence,
    _normalized,
    _score_confidence,
)

from .encoding import PiccoloEncoder


def answer(question, option_keys, probabilities, question_id):
    kind = question.type
    if kind == "choice":
        names = list(question.criteria)
    elif kind == "noul":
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
    if kind == "noul":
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


class PiccoloServing(SystemOneServing):
    def __init__(self, chat_serving):
        super().__init__(chat_serving)
        self.encoder = PiccoloEncoder(self.tokenizer_manager)

    def _validate_request(self, request):
        if request.model != self.tokenizer_manager.served_model_name:
            return "Unknown served model"
        return None

    def _convert_to_internal_request(self, request, raw_request=None):
        encoded, standard_questions, grounding_tasks = self.encoder.encode_request(request)
        return encoded, (standard_questions, grounding_tasks, request.questions)

    async def _handle_non_streaming_request(self, adapted_request, processed, raw_request):
        standard_questions, grounding_tasks, questions = processed
        temperature = (
            1.0 if self.decision_config is None else self.decision_config["temperature"]
        )
        _, _, result = await self._score(
            adapted_request=adapted_request,
            raw_request=raw_request,
            temperature=temperature,
        )
        split = len(standard_questions)
        if len(result.scores) != split + len(grounding_tasks):
            raise RuntimeError("Scored batch length does not match encoded questions")
        answers = {
            key: answer(questions[key], option_keys, probabilities, key)
            for (key, option_keys), probabilities in zip(
                standard_questions, result.scores[:split], strict=True
            )
        }
        total_prompt_tokens = result.prompt_tokens
        if grounding_tasks:
            grounding_answers, extra_tokens = await self._run_grounding_rounds(
                grounding_tasks, result.scores[split:], raw_request, temperature
            )
            answers.update(grounding_answers)
            total_prompt_tokens += extra_tokens

        return ORJSONResponse(
            content={
                "model": self.tokenizer_manager.served_model_name,
                "answers": {key: answers[key] for key in questions},
                "usage": {"input_tokens": total_prompt_tokens, "output_tokens": 0},
            }
        )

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
