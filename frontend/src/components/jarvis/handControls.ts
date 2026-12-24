type Point = { x: number; y: number };
export type HandAction =
  | { type: 'rotate'; dx: number; dy: number }
  | { type: 'zoom'; factor: number }
  | { type: 'explode_level'; value: number }
  | { type: 'spin'; vx: number; vy: number }
  | { type: 'idle' };

export function clampZoom(value: number) {
  return Math.max(0.5, Math.min(3, value));
}

export function createHandControls() {
  let grip: Point | null = null;
  let span = 0;
  let releaseUntil = 0;
  let previousTime = -Infinity;

  let prevOpenness: number | null = null;
  let smoothedOpenness = 0;
  let prevPalm: Point | null = null;
  let slowAccumMs = 0;
  let holdQuietMs = 0;
  let morphActive = false;

  const resetMorph = () => {
    prevOpenness = null;
    prevPalm = null;
    slowAccumMs = 0;
    holdQuietMs = 0;
    morphActive = false;
  };

  return (hands: Point[][], now: number, aspect: number): HandAction => {
    const idle = { type: 'idle' } as const;
    const dtMs = now - previousTime;
    if (!hands.length || dtMs > 250) {
      grip = null;
      span = 0;
      resetMorph();
    }
    previousTime = now;
    if (!hands.length) return idle;

    const distance = (a: Point, b: Point) => Math.hypot((a.x - b.x) * aspect, a.y - b.y);
    const pinches = hands.map((lm) => {
      const palm = Math.max(distance(lm[0], lm[9]), distance(lm[5], lm[17]));
      const held = hands.length === 2 ? span > 0 : !!grip;
      if (palm < 0.04 || distance(lm[4], lm[8]) > palm * (held ? 0.5 : 0.32)) return null;
      return { x: (lm[4].x + lm[8].x) / 2, y: (lm[4].y + lm[8].y) / 2 };
    });
    const [a, b] = pinches;
    if (hands.length === 2) {
      grip = null;
      resetMorph();
      releaseUntil = now + 220;
      const next = a && b ? distance(a, b) : 0;
      if (next < 0.08) {
        span = 0;
        return idle;
      }
      const ratio = span ? next / span : 1;
      if (Math.abs(ratio - 1) < 0.018 && span) return { type: 'zoom', factor: 1 };
      span = next;
      return { type: 'zoom', factor: Math.max(0.82, Math.min(1.22, ratio)) };
    }
    span = 0;
    if (a) {
      resetMorph();
      releaseUntil = now + 220;
      const dx = grip ? a.x - grip.x : 0;
      const dy = grip ? a.y - grip.y : 0;
      if (Math.hypot(dx, dy) < 0.006 && grip) return { type: 'rotate', dx: 0, dy: 0 };
      grip = a;
      if (Math.hypot(dx, dy) > 0.18) return idle;
      return { type: 'rotate', dx: -dx * 5, dy: dy * 3.8 };
    }
    grip = null;
    if (now < releaseUntil) {
      resetMorph();
      return idle;
    }

    const lm = hands[0];
    let openSum = 0;
    for (const tip of [8, 12, 16, 20]) {
      const base = Math.max(0.01, distance(lm[0], lm[tip - 2]));
      const ratio = distance(lm[0], lm[tip]) / base;
      openSum += Math.max(0, Math.min(1, (ratio - 1.0) / 0.55));
    }
    const rawOpenness = openSum / 4;
    const palm = lm[9];
    const dtSec = Math.max(0.016, Math.min(0.25, (dtMs > 0 && dtMs <= 250 ? dtMs : 50) / 1000));

    const dx = prevPalm ? palm.x - prevPalm.x : 0;
    const dy = prevPalm ? palm.y - prevPalm.y : 0;
    const moveSpeed = prevPalm ? Math.hypot(dx * aspect, dy) / dtSec : 0;
    const openRate = prevOpenness !== null ? Math.abs(rawOpenness - prevOpenness) / dtSec : 0;

    prevPalm = { x: palm.x, y: palm.y };
    prevOpenness = rawOpenness;

    // 1. 攤開手向左／右／上／下撥：推動球體慣性旋轉
    if (rawOpenness >= 0.65 && moveSpeed >= 0.48 && Math.hypot(dx, dy) <= 0.35) {
      morphActive = false;
      slowAccumMs = 0;
      holdQuietMs = 0;
      const vx = Math.max(-8, Math.min(8, (-dx / dtSec) * 3.2));
      const vy = Math.max(-6, Math.min(6, (dy / dtSec) * 2.4));
      return { type: 'spin', vx, vy };
    }

    // 2. 快速張合或大幅移動：不計入分解控制
    if (openRate > 1.8 || moveSpeed > 0.55) {
      slowAccumMs = 0;
      morphActive = false;
      holdQuietMs = 0;
      smoothedOpenness = rawOpenness;
      return idle;
    }

    // 3. 手掌慢慢由打開到關閉（或由拳頭慢慢打開）：無段調節分解百分比 0%–100%
    if (moveSpeed <= 0.45 && openRate >= 0.08 && openRate <= 1.8) {
      slowAccumMs += dtSec * 1000;
      holdQuietMs = 0;
      if (slowAccumMs >= 160) {
        morphActive = true;
      }
    } else if (morphActive) {
      if (openRate < 0.08) {
        holdQuietMs += dtSec * 1000;
        if (holdQuietMs > 450) {
          morphActive = false;
          slowAccumMs = 0;
          return idle;
        }
      }
    } else {
      smoothedOpenness = rawOpenness;
      return idle;
    }

    if (!morphActive) {
      smoothedOpenness = smoothedOpenness * 0.6 + rawOpenness * 0.4;
      return idle;
    }

    smoothedOpenness = smoothedOpenness * 0.6 + rawOpenness * 0.4;
    const value = smoothedOpenness < 0.05 ? 0 : smoothedOpenness > 0.95 ? 1 : smoothedOpenness;
    return { type: 'explode_level', value };
  };
}
