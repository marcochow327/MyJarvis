import { useEffect, useRef } from 'react';
import type { JarvisVisualState } from './types';

interface DeckBackdropCanvasProps {
  disabled: boolean;
  visualState: JarvisVisualState;
}

const STATE_PARTICLE_RGB: Record<JarvisVisualState, string> = {
  idle: '34, 211, 238',
  listening: '52, 211, 153',
  thinking: '245, 158, 11',
  answering: '207, 250, 254',
  error: '244, 63, 94',
};

export function DeckBackdropCanvas({ disabled, visualState }: DeckBackdropCanvasProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const stateRef = useRef<JarvisVisualState>(visualState);

  useEffect(() => {
    stateRef.current = visualState;
  }, [visualState]);

  useEffect(() => {
    if (disabled) return;
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const resize = () => {
      canvas.width = window.innerWidth;
      canvas.height = window.innerHeight;
    };
    resize();
    window.addEventListener('resize', resize);

    const COUNT = 150;
    const particles = Array.from({ length: COUNT }, () => ({
      x: Math.random() * canvas.width,
      y: Math.random() * canvas.height,
      r: 0.7 + Math.random() * 1.4,
      vx: (Math.random() - 0.5) * 0.22,
      vy: -0.08 - Math.random() * 0.2,
      a: 0.14 + Math.random() * 0.32,
    }));

    let raf = 0;
    let frame = 0;
    const draw = () => {
      raf = requestAnimationFrame(draw);
      frame += 1;
      if (frame % 2 !== 0) return;

      const w = canvas.width;
      const h = canvas.height;
      ctx.clearRect(0, 0, w, h);
      const rgb = STATE_PARTICLE_RGB[stateRef.current] || '34, 211, 238';

      for (let i = 0; i < particles.length; i++) {
        const p = particles[i];
        p.x += p.vx;
        p.y += p.vy;
        if (p.y < -4) {
          p.y = h + 4;
          p.x = Math.random() * w;
        }
        if (p.x < -4) p.x = w + 4;
        if (p.x > w + 4) p.x = -4;

        ctx.fillStyle = `rgba(${rgb}, ${p.a})`;
        ctx.fillRect(p.x, p.y, p.r * 1.6, p.r * 1.6);
      }
    };
    raf = requestAnimationFrame(draw);

    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener('resize', resize);
    };
  }, [disabled]);

  if (disabled) return null;
  return (
    <canvas
      ref={canvasRef}
      aria-hidden="true"
      className="pointer-events-none fixed inset-0 z-0 opacity-80"
    />
  );
}
