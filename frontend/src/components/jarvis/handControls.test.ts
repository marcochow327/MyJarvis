import { describe, expect, it } from 'vitest';
import { clampZoom, createHandControls } from './handControls';

function hand(x: number, pose: 'pinch' | 'open' | 'fist' = 'pinch') {
  const points = Array.from({ length: 21 }, () => ({ x, y: 0.5 }));
  points[0].y = 0.7;
  for (const tip of [8, 12, 16, 20]) points[tip].y = pose === 'fist' ? 0.6 : 0.3;
  points[4] = pose === 'pinch' ? { x, y: 0.3 } : { x: x + 0.15, y: 0.5 };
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

  it('distinguishes a wave from a held palm and fires a held pose only once', () => {
    const read = createHandControls();
    const palm = hand(0.2, 'open');
    read([palm], 0, 1);
    expect(read([hand(0.6, 'open')], 150, 1)).toEqual({ type: 'wave' });
    const hold = createHandControls();
    const actions = Array.from({ length: 24 }, (_, i) => hold([palm], i * 100, 1).type);
    expect(actions.filter((action) => action !== 'idle')).toEqual(['explode']);
    const fist = hand(0.2, 'fist');
    hold([fist], 2400, 1);
    hold([fist], 2600, 1);
    expect(hold([fist], 2850, 1)).toEqual({ type: 'assemble' });
  });
});
