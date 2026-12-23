"""Request a Point, a BBox and a yes/no score from /v1/systemone."""

import base64
from pathlib import Path

import httpx
from PIL import Image, ImageDraw

url = "http://127.0.0.1:18604/v1/systemone"
image_path = Path("assets/showcase/snake.png")
instruction = "Locate the snake's head."

payload = {
    "model": "Piccolo",
    "state": {"image": "screen_1"},
    "assets": {
        "screen_1": {
            "type": "image",
            "format": "png",
            "data_base64": base64.b64encode(image_path.read_bytes()).decode("ascii"),
        }
    },
    "questions": {
        "head_point": {"type": "point", "asset": "screen_1", "instructions": instruction},
        "head_bbox": {"type": "box", "asset": "screen_1", "instructions": instruction},
        "visible": {"type": "noul", "instructions": "Is the snake visible?"},
    },
}

response = httpx.post(url, json=payload, timeout=120)
response.raise_for_status()
result = response.json()
print(result)
answers = result["answers"]
point = answers["head_point"]["point"]
bbox = answers["head_bbox"]["box"]

# Each question can succeed independently.
if point is not None or bbox is not None:
    with Image.open(image_path) as source:
        image = source.convert("RGB")
    draw = ImageDraw.Draw(image)
    w, h = image.size
    if bbox is not None:
        draw.rectangle(
            (bbox["left"] * w, bbox["top"] * h, bbox["right"] * w, bbox["bottom"] * h),
            outline="dodgerblue",
            width=2,
        )
    if point is not None:
        x, y = int(point["x"] * w), int(point["y"] * h)
        draw.ellipse((x - 4, y - 4, x + 4, y + 4), outline="red", width=2)
    image.save("sglang_point_bbox.png")
