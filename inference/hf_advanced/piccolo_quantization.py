"""Native NVFP4 model loading and FP8 GDN projections."""

from threading import Lock

import torch
from torch import nn
from transformers import AutoModel


# Transformers temporarily changes the process-wide default dtype while constructing models.
MODEL_LOAD_LOCK = Lock()

PRECISIONS = ("bf16", "nvfp4", "nvfp4-sim")
NVFP4_EXCLUSIONS = ["lm_head", r".*\.linear_attn(?:\.|$)"]
_GDN_PROJECTIONS = frozenset({"in_proj_qkv", "in_proj_z", "in_proj_a", "in_proj_b", "out_proj"})
_FP8_DTYPE = torch.float8_e4m3fn
_FP8_MAX = torch.finfo(_FP8_DTYPE).max


def validate_precision(precision, device):
    if precision not in PRECISIONS:
        raise ValueError(f"Unsupported precision {precision!r}. Choose from {', '.join(PRECISIONS)}.")
    if precision == "bf16":
        return
    minimum = 10 if precision == "nvfp4" else 9
    if device.type != "cuda" or torch.cuda.get_device_capability(device)[0] < minimum:
        hardware = "Blackwell (SM100+)" if minimum == 10 else "Hopper or newer (SM90+)"
        raise ValueError(f"{precision} requires a CUDA GPU with {hardware}.")


def _quantize_fp8(tensor):
    minimum, maximum = torch.aminmax(tensor)
    scale = torch.maximum(-minimum.float(), maximum.float()) / _FP8_MAX
    scale = scale.clamp_min(torch.finfo(torch.float32).tiny)
    quantized = (tensor.float() / scale).clamp(-_FP8_MAX, _FP8_MAX).to(_FP8_DTYPE)
    return quantized.contiguous(), scale.reshape(1)


class _GDNFP8Linear(nn.Module):
    def __init__(self, linear):
        super().__init__()
        weight, scale = _quantize_fp8(linear.weight)
        self.register_buffer("weight", weight)
        self.register_buffer("weight_scale", scale)

    def forward(self, inputs):
        x = inputs.reshape(-1, self.weight.shape[1])
        quantized, scale = _quantize_fp8(x)
        result = torch._scaled_mm(
            quantized, self.weight.T, scale, self.weight_scale, out_dtype=inputs.dtype
        )
        return result.view(*inputs.shape[:-1], self.weight.shape[0])


@torch.no_grad()
def _quantize_gdn(model):
    for name, module in list(model.named_modules()):
        if name.rsplit(".", 1)[-1] != "linear_attn":
            continue
        for child, linear in list(module.named_children()):
            if child in _GDN_PROJECTIONS:
                setattr(module, child, _GDNFP8Linear(linear))


def load_model(model_path, device, dtype, precision):
    """Load the local checkpoint on the target device at the requested precision.

    Hold the shared lock during Transformers loading, which can temporarily change
    the process-wide default dtype. Device transfers and quantization performed
    after loading operate on this model instance and run outside the lock.
    """
    options = {
        "trust_remote_code": True,
        "local_files_only": True,
        "dtype": dtype,
        "attn_implementation": "sdpa",
    }
    with MODEL_LOAD_LOCK:
        if precision == "nvfp4":
            from transformers import NVFP4Config

            model = AutoModel.from_pretrained(
                model_path, device_map={"": device},
                quantization_config=NVFP4Config(modules_to_not_convert=NVFP4_EXCLUSIONS),
                **options,
            )
        else:
            model = AutoModel.from_pretrained(model_path, **options)
    if precision != "nvfp4":
        model = model.to(device)
    if precision == "nvfp4-sim":
        from piccolo_nvfp4_sim import apply_nvfp4_simulation

        apply_nvfp4_simulation(model)
    if precision != "bf16":
        _quantize_gdn(model)
    return model.eval()
