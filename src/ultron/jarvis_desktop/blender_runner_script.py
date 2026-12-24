"""Static, reviewed Blender background runner script for MyJarvis (OFF-04).

Invoked by ``blender_skill.py`` via:
    blender --background --factory-startup --python blender_runner_script.py -- <spec.json>
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector


def _clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _apply_material(obj: bpy.types.Object, mat_spec: dict) -> None:
    mat = bpy.data.materials.new(name=f"{obj.name}_Mat")
    mat.use_nodes = True
    nt = mat.node_tree
    if nt is not None:
        bsdf = nt.nodes.get("Principled BSDF")
        if bsdf is None:
            for node in nt.nodes:
                if node.type == "BSDF_PRINCIPLED":
                    bsdf = node
                    break
        if bsdf is not None:
            color = mat_spec.get("base_color", [0.2, 0.7, 0.9])
            if "Base Color" in bsdf.inputs:
                bsdf.inputs["Base Color"].default_value = (
                    float(color[0]),
                    float(color[1]),
                    float(color[2]),
                    1.0,
                )
            if "Roughness" in bsdf.inputs:
                bsdf.inputs["Roughness"].default_value = float(mat_spec.get("roughness", 0.4))
            if "Metallic" in bsdf.inputs:
                bsdf.inputs["Metallic"].default_value = float(mat_spec.get("metallic", 0.1))
    if obj.data is not None and hasattr(obj.data, "materials"):
        obj.data.materials.append(mat)


def _add_primitive(obj_spec: dict) -> bpy.types.Object:
    kind = obj_spec.get("kind", "cube")
    loc = tuple(float(x) for x in obj_spec.get("location", [0.0, 0.0, 0.0]))
    rot = tuple(math.radians(float(x)) for x in obj_spec.get("rotation_deg", [0.0, 0.0, 0.0]))
    scale = tuple(float(x) for x in obj_spec.get("scale", [1.0, 1.0, 1.0]))

    if kind == "cube":
        bpy.ops.mesh.primitive_cube_add(location=loc, rotation=rot)
    elif kind == "sphere":
        bpy.ops.mesh.primitive_uv_sphere_add(location=loc, rotation=rot)
    elif kind == "cylinder":
        bpy.ops.mesh.primitive_cylinder_add(location=loc, rotation=rot)
    elif kind == "cone":
        bpy.ops.mesh.primitive_cone_add(location=loc, rotation=rot)
    elif kind == "torus":
        bpy.ops.mesh.primitive_torus_add(location=loc, rotation=rot)
    elif kind == "plane":
        bpy.ops.mesh.primitive_plane_add(location=loc, rotation=rot)
    else:
        raise ValueError(f"Unsupported primitive kind: {kind}")

    obj = bpy.context.active_object
    obj.name = str(obj_spec.get("name", kind))
    obj.scale = scale
    _apply_material(obj, obj_spec.get("material", {}))
    return obj


def _build_template(template: str) -> None:
    if template == "product_turntable":
        _add_primitive(
            {
                "kind": "cylinder",
                "name": "TurntableBase",
                "location": [0.0, 0.0, -0.15],
                "scale": [2.2, 2.2, 0.15],
                "material": {"base_color": [0.12, 0.14, 0.18], "roughness": 0.35, "metallic": 0.6},
            }
        )
        _add_primitive(
            {
                "kind": "cube",
                "name": "HeroProduct",
                "location": [0.0, 0.0, 0.8],
                "rotation_deg": [0.0, 0.0, 28.0],
                "scale": [0.8, 0.8, 0.8],
                "material": {"base_color": [0.15, 0.72, 0.92], "roughness": 0.25, "metallic": 0.2},
            }
        )
    elif template == "simple_room":
        _add_primitive(
            {
                "kind": "plane",
                "name": "RoomFloor",
                "location": [0.0, 0.0, 0.0],
                "scale": [4.0, 4.0, 1.0],
                "material": {"base_color": [0.22, 0.24, 0.28], "roughness": 0.7, "metallic": 0.0},
            }
        )
        _add_primitive(
            {
                "kind": "cube",
                "name": "BackWall",
                "location": [0.0, 3.8, 2.0],
                "scale": [4.0, 0.1, 2.0],
                "material": {"base_color": [0.75, 0.77, 0.8], "roughness": 0.85, "metallic": 0.0},
            }
        )
        _add_primitive(
            {
                "kind": "cube",
                "name": "RoomTable",
                "location": [0.0, 0.0, 0.5],
                "scale": [1.1, 0.7, 0.5],
                "material": {"base_color": [0.45, 0.3, 0.18], "roughness": 0.5, "metallic": 0.0},
            }
        )
    elif template == "abstract_sculpture":
        _add_primitive(
            {
                "kind": "torus",
                "name": "SculptureRing",
                "location": [0.0, 0.0, 1.0],
                "rotation_deg": [45.0, 20.0, 0.0],
                "scale": [1.1, 1.1, 1.1],
                "material": {"base_color": [0.85, 0.35, 0.2], "roughness": 0.2, "metallic": 0.8},
            }
        )
        _add_primitive(
            {
                "kind": "sphere",
                "name": "SculptureCore",
                "location": [0.0, 0.0, 1.0],
                "scale": [0.55, 0.55, 0.55],
                "material": {"base_color": [0.1, 0.8, 0.75], "roughness": 0.15, "metallic": 0.4},
            }
        )


def _setup_lighting_and_camera(cam_spec: dict) -> None:
    light_data = bpy.data.lights.new(name="KeyLight", type="SUN")
    light_data.energy = 3.0
    light_obj = bpy.data.objects.new(name="KeyLight", object_data=light_data)
    light_obj.location = (4.0, -4.0, 6.0)
    light_obj.rotation_euler = (math.radians(45.0), 0.0, math.radians(35.0))
    bpy.context.collection.objects.link(light_obj)

    cam_data = bpy.data.cameras.new(name="MainCamera")
    cam_data.lens = float(cam_spec.get("lens_mm", 50.0))
    cam_obj = bpy.data.objects.new(name="MainCamera", object_data=cam_data)
    loc = Vector(tuple(float(x) for x in cam_spec.get("location", [4.5, -4.5, 3.2])))
    target = Vector(tuple(float(x) for x in cam_spec.get("target", [0.0, 0.0, 0.6])))
    cam_obj.location = loc
    direction = target - loc
    cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(cam_obj)
    bpy.context.scene.camera = cam_obj


def _select_engine_candidates(requested: str, available: list[str]) -> list[str]:
    req = (requested or "auto").lower()
    if req == "eevee":
        order = ["BLENDER_EEVEE_NEXT", "BLENDER_EEVEE", "BLENDER_WORKBENCH", "CYCLES"]
    elif req == "cycles":
        order = ["CYCLES", "BLENDER_EEVEE_NEXT", "BLENDER_EEVEE", "BLENDER_WORKBENCH"]
    elif req == "workbench":
        order = ["BLENDER_WORKBENCH", "BLENDER_EEVEE_NEXT", "BLENDER_EEVEE", "CYCLES"]
    else:
        order = ["BLENDER_EEVEE_NEXT", "BLENDER_EEVEE", "BLENDER_WORKBENCH", "CYCLES"]
    return [e for e in order if e in available] or available


def main() -> int:
    if "--" not in sys.argv:
        raise RuntimeError("Expected '-- <spec.json>' arguments")
    idx = sys.argv.index("--")
    spec_path = Path(sys.argv[idx + 1])
    spec = json.loads(spec_path.read_text(encoding="utf-8"))

    _clear_scene()
    template = spec.get("template", "product_turntable")
    if template != "custom":
        _build_template(template)
    for obj_spec in spec.get("objects", []):
        _add_primitive(obj_spec)

    _setup_lighting_and_camera(spec.get("camera", {}))

    scene = bpy.context.scene
    render_cfg = spec.get("render", {})
    scene.render.resolution_x = int(render_cfg.get("width", 512))
    scene.render.resolution_y = int(render_cfg.get("height", 512))
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"

    blend_path = str(spec["blend_path"])
    render_path = str(spec["render_path"])
    scene.render.filepath = render_path

    bpy.ops.wm.save_as_mainfile(filepath=blend_path)

    available = [
        e.identifier
        for e in scene.render.bl_rna.properties["engine"].enum_items
    ]
    candidates = _select_engine_candidates(render_cfg.get("engine", "auto"), available)
    last_err = None
    used_engine = ""
    for eng in candidates:
        try:
            scene.render.engine = eng
            if eng == "CYCLES" and hasattr(scene, "cycles"):
                scene.cycles.samples = int(render_cfg.get("samples", 16))
                scene.cycles.device = "CPU"
            elif eng in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT") and hasattr(scene, "eevee"):
                scene.eevee.taa_render_samples = int(render_cfg.get("samples", 16))
            bpy.ops.render.render(write_still=True)
            used_engine = eng
            break
        except Exception as exc:
            last_err = exc
            continue

    if not used_engine:
        raise RuntimeError(f"All Blender render engines failed: {last_err}")

    print(
        "BLENDER_RESULT_JSON:"
        + json.dumps(
            {
                "ok": True,
                "engine": used_engine,
                "blend_path": blend_path,
                "render_path": render_path,
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
