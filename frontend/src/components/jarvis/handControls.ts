type Point = { x: number; y: number };
type Pose = 'explode' | 'assemble';
export type HandAction =
  | { type: 'rotate'; dx: number; dy: number }
  | { type: 'zoom'; factor: number }
  | { type: Pose | 'wave' | 'idle' };

export function clampZoom(value: number) {
  return Math.max(0.5, Math.min(3, value));
}

export function createHandControls() {
  let grip: Point | null = null;
  let span = 0;
  let releaseUntil = 0;
  let pose: Pose | null = null;
  let poseSince = 0;
  let origin = 0;
  let waveSince = 0;
  let fired = false;
  let cooldown = 0;
  let previousTime = -Infinity;

  return (hands: Point[][], now: number, aspect: number): HandAction => {
    const idle = { type: 'idle' } as const;
    if (!hands.length || now - previousTime > 250) {
      grip = null;
      span = 0;
      pose = null;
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
      pose = null;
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
      pose = null;
      releaseUntil = now + 220;
      const dx = grip ? a.x - grip.x : 0;
      const dy = grip ? a.y - grip.y : 0;
      if (Math.hypot(dx, dy) < 0.006 && grip) return { type: 'rotate', dx: 0, dy: 0 };
      grip = a;
      if (Math.hypot(dx, dy) > 0.18) return idle;
      return { type: 'rotate', dx: -dx * 5, dy: dy * 3.8 };
    }
    grip = null;
    if (now < releaseUntil) return idle;
    const lm = hands[0];
    const extended = [8, 12, 16, 20].filter(
      (tip) => distance(lm[0], lm[tip]) > distance(lm[0], lm[tip - 2]) * 1.12,
    ).length;
    const next = extended === 4 ? 'explode' : extended === 0 ? 'assemble' : null;
    if (pose !== next) {
      pose = next;
      poseSince = now;
      origin = lm[0].x;
      waveSince = now;
      fired = false;
    }
    if (!pose) return idle;
    if (now - waveSince > 450 || now < cooldown) {
      origin = lm[0].x;
      waveSince = now;
    }
    const wave = pose === 'explode' && Math.abs(lm[0].x - origin) > 0.22;
    if (now < cooldown || (!wave && (fired || now - poseSince < 450))) return idle;
    fired = true;
    cooldown = now + 1400;
    return { type: wave ? 'wave' : pose };
  };
}
