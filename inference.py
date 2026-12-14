"""Local photo inference using the supplied wash-step checkpoint."""
from __future__ import annotations

import io
import os
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONFIG_DIR = ROOT / ".runtime" / "ultralytics"
CONFIG_DIR.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("YOLO_CONFIG_DIR", str(CONFIG_DIR))
os.environ.setdefault("YOLO_OFFLINE", "true")

from PIL import Image, ImageDraw, ImageFont, ImageOps

# Keep Pillow's decoder before Ultralytics replaces Image.open with a HEIF loader.
# Our upload interface supports JPEG/PNG/WebP and does not need that optional plugin.
OPEN_PHOTO = Image.open

MODEL_PATH = ROOT / "WASHHAND-main/WASHHAND-main/yolov8n_model2/weights/best.pt"
WATER_MODEL_PATH = ROOT / "Waterflow/best.pt"
SOAP_MODEL_PATH = ROOT / "soapy/best.pt"
STEPS = {f"step{i}": label for i, label in enumerate("內外夾弓大立腕", 1)}
HAND_CLASSES = {"hand": "無泡泡的手", "soapy": "有泡泡的手"}
PREDICT_LOCK = threading.RLock()
COLORS = ("#0d9488", "#2563eb", "#7c3aed", "#c026d3", "#ea580c", "#0891b2", "#be123c")


def load_model():
    from ultralytics import YOLO
    if not MODEL_PATH.is_file():
        raise FileNotFoundError(f"找不到模型：{MODEL_PATH}")
    model = YOLO(str(MODEL_PATH), task="detect")
    if set(model.names.values()) != set(STEPS):
        raise ValueError(f"模型類別與預期不符：{model.names}")
    return model


def load_models():
    from ultralytics import YOLO
    models = {"steps": load_model()}
    for key, path, task, names in (
        ("water", WATER_MODEL_PATH, "classify", {"water_on", "water_off"}),
        ("hands", SOAP_MODEL_PATH, "detect", set(HAND_CLASSES)),
    ):
        if not path.is_file():
            raise FileNotFoundError(f"找不到模型：{path}")
        model = YOLO(str(path))
        if model.task != task or set(model.names.values()) != names:
            raise ValueError(f"{path.parent.name} 模型類型或類別不符：{model.task}, {model.names}")
        models[key] = model
    return models


def summarize_hands(detections: list[dict]) -> dict:
    """Soapy detections take precedence when both hand types are present."""
    return {"has_hand": bool(detections),
            "has_bubble": any(d["class"] == "soapy" for d in detections)}


def summarize_water(label: str, confidence: float, threshold: float,
                    *, water_on_confidence: float | None = None) -> dict:
    if label not in {"water_on", "water_off"}:
        raise ValueError(f"未知水流類別：{label}")
    # Apply the threshold to water_on itself, even when water_off is top-1.
    on_confidence = water_on_confidence if water_on_confidence is not None else (
        confidence if label == "water_on" else 1.0 - confidence)
    has_water = True if on_confidence >= threshold else (
        False if 1.0 - on_confidence >= threshold else None)
    return {"class": label, "confidence": confidence,
            "water_on_confidence": on_confidence, "has_water": has_water}


def predict_all(models, photo: Image.Image, step_confidence: float = 0.69,
                hand_confidence: float = 0.40, water_confidence: float = 0.50,
                device: str = "cpu") -> dict:
    # Streamlit shares cached models across sessions; serialize mutable YOLO predictors.
    with PREDICT_LOCK:
        steps = predict(models["steps"], photo, step_confidence, device)
        hand_result = models["hands"].predict(
            source=photo, conf=hand_confidence, imgsz=640, device=device, verbose=False)[0]
        hands = []
        for box in hand_result.boxes:
            key = hand_result.names[int(box.cls.item())]
            hands.append({"class": key, "label": HAND_CLASSES[key], "source": "hands",
                          "confidence": float(box.conf.item()),
                          "box": [round(float(v), 2) for v in box.xyxy[0].tolist()]})
        hands.sort(key=lambda d: d["confidence"], reverse=True)
        water_result = models["water"].predict(
            source=photo, imgsz=640, device=device, verbose=False)[0]
        water_on_id = next(i for i, name in water_result.names.items() if name == "water_on")
        water = summarize_water(water_result.names[water_result.probs.top1],
                                float(water_result.probs.top1conf.item()), water_confidence,
                                water_on_confidence=float(water_result.probs.data[water_on_id].item()))
    return {"steps": steps, "hands": hands, "water": water, **summarize_hands(hands)}


def read_photo(data: bytes) -> Image.Image:
    with OPEN_PHOTO(io.BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as photo:
        if photo.width * photo.height > 25_000_000:
            raise ValueError("照片超過 2,500 萬像素，請先縮小後再上傳。")
        return ImageOps.exif_transpose(photo).convert("RGB")


def predict(model, photo: Image.Image, confidence: float, device: str = "cpu") -> list[dict]:
    result = model.predict(source=photo, conf=confidence, imgsz=640, device=device, verbose=False)[0]
    detections = []
    for box in result.boxes:
        key = result.names[int(box.cls.item())]
        detections.append({"class": key, "step": STEPS[key], "confidence": float(box.conf.item()),
                           "box": [round(float(v), 2) for v in box.xyxy[0].tolist()]})
    return sorted(detections, key=lambda d: d["confidence"], reverse=True)


def annotate(photo: Image.Image, detections: list[dict]) -> Image.Image:
    output = photo.copy()
    draw = ImageDraw.Draw(output)
    size = max(16, round(max(photo.size) / 55))
    font_path = Path("C:/Windows/Fonts/msjh.ttc")
    font = ImageFont.truetype(str(font_path), size) if font_path.exists() else ImageFont.load_default(size=size)
    for detection in detections:
        x1, y1, x2, y2 = detection["box"]
        key = detection["class"]
        color = ("#16a34a" if key == "soapy" else "#2563eb") if key in HAND_CLASSES else COLORS[int(key[4:]) - 1]
        draw.rectangle((x1, y1, x2, y2), outline=color, width=max(2, size // 7))
        label = f'{detection.get("label", detection.get("step"))} · {key}  {detection["confidence"]:.1%}'
        bounds = draw.textbbox((0, 0), label, font=font)
        width, height = bounds[2] - bounds[0] + 14, bounds[3] - bounds[1] + 12
        left = max(0, min(x1, photo.width - width))
        top = max(0, y1 - height)
        draw.rectangle((left, top, left + width, top + height), fill=color)
        draw.text((left + 7, top + 6 - bounds[1]), label, font=font, fill="white")
    return output


def png_bytes(photo: Image.Image) -> bytes:
    buffer = io.BytesIO()
    photo.save(buffer, format="PNG")
    return buffer.getvalue()
