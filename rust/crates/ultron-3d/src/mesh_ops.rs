use std::collections::HashMap;
use std::f32::consts::PI;

#[derive(Clone)]
pub struct MeshData {
    pub positions: Vec<[f32; 3]>,
    pub normals: Vec<[f32; 3]>,
    pub uvs: Vec<[f32; 2]>,
    pub indices: Vec<u32>,
    pub joints: Option<Vec<[u16; 4]>>,
    pub weights: Option<Vec<[f32; 4]>>,
}

impl MeshData {
    pub fn empty() -> Self {
        Self {
            positions: Vec::new(),
            normals: Vec::new(),
            uvs: Vec::new(),
            indices: Vec::new(),
            joints: None,
            weights: None,
        }
    }

    pub fn append(&mut self, other: &MeshData) {
        let base = self.positions.len() as u32;
        self.positions.extend_from_slice(&other.positions);
        self.normals.extend_from_slice(&other.normals);
        self.uvs.extend_from_slice(&other.uvs);
        for &idx in &other.indices {
            self.indices.push(base + idx);
        }
        if let (Some(sj), Some(sw), Some(oj), Some(ow)) = (
            &mut self.joints,
            &mut self.weights,
            &other.joints,
            &other.weights,
        ) {
            sj.extend_from_slice(oj);
            sw.extend_from_slice(ow);
        }
    }

    pub fn set_uniform_skin(&mut self, joint_idx: u16) {
        let n = self.positions.len();
        self.joints = Some(vec![[joint_idx, 0, 0, 0]; n]);
        self.weights = Some(vec![[1.0, 0.0, 0.0, 0.0]; n]);
    }
}

pub fn make_box(center: [f32; 3], size: [f32; 3]) -> MeshData {
    let hx = size[0] * 0.5;
    let hy = size[1] * 0.5;
    let hz = size[2] * 0.5;
    let cx = center[0];
    let cy = center[1];
    let cz = center[2];

    let faces: [([f32; 3], [[f32; 3]; 4]); 6] = [
        ([0.0, 0.0, 1.0], [[-hx, -hy, hz], [hx, -hy, hz], [hx, hy, hz], [-hx, hy, hz]]),
        ([0.0, 0.0, -1.0], [[hx, -hy, -hz], [-hx, -hy, -hz], [-hx, hy, -hz], [hx, hy, -hz]]),
        ([1.0, 0.0, 0.0], [[hx, -hy, hz], [hx, -hy, -hz], [hx, hy, -hz], [hx, hy, hz]]),
        ([-1.0, 0.0, 0.0], [[-hx, -hy, -hz], [-hx, -hy, hz], [-hx, hy, hz], [-hx, hy, -hz]]),
        ([0.0, 1.0, 0.0], [[-hx, hy, hz], [hx, hy, hz], [hx, hy, -hz], [-hx, hy, -hz]]),
        ([0.0, -1.0, 0.0], [[-hx, -hy, -hz], [hx, -hy, -hz], [hx, -hy, hz], [-hx, -hy, hz]]),
    ];

    let mut positions = Vec::with_capacity(24);
    let mut normals = Vec::with_capacity(24);
    let mut uvs = Vec::with_capacity(24);
    let mut indices = Vec::with_capacity(36);
    let quad_uv = [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]];

    for (n, corners) in faces {
        let base = positions.len() as u32;
        for (i, c) in corners.iter().enumerate() {
            positions.push([cx + c[0], cy + c[1], cz + c[2]]);
            normals.push(n);
            uvs.push(quad_uv[i]);
        }
        indices.extend_from_slice(&[base, base + 1, base + 2, base, base + 2, base + 3]);
    }
    MeshData { positions, normals, uvs, indices, joints: None, weights: None }
}

pub fn make_plane(center: [f32; 3], width: f32, depth: f32) -> MeshData {
    let hx = width * 0.5;
    let hz = depth * 0.5;
    let cx = center[0];
    let cy = center[1];
    let cz = center[2];
    MeshData {
        positions: vec![
            [cx - hx, cy, cz + hz],
            [cx + hx, cy, cz + hz],
            [cx + hx, cy, cz - hz],
            [cx - hx, cy, cz - hz],
        ],
        normals: vec![[0.0, 1.0, 0.0]; 4],
        uvs: vec![[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]],
        indices: vec![0, 1, 2, 0, 2, 3],
        joints: None,
        weights: None,
    }
}

pub fn make_cylinder(center: [f32; 3], radius: f32, height: f32, segs: usize) -> MeshData {
    let hy = height * 0.5;
    let mut positions = Vec::new();
    let mut normals = Vec::new();
    let mut uvs = Vec::new();
    let mut indices = Vec::new();

    for i in 0..=segs {
        let u = i as f32 / segs as f32;
        let ang = u * 2.0 * PI;
        let (s, c) = ang.sin_cos();
        let nx = c;
        let nz = s;
        positions.push([center[0] + radius * c, center[1] - hy, center[2] + radius * s]);
        normals.push([nx, 0.0, nz]);
        uvs.push([u, 0.0]);
        positions.push([center[0] + radius * c, center[1] + hy, center[2] + radius * s]);
        normals.push([nx, 0.0, nz]);
        uvs.push([u, 1.0]);
    }
    for i in 0..segs {
        let b = (i * 2) as u32;
        indices.extend_from_slice(&[b, b + 2, b + 3, b, b + 3, b + 1]);
    }

    // Top and bottom caps
    for (y_off, ny, flip) in [(hy, 1.0, false), (-hy, -1.0, true)] {
        let cap_center = positions.len() as u32;
        positions.push([center[0], center[1] + y_off, center[2]]);
        normals.push([0.0, ny, 0.0]);
        uvs.push([0.5, 0.5]);
        let ring_start = positions.len() as u32;
        for i in 0..=segs {
            let ang = (i as f32 / segs as f32) * 2.0 * PI;
            let (s, c) = ang.sin_cos();
            positions.push([center[0] + radius * c, center[1] + y_off, center[2] + radius * s]);
            normals.push([0.0, ny, 0.0]);
            uvs.push([0.5 + 0.5 * c, 0.5 + 0.5 * s]);
        }
        for i in 0..segs as u32 {
            if flip {
                indices.extend_from_slice(&[cap_center, ring_start + i, ring_start + i + 1]);
            } else {
                indices.extend_from_slice(&[cap_center, ring_start + i + 1, ring_start + i]);
            }
        }
    }

    MeshData { positions, normals, uvs, indices, joints: None, weights: None }
}

pub fn make_uv_sphere(center: [f32; 3], radius: f32, rings: usize, segs: usize) -> MeshData {
    let mut positions = Vec::new();
    let mut normals = Vec::new();
    let mut uvs = Vec::new();
    let mut indices = Vec::new();

    for r in 0..=rings {
        let v = r as f32 / rings as f32;
        let phi = v * PI;
        let (sp, cp) = phi.sin_cos();
        for s in 0..=segs {
            let u = s as f32 / segs as f32;
            let theta = u * 2.0 * PI;
            let (st, ct) = theta.sin_cos();
            let nx = sp * ct;
            let ny = cp;
            let nz = sp * st;
            positions.push([center[0] + radius * nx, center[1] + radius * ny, center[2] + radius * nz]);
            normals.push([nx, ny, nz]);
            uvs.push([u, v]);
        }
    }
    let stride = (segs + 1) as u32;
    for r in 0..rings as u32 {
        for s in 0..segs as u32 {
            let a = r * stride + s;
            let b = a + stride;
            indices.extend_from_slice(&[a, b, a + 1, a + 1, b, b + 1]);
        }
    }
    MeshData { positions, normals, uvs, indices, joints: None, weights: None }
}

pub fn make_torus(center: [f32; 3], major_r: f32, minor_r: f32, major_segs: usize, minor_segs: usize) -> MeshData {
    let mut positions = Vec::new();
    let mut normals = Vec::new();
    let mut uvs = Vec::new();
    let mut indices = Vec::new();

    for i in 0..=major_segs {
        let u = i as f32 / major_segs as f32;
        let phi = u * 2.0 * PI;
        let (sp, cp) = phi.sin_cos();
        for j in 0..=minor_segs {
            let v = j as f32 / minor_segs as f32;
            let theta = v * 2.0 * PI;
            let (st, ct) = theta.sin_cos();
            let r = major_r + minor_r * ct;
            let x = r * cp;
            let y = minor_r * st;
            let z = r * sp;
            let nx = ct * cp;
            let ny = st;
            let nz = ct * sp;
            positions.push([center[0] + x, center[1] + y, center[2] + z]);
            normals.push([nx, ny, nz]);
            uvs.push([u, v]);
        }
    }
    let stride = (minor_segs + 1) as u32;
    for i in 0..major_segs as u32 {
        for j in 0..minor_segs as u32 {
            let a = i * stride + j;
            let b = a + stride;
            indices.extend_from_slice(&[a, b, a + 1, a + 1, b, b + 1]);
        }
    }
    MeshData { positions, normals, uvs, indices, joints: None, weights: None }
}

pub fn decimate_mesh_ratio(mesh: &MeshData, ratio: f32) -> MeshData {
    if ratio >= 0.99 || mesh.indices.len() <= 12 {
        return mesh.clone();
    }
    let mut mn = [f32::INFINITY; 3];
    let mut mx = [f32::NEG_INFINITY; 3];
    for p in &mesh.positions {
        for i in 0..3 {
            if p[i] < mn[i] { mn[i] = p[i]; }
            if p[i] > mx[i] { mx[i] = p[i]; }
        }
    }
    let span = [
        (mx[0] - mn[0]).max(1e-4),
        (mx[1] - mn[1]).max(1e-4),
        (mx[2] - mn[2]).max(1e-4),
    ];
    let target_verts = ((mesh.positions.len() as f32) * ratio).max(4.0);
    let bins = target_verts.cbrt().max(2.0).ceil();

    let mut cell_map: HashMap<(i32, i32, i32), u32> = HashMap::new();
    let mut accum_pos: Vec<[f32; 3]> = Vec::new();
    let mut accum_norm: Vec<[f32; 3]> = Vec::new();
    let mut accum_uv: Vec<[f32; 2]> = Vec::new();
    let mut counts: Vec<f32> = Vec::new();
    let mut vert_remap: Vec<u32> = Vec::with_capacity(mesh.positions.len());

    for (idx, p) in mesh.positions.iter().enumerate() {
        let kx = (((p[0] - mn[0]) / span[0]) * bins).floor() as i32;
        let ky = (((p[1] - mn[1]) / span[1]) * bins).floor() as i32;
        let kz = (((p[2] - mn[2]) / span[2]) * bins).floor() as i32;
        let key = (kx, ky, kz);
        let new_id = if let Some(&id) = cell_map.get(&key) {
            id
        } else {
            let id = accum_pos.len() as u32;
            cell_map.insert(key, id);
            accum_pos.push([0.0; 3]);
            accum_norm.push([0.0; 3]);
            accum_uv.push([0.0; 2]);
            counts.push(0.0);
            id
        };
        let u = new_id as usize;
        accum_pos[u][0] += p[0];
        accum_pos[u][1] += p[1];
        accum_pos[u][2] += p[2];
        if let Some(n) = mesh.normals.get(idx) {
            accum_norm[u][0] += n[0];
            accum_norm[u][1] += n[1];
            accum_norm[u][2] += n[2];
        }
        if let Some(uv) = mesh.uvs.get(idx) {
            accum_uv[u][0] += uv[0];
            accum_uv[u][1] += uv[1];
        }
        counts[u] += 1.0;
        vert_remap.push(new_id);
    }

    for i in 0..accum_pos.len() {
        let c = counts[i].max(1.0);
        accum_pos[i] = [accum_pos[i][0] / c, accum_pos[i][1] / c, accum_pos[i][2] / c];
        let nl = (accum_norm[i][0] * accum_norm[i][0]
            + accum_norm[i][1] * accum_norm[i][1]
            + accum_norm[i][2] * accum_norm[i][2])
            .sqrt()
            .max(1e-6);
        accum_norm[i] = [accum_norm[i][0] / nl, accum_norm[i][1] / nl, accum_norm[i][2] / nl];
        accum_uv[i] = [accum_uv[i][0] / c, accum_uv[i][1] / c];
    }

    let mut new_indices = Vec::new();
    for tri in mesh.indices.chunks_exact(3) {
        let a = vert_remap[tri[0] as usize];
        let b = vert_remap[tri[1] as usize];
        let c = vert_remap[tri[2] as usize];
        if a != b && b != c && a != c {
            new_indices.extend_from_slice(&[a, b, c]);
        }
    }

    if new_indices.is_empty() {
        return mesh.clone();
    }

    MeshData {
        positions: accum_pos,
        normals: accum_norm,
        uvs: accum_uv,
        indices: new_indices,
        joints: None,
        weights: None,
    }
}
