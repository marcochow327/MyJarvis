import { useEffect, useRef, useState } from 'react';
import { BarChart3, Hand, Minus, Plus, RotateCcw, X } from 'lucide-react';
import * as THREE from 'three';
import type { AudioReactiveController } from './audioReactive';
import type { JarvisVisualState } from './types';

interface Viewport3DProps {
  zoom: number;
  onZoom: (factor: number) => void;
  cameraOn: boolean;
  explodeTarget: number; // 0 = 合體, 1 = 爆炸分解
  rotateDelta: { dx: number; dy: number; seq: number };
  spinImpulse?: { vx: number; vy: number; seq: number };
  visualState?: JarvisVisualState;
  performanceMode?: boolean;
  audioController?: AudioReactiveController | null;
  micEnabled?: boolean;
  headerBadge?: string;
  hasDataVisual?: boolean;
  onSwitchToData?: () => void;
  onExplosionChange: (amount: number) => void;
  onRotateStep?: () => void;
  onResetRequest?: () => void;
}

function createGlowSpriteTexture(): THREE.CanvasTexture {
  const c = document.createElement('canvas');
  c.width = 64;
  c.height = 64;
  const ctx = c.getContext('2d');
  if (ctx) {
    const g = ctx.createRadialGradient(32, 32, 0, 32, 32, 32);
    g.addColorStop(0, 'rgba(240, 252, 255, 1)');
    g.addColorStop(0.25, 'rgba(125, 211, 252, 0.85)');
    g.addColorStop(0.55, 'rgba(14, 165, 233, 0.28)');
    g.addColorStop(1, 'rgba(0, 0, 0, 0)');
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, 64, 64);
  }
  const tex = new THREE.CanvasTexture(c);
  tex.needsUpdate = true;
  return tex;
}

function seededRandom(seed: number): () => number {
  let s = seed % 2147483647;
  if (s <= 0) s += 2147483646;
  return () => {
    s = (s * 16807) % 2147483647;
    return (s - 1) / 2147483646;
  };
}

export function Viewport3D({
  zoom,
  onZoom,
  cameraOn,
  explodeTarget,
  rotateDelta,
  spinImpulse,
  visualState = 'idle',
  performanceMode = false,
  audioController = null,
  micEnabled = true,
  headerBadge,
  hasDataVisual = false,
  onSwitchToData,
  onExplosionChange,
  onRotateStep,
  onResetRequest,
}: Viewport3DProps) {
  const mountRef = useRef<HTMLDivElement | null>(null);
  const [showGestureGuide, setShowGestureGuide] = useState(false);
  const explodeRef = useRef(explodeTarget);
  const targetRotRef = useRef({ x: 0.16, y: 0.4 });
  const spinVelRef = useRef({ vx: 0, vy: 0 });
  const zoomRef = useRef(zoom);
  const manualRotation = useRef(false);
  const stateRef = useRef<JarvisVisualState>(visualState);
  const audioRef = useRef<AudioReactiveController | null>(audioController);
  const micEnabledRef = useRef(micEnabled);
  const lastInteractAtRef = useRef<number>(0);

  useEffect(() => {
    explodeRef.current = explodeTarget;
    lastInteractAtRef.current = performance.now();
  }, [explodeTarget]);

  useEffect(() => {
    zoomRef.current = zoom;
    lastInteractAtRef.current = performance.now();
  }, [zoom]);

  useEffect(() => {
    stateRef.current = visualState;
  }, [visualState]);

  useEffect(() => {
    audioRef.current = audioController;
  }, [audioController]);

  useEffect(() => {
    micEnabledRef.current = micEnabled;
  }, [micEnabled]);

  useEffect(() => {
    if (rotateDelta.seq > 0) {
      manualRotation.current = !!(rotateDelta.dx || rotateDelta.dy);
      if (!manualRotation.current) {
        targetRotRef.current = { x: 0.16, y: 0.4 };
        spinVelRef.current = { vx: 0, vy: 0 };
      }
      targetRotRef.current.y += rotateDelta.dx;
      targetRotRef.current.x = Math.max(-1.1, Math.min(1.1, targetRotRef.current.x + rotateDelta.dy));
      lastInteractAtRef.current = performance.now();
    }
  }, [rotateDelta]);

  useEffect(() => {
    if (spinImpulse && spinImpulse.seq > 0) {
      spinVelRef.current = {
        vx: Math.max(-9, Math.min(9, spinVelRef.current.vx * 0.45 + spinImpulse.vx)),
        vy: Math.max(-6, Math.min(6, spinVelRef.current.vy * 0.45 + spinImpulse.vy)),
      };
      manualRotation.current = true;
      lastInteractAtRef.current = performance.now();
    }
  }, [spinImpulse]);

  useEffect(() => {
    const el = mountRef.current;
    if (!el) return;

    const isPerf = performanceMode;
    const rand = seededRandom(20261224);

    const scene = new THREE.Scene();
    scene.background = new THREE.Color('#030916');

    const camera = new THREE.PerspectiveCamera(45, el.clientWidth / Math.max(1, el.clientHeight), 0.1, 100);
    camera.position.set(0, 0.85, 9);
    camera.lookAt(0, 0, 0);

    const renderer = new THREE.WebGLRenderer({ antialias: !isPerf, alpha: false, powerPreference: 'low-power' });
    renderer.setPixelRatio(isPerf ? 1 : Math.min(window.devicePixelRatio, 1.5));
    renderer.setSize(el.clientWidth, el.clientHeight);
    el.innerHTML = '';
    el.appendChild(renderer.domElement);

    const glowTex = createGlowSpriteTexture();
    const disposables: { dispose: () => void }[] = [glowTex];

    // 投影台網格地板 + 光錐 + 地面雙光圈
    const grid = new THREE.GridHelper(16, 24, '#0ea5e9', '#071c36');
    disposables.push(grid);
    grid.position.y = -2.45;
    scene.add(grid);

    const coneMat = new THREE.MeshBasicMaterial({
      color: '#0ea5e9',
      transparent: true,
      opacity: 0.035,
      side: THREE.DoubleSide,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    const coneGeo = new THREE.ConeGeometry(2.15, 2.35, 32, 1, true);
    const cone = new THREE.Mesh(coneGeo, coneMat);
    cone.rotation.x = Math.PI;
    cone.position.y = -1.2;
    scene.add(cone);
    disposables.push(coneGeo, coneMat);

    const groundRingGeo1 = new THREE.RingGeometry(1.52, 1.63, 48);
    const groundRingMat1 = new THREE.MeshBasicMaterial({
      color: '#38bdf8',
      transparent: true,
      opacity: 0.42,
      side: THREE.DoubleSide,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    const groundRing1 = new THREE.Mesh(groundRingGeo1, groundRingMat1);
    groundRing1.rotation.x = -Math.PI / 2;
    groundRing1.position.y = -2.42;
    scene.add(groundRing1);

    const groundRingGeo2 = new THREE.RingGeometry(2.02, 2.08, 48);
    const groundRingMat2 = new THREE.MeshBasicMaterial({
      color: '#0284c7',
      transparent: true,
      opacity: 0.25,
      side: THREE.DoubleSide,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    const groundRing2 = new THREE.Mesh(groundRingGeo2, groundRingMat2);
    groundRing2.rotation.x = -Math.PI / 2;
    groundRing2.position.y = -2.42;
    scene.add(groundRing2);
    disposables.push(groundRingGeo1, groundRingMat1, groundRingGeo2, groundRingMat2);

    // 主全息神經球群組
    const root = new THREE.Group();
    scene.add(root);

    // 1. 中心藍白核心光團 + 核心粒子（180 normal / 60 perf）
    const coreGroup = new THREE.Group();
    root.add(coreGroup);

    const spriteMat1 = new THREE.SpriteMaterial({
      map: glowTex,
      color: '#e0f7ff',
      transparent: true,
      opacity: 0.9,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    const sprite1 = new THREE.Sprite(spriteMat1);
    sprite1.scale.set(1.25, 1.25, 1);
    coreGroup.add(sprite1);

    const spriteMat2 = new THREE.SpriteMaterial({
      map: glowTex,
      color: '#38bdf8',
      transparent: true,
      opacity: 0.45,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    const sprite2 = new THREE.Sprite(spriteMat2);
    sprite2.scale.set(2.15, 2.15, 1);
    coreGroup.add(sprite2);
    disposables.push(spriteMat1, spriteMat2);

    const coreCount = isPerf ? 60 : 180;
    const corePos = new Float32Array(coreCount * 3);
    for (let i = 0; i < coreCount; i++) {
      const r = 0.1 + rand() * 0.46;
      const theta = rand() * Math.PI * 2;
      const phi = Math.acos(2 * rand() - 1);
      corePos[i * 3] = r * Math.sin(phi) * Math.cos(theta);
      corePos[i * 3 + 1] = r * Math.sin(phi) * Math.sin(theta);
      corePos[i * 3 + 2] = r * Math.cos(phi);
    }
    const coreGeo = new THREE.BufferGeometry();
    coreGeo.setAttribute('position', new THREE.BufferAttribute(corePos, 3));
    const corePtsMat = new THREE.PointsMaterial({
      map: glowTex,
      color: '#e0f7ff',
      size: 0.12,
      transparent: true,
      opacity: 0.92,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    coreGroup.add(new THREE.Points(coreGeo, corePtsMat));
    disposables.push(coreGeo, corePtsMat);

    // 2. 六層同心藍色光環（不同傾角、不同轉速、反向旋轉 + 徑向電路刻度）
    const ringSpecs = [
      { r: 0.72, rx: 0.35, rz: 0.15, speed: 0.0085, dir: 1, col: '#7dd3fc', pts: isPerf ? 30 : 110 },
      { r: 1.05, rx: -0.78, rz: 0.42, speed: 0.0068, dir: -1, col: '#38bdf8', pts: isPerf ? 36 : 140 },
      { r: 1.38, rx: 1.05, rz: -0.55, speed: 0.0052, dir: 1, col: '#0ea5e9', pts: isPerf ? 40 : 160 },
      { r: 1.72, rx: -0.45, rz: -0.95, speed: 0.0044, dir: -1, col: '#38bdf8', pts: isPerf ? 40 : 170 },
      { r: 2.04, rx: 0.62, rz: 0.85, speed: 0.0036, dir: 1, col: '#7dd3fc', pts: isPerf ? 38 : 160 },
      { r: 2.32, rx: -1.15, rz: 0.25, speed: 0.0028, dir: -1, col: '#0284c7', pts: isPerf ? 36 : 160 },
    ];

    interface RingObj {
      group: THREE.Group;
      speed: number;
      dir: number;
      lineMat: THREE.LineBasicMaterial;
      ptsMat: THREE.PointsMaterial;
      baseCol: THREE.Color;
    }
    const rings: RingObj[] = [];

    for (const spec of ringSpecs) {
      const rg = new THREE.Group();
      rg.rotation.set(spec.rx, rand() * Math.PI, spec.rz);
      root.add(rg);

      const segs: number[] = [];
      const arcCount = 10;
      const arcStep = (Math.PI * 2) / arcCount;
      for (let a = 0; a < arcCount; a++) {
        const start = a * arcStep + 0.06;
        const end = (a + 1) * arcStep - 0.1;
        const sub = 6;
        for (let s = 0; s < sub; s++) {
          const t0 = start + ((end - start) * s) / sub;
          const t1 = start + ((end - start) * (s + 1)) / sub;
          segs.push(
            Math.cos(t0) * spec.r, Math.sin(t0) * spec.r, 0,
            Math.cos(t1) * spec.r, Math.sin(t1) * spec.r, 0,
          );
        }
        // 電路短刻度線
        if (a % 2 === 0) {
          const tickAng = start + (end - start) * 0.5;
          const tickLen = 0.08 + rand() * 0.16;
          segs.push(
            Math.cos(tickAng) * spec.r, Math.sin(tickAng) * spec.r, 0,
            Math.cos(tickAng) * (spec.r + tickLen), Math.sin(tickAng) * (spec.r + tickLen), 0,
          );
        }
      }
      const lineGeo = new THREE.BufferGeometry();
      lineGeo.setAttribute('position', new THREE.Float32BufferAttribute(segs, 3));
      const lineMat = new THREE.LineBasicMaterial({
        color: spec.col,
        transparent: true,
        opacity: 0.72,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      });
      rg.add(new THREE.LineSegments(lineGeo, lineMat));

      const rPts = new Float32Array(spec.pts * 3);
      for (let i = 0; i < spec.pts; i++) {
        const ang = rand() * Math.PI * 2;
        const rr = spec.r + (rand() - 0.5) * 0.07;
        rPts[i * 3] = Math.cos(ang) * rr;
        rPts[i * 3 + 1] = Math.sin(ang) * rr;
        rPts[i * 3 + 2] = (rand() - 0.5) * 0.05;
      }
      const ptsGeo = new THREE.BufferGeometry();
      ptsGeo.setAttribute('position', new THREE.BufferAttribute(rPts, 3));
      const ptsMat = new THREE.PointsMaterial({
        map: glowTex,
        color: spec.col,
        size: 0.085,
        transparent: true,
        opacity: 0.78,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      });
      rg.add(new THREE.Points(ptsGeo, ptsMat));
      disposables.push(lineGeo, lineMat, ptsGeo, ptsMat);
      rings.push({ group: rg, speed: spec.speed, dir: spec.dir, lineMat, ptsMat, baseCol: new THREE.Color(spec.col) });
    }

    // 3. 球面經緯光絲網
    const latticeGroup = new THREE.Group();
    root.add(latticeGroup);
    const latSegs: number[] = [];
    const latR = 1.48;
    const meridians = isPerf ? 6 : 12;
    for (let m = 0; m < meridians; m++) {
      const phi = (m / meridians) * Math.PI * 2;
      for (let s = 0; s < 24; s += 2) {
        const t0 = (s / 24) * Math.PI;
        const t1 = ((s + 1.3) / 24) * Math.PI;
        latSegs.push(
          latR * Math.sin(t0) * Math.cos(phi), latR * Math.cos(t0), latR * Math.sin(t0) * Math.sin(phi),
          latR * Math.sin(t1) * Math.cos(phi), latR * Math.cos(t1), latR * Math.sin(t1) * Math.sin(phi),
        );
      }
    }
    const parallels = isPerf ? 4 : 7;
    for (let p = 1; p < parallels; p++) {
      const theta = (p / parallels) * Math.PI;
      const rr = latR * Math.sin(theta);
      const yy = latR * Math.cos(theta);
      for (let s = 0; s < 32; s += 2) {
        const a0 = (s / 32) * Math.PI * 2;
        const a1 = ((s + 1.4) / 32) * Math.PI * 2;
        latSegs.push(rr * Math.cos(a0), yy, rr * Math.sin(a0), rr * Math.cos(a1), yy, rr * Math.sin(a1));
      }
    }
    const latGeo = new THREE.BufferGeometry();
    latGeo.setAttribute('position', new THREE.Float32BufferAttribute(latSegs, 3));
    const latMat = new THREE.LineBasicMaterial({
      color: '#0284c7',
      transparent: true,
      opacity: 0.36,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    latticeGroup.add(new THREE.LineSegments(latGeo, latMat));
    disposables.push(latGeo, latMat);

    // 4. 神經節點與突觸連接線（600 normal / 200 perf）
    const neuralGroup = new THREE.Group();
    root.add(neuralGroup);
    const nodeCount = isPerf ? 200 : 600;
    const nodePos = new Float32Array(nodeCount * 3);
    const shells = [0.82, 1.32, 1.78];
    for (let i = 0; i < nodeCount; i++) {
      const r = shells[i % shells.length] + (rand() - 0.5) * 0.14;
      const theta = rand() * Math.PI * 2;
      const phi = Math.acos(2 * rand() - 1);
      nodePos[i * 3] = r * Math.sin(phi) * Math.cos(theta);
      nodePos[i * 3 + 1] = r * Math.sin(phi) * Math.sin(theta);
      nodePos[i * 3 + 2] = r * Math.cos(phi);
    }
    const nodeGeo = new THREE.BufferGeometry();
    nodeGeo.setAttribute('position', new THREE.BufferAttribute(nodePos, 3));
    const nodeMat = new THREE.PointsMaterial({
      map: glowTex,
      color: '#7dd3fc',
      size: 0.09,
      transparent: true,
      opacity: 0.85,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    neuralGroup.add(new THREE.Points(nodeGeo, nodeMat));

    const synSegs: number[] = [];
    const maxSyn = isPerf ? 180 : 650;
    for (let i = 0; i < nodeCount && synSegs.length / 6 < maxSyn; i++) {
      const ax = nodePos[i * 3];
      const ay = nodePos[i * 3 + 1];
      const az = nodePos[i * 3 + 2];
      for (let j = i + 1; j < Math.min(nodeCount, i + 28) && synSegs.length / 6 < maxSyn; j++) {
        const dx = ax - nodePos[j * 3];
        const dy = ay - nodePos[j * 3 + 1];
        const dz = az - nodePos[j * 3 + 2];
        if (dx * dx + dy * dy + dz * dz < 0.34) {
          synSegs.push(ax, ay, az, nodePos[j * 3], nodePos[j * 3 + 1], nodePos[j * 3 + 2]);
        }
      }
    }
    const synGeo = new THREE.BufferGeometry();
    synGeo.setAttribute('position', new THREE.Float32BufferAttribute(synSegs, 3));
    const synMat = new THREE.LineBasicMaterial({
      color: '#0ea5e9',
      transparent: true,
      opacity: 0.34,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    neuralGroup.add(new THREE.LineSegments(synGeo, synMat));
    disposables.push(nodeGeo, nodeMat, synGeo, synMat);

    // 5. 外圍細碎光塵與短弧線（820 normal / 240 perf）
    const dustGroup = new THREE.Group();
    root.add(dustGroup);
    const dustCount = isPerf ? 240 : 820;
    const dustBase = new Float32Array(dustCount * 3);
    for (let i = 0; i < dustCount; i++) {
      const r = 1.95 + rand() * 0.8;
      const theta = rand() * Math.PI * 2;
      const phi = Math.acos(2 * rand() - 1);
      const x = r * Math.sin(phi) * Math.cos(theta);
      const y = r * Math.sin(phi) * Math.sin(theta);
      const z = r * Math.cos(phi);
      dustBase[i * 3] = x;
      dustBase[i * 3 + 1] = y;
      dustBase[i * 3 + 2] = z;
    }
    const dustGeo = new THREE.BufferGeometry();
    const dustAttr = new THREE.BufferAttribute(dustBase, 3);
    dustGeo.setAttribute('position', dustAttr);
    const dustMat = new THREE.PointsMaterial({
      map: glowTex,
      color: '#bae6fd',
      size: 0.065,
      transparent: true,
      opacity: 0.65,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    const dust = new THREE.Points(dustGeo, dustMat);
    dustGroup.add(dust);

    const arcSegs: number[] = [];
    const arcTotal = isPerf ? 45 : 150;
    for (let i = 0; i < arcTotal; i++) {
      const r = 1.85 + rand() * 0.72;
      const theta = rand() * Math.PI * 2;
      const phi = Math.acos(2 * rand() - 1);
      const x = r * Math.sin(phi) * Math.cos(theta);
      const y = r * Math.sin(phi) * Math.sin(theta);
      const z = r * Math.cos(phi);
      const len = 0.08 + rand() * 0.14;
      arcSegs.push(x, y, z, x + (rand() - 0.5) * len, y + (rand() - 0.5) * len, z + (rand() - 0.5) * len);
    }
    const outerArcGeo = new THREE.BufferGeometry();
    outerArcGeo.setAttribute('position', new THREE.Float32BufferAttribute(arcSegs, 3));
    const outerArcMat = new THREE.LineBasicMaterial({
      color: '#7dd3fc',
      transparent: true,
      opacity: 0.45,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    dustGroup.add(new THREE.LineSegments(outerArcGeo, outerArcMat));
    disposables.push(dustGeo, dustMat, outerArcGeo, outerArcMat);

    // 滑鼠拖曳與滾輪縮放
    let pointer: number | null = null;
    let lastX = 0;
    let lastY = 0;
    const onDown = (e: PointerEvent) => {
      if (pointer !== null || e.button !== 0) return;
      pointer = e.pointerId;
      dom.setPointerCapture(pointer);
      lastX = e.clientX;
      lastY = e.clientY;
      lastInteractAtRef.current = performance.now();
    };
    const onMove = (e: PointerEvent) => {
      if (pointer !== e.pointerId) return;
      manualRotation.current = true;
      targetRotRef.current.y += (e.clientX - lastX) * 0.008;
      targetRotRef.current.x = Math.max(-1.1, Math.min(1.1, targetRotRef.current.x + (e.clientY - lastY) * 0.008));
      lastX = e.clientX;
      lastY = e.clientY;
      lastInteractAtRef.current = performance.now();
    };
    const onUp = (e: PointerEvent) => {
      if (pointer !== e.pointerId) return;
      pointer = null;
      lastInteractAtRef.current = performance.now();
    };
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const delta = e.deltaY * (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? el.clientHeight : 1);
      onZoom(Math.exp(-Math.max(-200, Math.min(200, delta)) * 0.0015));
    };

    const dom = renderer.domElement;
    dom.style.touchAction = 'none';
    dom.addEventListener('pointerdown', onDown);
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
    dom.addEventListener('lostpointercapture', onUp);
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

    // One batched set of streaks travels out with the wave and reverses on assembly.
    const streaks: number[] = [];
    for (let i = 0; i < (isPerf ? 48 : 180); i++) {
      const direction = new THREE.Vector3().setFromSphericalCoords(
        0.75 + rand() * 0.25, Math.acos(2 * rand() - 1), rand() * Math.PI * 2,
      );
      streaks.push(...direction.toArray(), ...direction.multiplyScalar(1.05 + rand() * 0.24).toArray());
    }
    const waveGeo = new THREE.BufferGeometry();
    waveGeo.setAttribute('position', new THREE.Float32BufferAttribute(streaks, 3));
    const waveMat = new THREE.LineBasicMaterial({
      color: '#a5f3fc', transparent: true, blending: THREE.AdditiveBlending, depthWrite: false,
    });
    const wave = new THREE.LineSegments(waveGeo, waveMat);
    root.add(wave);
    disposables.push(waveGeo, waveMat);

    let currentExplode = explodeRef.current;
    let raf = 0;
    let lastFrame = performance.now();
    const errRed = new THREE.Color('#f43f5e');
    const coreCol1 = new THREE.Color('#e0f7ff');
    const coreCol2 = new THREE.Color('#38bdf8');

    const animate = () => {
      raf = requestAnimationFrame(animate);
      const now = performance.now();
      const remaining = explodeRef.current - currentExplode;
      if (isPerf && !remaining && pointer === null && now - lastInteractAtRef.current > 600 && now - lastFrame < 240) return;
      const dt = Math.min(0.1, (now - lastFrame) / 1000);
      lastFrame = now;
      const ease = 1 - Math.exp(-14 * dt);
      currentExplode += THREE.MathUtils.clamp(remaining, -dt * 1.4, dt * 1.4);
      const burst = Math.sin(Math.PI * currentExplode);
      wave.visible = burst > 0.001;
      wave.scale.setScalar(0.45 + currentExplode * 3.7);
      waveMat.opacity = burst * 0.72;
      coreGroup.scale.setScalar(1 + burst * 0.35);
      const st = stateRef.current;
      const audio = audioRef.current
        ? audioRef.current.sample(now, micEnabledRef.current)
        : { level: 0, low: 0, high: 0, active: false, source: 'none' as const, timeDomain: null };

      const t = now * 0.001;
      const breathe = isPerf ? 0 : Math.sin(t * 1.5) * 0.025;
      const rootScale = 1 + breathe + audio.low * 0.14;
      root.scale.set(rootScale, rootScale, rootScale);

      // 核心保持藍色；僅 error 狀態短暫閃紅
      if (st === 'error') {
        spriteMat1.color.lerp(errRed, 0.35);
        spriteMat2.color.lerp(errRed, 0.35);
        for (const rg of rings) rg.lineMat.color.lerp(errRed, 0.35);
      } else {
        spriteMat1.color.lerp(coreCol1, 0.12);
        spriteMat2.color.lerp(coreCol2, 0.12);
        for (const rg of rings) rg.lineMat.color.lerp(rg.baseCol, 0.12);
      }

      const brightBoost = st === 'listening' ? 0.18 : st === 'answering' ? 0.14 : 0;
      spriteMat1.opacity = Math.min(1, 0.86 + audio.level * 0.14 + brightBoost);
      spriteMat2.opacity = Math.min(0.85, 0.42 + audio.level * 0.35 + brightBoost);
      nodeMat.size = 0.09 + audio.high * 0.065;
      nodeMat.opacity = Math.min(1, 0.82 + audio.high * 0.18);
      latMat.opacity = Math.min(0.75, 0.34 + audio.level * 0.25);

      const speedMult = isPerf ? 0 : st === 'thinking' ? 3.2 : st === 'listening' ? 1.45 + audio.level * 0.8 : 1.0;
      for (let i = 0; i < rings.length; i++) {
        const rg = rings[i];
        rg.group.rotation.z += rg.speed * rg.dir * speedMult;
        rg.lineMat.opacity = Math.min(1, 0.68 + audio.level * 0.28 + brightBoost);
        const stage = THREE.MathUtils.smoothstep(currentExplode, i * 0.085, 0.575 + i * 0.085);
        const offset = i - (rings.length - 1) / 2;
        rg.group.position.set(offset * stage * 0.42, offset * stage * 0.92, rg.dir * stage * 0.55);
        rg.group.rotation.x = THREE.MathUtils.lerp(ringSpecs[i].rx, Math.PI / 2, stage);
        rg.group.scale.setScalar(1 + stage * 0.25);
      }

      if (!isPerf) {
        latticeGroup.rotation.y += 0.0022 * speedMult;
        neuralGroup.rotation.y -= 0.0018 * speedMult;
        dustGroup.rotation.y += 0.001 * speedMult;
      }

      // 外圍光塵隨高頻音量＋爆炸分解向外擴散
      const dustExpand = 1 + currentExplode * 0.62 + audio.high * 0.16;
      dust.scale.setScalar(dustExpand);

      const latScale = 1 + THREE.MathUtils.smoothstep(currentExplode, 0.15, 0.85) * 0.45;
      latticeGroup.scale.set(latScale, latScale, latScale);
      const neuScale = 1 + THREE.MathUtils.smoothstep(currentExplode, 0, 0.65) * 0.52;
      neuralGroup.scale.set(neuScale, neuScale, neuScale);

      if (Math.hypot(spinVelRef.current.vx, spinVelRef.current.vy) > 0.015) {
        targetRotRef.current.y += spinVelRef.current.vx * dt;
        targetRotRef.current.x = Math.max(-1.25, Math.min(1.25, targetRotRef.current.x + spinVelRef.current.vy * dt));
        const drag = Math.exp(-1.15 * dt);
        spinVelRef.current.vx *= drag;
        spinVelRef.current.vy *= drag;
        lastInteractAtRef.current = now;
      } else if (spinVelRef.current.vx !== 0 || spinVelRef.current.vy !== 0) {
        spinVelRef.current = { vx: 0, vy: 0 };
      }

      if (!manualRotation.current && pointer === null && !isPerf && now - lastInteractAtRef.current > 650) {
        targetRotRef.current.y += (st === 'thinking' ? 0.33 : 0.096) * dt;
      }

      root.rotation.y += (targetRotRef.current.y - root.rotation.y) * ease;
      root.rotation.x += (targetRotRef.current.x - root.rotation.x) * ease;
      const fit = Math.min(1, camera.aspect) / (1 + currentExplode * 0.46);
      camera.zoom += (zoomRef.current * fit - camera.zoom) * ease;
      camera.updateProjectionMatrix();
      renderer.render(scene, camera);
    };
    animate();

    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      dom.removeEventListener('pointerdown', onDown);
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      dom.removeEventListener('lostpointercapture', onUp);
      dom.removeEventListener('wheel', onWheel);
      for (const d of disposables) d.dispose();
      renderer.dispose();
    };
  }, [performanceMode, onZoom]);

  return (
    <div className="jarvis-chamfer jarvis-corner-ticks relative h-full w-full overflow-hidden">
      <div ref={mountRef} className="h-full w-full cursor-grab active:cursor-grabbing" />

      {/* 全息同心刻度環 */}
      <div className="pointer-events-none absolute inset-0 flex items-center justify-center overflow-hidden">
        <svg
          viewBox="0 0 300 300"
          className={`h-[84%] w-[84%] opacity-40 ${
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
        <div className="absolute inset-x-4 top-1/2 flex justify-between text-cyan-400/60">
          <span>⊢</span><span>⊣</span>
        </div>
      </div>

      <div className="jarvis-font-mono pointer-events-none absolute left-3 top-3 flex items-center gap-2 rounded border border-cyan-500/30 bg-slate-950/80 px-2.5 py-1 text-[11px] text-cyan-200">
        <span className="inline-block h-2 w-2 rounded-full bg-cyan-400" />
        <span>{headerBadge || '全息神經核心投影台'} · {explodeTarget ? `分解 ${Math.round(explodeTarget * 100)}%` : '已合體'}</span>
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

      <div className="absolute bottom-3 left-[22%] right-2 flex flex-col items-center gap-2 2xl:right-[22%]">
        <div className="pointer-events-none rounded bg-slate-950/75 px-2 py-1 text-center text-[11px] text-cyan-100/80">
          {cameraOn ? '手掌慢開合調節分解 · 攤手撥動慣性旋轉 · 捏合拖動／縮放' : '拖動旋轉 · 滾輪縮放 · 開啟手勢鏡頭即可隔空操控'}
        </div>
        <label className="flex w-full max-w-xs items-center gap-3 rounded-lg border border-cyan-500/20 bg-slate-950/90 px-3 py-1 text-xs text-cyan-100">
          分解程度
          <input type="range" min="0" max="100" aria-label="分解程度" value={Math.round(explodeTarget * 100)}
            onChange={(event) => onExplosionChange(event.currentTarget.valueAsNumber / 100)}
            className="min-w-0 flex-1 cursor-ew-resize accent-cyan-300" />
          <span className="w-9 text-right font-mono text-cyan-300">{Math.round(explodeTarget * 100)}%</span>
        </label>
        <div className="flex flex-wrap items-center justify-center gap-1 rounded-xl border border-cyan-500/30 bg-slate-950/90 p-1.5 text-xs shadow-lg">
        <button type="button" aria-label="縮小" disabled={zoom <= 0.5} onClick={() => onZoom(1 / 1.2)} className="rounded p-1.5 text-cyan-200 hover:bg-cyan-500/20 disabled:opacity-30">
          <Minus className="h-4 w-4" />
        </button>
        <output className="jarvis-font-mono w-12 text-center font-bold text-cyan-200">{Math.round(zoom * 100)}%</output>
        <button type="button" aria-label="放大" disabled={zoom >= 3} onClick={() => onZoom(1.2)} className="rounded p-1.5 text-cyan-200 hover:bg-cyan-500/20 disabled:opacity-30">
          <Plus className="h-4 w-4" />
        </button>
        <span className="mx-1 h-4 border-l border-cyan-500/30" />
        <button type="button" onClick={() => onExplosionChange(1)} className="rounded px-2.5 py-1 font-medium text-amber-200 hover:bg-amber-500/20">
          爆炸分解
        </button>
        <button type="button" onClick={() => onExplosionChange(0)} className="rounded px-2.5 py-1 font-medium text-emerald-200 hover:bg-emerald-500/20">
          合體復原
        </button>
        <button type="button" onClick={onRotateStep} className="rounded px-2.5 py-1 font-medium text-cyan-200 hover:bg-cyan-500/20">
          旋轉
        </button>
        <button type="button" onClick={onResetRequest} className="flex items-center gap-1 rounded px-2.5 py-1 font-medium text-slate-300 hover:bg-slate-700/50">
          <RotateCcw className="h-3.5 w-3.5" />重置
        </button>
        </div>
      </div>

      {/* 右下角手勢操控指南圖示與說明卡 */}
      <div className="absolute bottom-3 right-3 z-20">
        {showGestureGuide && (
          <div className="jarvis-chamfer mb-2 w-72 rounded-xl border border-cyan-500/45 bg-slate-950/95 p-3 text-xs text-slate-200 shadow-[0_0_24px_rgba(6,182,212,0.25)] backdrop-blur-md">
            <div className="mb-2 flex items-center justify-between border-b border-cyan-500/20 pb-1.5">
              <span className="font-semibold text-cyan-300">手勢操控指南</span>
              <button
                type="button"
                onClick={() => setShowGestureGuide(false)}
                className="rounded p-0.5 text-slate-400 hover:bg-slate-800 hover:text-white"
                aria-label="關閉手勢指南"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
            <ul className="space-y-1.5 text-[11px] leading-relaxed text-slate-300">
              <li><span className="font-semibold text-amber-300">手掌慢慢開合</span>：張掌↔握拳無段控制分解程度（0%–100%），快速張合不會誤觸。</li>
              <li><span className="font-semibold text-cyan-300">攤開手向左右上下撥</span>：推動核心慣性旋轉，並隨阻力慢慢停下。</li>
              <li><span className="font-semibold text-emerald-300">單手捏合拖動</span>：精準旋轉 3D 角度。</li>
              <li><span className="font-semibold text-sky-300">雙手捏合拉開／收近</span>：放大或縮小投影（50%–300%）。</li>
            </ul>
          </div>
        )}
        <button
          type="button"
          onClick={() => setShowGestureGuide((v) => !v)}
          aria-label="手勢操控指南"
          title="手勢操控指南"
          className={`flex h-9 w-9 items-center justify-center rounded-full border transition ${
            showGestureGuide
              ? 'border-cyan-300 bg-cyan-500/30 text-white shadow-[0_0_16px_rgba(34,211,238,0.55)]'
              : 'border-cyan-500/45 bg-slate-950/90 text-cyan-300 hover:border-cyan-400 hover:bg-cyan-500/20'
          }`}
        >
          <Hand className="h-4 w-4" />
        </button>
      </div>
    </div>
  );
}
