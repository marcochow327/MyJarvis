export function drawFuturisticSpaceBackdrop(
  ctx: CanvasRenderingContext2D,
  width: number,
  height: number,
  timeSec: number,
): void {
  // 1. 深空藍黑漸層底色
  const bgGrad = ctx.createLinearGradient(0, 0, 0, height);
  bgGrad.addColorStop(0, '#020612');
  bgGrad.addColorStop(0.55, '#041733');
  bgGrad.addColorStop(1, '#020916');
  ctx.fillStyle = bgGrad;
  ctx.fillRect(0, 0, width, height);

  const horizonY = height * 0.62;
  const cx = width * 0.5;
  const pulse = 0.22 + 0.08 * Math.sin(timeSec * 1.4);

  // 2. 脈動地平線全息青色柔光
  const glow = ctx.createRadialGradient(cx, horizonY, 4, cx, horizonY, width * 0.58);
  glow.addColorStop(0, `rgba(34, 211, 238, ${pulse.toFixed(3)})`);
  glow.addColorStop(0.45, 'rgba(6, 182, 212, 0.10)');
  glow.addColorStop(1, 'rgba(2, 6, 18, 0)');
  ctx.fillStyle = glow;
  ctx.fillRect(0, 0, width, height);

  ctx.save();

  // 3. 動態向前流動的透視全息地板網格
  const scroll = (timeSec * 0.65) % 1;
  for (let i = 0; i < 8; i++) {
    const t = (i + scroll) / 8;
    const y = horizonY + t * t * (height - horizonY);
    ctx.strokeStyle = `rgba(34, 211, 238, ${(0.08 + t * 0.22).toFixed(3)})`;
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(width, y);
    ctx.stroke();
  }
  ctx.strokeStyle = 'rgba(34, 211, 238, 0.22)';
  ctx.lineWidth = 1;
  for (let j = -6; j <= 6; j++) {
    const xBottom = cx + j * (width * 0.14);
    const xTop = cx + j * (width * 0.03);
    ctx.beginPath();
    ctx.moveTo(xTop, horizonY);
    ctx.lineTo(xBottom, height);
    ctx.stroke();
  }

  // 地平線發光線
  ctx.strokeStyle = 'rgba(103, 232, 249, 0.40)';
  ctx.lineWidth = 1.4;
  ctx.beginPath();
  ctx.moveTo(0, horizonY);
  ctx.lineTo(width, horizonY);
  ctx.stroke();

  // 4. 背後反向旋轉同心全息雷達環與刻度
  const ringY = height * 0.43;
  const minDim = Math.min(width, height);
  const r1 = minDim * 0.30;
  const r2 = minDim * 0.40;
  const r3 = minDim * 0.49;

  ctx.strokeStyle = 'rgba(34, 211, 238, 0.26)';
  ctx.lineWidth = 1.4;
  ctx.setLineDash([12, 8]);
  ctx.beginPath();
  ctx.arc(cx, ringY, r1, timeSec * 0.45, timeSec * 0.45 + Math.PI * 1.55);
  ctx.stroke();

  ctx.strokeStyle = 'rgba(56, 189, 248, 0.20)';
  ctx.lineWidth = 1.2;
  ctx.setLineDash([6, 10]);
  ctx.beginPath();
  ctx.arc(cx, ringY, r2, -timeSec * 0.32, -timeSec * 0.32 + Math.PI * 1.35);
  ctx.stroke();

  ctx.setLineDash([]);
  ctx.strokeStyle = 'rgba(165, 243, 252, 0.14)';
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.arc(cx, ringY, r3, timeSec * 0.18, timeSec * 0.18 + Math.PI * 1.15);
  ctx.stroke();

  // 5. 48 粒上升漂浮的全息能量微塵
  for (let i = 0; i < 48; i++) {
    const px = (((i * 73 + 19) % 100) / 100) * width + Math.sin(timeSec * 0.7 + i) * 4;
    const basePy = ((i * 41 + 7) % 100) / 100;
    const py = ((basePy - timeSec * (0.04 + (i % 4) * 0.015)) % 1 + 1) % 1 * height * 0.88;
    const alpha = 0.20 + 0.45 * (0.5 + 0.5 * Math.sin(timeSec * 2.1 + i * 1.3));
    const sz = i % 5 === 0 ? 2 : 1.4;
    ctx.fillStyle = `rgba(165, 243, 252, ${alpha.toFixed(2)})`;
    ctx.fillRect(px, py, sz, sz);
  }

  // 6. 緩慢掃描的全息光帶
  const scanY = ((timeSec * 0.22) % 1) * height;
  const scanGrad = ctx.createLinearGradient(0, scanY - 14, 0, scanY + 14);
  scanGrad.addColorStop(0, 'rgba(34, 211, 238, 0)');
  scanGrad.addColorStop(0.5, 'rgba(34, 211, 238, 0.10)');
  scanGrad.addColorStop(1, 'rgba(34, 211, 238, 0)');
  ctx.fillStyle = scanGrad;
  ctx.fillRect(0, scanY - 14, width, 28);

  ctx.restore();

  // 7. 邊緣暗角以突顯人物與手部輪廓
  const vig = ctx.createRadialGradient(cx, height * 0.46, width * 0.22, cx, height * 0.46, width * 0.72);
  vig.addColorStop(0, 'rgba(0, 0, 0, 0)');
  vig.addColorStop(1, 'rgba(2, 6, 18, 0.55)');
  ctx.fillStyle = vig;
  ctx.fillRect(0, 0, width, height);
}
