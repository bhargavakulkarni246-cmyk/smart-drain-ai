import base64
import hashlib
import io
from pathlib import Path
import numpy as np
from PIL import Image, ExifTags
import onnxruntime as ort

UPLOAD_DIR = Path(__file__).resolve().parent.parent / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
ONNX_MODEL_PATH = Path(__file__).resolve().parent / "models_cache" / "mobilenetv2.onnx"

# ImageNet-1k class indices relevant to urban drainage scenes:
# Clear water / river / shore / lakeside / dam-like flows vs debris / bins / plastic / rubble / mud
_WATER_CLASSES = [972, 973, 974, 975, 976, 977, 978, 979, 980]
_DEBRIS_CLASSES = [412, 569, 623, 667, 728, 737, 818, 849, 898, 909, 914]

_ort_session = None
if ONNX_MODEL_PATH.exists():
    try:
        _ort_session = ort.InferenceSession(str(ONNX_MODEL_PATH), providers=["CPUExecutionProvider"])
    except Exception:
        _ort_session = None


def _dms_to_decimal(dms, ref: str | None) -> float | None:
    try:
        def _to_float(v):
            if hasattr(v, "numerator") and hasattr(v, "denominator"):
                return float(v.numerator) / float(v.denominator or 1)
            if isinstance(v, (tuple, list)) and len(v) == 2:
                return float(v[0]) / float(v[1] or 1)
            return float(v)

        deg = _to_float(dms[0])
        mins = _to_float(dms[1])
        secs = _to_float(dms[2])
        val = deg + (mins / 60.0) + (secs / 3600.0)
        if ref and str(ref).upper() in ("S", "W"):
            val = -val
        return round(val, 6)
    except Exception:
        return None


def extract_exif_gps(raw_img: Image.Image) -> dict | None:
    """Extract decimal GPS latitude/longitude from photo EXIF metadata when present."""
    try:
        exif = raw_img.getexif()
        if not exif:
            return None
        gps_ifd = None
        if hasattr(exif, "get_ifd"):
            try:
                candidate = exif.get_ifd(0x8825)
                if isinstance(candidate, dict) and candidate:
                    gps_ifd = candidate
            except Exception:
                gps_ifd = None
        if not gps_ifd:
            for tag_id, val in exif.items():
                if ExifTags.TAGS.get(tag_id) == "GPSInfo" and isinstance(val, dict):
                    gps_ifd = val
                    break
        if not gps_ifd or not isinstance(gps_ifd, dict):
            return None
        gps_named = {ExifTags.GPSTAGS.get(k, k): v for k, v in gps_ifd.items()}
        lat = _dms_to_decimal(gps_named.get("GPSLatitude"), gps_named.get("GPSLatitudeRef"))
        lon = _dms_to_decimal(gps_named.get("GPSLongitude"), gps_named.get("GPSLongitudeRef"))
        if lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180:
            return {"latitude": lat, "longitude": lon}
    except Exception:
        return None
    return None


def _decode_image(data_url_or_b64: str) -> tuple[Image.Image, str, dict | None]:
    raw = data_url_or_b64.strip()
    if "," in raw and raw.startswith("data:"):
        raw = raw.split(",", 1)[1]
    img_bytes = base64.b64decode(raw)
    sha = hashlib.sha256(img_bytes).hexdigest()
    raw_img = Image.open(io.BytesIO(img_bytes))
    exif_gps = extract_exif_gps(raw_img)
    img = raw_img.convert("RGB")
    return img, sha, exif_gps


def save_photo_to_disk(img: Image.Image, filename: str) -> str:
    safe_name = "".join(c for c in filename if c.isalnum() or c in ("-", "_", "."))
    target = UPLOAD_DIR / safe_name
    img.save(target, format="PNG", optimize=True)
    return f"/uploads/{safe_name}"


def compute_dhash(img: Image.Image, hash_size: int = 8) -> str:
    gray = img.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
    arr = np.asarray(gray, dtype=np.int16)
    diff = arr[:, 1:] > arr[:, :-1]
    bits = "".join("1" if v else "0" for v in diff.flatten())
    return f"{int(bits, 2):016x}"


def hamming_distance_hex(h1: str, h2: str) -> int:
    try:
        return bin(int(h1, 16) ^ int(h2, 16)).count("1")
    except Exception:
        return 64


def _run_mobilenet_v2(img: Image.Image) -> dict:
    if _ort_session is None:
        return {"engine": "Heuristic-Fallback", "water_logit": 0.0, "debris_logit": 0.0, "top_class": -1}
    resized = img.resize((224, 224), Image.Resampling.BILINEAR)
    arr = np.asarray(resized, dtype=np.float32) / 255.0
    mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
    std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
    norm = ((arr - mean) / std).transpose(2, 0, 1)[None, ...]

    input_name = _ort_session.get_inputs()[0].name
    logits = _ort_session.run(None, {input_name: norm})[0][0]
    exp = np.exp(logits - np.max(logits))
    probs = exp / np.sum(exp)

    water_score = float(np.sum(probs[_WATER_CLASSES]))
    debris_score = float(np.sum(probs[_DEBRIS_CLASSES]))
    top_idx = int(np.argmax(probs))
    return {
        "engine": "MobileNetV2-ONNX",
        "water_prob": round(water_score * 100.0, 2),
        "debris_prob": round(debris_score * 100.0, 2),
        "top_class_id": top_idx,
        "top_class_prob": round(float(probs[top_idx]) * 100.0, 1),
    }


def analyze_drain_photo(data_url_or_b64: str, mode: str = "before", save_name: str | None = None) -> dict:
    """
    Pretrained MobileNetV2 ONNX Vision + Hydraulic Texture Analyzer.
    Combines deep neural network logits with turbidity/clutter cues and perceptual dhash.
    """
    img, sha, exif_gps = _decode_image(data_url_or_b64)
    dhash = compute_dhash(img)
    photo_url = save_photo_to_disk(img, save_name) if save_name else None

    nn = _run_mobilenet_v2(img)

    small = img.resize((128, 128), Image.Resampling.BILINEAR)
    arr = np.asarray(small, dtype=np.float32) / 255.0
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]

    brightness = (r + g + b) / 3.0
    dark_water_ratio = float(np.mean(brightness < 0.30))
    murky_brown_ratio = float(np.mean((r > g * 1.08) & (g > b * 1.12) & (brightness < 0.65)))
    blue_clear_ratio = float(np.mean((b > r * 1.08) & (b > 0.35)))

    gx = np.abs(np.diff(brightness, axis=1)).mean()
    gy = np.abs(np.diff(brightness, axis=0)).mean()
    clutter_score = float(np.clip((gx + gy) * 6.5, 0.0, 1.0))

    nn_debris_boost = min(0.25, nn.get("debris_prob", 0.0) / 40.0)
    nn_water_relief = min(0.20, nn.get("water_prob", 0.0) / 50.0)

    obstruction_score = float(
        np.clip(
            0.34 * murky_brown_ratio
            + 0.28 * dark_water_ratio
            + 0.28 * clutter_score
            + nn_debris_boost
            - 0.22 * blue_clear_ratio
            - nn_water_relief,
            0.05,
            0.98,
        )
    )

    if mode == "before":
        if obstruction_score >= 0.40:
            label = "BLOCKAGE_AND_OVERFLOW_DETECTED"
            conf = round(min(96.5, 70.0 + obstruction_score * 26.0), 1)
        else:
            label = "SURFACE_WATER_ANOMALY_FLAGGED"
            conf = round(65.0 + obstruction_score * 22.0, 1)
    else:
        clearance = float(np.clip(1.0 - obstruction_score + 0.20 * blue_clear_ratio + nn_water_relief, 0.1, 0.99))
        if clearance >= 0.45:
            label = "CLEANUP_VERIFIED_FLOW_CLEAR"
            conf = round(min(97.5, 68.0 + clearance * 28.0), 1)
        else:
            label = "PARTIAL_CLEARANCE_RECHECK"
            conf = round(60.0 + clearance * 20.0, 1)

    return {
        "sha256": sha,
        "dhash": dhash,
        "photo_url": photo_url,
        "vision_model": nn["engine"],
        "label": label,
        "confidence_pct": conf,
        "obstruction_index": round(obstruction_score * 100.0, 1),
        "exif_gps": exif_gps,
        "width": img.width,
        "height": img.height,
    }
