import io
import unittest

from PIL import Image

from inference import ROOT, STEPS, annotate, load_model, png_bytes, predict, read_photo


class PhotoToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = load_model()

    def test_checkpoint_mapping(self):
        self.assertEqual([STEPS[self.model.names[i]] for i in range(7)], list("內外夾弓大立腕"))

    def test_real_photo_and_annotation(self):
        # Existing annotated validation preview: functional check only.
        path = ROOT / "WASHHAND-main/WASHHAND-main/yolov8n_model2/val_batch0_labels.jpg"
        with Image.open(path) as collage:
            photo = collage.crop((0, 0, collage.width // 4, collage.height // 4)).convert("RGB")
        results = predict(self.model, photo, 0.69)
        self.assertTrue(results, "Existing validation sample should produce a detection")
        for result in results:
            self.assertIn(result["class"], STEPS)
            self.assertGreaterEqual(result["confidence"], 0.69)
            self.assertEqual(len(result["box"]), 4)
        marked = annotate(photo, results)
        self.assertEqual(marked.size, photo.size)
        self.assertNotEqual(marked.tobytes(), photo.tobytes())
        self.assertEqual(read_photo(png_bytes(marked)).size, photo.size)

    def test_blank_photo(self):
        self.assertEqual(predict(self.model, Image.new("RGB", (640, 480), "white"), 0.69), [])

    def test_invalid_photo(self):
        with self.assertRaises(Exception):
            read_photo(b"not an image")

    def test_exif_orientation(self):
        photo = Image.new("RGB", (100, 50), "blue")
        exif = Image.Exif()
        exif[274] = 6
        data = io.BytesIO()
        photo.save(data, format="JPEG", exif=exif)
        self.assertEqual(read_photo(data.getvalue()).size, (50, 100))


if __name__ == "__main__":
    unittest.main()
