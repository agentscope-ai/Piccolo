"""Causality, padding, loop and export regression tests for checkpoint sources."""
from pathlib import Path
import json
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts/checkpoints'))
import torch
from piccolo_checkpoint.piccolo_configuration import PiccoloTextConfig
from piccolo_checkpoint.piccolo_modeling import PiccoloTextModel
from piccolo_checkpoint.piccolo_loop_configuration import PiccoloLoopTextConfig
from piccolo_checkpoint.piccolo_loop_modeling import PiccoloLoopTextModel
from piccolo_checkpoint.checkpoint import write_hf_inference_assets, read_hf_inference_assets


def tiny(mode, loop=False, backend='sdpa'):
    cls = PiccoloLoopTextConfig if loop else PiccoloTextConfig
    cfg = cls(vocab_size=32, hidden_size=32, intermediate_size=64,
              num_hidden_layers=2, num_attention_heads=4, num_key_value_heads=2,
              head_dim=8, layer_types=['linear_attention', 'full_attention'],
              linear_conv_kernel_dim=4, linear_key_head_dim=8, linear_value_head_dim=8,
              linear_num_key_heads=2, linear_num_value_heads=4,
              rope_parameters={'rope_type': 'default', 'rope_theta': 10000.,
                               'partial_rotary_factor': 1., 'mrope_section': [1, 1, 2]},
              is_causal=mode)
    cfg._attn_implementation = backend
    if loop:
        cfg.loop_section = {'blocks': [{'layers': [0, 2], 'alphas': [1., .375]}]}
    return cfg


@pytest.mark.parametrize('causal', [False, True])
@pytest.mark.parametrize('loop', [False, True])
def test_future_tokens_and_padding(causal, loop):
    torch.manual_seed(19)
    torch.set_num_threads(2)
    model = (PiccoloLoopTextModel if loop else PiccoloTextModel)(tiny(causal, loop)).eval()
    first = torch.tensor([[1, 2, 3, 4, 5, 6]])
    second = torch.tensor([[1, 2, 3, 9, 10, 11]])
    with torch.inference_mode():
        a = model(first).last_hidden_state
        b = model(second).last_hidden_state
        # Alter future content: earlier representations must stay identical only in causal mode.
        if causal:
            torch.testing.assert_close(a[:, :3], b[:, :3], rtol=1e-5, atol=1e-6)
        else:
            assert (a[:, :3] - b[:, :3]).abs().max() > 1e-5
        padded = torch.cat([first, torch.tensor([[30, 31]])], dim=1)
        mask = torch.tensor([[1, 1, 1, 1, 1, 1, 0, 0]])
        c = model(padded, attention_mask=mask).last_hidden_state
        torch.testing.assert_close(a, c[:, :6], rtol=1e-4, atol=1e-5)
    assert all(l.self_attn.is_causal == causal for l in model.layers
               if l.block_type == 'full_attention')


@pytest.mark.parametrize('causal', [False, True])
def test_config_roundtrip_and_masks(tmp_path, causal):
    cfg = tiny(causal, backend='eager')
    cfg.save_pretrained(tmp_path)
    recovered = PiccoloTextConfig.from_pretrained(tmp_path)
    assert recovered.is_causal is causal
    model = PiccoloTextModel(cfg)
    masks = model._prepare_attention_masks(torch.zeros(1, 4, 32), torch.tensor([[1, 1, 1, 0]]), None)
    full = masks['full_attention'].expand(1, 1, 4, 4)
    assert full[0, 0, 0, 3] < -1e10  # Padding remains masked.
    assert (full[0, 0, 0, 1] < -1e10).item() == causal
    assert full[0, 0, 2, 0] == 0


def test_defaults_aliases_and_invalid_configs():
    assert PiccoloTextConfig().is_causal is False
    assert PiccoloTextConfig(v43_attention_mode='causal').is_causal is True
    assert 'v43_attention_mode' not in PiccoloTextConfig(v43_attention_mode='causal').to_dict()
    for args in [dict(is_causal='false'), dict(is_causal=1), dict(v43_attention_mode='other'),
                 dict(is_causal=False, v43_attention_mode='causal')]:
        with pytest.raises(ValueError):
            PiccoloTextConfig(**args)


@pytest.mark.parametrize('source_type,source_flag,requested,expected', [
    ('qwen3_5', True, None, False),
    ('qwen3_5', True, 'causal', True),
    ('piccolo_qwen3_5', None, None, False),
    ('piccolo_qwen3_5', True, None, True),
    ('piccolo_qwen3_5', True, 'bidirectional', False),
])
def test_export_mode(tmp_path, source_type, source_flag, requested, expected):
    text = {'hidden_size': 32}
    if source_flag is not None:
        text['is_causal'] = source_flag
    (tmp_path / 'config.json').write_text(json.dumps({'model_type': source_type, 'text_config': text}))
    (tmp_path / 'preprocessor_config.json').write_text(json.dumps({'size': {}}))
    write_hf_inference_assets(tmp_path, template='{{ messages }}',
                             image_size={'shortest_edge': 65536, 'longest_edge': 1638400},
                             attention_mode=requested)
    saved = json.loads((tmp_path / 'config.json').read_text())
    assert saved['text_config']['is_causal'] is expected
    metadata, _ = read_hf_inference_assets(tmp_path)
    assert metadata['attention_mode'] == ('causal' if expected else 'bidirectional')
