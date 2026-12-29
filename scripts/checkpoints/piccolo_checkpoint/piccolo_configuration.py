"""HF configuration identities for Piccolo's complete-prompt classifier."""

import math

from transformers.models.qwen3_5.configuration_qwen3_5 import Qwen3_5Config, Qwen3_5TextConfig


class PiccoloTextConfig(Qwen3_5TextConfig):
    model_type = "piccolo_qwen3_5_text"

    def __init__(self, is_causal=None, **kwargs):
        if is_causal is not None and type(is_causal) is not bool:
            raise ValueError("text_config.is_causal must be a boolean")
        super().__init__(is_causal=False if is_causal is None else is_causal, **kwargs)


class PiccoloConfig(Qwen3_5Config):
    model_type = "piccolo_qwen3_5"
    sub_configs = {**Qwen3_5Config.sub_configs, "text_config": PiccoloTextConfig}

    def __init__(self, decision_temperature=1.0, **kwargs):
        super().__init__(**kwargs)
        if not math.isfinite(decision_temperature) or decision_temperature <= 0:
            raise ValueError("decision_temperature must be finite and positive")
        self.decision_temperature = decision_temperature


PiccoloConfig.register_for_auto_class()
