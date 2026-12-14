import io
import unittest
from unittest.mock import patch

from PIL import Image
from streamlit.testing.v1 import AppTest

from inference import ROOT, png_bytes


class AppTests(unittest.TestCase):
    def test_initial_page(self):
        app = AppTest.from_file(str(ROOT / "app.py")).run(timeout=60)
        self.assertEqual(len(app.exception), 0)
        self.assertEqual(app.title[0].value, "洗手步驟測試台")
        self.assertEqual(app.slider[0].value, 0.69)

    def test_uploaded_photo_inference_and_setting_change(self):
        photo = io.BytesIO(png_bytes(Image.new("RGB", (640, 480), "white")))
        photo.name = "blank.png"
        with patch("streamlit.file_uploader", return_value=photo):
            app = AppTest.from_file(str(ROOT / "app.py")).run(timeout=60)
            self.assertEqual(len(app.exception), 0)
            app.button[0].click().run(timeout=60)
            self.assertEqual(len(app.exception), 0)
            self.assertEqual(app.metric[0].value, "沒有手")
            self.assertEqual(app.metric[1].value, "無泡泡")
            self.assertEqual(app.metric[3].value, "未偵測到")
            self.assertEqual(len(app.get("download_button")), 2)
            app.slider[0].set_value(0.5).run(timeout=60)
            self.assertEqual(len(app.exception), 0)
            self.assertEqual(len(app.metric), 0)

    def test_real_photo_and_all_thresholds(self):
        with Image.open(ROOT / "WASHHAND-main/WASHHAND-main/yolov8n_model2/val_batch0_labels.jpg") as collage:
            photo = io.BytesIO(png_bytes(collage.crop((0, 0, collage.width // 4, collage.height // 4))))
        photo.name = "validation_crop.png"
        with patch("streamlit.file_uploader", return_value=photo):
            app = AppTest.from_file(str(ROOT / "app.py")).run(timeout=60)
            for slider_index in (1, 2):
                app.button[0].click().run(timeout=60)
                self.assertEqual(len(app.exception), 0)
                self.assertNotEqual(app.metric[3].value, "未偵測到")
                self.assertEqual(len(app.dataframe), 1)
                app.radio[0].set_value("手部／泡泡").run(timeout=60)
                self.assertEqual(len(app.exception), 0)
                self.assertEqual(len(app.get("download_button")), 2)
                app.slider[slider_index].set_value(0.6).run(timeout=60)
                self.assertEqual(len(app.metric), 0)


if __name__ == "__main__":
    unittest.main()
