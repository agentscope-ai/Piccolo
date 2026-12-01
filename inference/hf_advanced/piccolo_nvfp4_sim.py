"""Simulate NVFP4 weights and activations for accuracy evaluation on Hopper."""

import torch
from torch import nn
from torch.nn import functional as F
from transformers.integrations.nvfp4 import _is_nvfp4_compatible
from transformers.quantizers.base import HfQuantizer
from transformers.quantizers.quantizers_utils import should_convert_module

from piccolo_quantization import NVFP4_EXCLUSIONS


_FP8_MAX = torch.finfo(torch.float8_e4m3fn).max
_FP4_MAX = 6.0
_BLOCK_SIZE = 16


def _global_scale(tensor):
    minimum, maximum = torch.aminmax(tensor)
    magnitude = torch.maximum(-minimum.float(), maximum.float())
    return (magnitude / (_FP8_MAX * _FP4_MAX)).clamp_min(torch.finfo(torch.float32).tiny)


class _NVFP4Grid(nn.Module):
    def __init__(self, device):
        super().__init__()
        self.register_buffer("levels", torch.tensor([0, 0.5, 1, 1.5, 2, 3, 4, 6], device=device))
        self.register_buffer("midpoints", (self.levels[:-1] + self.levels[1:]) / 2)

    def forward(self, tensor, global_scale):
        blocks = tensor.float().reshape(-1, _BLOCK_SIZE)
        block_scales = blocks.abs().amax(dim=-1, keepdim=True) / (_FP4_MAX * global_scale)
        block_scales = block_scales.clamp(max=_FP8_MAX).to(torch.float8_e4m3fn).float()
        scales = block_scales * global_scale
        magnitude = blocks.abs() / torch.where(scales == 0, 1.0, scales)
        codes = torch.bucketize(magnitude, self.midpoints)
        # At a midpoint, choose the even E2M1 encoding.
        ties = magnitude == self.midpoints[codes.clamp(max=6)]
        codes = codes + ((codes % 2 == 1) & (codes < 7) & ties)
        rounded = torch.copysign(self.levels[codes] * scales, blocks)
        return rounded.reshape(tensor.shape).to(tensor.dtype)


class _SimulatedLinear(nn.Module):
    def __init__(self, linear, grid):
        super().__init__()
        self.grid = grid
        self.register_buffer("weight", linear.weight.detach())
        scale = _global_scale(self.weight)
        for rows in self.weight.split(256):
            rows.copy_(grid(rows, scale))

    def forward(self, inputs):
        return F.linear(self.grid(inputs, _global_scale(inputs)), self.weight)


@torch.no_grad()
def apply_nvfp4_simulation(model):
    exclusions = HfQuantizer.get_modules_to_not_convert(
        model, NVFP4_EXCLUSIONS, model._keep_in_fp32_modules
    )
    grid = _NVFP4Grid(model.device)
    for name, module in list(model.named_modules()):
        if should_convert_module(name, exclusions) and _is_nvfp4_compatible(module):
            parent, _, child = name.rpartition(".")
            model.get_submodule(parent).set_submodule(child, _SimulatedLinear(module, grid))
