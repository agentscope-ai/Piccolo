"""Independent full-prompt recurrence, with one parameter set per physical layer."""

import torch
from transformers import AutoModel
from transformers.modeling_outputs import BaseModelOutputWithPooling
from transformers.models.qwen3_5.modeling_qwen3_5 import (
    Qwen3_5ForConditionalGeneration,
    Qwen3_5ModelOutputWithPast,
    Qwen3_5VisionModel,
    get_vision_attention_seqlens,
    get_vision_interpolation_indices_and_weights,
    get_vision_position_ids,
)

from .loop_utils import execution_segments, mix_hidden
from .piccolo_loop_configuration import (
    PiccoloLoopConfig,
    PiccoloLoopTextConfig,
    PiccoloLoopVisionConfig,
)
from .piccolo_modeling import (
    CandidateOutput,
    PiccoloModel,
    PiccoloTextModel,
    _step_position_ids,
)


class PiccoloLoopTextModel(PiccoloTextModel):
    config_class = PiccoloLoopTextConfig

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
        if use_cache or past_key_values is not None:
            raise ValueError("PiccoloLoop requires complete prompts without a KV/GDN cache")
        if (input_ids is None) == (inputs_embeds is None):
            raise ValueError("Specify exactly one of input_ids or inputs_embeds")
        hidden = self.embed_tokens(input_ids) if inputs_embeds is None else inputs_embeds
        batch, length = hidden.shape[:2]
        if position_ids is None:
            position_ids = torch.arange(length, device=hidden.device)[None, None].expand(
                4, batch, -1
            )
        elif position_ids.ndim == 2:
            position_ids = position_ids[None].expand(4, -1, -1)
        text_positions = position_ids[0] if position_ids.shape[0] == 4 else None
        rotary_positions = position_ids[1:] if text_positions is not None else position_ids
        masks = self._prepare_attention_masks(
            hidden, attention_mask, position_ids, prompt_lengths=prompt_lengths
        )
        rotary = self.rotary_emb(hidden, rotary_positions)
        for start, end, alphas in execution_segments(len(self.layers), self.config.loop_section):
            for alpha in alphas:
                before = hidden
                for index in range(start, end):
                    hidden = self.layers[index](
                        hidden,
                        position_embeddings=rotary,
                        attention_mask=masks[self.config.layer_types[index]],
                        position_ids=text_positions,
                        past_key_values=None,
                        use_cache=False,
                        **kwargs,
                    )
                # Ordinary segments have no fusion, matching native BF16 boundaries.
                if len(alphas) > 1 or alpha != 1:
                    hidden = mix_hidden(before, hidden, alpha)
        return Qwen3_5ModelOutputWithPast(last_hidden_state=self.norm(hidden), past_key_values=None)


class PiccoloLoopVisionModel(Qwen3_5VisionModel):
    config_class = PiccoloLoopVisionConfig

    def forward(self, hidden_states, grid_thw, **kwargs):
        indices, weights = get_vision_interpolation_indices_and_weights(
            grid_thw,
            num_grid_per_side=self.num_grid_per_side,
            mode=self.interpolation_mode,
            align_corners=self.interpolation_align_corners,
            spatial_merge_size=self.spatial_merge_size,
            kwargs=kwargs,
        )
        positions = get_vision_position_ids(grid_thw, self.spatial_merge_size, kwargs=kwargs)
        cu_seqlens, max_seqlen = get_vision_attention_seqlens(grid_thw, self.config, kwargs=kwargs)
        hidden = self.patch_embed(hidden_states)
        hidden = hidden + (self.pos_embed(indices) * weights[:, :, None]).sum(1).to(hidden.dtype)
        rotary = self.rotary_pos_emb(hidden, positions)
        for start, end, alphas in execution_segments(len(self.blocks), self.config.loop_section):
            for alpha in alphas:
                before = hidden
                for index in range(start, end):
                    hidden = self.blocks[index](
                        hidden,
                        cu_seqlens=cu_seqlens,
                        max_seqlen=max_seqlen,
                        position_embeddings=rotary,
                        **kwargs,
                    )
                if len(alphas) > 1 or alpha != 1:
                    hidden = mix_hidden(before, hidden, alpha)
        return BaseModelOutputWithPooling(
            last_hidden_state=hidden, pooler_output=self.merger(hidden)
        )


AutoModel.register(PiccoloLoopTextConfig, PiccoloLoopTextModel, exist_ok=True)
AutoModel.register(PiccoloLoopVisionConfig, PiccoloLoopVisionModel, exist_ok=True)


class PiccoloLoopModel(PiccoloModel):
    config_class = PiccoloLoopConfig

    def __init__(self, config):
        # Rebind dynamic AutoConfig instances to this module's local AutoModel registrations.
        config.text_config = PiccoloLoopTextConfig(**config.text_config.to_dict())
        config.vision_config = PiccoloLoopVisionConfig(**config.vision_config.to_dict())
        Qwen3_5ForConditionalGeneration.__init__(self, config)

    def _prepare_prompt_embeds_and_positions(self, input_ids, attention_mask, model_kwargs):
        """Encode multimodal inputs once so loop post-reasoning steps do not rerun ViT."""
        inputs_embeds = model_kwargs.get("inputs_embeds")
        if inputs_embeds is None:
            inputs_embeds = self.model.get_input_embeddings()(input_ids)
        pixel_values = model_kwargs.get("pixel_values")
        image_grid_thw = model_kwargs.get("image_grid_thw")
        if pixel_values is not None:
            image_outputs = self.model.get_image_features(
                pixel_values, image_grid_thw, return_dict=True
            )
            image_embeds = torch.cat(image_outputs.pooler_output, dim=0).to(
                inputs_embeds.device, inputs_embeds.dtype
            )
            image_mask, _ = self.model.get_placeholder_mask(
                input_ids, inputs_embeds=inputs_embeds, image_features=image_embeds
            )
            inputs_embeds = inputs_embeds.masked_scatter(image_mask, image_embeds)
        pixel_values_videos = model_kwargs.get("pixel_values_videos")
        video_grid_thw = model_kwargs.get("video_grid_thw")
        if pixel_values_videos is not None:
            video_outputs = self.model.get_video_features(
                pixel_values_videos, video_grid_thw, return_dict=True
            )
            video_embeds = torch.cat(video_outputs.pooler_output, dim=0).to(
                inputs_embeds.device, inputs_embeds.dtype
            )
            _, video_mask = self.model.get_placeholder_mask(
                input_ids, inputs_embeds=inputs_embeds, video_features=video_embeds
            )
            inputs_embeds = inputs_embeds.masked_scatter(video_mask, video_embeds)
        position_ids = model_kwargs.get("position_ids")
        if position_ids is None:
            position_ids = self.model.compute_3d_position_ids(
                input_ids=input_ids,
                image_grid_thw=image_grid_thw,
                video_grid_thw=video_grid_thw,
                inputs_embeds=inputs_embeds,
                attention_mask=attention_mask,
                past_key_values=None,
                mm_token_type_ids=model_kwargs.get("mm_token_type_ids"),
            )
        return inputs_embeds, position_ids

    def _run_with_post_reasoning(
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
        self.model.rope_deltas = None
        prompt_embeds, prompt_position_ids = self._prepare_prompt_embeds_and_positions(
            input_ids, attention_mask, model_kwargs
        )
        rope_deltas = self.model.rope_deltas
        lang_kwargs = {
            key: value
            for key, value in model_kwargs.items()
            if key
            not in {
                "inputs_embeds",
                "position_ids",
                "pixel_values",
                "pixel_values_videos",
                "image_grid_thw",
                "video_grid_thw",
                "mm_token_type_ids",
            }
        }
        output = self.model.language_model(
            input_ids=None,
            inputs_embeds=prompt_embeds,
            attention_mask=attention_mask,
            position_ids=prompt_position_ids,
            use_cache=False,
            **lang_kwargs,
        )
        candidates, probabilities, ids = self._score_candidates(
            output.last_hidden_state, attention_mask, candidate_token_ids
        )
        selected = ids[torch.arange(ids.shape[0], device=ids.device), probabilities.argmax(dim=-1)]

        device = prompt_embeds.device
        batch = prompt_embeds.shape[0]
        reasoning_ids, reasons = [], []
        for row in range(batch):
            if attention_mask is not None:
                valid = attention_mask[row].bool()
                row_prompt_embeds = prompt_embeds[row : row + 1, valid]
                if prompt_position_ids is None:
                    row_prompt_pos = None
                elif prompt_position_ids.ndim == 2:
                    row_prompt_pos = prompt_position_ids[row : row + 1, valid]
                else:
                    row_prompt_pos = prompt_position_ids[:, row : row + 1, valid]
            else:
                row_prompt_embeds = prompt_embeds[row : row + 1]
                if prompt_position_ids is None:
                    row_prompt_pos = None
                elif prompt_position_ids.ndim == 2:
                    row_prompt_pos = prompt_position_ids[row : row + 1]
                else:
                    row_prompt_pos = prompt_position_ids[:, row : row + 1]
            prompt_len = row_prompt_embeds.shape[1]
            if row_prompt_pos is None:
                row_prompt_pos = torch.arange(prompt_len, device=device)[None, None].expand(
                    4, 1, -1
                )
            elif row_prompt_pos.ndim == 2:
                row_prompt_pos = row_prompt_pos[None].expand(4, -1, -1)
            elif row_prompt_pos.shape[0] == 3:
                text_pos = torch.arange(prompt_len, device=device)[None, None]
                row_prompt_pos = torch.cat([text_pos, row_prompt_pos], dim=0)

            row_delta = rope_deltas[row : row + 1] if rope_deltas is not None else None
            prompt_lengths = torch.tensor([prompt_len], dtype=torch.long, device=device)
            suffix_ids = [int(selected[row].item()), *guide_token_ids]
            generated: list[int] = []
            finish_reason = "length"

            for _ in range(max_new_tokens):
                suffix_tensor = torch.tensor([suffix_ids], dtype=torch.long, device=device)
                suffix_embeds = self.model.language_model.embed_tokens(suffix_tensor)
                full_embeds = torch.cat([row_prompt_embeds, suffix_embeds], dim=1)
                suffix_text_pos = torch.arange(
                    prompt_len, prompt_len + len(suffix_ids), dtype=torch.long, device=device
                ).unsqueeze(0)
                suffix_pos = _step_position_ids(suffix_text_pos, row_delta)
                full_pos = torch.cat([row_prompt_pos, suffix_pos], dim=-1)
                step_out = self.model.language_model(
                    input_ids=None,
                    inputs_embeds=full_embeds,
                    attention_mask=None,
                    position_ids=full_pos,
                    prompt_lengths=prompt_lengths,
                    use_cache=False,
                    **lang_kwargs,
                )
                token_id = int(self._next_greedy_tokens(step_out.last_hidden_state[:, -1])[0].item())
                if token_id in stop_token_ids:
                    finish_reason = "stop"
                    break
                generated.append(token_id)
                suffix_ids.append(token_id)

            reasoning_ids.append(torch.tensor(generated, dtype=torch.long, device=device))
            reasons.append(finish_reason)

        return CandidateOutput(
            logits=candidates,
            probabilities=probabilities,
            post_reasoning_ids=tuple(reasoning_ids),
            post_reasoning_finish_reason=tuple(reasons),
        )


PiccoloLoopModel.register_for_auto_class("AutoModel")
