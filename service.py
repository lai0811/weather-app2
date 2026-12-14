"""Same-origin local web service for photos, sampled videos and browser cameras."""
from __future__ import annotations

import asyncio
import logging
import math
import os
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path

import cv2
from PIL import Image, UnidentifiedImageError
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from inference import ROOT, STEPS, load_models, predict_all, read_photo

logger = logging.getLogger(__name__)
VIDEO_SECONDS = 300
VIDEO_FPS = 2
VIDEO_BYTES = 100 * 1024 * 1024
PHOTO_BYTES = 20 * 1024 * 1024
JOB_TTL = 3600
JOBS: dict[str, dict] = {}
JOB_LOCK = threading.RLock()
INFERENCE_SLOTS = threading.BoundedSemaphore(4)
EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="wash-video")


class InputError(ValueError):
    def __init__(self, message: str, status: int = 400):
        self.status = status
        super().__init__(message)


@lru_cache(maxsize=1)
def get_models():
    return load_models()


def settings(request: Request) -> tuple[float, float, float]:
    values = []
    for key, default in (("steps", 0.69), ("hands", 0.40), ("water", 0.50)):
        try:
            value = float(request.query_params.get(key, default))
        except (ValueError, TypeError):
            raise InputError("信心門檻必須是數值。")
        if not math.isfinite(value) or not 0.05 <= value <= 0.95:
            raise InputError("信心門檻必須介於 0.05 與 0.95。")
        values.append(value)
    return tuple(values)


def analyze_photo(data: bytes, thresholds: tuple) -> dict:
    try:
        photo = read_photo(data)
    except (ValueError, OSError, UnidentifiedImageError, Image.DecompressionBombError):
        raise InputError("無法讀取照片，請使用有效的 JPG、PNG 或 WebP，且不超過 2,500 萬像素。")
    started = time.perf_counter()
    analysis = predict_all(get_models(), photo, *thresholds)
    return {**analysis, "width": photo.width, "height": photo.height,
            "inference_seconds": round(time.perf_counter() - started, 3)}


async def read_limited(request: Request, limit: int, target=None):
    """Enforce the actual streamed size even without Content-Length."""
    total = 0
    chunks = []
    async for chunk in request.stream():
        total += len(chunk)
        if total > limit:
            raise InputError(f"檔案超過 {limit // (1024 * 1024)} MB 上限。", 413)
        if target is None:
            chunks.append(chunk)
        else:
            await run_in_threadpool(target.write, chunk)
    if total == 0:
        raise InputError("請先選擇檔案。")
    return b"".join(chunks) if target is None else total


def summarize_timeline(timeline: list[dict], duration: float) -> dict:
    counts = {key: 0 for key in STEPS}
    seconds = {key: 0.0 for key in STEPS}
    for i, item in enumerate(timeline):
        steps = item["analysis"]["steps"]
        # Count a single highest-confidence action per sample to avoid double counting.
        if steps:
            key = steps[0]["class"]
            end = timeline[i + 1]["time"] if i + 1 < len(timeline) else duration
            counts[key] += 1
            seconds[key] += max(0, end - item["time"])
    n = len(timeline)
    return {"detected_steps": [key for key in STEPS if counts[key]],
            "step_samples": counts, "step_seconds_estimate": {k: round(v, 2) for k, v in seconds.items()},
            "samples": n, "duration": round(duration, 3), "sample_fps": VIDEO_FPS,
            "auxiliary": {"hand_samples": sum(x["analysis"]["has_hand"] for x in timeline),
                          "bubble_samples": sum(x["analysis"]["has_bubble"] for x in timeline),
                          "water_on_samples": sum(x["analysis"]["water"]["has_water"] is True for x in timeline),
                          "water_uncertain_samples": sum(x["analysis"]["water"]["has_water"] is None for x in timeline)}}


def update_job(job_id: str, **values):
    with JOB_LOCK:
        if job_id in JOBS:
            JOBS[job_id].update(values)


def process_video(job_id: str, path: Path, thresholds: tuple):
    cap = None
    try:
        with JOB_LOCK:
            if JOBS[job_id]["cancel"].is_set():
                update_job(job_id, status="cancelled")
                return
        update_job(job_id, status="processing")
        cap = cv2.VideoCapture(str(path))
        if not cap.isOpened():
            raise InputError("無法解碼影片，請改用 MP4（H.264）、WebM 或 MOV。")
        fps = cap.get(cv2.CAP_PROP_FPS)
        total = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        if not math.isfinite(fps) or fps <= 0 or not math.isfinite(total) or total <= 0:
            raise InputError("無法取得影片長度與影格率，請先重新轉存影片。")
        duration = total / fps
        if duration > VIDEO_SECONDS:
            raise InputError("影片最長 5 分鐘，請先裁切後再上傳。")
        if cap.get(cv2.CAP_PROP_FRAME_WIDTH) * cap.get(cv2.CAP_PROP_FRAME_HEIGHT) > 25_000_000:
            raise InputError("影片解析度過大，請先縮小後再上傳。")
        models = get_models()
        timeline = []
        frame_index, next_sample = 0, 0.0
        while True:
            with JOB_LOCK:
                if JOBS[job_id]["cancel"].is_set():
                    update_job(job_id, status="cancelled")
                    return
            ok = cap.grab()
            if not ok:
                break
            timestamp = frame_index / fps
            frame_index += 1
            if timestamp >= VIDEO_SECONDS:
                raise InputError("影片實際長度超過 5 分鐘。")
            if timestamp + 1e-6 < next_sample:
                continue
            ok, bgr = cap.retrieve()
            if not ok:
                raise InputError("影片包含無法解碼的影格，請重新轉存後再試。")
            photo = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
            # Rescale before inference to bound memory and response coordinates.
            photo.thumbnail((1280, 1280))
            analysis = predict_all(models, photo, *thresholds)
            timeline.append({"time": round(timestamp, 3), "width": photo.width,
                             "height": photo.height, "analysis": analysis})
            next_sample += 1 / VIDEO_FPS
            update_job(job_id, progress=min(99, round(frame_index / total * 100)), samples=len(timeline))
        if not timeline:
            raise InputError("影片沒有可讀取的影格。")
        duration = min(duration, frame_index / fps)
        with JOB_LOCK:
            if JOBS[job_id]["cancel"].is_set():
                update_job(job_id, status="cancelled")
            else:
                update_job(job_id, status="done", progress=100,
                           result={"timeline": timeline, "summary": summarize_timeline(timeline, duration)})
    except InputError as error:
        update_job(job_id, status="error", error=str(error))
    except Exception:
        logger.exception("Video inference failed")
        update_job(job_id, status="error", error="影片處理失敗，請確認模型可用或更換影片重試。")
    finally:
        if cap is not None:
            cap.release()
        path.unlink(missing_ok=True)
        update_job(job_id, finished=time.time())


def cleanup_jobs():
    with JOB_LOCK:
        for key in list(JOBS):
            if JOBS[key].get("finished", float("inf")) < time.time() - JOB_TTL:
                del JOBS[key]


async def cleanup_loop():
    while True:
        await asyncio.sleep(60)
        cleanup_jobs()


@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(cleanup_loop())
    yield
    task.cancel()
    with JOB_LOCK:
        for job in JOBS.values():
            job["cancel"].set()
    EXECUTOR.shutdown(wait=True, cancel_futures=False)


async def home(request):
    return FileResponse(ROOT / "web/index.html")


async def health(request):
    return JSONResponse({"status": "ok", "service": "WashWell", "video_sample_fps": VIDEO_FPS})


async def photo_endpoint(request):
    thresholds = settings(request)
    if not INFERENCE_SLOTS.acquire(blocking=False):
        raise InputError("目前使用人數較多，請稍後再試。", 429)
    try:
        data = await read_limited(request, PHOTO_BYTES)
        result = await run_in_threadpool(analyze_photo, data, thresholds)
        return JSONResponse(result, headers={"Cache-Control": "no-store"})
    finally:
        INFERENCE_SLOTS.release()


async def video_endpoint(request):
    thresholds = settings(request)
    extension = Path(request.query_params.get("filename", "video.mp4")).suffix.lower()
    if extension not in {".mp4", ".mov", ".webm", ".avi"}:
        raise InputError("請上傳 MP4、MOV、WebM 或 AVI 影片。")
    cleanup_jobs()
    with JOB_LOCK:
        if sum(j["status"] in {"uploading", "queued", "processing"} for j in JOBS.values()) >= 4:
            raise InputError("影片佇列已滿，請稍後再試。", 429)
        job_id = uuid.uuid4().hex
        JOBS[job_id] = {"status": "uploading", "progress": 0, "samples": 0, "cancel": threading.Event()}
    # Temporary input is removed on success, cancellation and failure.
    handle, name = tempfile.mkstemp(suffix=extension, prefix="washwell_")
    path = Path(name)
    try:
        with os.fdopen(handle, "wb") as target:
            await read_limited(request, VIDEO_BYTES, target)
        update_job(job_id, status="queued")
        EXECUTOR.submit(process_video, job_id, path, thresholds)
    except BaseException:
        path.unlink(missing_ok=True)
        with JOB_LOCK:
            JOBS.pop(job_id, None)
        raise
    return JSONResponse({"id": job_id}, status_code=202, headers={"Cache-Control": "no-store"})


async def job_endpoint(request):
    with JOB_LOCK:
        job = JOBS.get(request.path_params["job_id"])
        if job is None:
            raise InputError("找不到影片任務，可能已到期，請重新上傳。", 404)
        if request.method == "DELETE":
            job["cancel"].set()
            # Do not retain completed report after an explicit reset.
            job.pop("result", None)
            if job["status"] in {"done", "error"}:
                job["status"] = "cancelled"
            return JSONResponse({"status": "cancelling"})
        return JSONResponse({k: v for k, v in job.items() if k not in {"cancel", "finished"}},
                            headers={"Cache-Control": "no-store"})


async def input_error(request, error):
    return JSONResponse({"error": str(error)}, status_code=error.status)


async def server_error(request, error):
    logger.error("Inference service failed", exc_info=(type(error), error, error.__traceback__))
    return JSONResponse({"error": "模型服務暫時無法處理，請稍後再試。"}, status_code=500)


app = Starlette(routes=[Route("/", home), Route("/api/health", health),
                         Route("/api/analyze/photo", photo_endpoint, methods=["POST"]),
                         Route("/api/videos", video_endpoint, methods=["POST"]),
                         Route("/api/videos/{job_id}", job_endpoint, methods=["GET", "DELETE"]),
                         Mount("/static", StaticFiles(directory=ROOT / "web"), name="static")],
                exception_handlers={InputError: input_error, Exception: server_error}, lifespan=lifespan)
