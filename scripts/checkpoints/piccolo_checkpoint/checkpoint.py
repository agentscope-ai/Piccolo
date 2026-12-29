"""Read, export and validate complete Piccolo HF checkpoints."""

import argparse
import json
import os
import shutil
from pathlib import Path

MODULES = (
    "piccolo_configuration",
    "piccolo_modeling",
    "piccolo_processing",
    "piccolo_grounding",
    "common_inputs",
    "common_media",
    "piccolo_images",
    "piccolo_ocr",
)
LOOP_MODULES = ("piccolo_loop_configuration", "piccolo_loop_modeling", "loop_utils")
MODEL_TYPES = {
    "piccolo_qwen3_5": ("piccolo", "Piccolo"),
    "piccolo_qwen3_5_loop": ("piccolo_loop", "PiccoloLoop"),
}


def _write_json(path, data):
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )


def read_hf_inference_assets(directory, *, config=None):
    directory = Path(directory)
    if config is None:
        config = json.loads((directory / "config.json").read_text(encoding="utf-8"))
    model_type = config.get("model_type")
    if model_type not in MODEL_TYPES:
        raise ValueError("Expected a current Piccolo HF checkpoint")
    stem, name = MODEL_TYPES[model_type]
    if config.get("architectures") != [name + "Model"]:
        raise ValueError("Incomplete Piccolo HF model architecture")
    if config.get("auto_map", {}).get("AutoModel") != f"{stem}_modeling.{name}Model":
        raise ValueError("Incomplete Piccolo HF model configuration")
    loop_config = None
    if model_type == "piccolo_qwen3_5_loop":
        from .piccolo_loop_configuration import PiccoloLoopConfig

        loop_config = PiccoloLoopConfig(
            **{key: value for key, value in config.items() if key != "model_type"}
        ).loop_config
    elif "loop_config" in config:
        raise ValueError("loop_config requires the PiccoloLoop architecture")
    processor = json.loads((directory / "processor_config.json").read_text())
    if not isinstance(processor.get("auto_map", {}).get("AutoProcessor"), str):
        raise ValueError("Incomplete HF processor export")
    template = (directory / "chat_template.jinja").read_text(encoding="utf-8")
    from transformers.utils.chat_template_utils import _compile_jinja_template

    if not template.strip():
        raise ValueError("Frozen chat template must not be empty")
    _compile_jinja_template(template)
    image = processor.get("image_processor")
    if image is None:
        image = json.loads((directory / "preprocessor_config.json").read_text())
    size = image["size"]
    low, high = size["shortest_edge"], size["longest_edge"]
    if type(low) is not int or type(high) is not int or not 0 < low <= high:
        raise ValueError("Invalid Piccolo image budget")
    limit = processor.get("max_length")
    if limit is not None and (type(limit) is not int or limit <= 0):
        raise ValueError("max_length must be a positive integer")
    metadata = {
        "model_type": model_type,
        "processor_options": {} if limit is None else {"max_length": limit},
        "image_size": {"shortest_edge": low, "longest_edge": high},
    }
    from .piccolo_configuration import PiccoloTextConfig

    text_config = PiccoloTextConfig(**config["text_config"])
    metadata["attention_mode"] = "causal" if text_config.is_causal else "bidirectional"
    if loop_config is not None:
        metadata["loop_config"] = loop_config
    return metadata, template


def write_hf_inference_assets(
    directory,
    *,
    template,
    image_size,
    max_length=None,
    model_type="piccolo_qwen3_5",
    loop_config=None,
    attention_mode=None,
    decision_temperature=None,
):
    if model_type not in MODEL_TYPES:
        raise ValueError("Only Piccolo exports are supported")
    stem, name = MODEL_TYPES[model_type]
    directory = Path(directory)
    config = json.loads((directory / "config.json").read_text())
    if config.get("model_type") not in {"qwen3_5", *MODEL_TYPES}:
        raise ValueError("Expected Qwen3.5 VL weights")
    from .piccolo_configuration import PiccoloTextConfig

    if attention_mode is not None and attention_mode not in ("causal", "bidirectional"):
        raise ValueError("attention_mode must be causal or bidirectional")
    if attention_mode is None:
        # A raw Qwen checkpoint is causal by default; converting it to Piccolo
        # must retain the historical bidirectional default unless requested.
        source_is_piccolo = config["model_type"] in MODEL_TYPES
        causal = PiccoloTextConfig(**config["text_config"]).is_causal if source_is_piccolo else False
    else:
        causal = attention_mode == "causal"
    config["text_config"]["is_causal"] = causal
    if decision_temperature is not None:
        config["decision_temperature"] = decision_temperature
    config.update(
        model_type=model_type,
        architectures=[name + "Model"],
        use_cache=False,
        auto_map={
            "AutoConfig": f"{stem}_configuration.{name}Config",
            "AutoModel": f"{stem}_modeling.{name}Model",
        },
    )
    config["text_config"].update(model_type=model_type + "_text", use_cache=False)
    if model_type == "piccolo_qwen3_5_loop":
        from .piccolo_loop_configuration import PiccoloLoopConfig

        config["loop_config"] = (
            loop_config if loop_config is not None else config.get("loop_config")
        )
        config = PiccoloLoopConfig(
            **{key: value for key, value in config.items() if key != "model_type"}
        ).to_dict()
    elif loop_config is not None or "loop_config" in config:
        raise ValueError("loop_config requires the PiccoloLoop architecture")
    _write_json(directory / "config.json", config)
    processor_path = directory / "processor_config.json"
    processor = json.loads(processor_path.read_text()) if processor_path.exists() else {}
    for name in (
        "system_prompt",
        "answer_prefix",
        "enable_thinking",
        "choice_labels",
        "max_length",
        "chat_template",
    ):
        processor.pop(name, None)
    processor.update(
        processor_class="PiccoloProcessor",
        auto_map={"AutoProcessor": "piccolo_processing.PiccoloProcessor"},
    )
    if max_length is not None:
        processor["max_length"] = max_length
    if "image_processor" in processor:
        processor["image_processor"]["size"] = dict(image_size)
    image_path = directory / "preprocessor_config.json"
    if image_path.exists():
        image = json.loads(image_path.read_text())
        image["size"] = dict(image_size)
        _write_json(image_path, image)
    if "image_processor" not in processor and not image_path.exists():
        raise ValueError("Piccolo requires image processor assets")
    _write_json(processor_path, processor)
    (directory / "chat_template.jinja").write_text(template, encoding="utf-8")
    tokenizer_path = directory / "tokenizer_config.json"
    if tokenizer_path.exists():
        tokenizer = json.loads(tokenizer_path.read_text())
        for name in ("chat_template", "auto_map", "processor_class"):
            tokenizer.pop(name, None)
        _write_json(tokenizer_path, tokenizer)
    modules = MODULES + (LOOP_MODULES if model_type == "piccolo_qwen3_5_loop" else ())
    for module in modules:
        shutil.copy2(Path(__file__).with_name(module + ".py"), directory / (module + ".py"))
    readme = directory / "README.md"
    if readme.exists() and not (directory / "BASE_MODEL_README.md").exists():
        readme.replace(directory / "BASE_MODEL_README.md")
    readme.write_text(
        "---\nlibrary_name: transformers\ntags:\n- custom_code\n- piccolo\n---\n\n"
        "# Piccolo checkpoint\n\n"
        f"Full attention is {'causal' if causal else 'bidirectional'}; GDN remains causal. "
        "Set text_config.is_causal before loading the model. Load with AutoProcessor and "
        "AutoModel using trust_remote_code=True. Iterate processor.encode_request(payload) "
        "and pass each item's inputs to the model. Probabilities follow item.option_keys.\n"
        "\nBy default, the model only scores the prompt. Set `\"rationale\": True` "
        "on a `choice`, `noul`, or `score` question to generate a rationale after "
        "scoring. Decode it with `processor.decode_rationale(result.rationale_ids[0])` "
        "and read `result.rationale_finish_reason[0]` for `stop` or `length`.\n\n"
        + (
            "Shared-weight text/vision recurrence is defined by loop_config in config.json.\n"
            if model_type == "piccolo_qwen3_5_loop"
            else ""
        ),
        encoding="utf-8",
    )


def validate_checkpoint(directory):
    """Check assets and every required tensor using headers and a meta-device model."""
    metadata, _, _, _ = _validate_checkpoint(directory)
    return metadata


def _validate_checkpoint(directory, *, expected_model_type=None):
    import torch
    from safetensors import safe_open
    from transformers import AutoConfig, AutoModel, AutoProcessor

    directory = Path(directory)
    source_config = json.loads((directory / "config.json").read_text(encoding="utf-8"))
    model_type = source_config.get("model_type")
    if expected_model_type is not None and model_type != expected_model_type:
        raise ValueError(f"Expected a {expected_model_type} HF checkpoint, found {model_type!r}")
    metadata, template = read_hf_inference_assets(directory, config=source_config)
    # AutoClass loading also verifies bundled Python modules and tokenizer assets.
    config = AutoConfig.from_pretrained(directory, trust_remote_code=True, local_files_only=True)
    processor = AutoProcessor.from_pretrained(
        directory, trust_remote_code=True, local_files_only=True
    )
    processor.encode_request({"state": "validation", "questions": {"q": {"type": "noul"}}})
    shapes, owners = {}, {}
    for path in sorted(directory.glob("*.safetensors")):
        with safe_open(path, framework="pt", device="cpu") as tensors:
            for key in tensors.keys():
                if key in shapes:
                    raise ValueError(f"Duplicate checkpoint tensor: {key}")
                shapes[key] = tuple(tensors.get_slice(key).get_shape())
                owners[key] = path.name
    index_path = directory / "model.safetensors.index.json"
    if index_path.exists():
        index = json.loads(index_path.read_text())["weight_map"]
        for key, shard in index.items():
            if owners.get(key) != shard:
                raise ValueError(f"Missing or inconsistent weight shard for {key}: {shard}")
    if not shapes:
        raise ValueError("Full safetensors weights are required")
    with torch.device("meta"):
        expected = AutoModel.from_config(config, trust_remote_code=True, attn_implementation="sdpa")
    aliases = {}
    for name, parameter in expected.named_parameters(remove_duplicate=False):
        aliases.setdefault(id(parameter), []).append(name)
    for names in aliases.values():
        present = next((name for name in names if name in shapes), None)
        if present is None:
            raise ValueError(f"Missing checkpoint tensor: {names[0]}")
        for name in names:
            if name in shapes and shapes[name] != tuple(expected.get_parameter(name).shape):
                raise ValueError(f"Wrong tensor shape for {name}: {shapes[name]}")
    return metadata, source_config, template, processor


def convert(
    source, output, *, template, image_size, max_length=None, model_type=None, loop_config=None,
    attention_mode=None, decision_temperature=None,
):
    source, output = Path(source).resolve(), Path(output).resolve()
    if not source.is_dir() or output == source or source in output.parents:
        raise ValueError("Use an existing source and a separate output directory")
    if output.exists():
        raise ValueError("Output directory must not exist")
    if model_type is None:
        source_type = json.loads((source / "config.json").read_text()).get("model_type")
        model_type = (
            "piccolo_qwen3_5_loop"
            if loop_config is not None or source_type == "piccolo_qwen3_5_loop"
            else "piccolo_qwen3_5"
        )
    low, high = image_size["shortest_edge"], image_size["longest_edge"]
    if type(low) is not int or type(high) is not int or not 0 < low <= high:
        raise ValueError("Invalid image pixel budget")
    assets = {
        "config.json",
        "processor_config.json",
        "preprocessor_config.json",
        "video_preprocessor_config.json",
        "tokenizer_config.json",
        "tokenizer.json",
        "special_tokens_map.json",
        "added_tokens.json",
        "vocab.json",
        "vocab.txt",
        "merges.txt",
        "tokenizer.model",
        "spiece.model",
        "model.safetensors.index.json",
        "README.md",
        "LICENSE",
        "NOTICE",
    }
    output.mkdir()
    try:
        for path in source.iterdir():
            if not path.is_file() or (path.name not in assets and path.suffix != ".safetensors"):
                continue
            target = output / path.name
            if path.suffix == ".safetensors":
                try:
                    os.link(path, target)
                    continue
                except OSError:
                    pass
            shutil.copy2(path, target)
        write_hf_inference_assets(
            output,
            template=template,
            image_size=image_size,
            max_length=max_length,
            model_type=model_type,
            loop_config=loop_config,
            attention_mode=attention_mode,
            decision_temperature=decision_temperature,
        )
        validate_checkpoint(output)
    except Exception:
        shutil.rmtree(output)
        raise
    return output


def main():
    from .gguf_export import GGUF_OUTTYPES, convert_gguf

    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate")
    validate.add_argument("directory", type=Path)
    migrate = commands.add_parser("convert")
    migrate.add_argument("source", type=Path)
    migrate.add_argument("output", type=Path)
    migrate.add_argument("--template", type=Path, required=True)
    migrate.add_argument("--image-min-pixels", type=int, required=True)
    migrate.add_argument("--image-max-pixels", type=int, required=True)
    migrate.add_argument("--max-length", type=int)
    migrate.add_argument(
        "--decision-temperature", type=float,
        help="Temperature for candidate probabilities (default: preserve checkpoint value or 1.0)",
    )
    migrate.add_argument("--model-type", choices=tuple(MODEL_TYPES))
    migrate.add_argument(
        "--attention-mode", choices=("bidirectional", "causal"),
        help="Full-attention mode; default: preserve Piccolo mode, otherwise bidirectional",
    )
    migrate.add_argument(
        "--loop-config",
        type=Path,
        help="JSON text/vision loop layout; selects PiccoloLoop unless --model-type is given",
    )
    gguf = commands.add_parser(
        "convert-gguf",
        allow_abbrev=False,
        help="export a text-only GGUF using a local llama.cpp source checkout",
        description=(
            "Prepare a llama.cpp source checkout before exporting. BF16 uses the Python "
            "converter from that checkout without compiling llama.cpp. Q8_0 and Q4_K_M "
            "also require a compatible llama-quantize executable."
        ),
    )
    gguf.add_argument(
        "-i",
        "--input",
        type=Path,
        required=True,
        metavar="DIR",
        help="standard Piccolo HF checkpoint directory",
    )
    gguf.add_argument(
        "-o",
        "--output",
        type=Path,
        required=True,
        metavar="FILE",
        help="path to a new .gguf file",
    )
    gguf.add_argument(
        "-l",
        "--llama-cpp-dir",
        type=Path,
        required=True,
        metavar="DIR",
        help="root of the source checkout containing conversion/qwen.py and gguf-py/",
    )
    gguf.add_argument(
        "-t",
        "--weight-type",
        type=str.lower,
        choices=GGUF_OUTTYPES,
        default="bf16",
        help="GGUF weight type (default: %(default)s)",
    )
    gguf.add_argument(
        "-q",
        "--llama-quantize-bin",
        type=Path,
        metavar="FILE",
        help="quantizer executable for Q8_0 or Q4_K_M (defaults to build/bin/llama-quantize)",
    )
    args = parser.parse_args()
    if args.command == "validate":
        print(json.dumps(validate_checkpoint(args.directory), indent=2))
    elif args.command == "convert-gguf":
        print(
            convert_gguf(
                args.input,
                args.output,
                llama_cpp=args.llama_cpp_dir,
                outtype=args.weight_type,
                llama_quantize=args.llama_quantize_bin,
            )
        )
    else:
        print(
            convert(
                args.source,
                args.output,
                template=args.template.read_text(),
                image_size={
                    "shortest_edge": args.image_min_pixels,
                    "longest_edge": args.image_max_pixels,
                },
                max_length=args.max_length,
                model_type=args.model_type,
                attention_mode=args.attention_mode,
                decision_temperature=args.decision_temperature,
                loop_config=(
                    json.loads(args.loop_config.read_text())
                    if args.loop_config is not None
                    else None
                ),
            )
        )


if __name__ == "__main__":
    main()
