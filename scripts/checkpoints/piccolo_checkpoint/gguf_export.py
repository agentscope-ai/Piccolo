"""Export a standard Piccolo checkpoint as a text-only GGUF."""

import json
import os
import subprocess
import sys
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory

from .checkpoint import _validate_checkpoint

GGUF_OUTTYPES = ("bf16", "q8_0", "q4_k_m")
TOKENIZER_FILES = (
    "tokenizer.json",
    "tokenizer.model",
    "vocab.json",
    "merges.txt",
    "added_tokens.json",
    "special_tokens_map.json",
)


def _write_gguf(source, output, config, template, processor):
    import gguf
    import torch
    from conversion.qwen import Qwen3_5TextModel
    from transformers import Qwen3_5Config
    from .piccolo_configuration import PiccoloTextConfig

    causal = PiccoloTextConfig(**config["text_config"]).is_causal

    # Select the Qwen3.5 tensor layout without rewriting the HF checkpoint.
    config["architectures"] = ["Qwen3_5ForConditionalGeneration"]
    config["model_type"] = "qwen3_5"
    config.pop("auto_map", None)
    config["text_config"].pop("architectures", None)
    config["text_config"]["model_type"] = "qwen3_5_text"
    config = Qwen3_5Config.from_dict(config).to_dict()
    text_config = config["text_config"]
    # Preserve the source checkpoint's declared full-attention mode.
    text_config["is_causal"] = causal

    package = type(processor).__module__.rpartition(".")[0]
    labels = list(import_module(".common_inputs", package).DEFAULT_CHOICE_LABELS)
    tokenizer = processor.tokenizer
    token_ids = tokenizer.convert_tokens_to_ids(labels)
    if len(set(token_ids)) != len(labels) or any(
        not isinstance(token_id, int)
        or not 0 <= token_id < text_config["vocab_size"]
        or tokenizer.encode(label, add_special_tokens=False) != [token_id]
        for label, token_id in zip(labels, token_ids, strict=True)
    ):
        raise ValueError("Piccolo candidate labels must be distinct single tokens")

    class PiccoloGGUF(Qwen3_5TextModel):
        model_arch = Qwen3_5TextModel.model_arch
        no_mtp = True

    view = output.parent / "qwen"
    view.mkdir()
    (view / "config.json").write_text(json.dumps(config), encoding="utf-8")
    tokenizer_config = json.loads(
        (source / "tokenizer_config.json").read_text(encoding="utf-8")
    )
    for key in ("auto_map", "chat_template"):
        tokenizer_config.pop(key, None)
    (view / "tokenizer_config.json").write_text(
        json.dumps(tokenizer_config), encoding="utf-8"
    )
    for path in (
        *source.glob("model*.safetensors"),
        *(source / name for name in (*TOKENIZER_FILES, "model.safetensors.index.json")),
    ):
        if path.is_file():
            (view / path.name).symlink_to(path)

    with torch.inference_mode():
        model = PiccoloGGUF(
            view,
            gguf.LlamaFileType.MOSTLY_BF16,
            output,
            hparams=config,
            model_name=source.name,
        )
        model.dir_model_card = source
        writer = model.gguf_writer
        writer.add_array(
            "qwen35.attention.recurrent_layers",
            [layer == "linear_attention" for layer in text_config["layer_types"]],
        )
        writer.add_uint32("piccolo.decision.version", 1)
        writer.add_string("piccolo.decision.prompt_template", template)
        writer.add_array("piccolo.decision.candidate_labels", labels)
        writer.add_array("piccolo.decision.candidate_token_ids", token_ids)
        writer.add_float32("piccolo.decision.temperature", 1.0)
        writer.add_uint32(
            "piccolo.decision.max_length",
            min(processor.max_length, text_config["max_position_embeddings"]),
        )
        model.write()


def convert_gguf(source, output, *, llama_cpp, outtype="bf16", llama_quantize=None):
    """Convert a local standard checkpoint using a local llama.cpp checkout."""
    source = Path(source).resolve()
    output = Path(output)
    output = output.parent.resolve() / output.name
    llama_cpp = Path(llama_cpp).resolve()
    if output.suffix.lower() != ".gguf" or output.exists() or output.is_symlink():
        raise ValueError("GGUF output must be a new .gguf file")
    if source in output.parents:
        raise ValueError("Write the GGUF outside the source checkpoint")
    if (
        not (llama_cpp / "conversion/qwen.py").is_file()
        or not (llama_cpp / "gguf-py/gguf/gguf_writer.py").is_file()
    ):
        raise ValueError("--llama-cpp-dir must point to a llama.cpp source checkout")

    outtype = outtype.lower()
    if outtype not in GGUF_OUTTYPES:
        raise ValueError(f"Unsupported GGUF output type: {outtype}")
    quantizer = None
    if outtype != "bf16":
        binary = "llama-quantize.exe" if os.name == "nt" else "llama-quantize"
        quantizer = Path(llama_quantize or llama_cpp / "build/bin" / binary).resolve()
        if not quantizer.is_file() or not os.access(quantizer, os.X_OK):
            raise ValueError(
                f"Build llama-quantize or pass --llama-quantize-bin. Missing: {quantizer}"
            )

    child_env = os.environ.copy()
    python_path = str(Path(__file__).resolve().parents[1])
    if inherited_path := child_env.get("PYTHONPATH"):
        python_path += os.pathsep + inherited_path
    child_env["PYTHONPATH"] = python_path
    with TemporaryDirectory(dir=output.parent, prefix=".piccolo-gguf-") as directory:
        staged = Path(directory) / "model-bf16.gguf"
        subprocess.run(
            [
                sys.executable,
                "-P",
                "-m",
                "piccolo_checkpoint.gguf_export",
                str(source),
                str(staged),
                str(llama_cpp),
            ],
            check=True,
            env=child_env,
        )
        if quantizer is not None:
            quantized = Path(directory) / "model-quantized.gguf"
            subprocess.run(
                [str(quantizer), str(staged), str(quantized), outtype.upper()],
                check=True,
            )
            staged = quantized
        os.link(staged, output)
    return output


def _export_bf16(source, output, llama_cpp):
    _, config, template, processor = _validate_checkpoint(
        source, expected_model_type="piccolo_qwen3_5"
    )
    # Upstream imports and their search paths stay in this worker process.
    sys.path[:0] = [str(llama_cpp), str(llama_cpp / "gguf-py")]
    _write_gguf(source, output, config, template, processor)


if __name__ == "__main__":
    _export_bf16(*map(Path, sys.argv[1:]))
