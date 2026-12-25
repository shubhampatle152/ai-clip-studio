"""Lightweight visual signals for short-form highlight ranking and smart framing.

This module samples low-resolution frames only. It never stores frame images.
"""
from __future__ import annotations

import logging
from pathlib import Path

import numpy as np

log = logging.getLogger("clip-worker.visual")


def _normalize(values):
    data = np.asarray(values, dtype=np.float32)
    if data.size == 0:
        return data
    low = float(np.percentile(data, 20))
    high = float(np.percentile(data, 95))
    if high <= low + 1e-6:
        return np.zeros_like(data)
    return np.clip((data - low) / (high - low), 0.0, 1.0)


def analyze_video(video_path: str | Path, duration: float, step_seconds: float = 4.0):
    """Return normalized motion/cut arrays and a safe 9:16 crop focal point.

    Optical flow is computed on 320px-wide grayscale frames. Face detection is
    sampled less frequently to keep multi-hour VOD processing bounded.
    """
    try:
        import cv2
    except Exception as exc:
        log.warning("OpenCV unavailable; visual analysis disabled: %s", exc)
        count = max(1, int(np.ceil(duration / step_seconds)))
        return {"motion": [], "cuts": [], "crop_center": 0.5, "step": step_seconds}

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        log.warning("Could not open video for visual analysis.")
        count = max(1, int(np.ceil(duration / step_seconds)))
        return {"motion": [], "cuts": [], "crop_center": 0.5, "step": step_seconds}

    cascade = None
    try:
        cascade_path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
        if cascade_path.exists():
            cascade = cv2.CascadeClassifier(str(cascade_path))
    except Exception:
        cascade = None

    motion, cuts, motion_centres, face_centres = [], [], [], []
    previous_gray = None
    previous_hist = None
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
    frame_step = max(1, int(round(fps * step_seconds))) if fps > 0 else 1
    frame_index = 0
    sample_index = 0
    try:
        # Decode the stream once in order; repeated timestamp seeks are slow
        # for long-GOP MP4 files and can stall the worker on some recordings.
        while True:
            ok, frame = cap.read()
            if not ok or frame is None:
                break
            if frame_index % frame_step != 0:
                frame_index += 1
                continue

            height, width = frame.shape[:2]
            sample_width = 320
            sample_height = max(1, int(height * sample_width / max(1, width)))
            small = cv2.resize(frame, (sample_width, sample_height), interpolation=cv2.INTER_AREA)
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)

            frame_motion = 0.0
            motion_center = 0.5
            if previous_gray is not None:
                flow = cv2.calcOpticalFlowFarneback(
                    previous_gray, gray, None, 0.5, 3, 15, 3, 5, 1.2, 0
                )
                magnitude = cv2.magnitude(flow[..., 0], flow[..., 1])
                frame_motion = float(np.mean(magnitude))
                column_energy = np.mean(magnitude, axis=0)
                total = float(np.sum(column_energy))
                if total > 1e-6:
                    motion_center = float(
                        np.sum(column_energy * np.arange(sample_width)) / total
                    ) / sample_width

            hist = cv2.calcHist([gray], [0], None, [32], [0, 256])
            cv2.normalize(hist, hist)
            cut_score = 0.0
            if previous_hist is not None:
                correlation = cv2.compareHist(previous_hist, hist, cv2.HISTCMP_CORREL)
                cut_score = float(np.clip(1.0 - correlation, 0.0, 1.0))

            if cascade is not None and sample_index % 4 == 0:
                faces = cascade.detectMultiScale(
                    gray, scaleFactor=1.1, minNeighbors=4, minSize=(20, 20)
                )
                if len(faces):
                    x, y, w, h = max(faces, key=lambda box: int(box[2]) * int(box[3]))
                    if w * h >= sample_width * sample_height * 0.003:
                        face_centres.append((x + w / 2) / sample_width)

            motion.append(frame_motion)
            cuts.append(cut_score)
            motion_centres.append(motion_center)
            previous_gray = gray
            previous_hist = hist
            sample_index += 1
            frame_index += 1
            if sample_index % 10 == 0:
                log.info("Visual analysis sampled %d frames.", sample_index)
    finally:
        cap.release()

    if not motion:
        count = max(1, int(np.ceil(duration / step_seconds)))
        return {"motion": [0.0] * count, "cuts": [0.0] * count, "crop_center": 0.5}

    # Stable facecam framing wins when a face is repeatedly detected. Otherwise
    # follow the median horizontal motion centroid, not one noisy frame.
    if len(face_centres) >= 3:
        crop_center = float(np.median(face_centres))
    else:
        useful_centres = [v for v, m in zip(motion_centres, motion) if m > 0.05]
        crop_center = float(np.median(useful_centres)) if useful_centres else 0.5

    return {
        "motion": _normalize(motion).tolist(),
        "cuts": _normalize(cuts).tolist(),
        "crop_center": float(np.clip(crop_center, 0.18, 0.82)),
        "step": step_seconds,
    }
