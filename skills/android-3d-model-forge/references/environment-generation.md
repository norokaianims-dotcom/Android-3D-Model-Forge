# Procedural environments

Environment generation is a separate pipeline from humanoid generation:

| Path | Role |
|---|---|
| `scripts/environment_prompt.py` | Versioned prompt-to-scene-spec contract and pluggable interpreter registry |
| `scripts/generate_environment.py` | Blender geometry, materials, lighting, preview, GLB/glTF/BLEND export |
| `scripts/validate_environment.py` | Geometry-budget, PBR texture, and external glTF resource validation |
| `.github/workflows/generate-environment.yml` | Headless Blender job and downloadable Actions artifact |

## Prompt interpretation and extension

The `rules` interpreter maps common descriptions to scene category (`city`, `building`,
`architecture`, or `landscape`), visual style, time of day, wet surfaces, fog and emptiness.
This intentionally needs no network access or credentials. The stable version-1 JSON shape is:

```json
{
  "version": 1,
  "description": "Empty glass city at blue hour with mist",
  "scene_type": "city",
  "style": "photorealistic",
  "time_of_day": "blue_hour",
  "wet": false,
  "fog": true,
  "empty": true
}
```

An AI service can later be connected by registering a callable with
`environment_prompt.register_interpreter(name, adapter)`. The callable accepts the prompt
and returns the same schema; `validate_spec()` rejects unsupported or malformed responses.
The generator can also consume a validated model-produced JSON file with `--spec-json`.

## Geometry, materials and exports

Geometry is created from deterministic, measured architectural components: road grids and markings,
sidewalks, repeated floor/window modules, glazed entrances, roof equipment, skybridges, streetlights,
plazas, terrain, roads and vegetation. Seeded variation avoids identical building blocks. People and
traffic are not generated. Meshes are combined by material to reduce draw calls for mobile viewers.

`--max-objects` limits authored scene elements; `--max-polygons` limits generated triangles. Default
budgets are 7,000 elements and 90,000 triangles, with hard safety ceilings. Truncated geometry is
reported in `environment.json`.

PBR materials use packed image base-color maps plus metallic/roughness values. GLB embeds the images;
separate glTF writes the `.bin` and image files next to its JSON. `validate_environment.py` checks both
formats, texture references and configured budgets. The editable BLEND and preview retain the complete
Blender lighting and optional world-volume fog. Portable standard glTF does not have a volumetric-fog
representation, so fog is not promised in third-party glTF viewers.

## Run from a phone

Run **Actions → Generate 3D Environment** from the GitHub website. Prompt, seed, object budget, triangle
budget and preview resolution are workflow inputs. The 30-day artifact contains GLB, glTF resources,
editable BLEND, preview, generation manifest and validation results.
