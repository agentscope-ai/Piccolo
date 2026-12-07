"""HF configuration identities for Piccolo's complete-prompt classifier."""

from transformers.models.qwen3_5.configuration_qwen3_5 import Qwen3_5Config, Qwen3_5TextConfig


class PiccoloTextConfig(Qwen3_5TextConfig):
    model_type = "piccolo_qwen3_5_text"

    def __init__(self, is_causal=None, v43_attention_mode=None, **kwargs):
        # Preserve historical Piccolo behavior when no mode is declared. The
        # legacy field is accepted on input, but new exports need only one flag.
        if is_causal is not None and type(is_causal) is not bool:
            raise ValueError("text_config.is_causal must be a boolean")
        if v43_attention_mode is not None:
            if v43_attention_mode not in ("causal", "bidir", "bidirectional"):
                raise ValueError("Invalid legacy v43_attention_mode")
            legacy_causal = v43_attention_mode == "causal"
            if is_causal is not None and is_causal != legacy_causal:
                raise ValueError("Conflicting text attention settings")
            is_causal = legacy_causal
        super().__init__(is_causal=False if is_causal is None else is_causal, **kwargs)


class PiccoloConfig(Qwen3_5Config):
    model_type = "piccolo_qwen3_5"
    sub_configs = {**Qwen3_5Config.sub_configs, "text_config": PiccoloTextConfig}


PiccoloConfig.register_for_auto_class()
