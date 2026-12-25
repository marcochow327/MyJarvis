use std::fs;
use std::path::Path;

fn crc32(data: &[u8]) -> u32 {
    let mut crc = 0xFFFF_FFFFu32;
    for &b in data {
        crc ^= b as u32;
        for _ in 0..8 {
            let mask = (crc & 1).wrapping_neg();
            crc = (crc >> 1) ^ (0xEDB8_8320 & mask);
        }
    }
    !crc
}

fn adler32(data: &[u8]) -> u32 {
    let mut s1 = 1u32;
    let mut s2 = 0u32;
    for &b in data {
        s1 = (s1 + b as u32) % 65521;
        s2 = (s2 + s1) % 65521;
    }
    (s2 << 16) | s1
}

fn push_chunk(out: &mut Vec<u8>, tag: &[u8; 4], payload: &[u8]) {
    out.extend_from_slice(&(payload.len() as u32).to_be_bytes());
    out.extend_from_slice(tag);
    out.extend_from_slice(payload);
    let mut crc_buf = Vec::with_capacity(4 + payload.len());
    crc_buf.extend_from_slice(tag);
    crc_buf.extend_from_slice(payload);
    out.extend_from_slice(&crc32(&crc_buf).to_be_bytes());
}

pub fn write_rgba_png(path: &Path, width: u32, height: u32, rgba: &[u8]) -> Result<(), String> {
    let mut raw_scanlines = Vec::with_capacity((width as usize * 4 + 1) * height as usize);
    let row_bytes = width as usize * 4;
    for y in 0..height as usize {
        raw_scanlines.push(0); // filter None
        raw_scanlines.extend_from_slice(&rgba[y * row_bytes..(y + 1) * row_bytes]);
    }

    // Zlib stored DEFLATE stream (valid, zero external deps)
    let mut zlib = Vec::with_capacity(raw_scanlines.len() + 64);
    zlib.push(0x78);
    zlib.push(0x01);
    let mut pos = 0usize;
    while pos < raw_scanlines.len() {
        let chunk_len = (raw_scanlines.len() - pos).min(65535);
        let is_last = pos + chunk_len >= raw_scanlines.len();
        zlib.push(if is_last { 0x01 } else { 0x00 });
        let len16 = chunk_len as u16;
        zlib.extend_from_slice(&len16.to_le_bytes());
        zlib.extend_from_slice(&(!len16).to_le_bytes());
        zlib.extend_from_slice(&raw_scanlines[pos..pos + chunk_len]);
        pos += chunk_len;
    }
    zlib.extend_from_slice(&adler32(&raw_scanlines).to_be_bytes());

    let mut png = Vec::with_capacity(zlib.len() + 64);
    png.extend_from_slice(&[137, 80, 78, 71, 13, 10, 26, 10]);

    let mut ihdr = Vec::with_capacity(13);
    ihdr.extend_from_slice(&width.to_be_bytes());
    ihdr.extend_from_slice(&height.to_be_bytes());
    ihdr.push(8); // bit depth
    ihdr.push(6); // RGBA
    ihdr.push(0); // compression
    ihdr.push(0); // filter
    ihdr.push(0); // interlace
    push_chunk(&mut png, b"IHDR", &ihdr);
    push_chunk(&mut png, b"IDAT", &zlib);
    push_chunk(&mut png, b"IEND", &[]);

    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|e| e.to_string())?;
    }
    fs::write(path, png).map_err(|e| e.to_string())
}

pub fn render_minimap_png(
    path: &Path,
    max_x: f32,
    max_z: f32,
    ground_rgb: [f32; 3],
    block_rgb: [f32; 3],
    accent_rgb: [f32; 3],
    zones: &[(f32, f32, f32, f32)],
    props: &[(f32, f32)],
) -> Result<(), String> {
    let w = 256u32;
    let h = 256u32;
    let mut buf = vec![0u8; (w * h * 4) as usize];
    let bg = [
        (ground_rgb[0] * 255.0) as u8,
        (ground_rgb[1] * 255.0) as u8,
        (ground_rgb[2] * 255.0) as u8,
    ];
    let blk = [
        (block_rgb[0] * 255.0) as u8,
        (block_rgb[1] * 255.0) as u8,
        (block_rgb[2] * 255.0) as u8,
    ];
    let acc = [
        (accent_rgb[0] * 255.0) as u8,
        (accent_rgb[1] * 255.0) as u8,
        (accent_rgb[2] * 255.0) as u8,
    ];

    for py in 0..h {
        for px in 0..w {
            let wx = (px as f32 / w as f32) * max_x;
            let wz = (py as f32 / h as f32) * max_z;
            let mut rgb = bg;
            for &(zx, zz, zw, zd) in zones {
                if (wx - zx).abs() <= zw * 0.5 && (wz - zz).abs() <= zd * 0.5 {
                    rgb = blk;
                }
            }
            for &(prx, prz) in props {
                let d2 = (wx - prx) * (wx - prx) + (wz - prz) * (wz - prz);
                if d2 <= 0.64 {
                    rgb = acc;
                }
            }
            let idx = ((py * w + px) * 4) as usize;
            buf[idx] = rgb[0];
            buf[idx + 1] = rgb[1];
            buf[idx + 2] = rgb[2];
            buf[idx + 3] = 255;
        }
    }
    write_rgba_png(path, w, h, &buf)
}

pub fn render_eyelevel_png(
    path: &Path,
    ground_rgb: [f32; 3],
    block_rgb: [f32; 3],
    mood: &str,
) -> Result<(), String> {
    let w = 256u32;
    let h = 256u32;
    let mut buf = vec![0u8; (w * h * 4) as usize];
    let sky_top = match mood {
        "night" => [10.0, 14.0, 28.0],
        "dusk" => [110.0, 58.0, 82.0],
        "overcast" => [120.0, 128.0, 136.0],
        _ => [95.0, 155.0, 225.0],
    };
    let sky_bot = match mood {
        "night" => [22.0, 30.0, 52.0],
        "dusk" => [215.0, 125.0, 85.0],
        "overcast" => [170.0, 176.0, 182.0],
        _ => [185.0, 215.0, 240.0],
    };

    for py in 0..h {
        let v = py as f32 / h as f32;
        for px in 0..w {
            let rgb = if v < 0.52 {
                let t = v / 0.52;
                [
                    (sky_top[0] * (1.0 - t) + sky_bot[0] * t) as u8,
                    (sky_top[1] * (1.0 - t) + sky_bot[1] * t) as u8,
                    (sky_top[2] * (1.0 - t) + sky_bot[2] * t) as u8,
                ]
            } else if py > 95 && py < 155 && ((px > 48 && px < 92) || (px > 164 && px < 208)) {
                [
                    (block_rgb[0] * 255.0) as u8,
                    (block_rgb[1] * 255.0) as u8,
                    (block_rgb[2] * 255.0) as u8,
                ]
            } else {
                [
                    (ground_rgb[0] * 255.0) as u8,
                    (ground_rgb[1] * 255.0) as u8,
                    (ground_rgb[2] * 255.0) as u8,
                ]
            };
            let idx = ((py * w + px) * 4) as usize;
            buf[idx] = rgb[0];
            buf[idx + 1] = rgb[1];
            buf[idx + 2] = rgb[2];
            buf[idx + 3] = 255;
        }
    }
    write_rgba_png(path, w, h, &buf)
}
