import io
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
from PIL import Image
from starlette.testclient import TestClient

import service
from inference import ROOT, png_bytes


class ServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(service.app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)

    def test_home_and_assets(self):
        self.assertEqual(self.client.get("/api/health").status_code, 200)
        response = self.client.get("/")
        self.assertIn("WashWell", response.text)
        self.assertIn("即時攝影機", response.text)
        self.assertEqual(self.client.get("/static/app.js").status_code, 200)
        self.assertEqual(self.client.get("/static/styles.css").status_code, 200)

    def test_real_photo_and_camera_frame_endpoint(self):
        with Image.open(ROOT / "WASHHAND-main/WASHHAND-main/yolov8n_model2/val_batch0_labels.jpg") as collage:
            photo = collage.crop((0, 0, collage.width // 4, collage.height // 4)).convert("RGB")
        result = self.client.post("/api/analyze/photo", content=png_bytes(photo))
        self.assertEqual(result.status_code, 200, result.text)
        data = result.json()
        self.assertTrue(data["steps"])
        self.assertEqual(data["width"], photo.width)
        self.assertIn("has_hand", data)
        self.assertIn(data["water"]["class"], {"water_on", "water_off"})
        self.assertEqual(result.headers["cache-control"], "no-store")

    def test_invalid_and_empty_photo(self):
        for content in (b"", b"not an image"):
            response = self.client.post("/api/analyze/photo", content=content)
            self.assertEqual(response.status_code, 400)
            self.assertIn("error", response.json())

    def test_size_and_settings_limits(self):
        with patch.object(service, "PHOTO_BYTES", 4):
            self.assertEqual(self.client.post("/api/analyze/photo", content=b"12345").status_code, 413)
        for value in ("nan", "inf", "0", "1", "wrong"):
            self.assertEqual(self.client.post(f"/api/analyze/photo?steps={value}", content=b"a").status_code, 400)

    def test_video_upload_processing_and_cleanup(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.avi"
            writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, (320, 240))
            self.assertTrue(writer.isOpened())
            for _ in range(12):
                writer.write(np.full((240, 320, 3), 255, dtype=np.uint8))
            writer.release()
            response = self.client.post("/api/videos?filename=test.avi", content=path.read_bytes())
        self.assertEqual(response.status_code, 202, response.text)
        job_id = response.json()["id"]
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            job = self.client.get(f"/api/videos/{job_id}").json()
            if job["status"] in {"done", "error"}:
                break
            time.sleep(0.05)
        self.assertEqual(job["status"], "done", job)
        summary = job["result"]["summary"]
        self.assertEqual(summary["samples"], 3)
        self.assertEqual(summary["sample_fps"], 2)
        self.assertAlmostEqual(summary["duration"], 1.2)
        self.assertEqual(summary["detected_steps"], [])
        self.assertEqual(self.client.delete(f"/api/videos/{job_id}").status_code, 200)
        cancelled = self.client.get(f"/api/videos/{job_id}").json()
        self.assertEqual(cancelled["status"], "cancelled")
        self.assertNotIn("result", cancelled)

    def test_video_rejections(self):
        self.assertEqual(self.client.post("/api/videos?filename=bad.exe", content=b"x").status_code, 400)
        self.assertEqual(self.client.get("/api/videos/missing").status_code, 404)
        with patch.object(service, "VIDEO_BYTES", 4):
            self.assertEqual(self.client.post("/api/videos?filename=test.mp4", content=b"12345").status_code, 413)
        self.assertFalse(any(j["status"] == "uploading" for j in service.JOBS.values()))

    def test_cancel_before_processing_removes_source(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cancel.mp4"
            path.write_bytes(b"temporary")
            event = threading.Event()
            event.set()
            service.JOBS["cancel-test"] = {"status": "queued", "cancel": event}
            service.process_video("cancel-test", path, (0.69, 0.4, 0.7))
            self.assertFalse(path.exists())
            self.assertEqual(service.JOBS.pop("cancel-test")["status"], "cancelled")

    def test_summary_counts_top_action_and_last_interval(self):
        steps = [{"class": "step1", "confidence": .9}, {"class": "step2", "confidence": .8}]
        analysis = {"steps": steps, "has_hand": True, "has_bubble": False, "water": {"has_water": None}}
        timeline = [{"time": 0, "analysis": analysis}, {"time": .5, "analysis": analysis}]
        summary = service.summarize_timeline(timeline, .8)
        self.assertEqual(summary["step_seconds_estimate"]["step1"], .8)
        self.assertEqual(summary["step_samples"]["step2"], 0)
        self.assertEqual(summary["auxiliary"]["water_uncertain_samples"], 2)


if __name__ == "__main__":
    unittest.main()
