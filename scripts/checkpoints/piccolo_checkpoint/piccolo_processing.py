"""Frozen Piccolo request processor for text and image candidate scoring."""

from collections.abc import Mapping
from dataclasses import dataclass

import torch
from PIL import Image
from transformers.feature_extraction_utils import BatchFeature
from transformers.models.qwen3_vl.processing_qwen3_vl import Qwen3VLProcessor

from .common_inputs import (
    JevRequest,
    PreparedDecision,
    PreparedRequest,
    prepare_decision,
    prepare_request,
)
from .common_media import EncodedImages, encode_prompt, prompt_encoding_kwargs
from .piccolo_grounding import AdaptiveGrid
from .piccolo_images import load_request_images, map_unique_images, normalize_image
from .piccolo_ocr import DETECTOR_ID, MAX_IMAGE_PIXELS, RECOGNIZER_ID, TorchOCR


RATIONALE_GUIDE = "\n\n接下来分析原因："
RATIONALE_MAX_NEW_TOKENS = 2048


@dataclass
class EncodedDecision:
    question_id: str
    option_keys: tuple[str, ...]
    inputs: BatchFeature
    rationale: bool = False


class PiccoloProcessor(Qwen3VLProcessor):
    @staticmethod
    def load_ocr(detector=DETECTOR_ID, recognizer=RECOGNIZER_ID, *, device="cpu"):
        """Load the optional OCR backend from local directories or the local Hub cache."""
        return TorchOCR(detector, recognizer, device=device)

    def __init__(
        self,
        image_processor=None,
        tokenizer=None,
        video_processor=None,
        chat_template=None,
        max_length=None,
        **kwargs,
    ):
        super().__init__(image_processor, tokenizer, video_processor, chat_template=chat_template)
        self.max_length = self.tokenizer.model_max_length if max_length is None else max_length
        if type(self.max_length) is not int or self.max_length <= 0:
            raise ValueError("max_length must be a positive integer")

    def __call__(self, payload=None, *, question_key=None, **kwargs):
        if isinstance(payload, dict) and "questions" in payload:
            ocr = kwargs.pop("ocr", None)
            if kwargs.pop("return_tensors", "pt") != "pt" or kwargs:
                raise ValueError('Decision encoding accepts only return_tensors="pt"')
            if question_key is None:
                if len(payload["questions"]) != 1:
                    raise ValueError(
                        "Select question_key or use encode_request for multiple questions"
                    )
                question_key = next(iter(payload["questions"]))
            return self.encode_question(payload, question_key, ocr=ocr).inputs
        if payload is not None:
            kwargs["text"] = payload
        return super().__call__(**kwargs)

    def adaptive_grid(
        self, image: Image.Image, instruction: str, *, prior_actions=None, history=None
    ) -> AdaptiveGrid:
        """Start a click-point search over a screenshot using up to eight decisions."""
        return AdaptiveGrid(self, image, instruction, prior_actions=prior_actions, history=history)

    def encode_request(
        self,
        payload: JevRequest | PreparedRequest,
        *,
        question_keys=None,
        images: Mapping[str, Image.Image] | None = None,
        ocr: TorchOCR | Mapping[str, str] | None = None,
    ) -> list[EncodedDecision]:
        """Encode questions in order, optionally reusing images keyed by asset ID."""
        return self._encode_questions(payload, question_keys, images, ocr)

    def encode_question(
        self,
        payload: JevRequest | PreparedRequest,
        question_key: str,
        *,
        images: Mapping[str, Image.Image] | None = None,
        ocr: TorchOCR | Mapping[str, str] | None = None,
    ) -> EncodedDecision:
        """Encode one question from a raw request or reuse its prepared data."""
        return self._encode_questions(payload, (question_key,), images, ocr)[0]

    def _encode_questions(self, payload, question_keys, images, ocr):
        request = payload if isinstance(payload, PreparedRequest) else prepare_request(payload)
        keys = list(request.payload["questions"] if question_keys is None else question_keys)
        request, groups = request.expand_multi_choice()
        decisions = [
            prepare_decision(request, subkey)
            for key in keys
            for subkey in (groups[key].values() if key in groups else (key,))
        ]
        kwargs = prompt_encoding_kwargs(self)
        asset_order = decisions[0].prompt.asset_order
        if images is None:
            images = load_request_images(request.image_sources)
        images, ocr_texts = self.prepare_media({key: images[key] for key in asset_order}, ocr=ocr)
        if images:
            pixels = self.image_processor(images=list(images.values()), **kwargs["images_kwargs"])
        else:
            pixels = {}
        encoded_images = EncodedImages(asset_order, pixels)
        items = [
            self._encode_decision(decision, encoded_images, kwargs["text_kwargs"], ocr_texts)
            for decision in decisions
        ]
        if not groups:
            return items
        by_id = {item.question_id: item for item in items}
        return [
            self._batch_multi_choice(key, groups[key], by_id) if key in groups else by_id[key]
            for key in keys
        ]

    def _batch_multi_choice(self, key, options, by_id):
        """Batch the binary prompts as rows, preserving their individual image order."""
        rows = [by_id[subkey].inputs for subkey in options.values()]
        batch = BatchFeature({"multi_choice_keys": tuple(options)})
        for name in rows[0]:
            if name in ("input_ids", "attention_mask", "mm_token_type_ids"):
                batch[name] = torch.nn.utils.rnn.pad_sequence(
                    [row[name][0] for row in rows],
                    batch_first=True,
                    padding_value=self.tokenizer.pad_token_id if name == "input_ids" else 0,
                )
            else:
                batch[name] = torch.cat([row[name] for row in rows])
        return EncodedDecision(key, tuple(options), batch)

    def prepare_media(self, images, *, ocr=None):
        """Normalize decoded images and resolve OCR, sharing pixels when the limits agree."""
        if not images:
            return images, None if isinstance(ocr, TorchOCR) else ocr
        limit = self.image_processor.size["longest_edge"]
        normalized = map_unique_images(images, lambda image: normalize_image(image, limit))
        if isinstance(ocr, TorchOCR):
            ocr = ocr.recognize(normalized if limit == MAX_IMAGE_PIXELS else images)
        return normalized, ocr

    def rationale_guide_token_ids(self) -> list[int]:
        """Tokenize the fixed rationale guide prefix without special tokens."""
        return list(self.tokenizer.encode(RATIONALE_GUIDE, add_special_tokens=False))

    def rationale_stop_token_ids(self) -> list[int]:
        """Resolve stop token IDs, including <|im_end|> and the tokenizer EOS token(s)."""
        stop_ids: list[int] = []
        im_end = self.tokenizer.convert_tokens_to_ids("<|im_end|>")
        if isinstance(im_end, int) and im_end >= 0 and im_end != self.tokenizer.unk_token_id:
            stop_ids.append(im_end)
        eos = self.tokenizer.eos_token_id
        eos_values = eos if isinstance(eos, (list, tuple, set)) else ([] if eos is None else [eos])
        for token_id in eos_values:
            if isinstance(token_id, int) and token_id >= 0 and token_id not in stop_ids:
                stop_ids.append(token_id)
        if not stop_ids:
            raise ValueError("Tokenizer defines no stop token ID for rationale")
        return stop_ids

    def rationale_max_new_tokens(
        self,
        prompt_length: int,
        *,
        guide_length: int | None = None,
        max_length: int | None = None,
    ) -> int:
        """Clip the default rationale token budget to the remaining context length."""
        limit = self.max_length if max_length is None else max_length
        extra = len(self.rationale_guide_token_ids()) if guide_length is None else guide_length
        remaining = limit - prompt_length - 1 - extra
        if remaining <= 0:
            raise ValueError("Piccolo prompt leaves no context budget for rationale")
        return min(RATIONALE_MAX_NEW_TOKENS, remaining)

    def decode_rationale(self, token_ids) -> str:
        """Decode one generated rationale token sequence to text."""
        if isinstance(token_ids, torch.Tensor):
            if token_ids.ndim == 2 and token_ids.shape[0] == 1:
                token_ids = token_ids[0]
            elif token_ids.ndim != 1:
                raise ValueError("decode_rationale expects a 1D token sequence")
            ids = token_ids.tolist()
        else:
            ids = list(token_ids)
        return self.tokenizer.decode(ids, skip_special_tokens=True)

    def _encode_decision(self, decision: PreparedDecision, images: EncodedImages, text_kwargs, ocr_texts):
        encoded = encode_prompt(
            self,
            decision,
            pixels=images.for_order(decision.prompt.asset_order),
            text_kwargs=text_kwargs,
            ocr_texts=ocr_texts,
        )
        tokens = encoded["input_ids"][0].tolist()
        if not tokens or len(tokens) > self.max_length:
            raise ValueError("Piccolo prompt exceeds max_length; no truncation")
        ids = [
            self.tokenizer.convert_tokens_to_ids(candidate.label)
            for candidate in decision.candidates
        ]
        if len(set(ids)) != len(ids) or any(
            self.tokenizer.encode(candidate.label, add_special_tokens=False) != [token_id]
            for candidate, token_id in zip(decision.candidates, ids, strict=True)
        ):
            raise ValueError("Piccolo candidates must be distinct single-token labels")
        encoded["mm_token_type_ids"] = torch.tensor(self.create_mm_token_type_ids([tokens]))
        encoded["candidate_token_ids"] = torch.tensor([ids], dtype=torch.long)
        if decision.rationale:
            guide_ids = self.rationale_guide_token_ids()
            stop_ids = self.rationale_stop_token_ids()
            encoded["rationale"] = True
            encoded["rationale_guide_ids"] = torch.tensor(guide_ids, dtype=torch.long)
            encoded["rationale_stop_token_ids"] = torch.tensor(stop_ids, dtype=torch.long)
            encoded["rationale_max_new_tokens"] = self.rationale_max_new_tokens(
                len(tokens), guide_length=len(guide_ids)
            )
        option_keys = tuple(candidate.key for candidate in decision.candidates)
        return EncodedDecision(
            decision.prompt.question_key,
            option_keys,
            BatchFeature(encoded),
            rationale=decision.rationale,
        )


PiccoloProcessor.register_for_auto_class()
