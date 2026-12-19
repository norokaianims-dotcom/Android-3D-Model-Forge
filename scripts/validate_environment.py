"""Validate procedural environment exports and the external glTF resource bundle."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import glb_inspect  # noqa: E402


def _check(items, name, passed, detail=""):
    items.append({"check": name, "pass": bool(passed), "detail": detail})


def validate_gltf_resources(gltf_path):
    with open(gltf_path, encoding="utf-8") as handle:
        gltf = json.load(handle)
    root = os.path.dirname(os.path.abspath(gltf_path))
    missing = []
    resources = list(gltf.get("buffers", [])) + list(gltf.get("images", []))
    for resource in resources:
        uri = resource.get("uri")
        if not uri or uri.startswith("data:"):
            continue
        if os.path.basename(uri) != uri or not os.path.isfile(os.path.join(root, uri)):
            missing.append(uri)
    external_images = [image["uri"] for image in gltf.get("images", [])
                       if image.get("uri") and not image["uri"].startswith("data:")]
    external_buffers = [buffer["uri"] for buffer in gltf.get("buffers", [])
                        if buffer.get("uri") and not buffer["uri"].startswith("data:")]
    return {
        "materials": len(gltf.get("materials", [])),
        "images": len(gltf.get("images", [])),
        "textures": len(gltf.get("textures", [])),
        "external_images": external_images,
        "external_buffers": external_buffers,
        "missing_resources": missing,
    }


def validate_bundle(out_dir):
    items = []
    manifest_path = os.path.join(out_dir, "environment.json")
    with open(manifest_path, encoding="utf-8") as handle:
        report = json.load(handle)
    glb_path = os.path.join(out_dir, report["files"][0])
    gltf_path = os.path.join(out_dir, report["files"][1])
    with open(glb_path, "rb") as handle:
        summary = glb_inspect.inspect(handle.read())
    with open(glb_path, "rb") as handle:
        gltf_binary, _ = glb_inspect.parse_glb(handle.read())
    gltf_resources = validate_gltf_resources(gltf_path)

    max_objects = report["limits"]["max_objects"]
    max_polygons = report["limits"]["max_polygons"]
    _check(items, "glb_structure_valid", summary["valid"], f"{summary['meshes']} meshes")
    _check(items, "triangle_budget_respected", summary["triangles"] <= max_polygons,
           f"{summary['triangles']} / {max_polygons}")
    _check(items, "object_budget_respected", report["objects_used"] <= max_objects,
           f"{report['objects_used']} / {max_objects}")
    _check(items, "generated_geometry_present", summary["vertices"] > 0 and summary["triangles"] > 0)
    _check(items, "pbr_materials_present", len(summary["materials"]) >= 3,
           f"{len(summary['materials'])} materials")
    glb_images = len(gltf_binary.get("images", []))
    glb_textures = len(gltf_binary.get("textures", []))
    _check(items, "glb_embeds_textures", glb_images >= 3 and glb_textures >= 3,
           f"{glb_images} images, {glb_textures} textures")
    _check(items, "gltf_has_pbr_textures",
           gltf_resources["materials"] >= 3 and gltf_resources["images"] >= 3
           and gltf_resources["textures"] >= 3,
           f"{gltf_resources['materials']} materials, {gltf_resources['images']} images, "
           f"{gltf_resources['textures']} textures")
    _check(items, "gltf_resources_resolve", not gltf_resources["missing_resources"],
           f"missing {gltf_resources['missing_resources']}")
    _check(items, "gltf_companion_textures_present",
           len(gltf_resources["external_images"]) >= 3,
           f"{len(gltf_resources['external_images'])} external texture images")
    _check(items, "gltf_companion_buffer_present",
           bool(gltf_resources["external_buffers"]),
           f"{len(gltf_resources['external_buffers'])} external buffers")
    missing_files = [filename for filename in report["files"]
                     if not os.path.isfile(os.path.join(out_dir, filename))]
    _check(items, "all_deliverables_present",
           not missing_files, f"missing {missing_files}")
    result = {
        "overall": "PASS" if all(item["pass"] for item in items) else "FAIL",
        "checks": items,
        "glb": summary,
        "gltf": gltf_resources,
        "limits": report["limits"],
    }
    return result


if __name__ == "__main__":
    try:
        result = validate_bundle(sys.argv[1] if len(sys.argv) > 1 else "out")
    except (OSError, ValueError, KeyError, IndexError, json.JSONDecodeError,
            glb_inspect.GLBError) as error:
        print(json.dumps({"overall": "FAIL", "error": str(error)}, indent=2))
        sys.exit(1)
    print(json.dumps(result, indent=2))
    if result["overall"] != "PASS":
        sys.exit(1)
