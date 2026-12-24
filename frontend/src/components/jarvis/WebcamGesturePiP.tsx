import { useEffect, useRef, useState } from 'react';
import { FilesetResolver, HandLandmarker } from '@mediapipe/tasks-vision';
import { Camera, CameraOff, Mic, MicOff } from 'lucide-react';

interface WebcamGesturePiPProps {
  cameraOn: boolean;
  micOn: boolean;
  onToggleCamera: () => void;
  onToggleMic: () => void;
  onGestureRotate: (dx: number, dy: number) => void;
  onGestureExplode: () => void;
  onGestureAssemble: () => void;
  onGestureWaveWorkspace: () => void;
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
  micOn,
  onToggleCamera,
  onToggleMic,
  onGestureRotate,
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
  const lastPinchRef = useRef<{ x: number; y: number } | null>(null);
  const lastCooldownRef = useRef<number>(0);
  const palmHistoryRef = useRef<number[]>([]);
  const lastLabelRef = useRef<string>('無');
  const callbacksRef = useRef({
    onGestureRotate,
    onGestureExplode,
    onGestureAssemble,
    onGestureWaveWorkspace,
  });

  useEffect(() => {
    callbacksRef.current = {
      onGestureRotate,
      onGestureExplode,
      onGestureAssemble,
      onGestureWaveWorkspace,
    };
  }, [onGestureRotate, onGestureExplode, onGestureAssemble, onGestureWaveWorkspace]);

  const updateLabel = (next: string) => {
    if (lastLabelRef.current !== next) {
      lastLabelRef.current = next;
      setGestureLabel(next);
    }
  };

  useEffect(() => {
    if (!cameraOn) {
      setErrorKind('none');
      setStatusText('鏡頭已關閉・手勢已停止');
      setGestureLabel('已停止');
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
    let stream: MediaStream | null = null;

    const start = async () => {
      try {
        setErrorKind('none');
        setStatusText('載入本機 MediaPipe Hands...');
        stream = await navigator.mediaDevices.getUserMedia({ video: { width: 320, height: 240 }, audio: false });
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
            numHands: 1,
          });
        } catch {
          landmarker = await HandLandmarker.createFromOptions(vision, {
            baseOptions: {
              modelAssetPath: '/mediapipe/hand_landmarker.task',
              delegate: 'CPU',
            },
            runningMode: 'VIDEO',
            numHands: 1,
          });
        }
        if (cancelled) return;
        setStatusText('手勢追蹤運行中（本機）');

        let lastVideoTime = -1;
        let lastDetectAt = 0;
        const loop = () => {
          if (cancelled) return;
          const v = videoRef.current;
          const c = canvasRef.current;
          const nowPerf = performance.now();
          if (v && c && landmarker && v.readyState >= 2 && v.currentTime !== lastVideoTime && nowPerf - lastDetectAt >= 55) {
            lastVideoTime = v.currentTime;
            lastDetectAt = nowPerf;
            const vw = v.videoWidth || 320;
            const vh = v.videoHeight || 240;
            if (c.width !== vw) c.width = vw;
            if (c.height !== vh) c.height = vh;
            const ctx = c.getContext('2d');
            const res = landmarker.detectForVideo(v, nowPerf);
            if (ctx) {
              ctx.clearRect(0, 0, c.width, c.height);
              const lm = res.landmarks?.[0];
              if (lm) {
                // 繪製骨架
                ctx.strokeStyle = '#00f0ff';
                ctx.lineWidth = 2;
                for (const [a, b] of CONNECTIONS) {
                  ctx.beginPath();
                  ctx.moveTo(lm[a].x * c.width, lm[a].y * c.height);
                  ctx.lineTo(lm[b].x * c.width, lm[b].y * c.height);
                  ctx.stroke();
                }
                ctx.fillStyle = '#f59e0b';
                for (const pt of lm) {
                  ctx.beginPath();
                  ctx.arc(pt.x * c.width, pt.y * c.height, 3, 0, Math.PI * 2);
                  ctx.fill();
                }

                // 手勢判斷
                const dist = (i: number, j: number) => Math.hypot(lm[i].x - lm[j].x, lm[i].y - lm[j].y);
                const pinchDist = dist(4, 8);
                const extended = [
                  lm[8].y < lm[6].y,
                  lm[12].y < lm[10].y,
                  lm[16].y < lm[14].y,
                  lm[20].y < lm[18].y,
                ].filter(Boolean).length;

                const now = Date.now();
                palmHistoryRef.current.push(lm[0].x);
                if (palmHistoryRef.current.length > 10) palmHistoryRef.current.shift();
                const waveSpan =
                  palmHistoryRef.current.length >= 8
                    ? Math.max(...palmHistoryRef.current) - Math.min(...palmHistoryRef.current)
                    : 0;

                if (pinchDist < 0.06) {
                  updateLabel('捏合旋轉');
                  if (lastPinchRef.current) {
                    const dx = (lm[8].x - lastPinchRef.current.x) * -4.5;
                    const dy = (lm[8].y - lastPinchRef.current.y) * 3.5;
                    callbacksRef.current.onGestureRotate(dx, dy);
                  }
                  lastPinchRef.current = { x: lm[8].x, y: lm[8].y };
                } else {
                  lastPinchRef.current = null;
                  if (now - lastCooldownRef.current > 1400) {
                    if (waveSpan > 0.22 && extended >= 3) {
                      lastCooldownRef.current = now;
                      palmHistoryRef.current = [];
                      updateLabel('揮手切換工作區');
                      callbacksRef.current.onGestureWaveWorkspace();
                    } else if (extended === 4) {
                      lastCooldownRef.current = now;
                      updateLabel('張開爆炸分解');
                      callbacksRef.current.onGestureExplode();
                    } else if (extended === 0) {
                      lastCooldownRef.current = now;
                      updateLabel('握拳合體');
                      callbacksRef.current.onGestureAssemble();
                    } else {
                      updateLabel('偵測中');
                    }
                  }
                }
              } else {
                lastPinchRef.current = null;
                updateLabel('未偵測到手部');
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
      stream?.getTracks().forEach((t) => t.stop());
    };
  }, [cameraOn, retrySeq]);

  return (
    <div className="jarvis-chamfer jarvis-corner-ticks flex flex-col gap-2 p-2.5">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs">
          <span className={`h-2.5 w-2.5 rounded-full ${cameraOn ? 'bg-emerald-400 shadow-[0_0_8px_#34d399]' : 'bg-rose-500'}`} />
          <span className="font-semibold text-slate-200">手勢鏡頭</span>
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={onToggleCamera}
            className={`flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium ${
              cameraOn ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40' : 'bg-slate-800 text-slate-300 border border-slate-700'
            }`}
          >
            {cameraOn ? <Camera className="h-3.5 w-3.5" /> : <CameraOff className="h-3.5 w-3.5" />}
            <span>{cameraOn ? '開' : '關'}</span>
          </button>
          <button
            type="button"
            onClick={onToggleMic}
            className={`flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium ${
              micOn ? 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/40' : 'bg-slate-800 text-slate-300 border border-slate-700'
            }`}
          >
            {micOn ? <Mic className="h-3.5 w-3.5" /> : <MicOff className="h-3.5 w-3.5" />}
            <span>{micOn ? '麥開' : '麥關'}</span>
          </button>
        </div>
      </div>

      <div className="relative h-32 w-full overflow-hidden rounded border border-slate-800 bg-black/80">
        <video ref={videoRef} playsInline muted className={`h-full w-full object-cover -scale-x-100 ${cameraOn && errorKind === 'none' ? 'opacity-100' : 'opacity-0'}`} />
        <canvas ref={canvasRef} className="pointer-events-none absolute inset-0 h-full w-full -scale-x-100" />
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
