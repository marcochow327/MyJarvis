import { useEffect, useRef, useState } from 'react';
import { FilesetResolver, HandLandmarker, ImageSegmenter } from '@mediapipe/tasks-vision';
import { Camera, CameraOff, Mic, MicOff, Sparkles } from 'lucide-react';
import { drawFuturisticSpaceBackdrop } from './futuristicBackdrop';
import { createHandControls } from './handControls';

interface WebcamGesturePiPProps {
  cameraOn: boolean;
  projectionVisible: boolean;
  micOn: boolean;
  onToggleCamera: () => void;
  onToggleMic: () => void;
  onGestureRotate: (dx: number, dy: number) => void;
  onGestureZoom: (factor: number) => void;
  onGestureExplodeLevel?: (level: number) => void;
  onGestureSpin?: (vx: number, vy: number) => void;
  onGestureExplode?: () => void;
  onGestureAssemble?: () => void;
  onGestureWaveWorkspace?: () => void;
}

const CONNECTIONS: [number, number][] = [
  [0, 1], [1, 2], [2, 3], [3, 4],
  [0, 5], [5, 6], [6, 7], [7, 8],
  [0, 9], [9, 10], [10, 11], [11, 12],
  [0, 13], [13, 14], [14, 15], [15, 16],
  [0, 17], [17, 18], [18, 19], [19, 20],
  [5, 9], [9, 13], [13, 17],
];

export function WebcamGesturePiP({
  cameraOn,
  projectionVisible,
  micOn,
  onToggleCamera,
  onToggleMic,
  onGestureRotate,
  onGestureZoom,
  onGestureExplodeLevel,
  onGestureSpin,
  onGestureExplode,
  onGestureAssemble,
  onGestureWaveWorkspace,
}: WebcamGesturePiPProps) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [statusText, setStatusText] = useState('鏡頭已關閉・手勢已停止');
  const [gestureLabel, setGestureLabel] = useState('無');
  const [errorKind, setErrorKind] = useState<'none' | 'permission' | 'device'>('none');
  const [retrySeq, setRetrySeq] = useState(0);
  const [virtualBg, setVirtualBg] = useState(() => localStorage.getItem('jarvis_cam_virtual_bg') !== 'false');
  const [segmenterReady, setSegmenterReady] = useState(false);
  const virtualBgRef = useRef(virtualBg);
  useEffect(() => {
    virtualBgRef.current = virtualBg;
  }, [virtualBg]);
  const lastLabelRef = useRef<string>('無');
  const callbacksRef = useRef({
    onGestureRotate,
    onGestureZoom,
    onGestureExplodeLevel,
    onGestureSpin,
    onGestureExplode,
    onGestureAssemble,
    onGestureWaveWorkspace,
    projectionVisible,
  });

  useEffect(() => {
    callbacksRef.current = {
      projectionVisible,
      onGestureRotate,
      onGestureZoom,
      onGestureExplodeLevel,
      onGestureSpin,
      onGestureExplode,
      onGestureAssemble,
      onGestureWaveWorkspace,
    };
  }, [onGestureRotate, onGestureZoom, onGestureExplodeLevel, onGestureSpin, onGestureExplode, onGestureAssemble, onGestureWaveWorkspace, projectionVisible]);

  const updateLabel = (next: string) => {
    if (lastLabelRef.current !== next) {
      lastLabelRef.current = next;
      setGestureLabel(next);
    }
  };

  useEffect(() => {
    if (!cameraOn) {
      setErrorKind('none');
      setSegmenterReady(false);
      setStatusText('鏡頭已關閉・手勢已停止');
      updateLabel('已停止');
      const v = videoRef.current;
      if (v && v.srcObject) {
        const stream = v.srcObject as MediaStream;
        stream.getTracks().forEach((t) => t.stop());
        v.srcObject = null;
      }
      const c = canvasRef.current;
      if (c) {
        const ctx = c.getContext('2d');
        ctx?.clearRect(0, 0, c.width, c.height);
      }
      return;
    }

    let cancelled = false;
    let raf = 0;
    let landmarker: HandLandmarker | null = null;
    let segmenter: ImageSegmenter | null = null;
    let stream: MediaStream | null = null;
    setSegmenterReady(false);
    const controls = createHandControls();
    let labelUntil = 0;

    const start = async () => {
      try {
        setErrorKind('none');
        setStatusText('載入本機 MediaPipe Hands...');
        stream = await navigator.mediaDevices.getUserMedia({
          video: { width: { ideal: 1280, min: 640 }, height: { ideal: 720, min: 480 }, frameRate: { ideal: 30 } },
          audio: false,
        });
        if (cancelled) {
          stream.getTracks().forEach((t) => t.stop());
          return;
        }
        const video = videoRef.current;
        if (!video) return;
        video.srcObject = stream;
        await video.play();

        const vision = await FilesetResolver.forVisionTasks('/mediapipe/wasm');
        try {
          landmarker = await HandLandmarker.createFromOptions(vision, {
            baseOptions: {
              modelAssetPath: '/mediapipe/hand_landmarker.task',
              delegate: 'GPU',
            },
            runningMode: 'VIDEO',
            numHands: 2,
          });
        } catch {
          landmarker = await HandLandmarker.createFromOptions(vision, {
            baseOptions: {
              modelAssetPath: '/mediapipe/hand_landmarker.task',
              delegate: 'CPU',
            },
            runningMode: 'VIDEO',
            numHands: 2,
          });
        }
        if (cancelled) {
          landmarker.close();
          return;
        }

        try {
          segmenter = await ImageSegmenter.createFromOptions(vision, {
            baseOptions: {
              modelAssetPath: '/mediapipe/selfie_segmenter_landscape.tflite',
              delegate: 'GPU',
            },
            runningMode: 'VIDEO',
            outputConfidenceMasks: true,
            outputCategoryMask: false,
          });
        } catch {
          try {
            segmenter = await ImageSegmenter.createFromOptions(vision, {
              baseOptions: {
                modelAssetPath: '/mediapipe/selfie_segmenter_landscape.tflite',
                delegate: 'CPU',
              },
              runningMode: 'VIDEO',
              outputConfidenceMasks: true,
              outputCategoryMask: false,
            });
          } catch {
            segmenter = null;
          }
        }
        if (cancelled) {
          landmarker.close();
          segmenter?.close();
          return;
        }

        const labels = segmenter?.getLabels() ?? [];
        let personIdx = 1;
        let invertSingle = false;
        if (labels.length >= 2) {
          const found = labels.findIndex((l) => /person|selfie|foreground/i.test(l));
          if (found >= 0) personIdx = found;
        } else if (labels.length === 1) {
          personIdx = 0;
          invertSingle = /background/i.test(labels[0]);
        }
        if (segmenter) setSegmenterReady(true);
        setStatusText(segmenter && virtualBgRef.current ? '虛擬空間手勢追蹤中（本機）' : '手勢追蹤運行中（本機）');

        const maskCanvas = document.createElement('canvas');
        const fgCanvas = document.createElement('canvas');
        const compCanvas = document.createElement('canvas');
        const maskCtx = maskCanvas.getContext('2d');
        const fgCtx = fgCanvas.getContext('2d');
        const compCtx = compCanvas.getContext('2d');
        let maskImageData: ImageData | null = null;
        let prevMask: Float32Array | null = null;

        let lastVideoTime = -1;
        let lastDetectAt = 0;
        const loop = () => {
          if (cancelled) return;
          const v = videoRef.current;
          const c = canvasRef.current;
          const nowPerf = performance.now();
          if (v && c && landmarker && v.readyState >= 2 && v.currentTime !== lastVideoTime && nowPerf - lastDetectAt >= 33) {
            lastVideoTime = v.currentTime;
            lastDetectAt = nowPerf;
            const vw = v.videoWidth || 320;
            const vh = v.videoHeight || 240;
            if (c.width !== vw) c.width = vw;
            if (c.height !== vh) c.height = vh;
            if (fgCanvas.width !== vw) fgCanvas.width = vw;
            if (fgCanvas.height !== vh) fgCanvas.height = vh;
            if (compCanvas.width !== vw) compCanvas.width = vw;
            if (compCanvas.height !== vh) compCanvas.height = vh;

            const ctx = c.getContext('2d');
            const useVbg = virtualBgRef.current && segmenter !== null && maskCtx !== null && fgCtx !== null && compCtx !== null;
            const res = landmarker.detectForVideo(v, nowPerf);

            if (useVbg && segmenter && maskCtx && fgCtx && compCtx) {
              segmenter.segmentForVideo(v, nowPerf, (segRes) => {
                const masks = segRes.confidenceMasks;
                if (!masks || masks.length === 0) return;
                const m = masks.length >= 2 ? (masks[personIdx] ?? masks[1]) : masks[0];
                const mw = m.width;
                const mh = m.height;
                const arr = m.getAsFloat32Array();
                if (maskCanvas.width !== mw || maskCanvas.height !== mh) {
                  maskCanvas.width = mw;
                  maskCanvas.height = mh;
                  maskImageData = maskCtx.createImageData(mw, mh);
                  prevMask = new Float32Array(mw * mh);
                } else if (!maskImageData || !prevMask) {
                  maskImageData = maskCtx.createImageData(mw, mh);
                  prevMask = new Float32Array(mw * mh);
                }
                const data = maskImageData.data;
                const singleInv = masks.length === 1 && invertSingle;
                for (let i = 0; i < mw * mh; i++) {
                  const raw = singleInv ? 1 - arr[i] : arr[i];
                  const prev = prevMask[i];
                  const conf = Math.abs(raw - prev) > 0.35 ? raw : prev * 0.35 + raw * 0.65;
                  prevMask[i] = conf;
                  const t = conf <= 0.48 ? 0 : conf >= 0.78 ? 1 : (conf - 0.48) / 0.30;
                  const a = Math.round(t * t * (3 - 2 * t) * 255);
                  const off = i * 4;
                  data[off] = 255;
                  data[off + 1] = 255;
                  data[off + 2] = 255;
                  data[off + 3] = a;
                }
                maskCtx.putImageData(maskImageData, 0, 0);

                if (res.landmarks.length > 0) {
                  const r = Math.max(3, Math.round(mw * 0.016));
                  maskCtx.fillStyle = '#ffffff';
                  maskCtx.strokeStyle = '#ffffff';
                  maskCtx.lineWidth = Math.max(4, Math.round(mw * 0.022));
                  maskCtx.lineCap = 'round';
                  for (const lm of res.landmarks) {
                    for (const [a, b] of CONNECTIONS) {
                      maskCtx.beginPath();
                      maskCtx.moveTo(lm[a].x * mw, lm[a].y * mh);
                      maskCtx.lineTo(lm[b].x * mw, lm[b].y * mh);
                      maskCtx.stroke();
                    }
                    for (const pt of lm) {
                      maskCtx.beginPath();
                      maskCtx.arc(pt.x * mw, pt.y * mh, r, 0, Math.PI * 2);
                      maskCtx.fill();
                    }
                  }
                }
              });

              fgCtx.imageSmoothingEnabled = true;
              fgCtx.imageSmoothingQuality = 'high';
              fgCtx.clearRect(0, 0, vw, vh);
              fgCtx.globalCompositeOperation = 'source-over';
              fgCtx.filter = 'none';
              fgCtx.drawImage(v, 0, 0, vw, vh);
              fgCtx.globalCompositeOperation = 'destination-in';
              fgCtx.filter = 'blur(1px)';
              fgCtx.drawImage(maskCanvas, 0, 0, vw, vh);
              fgCtx.filter = 'none';
              fgCtx.globalCompositeOperation = 'source-over';

              compCtx.imageSmoothingEnabled = true;
              compCtx.imageSmoothingQuality = 'high';
              drawFuturisticSpaceBackdrop(compCtx, vw, vh, nowPerf * 0.001);
              compCtx.save();
              compCtx.shadowColor = 'rgba(34, 211, 238, 0.30)';
              compCtx.shadowBlur = 5;
              compCtx.drawImage(fgCanvas, 0, 0, vw, vh);
              compCtx.restore();
            }

            const action = controls(res.landmarks, nowPerf, vw / vh);
            const cb = callbacksRef.current;
            if (!cb.projectionVisible) {
              updateLabel('請切回 3D 投影台');
            } else if (action.type === 'zoom') {
              updateLabel('雙手縮放');
              if (action.factor !== 1) cb.onGestureZoom(action.factor);
            } else if (action.type === 'rotate') {
              updateLabel('捏合旋轉');
              if (action.dx || action.dy) cb.onGestureRotate(action.dx, action.dy);
            } else if (action.type === 'explode_level') {
              labelUntil = nowPerf + 500;
              updateLabel(`分解 ${Math.round(action.value * 100)}%`);
              cb.onGestureExplodeLevel?.(action.value);
            } else if (action.type === 'spin') {
              labelUntil = nowPerf + 650;
              updateLabel('慣性旋轉');
              cb.onGestureSpin?.(action.vx, action.vy);
            } else if (nowPerf >= labelUntil) {
              updateLabel(res.landmarks.length === 2 ? '雙手捏合以縮放' : res.landmarks.length ? '追蹤中' : '未偵測到手部');
            }
            if (ctx) {
              ctx.imageSmoothingEnabled = true;
              ctx.imageSmoothingQuality = 'high';
              ctx.clearRect(0, 0, c.width, c.height);
              if (useVbg) {
                ctx.drawImage(compCanvas, 0, 0, c.width, c.height);
              }
              const skelLine = Math.max(2, Math.round(c.width / 260));
              const skelDot = Math.max(3, Math.round(c.width / 180));
              for (const lm of res.landmarks) {
                // 繪製骨架
                ctx.strokeStyle = '#00f0ff';
                ctx.lineWidth = skelLine;
                for (const [a, b] of CONNECTIONS) {
                  ctx.beginPath();
                  ctx.moveTo(lm[a].x * c.width, lm[a].y * c.height);
                  ctx.lineTo(lm[b].x * c.width, lm[b].y * c.height);
                  ctx.stroke();
                }
                ctx.fillStyle = '#f59e0b';
                for (const pt of lm) {
                  ctx.beginPath();
                  ctx.arc(pt.x * c.width, pt.y * c.height, skelDot, 0, Math.PI * 2);
                  ctx.fill();
                }

                if (action.type === 'rotate' || action.type === 'zoom') {
                  ctx.beginPath();
                  ctx.arc(lm[8].x * vw, lm[8].y * vh, 10, 0, 2 * Math.PI);
                  ctx.strokeStyle = '#34d399';
                  ctx.stroke();
                }
              }
            }
          }
          raf = requestAnimationFrame(loop);
        };
        raf = requestAnimationFrame(loop);
      } catch (err) {
        const name = err instanceof Error ? err.name : '';
        const msg = err instanceof Error ? err.message : String(err);
        if (name === 'NotAllowedError' || name === 'PermissionDeniedError' || /denied|permission/i.test(msg)) {
          setErrorKind('permission');
          setStatusText('鏡頭權限未開啟');
        } else {
          setErrorKind('device');
          setStatusText(`鏡頭錯誤：${msg}`);
        }
      }
    };

    void start();
    return () => {
      cancelled = true;
      cancelAnimationFrame(raf);
      landmarker?.close();
      segmenter?.close();
      stream?.getTracks().forEach((t) => t.stop());
    };
  }, [cameraOn, retrySeq]);

  return (
    <div
      data-projection-visible={projectionVisible ? 'true' : 'false'}
      className="jarvis-chamfer jarvis-corner-ticks z-10 flex w-full shrink-0 flex-col gap-1.5 p-2"
    >
      <div className="flex items-center justify-between gap-1">
        <div className="flex items-center gap-1.5 text-[11px]">
          <span className={`h-2 w-2 rounded-full ${cameraOn ? 'bg-emerald-400 shadow-[0_0_8px_#34d399]' : 'bg-rose-500'}`} />
          <span className="font-semibold text-slate-200">手勢鏡頭</span>
        </div>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => {
              const next = !virtualBg;
              setVirtualBg(next);
              virtualBgRef.current = next;
              localStorage.setItem('jarvis_cam_virtual_bg', String(next));
              if (cameraOn && errorKind === 'none') {
                setStatusText(next && segmenterReady ? '虛擬空間手勢追蹤中（本機）' : '手勢追蹤運行中（本機）');
              }
            }}
            className={`flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-medium ${
              virtualBg
                ? 'bg-cyan-500/20 text-cyan-200 border border-cyan-500/45'
                : 'bg-slate-800 text-slate-400 border border-slate-700'
            }`}
            title="切換未來空間虛擬背景（移除室內雜物並提升手勢辨識）"
          >
            <Sparkles className="h-3 w-3" />
            <span>虛景</span>
          </button>
          <button
            type="button"
            onClick={onToggleCamera}
            className={`flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-medium ${
              cameraOn ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40' : 'bg-slate-800 text-slate-300 border border-slate-700'
            }`}
          >
            {cameraOn ? <Camera className="h-3 w-3" /> : <CameraOff className="h-3 w-3" />}
            <span>{cameraOn ? '開' : '關'}</span>
          </button>
          <button
            type="button"
            onClick={onToggleMic}
            className={`flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-medium ${
              micOn ? 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/40' : 'bg-slate-800 text-slate-300 border border-slate-700'
            }`}
          >
            {micOn ? <Mic className="h-3 w-3" /> : <MicOff className="h-3 w-3" />}
            <span aria-label={micOn ? '麥克風開' : '麥克風關'}>{micOn ? '開' : '關'}</span>
          </button>
        </div>
      </div>

      <div className="relative h-36 xl:h-40 w-full overflow-hidden rounded border border-slate-800 bg-black/80">
        <video ref={videoRef} playsInline muted className={`h-full w-full object-cover -scale-x-100 ${cameraOn && errorKind === 'none' && !(virtualBg && segmenterReady) ? 'opacity-100' : 'opacity-0'}`} />
        <canvas ref={canvasRef} className="pointer-events-none absolute inset-0 h-full w-full object-cover -scale-x-100" />
        {/* 掃描框四角標記 */}
        <span className="pointer-events-none absolute left-1.5 top-1.5 h-2.5 w-2.5 border-l-2 border-t-2 border-cyan-400/70" />
        <span className="pointer-events-none absolute right-1.5 top-1.5 h-2.5 w-2.5 border-r-2 border-t-2 border-cyan-400/70" />
        <span className="pointer-events-none absolute bottom-1.5 left-1.5 h-2.5 w-2.5 border-b-2 border-l-2 border-cyan-400/70" />
        <span className="pointer-events-none absolute bottom-1.5 right-1.5 h-2.5 w-2.5 border-b-2 border-r-2 border-cyan-400/70" />
        {!cameraOn && (
          <div className="absolute inset-0 flex items-center justify-center px-2 text-center text-xs text-slate-400">
            鏡頭已關閉・手勢已停止
          </div>
        )}
        {cameraOn && errorKind !== 'none' && (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-1 bg-slate-950/95 px-2.5 text-center text-[10px] leading-snug text-amber-200">
            <div className="font-semibold text-rose-300">
              {errorKind === 'permission' ? '未取得攝影機權限' : '找不到或無法存取攝影機'}
            </div>
            <div className="text-slate-300">
              請點擊網址列左側圖示允許攝影機，或於 Windows 設定 → 隱私權 → 攝影機開啟權限。
            </div>
            <button
              type="button"
              onClick={() => setRetrySeq((s) => s + 1)}
              className="mt-0.5 rounded border border-cyan-500/40 bg-cyan-500/20 px-2 py-0.5 text-[10px] font-semibold text-cyan-200 hover:bg-cyan-500/30"
            >
              重試開啟鏡頭
            </button>
          </div>
        )}
      </div>

      <div className="flex items-center justify-between text-[11px] text-slate-400">
        <span className="truncate">{statusText}</span>
        <span className="shrink-0 rounded bg-slate-800 px-1.5 py-0.5 text-cyan-300">{gestureLabel}</span>
      </div>
    </div>
  );
}
