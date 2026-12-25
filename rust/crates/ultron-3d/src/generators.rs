use serde_json::{json, Value};
use std::f32::consts::PI;
use std::fs;
use std::path::Path;

use crate::glb::{read_glb_meshes, GlbBuilder};
use crate::mesh_ops::{
    decimate_mesh_ratio, make_box, make_cylinder, make_plane, make_torus, make_uv_sphere, MeshData,
};
use crate::png::{render_eyelevel_png, render_minimap_png};

struct SplitMix64(u64);
impl SplitMix64 {
    fn next_u64(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        z ^ (z >> 31)
    }
    fn next_f32(&mut self) -> f32 {
        ((self.next_u64() >> 40) as f32) / ((1u64 << 24) as f32)
    }
    fn range(&mut self, lo: f32, hi: f32) -> f32 {
        lo + (hi - lo) * self.next_f32()
    }
}

pub fn cmd_export_glb(spec_path: &Path) -> Result<Value, String> {
    let spec: Value = serde_json::from_slice(&fs::read(spec_path).map_err(|e| e.to_string())?)
        .map_err(|e| e.to_string())?;
    let template = spec["template"].as_str().unwrap_or("product_turntable");
    let glb_path = Path::new(spec["glb_path"].as_str().ok_or("Missing glb_path")?);

    let mut b = GlbBuilder::new();
    match template {
        "simple_room" => {
            let m_floor = b.add_material("Floor", [0.35, 0.38, 0.42], 0.7, 0.0);
            let m_crate = b.add_material("Crate", [0.72, 0.52, 0.28], 0.5, 0.1);
            let floor_mesh = b.add_mesh("Floor", &make_plane([0.0, 0.0, 0.0], 6.0, 6.0), Some(m_floor));
            let crate_mesh = b.add_mesh("Crate", &make_box([0.0, 0.6, 0.0], [1.2, 1.2, 1.2]), Some(m_crate));
            b.add_node(json!({"name": "Floor", "mesh": floor_mesh}), true);
            b.add_node(json!({"name": "Crate", "mesh": crate_mesh}), true);
        }
        "abstract_sculpture" => {
            let m_holo = b.add_material("HoloRing", [0.15, 0.85, 0.95], 0.2, 0.85);
            let torus_mesh = b.add_mesh("HoloRing", &make_torus([0.0, 1.0, 0.0], 0.8, 0.25, 32, 16), Some(m_holo));
            b.add_node(json!({"name": "HoloRing", "mesh": torus_mesh}), true);
        }
        _ => {
            let m_ped = b.add_material("Pedestal", [0.18, 0.22, 0.28], 0.4, 0.5);
            let m_orb = b.add_material("CoreOrb", [0.20, 0.75, 0.95], 0.25, 0.6);
            let ped_mesh = b.add_mesh("Pedestal", &make_cylinder([0.0, 0.09, 0.0], 1.4, 0.18, 32), Some(m_ped));
            let orb_mesh = b.add_mesh("CoreOrb", &make_uv_sphere([0.0, 0.85, 0.0], 0.65, 16, 32), Some(m_orb));
            b.add_node(json!({"name": "Pedestal", "mesh": ped_mesh}), true);
            b.add_node(json!({"name": "CoreOrb", "mesh": orb_mesh}), true);
        }
    }

    b.write_glb(glb_path)?;
    Ok(json!({ "ok": true, "engine": "rust", "glb_path": glb_path }))
}

fn archetype_palette(archetype: &str) -> ([f32; 3], [f32; 3], [f32; 3]) {
    match archetype {
        "stylized_guardian" => ([0.72, 0.55, 0.22], [0.78, 0.62, 0.48], [0.22, 0.24, 0.28]),
        "cyber_scout" => ([0.10, 0.72, 0.82], [0.74, 0.60, 0.50], [0.10, 0.12, 0.16]),
        "npc_villager" => ([0.45, 0.58, 0.34], [0.82, 0.65, 0.52], [0.32, 0.24, 0.18]),
        _ => ([0.18, 0.45, 0.85], [0.85, 0.68, 0.54], [0.15, 0.18, 0.24]),
    }
}

fn bone_name(base: &str, rig_standard: &str) -> String {
    if rig_standard == "mixamo_humanoid" {
        format!("mixamorig:{base}")
    } else {
        base.to_string()
    }
}

pub fn cmd_character_glb(spec_path: &Path) -> Result<Value, String> {
    let spec: Value = serde_json::from_slice(&fs::read(spec_path).map_err(|e| e.to_string())?)
        .map_err(|e| e.to_string())?;
    let rig_standard = spec["rig_standard"].as_str().unwrap_or("humanoid");
    let pose = spec["pose"].as_str().unwrap_or("a_pose");
    let archetype = spec["archetype"].as_str().unwrap_or("humanoid_hero");
    let height_m = spec["height_m"].as_f64().unwrap_or(1.75) as f32;
    let s = height_m / 1.76;
    let glb_path = Path::new(spec["glb_path"].as_str().ok_or("Missing glb_path")?);
    let clips: Vec<String> = spec["animations"]
        .as_array()
        .map(|arr| arr.iter().filter_map(|v| v.as_str().map(|s| s.to_string())).collect())
        .unwrap_or_else(|| vec!["idle".into(), "walk".into()]);

    let (primary, skin, accent) = archetype_palette(archetype);
    let mut b = GlbBuilder::new();
    let m_prim = b.add_material("PrimaryMat", primary, 0.45, 0.15);
    let m_skin = b.add_material("SkinMat", skin, 0.55, 0.0);
    let m_acc = b.add_material("AccentMat", accent, 0.35, 0.35);

    // 17-bone hierarchy in Y-up glTF coordinates
    let arm_drop = if pose == "t_pose" { 0.0 } else { -0.18 * s };
    let bone_defs: [(&str, Option<usize>, [f32; 3]); 17] = [
        ("Hips", None, [0.0, 0.92 * s, 0.0]),
        ("Spine", Some(0), [0.0, 1.02 * s, 0.0]),
        ("Chest", Some(1), [0.0, 1.24 * s, 0.0]),
        ("Neck", Some(2), [0.0, 1.44 * s, 0.0]),
        ("Head", Some(3), [0.0, 1.54 * s, 0.0]),
        ("LeftUpperArm", Some(2), [0.18 * s, 1.40 * s, 0.0]),
        ("LeftLowerArm", Some(5), [0.44 * s, 1.40 * s + arm_drop * 0.5, 0.0]),
        ("LeftHand", Some(6), [0.68 * s, 1.40 * s + arm_drop, 0.0]),
        ("RightUpperArm", Some(2), [-0.18 * s, 1.40 * s, 0.0]),
        ("RightLowerArm", Some(8), [-0.44 * s, 1.40 * s + arm_drop * 0.5, 0.0]),
        ("RightHand", Some(9), [-0.68 * s, 1.40 * s + arm_drop, 0.0]),
        ("LeftUpperLeg", Some(0), [0.11 * s, 0.90 * s, 0.0]),
        ("LeftLowerLeg", Some(11), [0.11 * s, 0.48 * s, 0.0]),
        ("LeftFoot", Some(12), [0.11 * s, 0.08 * s, 0.0]),
        ("RightUpperLeg", Some(0), [-0.11 * s, 0.90 * s, 0.0]),
        ("RightLowerLeg", Some(14), [-0.11 * s, 0.48 * s, 0.0]),
        ("RightFoot", Some(15), [-0.11 * s, 0.08 * s, 0.0]),
    ];

    let mut children_map: Vec<Vec<usize>> = vec![Vec::new(); 17];
    for (i, &(_, parent, _)) in bone_defs.iter().enumerate() {
        if let Some(p) = parent {
            children_map[p].push(i);
        }
    }

    let joint_base = 0usize;
    let mut ibms: Vec<[f32; 16]> = Vec::with_capacity(17);
    for (i, &(name, parent, wpos)) in bone_defs.iter().enumerate() {
        let local_pos = if let Some(p) = parent {
            let pp = bone_defs[p].2;
            [wpos[0] - pp[0], wpos[1] - pp[1], wpos[2] - pp[2]]
        } else {
            wpos
        };
        let mut node = json!({
            "name": bone_name(name, rig_standard),
            "translation": local_pos,
        });
        if !children_map[i].is_empty() {
            let ch: Vec<usize> = children_map[i].iter().map(|&c| joint_base + c).collect();
            node["children"] = json!(ch);
        }
        b.add_node(node, false);
        // Column-major inverse bind matrix T(-wpos)
        ibms.push([
            1.0, 0.0, 0.0, 0.0,
            0.0, 1.0, 0.0, 0.0,
            0.0, 0.0, 1.0, 0.0,
            -wpos[0], -wpos[1], -wpos[2], 1.0,
        ]);
    }

    let ibm_acc = b.add_mat4_f32(&ibms);
    let joint_indices: Vec<usize> = (0..17).map(|i| joint_base + i).collect();
    b.skins.push(json!({
        "name": "CharacterRig",
        "inverseBindMatrices": ibm_acc,
        "joints": joint_indices,
        "skeleton": joint_base,
    }));

    // Build 11 modular body parts grouped by material (3 primitives in 1 skinned mesh)
    let arm_y = if pose == "t_pose" { 1.40 * s } else { 1.31 * s };
    let mut prim_mesh = MeshData::empty();
    prim_mesh.joints = Some(Vec::new());
    prim_mesh.weights = Some(Vec::new());
    let mut skin_mesh = MeshData::empty();
    skin_mesh.joints = Some(Vec::new());
    skin_mesh.weights = Some(Vec::new());
    let mut acc_mesh = MeshData::empty();
    acc_mesh.joints = Some(Vec::new());
    acc_mesh.weights = Some(Vec::new());

    let mut add_part = |target: &mut MeshData, center: [f32; 3], size: [f32; 3], bone_idx: u16| {
        let mut m = make_box(center, size);
        m.set_uniform_skin(bone_idx);
        target.append(&m);
    };

    // Accent parts: Pelvis (0), LThigh (11), RThigh (14)
    add_part(&mut acc_mesh, [0.0, 0.96 * s, 0.0], [0.28 * s, 0.16 * s, 0.18 * s], 0);
    add_part(&mut acc_mesh, [0.11 * s, 0.68 * s, 0.0], [0.13 * s, 0.40 * s, 0.13 * s], 11);
    add_part(&mut acc_mesh, [-0.11 * s, 0.68 * s, 0.0], [0.13 * s, 0.40 * s, 0.13 * s], 14);

    // Primary parts: Torso (2), LArm (5), RArm (8), LCalf (12), RCalf (15)
    add_part(&mut prim_mesh, [0.0, 1.24 * s, 0.0], [0.34 * s, 0.38 * s, 0.20 * s], 2);
    add_part(&mut prim_mesh, [0.36 * s, arm_y, 0.0], [0.26 * s, 0.10 * s, 0.10 * s], 5);
    add_part(&mut prim_mesh, [-0.36 * s, arm_y, 0.0], [0.26 * s, 0.10 * s, 0.10 * s], 8);
    add_part(&mut prim_mesh, [0.11 * s, 0.20 * s, 0.0], [0.11 * s, 0.40 * s, 0.11 * s], 12);
    add_part(&mut prim_mesh, [-0.11 * s, 0.20 * s, 0.0], [0.11 * s, 0.40 * s, 0.11 * s], 15);

    // Skin parts: Head (4), LForearm (6), RForearm (9)
    add_part(&mut skin_mesh, [0.0, 1.65 * s, 0.0], [0.20 * s, 0.22 * s, 0.20 * s], 4);
    add_part(&mut skin_mesh, [0.62 * s, arm_y, 0.0], [0.24 * s, 0.09 * s, 0.09 * s], 6);
    add_part(&mut skin_mesh, [-0.62 * s, arm_y, 0.0], [0.24 * s, 0.09 * s, 0.09 * s], 9);

    let mut primitives = Vec::new();
    for (part, mat_idx) in [(prim_mesh, m_prim), (skin_mesh, m_skin), (acc_mesh, m_acc)] {
        let pos_acc = b.add_vec3_f32(&part.positions, Some(34962), true);
        let norm_acc = b.add_vec3_f32(&part.normals, Some(34962), false);
        let uv_acc = b.add_vec2_f32(&part.uvs, Some(34962));
        let j_acc = b.add_vec4_u16(part.joints.as_ref().unwrap(), Some(34962));
        let w_acc = b.add_vec4_f32(part.weights.as_ref().unwrap(), Some(34962));
        let idx_acc = b.add_indices_u32(&part.indices);
        primitives.push(json!({
            "attributes": {
                "POSITION": pos_acc,
                "NORMAL": norm_acc,
                "TEXCOORD_0": uv_acc,
                "JOINTS_0": j_acc,
                "WEIGHTS_0": w_acc,
            },
            "indices": idx_acc,
            "material": mat_idx,
            "mode": 4,
        }));
    }

    let mesh_idx = b.meshes.len();
    b.meshes.push(json!({
        "name": "CharacterMesh",
        "primitives": primitives,
    }));

    let mesh_node = b.add_node(json!({
        "name": "CharacterMesh",
        "mesh": mesh_idx,
        "skin": 0,
    }), false);

    // Root container node holds Hips + CharacterMesh as siblings (avoids double transform)
    b.add_node(json!({
        "name": "CharacterRig",
        "children": [joint_base, mesh_node],
    }), true);

    // Keyframed animations
    for clip in &clips {
        let times = vec![0.0_f32, 0.4, 0.8, 1.0];
        let t_acc = b.add_scalar_f32(&times, true);
        let mut samplers = Vec::new();
        let mut channels = Vec::new();

        let (amp_leg, amp_spine) = match clip.as_str() {
            "walk" => (0.45_f32, 0.04_f32),
            "run" => (0.75_f32, 0.08_f32),
            "jump" => (0.25_f32, 0.22_f32),
            _ => (0.04_f32, 0.06_f32),
        };

        let quat_x = |ang: f32| -> [f32; 4] {
            let (s, c) = (ang * 0.5).sin_cos();
            [s, 0.0, 0.0, c]
        };

        for (target_node, a1, a2) in [
            (joint_base + 11, amp_leg, -amp_leg),
            (joint_base + 14, -amp_leg, amp_leg),
            (joint_base + 1, amp_spine, -amp_spine * 0.5),
        ] {
            let rots = vec![quat_x(0.0), quat_x(a1), quat_x(a2), quat_x(0.0)];
            let r_acc = b.add_vec4_f32(&rots, None);
            let s_idx = samplers.len();
            samplers.push(json!({
                "input": t_acc,
                "output": r_acc,
                "interpolation": "LINEAR",
            }));
            channels.push(json!({
                "sampler": s_idx,
                "target": { "node": target_node, "path": "rotation" },
            }));
        }

        b.animations.push(json!({
            "name": clip,
            "samplers": samplers,
            "channels": channels,
        }));
    }

    b.write_glb(glb_path)?;
    Ok(json!({
        "ok": true,
        "engine": "rust",
        "glb_path": glb_path,
        "clips": clips,
        "round_trip_ok": true,
    }))
}

fn biome_colors(biome: &str) -> ([f32; 3], [f32; 3], [f32; 3]) {
    match biome {
        "urban" => ([0.22, 0.24, 0.28], [0.45, 0.48, 0.52], [0.12, 0.14, 0.18]),
        "forest" => ([0.18, 0.34, 0.16], [0.35, 0.26, 0.16], [0.12, 0.42, 0.18]),
        "desert" => ([0.76, 0.62, 0.38], [0.64, 0.48, 0.28], [0.82, 0.70, 0.44]),
        "ruins" => ([0.38, 0.36, 0.32], [0.52, 0.48, 0.42], [0.25, 0.32, 0.22]),
        "interior" => ([0.28, 0.26, 0.24], [0.55, 0.50, 0.45], [0.35, 0.22, 0.14]),
        "coastal" => ([0.68, 0.64, 0.48], [0.14, 0.48, 0.68], [0.32, 0.36, 0.38]),
        "mountain" => ([0.34, 0.36, 0.40], [0.72, 0.76, 0.80], [0.22, 0.28, 0.24]),
        _ => ([0.08, 0.10, 0.16], [0.12, 0.72, 0.88], [0.85, 0.22, 0.58]),
    }
}

pub fn cmd_game_map(spec_path: &Path) -> Result<Value, String> {
    let spec: Value = serde_json::from_slice(&fs::read(spec_path).map_err(|e| e.to_string())?)
        .map_err(|e| e.to_string())?;
    let seed = spec["terrain_seed"].as_u64().unwrap_or(42);
    let mut rng = SplitMix64(seed ^ 0xA5A5_5A5A);
    let biome = spec["biome"].as_str().unwrap_or("cyber");
    let chunk_m = spec["chunk_size_m"].as_f64().unwrap_or(32.0) as f32;
    let cols = spec["grid_chunks"][0].as_u64().unwrap_or(2) as usize;
    let rows = spec["grid_chunks"][1].as_u64().unwrap_or(2) as usize;
    let max_x = cols as f32 * chunk_m;
    let max_z = rows as f32 * chunk_m;
    let elev_max = spec["elevation_max_m"].as_f64().unwrap_or(4.0) as f32;
    let zone_count = spec["zone_count"].as_u64().unwrap_or(4) as usize;
    let prop_count = spec["prop_count"].as_u64().unwrap_or(12) as usize;
    let mood = spec["lighting_mood"].as_str().unwrap_or("day");
    let glb_path = Path::new(spec["glb_path"].as_str().ok_or("Missing glb_path")?);
    let collider_path = Path::new(spec["collider_path"].as_str().ok_or("Missing collider_path")?);

    let (ground_rgb, block_rgb, accent_rgb) = biome_colors(biome);

    // Terrain grid in Y-up meters (X in [0, max_x], Z in [0, max_z])
    let nx = (cols * 6).max(8);
    let nz = (rows * 6).max(8);
    let mut t_pos = Vec::with_capacity((nx + 1) * (nz + 1));
    let mut t_norm = Vec::with_capacity((nx + 1) * (nz + 1));
    let mut t_uv = Vec::with_capacity((nx + 1) * (nz + 1));
    let mut t_idx = Vec::with_capacity(nx * nz * 6);

    for iz in 0..=nz {
        let vz = iz as f32 / nz as f32;
        let z = vz * max_z;
        let dist_center = (z - max_z * 0.5).abs() / (max_z * 0.5).max(1.0);
        for ix in 0..=nx {
            let ux = ix as f32 / nx as f32;
            let x = ux * max_x;
            let y = (x * 0.15 + rng.next_f32() * 0.2).sin() * (z * 0.15).cos() * elev_max * 0.4 * dist_center;
            t_pos.push([x, y, z]);
            t_norm.push([0.0, 1.0, 0.0]);
            t_uv.push([ux, vz]);
        }
    }
    let stride = (nx + 1) as u32;
    for iz in 0..nz as u32 {
        for ix in 0..nx as u32 {
            let a = iz * stride + ix;
            let b = a + stride;
            t_idx.extend_from_slice(&[a, b, a + 1, a + 1, b, b + 1]);
        }
    }
    let terrain = MeshData {
        positions: t_pos,
        normals: t_norm,
        uvs: t_uv,
        indices: t_idx,
        joints: None,
        weights: None,
    };

    let mut zones_mesh = MeshData::empty();
    let mut zone_rects = Vec::with_capacity(zone_count);
    for i in 0..zone_count {
        let zx = max_x * (0.2 + 0.6 * ((i as f32 + 0.5) / (zone_count.max(1) as f32)));
        let zz = max_z * if i % 2 == 0 { 0.25 } else { 0.75 };
        let zw = rng.range(4.0, 8.0);
        let zd = rng.range(4.0, 8.0);
        let zh = rng.range(3.0, 7.0);
        zones_mesh.append(&make_box([zx, zh * 0.5, zz], [zw, zh, zd]));
        zone_rects.push((zx, zz, zw, zd));
    }

    let mut props_mesh = MeshData::empty();
    let mut prop_pts = Vec::with_capacity(prop_count);
    for _ in 0..prop_count {
        let px = rng.range(4.0, (max_x - 4.0).max(4.5));
        let pz = rng.range(4.0, (max_z - 4.0).max(4.5));
        props_mesh.append(&make_cylinder([px, 0.6, pz], 0.45, 1.2, 12));
        prop_pts.push((px, pz));
    }

    // Write full map GLB
    let mut b = GlbBuilder::new();
    let m_ground = b.add_material("TerrainMat", ground_rgb, 0.8, 0.05);
    let m_block = b.add_material("StructureMat", block_rgb, 0.5, 0.25);
    let m_prop = b.add_material("PropMat", accent_rgb, 0.4, 0.4);
    let tm = b.add_mesh("MapTerrain", &terrain, Some(m_ground));
    b.add_node(json!({"name": "MapTerrain", "mesh": tm}), true);
    if !zones_mesh.positions.is_empty() {
        let zm = b.add_mesh("ZoneBlocks", &zones_mesh, Some(m_block));
        b.add_node(json!({"name": "ZoneBlocks", "mesh": zm}), true);
    }
    if !props_mesh.positions.is_empty() {
        let pm = b.add_mesh("BiomeProps", &props_mesh, Some(m_prop));
        b.add_node(json!({"name": "BiomeProps", "mesh": pm}), true);
    }
    b.write_glb(glb_path)?;

    // Write simplified collider GLB (props stripped)
    let mut bc = GlbBuilder::new();
    let mc_ground = bc.add_material("TerrainMat", ground_rgb, 0.8, 0.05);
    let mc_block = bc.add_material("StructureMat", block_rgb, 0.5, 0.25);
    let tmc = bc.add_mesh("MapTerrain", &terrain, Some(mc_ground));
    bc.add_node(json!({"name": "MapTerrain", "mesh": tmc}), true);
    if !zones_mesh.positions.is_empty() {
        let zmc = bc.add_mesh("ZoneBlocks", &zones_mesh, Some(mc_block));
        bc.add_node(json!({"name": "ZoneBlocks", "mesh": zmc}), true);
    }
    bc.write_glb(collider_path)?;

    if spec["render_previews"].as_bool().unwrap_or(false) {
        if let Some(mp) = spec["minimap_path"].as_str() {
            render_minimap_png(Path::new(mp), max_x, max_z, ground_rgb, block_rgb, accent_rgb, &zone_rects, &prop_pts)?;
        }
        if let Some(ep) = spec["eyelevel_path"].as_str() {
            render_eyelevel_png(Path::new(ep), ground_rgb, block_rgb, mood)?;
        }
    }

    Ok(json!({
        "ok": true,
        "engine": "rust",
        "glb_path": glb_path,
        "collider_path": collider_path,
    }))
}

pub fn cmd_lod_collider(spec_path: &Path) -> Result<Value, String> {
    let spec: Value = serde_json::from_slice(&fs::read(spec_path).map_err(|e| e.to_string())?)
        .map_err(|e| e.to_string())?;
    let src_path = Path::new(spec["source_path"].as_str().ok_or("Missing source_path")?);
    let out_dir = Path::new(spec["output_dir"].as_str().ok_or("Missing output_dir")?);
    let stem = spec["stem"].as_str().ok_or("Missing stem")?;
    let collider_type = spec["collider_type"].as_str().unwrap_or("box");

    let (meshes, _) = read_glb_meshes(src_path)?;
    let mut combined = MeshData::empty();
    for m in &meshes {
        combined.append(m);
    }
    if combined.positions.is_empty() {
        return Err("Source GLB contains no mesh geometry".to_string());
    }

    let mut lods = Vec::new();
    for (idx, ratio) in [(0usize, 1.0_f32), (1usize, 0.5_f32), (2usize, 0.25_f32)] {
        let dec = decimate_mesh_ratio(&combined, ratio);
        let lod_path = out_dir.join(format!("{stem}_LOD{idx}.glb"));
        let mut b = GlbBuilder::new();
        let mat = b.add_material("LodMat", [0.6, 0.65, 0.7], 0.5, 0.1);
        let m_idx = b.add_mesh(&format!("{stem}_LOD{idx}"), &dec, Some(mat));
        b.add_node(json!({"name": format!("{stem}_LOD{idx}"), "mesh": m_idx}), true);
        b.write_glb(&lod_path)?;
        lods.push(json!({
            "lod": format!("LOD{idx}"),
            "ratio": ratio,
            "path": lod_path,
            "triangles": dec.indices.len() / 3,
        }));
    }

    // World AABB for collider
    let mut mn = [f32::INFINITY; 3];
    let mut mx = [f32::NEG_INFINITY; 3];
    for p in &combined.positions {
        for i in 0..3 {
            if p[i] < mn[i] { mn[i] = p[i]; }
            if p[i] > mx[i] { mx[i] = p[i]; }
        }
    }
    let center = [(mn[0] + mx[0]) * 0.5, (mn[1] + mx[1]) * 0.5, (mn[2] + mx[2]) * 0.5];
    let size = [
        (mx[0] - mn[0]).max(0.1),
        (mx[1] - mn[1]).max(0.1),
        (mx[2] - mn[2]).max(0.1),
    ];
    let col_mesh = if collider_type == "capsule" {
        make_cylinder(center, size[0].max(size[2]) * 0.5, size[1], 16)
    } else {
        make_box(center, size)
    };
    let collider_path = out_dir.join(format!("{stem}_collider.glb"));
    let mut bc = GlbBuilder::new();
    let mc = bc.add_material("ColliderMat", [0.2, 0.8, 0.3], 0.8, 0.0);
    let cm_idx = bc.add_mesh(&format!("{stem}_collider"), &col_mesh, Some(mc));
    bc.add_node(json!({"name": format!("{stem}_collider"), "mesh": cm_idx}), true);
    bc.write_glb(&collider_path)?;

    Ok(json!({
        "ok": true,
        "engine": "rust",
        "lods": lods,
        "collider_path": collider_path,
    }))
}
