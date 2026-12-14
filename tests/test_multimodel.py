import unittest

from PIL import Image

from inference import (load_models, predict_all, summarize_hands, summarize_water,
                       annotate, ROOT)


class StateTests(unittest.TestCase):
    def test_no_boxes(self):
        self.assertEqual(summarize_hands([]), {"has_hand": False, "has_bubble": False})

    def test_clean_hand(self):
        self.assertEqual(summarize_hands([{"class": "hand"}]),
                         {"has_hand": True, "has_bubble": False})

    def test_soapy_hand_and_mixed(self):
        for boxes in ([{"class": "soapy"}], [{"class": "hand"}, {"class": "soapy"}]):
            self.assertEqual(summarize_hands(boxes), {"has_hand": True, "has_bubble": True})

    def test_water_threshold_and_uncertainty(self):
        self.assertIs(summarize_water("water_on", 0.70, 0.70)["has_water"], True)
        self.assertIs(summarize_water("water_off", 0.90, 0.70)["has_water"], False)
        for label in ("water_on", "water_off"):
            self.assertIsNone(summarize_water(label, 0.69, 0.70)["has_water"])

    def test_water_on_threshold_applies_even_when_water_off_is_top_class(self):
        for on_score, expected in ((0.50, True), (0.49, False), (0.45, False)):
            water = summarize_water("water_off", 1 - on_score, 0.50,
                                    water_on_confidence=on_score)
            self.assertIs(water["has_water"], expected)
            self.assertEqual(water["water_on_confidence"], on_score)

    def test_actual_three_model_pipeline(self):
        models = load_models()
        self.assertEqual(models["water"].task, "classify")
        self.assertEqual(set(models["hands"].names.values()), {"hand", "soapy"})
        with Image.open(ROOT / "WASHHAND-main/WASHHAND-main/yolov8n_model2/val_batch0_labels.jpg") as collage:
            photo = collage.crop((0, 0, collage.width // 4, collage.height // 4)).convert("RGB")
        result = predict_all(models, photo)
        self.assertTrue(result["steps"])
        self.assertEqual(result["has_hand"], bool(result["hands"]))
        self.assertEqual(result["has_bubble"], any(d["class"] == "soapy" for d in result["hands"]))
        self.assertIn(result["water"]["class"], {"water_on", "water_off"})
        self.assertGreaterEqual(result["water"]["confidence"], 0)
        self.assertLessEqual(result["water"]["confidence"], 1)
        self.assertEqual(result["water"]["has_water"], result["water"]["water_on_confidence"] >= 0.50)
        self.assertEqual(annotate(photo, result["steps"] + result["hands"]).size, photo.size)
        # Force a low-confidence state using the same real classification score.
        result = predict_all(models, photo, water_confidence=1.01)
        self.assertIsNone(result["water"]["has_water"])


if __name__ == "__main__":
    unittest.main()
