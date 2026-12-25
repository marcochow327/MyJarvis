"""Headless Blender 5.3 runner for 3DE-02 modular rigged character .glb creation."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bpy  # type: ignore

_ARCHETYPE_PALETTES = {
    "humanoid_hero": ((0.18, 0.45, 0.85), (0.85, 0.68, 0.54), (0.15, 0.18, 0.24)),
    "stylized_guardian": ((0.72, 0.55, 0.22), (0.78, 0.62, 0.48), (0.22, 0.24, 0.28)),
    "cyber_scout": ((0.10, 0.72, 0.82), (0.74, 0.60, 0.50), (0.10, 0.12, 0.16)),
    "npc_villager": ((0.45, 0.58, 0.34), (0.82, 0.65, 0.52), (0.32, 0.24, 0.18)),
}


def _clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _make_material(name: str, rgb: tuple[float, float, float], roughness: float = 0.45, metallic: float = 0.1):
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


def _bone_name(base: str, rig_standard: str) -> str:
    return f"mixamorig:{base}" if rig_standard == "mixamo_humanoid" else base


def _add_box_part(
    name: str,
    loc: tuple[float, float, float],
    scale: tuple[float, float, float],
    bone_group: str,
    mat,
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if obj.data.materials:
        obj.data.materials[0] = mat
    else:
        obj.data.materials.append(mat)
    vg = obj.vertex_groups.new(name=bone_group)
    vg.add([v.index for v in obj.data.vertices], 1.0, "REPLACE")
    return obj


def _build_armature(rig_standard: str, pose: str, height_scale: float) -> bpy.types.Object:
    arm_data = bpy.data.armatures.new("CharacterRig")
    arm_obj = bpy.data.objects.new("CharacterRig", arm_data)
    bpy.context.collection.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")

    eb = arm_data.edit_bones
    s = height_scale
    arm_drop = 0.0 if pose == "t_pose" else -0.18 * s

    def add_bone(bname: str, head, tail, parent_name: str | None = None, connect: bool = False):
        b = eb.new(_bone_name(bname, rig_standard))
        b.head = (head[0] * s, head[1] * s, head[2] * s)
        b.tail = (tail[0] * s, tail[1] * s, tail[2] * s)
        if parent_name:
            b.parent = eb[_bone_name(parent_name, rig_standard)]
            b.use_connect = connect
        return b

    add_bone("Hips", (0, 0, 0.92), (0, 0, 1.02))
    add_bone("Spine", (0, 0, 1.02), (0, 0, 1.24), "Hips", True)
    add_bone("Chest", (0, 0, 1.24), (0, 0, 1.44), "Spine", True)
    add_bone("Neck", (0, 0, 1.44), (0, 0, 1.54), "Chest", True)
    add_bone("Head", (0, 0, 1.54), (0, 0, 1.76), "Neck", True)

    add_bone("LeftUpperArm", (0.18, 0, 1.40), (0.44, 0, 1.40 + arm_drop * 0.5), "Chest", False)
    add_bone("LeftLowerArm", (0.44, 0, 1.40 + arm_drop * 0.5), (0.68, 0, 1.40 + arm_drop), "LeftUpperArm", True)
    add_bone("LeftHand", (0.68, 0, 1.40 + arm_drop), (0.78, 0, 1.40 + arm_drop), "LeftLowerArm", True)

    add_bone("RightUpperArm", (-0.18, 0, 1.40), (-0.44, 0, 1.40 + arm_drop * 0.5), "Chest", False)
    add_bone("RightLowerArm", (-0.44, 0, 1.40 + arm_drop * 0.5), (-0.68, 0, 1.40 + arm_drop), "RightUpperArm", True)
    add_bone("RightHand", (-0.68, 0, 1.40 + arm_drop), (-0.78, 0, 1.40 + arm_drop), "RightLowerArm", True)

    add_bone("LeftUpperLeg", (0.11, 0, 0.90), (0.11, 0, 0.48), "Hips", False)
    add_bone("LeftLowerLeg", (0.11, 0, 0.48), (0.11, 0, 0.08), "LeftUpperLeg", True)
    add_bone("LeftFoot", (0.11, 0, 0.08), (0.11, -0.14, 0.0), "LeftLowerLeg", True)

    add_bone("RightUpperLeg", (-0.11, 0, 0.90), (-0.11, 0, 0.48), "Hips", False)
    add_bone("RightLowerLeg", (-0.11, 0, 0.48), (-0.11, 0, 0.08), "RightUpperLeg", True)
    add_bone("RightFoot", (-0.11, 0, 0.08), (-0.11, -0.14, 0.0), "RightLowerLeg", True)

    bpy.ops.object.mode_set(mode="OBJECT")
    return arm_obj


def _build_character_mesh(archetype: str, rig_standard: str, pose: str, s: float) -> bpy.types.Object:
    primary, skin, accent = _ARCHETYPE_PALETTES.get(archetype, _ARCHETYPE_PALETTES["humanoid_hero"])
    mat_primary = _make_material("PrimaryMat", primary, 0.45, 0.15)
    mat_skin = _make_material("SkinMat", skin, 0.55, 0.0)
    mat_accent = _make_material("AccentMat", accent, 0.35, 0.35)

    arm_z = 1.40 * s if pose == "t_pose" else 1.31 * s
    parts = [
        _add_box_part("Pelvis", (0, 0, 0.96 * s), (0.28 * s, 0.18 * s, 0.16 * s), _bone_name("Hips", rig_standard), mat_accent),
        _add_box_part("Torso", (0, 0, 1.24 * s), (0.34 * s, 0.20 * s, 0.38 * s), _bone_name("Chest", rig_standard), mat_primary),
        _add_box_part("HeadMesh", (0, 0, 1.64 * s), (0.20 * s, 0.20 * s, 0.22 * s), _bone_name("Head", rig_standard), mat_skin),
        _add_box_part("LArm", (0.36 * s, 0, arm_z), (0.26 * s, 0.10 * s, 0.10 * s), _bone_name("LeftUpperArm", rig_standard), mat_primary),
        _add_box_part("LForearm", (0.62 * s, 0, arm_z), (0.24 * s, 0.09 * s, 0.09 * s), _bone_name("LeftLowerArm", rig_standard), mat_skin),
        _add_box_part("RArm", (-0.36 * s, 0, arm_z), (0.26 * s, 0.10 * s, 0.10 * s), _bone_name("RightUpperArm", rig_standard), mat_primary),
        _add_box_part("RForearm", (-0.62 * s, 0, arm_z), (0.24 * s, 0.09 * s, 0.09 * s), _bone_name("RightLowerArm", rig_standard), mat_skin),
        _add_box_part("LThigh", (0.11 * s, 0, 0.68 * s), (0.13 * s, 0.13 * s, 0.40 * s), _bone_name("LeftUpperLeg", rig_standard), mat_accent),
        _add_box_part("LCalf", (0.11 * s, 0, 0.26 * s), (0.11 * s, 0.11 * s, 0.38 * s), _bone_name("LeftLowerLeg", rig_standard), mat_primary),
        _add_box_part("RThigh", (-0.11 * s, 0, 0.68 * s), (0.13 * s, 0.13 * s, 0.40 * s), _bone_name("RightUpperLeg", rig_standard), mat_accent),
        _add_box_part("RCalf", (-0.11 * s, 0, 0.26 * s), (0.11 * s, 0.11 * s, 0.38 * s), _bone_name("RightLowerLeg", rig_standard), mat_primary),
    ]

    bpy.ops.object.select_all(action="DESELECT")
    for p in parts:
        p.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.ops.object.join()
    mesh_obj = bpy.context.active_object
    mesh_obj.name = "CharacterMesh"
    return mesh_obj


def _add_starter_animations(arm_obj: bpy.types.Object, rig_standard: str, clips: list[str]) -> list[str]:
    if not clips:
        return []
    arm_obj.animation_data_create()
    created: list[str] = []
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="POSE")

    l_leg = arm_obj.pose.bones.get(_bone_name("LeftUpperLeg", rig_standard))
    r_leg = arm_obj.pose.bones.get(_bone_name("RightUpperLeg", rig_standard))
    spine = arm_obj.pose.bones.get(_bone_name("Spine", rig_standard))

    for clip in clips:
        act = bpy.data.actions.new(name=clip)
        arm_obj.animation_data.action = act
        for pb in (l_leg, r_leg, spine):
            if pb:
                pb.rotation_mode = "XYZ"
                pb.rotation_euler = (0.0, 0.0, 0.0)
                pb.keyframe_insert(data_path="rotation_euler", frame=1)

        if clip in ("walk", "run") and l_leg and r_leg:
            amp = 0.45 if clip == "walk" else 0.75
            l_leg.rotation_euler = (amp, 0.0, 0.0)
            r_leg.rotation_euler = (-amp, 0.0, 0.0)
            l_leg.keyframe_insert(data_path="rotation_euler", frame=10)
            r_leg.keyframe_insert(data_path="rotation_euler", frame=10)
            l_leg.rotation_euler = (-amp, 0.0, 0.0)
            r_leg.rotation_euler = (amp, 0.0, 0.0)
            l_leg.keyframe_insert(data_path="rotation_euler", frame=20)
            r_leg.keyframe_insert(data_path="rotation_euler", frame=20)
        elif spine:
            amp = 0.08 if clip == "idle" else 0.25
            spine.rotation_euler = (amp, 0.0, 0.0)
            spine.keyframe_insert(data_path="rotation_euler", frame=12)

        for pb in (l_leg, r_leg, spine):
            if pb:
                pb.rotation_euler = (0.0, 0.0, 0.0)
                pb.keyframe_insert(data_path="rotation_euler", frame=24)

        track = arm_obj.animation_data.nla_tracks.new()
        track.name = clip
        track.strips.new(clip, 1, act)
        created.append(clip)

    arm_obj.animation_data.action = None
    bpy.ops.object.mode_set(mode="OBJECT")
    return created


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--spec", required=True)
    args = parser.parse_args(argv)

    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    _clear_scene()

    rig_standard = str(spec.get("rig_standard", "humanoid"))
    pose = str(spec.get("pose", "a_pose"))
    archetype = str(spec.get("archetype", "humanoid_hero"))
    height_scale = float(spec.get("height_m", 1.75)) / 1.76
    clips = list(spec.get("animations", ["idle", "walk"]))

    arm_obj = _build_armature(rig_standard, pose, height_scale)
    mesh_obj = _build_character_mesh(archetype, rig_standard, pose, height_scale)
    mesh_obj.parent = arm_obj
    mod = mesh_obj.modifiers.new(name="Armature", type="ARMATURE")
    mod.object = arm_obj

    created_clips = _add_starter_animations(arm_obj, rig_standard, clips)

    blend_path = str(spec["blend_path"])
    glb_path = str(spec["glb_path"])
    bpy.ops.wm.save_as_mainfile(filepath=blend_path)

    export_kwargs = {
        "filepath": glb_path,
        "export_format": "GLB",
        "export_yup": True,
        "export_skins": True,
        "export_animations": True,
        "export_nla_strips": True,
    }
    if spec.get("draco"):
        export_kwargs["export_draco_mesh_compression_enable"] = True
    bpy.ops.export_scene.gltf(**export_kwargs)

    preview_path = spec.get("preview_path")
    if preview_path:
        scene = bpy.context.scene
        bpy.ops.object.camera_add(location=(2.4, -2.6, 1.3), rotation=(math.radians(82), 0.0, math.radians(42)))
        scene.camera = bpy.context.active_object
        bpy.ops.object.light_add(type="SUN", location=(3.0, -3.0, 5.0))
        bpy.context.active_object.data.energy = 3.0
        available = [e.identifier for e in scene.render.bl_rna.properties["engine"].enum_items]
        for eng in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE", "BLENDER_WORKBENCH", "CYCLES"):
            if eng in available:
                scene.render.engine = eng
                break
        scene.render.resolution_x = 512
        scene.render.resolution_y = 512
        scene.render.filepath = str(preview_path)
        bpy.ops.render.render(write_still=True)

    # Round-trip verification: re-import exported .glb
    _clear_scene()
    bpy.ops.import_scene.gltf(filepath=glb_path)
    re_armatures = [o for o in bpy.context.scene.objects if o.type == "ARMATURE"]
    re_meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    round_trip_ok = len(re_armatures) >= 1 and len(re_meshes) >= 1

    print(
        "CHARACTER_RESULT_JSON:"
        + json.dumps(
            {
                "ok": True,
                "blend_path": blend_path,
                "glb_path": glb_path,
                "clips": created_clips,
                "round_trip_ok": round_trip_ok,
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
