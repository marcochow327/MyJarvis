export function drawFuturisticSpaceBackdrop(
  ctx: CanvasRenderingContext2D,
  width: number,
  height: number,
  timeSec: number,
): void {
  // 1. 深空藍黑漸層底色
  const bgGrad = ctx.createLinearGradient(0, 0, 0, height);
  bgGrad.addColorStop(0, '#020612');
  bgGrad.addColorStop(0.58, '#04152d');
  bgGrad.addColorStop(1, '#020916');
  ctx.fillStyle = bgGrad;
  ctx.fillRect(0, 0, width, height);

  const horizonY = height * 0.62;
  const cx = width * 0.5;

  // 2. 地平線全息青色柔光
  const glow = ctx.createRadialGradient(cx, horizonY, 4, cx, horizonY, width * 0.55);
  glow.addColorStop(0, 'rgba(34, 211, 238, 0.24)');
  glow.addColorStop(0.5, 'rgba(6, 182, 212, 0.08)');
  glow.addColorStop(1, 'rgba(2, 6, 18, 0)');
  ctx.fillStyle = glow;
  ctx.fillRect(0, 0, width, height);

  // 3. 透視全息地板網格
  ctx.save();
  ctx.strokeStyle = 'rgba(34, 211, 238, 0.20)';
  ctx.lineWidth = 1;
  for (let i = 1; i <= 7; i++) {
    const t = i / 7;
    const y = horizonY + t * t * (height - horizonY);
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(width, y);
    ctx.stroke();
  }
  for (let j = -6; j <= 6; j++) {
    const xBottom = cx + j * (width * 0.14);
    const xTop = cx + j * (width * 0.03);
    ctx.beginPath();
    ctx.moveTo(xTop, horizonY);
    ctx.lineTo(xBottom, height);
    ctx.stroke();
  }

  // 4. 背後同心全息雷達環
  const ringY = height * 0.44;
  const r1 = Math.min(width, height) * 0.34;
  const r2 = Math.min(width, height) * 0.44;
  ctx.strokeStyle = 'rgba(34, 211, 238, 0.22)';
  ctx.lineWidth = 1.25;
  ctx.beginPath();
  ctx.arc(cx, ringY, r1, timeSec * 0.35, timeSec * 0.35 + Math.PI * 1.45);
  ctx.stroke();

  ctx.strokeStyle = 'rgba(56, 189, 248, 0.16)';
  ctx.beginPath();
  ctx.arc(cx, ringY, r2, -timeSec * 0.25, -timeSec * 0.25 + Math.PI * 1.25);
  ctx.stroke();

  // 5. 40 粒全息星塵（無每幀陣列配置）
  for (let i = 0; i < 40; i++) {
    const px = (((i * 73 + 19) % 100) / 100) * width;
    const py = ((((i * 41 + 7) % 100) / 100) * 0.72 + ((Math.sin(timeSec * 0.4 + i) + 1) * 0.015)) * height;
    const alpha = 0.22 + 0.35 * (0.5 + 0.5 * Math.sin(timeSec * 1.6 + i * 1.3));
    ctx.fillStyle = `rgba(165, 243, 252, ${alpha.toFixed(2)})`;
    ctx.fillRect(px, py, 1.5, 1.5);
  }
  ctx.restore();

  // 6. 邊緣暗角以突顯人物與手部輪廓
  const vig = ctx.createRadialGradient(cx, height * 0.48, width * 0.22, cx, height * 0.48, width * 0.72);
  vig.addColorStop(0, 'rgba(0, 0, 0, 0)');
  vig.addColorStop(1, 'rgba(2, 6, 18, 0.52)');
  ctx.fillStyle = vig;
  ctx.fillRect(0, 0, width, height);
}
