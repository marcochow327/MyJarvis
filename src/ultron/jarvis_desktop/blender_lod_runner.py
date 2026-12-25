"""Headless Blender 5.3 runner for 3DE-03 LOD/collider baking and 3DE-04 reference sheet setup."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import bmesh  # type: ignore
import bpy  # type: ignore


def _clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _load_source(src_path: str) -> None:
    _clear_scene()
    if src_path.lower().endswith(".blend"):
        bpy.ops.wm.open_mainfile(filepath=src_path)
    else:
        bpy.ops.import_scene.gltf(filepath=src_path)


def _mesh_health_summary() -> dict:
    total_verts = 0
    total_tris = 0
    non_manifold_edges = 0
    missing_uv = []
    for obj in bpy.context.scene.objects:
        if obj.type != "MESH" or obj.data is None:
            continue
        mesh = obj.data
        total_verts += len(mesh.vertices)
        total_tris += sum(max(0, len(p.vertices) - 2) for p in mesh.polygons)
        if not mesh.uv_layers:
            missing_uv.append(obj.name)
        bm = bmesh.new()
        bm.from_mesh(mesh)
        non_manifold_edges += sum(1 for e in bm.edges if not e.is_manifold)
        bm.free()
    return {
        "vertices": total_verts,
        "triangles": total_tris,
        "non_manifold_edges": non_manifold_edges,
        "missing_uv_meshes": missing_uv,
    }


def _run_lod_bake(spec: dict) -> dict:
    src_path = str(spec["source_path"])
    out_dir = Path(spec["output_dir"])
    stem = str(spec["stem"])
    collider_type = str(spec.get("collider_type", "box"))

    _load_source(src_path)
    health = _mesh_health_summary()

    lods: list[dict] = []
    for idx, ratio in enumerate((1.0, 0.5, 0.25)):
        _load_source(src_path)
        if ratio < 1.0:
            for obj in bpy.context.scene.objects:
                if obj.type == "MESH":
                    mod = obj.modifiers.new(name=f"Decimate_LOD{idx}", type="DECIMATE")
                    mod.ratio = ratio
                    bpy.context.view_layer.objects.active = obj
                    bpy.ops.object.modifier_apply(modifier=mod.name)
        lod_path = out_dir / f"{stem}_LOD{idx}.glb"
        bpy.ops.export_scene.gltf(filepath=str(lod_path), export_format="GLB", export_yup=True)
        lods.append({"lod": f"LOD{idx}", "ratio": ratio, "path": str(lod_path)})

    # Build simplified collision proxy
    _load_source(src_path)
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    min_co = [float("inf"), float("inf"), float("inf")]
    max_co = [float("-inf"), float("-inf"), float("-inf")]
    for obj in meshes:
        for corner in obj.bound_box:
            wc = obj.matrix_world @ bpy.mathutils.Vector(corner) if hasattr(bpy, "mathutils") else obj.matrix_world @ obj.location.__class__(corner)
            for i in range(3):
                min_co[i] = min(min_co[i], float(wc[i]))
                max_co[i] = max(max_co[i], float(wc[i]))

    _clear_scene()
    if min_co[0] == float("inf"):
        min_co, max_co = [-0.5, -0.5, 0.0], [0.5, 0.5, 1.0]
    center = tuple((min_co[i] + max_co[i]) * 0.5 for i in range(3))
    size = tuple(max(0.1, max_co[i] - min_co[i]) for i in range(3))
    if collider_type == "capsule":
        bpy.ops.mesh.primitive_cylinder_add(radius=max(size[0], size[1]) * 0.5, depth=size[2], location=center)
    else:
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=center)
        bpy.context.active_object.scale = size
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    bpy.context.active_object.name = f"{stem}_collider"

    collider_path = out_dir / f"{stem}_collider.glb"
    bpy.ops.export_scene.gltf(filepath=str(collider_path), export_format="GLB", export_yup=True)

    return {
        "ok": True,
        "lods": lods,
        "collider_path": str(collider_path),
        "mesh_health": health,
    }


def _run_sheet_setup(spec: dict) -> dict:
    _clear_scene()
    height_m = float(spec.get("height_m", 1.75))
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, height_m * 0.5))
    cage = bpy.context.active_object
    cage.name = "ScaleCage"
    cage.scale = (0.8, 0.4, height_m)
    cage.display_type = "WIRE"

    for view_name, key, rot in (
        ("Ref_Front", "front_image", (1.5708, 0.0, 0.0)),
        ("Ref_Side", "side_image", (1.5708, 0.0, 1.5708)),
        ("Ref_Back", "back_image", (1.5708, 0.0, 3.1416)),
    ):
        img_path = spec.get(key)
        if img_path and Path(str(img_path)).is_file():
            empty = bpy.data.objects.new(view_name, None)
            empty.empty_display_type = "IMAGE"
            empty.empty_display_size = height_m
            empty.data = bpy.data.images.load(str(img_path))
            empty.rotation_euler = rot
            empty.location = (0.0, 0.0, height_m * 0.5)
            bpy.context.collection.objects.link(empty)

    blend_path = str(spec["blend_path"])
    bpy.ops.wm.save_as_mainfile(filepath=blend_path)
    return {"ok": True, "blend_path": blend_path}


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--spec", required=True)
    args = parser.parse_args(argv)

    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    mode = str(spec.get("mode", "lod_bake"))
    res = _run_sheet_setup(spec) if mode == "sheet_setup" else _run_lod_bake(spec)
    print("LOD_RESULT_JSON:" + json.dumps(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
