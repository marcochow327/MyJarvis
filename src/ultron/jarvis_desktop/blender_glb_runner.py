"""Headless Blender script for 3DE-01 GLB export and turntable preview."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import bpy  # type: ignore


def _clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _make_material(name: str, color: tuple[float, float, float], roughness: float, metallic: float):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (color[0], color[1], color[2], 1.0)
        bsdf.inputs["Roughness"].default_value = roughness
        bsdf.inputs["Metallic"].default_value = metallic
    return mat


def _build_starter_scene(template: str) -> None:
    _clear_scene()
    if template == "simple_room":
        bpy.ops.mesh.primitive_plane_add(size=6.0, location=(0.0, 0.0, 0.0))
        floor = bpy.context.active_object
        floor.data.materials.append(_make_material("Floor", (0.35, 0.38, 0.42), 0.7, 0.0))
        bpy.ops.mesh.primitive_cube_add(size=1.2, location=(0.0, 0.0, 0.6))
        box = bpy.context.active_object
        box.data.materials.append(_make_material("Crate", (0.72, 0.52, 0.28), 0.5, 0.1))
    elif template == "abstract_sculpture":
        bpy.ops.mesh.primitive_torus_add(location=(0.0, 0.0, 1.0), major_radius=0.8, minor_radius=0.25)
        torus = bpy.context.active_object
        torus.data.materials.append(_make_material("HoloRing", (0.15, 0.85, 0.95), 0.2, 0.85))
    else:
        bpy.ops.mesh.primitive_cylinder_add(radius=1.4, depth=0.18, location=(0.0, 0.0, 0.09))
        base = bpy.context.active_object
        base.data.materials.append(_make_material("Pedestal", (0.18, 0.22, 0.28), 0.4, 0.5))
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.65, location=(0.0, 0.0, 0.85))
        orb = bpy.context.active_object
        orb.data.materials.append(_make_material("CoreOrb", (0.2, 0.75, 0.95), 0.25, 0.6))

    for obj in bpy.context.scene.objects:
        if obj.type == "MESH":
            bpy.context.view_layer.objects.active = obj
            obj.select_set(True)
            bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
            obj.select_set(False)


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--spec", required=True)
    args = parser.parse_args(argv)

    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    blend_path = spec.get("blend_path")
    if blend_path:
        bpy.ops.wm.open_mainfile(filepath=str(blend_path))
    else:
        _build_starter_scene(str(spec.get("template") or "product_turntable"))

    glb_path = str(spec["glb_path"])
    export_kwargs = {
        "filepath": glb_path,
        "export_format": "GLB",
        "export_yup": True,
    }
    if spec.get("draco"):
        export_kwargs["export_draco_mesh_compression_enable"] = True
    bpy.ops.export_scene.gltf(**export_kwargs)

    preview_path = spec.get("preview_path")
    if preview_path:
        scene = bpy.context.scene
        if not scene.camera:
            bpy.ops.object.camera_add(location=(3.8, -3.8, 2.6))
            cam = bpy.context.active_object
            scene.camera = cam
        if not any(o.type == "LIGHT" for o in scene.objects):
            bpy.ops.object.light_add(type="SUN", location=(4.0, -2.0, 6.0))
            bpy.context.active_object.data.energy = 3.0
        available_engines = [
            e.identifier for e in scene.render.bl_rna.properties["engine"].enum_items
        ]
        for eng in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE", "BLENDER_WORKBENCH", "CYCLES"):
            if eng in available_engines:
                scene.render.engine = eng
                break
        scene.render.resolution_x = 512
        scene.render.resolution_y = 512
        scene.render.filepath = str(preview_path)
        bpy.ops.render.render(write_still=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
