"""Native HF Piccolo: configurable full attention, causal GDN, no decoding cache."""

from dataclasses import dataclass

import torch
from transformers import AutoModel
from transformers.masking_utils import create_causal_mask, create_recurrent_attention_mask
from transformers.models.qwen3_5.modeling_qwen3_5 import (
    Qwen3_5ForConditionalGeneration,
    Qwen3_5TextModel,
)
from transformers.utils import ModelOutput

from .piccolo_configuration import PiccoloConfig, PiccoloTextConfig


@dataclass
class CandidateOutput(ModelOutput):
    logits: torch.Tensor | None = None
    probabilities: torch.Tensor | None = None


class PiccoloTextModel(Qwen3_5TextModel):
    config_class = PiccoloTextConfig
    _supports_flash_attn = False

    def __init__(self, config):
        super().__init__(config)
        for layer in self.layers:
            if layer.block_type == "full_attention":
                layer.self_attn.is_causal = config.is_causal

    def _prepare_attention_masks(self, embeds, attention_mask, position_ids):
        if isinstance(attention_mask, dict):
            raise ValueError("Piccolo constructs its own full/GDN masks")
        batch, length = embeds.shape[:2]
        if attention_mask is not None and attention_mask.shape != (batch, length):
            raise ValueError("Piccolo attention_mask must be a 2D padding mask")
        text_positions = (
            position_ids[0]
            if position_ids is not None and position_ids.ndim == 3 and position_ids.shape[0] == 4
            else None
        )
        if self.config.is_causal:
            # Use the native implementation for padding and backend-specific
            # causal-mask handling. GDN remains causal in either mode.
            full = create_causal_mask(
                config=self.config,
                inputs_embeds=embeds,
                attention_mask=attention_mask,
                past_key_values=None,
                position_ids=text_positions,
            )
        else:
            # Explicitly disable causality, including backends whose default
            # comes from the inherited Qwen architecture.
            full = torch.zeros((batch, 1, 1, length), dtype=embeds.dtype, device=embeds.device)
            if attention_mask is not None:
                full = full.masked_fill(
                    ~attention_mask[:, None, None, :].bool(), torch.finfo(embeds.dtype).min
                )
        recurrent = create_recurrent_attention_mask(
            config=self.config,
            inputs_embeds=embeds,
            attention_mask=attention_mask,
            past_key_values=None,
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
        **kwargs,
    ):
        if use_cache or past_key_values is not None:
            raise ValueError("Piccolo requires independent complete prompts without a KV cache")
        embeds = inputs_embeds if inputs_embeds is not None else self.embed_tokens(input_ids)
        masks = self._prepare_attention_masks(embeds, attention_mask, position_ids)
        return super().forward(
            input_ids=input_ids,
            inputs_embeds=inputs_embeds,
            attention_mask=masks,
            position_ids=position_ids,
            past_key_values=None,
            use_cache=False,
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

    def forward(self, input_ids=None, attention_mask=None, candidate_token_ids=None, **kwargs):
        if kwargs.get("use_cache") or kwargs.get("past_key_values") is not None:
            raise ValueError("Piccolo does not support incremental decoding")
        if kwargs.get("labels") is not None or candidate_token_ids is None:
            raise ValueError("Piccolo requires candidate_token_ids without training labels")
        kwargs.pop("logits_to_keep", None)
        kwargs.pop("use_cache", None)
        self.model.rope_deltas = None
        output = self.model(
            input_ids=input_ids, attention_mask=attention_mask, use_cache=False, **kwargs
        )
        hidden = output.last_hidden_state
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
            probabilities = candidates.softmax(-1)
        return CandidateOutput(logits=candidates, probabilities=probabilities)

    def generate(self, *args, **kwargs):
        raise ValueError("Piccolo is a prompt classifier; use forward with candidate_token_ids")


PiccoloModel.register_for_auto_class("AutoModel")
