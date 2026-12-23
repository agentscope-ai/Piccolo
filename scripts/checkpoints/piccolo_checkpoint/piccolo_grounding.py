"""Adaptive 3x3 screenshot localization using ordinary Piccolo choice questions."""

import base64
import json
from io import BytesIO
from math import ceil, floor

from PIL import Image, ImageDraw, ImageFont


# The processor assigns scores in insertion order. step() uses the same order
# to map the winning index back to a grid cell or a terminal decision.
_CRITERIA = {
    **{f"cell_{i}": f"Zoom into cell {i} in the numbered3x3 current crop" for i in range(1, 10)},
    "CLICK_CENTER": "The marked center point already lies inside the requested target; click it now.",
    "NOT_FOUND": "Requested target is absent from the full screenshot.",
    "AMBIGUOUS": "The request does not uniquely identify a target.",
}
_QUESTION = {
    "type": "choice",
    "instructions": "Choose center click, one of9 zoom cells, or target status.",
    "criteria": _CRITERIA,
}
_PROMPT = (
    "Image1 is the original full screenshot. Image2 is the current crop, with cells1..9 "
    "and a cyan center cross. If clicking the CURRENT center would activate the intended "
    "target, choose CLICK_CENTER. Otherwise zoom into the cell containing a good click point. "
    "Do not require the entire target to fit in a cell. Target size, screen resolution and "
    "number of zooms are not fixed."
)


def _png_asset(image):
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return {
        "type": "image",
        "format": "png",
        "data_base64": base64.b64encode(buffer.getbuffer()).decode("ascii"),
    }


def _grid_image(image, region):
    """Render a numbered crop with a cross marking the proposed click point."""
    # Round outward to include edge pixels. Keep the fractional search bounds
    # separate so repeated zooms do not accumulate rounding errors.
    left, top, right, bottom = region
    crop = image.crop((floor(left), floor(top), ceil(right), ceil(bottom)))
    # Scale even small crops up so the fixed-size labels remain readable.
    scale = 1280 / max(crop.size)
    width, height = (max(1, round(side * scale)) for side in crop.size)
    crop = crop.resize((width, height), Image.Resampling.LANCZOS)
    draw = ImageDraw.Draw(crop)
    for i in (1, 2):
        x, y = width * i / 3, height * i / 3
        draw.line((x, 0, x, height), fill="#ff37cd", width=2)
        draw.line((0, y, width, y), fill="#ff37cd", width=2)
    font = ImageFont.load_default(size=18)
    for index in range(9):
        row, col = divmod(index, 3)
        x, y = col * width / 3 + 2, row * height / 3 + 2
        draw.rectangle((x, y, x + 26, y + 24), fill="#241236")
        draw.text((x + 2, y - 2), str(index + 1), font=font, fill="white")
    x, y = width / 2, height / 2
    draw.line((x - 8, y, x + 8, y), fill="#00ffff", width=2)
    draw.line((x, y - 8, x, y + 8), fill="#00ffff", width=2)
    return crop


class AdaptiveGrid:
    """One screenshot search. Alternate encode() and step() until done."""

    def __init__(self, processor, image, instruction, *, prior_actions=None, history=None):
        self._processor = processor
        self._image = image.copy()
        self._image.format = image.format  # Pillow drops the format on copy, but normalize_image uses it.
        self._rgb = self._image if image.mode == "RGB" else self._image.convert("RGB")
        self._original = _png_asset(self._rgb)
        self._region = [0.0, 0.0, float(image.width), float(image.height)]
        context = {"instruction": instruction, "prior_actions": prior_actions or []}
        if history is not None:
            context["history"] = history
        self._context = json.dumps(context, ensure_ascii=False)
        self._path = []
        self.result = None

    @property
    def done(self) -> bool:
        return self.result is not None

    def _center(self):
        left, top, right, bottom = self._region
        return [(left + right) / 2, (top + bottom) / 2]

    def _point(self):
        x, y = self._center()
        return [x / self._image.width, y / self._image.height]

    def _box(self):
        left, top, right, bottom = self._region
        width, height = self._image.width, self._image.height
        return {
            "top": top / height,
            "bottom": bottom / height,
            "left": left / width,
            "right": right / width,
        }

    def encode(self):
        """Return the encoded decision for the current region, without running a model."""
        progress = {
            "current_crop_original_px": self._region,
            "center_normalized": self._point(),
            "previous_choices": self._path,
        }
        state = (
            f"Locate a clickable point for the requested target. {self._context}\n"
            f"{_PROMPT}\n{json.dumps(progress)}"
        )
        crop = _grid_image(self._rgb, self._region)
        # The processor orders referenced assets by first mention. Use IDs
        # distinct from Image1 and Image2 so the original stays first even
        # when the instruction mentions Image2 first.
        original_id, crop_id = "__piccolo_grid_original__", "__piccolo_grid_crop__"
        payload = {
            "state": state,
            "questions": {"decision": _QUESTION},
            "assets": {original_id: self._original, crop_id: _png_asset(crop)},
        }
        # The request validator needs serialized assets. Pass the PIL images
        # separately to skip decoding and retain the original format for resizing.
        return self._processor.encode_question(
            payload, "decision", images={original_id: self._image, crop_id: crop}
        )

    def step(self, probabilities) -> None:
        """Apply the highest-probability option from one model forward pass."""
        choice = tuple(_CRITERIA)[probabilities.argmax(dim=-1).item()]
        self._path.append({"choice": choice, "region_before": self._region, "center": self._point()})
        if choice == "CLICK_CENTER":
            self._finish("found", "click_center")
        elif choice in ("NOT_FOUND", "AMBIGUOUS"):
            self._finish(choice.lower(), choice.lower())
        else:
            # Cell numbers run left to right, then top to bottom. Subdivide
            # the original screenshot region, independent of display scaling.
            row, col = divmod(int(choice.removeprefix("cell_")) - 1, 3)
            x, y, right, bottom = self._region
            width, height = right - x, bottom - y
            self._region = [
                x + width * col / 3,
                y + height * row / 3,
                x + width * (col + 1) / 3,
                y + height * (row + 1) / 3,
            ]
            # Apply the last zoom before stopping so the estimate uses the
            # selected cell's center. Keep it distinct from an explicit click.
            if self._region[2] - self._region[0] <= 1 and self._region[3] - self._region[1] <= 1:
                self._finish("found", "pixel_resolution")
            elif len(self._path) == 8:
                self._finish("found", "max_rounds")

    def _finish(self, status, reason):
        self.result = {
            "status": status,
            "confidence": None,
            "point": self._point() if status == "found" else None,
            "point_px": [floor(v) for v in self._center()] if status == "found" else None,
            "box": self._box() if status == "found" else None,
            "stop_reason": reason,
            "path": self._path,
        }
