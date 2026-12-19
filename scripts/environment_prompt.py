"""Prompt-to-scene-spec interface for procedural environment generation.

The rule-based interpreter is deliberately independent of Blender. Future language
model adapters can register here and return the same versioned scene-spec contract.
"""
import json
import re


SPEC_VERSION = 1
SCENE_TYPES = {"city", "building", "landscape", "architecture"}
STYLES = {"photorealistic", "stylized", "cyberpunk", "anime"}
TIMES = {"day", "golden_hour", "blue_hour", "night"}

_INTERPRETERS = {}


def register_interpreter(name, adapter):
    """Register a callable taking a prompt string and returning a scene-spec dict."""
    if not name or not callable(adapter):
        raise ValueError("An interpreter needs a non-empty name and callable adapter")
    _INTERPRETERS[name] = adapter


def validate_spec(spec):
    if not isinstance(spec, dict):
        raise ValueError("Scene specification must be a JSON object")
    if spec.get("version") != SPEC_VERSION:
        raise ValueError(f"Scene specification version must be {SPEC_VERSION}")
    if spec.get("scene_type") not in SCENE_TYPES:
        raise ValueError(f"scene_type must be one of {sorted(SCENE_TYPES)}")
    if spec.get("style") not in STYLES:
        raise ValueError(f"style must be one of {sorted(STYLES)}")
    if spec.get("time_of_day") not in TIMES:
        raise ValueError(f"time_of_day must be one of {sorted(TIMES)}")
    for key in ("wet", "fog", "empty"):
        if not isinstance(spec.get(key), bool):
            raise ValueError(f"{key} must be a boolean")
    if not isinstance(spec.get("description"), str) or not spec["description"].strip():
        raise ValueError("description must be a non-empty string")
    return spec


def _contains(text, *words):
    return any(re.search(rf"\b{re.escape(word)}\b", text) for word in words)


def interpret_prompt(prompt, interpreter="rules"):
    """Interpret a prompt through the named adapter and validate its stable contract."""
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("Prompt must not be empty")
    if interpreter not in _INTERPRETERS:
        raise ValueError(f"Unknown prompt interpreter '{interpreter}'")
    return validate_spec(_INTERPRETERS[interpreter](prompt.strip()))


def rule_based_interpreter(prompt):
    text = prompt.lower()
    if _contains(text, "city", "metropolis", "downtown", "skyline", "urban"):
        scene_type = "city"
    elif _contains(text, "landscape", "mountain", "mountains", "forest", "coast", "desert", "park"):
        scene_type = "landscape"
    elif _contains(text, "building", "tower", "skyscraper", "house", "office", "facade"):
        scene_type = "building"
    elif _contains(text, "architecture", "architectural", "plaza", "museum", "temple", "campus"):
        scene_type = "architecture"
    else:
        scene_type = "city"

    if _contains(text, "cyberpunk", "neon"):
        style = "cyberpunk"
    elif _contains(text, "anime", "cel-shaded", "cel shaded"):
        style = "anime"
    elif _contains(text, "stylized", "stylised", "low-poly", "low poly", "cartoon"):
        style = "stylized"
    else:
        style = "photorealistic"

    if _contains(text, "blue hour", "dusk", "twilight"):
        time_of_day = "blue_hour"
    elif _contains(text, "golden hour", "sunset", "sunrise"):
        time_of_day = "golden_hour"
    elif _contains(text, "night", "midnight"):
        time_of_day = "night"
    else:
        time_of_day = "day"

    return {
        "version": SPEC_VERSION,
        "description": prompt,
        "scene_type": scene_type,
        "style": style,
        "time_of_day": time_of_day,
        "wet": _contains(text, "rain", "rain-slicked", "wet pavement", "wet asphalt", "puddles"),
        "fog": _contains(text, "fog", "mist", "misty", "atmospheric"),
        "empty": _contains(text, "empty", "no people", "no pedestrians", "devoid of people"),
    }


register_interpreter("rules", rule_based_interpreter)


def load_spec(path):
    with open(path, encoding="utf-8") as handle:
        return validate_spec(json.load(handle))
