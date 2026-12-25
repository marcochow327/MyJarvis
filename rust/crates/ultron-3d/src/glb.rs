use serde_json::{json, Value};
use std::fs;
use std::path::Path;

use crate::mesh_ops::MeshData;

pub const GLB_MAGIC: u32 = 0x46546C67; // "glTF"
pub const GLB_VERSION: u32 = 2;
pub const JSON_CHUNK_TYPE: u32 = 0x4E4F534A; // "JSON"
pub const BIN_CHUNK_TYPE: u32 = 0x004E4942; // "BIN\0"

pub struct GlbBuilder {
    pub bin: Vec<u8>,
    pub buffer_views: Vec<Value>,
    pub accessors: Vec<Value>,
    pub materials: Vec<Value>,
    pub meshes: Vec<Value>,
    pub nodes: Vec<Value>,
    pub skins: Vec<Value>,
    pub animations: Vec<Value>,
    pub scene_nodes: Vec<usize>,
}

impl GlbBuilder {
    pub fn new() -> Self {
        Self {
            bin: Vec::with_capacity(64 * 1024),
            buffer_views: Vec::new(),
            accessors: Vec::new(),
            materials: Vec::new(),
            meshes: Vec::new(),
            nodes: Vec::new(),
            skins: Vec::new(),
            animations: Vec::new(),
            scene_nodes: Vec::new(),
        }
    }

    fn pad4(&mut self) {
        while self.bin.len() % 4 != 0 {
            self.bin.push(0);
        }
    }

    fn push_view(&mut self, bytes: &[u8], target: Option<u32>) -> usize {
        self.pad4();
        let offset = self.bin.len();
        self.bin.extend_from_slice(bytes);
        let len = bytes.len();
        self.pad4();
        let mut obj = json!({
            "buffer": 0,
            "byteOffset": offset,
            "byteLength": len,
        });
        if let Some(t) = target {
            obj["target"] = json!(t);
        }
        let idx = self.buffer_views.len();
        self.buffer_views.push(obj);
        idx
    }

    pub fn add_vec3_f32(&mut self, data: &[[f32; 3]], target: Option<u32>, with_minmax: bool) -> usize {
        let mut bytes = Vec::with_capacity(data.len() * 12);
        let mut mn = [f32::INFINITY; 3];
        let mut mx = [f32::NEG_INFINITY; 3];
        for v in data {
            for i in 0..3 {
                let x = if v[i].is_finite() { v[i] } else { 0.0 };
                if x < mn[i] { mn[i] = x; }
                if x > mx[i] { mx[i] = x; }
                bytes.extend_from_slice(&x.to_le_bytes());
            }
        }
        let bv = self.push_view(&bytes, target);
        let mut acc = json!({
            "bufferView": bv,
            "componentType": 5126,
            "count": data.len(),
            "type": "VEC3",
        });
        if with_minmax && !data.is_empty() {
            acc["min"] = json!([mn[0], mn[1], mn[2]]);
            acc["max"] = json!([mx[0], mx[1], mx[2]]);
        }
        let idx = self.accessors.len();
        self.accessors.push(acc);
        idx
    }

    pub fn add_vec2_f32(&mut self, data: &[[f32; 2]], target: Option<u32>) -> usize {
        let mut bytes = Vec::with_capacity(data.len() * 8);
        for v in data {
            for i in 0..2 {
                let x = if v[i].is_finite() { v[i] } else { 0.0 };
                bytes.extend_from_slice(&x.to_le_bytes());
            }
        }
        let bv = self.push_view(&bytes, target);
        let idx = self.accessors.len();
        self.accessors.push(json!({
            "bufferView": bv,
            "componentType": 5126,
            "count": data.len(),
            "type": "VEC2",
        }));
        idx
    }

    pub fn add_vec4_u16(&mut self, data: &[[u16; 4]], target: Option<u32>) -> usize {
        let mut bytes = Vec::with_capacity(data.len() * 8);
        for v in data {
            for i in 0..4 {
                bytes.extend_from_slice(&v[i].to_le_bytes());
            }
        }
        let bv = self.push_view(&bytes, target);
        let idx = self.accessors.len();
        self.accessors.push(json!({
            "bufferView": bv,
            "componentType": 5123,
            "count": data.len(),
            "type": "VEC4",
        }));
        idx
    }

    pub fn add_vec4_f32(&mut self, data: &[[f32; 4]], target: Option<u32>) -> usize {
        let mut bytes = Vec::with_capacity(data.len() * 16);
        for v in data {
            for i in 0..4 {
                let x = if v[i].is_finite() { v[i] } else { 0.0 };
                bytes.extend_from_slice(&x.to_le_bytes());
            }
        }
        let bv = self.push_view(&bytes, target);
        let idx = self.accessors.len();
        self.accessors.push(json!({
            "bufferView": bv,
            "componentType": 5126,
            "count": data.len(),
            "type": "VEC4",
        }));
        idx
    }

    pub fn add_scalar_f32(&mut self, data: &[f32], with_minmax: bool) -> usize {
        let mut bytes = Vec::with_capacity(data.len() * 4);
        let mut mn = f32::INFINITY;
        let mut mx = f32::NEG_INFINITY;
        for &v in data {
            let x = if v.is_finite() { v } else { 0.0 };
            if x < mn { mn = x; }
            if x > mx { mx = x; }
            bytes.extend_from_slice(&x.to_le_bytes());
        }
        let bv = self.push_view(&bytes, None);
        let mut acc = json!({
            "bufferView": bv,
            "componentType": 5126,
            "count": data.len(),
            "type": "SCALAR",
        });
        if with_minmax && !data.is_empty() {
            acc["min"] = json!([mn]);
            acc["max"] = json!([mx]);
        }
        let idx = self.accessors.len();
        self.accessors.push(acc);
        idx
    }

    pub fn add_indices_u32(&mut self, data: &[u32]) -> usize {
        let mut bytes = Vec::with_capacity(data.len() * 4);
        for &v in data {
            bytes.extend_from_slice(&v.to_le_bytes());
        }
        let bv = self.push_view(&bytes, Some(34963));
        let idx = self.accessors.len();
        self.accessors.push(json!({
            "bufferView": bv,
            "componentType": 5125,
            "count": data.len(),
            "type": "SCALAR",
        }));
        idx
    }

    pub fn add_mat4_f32(&mut self, matrices: &[[f32; 16]]) -> usize {
        let mut bytes = Vec::with_capacity(matrices.len() * 64);
        for m in matrices {
            for &x in m {
                bytes.extend_from_slice(&x.to_le_bytes());
            }
        }
        let bv = self.push_view(&bytes, None);
        let idx = self.accessors.len();
        self.accessors.push(json!({
            "bufferView": bv,
            "componentType": 5126,
            "count": matrices.len(),
            "type": "MAT4",
        }));
        idx
    }

    pub fn add_material(&mut self, name: &str, rgb: [f32; 3], roughness: f32, metallic: f32) -> usize {
        let idx = self.materials.len();
        self.materials.push(json!({
            "name": name,
            "pbrMetallicRoughness": {
                "baseColorFactor": [rgb[0], rgb[1], rgb[2], 1.0],
                "roughnessFactor": roughness,
                "metallicFactor": metallic,
            }
        }));
        idx
    }

    pub fn add_mesh(&mut self, name: &str, mesh: &MeshData, material: Option<usize>) -> usize {
        let pos_acc = self.add_vec3_f32(&mesh.positions, Some(34962), true);
        let norm_acc = self.add_vec3_f32(&mesh.normals, Some(34962), false);
        let uv_acc = self.add_vec2_f32(&mesh.uvs, Some(34962));
        let idx_acc = self.add_indices_u32(&mesh.indices);

        let mut attrs = json!({
            "POSITION": pos_acc,
            "NORMAL": norm_acc,
            "TEXCOORD_0": uv_acc,
        });
        if let (Some(joints), Some(weights)) = (&mesh.joints, &mesh.weights) {
            let j_acc = self.add_vec4_u16(joints, Some(34962));
            let w_acc = self.add_vec4_f32(weights, Some(34962));
            attrs["JOINTS_0"] = json!(j_acc);
            attrs["WEIGHTS_0"] = json!(w_acc);
        }

        let mut prim = json!({
            "attributes": attrs,
            "indices": idx_acc,
            "mode": 4,
        });
        if let Some(m) = material {
            prim["material"] = json!(m);
        }
        let idx = self.meshes.len();
        self.meshes.push(json!({
            "name": name,
            "primitives": [prim],
        }));
        idx
    }

    pub fn add_node(&mut self, node: Value, root: bool) -> usize {
        let idx = self.nodes.len();
        self.nodes.push(node);
        if root {
            self.scene_nodes.push(idx);
        }
        idx
    }

    pub fn write_glb(&mut self, path: &Path) -> Result<(), String> {
        self.pad4();
        let mut root = json!({
            "asset": {
                "version": "2.0",
                "generator": "MyJarvis ultron-3d (Rust)",
            },
            "scene": 0,
            "scenes": [{ "nodes": self.scene_nodes }],
            "nodes": self.nodes,
            "meshes": self.meshes,
            "accessors": self.accessors,
            "bufferViews": self.buffer_views,
            "buffers": [{ "byteLength": self.bin.len() }],
        });
        if !self.materials.is_empty() {
            root["materials"] = json!(self.materials);
        }
        if !self.skins.is_empty() {
            root["skins"] = json!(self.skins);
        }
        if !self.animations.is_empty() {
            root["animations"] = json!(self.animations);
        }

        let mut json_bytes = serde_json::to_vec(&root).map_err(|e| e.to_string())?;
        while json_bytes.len() % 4 != 0 {
            json_bytes.push(b' ');
        }

        let total_len = 12 + 8 + json_bytes.len() + 8 + self.bin.len();
        let mut out = Vec::with_capacity(total_len);
        out.extend_from_slice(&GLB_MAGIC.to_le_bytes());
        out.extend_from_slice(&GLB_VERSION.to_le_bytes());
        out.extend_from_slice(&(total_len as u32).to_le_bytes());

        out.extend_from_slice(&(json_bytes.len() as u32).to_le_bytes());
        out.extend_from_slice(&JSON_CHUNK_TYPE.to_le_bytes());
        out.extend_from_slice(&json_bytes);

        out.extend_from_slice(&(self.bin.len() as u32).to_le_bytes());
        out.extend_from_slice(&BIN_CHUNK_TYPE.to_le_bytes());
        out.extend_from_slice(&self.bin);

        if let Some(parent) = path.parent() {
            fs::create_dir_all(parent).map_err(|e| e.to_string())?;
        }
        fs::write(path, out).map_err(|e| e.to_string())
    }
}

pub fn read_glb_meshes(path: &Path) -> Result<(Vec<MeshData>, Value), String> {
    let raw = fs::read(path).map_err(|e| e.to_string())?;
    if raw.len() < 20 || &raw[0..4] != b"glTF" {
        return Err("Invalid GLB header".to_string());
    }
    let version = u32::from_le_bytes(raw[4..8].try_into().unwrap());
    if version != 2 {
        return Err(format!("Unsupported GLB version: {version}"));
    }
    let json_len = u32::from_le_bytes(raw[12..16].try_into().unwrap()) as usize;
    let json_type = u32::from_le_bytes(raw[16..20].try_into().unwrap());
    if json_type != JSON_CHUNK_TYPE || 20 + json_len > raw.len() {
        return Err("Missing JSON chunk".to_string());
    }
    let gltf: Value = serde_json::from_slice(&raw[20..20 + json_len]).map_err(|e| e.to_string())?;

    let mut bin_slice: &[u8] = &[];
    let bin_pos = 20 + json_len;
    if bin_pos + 8 <= raw.len() {
        let bin_len = u32::from_le_bytes(raw[bin_pos..bin_pos + 4].try_into().unwrap()) as usize;
        let bin_type = u32::from_le_bytes(raw[bin_pos + 4..bin_pos + 8].try_into().unwrap());
        if bin_type == BIN_CHUNK_TYPE && bin_pos + 8 + bin_len <= raw.len() {
            bin_slice = &raw[bin_pos + 8..bin_pos + 8 + bin_len];
        }
    }

    let accessors = gltf["accessors"].as_array().cloned().unwrap_or_default();
    let buffer_views = gltf["bufferViews"].as_array().cloned().unwrap_or_default();
    let meshes = gltf["meshes"].as_array().cloned().unwrap_or_default();

    let mut out_meshes = Vec::new();
    for mesh in &meshes {
        let empty = vec![];
        let prims = mesh["primitives"].as_array().unwrap_or(&empty);
        for prim in prims {
            let pos_idx = match prim["attributes"]["POSITION"].as_u64() {
                Some(i) => i as usize,
                None => continue,
            };
            let positions = read_vec3_f32(&accessors, &buffer_views, bin_slice, pos_idx)?;
            let normals = if let Some(n_idx) = prim["attributes"]["NORMAL"].as_u64() {
                read_vec3_f32(&accessors, &buffer_views, bin_slice, n_idx as usize)
                    .unwrap_or_else(|_| vec![[0.0, 1.0, 0.0]; positions.len()])
            } else {
                vec![[0.0, 1.0, 0.0]; positions.len()]
            };
            let uvs = if let Some(u_idx) = prim["attributes"]["TEXCOORD_0"].as_u64() {
                read_vec2_f32(&accessors, &buffer_views, bin_slice, u_idx as usize)
                    .unwrap_or_else(|_| vec![[0.0, 0.0]; positions.len()])
            } else {
                vec![[0.0, 0.0]; positions.len()]
            };
            let indices = if let Some(i_idx) = prim["indices"].as_u64() {
                read_indices(&accessors, &buffer_views, bin_slice, i_idx as usize)?
            } else {
                (0..positions.len() as u32).collect()
            };
            out_meshes.push(MeshData {
                positions,
                normals,
                uvs,
                indices,
                joints: None,
                weights: None,
            });
        }
    }
    Ok((out_meshes, gltf))
}

fn accessor_slice<'a>(
    accessors: &[Value],
    buffer_views: &[Value],
    bin: &'a [u8],
    acc_idx: usize,
) -> Result<(usize, usize, usize, u64, &'a [u8]), String> {
    let acc = accessors.get(acc_idx).ok_or("Accessor out of range")?;
    let bv_idx = acc["bufferView"].as_u64().ok_or("Missing bufferView")? as usize;
    let bv = buffer_views.get(bv_idx).ok_or("BufferView out of range")?;
    let bv_off = bv["byteOffset"].as_u64().unwrap_or(0) as usize;
    let acc_off = acc["byteOffset"].as_u64().unwrap_or(0) as usize;
    let stride = bv["byteStride"].as_u64().unwrap_or(0) as usize;
    let count = acc["count"].as_u64().unwrap_or(0) as usize;
    let comp = acc["componentType"].as_u64().unwrap_or(0);
    let start = bv_off + acc_off;
    if start > bin.len() {
        return Err("Accessor offset out of bounds".to_string());
    }
    Ok((start, stride, count, comp, bin))
}

fn read_vec3_f32(
    accessors: &[Value],
    buffer_views: &[Value],
    bin: &[u8],
    acc_idx: usize,
) -> Result<Vec<[f32; 3]>, String> {
    let (start, stride, count, _, b) = accessor_slice(accessors, buffer_views, bin, acc_idx)?;
    let step = if stride >= 12 { stride } else { 12 };
    let mut out = Vec::with_capacity(count);
    for i in 0..count {
        let off = start + i * step;
        if off + 12 > b.len() {
            break;
        }
        let x = f32::from_le_bytes(b[off..off + 4].try_into().unwrap());
        let y = f32::from_le_bytes(b[off + 4..off + 8].try_into().unwrap());
        let z = f32::from_le_bytes(b[off + 8..off + 12].try_into().unwrap());
        out.push([x, y, z]);
    }
    Ok(out)
}

fn read_vec2_f32(
    accessors: &[Value],
    buffer_views: &[Value],
    bin: &[u8],
    acc_idx: usize,
) -> Result<Vec<[f32; 2]>, String> {
    let (start, stride, count, _, b) = accessor_slice(accessors, buffer_views, bin, acc_idx)?;
    let step = if stride >= 8 { stride } else { 8 };
    let mut out = Vec::with_capacity(count);
    for i in 0..count {
        let off = start + i * step;
        if off + 8 > b.len() {
            break;
        }
        let x = f32::from_le_bytes(b[off..off + 4].try_into().unwrap());
        let y = f32::from_le_bytes(b[off + 4..off + 8].try_into().unwrap());
        out.push([x, y]);
    }
    Ok(out)
}

fn read_indices(
    accessors: &[Value],
    buffer_views: &[Value],
    bin: &[u8],
    acc_idx: usize,
) -> Result<Vec<u32>, String> {
    let (start, _, count, comp, b) = accessor_slice(accessors, buffer_views, bin, acc_idx)?;
    let mut out = Vec::with_capacity(count);
    match comp {
        5121 => {
            for i in 0..count {
                if start + i < b.len() {
                    out.push(b[start + i] as u32);
                }
            }
        }
        5123 => {
            for i in 0..count {
                let off = start + i * 2;
                if off + 2 <= b.len() {
                    out.push(u16::from_le_bytes(b[off..off + 2].try_into().unwrap()) as u32);
                }
            }
        }
        5125 => {
            for i in 0..count {
                let off = start + i * 4;
                if off + 4 <= b.len() {
                    out.push(u32::from_le_bytes(b[off..off + 4].try_into().unwrap()));
                }
            }
        }
        _ => return Err(format!("Unsupported index componentType: {comp}")),
    }
    Ok(out)
}
