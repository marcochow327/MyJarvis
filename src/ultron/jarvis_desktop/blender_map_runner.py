"""Headless Blender 5.3 runner for MAP-02 game map generation & MAP-03 scale checks."""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
from pathlib import Path

import bpy  # type: ignore

_BIOME_COLORS = {
    "urban": ((0.22, 0.24, 0.28), (0.45, 0.48, 0.52), (0.12, 0.14, 0.18)),
    "forest": ((0.18, 0.34, 0.16), (0.35, 0.26, 0.16), (0.12, 0.42, 0.18)),
    "desert": ((0.76, 0.62, 0.38), (0.64, 0.48, 0.28), (0.82, 0.70, 0.44)),
    "ruins": ((0.38, 0.36, 0.32), (0.52, 0.48, 0.42), (0.25, 0.32, 0.22)),
    "cyber": ((0.08, 0.10, 0.16), (0.12, 0.72, 0.88), (0.85, 0.22, 0.58)),
    "interior": ((0.28, 0.26, 0.24), (0.55, 0.50, 0.45), (0.35, 0.22, 0.14)),
    "coastal": ((0.68, 0.64, 0.48), (0.14, 0.48, 0.68), (0.32, 0.36, 0.38)),
    "mountain": ((0.34, 0.36, 0.40), (0.72, 0.76, 0.80), (0.22, 0.28, 0.24)),
}


def _clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _make_material(name: str, rgb: tuple[float, float, float], roughness: float = 0.6, metallic: float = 0.1):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        if "Base Color" in bsdf.inputs:
            bsdf.inputs["Base Color"].default_value = (rgb[0], rgb[1], rgb[2], 1.0)
        if "Roughness" in bsdf.inputs:
            bsdf.inputs["Roughness"].default_value = roughness
        if "Metallic" in bsdf.inputs:
            bsdf.inputs["Metallic"].default_value = metallic
    return mat


def _pick_render_engine(scene: bpy.types.Scene) -> None:
    available = [e.identifier for e in scene.render.bl_rna.properties["engine"].enum_items]
    for eng in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE", "BLENDER_WORKBENCH", "CYCLES"):
        if eng in available:
            scene.render.engine = eng
            break


def _run_generate_map(spec: dict) -> dict:
    _clear_scene()
    rng = random.Random(int(spec.get("terrain_seed", 42)))
    biome = str(spec.get("biome", "cyber"))
    chunk_m = float(spec.get("chunk_size_m", 32.0))
    cols, rows = spec.get("grid_chunks", [2, 2])
    max_x = cols * chunk_m
    max_z = rows * chunk_m
    elev_max = float(spec.get("elevation_max_m", 4.0))

    ground_rgb, block_rgb, accent_rgb = _BIOME_COLORS.get(biome, _BIOME_COLORS["cyber"])
    mat_ground = _make_material("TerrainMat", ground_rgb, 0.8, 0.05)
    mat_block = _make_material("StructureMat", block_rgb, 0.5, 0.25)
    mat_accent = _make_material("PropMat", accent_rgb, 0.4, 0.4)

    # Terrain grid in Blender XY (exported Y-up to glTF)
    bpy.ops.mesh.primitive_grid_add(
        x_subdivisions=max(8, cols * 6),
        y_subdivisions=max(8, rows * 6),
        size=1.0,
        location=(max_x * 0.5, max_z * 0.5, 0.0),
    )
    terrain = bpy.context.active_object
    terrain.name = "MapTerrain"
    terrain.scale = (max_x, max_z, 1.0)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    for v in terrain.data.vertices:
        # Keep center corridor flatter for playable walkability
        dist_center = abs(v.co.y - max_z * 0.5) / max(1.0, max_z * 0.5)
        v.co.z = math.sin(v.co.x * 0.15 + rng.random() * 0.2) * math.cos(v.co.y * 0.15) * elev_max * 0.4 * dist_center
    terrain.data.materials.append(mat_ground)

    # Zone blockout structures
    zone_count = int(spec.get("zone_count", 4))
    for i in range(zone_count):
        zx = max_x * (0.2 + 0.6 * ((i + 0.5) / max(1, zone_count)))
        zy = max_z * (0.25 if i % 2 == 0 else 0.75)
        zw = rng.uniform(4.0, 8.0)
        zd = rng.uniform(4.0, 8.0)
        zh = rng.uniform(3.0, 7.0)
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(zx, zy, zh * 0.5))
        b = bpy.context.active_object
        b.name = f"ZoneBlock_{i+1}"
        b.scale = (zw, zd, zh)
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        b.data.materials.append(mat_block)

    # Props
    prop_count = int(spec.get("prop_count", 12))
    for i in range(prop_count):
        px = rng.uniform(4.0, max_x - 4.0)
        py = rng.uniform(4.0, max_z - 4.0)
        bpy.ops.mesh.primitive_cylinder_add(radius=0.45, depth=1.2, location=(px, py, 0.6))
        p = bpy.context.active_object
        p.name = f"BiomeProp_{i+1}"
        p.data.materials.append(mat_accent)

    blend_path = str(spec["blend_path"])
    glb_path = str(spec["glb_path"])
    collider_path = str(spec["collider_path"])

    bpy.ops.wm.save_as_mainfile(filepath=blend_path)
    bpy.ops.export_scene.gltf(filepath=glb_path, export_format="GLB", export_yup=True)

    # Simplified collider export
    for obj in list(bpy.context.scene.objects):
        if obj.name.startswith("BiomeProp_"):
            bpy.data.objects.remove(obj, do_unlink=True)
    bpy.ops.export_scene.gltf(filepath=collider_path, export_format="GLB", export_yup=True)

    if spec.get("render_previews"):
        scene = bpy.context.scene
        _pick_render_engine(scene)
        bpy.ops.object.light_add(type="SUN", location=(max_x * 0.5, max_z * 0.5, 40.0))
        bpy.context.active_object.data.energy = 3.0
        scene.render.resolution_x = 512
        scene.render.resolution_y = 512

        # Top-down orthographic minimap
        bpy.ops.object.camera_add(location=(max_x * 0.5, max_z * 0.5, 60.0), rotation=(0.0, 0.0, 0.0))
        cam = bpy.context.active_object
        cam.data.type = "ORTHO"
        cam.data.ortho_scale = max(max_x, max_z) * 1.05
        scene.camera = cam
        scene.render.filepath = str(spec["minimap_path"])
        bpy.ops.render.render(write_still=True)

        # Eye-level preview
        cam.data.type = "PERSP"
        cam.location = (4.0, max_z * 0.5 - 6.0, 2.2)
        cam.rotation_euler = (math.radians(82), 0.0, math.radians(-55))
        scene.render.filepath = str(spec["eyelevel_path"])
        bpy.ops.render.render(write_still=True)

    return {"ok": True, "blend_path": blend_path, "glb_path": glb_path, "collider_path": collider_path}


def _run_scale_check(spec: dict) -> dict:
    _clear_scene()
    bpy.ops.import_scene.gltf(filepath=str(spec["map_glb"]))
    bpy.ops.import_scene.gltf(filepath=str(spec["character_glb"]))
    scene = bpy.context.scene
    _pick_render_engine(scene)
    bpy.ops.object.light_add(type="SUN", location=(10.0, -10.0, 20.0))
    bpy.context.active_object.data.energy = 3.0
    bpy.ops.object.camera_add(location=(4.0, -5.0, 2.2), rotation=(math.radians(80), 0.0, math.radians(35)))
    scene.camera = bpy.context.active_object
    scene.render.resolution_x = 512
    scene.render.resolution_y = 512
    scene.render.filepath = str(spec["preview_path"])
    bpy.ops.render.render(write_still=True)
    return {"ok": True, "preview_path": str(spec["preview_path"])}


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--spec", required=True)
    args = parser.parse_args(argv)

    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    mode = str(spec.get("mode", "generate_map"))
    res = _run_scale_check(spec) if mode == "scale_check" else _run_generate_map(spec)
    print("MAP_RESULT_JSON:" + json.dumps(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
