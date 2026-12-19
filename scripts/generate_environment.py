"""Build detailed, prompt-driven architectural environments with Blender.

Run inside Blender 4.2:
  blender -b --factory-startup --python-exit-code 1 \
    --python scripts/generate_environment.py -- --prompt "Empty city at blue hour" --out out

The scene specification is versioned and supplied by environment_prompt.py. Scene
geometry is merged by material to keep exports manageable on mobile viewers; the
object budget counts authored scene elements and the polygon budget counts triangles.
"""
import argparse
import json
import math
import os
import random
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import environment_prompt  # noqa: E402


PALETTE = {
    "asphalt": ("#252B35", 0.24, 0.05),
    "pavement": ("#85878A", 0.82, 0.0),
    "concrete": ("#777C83", 0.68, 0.05),
    "limestone": ("#A9A69D", 0.62, 0.0),
    "glass": ("#385568", 0.16, 0.62),
    "warm_windows": ("#FFBF70", 0.22, 0.18),
    "cool_windows": ("#75C9E8", 0.2, 0.2),
    "metal": ("#343D48", 0.28, 0.78),
    "markings": ("#E5D9B6", 0.62, 0.0),
    "foliage": ("#354D3C", 0.84, 0.0),
    "water": ("#203D4C", 0.08, 0.58),
    "soil": ("#574F42", 0.94, 0.0),
    "terrain": ("#536548", 0.9, 0.0),
    "roof": ("#4B5159", 0.68, 0.15),
}

HEX_VARIANTS = {
    "cyberpunk": {"asphalt": "#171D30", "glass": "#172F46", "warm_windows": "#FF6B43",
                  "cool_windows": "#19C8F0", "foliage": "#263D39"},
    "anime": {"asphalt": "#39485F", "glass": "#6092A8", "warm_windows": "#FFDC8A",
              "cool_windows": "#A1E7F5", "foliage": "#5F8C68"},
    "stylized": {"asphalt": "#37424B", "glass": "#477184", "warm_windows": "#F8C779",
                 "cool_windows": "#81D1DD", "foliage": "#557451"},
}


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Generate an environment from a text prompt")
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--spec-json", help="Optional versioned scene-spec JSON from an external AI interpreter")
    parser.add_argument("--interpreter", default="rules", help="Registered prompt interpreter (default: rules)")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--max-objects", type=int, default=7000, help="Maximum authored scene elements")
    parser.add_argument("--max-polygons", type=int, default=90000, help="Maximum output triangles")
    parser.add_argument("--out", default="out")
    parser.add_argument("--resolution", type=int, default=960)
    return parser.parse_args(argv)


def _linear_color(hex_color):
    channels = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)


def _texture_image(name, color, seed):
    """Create a small packed color texture; unlike shader noise, this survives glTF export."""
    rng = random.Random(seed)
    image = bpy.data.images.new(name, width=64, height=64, alpha=True)
    base = _linear_color(color)
    pixels = []
    for y in range(64):
        for x in range(64):
            grain = rng.uniform(-0.055, 0.055)
            broad = math.sin(x * 0.21 + y * 0.08) * 0.035
            for value in base:
                pixels.append(max(0.0, min(1.0, value * (1.0 + grain + broad))))
            pixels.append(1.0)
    image.pixels = pixels
    image.pack()
    return image


def _create_material(name, color, roughness, metallic, seed, emission=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    output = nodes.new("ShaderNodeOutputMaterial")
    shader = nodes.new("ShaderNodeBsdfPrincipled")
    shader.inputs["Roughness"].default_value = roughness
    shader.inputs["Metallic"].default_value = metallic
    image = _texture_image(f"Texture_{name}", color, seed)
    texture = nodes.new("ShaderNodeTexImage")
    texture.image = image
    texture.interpolation = "Linear"
    links.new(texture.outputs["Color"], shader.inputs["Base Color"])
    if emission:
        emission_socket = shader.inputs.get("Emission Color") or shader.inputs.get("Emission")
        if emission_socket:
            emission_socket.default_value = (*_linear_color(color), 1.0)
        strength = shader.inputs.get("Emission Strength")
        if strength:
            strength.default_value = emission
    links.new(shader.outputs["BSDF"], output.inputs["Surface"])
    mat.diffuse_color = (*_linear_color(color), 1.0)
    return mat


class SceneBuilder:
    def __init__(self, spec, seed, max_objects, max_polygons):
        if max_objects < 20 or max_polygons < 1200:
            raise ValueError("Limits must allow at least 20 objects and 1,200 triangles")
        self.spec = spec
        self.rng = random.Random(seed)
        self.max_objects = max_objects
        self.max_polygons = max_polygons
        self.objects_used = 0
        self.triangles_used = 0
        self.mesh_data = {}
        self.materials = {}
        self.skipped = 0
        overrides = HEX_VARIANTS.get(spec["style"], {})
        for index, (name, (color, roughness, metallic)) in enumerate(PALETTE.items()):
            color = overrides.get(name, color)
            if name == "asphalt" and spec["wet"]:
                roughness, metallic = 0.075, 0.22
            elif name == "water":
                roughness = 0.055
            glow = 1.5 if name in {"warm_windows", "cool_windows"} else 0.0
            self.materials[name] = _create_material(
                name, color, roughness, metallic, seed + index * 101, glow
            )

    def _reserve(self, elements, triangles):
        if (self.objects_used + elements > self.max_objects
                or self.triangles_used + triangles > self.max_polygons):
            self.skipped += elements
            return False
        self.objects_used += elements
        self.triangles_used += triangles
        return True

    def box(self, material, center, size, rotation=0.0):
        if not self._reserve(1, 12):
            return False
        cx, cy, cz = center
        sx, sy, sz = (v / 2 for v in size)
        co = [(-sx, -sy, -sz), (sx, -sy, -sz), (sx, sy, -sz), (-sx, sy, -sz),
              (-sx, -sy, sz), (sx, -sy, sz), (sx, sy, sz), (-sx, sy, sz)]
        if rotation:
            angle = math.radians(rotation)
            ca, sa = math.cos(angle), math.sin(angle)
            co = [(x * ca - y * sa, x * sa + y * ca, z) for x, y, z in co]
        verts = [(x + cx, y + cy, z + cz) for x, y, z in co]
        faces = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
                 (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        batch = self.mesh_data.setdefault(material, {"verts": [], "faces": [], "uvs": []})
        base = len(batch["verts"])
        batch["verts"].extend(verts)
        for face in faces:
            batch["faces"].append(tuple(base + i for i in face))
            p = [verts[base + i] for i in face]
            nx = (p[1][1] - p[0][1]) * (p[2][2] - p[0][2]) - (p[1][2] - p[0][2]) * (p[2][1] - p[0][1])
            ny = (p[1][2] - p[0][2]) * (p[2][0] - p[0][0]) - (p[1][0] - p[0][0]) * (p[2][2] - p[0][2])
            if abs(nx) >= abs(ny) and abs(nx) >= 1e-8:
                axes = (1, 2)
            elif abs(ny) >= 1e-8:
                axes = (0, 2)
            else:
                axes = (0, 1)
            batch["uvs"].extend(((pnt[axes[0]] * 0.22, pnt[axes[1]] * 0.22) for pnt in p))
        return True

    def terrain(self, size=240, resolution=42):
        cells = resolution - 1
        triangles = cells * cells * 2
        if not self._reserve(1, triangles):
            return
        verts, faces, uvs = [], [], []
        for iy in range(resolution):
            y = (iy / cells - 0.5) * size
            for ix in range(resolution):
                x = (ix / cells - 0.5) * size
                z = self._terrain_height(x, y)
                verts.append((x, y, z))
        for iy in range(cells):
            for ix in range(cells):
                a = iy * resolution + ix
                b, c, d = a + 1, a + resolution + 1, a + resolution
                faces.extend(((a, b, c), (a, c, d)))
                uvs.extend(((ix / cells, iy / cells), (ix / cells + 1 / cells, iy / cells),
                            (ix / cells + 1 / cells, iy / cells + 1 / cells),
                            (ix / cells, iy / cells), (ix / cells + 1 / cells, iy / cells + 1 / cells),
                            (ix / cells, iy / cells + 1 / cells)))
        self.mesh_data["terrain_surface"] = {"verts": verts, "faces": faces, "uvs": uvs,
                                             "triangle_mesh": True}

    @staticmethod
    def _terrain_height(x, y):
        waves = (math.sin(x * 0.038) * math.cos(y * 0.031) * 3.1
                 + math.sin((x + y) * 0.014) * 5.2
                 + math.cos(y * 0.071) * 0.8)
        return max(-0.5, waves - 2.0)

    def _building(self, x, y, width, depth, floors, facade):
        floor_height = self.rng.uniform(3.0, 4.0)
        height = floors * floor_height
        self.box(facade, (x, y, height / 2), (width, depth, height))
        roof_height = max(0.35, min(1.1, height * 0.025))
        self.box("roof", (x, y, height + roof_height / 2), (width + 0.5, depth + 0.5, roof_height))
        # A low podium, roof machinery and parapet make the skyline less repetitive.
        self.box("concrete", (x, y, 0.6), (width + 1.3, depth + 1.3, 1.2))
        if height > 18:
            self.box("metal", (x, y, height + roof_height + 1.0),
                     (width * 0.24, depth * 0.22, 1.8))
            self.box("metal", (x, y, height + roof_height + 2.1),
                     (0.18, 0.18, 2.4))

        columns = max(2, min(8, int(width // 3.3)))
        rows = max(1, min(22, floors))
        inset = min(1.1, width * 0.13)
        for row in range(rows):
            z = (row + 0.58) * floor_height
            if z >= height - 0.4:
                continue
            for col in range(columns):
                px = x + (col - (columns - 1) / 2) * (width - 2 * inset) / columns
                panel_w = max(0.65, (width - 2 * inset) / columns * 0.62)
                panel_h = floor_height * 0.45
                window_mat = "warm_windows" if self.rng.random() < 0.58 else "cool_windows"
                for side in (-1, 1):
                    self.box("glass", (px, y + side * (depth / 2 + 0.035), z),
                             (panel_w + 0.18, 0.12, panel_h + 0.18))
                    self.box(window_mat, (px, y + side * (depth / 2 + 0.105), z),
                             (panel_w, 0.04, panel_h))
                # Fewer side windows keep complexity bounded for deep blocks.
                if col % 2 == 0:
                    py = y + (col - (columns - 1) / 2) * max(1.0, depth / columns)
                    for side in (-1, 1):
                        self.box("glass", (x + side * (width / 2 + 0.035), py, z),
                                 (0.12, panel_w + 0.12, panel_h + 0.18))
                        self.box(window_mat, (x + side * (width / 2 + 0.105), py, z),
                                 (0.04, panel_w, panel_h))

        # Vertical fins and a recessed, glazed entrance articulate the street facade.
        for side in (-1, 1):
            self.box("metal", (x, y + side * (depth / 2 + 0.15), height * 0.53),
                     (0.16, 0.2, height * 0.93))
            self.box("glass", (x, y - depth / 2 - 0.12, 1.3), (2.8, 0.18, 2.4))

    def _trees(self, xs, ys, ground_heights=None):
        if ground_heights is None:
            ground_heights = [0.2] * len(xs)
        for x, y, ground in zip(xs, ys, ground_heights):
            height = self.rng.uniform(4.0, 7.0)
            self.box("metal", (x, y, ground + height * 0.35), (0.45, 0.45, height * 0.7))
            crown = self.rng.uniform(2.7, 4.0)
            self.box("foliage", (x, y, ground + height), (crown, crown, crown * 0.92))

    def city(self, compact=False):
        span = 150 if compact else 216
        street_width = 16.0
        spacing = 54.0
        self.box("asphalt", (0, 0, -0.22), (span, span, 0.35))
        for offset in (-spacing, 0, spacing):
            self.box("asphalt", (offset, 0, -0.01), (street_width, span, 0.16))
            self.box("asphalt", (0, offset, -0.01), (span, street_width, 0.16))
            for edge in (-1, 1):
                self.box("pavement", (offset + edge * (street_width / 2 + 2), 0, 0.06),
                         (3.5, span, 0.3))
                self.box("pavement", (0, offset + edge * (street_width / 2 + 2), 0.06),
                         (span, 3.5, 0.3))
        # Repeated lane dashes create clear road scale without adding traffic.
        for y in range(-int(span / 2) + 10, int(span / 2), 9):
            self.box("markings", (0, y, 0.085), (0.22, 3.4, 0.035))
        for x in range(-int(span / 2) + 10, int(span / 2), 9):
            self.box("markings", (x, 0, 0.085), (3.4, 0.22, 0.035))
        for ix in (-spacing, 0, spacing):
            for iy in (-spacing, 0, spacing):
                for stripe in range(6):
                    self.box("markings", (ix - 5.0 + stripe * 2.0, iy - 8.0, 0.09),
                             (1.25, 4.2, 0.04))
        if self.spec["wet"]:
            for _ in range(18):
                if self.rng.random() < 0.5:
                    px, py = self.rng.uniform(-span / 2, span / 2), self.rng.choice((-7, 7))
                else:
                    px, py = self.rng.choice((-7, 7)), self.rng.uniform(-span / 2, span / 2)
                self.box("water", (px, py, 0.083),
                         (self.rng.uniform(1.0, 3.5), self.rng.uniform(0.5, 1.8), 0.018),
                         self.rng.uniform(-18, 18))
        for center_x in (-spacing / 2, spacing / 2):
            for center_y in (-spacing / 2, spacing / 2):
                if self.rng.random() < 0.12:
                    continue
                for i in range(self.rng.randint(2, 4)):
                    x = center_x + self.rng.uniform(-7, 7)
                    y = center_y + self.rng.uniform(-7, 7)
                    width = self.rng.uniform(11, 18)
                    depth = self.rng.uniform(11, 18)
                    floors = self.rng.randint(5 if compact else 8, 15 if compact else 27)
                    facade = self.rng.choice(("limestone", "concrete", "glass"))
                    self._building(x, y, width, depth, floors, facade)
        # Selected elevated skybridges and a formal central plaza.
        if not compact:
            for y in (-spacing / 2, spacing / 2):
                self.box("metal", (0, y, 14), (street_width + 16, 1.4, 0.55))
        if self.spec["style"] == "cyberpunk":
            for x, y in ((-20, -27), (19, 27), (27, -20), (-27, 20)):
                self.box("metal", (x, y, 20), (5.8, 0.55, 3.2))
                self.box("cool_windows", (x, y - 0.32, 20),
                         (5.2, 0.08, 2.55))
        self._street_lights(span)
        self._trees([-39, 39, -39, 39], [-39, -39, 39, 39])
        return span

    def _street_lights(self, span):
        for x in (-12, 12):
            for y in range(-int(span / 2) + 18, int(span / 2), 32):
                self.box("metal", (x, y, 4.6), (0.23, 0.23, 9.2))
                self.box("metal", (x * 0.82, y, 8.95), (1.9, 0.28, 0.18))
                if len([o for o in bpy.data.objects if o.type == "LIGHT"]) < 18:
                    data = bpy.data.lights.new("Streetlight", "POINT")
                    data.energy = 420
                    data.color = (1.0, 0.63, 0.32)
                    data.shadow_soft_size = 3.0
                    lamp = bpy.data.objects.new("Streetlight", data)
                    bpy.context.scene.collection.objects.link(lamp)
                    lamp.location = (x, y, 8.8)

    def architecture(self):
        self.box("pavement", (0, 0, -0.28), (100, 100, 0.45))
        self.box("water", (0, -13, -0.02), (22, 12, 0.045))
        self._building(0, 7, 30, 25, 16, "limestone")
        for x, y, width, depth in ((-31, 0, 19, 17), (31, 0, 19, 17),
                                   (-20, 33, 14, 14), (22, 33, 14, 14)):
            self._building(x, y, width, depth, self.rng.randint(5, 9), "concrete")
        # Monumental colonnade, entrance stairs and a glass-roofed skybridge.
        for x in range(-19, 20, 5):
            self.box("limestone", (x, -7, 5.0), (0.85, 0.85, 10.0))
        self.box("roof", (0, -7, 10.4), (42, 2.1, 1.2))
        for step in range(5):
            self.box("concrete", (0, -20 + step * 1.4, 0.2 + step * 0.12),
                     (30 - step * 2.0, 1.5, 0.35))
        self.box("glass", (0, 24, 15), (30, 3, 1.8))
        self._street_lights(100)

    def landscape(self):
        self.terrain()
        # Winding road as a sequence of rotated asphalt tiles following a broad curve.
        for index in range(30):
            t = index / 29
            x = -95 + t * 190
            y = math.sin(t * math.pi * 2.1) * 28
            angle = math.degrees(math.atan2(math.cos(t * math.pi * 2.1) * 28 * 2.1 * math.pi / 190, 1))
            road_z = self._terrain_height(x, y) + 0.15
            self.box("asphalt", (x, y, road_z), (8, 8.5, 0.22), angle)
            self.box("markings", (x, y, road_z + 0.13), (0.2, 2.3, 0.035), angle)
        tree_points = []
        for _ in range(90):
            x, y = self.rng.uniform(-110, 110), self.rng.uniform(-110, 110)
            if abs(y) > 40 and self.rng.random() > 0.25:
                tree_points.append((x, y))
        self._trees([p[0] for p in tree_points], [p[1] for p in tree_points],
                    [self._terrain_height(p[0], p[1]) for p in tree_points])
        # A compact modern visitor pavilion anchors the natural scene.
        if self.spec["scene_type"] in {"architecture", "building"}:
            self._building(0, 0, 16, 12, 3, "glass")

    def finalize_meshes(self):
        for material_name, batch in self.mesh_data.items():
            mesh = bpy.data.meshes.new(f"Environment_{material_name}")
            mesh.from_pydata(batch["verts"], [], batch["faces"])
            mesh.update()
            uv_layer = mesh.uv_layers.new(name="UVMap")
            for polygon in mesh.polygons:
                for loop_index in polygon.loop_indices:
                    uv_layer.data[loop_index].uv = batch["uvs"][loop_index]
            if material_name == "terrain_surface":
                mesh.materials.append(self.materials["terrain"])
                for poly in mesh.polygons:
                    poly.use_smooth = True
            else:
                mesh.materials.append(self.materials[material_name])
            obj = bpy.data.objects.new(f"Environment | {material_name}", mesh)
            bpy.context.scene.collection.objects.link(obj)
        return len(self.mesh_data)


def _configure_lighting(spec):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 16
    scene.cycles.use_denoising = True
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 720
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.film_transparent = False
    scene.render.image_settings.color_depth = "8"
    scene.view_settings.view_transform = "AgX"
    scene.render.filepath = ""
    world = bpy.data.worlds.new("Environment Atmosphere")
    world.use_nodes = True
    nodes = world.node_tree.nodes
    bg = nodes.get("Background")
    if spec["time_of_day"] == "day":
        bg.inputs["Color"].default_value = (0.28, 0.36, 0.48, 1)
        bg.inputs["Strength"].default_value = 0.45
        sun_energy, sun_color = 2.1, (1.0, 0.88, 0.7)
    elif spec["time_of_day"] == "golden_hour":
        bg.inputs["Color"].default_value = (0.12, 0.17, 0.28, 1)
        bg.inputs["Strength"].default_value = 0.25
        sun_energy, sun_color = 1.1, (1.0, 0.53, 0.27)
    elif spec["time_of_day"] == "blue_hour":
        bg.inputs["Color"].default_value = (0.018, 0.035, 0.11, 1)
        bg.inputs["Strength"].default_value = 0.18
        sun_energy, sun_color = 0.22, (0.27, 0.46, 1.0)
    else:
        bg.inputs["Color"].default_value = (0.006, 0.012, 0.04, 1)
        bg.inputs["Strength"].default_value = 0.08
        sun_energy, sun_color = 0.035, (0.25, 0.36, 0.72)
    if spec["fog"]:
        volume = nodes.new("ShaderNodeVolumePrincipled")
        volume.inputs["Density"].default_value = 0.0007 if spec["time_of_day"] in {"day", "golden_hour"} else 0.0012
        volume.inputs["Color"].default_value = (0.49, 0.57, 0.68, 1)
        output = next(n for n in nodes if n.type == "OUTPUT_WORLD")
        world.node_tree.links.new(volume.outputs["Volume"], output.inputs["Volume"])
    scene.world = world
    sun_data = bpy.data.lights.new("Blue Hour Sun", "SUN")
    sun_data.energy = sun_energy
    sun_data.color = sun_color
    sun_data.angle = math.radians(12)
    sun = bpy.data.objects.new("Sun", sun_data)
    scene.collection.objects.link(sun)
    sun.rotation_euler = (math.radians(28), math.radians(-18), math.radians(-32))
    fill_data = bpy.data.lights.new("Sky Fill", "AREA")
    fill_data.energy = 24000
    fill_data.shape = "DISK"
    fill_data.size = 95
    fill = bpy.data.objects.new("Sky Fill", fill_data)
    scene.collection.objects.link(fill)
    fill.location = (-35, -40, 100)
    fill.rotation_euler = (math.radians(25), 0, math.radians(-25))


def _camera(span, resolution):
    scene = bpy.context.scene
    camera_data = bpy.data.cameras.new("Environment Camera")
    camera_data.lens = 26
    camera = bpy.data.objects.new("Environment Camera", camera_data)
    scene.collection.objects.link(camera)
    camera.location = (span * 0.66, -span * 0.92, span * 0.75)
    direction = Vector((0, 0, span * 0.13)) - camera.location
    camera.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    camera_data.dof.use_dof = False
    scene.camera = camera
    scene.render.resolution_x = resolution
    scene.render.resolution_y = round(resolution * 9 / 16)
    scene.render.resolution_percentage = 100


def _slug(prompt):
    import re
    result = re.sub(r"[^a-z0-9]+", "-", prompt.lower()).strip("-")
    return (result[:48].strip("-") or "environment")


def _export_gltf(path):
    bpy.ops.export_scene.gltf(
        filepath=path, export_format="GLTF_SEPARATE", export_materials="EXPORT",
        export_image_format="AUTO", export_lights=True, export_cameras=True,
        export_yup=True, use_selection=False,
    )
    if not os.path.isfile(path) or os.path.getsize(path) == 0:
        raise RuntimeError(f"glTF export failed: {path}")


def main():
    args = parse_args()
    if args.max_objects > 20000 or args.max_polygons > 1000000:
        raise ValueError("Configured limits exceed safety ceilings (20,000 objects / 1,000,000 triangles)")
    if not 320 <= args.resolution <= 1920:
        raise ValueError("Preview resolution must be between 320 and 1,920 pixels")
    spec = (environment_prompt.load_spec(args.spec_json) if args.spec_json
            else environment_prompt.interpret_prompt(args.prompt, args.interpreter))
    if args.spec_json and spec["description"] != args.prompt.strip():
        raise ValueError("The scene spec description must match --prompt")
    os.makedirs(args.out, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _configure_lighting(spec)
    builder = SceneBuilder(spec, args.seed, args.max_objects, args.max_polygons)
    builder.box("soil", (0, 0, -1.2), (600, 600, 0.5))
    if spec["scene_type"] == "landscape":
        builder.landscape()
        span = 240
    elif spec["scene_type"] == "architecture":
        builder.architecture()
        span = 108
    elif spec["scene_type"] == "building":
        builder.architecture()
        span = 108
    else:
        span = builder.city(compact=spec["style"] in {"stylized", "anime"})
    mesh_objects = builder.finalize_meshes()
    _camera(span, args.resolution)
    bpy.context.view_layer.update()

    slug = _slug(args.prompt)
    glb_path = os.path.abspath(os.path.join(args.out, f"{slug}.glb"))
    gltf_path = os.path.abspath(os.path.join(args.out, f"{slug}.gltf"))
    blend_path = os.path.abspath(os.path.join(args.out, f"{slug}.blend"))
    bpy.ops.export_scene.gltf(filepath=glb_path, export_format="GLB",
                               export_materials="EXPORT", export_image_format="AUTO",
                               export_lights=True, export_cameras=True, export_yup=True,
                               use_selection=False)
    if not os.path.isfile(glb_path) or os.path.getsize(glb_path) == 0:
        raise RuntimeError(f"GLB export failed: {glb_path}")
    _export_gltf(gltf_path)
    bpy.ops.wm.save_as_mainfile(filepath=blend_path, compress=True)
    preview = os.path.abspath(os.path.join(args.out, f"{slug}-preview.png"))
    bpy.context.scene.render.filepath = preview
    bpy.ops.render.render(write_still=True)
    if not os.path.isfile(preview) or os.path.getsize(preview) < 1000:
        raise RuntimeError(f"Preview render failed: {preview}")

    report = {
        "generator": "procedural_environment",
        "generator_version": "1.0.0",
        "blender": bpy.app.version_string,
        "name": args.prompt[:100],
        "slug": slug,
        "spec": spec,
        "seed": args.seed,
        "limits": {"max_objects": args.max_objects, "max_polygons": args.max_polygons},
        "objects_used": builder.objects_used,
        "triangles_estimated": builder.triangles_used,
        "mesh_objects": mesh_objects,
        "skipped_for_limits": builder.skipped,
        "materials": sorted(PALETTE),
        "files": [os.path.basename(glb_path), os.path.basename(gltf_path),
                  os.path.basename(blend_path), os.path.basename(preview)],
        "export_notes": {
            "pbr_textures": "Packed base-color image textures are embedded in GLB and next to glTF.",
            "atmospheric_fog": "Blender world-volume fog is rendered and retained in the editable BLEND; "
                               "standard glTF has no portable volumetric-fog representation.",
        },
    }
    with open(os.path.join(args.out, "environment.json"), "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
