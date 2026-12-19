import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import environment_prompt  # noqa: E402


class TestEnvironmentPrompt(unittest.TestCase):
    def test_interprets_city_style_weather_and_time(self):
        spec = environment_prompt.interpret_prompt(
            "Empty futuristic city at blue hour with mist and rain-slicked roads"
        )
        self.assertEqual(spec["scene_type"], "city")
        self.assertEqual(spec["style"], "photorealistic")
        self.assertEqual(spec["time_of_day"], "blue_hour")
        self.assertTrue(spec["fog"])
        self.assertTrue(spec["wet"])
        self.assertTrue(spec["empty"])

    def test_city_context_takes_precedence_over_skyscraper_details(self):
        spec = environment_prompt.interpret_prompt(
            "A sprawling empty metropolis with towering glass skyscrapers and skybridges"
        )
        self.assertEqual(spec["scene_type"], "city")
        self.assertTrue(spec["empty"])

    def test_routes_landscape_and_style_keywords(self):
        spec = environment_prompt.interpret_prompt("Stylized anime forest landscape at golden hour")
        self.assertEqual(spec["scene_type"], "landscape")
        self.assertEqual(spec["style"], "anime")
        self.assertEqual(spec["time_of_day"], "golden_hour")

    def test_registered_language_model_adapter_uses_same_contract(self):
        name = "test-adapter"
        environment_prompt.register_interpreter(
            name, lambda prompt: {
                "version": 1, "description": prompt, "scene_type": "architecture",
                "style": "photorealistic", "time_of_day": "day",
                "wet": False, "fog": False, "empty": False,
            },
        )
        self.assertEqual(environment_prompt.interpret_prompt("Museum", name)["scene_type"], "architecture")

    def test_rejects_empty_prompt_and_invalid_spec(self):
        with self.assertRaises(ValueError):
            environment_prompt.interpret_prompt("  ")
        with self.assertRaises(ValueError):
            environment_prompt.validate_spec({"version": 1})


if __name__ == "__main__":
    unittest.main()
