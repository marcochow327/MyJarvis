import { useEffect, useRef } from 'react';
import { BarChart3 } from 'lucide-react';
import * as THREE from 'three';
import type { JarvisVisualState } from './types';

interface Viewport3DProps {
  explodeTarget: number; // 0 = 合體, 1 = 爆炸分解
  rotateDelta: { dx: number; dy: number; seq: number };
  visualState?: JarvisVisualState;
  performanceMode?: boolean;
  headerBadge?: string;
  hasDataVisual?: boolean;
  onSwitchToData?: () => void;
  onExplode?: () => void;
  onAssemble?: () => void;
  onRotateStep?: () => void;
  onResetRequest?: () => void;
}

const STATE_HEX: Record<JarvisVisualState, string> = {
  idle: '#22d3ee',
  listening: '#34d399',
  thinking: '#f59e0b',
  answering: '#cffafe',
  error: '#f43f5e',
};

export function Viewport3D({
  explodeTarget,
  rotateDelta,
  visualState = 'idle',
  performanceMode = false,
  headerBadge,
  hasDataVisual = false,
  onSwitchToData,
  onExplode,
  onAssemble,
  onRotateStep,
  onResetRequest,
}: Viewport3DProps) {
  const mountRef = useRef<HTMLDivElement | null>(null);
  const explodeRef = useRef(explodeTarget);
  const targetRotRef = useRef({ x: 0.22, y: 0.4 });
  const zoomRef = useRef(7.4);
  const stateRef = useRef<JarvisVisualState>(visualState);
  const perfRef = useRef(performanceMode);

  useEffect(() => {
    explodeRef.current = explodeTarget;
  }, [explodeTarget]);

  useEffect(() => {
    stateRef.current = visualState;
  }, [visualState]);

  useEffect(() => {
    perfRef.current = performanceMode;
  }, [performanceMode]);

  useEffect(() => {
    if (rotateDelta.seq > 0) {
      targetRotRef.current.y += rotateDelta.dx;
      targetRotRef.current.x = Math.max(-1.2, Math.min(1.2, targetRotRef.current.x + rotateDelta.dy));
    }
  }, [rotateDelta]);

  useEffect(() => {
    const el = mountRef.current;
    if (!el) return;

    const scene = new THREE.Scene();
    scene.background = new THREE.Color('#030916');

    const camera = new THREE.PerspectiveCamera(45, el.clientWidth / Math.max(1, el.clientHeight), 0.1, 100);
    camera.position.set(0, 0.75, zoomRef.current);

    const renderer = new THREE.WebGLRenderer({ antialias: !perfRef.current, alpha: false, powerPreference: 'low-power' });
    renderer.setPixelRatio(perfRef.current ? 1 : Math.min(window.devicePixelRatio, 1.5));
    renderer.setSize(el.clientWidth, el.clientHeight);
    el.innerHTML = '';
    el.appendChild(renderer.domElement);

    // 燈光
    scene.add(new THREE.AmbientLight('#7dd3fc', 0.75));
    const keyLight = new THREE.DirectionalLight('#22d3ee', 2.0);
    keyLight.position.set(5, 8, 6);
    scene.add(keyLight);
    const rimLight = new THREE.PointLight('#f59e0b', 1.5, 20);
    rimLight.position.set(-4, -2, 4);
    scene.add(rimLight);

    // 投影台網格地板
    const grid = new THREE.GridHelper(16, 24, '#0ea5e9', '#0a1628');
    grid.position.y = -2.45;
    scene.add(grid);

    // 全息投影光錐與地面光圈
    const coneMat = new THREE.MeshBasicMaterial({
      color: '#22d3ee',
      transparent: true,
      opacity: 0.08,
      side: THREE.DoubleSide,
      depthWrite: false,
    });
    const cone = new THREE.Mesh(new THREE.ConeGeometry(2.1, 2.4, 32, 1, true), coneMat);
    cone.rotation.x = Math.PI;
    cone.position.y = -1.2;
    scene.add(cone);

    const groundRingMat1 = new THREE.MeshBasicMaterial({
      color: '#22d3ee',
      transparent: true,
      opacity: 0.45,
      side: THREE.DoubleSide,
      depthWrite: false,
    });
    const groundRing1 = new THREE.Mesh(new THREE.RingGeometry(1.55, 1.66, 48), groundRingMat1);
    groundRing1.rotation.x = -Math.PI / 2;
    groundRing1.position.y = -2.42;
    scene.add(groundRing1);

    const groundRing2 = new THREE.Mesh(
      new THREE.RingGeometry(2.02, 2.09, 48),
      new THREE.MeshBasicMaterial({ color: '#22d3ee', transparent: true, opacity: 0.25, side: THREE.DoubleSide, depthWrite: false }),
    );
    groundRing2.rotation.x = -Math.PI / 2;
    groundRing2.position.y = -2.42;
    scene.add(groundRing2);

    // 多組件 Jarvis 全息核心裝配體
    const root = new THREE.Group();
    scene.add(root);

    interface PartMeta {
      mesh: THREE.Object3D;
      basePos: THREE.Vector3;
      explodeVec: THREE.Vector3;
    }
    const parts: PartMeta[] = [];

    const addPart = (mesh: THREE.Object3D, bx: number, by: number, bz: number, ex: number, ey: number, ez: number) => {
      mesh.position.set(bx, by, bz);
      root.add(mesh);
      parts.push({
        mesh,
        basePos: new THREE.Vector3(bx, by, bz),
        explodeVec: new THREE.Vector3(ex, ey, ez),
      });
    };

    const coreMat = new THREE.MeshStandardMaterial({
      color: '#38bdf8',
      emissive: '#0284c7',
      emissiveIntensity: 1.35,
      metalness: 0.25,
      roughness: 0.2,
      transparent: true,
      opacity: 0.92,
    });
    const coreMesh = new THREE.Mesh(new THREE.IcosahedronGeometry(0.8, 2), coreMat);
    addPart(coreMesh, 0, 0, 0, 0, 0, 0);

    const innerRingMat = new THREE.MeshStandardMaterial({
      color: '#22d3ee',
      emissive: '#0891b2',
      emissiveIntensity: 0.85,
      transparent: true,
      opacity: 0.78,
      metalness: 0.6,
      roughness: 0.25,
    });
    const innerRing = new THREE.Mesh(new THREE.TorusGeometry(1.32, 0.06, 14, 56), innerRingMat);
    innerRing.rotation.x = Math.PI / 3;
    addPart(innerRing, 0, 0, 0, 0, 0.85, 0);

    const outerRingMat = new THREE.MeshStandardMaterial({
      color: '#f59e0b',
      emissive: '#b45309',
      emissiveIntensity: 0.7,
      transparent: true,
      opacity: 0.72,
      metalness: 0.7,
      roughness: 0.25,
    });
    const outerRing = new THREE.Mesh(new THREE.TorusGeometry(1.88, 0.05, 14, 64), outerRingMat);
    outerRing.rotation.y = Math.PI / 4;
    addPart(outerRing, 0, 0, 0, 0, -0.85, 0);

    const finMat = new THREE.MeshStandardMaterial({ color: '#16243b', metalness: 0.82, roughness: 0.3 });
    for (let i = 0; i < 8; i++) {
      const ang = (i / 8) * Math.PI * 2;
      const fin = new THREE.Mesh(new THREE.BoxGeometry(0.24, 0.88, 0.12), finMat);
      fin.rotation.y = -ang;
      const r = 1.5;
      addPart(
        fin,
        Math.cos(ang) * r,
        0,
        Math.sin(ang) * r,
        Math.cos(ang) * 1.4,
        i % 2 === 0 ? 0.45 : -0.45,
        Math.sin(ang) * 1.4,
      );
    }

    const capMat = new THREE.MeshStandardMaterial({ color: '#1e293b', metalness: 0.7, roughness: 0.3 });
    addPart(new THREE.Mesh(new THREE.CylinderGeometry(0.5, 0.85, 0.22, 12), capMat), 0, 1.1, 0, 0, 1.3, 0);
    addPart(new THREE.Mesh(new THREE.CylinderGeometry(0.85, 0.5, 0.22, 12), capMat), 0, -1.1, 0, 0, -1.3, 0);

    let dragging = false;
    let lastX = 0;
    let lastY = 0;
    const onDown = (e: PointerEvent) => {
      dragging = true;
      lastX = e.clientX;
      lastY = e.clientY;
    };
    const onMove = (e: PointerEvent) => {
      if (!dragging) return;
      targetRotRef.current.y += (e.clientX - lastX) * 0.008;
      targetRotRef.current.x = Math.max(-1.2, Math.min(1.2, targetRotRef.current.x + (e.clientY - lastY) * 0.008));
      lastX = e.clientX;
      lastY = e.clientY;
    };
    const onUp = () => {
      dragging = false;
    };
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      zoomRef.current = Math.max(3.8, Math.min(12, zoomRef.current + e.deltaY * 0.004));
    };

    const dom = renderer.domElement;
    dom.addEventListener('pointerdown', onDown);
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
    dom.addEventListener('wheel', onWheel, { passive: false });

    const ro = new ResizeObserver(() => {
      if (!el) return;
      const w = el.clientWidth;
      const h = Math.max(1, el.clientHeight);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
    });
    ro.observe(el);

    let currentExplode = explodeRef.current;
    let raf = 0;
    let frameCount = 0;
    const tmpColor = new THREE.Color();

    const animate = () => {
      raf = requestAnimationFrame(animate);
      frameCount += 1;
      if (perfRef.current && !dragging && frameCount % 15 !== 0) return;

      const st = stateRef.current;
      tmpColor.set(STATE_HEX[st] || '#22d3ee');
      coreMat.emissive.lerp(tmpColor, 0.12);
      coneMat.color.lerp(tmpColor, 0.12);
      groundRingMat1.color.lerp(tmpColor, 0.12);
      innerRingMat.color.lerp(tmpColor, 0.12);

      const t = performance.now() * 0.001;
      const pulseSpeed = st === 'thinking' ? 5.0 : st === 'listening' ? 3.5 : 1.6;
      const pulseAmp = perfRef.current ? 0 : st === 'listening' ? 0.07 : 0.035;
      const s = 1 + Math.sin(t * pulseSpeed) * pulseAmp;
      coreMesh.scale.set(s, s, s);

      if (!perfRef.current) {
        const ringSpeed = st === 'thinking' ? 0.025 : 0.005;
        innerRing.rotation.z += ringSpeed;
        outerRing.rotation.z -= ringSpeed * 0.7;
        if (!dragging) {
          targetRotRef.current.y += st === 'thinking' ? 0.006 : 0.0018;
        }
      }

      currentExplode += (explodeRef.current - currentExplode) * 0.1;
      for (const p of parts) {
        p.mesh.position.copy(p.basePos).addScaledVector(p.explodeVec, currentExplode);
      }

      root.rotation.y += (targetRotRef.current.y - root.rotation.y) * 0.12;
      root.rotation.x += (targetRotRef.current.x - root.rotation.x) * 0.12;
      camera.position.z += (zoomRef.current - camera.position.z) * 0.12;
      renderer.render(scene, camera);
    };
    animate();

    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      dom.removeEventListener('pointerdown', onDown);
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      dom.removeEventListener('wheel', onWheel);
      renderer.dispose();
    };
  }, []);

  return (
    <div className="jarvis-chamfer jarvis-corner-ticks relative h-full w-full overflow-hidden">
      <div ref={mountRef} className="h-full w-full cursor-grab active:cursor-grabbing" />

      {/* 靜態／輕量級全息同心刻度環與掃描線 */}
      <div className="pointer-events-none absolute inset-0 flex items-center justify-center overflow-hidden">
        <svg
          viewBox="0 0 300 300"
          className={`h-72 w-72 opacity-20 ${
            performanceMode
              ? ''
              : visualState === 'thinking'
                ? 'jarvis-ring-spin-fast'
                : 'jarvis-ring-spin'
          }`}
        >
          <circle cx="150" cy="150" r="134" fill="none" stroke="rgba(var(--deck-rgb),0.55)" strokeWidth="1" strokeDasharray="4 8" />
          <circle cx="150" cy="150" r="112" fill="none" stroke="rgba(var(--deck-rgb),0.35)" strokeWidth="0.75" strokeDasharray="18 10" />
        </svg>
        {!performanceMode && (
          <div className="jarvis-scan-y absolute inset-x-0 top-0 h-16 bg-gradient-to-b from-transparent via-cyan-400/10 to-transparent" />
        )}
      </div>

      <div className="pointer-events-none absolute left-3 top-3 flex items-center gap-2 rounded border border-cyan-500/30 bg-slate-950/80 px-2.5 py-1 text-[11px] text-cyan-200 jarvis-font-mono">
        <span className="inline-block h-2 w-2 rounded-full bg-cyan-400" />
        <span>{headerBadge || '3D 核心全息投影台'} · {explodeTarget > 0.5 ? '已爆炸分解' : '已合體'}</span>
      </div>

      {hasDataVisual && onSwitchToData && (
        <button
          type="button"
          onClick={onSwitchToData}
          className="absolute right-3 top-3 flex items-center gap-1.5 rounded border border-cyan-400/45 bg-cyan-500/15 px-2.5 py-1 text-[11px] font-semibold text-cyan-200 hover:bg-cyan-500/25"
        >
          <BarChart3 className="h-3.5 w-3.5" />
          切換數據投影
        </button>
      )}

      <div className="absolute bottom-3 left-3 flex items-center gap-1.5 rounded border border-cyan-500/30 bg-slate-950/85 p-1 text-xs">
        <button type="button" onClick={onExplode} className="rounded px-2.5 py-1 font-medium text-amber-200 hover:bg-amber-500/20">
          爆炸分解
        </button>
        <button type="button" onClick={onAssemble} className="rounded px-2.5 py-1 font-medium text-emerald-200 hover:bg-emerald-500/20">
          合體復原
        </button>
        <button type="button" onClick={onRotateStep} className="rounded px-2.5 py-1 font-medium text-cyan-200 hover:bg-cyan-500/20">
          旋轉
        </button>
        <button type="button" onClick={onResetRequest} className="rounded px-2.5 py-1 font-medium text-slate-300 hover:bg-slate-700/50">
          重置
        </button>
      </div>
    </div>
  );
}
