"""Native HF Piccolo: configurable full attention, causal GDN, no decoding cache."""

from dataclasses import dataclass

import torch
from transformers import AutoModel
from transformers.cache_utils import DynamicCache
from transformers.masking_utils import create_causal_mask, create_recurrent_attention_mask
from transformers.models.qwen3_5.modeling_qwen3_5 import (
    Qwen3_5ForConditionalGeneration,
    Qwen3_5TextModel,
)
from transformers.utils import ModelOutput

from .common_inputs import SystemOneMultiChoiceQuestion
from .piccolo_configuration import PiccoloConfig, PiccoloTextConfig


@dataclass
class CandidateOutput(ModelOutput):
    logits: torch.Tensor | None = None
    probabilities: torch.Tensor | None = None
    rationale_ids: tuple[torch.Tensor, ...] | None = None
    rationale_finish_reason: tuple[str, ...] | None = None
    choices: list[str] | None = None


def _normalize_stop_token_ids(stop_token_ids, model) -> set[int]:
    if stop_token_ids is None:
        raw = getattr(getattr(model, "generation_config", None), "eos_token_id", None)
        if raw is None:
            raw = getattr(model.config.text_config, "eos_token_id", None)
    else:
        raw = stop_token_ids
    if isinstance(raw, torch.Tensor):
        values = raw.reshape(-1).tolist()
    elif isinstance(raw, (list, tuple, set)):
        values = list(raw)
    elif raw is None:
        values = []
    else:
        values = [raw]
    resolved = {int(token_id) for token_id in values if token_id is not None and int(token_id) >= 0}
    if not resolved:
        raise ValueError("Rationale requires at least one stop token id")
    return resolved


def _normalize_guide_token_ids(guide_token_ids) -> list[int]:
    if guide_token_ids is None:
        return []
    if isinstance(guide_token_ids, torch.Tensor):
        return [int(token_id) for token_id in guide_token_ids.reshape(-1).tolist()]
    return [int(token_id) for token_id in guide_token_ids]


def _step_position_ids(text_positions: torch.Tensor, rope_deltas: torch.Tensor | None) -> torch.Tensor:
    """Build [4, batch, seq_len] positions carrying text indices and 3D M-RoPE indices."""
    mrope = text_positions.unsqueeze(0).expand(3, -1, -1)
    if rope_deltas is not None:
        mrope = mrope + rope_deltas.to(device=text_positions.device, dtype=text_positions.dtype).unsqueeze(0)
    return torch.cat([text_positions.unsqueeze(0), mrope], dim=0)


class PiccoloTextModel(Qwen3_5TextModel):
    config_class = PiccoloTextConfig
    _supports_flash_attn = False

    def __init__(self, config):
        super().__init__(config)
        for layer in self.layers:
            if layer.block_type == "full_attention":
                layer.self_attn.is_causal = config.is_causal

    def _prepare_attention_masks(
        self,
        embeds,
        attention_mask,
        position_ids,
        *,
        past_key_values=None,
        prompt_lengths=None,
    ):
        if isinstance(attention_mask, dict):
            raise ValueError("Piccolo constructs its own full/GDN masks")
        batch, q_len = embeds.shape[:2]
        past_len = 0 if past_key_values is None else past_key_values.get_seq_length()
        kv_len = past_len + q_len
        if attention_mask is not None and attention_mask.shape != (batch, kv_len):
            raise ValueError("Piccolo attention_mask must be a 2D padding mask")
        text_positions = (
            position_ids[0]
            if position_ids is not None and position_ids.ndim == 3 and position_ids.shape[0] == 4
            else None
        )
        if past_len > 0:
            # Suffix steps are always causal and may attend to the entire cached prompt.
            # Build an explicit 4D mask so SDPA never falls back to layer.self_attn.is_causal=False.
            rows = torch.arange(past_len, kv_len, device=embeds.device).unsqueeze(-1)
            cols = torch.arange(kv_len, device=embeds.device).unsqueeze(0)
            allowed = (cols <= rows).unsqueeze(0).expand(batch, -1, -1)
            if attention_mask is not None:
                allowed = allowed & attention_mask[:, None, :].bool()
            full = torch.zeros((batch, 1, q_len, kv_len), dtype=embeds.dtype, device=embeds.device)
            full = full.masked_fill(~allowed.unsqueeze(1), torch.finfo(embeds.dtype).min)
        elif self.config.is_causal:
            # Use the native implementation for padding and backend-specific
            # causal-mask handling. GDN remains causal in either mode.
            full = create_causal_mask(
                config=self.config,
                inputs_embeds=embeds,
                attention_mask=attention_mask,
                past_key_values=None,
                position_ids=text_positions,
            )
        elif prompt_lengths is not None:
            # Prefix-LM mask: prompt tokens attend bidirectionally within the prompt;
            # suffix tokens attend causally to the prompt and preceding suffix tokens.
            lengths = torch.as_tensor(prompt_lengths, device=embeds.device, dtype=torch.long)
            if lengths.shape != (batch,):
                raise ValueError("prompt_lengths must have shape [batch]")
            cols = torch.arange(q_len, device=embeds.device)
            rows = cols.unsqueeze(-1)
            visible = (cols < lengths[:, None, None]) | (cols <= rows)
            if attention_mask is not None:
                visible = visible & attention_mask[:, None, :].bool()
            full = torch.zeros((batch, 1, q_len, q_len), dtype=embeds.dtype, device=embeds.device)
            full = full.masked_fill(~visible.unsqueeze(1), torch.finfo(embeds.dtype).min)
        else:
            # Explicitly disable causality, including backends whose default
            # comes from the inherited Qwen architecture.
            full = torch.zeros((batch, 1, 1, q_len), dtype=embeds.dtype, device=embeds.device)
            if attention_mask is not None:
                full = full.masked_fill(
                    ~attention_mask[:, None, None, :].bool(), torch.finfo(embeds.dtype).min
                )

        recurrent = create_recurrent_attention_mask(
            config=self.config,
            inputs_embeds=embeds,
            attention_mask=attention_mask,
            past_key_values=past_key_values,
            position_ids=text_positions,
        )
        return {"full_attention": full, "linear_attention": recurrent}

    def forward(
        self,
        input_ids=None,
        attention_mask=None,
        position_ids=None,
        past_key_values=None,
        inputs_embeds=None,
        use_cache=False,
        prompt_lengths=None,
        **kwargs,
    ):
        embeds = inputs_embeds if inputs_embeds is not None else self.embed_tokens(input_ids)
        if use_cache and past_key_values is None:
            past_key_values = DynamicCache(config=self.config)
        masks = self._prepare_attention_masks(
            embeds,
            attention_mask,
            position_ids,
            past_key_values=past_key_values,
            prompt_lengths=prompt_lengths,
        )
        return super().forward(
            input_ids=input_ids,
            inputs_embeds=inputs_embeds,
            attention_mask=masks,
            position_ids=position_ids,
            past_key_values=past_key_values,
            use_cache=use_cache,
            **kwargs,
        )


# Only the custom text config is registered; native Qwen mappings are untouched.
AutoModel.register(PiccoloTextConfig, PiccoloTextModel, exist_ok=True)


class PiccoloModel(Qwen3_5ForConditionalGeneration):
    config_class = PiccoloConfig
    _supports_flash_attn = False

    @classmethod
    def can_generate(cls):
        return False

    def __init__(self, config):
        # AutoConfig and AutoModel may load their relative modules in separate
        # dynamic-code contexts. Use this module's text config registration.
        config.text_config = PiccoloTextConfig(**config.text_config.to_dict())
        super().__init__(config)

    def _score_candidates(self, hidden, attention_mask, candidate_token_ids):
        if attention_mask is None:
            positions = torch.full((hidden.shape[0],), hidden.shape[1] - 1, device=hidden.device)
        else:
            if attention_mask.ndim != 2 or not attention_mask.bool().any(-1).all():
                raise ValueError("Each candidate prompt must have at least one real token")
            indices = torch.arange(hidden.shape[1], device=hidden.device)
            positions = (
                indices.expand_as(attention_mask)
                .masked_fill(~attention_mask.bool(), -1)
                .max(-1)
                .values
            )
        readout = hidden[torch.arange(hidden.shape[0], device=hidden.device), positions]
        ids = torch.as_tensor(candidate_token_ids, device=readout.device, dtype=torch.long)
        if ids.ndim == 1:
            ids = ids.unsqueeze(0).expand(hidden.shape[0], -1)
        if ids.ndim != 2 or ids.shape[0] != hidden.shape[0] or ids.shape[1] == 0:
            raise ValueError(
                "candidate_token_ids must have shape [candidates] or [batch, candidates]"
            )
        if (ids < 0).any() or (ids >= self.lm_head.weight.shape[0]).any():
            raise ValueError("Candidate token id is outside the model vocabulary")
        if any(row.unique().numel() != row.numel() for row in ids):
            raise ValueError("Candidate token ids must be distinct")
        # Project only candidate rows. Explicitly disable autocast so the
        # projection and softmax stay FP32 even inside a mixed-precision caller.
        with torch.autocast(device_type=readout.device.type, enabled=False):
            weights = self.lm_head.weight[ids].float()
            candidates = torch.bmm(weights, readout.float().unsqueeze(-1)).squeeze(-1)
            probabilities = (candidates / self.config.decision_temperature).softmax(-1)
        return candidates, probabilities, ids

    def _next_greedy_tokens(self, step_hidden: torch.Tensor) -> torch.Tensor:
        weight = getattr(self.lm_head, "weight", None)
        if weight is not None and step_hidden.dtype != weight.dtype:
            step_hidden = step_hidden.to(weight.dtype)
        logits = self.lm_head(step_hidden)
        values, tokens = logits.max(dim=-1)
        if not bool(torch.isfinite(values).all()):
            raise RuntimeError("Non-finite logits encountered during rationale decoding")
        return tokens

    def _decode_cached_suffix(
        self,
        *,
        past_key_values,
        prompt_length: int,
        rope_deltas: torch.Tensor | None,
        selected_token_ids: torch.Tensor,
        guide_token_ids: list[int],
        stop_token_ids: set[int],
        max_new_tokens: int,
    ) -> tuple[tuple[torch.Tensor, ...], tuple[str, ...]]:
        batch = selected_token_ids.shape[0]
        device = selected_token_ids.device
        prefix_steps = [selected_token_ids.unsqueeze(-1)]
        for token_id in guide_token_ids:
            prefix_steps.append(torch.full((batch, 1), token_id, dtype=torch.long, device=device))

        offset = prompt_length
        last_hidden = None
        for step_ids in prefix_steps:
            text_pos = torch.full((batch, 1), offset, dtype=torch.long, device=device)
            step_pos = _step_position_ids(text_pos, rope_deltas)
            step_out = self.model.language_model(
                input_ids=step_ids,
                attention_mask=None,
                position_ids=step_pos,
                past_key_values=past_key_values,
                use_cache=True,
            )
            last_hidden = step_out.last_hidden_state[:, -1]
            offset += 1

        generated: list[list[int]] = [[] for _ in range(batch)]
        finished = [False] * batch
        reasons = ["length"] * batch
        next_tokens = self._next_greedy_tokens(last_hidden)

        for step in range(max_new_tokens):
            for row in range(batch):
                if finished[row]:
                    continue
                token_id = int(next_tokens[row].item())
                if token_id in stop_token_ids:
                    finished[row] = True
                    reasons[row] = "stop"
                else:
                    generated[row].append(token_id)
            if all(finished) or step + 1 >= max_new_tokens:
                break
            text_pos = torch.full((batch, 1), offset, dtype=torch.long, device=device)
            step_pos = _step_position_ids(text_pos, rope_deltas)
            step_out = self.model.language_model(
                input_ids=next_tokens.unsqueeze(-1),
                attention_mask=None,
                position_ids=step_pos,
                past_key_values=past_key_values,
                use_cache=True,
            )
            next_tokens = self._next_greedy_tokens(step_out.last_hidden_state[:, -1])
            offset += 1

        return (
            tuple(torch.tensor(seq, dtype=torch.long, device=device) for seq in generated),
            tuple(reasons),
        )

    def _run_with_rationale(
        self,
        *,
        input_ids,
        attention_mask,
        candidate_token_ids,
        guide_token_ids: list[int],
        stop_token_ids: set[int],
        max_new_tokens: int,
        model_kwargs: dict,
    ) -> CandidateOutput:
        has_padding = attention_mask is not None and not bool(attention_mask.bool().all())
        if not has_padding:
            self.model.rope_deltas = None
            output = self.model(
                input_ids=input_ids,
                attention_mask=attention_mask,
                use_cache=True,
                **model_kwargs,
            )
            candidates, probabilities, ids = self._score_candidates(
                output.last_hidden_state, attention_mask, candidate_token_ids
            )
            selected = ids[
                torch.arange(ids.shape[0], device=ids.device), probabilities.argmax(dim=-1)
            ]
            rationale_ids, reasons = self._decode_cached_suffix(
                past_key_values=output.past_key_values,
                prompt_length=output.last_hidden_state.shape[1],
                rope_deltas=self.model.rope_deltas,
                selected_token_ids=selected,
                guide_token_ids=guide_token_ids,
                stop_token_ids=stop_token_ids,
                max_new_tokens=max_new_tokens,
            )
            return CandidateOutput(
                logits=candidates,
                probabilities=probabilities,
                rationale_ids=rationale_ids,
                rationale_finish_reason=reasons,
            )

        # Padded batches: score the full batch once, then run unpadded per-row cached decoding
        # so trailing pad tokens never corrupt GDN conv/recurrent state.
        self.model.rope_deltas = None
        output = self.model(
            input_ids=input_ids,
            attention_mask=attention_mask,
            use_cache=False,
            **model_kwargs,
        )
        candidates, probabilities, ids = self._score_candidates(
            output.last_hidden_state, attention_mask, candidate_token_ids
        )
        if any(
            model_kwargs.get(key) is not None
            for key in ("pixel_values", "pixel_values_videos", "image_grid_thw", "video_grid_thw")
        ):
            raise ValueError("Padded multimodal batches are not supported with rationale")
        selected = ids[torch.arange(ids.shape[0], device=ids.device), probabilities.argmax(dim=-1)]
        rationale_ids, reasons = [], []
        for row in range(ids.shape[0]):
            valid = attention_mask[row].bool()
            row_kwargs = dict(model_kwargs)
            row_input_ids = None
            if input_ids is not None:
                row_input_ids = input_ids[row : row + 1, valid]
            elif row_kwargs.get("inputs_embeds") is not None:
                row_kwargs["inputs_embeds"] = row_kwargs["inputs_embeds"][row : row + 1, valid]
            if row_kwargs.get("mm_token_type_ids") is not None:
                row_kwargs["mm_token_type_ids"] = row_kwargs["mm_token_type_ids"][row : row + 1, valid]
            self.model.rope_deltas = None
            row_out = self.model(
                input_ids=row_input_ids,
                attention_mask=None,
                use_cache=True,
                **row_kwargs,
            )
            row_ids, row_reasons = self._decode_cached_suffix(
                past_key_values=row_out.past_key_values,
                prompt_length=row_out.last_hidden_state.shape[1],
                rope_deltas=self.model.rope_deltas,
                selected_token_ids=selected[row : row + 1],
                guide_token_ids=guide_token_ids,
                stop_token_ids=stop_token_ids,
                max_new_tokens=max_new_tokens,
            )
            rationale_ids.append(row_ids[0])
            reasons.append(row_reasons[0])
        return CandidateOutput(
            logits=candidates,
            probabilities=probabilities,
            rationale_ids=tuple(rationale_ids),
            rationale_finish_reason=tuple(reasons),
        )

    def forward(
        self,
        input_ids=None,
        attention_mask=None,
        candidate_token_ids=None,
        *,
        multi_choice_keys=None,
        rationale: bool = False,
        rationale_guide_ids=None,
        rationale_stop_token_ids=None,
        rationale_max_new_tokens: int = 2048,
        **kwargs,
    ):
        if kwargs.get("use_cache") or kwargs.get("past_key_values") is not None:
            raise ValueError("Piccolo does not support incremental decoding")
        if kwargs.get("labels") is not None or candidate_token_ids is None:
            raise ValueError("Piccolo requires candidate_token_ids without training labels")
        kwargs.pop("logits_to_keep", None)
        kwargs.pop("use_cache", None)
        if rationale:
            if type(rationale_max_new_tokens) is not int or rationale_max_new_tokens <= 0:
                raise ValueError("rationale_max_new_tokens must be a positive integer")
            guide_ids = _normalize_guide_token_ids(rationale_guide_ids)
            stop_ids = _normalize_stop_token_ids(rationale_stop_token_ids, self)
            return self._run_with_rationale(
                input_ids=input_ids,
                attention_mask=attention_mask,
                candidate_token_ids=candidate_token_ids,
                guide_token_ids=guide_ids,
                stop_token_ids=stop_ids,
                max_new_tokens=rationale_max_new_tokens,
                model_kwargs=kwargs,
            )

        self.model.rope_deltas = None
        output = self.model(
            input_ids=input_ids, attention_mask=attention_mask, use_cache=False, **kwargs
        )
        candidates, probabilities, _ = self._score_candidates(
            output.last_hidden_state, attention_mask, candidate_token_ids
        )
        if multi_choice_keys is not None:
            # Each noul row is [false, true]. Return one binary logit per option.
            positive = probabilities[:, 1]
            scores = dict(zip(multi_choice_keys, positive.tolist(), strict=True))
            return CandidateOutput(
                logits=(candidates[:, 1] - candidates[:, 0]).unsqueeze(0),
                probabilities=positive.unsqueeze(0),
                choices=SystemOneMultiChoiceQuestion.select(scores),
            )
        return CandidateOutput(logits=candidates, probabilities=probabilities)

    def generate(self, *args, **kwargs):
        raise ValueError("Piccolo is a prompt classifier; use forward with candidate_token_ids")


PiccoloModel.register_for_auto_class("AutoModel")
