export type WorkspaceId = 'holo' | 'agents' | 'skills' | 'models' | 'logs' | 'ecosystem';
export type JarvisVisualState = 'idle' | 'listening' | 'thinking' | 'answering' | 'error';

export interface LocalModelItem {
  id: string;
  name: string;
  source: 'locmodel' | 'ollama' | 'catalog' | 'web_bridge' | 'cloud';
  format: string;
  path?: string;
  provider?: string;
  bridge_online?: boolean;
  supports_vision?: boolean;
  size_bytes: number;
  size_gb: number;
  status: 'running' | 'downloaded' | 'not_downloaded' | 'downloading' | 'error';
  notes?: string;
  download_progress?: {
    downloaded_bytes: number;
    total_bytes: number;
    percent: number;
    error?: string;
  } | null;
}

export interface ModelsResponse {
  models: LocalModelItem[];
  active_model: LocalModelItem | null;
  last_error: string;
  llama_server_exe: string;
  llama_server_exists: boolean;
  models_dir: string;
  ollama_ok: boolean;
  ollama_error: string;
  last_model_id: string;
}

export interface TelemetryMetrics {
  cpu: number;
  ram: number;
  ramText: string;
  diskActive: number;
  diskActiveText: string;
  disks?: Record<string, { free_gb: number; total_gb: number; percent: number }>;
  networkSend: number;
  networkReceive: number;
  networkText: string;
  gpu_name?: string;
  gpu: number;
  gpu_temp?: number | null;
  vram_used_mib?: number;
  vram_total_mib?: number;
  vram_free_mib?: number;
  gpuText: string;
}

export interface AgentItem {
  id: string;
  name: string;
  status: 'idle' | 'working' | 'waiting' | 'done';
  task: string;
  progress: number;
  updatedAt?: string;
}

export interface PendingAction {
  action_id: string;
  kind: 'pilot' | 'high_risk';
  title: string;
  will_do: string;
  target: string;
  risk_reason: string;
  status: string;
}

export interface ActionLogItem {
  ts: string;
  kind: string;
  title: string;
  status: string;
  detail: string;
}

export interface HoloWeatherHourly {
  time: string;
  precip_pct: number;
  temp: number;
}

export type HoloVisual =
  | {
      id?: string;
      timestamp?: string;
      source_model?: string;
      kind: 'weather';
      title: string;
      location: string;
      day: string;
      current_temp: number;
      feels_like?: number | null;
      condition: string;
      high: number;
      low: number;
      precip_pct: number;
      hourly: HoloWeatherHourly[];
    }
  | {
      id?: string;
      timestamp?: string;
      source_model?: string;
      kind: 'chart';
      title: string;
      chart_type: 'bar' | 'line';
      labels: string[];
      series: { name: string; values: number[]; unit: string }[];
      headers?: string[];
      rows?: string[][];
    }
  | {
      id?: string;
      timestamp?: string;
      source_model?: string;
      kind: 'table';
      title: string;
      headers: string[];
      rows: string[][];
    }
  | {
      id?: string;
      timestamp?: string;
      source_model?: string;
      kind: 'metrics';
      title: string;
      items: { label: string; value_text: string; numeric_value: number; unit: string }[];
    }
  | {
      id?: string;
      timestamp?: string;
      source_model?: string;
      kind: 'image';
      title: string;
      src: string;
      file_path?: string;
      skill?: string;
    }
  | {
      id?: string;
      timestamp?: string;
      source_model?: string;
      kind: 'model3d';
      title: string;
      glb_url: string;
      preview_src?: string;
      file_path?: string;
      skill?: string;
      engine?: string;
    };

export interface TTSStatus {
  ready: boolean;
  loading?: boolean;
  mode: 'voice' | 'text_only';
  engine: string;
  tts_mode?: 'auto' | 'edge_hk' | 'gemini_tts' | 'cosyvoice' | 'sapi_hk';
  error?: string;
  device?: string;
  edge_hk_available?: boolean;
  edge_voice?: string;
  gemini_tts_available?: boolean;
  gemini_voice?: string;
  sapi_hk_available?: boolean;
  sapi_hk_voice?: string;
  cosyvoice_ready?: boolean;
  cosyvoice_device?: string;
}

export interface AgentStep {
  id: string;
  label: string;
  status: 'pending' | 'running' | 'done' | 'error';
  detail?: string;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  spoken_text?: string;
  visual?: HoloVisual | null;
  images?: string[];
  model?: string;
  elapsed_ms?: number;
  plan_id?: string;
  route_reason?: string;
  thoughts?: string;
  steps?: AgentStep[];
}

export interface ConversationSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
  preview: string;
}

export interface KnowledgeSourceItem {
  folder: string;
  indexed_at: string;
  file_count: number;
  chunk_count: number;
}

export interface KnowledgeHitItem {
  path: string;
  folder: string;
  chunk_index: number;
  snippet: string;
  score: number;
}

export type PrivacyMode = 'strict' | 'guarded' | 'standard';

export interface PlanStep {
  step_id: string;
  op: string;
  src: string;
  dst: string;
  label: string;
  state: string;
}

export interface PlanPreview {
  plan_id: string;
  title: string;
  folder: string;
  steps: PlanStep[];
  status: string;
}

export interface MemoryItem {
  id: number;
  text: string;
  category: string;
  created_at: string;
  source: string;
}

export interface RoutineItem {
  id: string;
  name: string;
  cron: string;
  prompt: string;
  enabled: boolean;
  last_run?: string;
}

export interface FolderWatchItem {
  id: string;
  path: string;
  enabled: boolean;
}

export interface CloudCallLogItem {
  ts: string;
  provider: string;
  model: string;
  n_messages: number;
  redactions: number;
  mode: string;
  blocked: boolean;
}

export interface SkillInputProperty {
  type?: string;
  description?: string;
  enum?: string[];
  default?: unknown;
  minimum?: number;
  maximum?: number;
  minLength?: number;
}

export interface SkillManifestItem {
  name: string;
  description: string;
  version: string;
  safety_level: 'read_only' | 'reversible' | 'approval_gated' | string;
  offline_ready: boolean;
  timeout_seconds: number;
  input_schema?: {
    type?: string;
    properties?: Record<string, SkillInputProperty>;
    required?: string[];
  };
  tags: string[];
  required_capabilities: string[];
}

export interface SkillRunResponse {
  ok: boolean;
  status?: string;
  job_id?: string;
  skill: string;
  safety_level?: string;
  local_only?: boolean;
  elapsed_ms?: number;
  content?: string;
  structured?: unknown;
  error_code?: string;
  error?: string;
}
