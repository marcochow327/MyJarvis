import { describe, expect, it } from 'vitest';
import { clampZoom, createHandControls } from './handControls';

function hand(x: number, pose: 'pinch' | 'open' | 'fist' = 'pinch', y = 0.5) {
  const points = Array.from({ length: 21 }, () => ({ x, y }));
  points[0].y = y + 0.2;
  for (const tip of [8, 12, 16, 20]) points[tip].y = pose === 'fist' ? y + 0.1 : y - 0.2;
  points[4] = pose === 'pinch' ? { x, y: y - 0.2 } : { x: x + 0.15, y };
  return points;
}

function handOpenness(x: number, openness: number, y = 0.5) {
  const points = Array.from({ length: 21 }, () => ({ x, y }));
  points[0].y = y + 0.2;
  // mcp/pip at y, tip moves from y+0.02 (fist) to y-0.16 (open)
  for (const tip of [8, 12, 16, 20]) {
    points[tip - 2].y = y;
    points[tip].y = y + 0.02 - openness * 0.18;
  }
  points[4] = { x: x + 0.15, y };
  return points;
}

describe('hand controls', () => {
  it('zooms in either hand order and re-anchors after tracking loss', () => {
    const read = createHandControls();
    expect(read([hand(0.3), hand(0.7)], 0, 1)).toEqual({ type: 'zoom', factor: 1 });
    expect(read([hand(0.74), hand(0.26)], 60, 1)).toMatchObject({ factor: expect.closeTo(1.2) });
    expect(read([hand(0.3), hand(0.7)], 120, 1)).toMatchObject({ factor: expect.closeTo(1 / 1.2) });
    read([], 180, 1);
    expect(read([hand(0.4), hand(0.6)], 240, 1)).toEqual({ type: 'zoom', factor: 1 });
    expect(clampZoom(3.2)).toBe(3);
    expect(clampZoom(0.2)).toBe(0.5);
  });

  it('filters jitter and does not rotate while a second hand prepares to pinch', () => {
    const read = createHandControls();
    read([hand(0.3)], 0, 1);
    expect(read([hand(0.302)], 60, 1)).toMatchObject({ dx: 0 });
    expect(read([hand(0.35)], 120, 1)).toMatchObject({ dx: expect.closeTo(-0.25) });
    expect(read([hand(0.4), hand(0.7, 'open')], 180, 1)).toEqual({ type: 'idle' });
  });

  it('keeps a relaxed pinch engaged but starts fresh after a tracking gap', () => {
    const read = createHandControls();
    read([hand(0.5)], 0, 1);
    const relaxed = hand(0.45);
    relaxed[4].y += 0.08;
    expect(read([relaxed], 60, 1)).toMatchObject({ dx: expect.closeTo(0.25) });
    expect(read([relaxed], 400, 1)).toEqual({ type: 'idle' });
    expect(read([hand(0.55)], 460, 1)).toEqual({ type: 'rotate', dx: expect.closeTo(0), dy: 0 });
  });

  it('emits continuous explode_level on slow open-close transition and ignores fast snaps', () => {
    const slow = createHandControls();
    const levels: number[] = [];
    for (let i = 0; i <= 10; i++) {
      const act = slow([handOpenness(0.5, 1 - i * 0.1)], i * 100, 1);
      if (act.type === 'explode_level') levels.push(act.value);
    }
    expect(levels.length).toBeGreaterThanOrEqual(3);
    expect(levels.some((v) => v > 0.05 && v < 0.95)).toBe(true);

    // Fast snap from fist to open palm in 50ms must be ignored
    const fast = createHandControls();
    fast([handOpenness(0.5, 0)], 0, 1);
    expect(fast([handOpenness(0.5, 1)], 50, 1)).toEqual({ type: 'idle' });
  });

  it('emits inertial spin when open palm swipes left, right, up, or down', () => {
    const read = createHandControls();
    read([hand(0.5, 'open', 0.5)], 0, 1);
    const swipeLeft = read([hand(0.42, 'open', 0.5)], 50, 1);
    expect(swipeLeft.type).toBe('spin');
    if (swipeLeft.type === 'spin') expect(swipeLeft.vx).toBeGreaterThan(0);

    const swipeUp = read([hand(0.42, 'open', 0.42)], 100, 1);
    expect(swipeUp.type).toBe('spin');
    if (swipeUp.type === 'spin') expect(swipeUp.vy).toBeLessThan(0);
  });
});
