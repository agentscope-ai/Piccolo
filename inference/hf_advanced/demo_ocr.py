"""Score a question with Piccolo using text or a local image with OCR."""

import argparse
from pathlib import Path

from piccolo_inference import PiccoloInference
from piccolo_quantization import PRECISIONS


def main():
    """Score one yes/no question and print candidate logits and probabilities."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model_path", type=Path, help="Path to a Piccolo or PiccoloLoop checkpoint")
    parser.add_argument("image", nargs="?", type=Path, help="Local image containing English text")
    parser.add_argument("--state", help="Text context for the question")
    parser.add_argument("--question", help="Yes/no question to score")
    parser.add_argument("--device", default="cuda:0", help="Piccolo device (default: cuda:0)")
    parser.add_argument("--precision", choices=PRECISIONS, default="bf16",
                        help="Model precision (default: bf16)")
    parser.add_argument("--ocr-models", type=Path, default=Path("models"),
                        help="Directory containing both PP-OCRv5 models (default: ./models)")
    parser.add_argument("--ocr-device", default="cpu", help="OCR device (default: cpu)")
    args = parser.parse_args()

    state = args.state if args.state is not None else "The sky is blue."
    question = args.question
    if question is None:
        question = (
            "Is the sky blue?"
            if args.image is None
            else "Does the image contain the word 'Invoice'?"
        )
    payload = {
        "state": state,
        "questions": {"q": {"type": "noul", "instructions": question}},
    }

    if args.image is not None:
        image_path = args.image.expanduser().resolve(strict=True)
        asset_id = "[input_image]"
        payload["state"] = {"image": asset_id}
        if args.state is not None:
            payload["state"]["text"] = args.state
        payload["assets"] = {asset_id: {"type": "image", "path": str(image_path)}}

    inference = PiccoloInference(
        args.model_path,
        device=args.device,
        precision=args.precision,
        ocr_models=args.ocr_models if args.image is not None else None,
        ocr_device=args.ocr_device,
    )
    for prediction in inference.predict(payload):
        print(prediction.question_id, prediction.option_keys,
              prediction.logits, prediction.probabilities)


if __name__ == "__main__":
    main()
