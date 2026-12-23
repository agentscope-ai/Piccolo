"""Find a Point and BBox in one AdaptiveGrid search with a Piccolo vision checkpoint."""

import torch
from PIL import Image, ImageDraw
from transformers import AutoModel, AutoProcessor

model_path = "/models/Piccolo"
device = "cuda:0"
dtype = torch.bfloat16
image_path = "assets/showcase/snake.png"
instruction = "Locate the snake's head."

processor = AutoProcessor.from_pretrained(model_path, trust_remote_code=True)
model = AutoModel.from_pretrained(
    model_path,
    trust_remote_code=True,
    dtype=dtype,
    attn_implementation="sdpa",
).to(device).eval()

with Image.open(image_path) as source:
    grid = processor.adaptive_grid(source, instruction)
    image = source.convert("RGB")

with torch.inference_mode():
    while not grid.done:
        item = grid.encode()
        output = model(**item.inputs.to(model.device))
        grid.step(output.probabilities)

result = grid.result
print(result)
if result["status"] == "found":
    bbox = result["box"]
    draw = ImageDraw.Draw(image)
    w, h = image.size
    draw.rectangle(
        (bbox["left"] * w, bbox["top"] * h, bbox["right"] * w, bbox["bottom"] * h),
        outline="dodgerblue",
        width=2,
    )
    x, y = result["point_px"]
    draw.ellipse((x - 4, y - 4, x + 4, y + 4), outline="red", width=2)
    image.save("hf_point_bbox.png")
