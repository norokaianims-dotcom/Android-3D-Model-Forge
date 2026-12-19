import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import validate_environment  # noqa: E402


class TestEnvironmentValidation(unittest.TestCase):
    def test_validates_export_limits_textures_and_bundle(self):
        with tempfile.TemporaryDirectory() as out:
            files = ["scene.glb", "scene.gltf", "scene.blend", "preview.png"]
            for name in files:
                open(os.path.join(out, name), "wb").close()
            with open(os.path.join(out, "scene.gltf"), "w", encoding="utf-8") as handle:
                json.dump({
                    "materials": [{}] * 8, "textures": [{}] * 8,
                    "images": [{"uri": f"texture-{n}.png"} for n in range(8)],
                    "buffers": [{"uri": "scene.bin"}],
                }, handle)
            for name in [f"texture-{n}.png" for n in range(8)] + ["scene.bin"]:
                open(os.path.join(out, name), "wb").close()
            report = {
                "files": files, "limits": {"max_objects": 100, "max_polygons": 10000},
                "objects_used": 20,
            }
            with open(os.path.join(out, "environment.json"), "w", encoding="utf-8") as handle:
                json.dump(report, handle)
            summary = {"valid": True, "meshes": 8, "triangles": 5000, "vertices": 3000,
                       "materials": [str(n) for n in range(8)]}
            binary = {"images": [{}] * 8, "textures": [{}] * 8}
            with patch.object(validate_environment.glb_inspect, "inspect", return_value=summary), \
                    patch.object(validate_environment.glb_inspect, "parse_glb",
                                 return_value=(binary, b"")):
                result = validate_environment.validate_bundle(out)
            self.assertEqual(result["overall"], "PASS")
            self.assertTrue(result["gltf"]["external_images"])
            self.assertTrue(result["gltf"]["external_buffers"])

    def test_missing_external_texture_is_reported(self):
        with tempfile.TemporaryDirectory() as out:
            path = os.path.join(out, "scene.gltf")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"images": [{"uri": "missing.png"}]}, handle)
            self.assertEqual(validate_environment.validate_gltf_resources(path)["missing_resources"],
                             ["missing.png"])


if __name__ == "__main__":
    unittest.main()
