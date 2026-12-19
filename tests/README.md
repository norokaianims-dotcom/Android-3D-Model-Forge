# tests/

- `test_glb_inspect.py` — pure-Python tests for the GLB parser and report builder.
  Run with `python3 -m unittest discover tests` (no Blender needed). Runs in both workflows.
- `test_environment_prompt.py` and `test_environment_validation.py` — prompt-spec extensibility,
  interpretation and environment artifact/resource checks (no Blender needed).
- Full model validation (geometry, T-pose, rig) runs in Blender via `scripts/validate_model.py`
  inside the *Generate 3D Model* workflow.
- Generated environment exports are validated by `scripts/validate_environment.py` in the
  *Generate 3D Environment* workflow.
