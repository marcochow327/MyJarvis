const http = require('http');
const fs = require('fs');
const path = require('path');
const os = require('os');
const { execFile } = require('child_process');
const { randomUUID } = require('crypto');

const PORT = 3456;
const STATUS_FILE = path.join(__dirname, 'agent-status.json');
const HTML_FILE = path.join(__dirname, 'index.html');
const VSCODE_BRIDGE_FILE = path.join(__dirname, 'automation', 'hud-to-vscode.ps1');

function sendToVscodeChat(prompt) {
  if (process.platform !== 'win32') {
    return Promise.reject(new Error('VS Code 自動轉送目前只支援 Windows'));
  }
  if (!fs.existsSync(VSCODE_BRIDGE_FILE)) {
    return Promise.reject(new Error('找不到 VS Code 自動轉送腳本'));
  }
  const powershellPath = path.join(
    process.env.SystemRoot || 'C:\\Windows',
    'System32',
    'WindowsPowerShell',
    'v1.0',
    'powershell.exe'
  );
  if (!fs.existsSync(powershellPath)) {
    return Promise.reject(new Error('找不到 Windows PowerShell 5.1'));
  }

  const promptFile = path.join(os.tmpdir(), `agent-hud-${randomUUID()}.txt`);
  fs.writeFileSync(promptFile, prompt, { encoding: 'utf8', flag: 'wx' });
  return new Promise((resolve, reject) => {
    execFile(powershellPath, [
      '-NoLogo', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-STA',
      '-File', VSCODE_BRIDGE_FILE, '-PromptFile', promptFile
    ], {
      windowsHide: true,
      timeout: 20000
    }, (error, stdout, stderr) => {
      try {
        fs.unlinkSync(promptFile);
      } catch (cleanupError) {
        if (cleanupError.code !== 'ENOENT') {
          console.error('Unable to remove temporary VS Code prompt file:', cleanupError);
        }
      }
      if (error) {
        const detail = stderr.trim() || stdout.trim();
        reject(new Error(detail || '無法將訊息送到 VS Code；請確認 agent-hud 視窗及目標 Chat 已開啟'));
        return;
      }
      resolve();
    });
  });
}

let vscodeSendQueue = Promise.resolve();
function queueVscodeChatSend(prompt) {
  const pendingSend = vscodeSendQueue.then(() => sendToVscodeChat(prompt));
  vscodeSendQueue = pendingSend.catch(() => {});
  return pendingSend;
}

const DEFAULT_DATA = {
  agents: [
    { id: 'copilot',     name: 'Copilot',     status: 'idle', task: '等待指派任務...', progress: 0, updatedAt: '' },
    { id: 'antigravity', name: 'Antigravity', status: 'idle', task: '等待指派任務...', progress: 0, updatedAt: '' },
    { id: 'gemini',      name: 'Gemini',      status: 'idle', task: '等待指派任務...', progress: 0, updatedAt: '' },
    { id: 'muse',        name: 'Muse',        status: 'idle', task: '等待指派任務...', progress: 0, updatedAt: '' }
  ]
};

if (!fs.existsSync(STATUS_FILE)) {
  fs.writeFileSync(STATUS_FILE, JSON.stringify(DEFAULT_DATA, null, 2), 'utf8');
}

let clients = [];
let latestMetrics = {
  cpu: 0,
  ram: 0,
  ramText: '-- / -- GB',
  diskActive: null,
  diskActiveText: '讀取中...',
  networkSend: null,
  networkReceive: null,
  networkText: '讀取中...',
  gpu: null,
  gpuText: '偵測中...'
};

// --- CPU 計算 ---
let prevCpu = os.cpus();
function getCpuUsage() {
  const currCpu = os.cpus();
  let idleDiff = 0, totalDiff = 0;
  for (let i = 0; i < currCpu.length; i++) {
    const p = prevCpu[i].times;
    const c = currCpu[i].times;
    const prevTotal = p.user + p.nice + p.sys + p.idle + p.irq;
    const currTotal = c.user + c.nice + c.sys + c.idle + c.irq;
    idleDiff += (c.idle - p.idle);
    totalDiff += (currTotal - prevTotal);
  }
  prevCpu = currCpu;
  return totalDiff > 0 ? Math.round((1 - idleDiff / totalDiff) * 100) : 0;
}

// --- C: 磁碟活動時間 ---
function pollDiskActivity() {
  execFile('powershell', [
    '-NoProfile', '-Command',
    "$value = (Get-Counter '\\LogicalDisk(C:)\\% Disk Time' -SampleInterval 1 -MaxSamples 1 -ErrorAction Stop).CounterSamples[0].CookedValue; [math]::Round([math]::Min(100, [math]::Max(0, $value)))"
  ], { timeout: 4000 }, (err, stdout) => {
    const output = (stdout || '').trim();
    const value = Number(output);
    if (err || !output || !Number.isFinite(value)) {
      latestMetrics.diskActive = null;
      latestMetrics.diskActiveText = '無法取得活動時間';
      return;
    }
    latestMetrics.diskActive = Math.min(100, Math.max(0, value));
    latestMetrics.diskActiveText = '磁碟活動時間';
  });
}

// --- 實體網路介面傳送／接收速率 ---
let previousNetworkSample = null;
function pollNetwork() {
  const command = "$ErrorActionPreference = 'Stop'; $adapters = @(Get-NetAdapter -Physical | Where-Object { $_.Status -eq 'Up' }); if ($adapters.Count -eq 0) { Write-Output '0,0,0'; exit }; $stats = @($adapters | Get-NetAdapterStatistics); $sent = ($stats | Measure-Object -Property SentBytes -Sum).Sum; $received = ($stats | Measure-Object -Property ReceivedBytes -Sum).Sum; Write-Output ($sent.ToString() + ',' + $received.ToString() + ',' + $adapters.Count)";
  execFile('powershell', ['-NoProfile', '-Command', command], { timeout: 4000 }, (err, stdout) => {
    const values = (stdout || '').trim().split(',').map(Number);
    const [sent, received, adapterCount] = values;
    if (err || values.length !== 3 || !values.every(Number.isFinite) ||
        sent < 0 || received < 0 || adapterCount < 0) {
      previousNetworkSample = null;
      latestMetrics.networkSend = null;
      latestMetrics.networkReceive = null;
      latestMetrics.networkText = '無法取得網路速率';
      return;
    }

    const sampledAt = Date.now();
    if (previousNetworkSample && sampledAt > previousNetworkSample.sampledAt) {
      const elapsed = sampledAt - previousNetworkSample.sampledAt;
      latestMetrics.networkSend = Math.round(Math.max(0, (sent - previousNetworkSample.sent) * 1000 / elapsed));
      latestMetrics.networkReceive = Math.round(Math.max(0, (received - previousNetworkSample.received) * 1000 / elapsed));
    } else {
      latestMetrics.networkSend = null;
      latestMetrics.networkReceive = null;
    }
    previousNetworkSample = { sent, received, sampledAt };
    latestMetrics.networkText = adapterCount > 0 ? `${adapterCount} 個啟用的實體介面` : '沒有啟用的實體介面';
  });
}

// --- GPU 計算（優先 nvidia-smi，失敗則改用 Windows Counter）---
let useNvidiaSmi = true;
function pollGpu() {
  if (useNvidiaSmi) {
    execFile('nvidia-smi', [
      '--query-gpu=utilization.gpu,temperature.gpu',
      '--format=csv,noheader,nounits'
    ], { timeout: 2000 }, (err, stdout) => {
      if (!err && stdout.trim()) {
        const [util, temp] = stdout.trim().split('\n')[0].split(',').map(s => Number(s.trim()));
        latestMetrics.gpu = isNaN(util) ? 0 : util;
        latestMetrics.gpuText = isNaN(temp) ? 'NVIDIA 顯示卡' : `${temp}°C`;
      } else {
        useNvidiaSmi = false;
        pollGpuFallback();
      }
    });
  } else {
    pollGpuFallback();
  }
}

function pollGpuFallback() {
  execFile('powershell', [
    '-NoProfile', '-Command',
    "$c = (Get-Counter '\\GPU Engine(*engtype_3D)\\Utilization Percentage' -ErrorAction SilentlyContinue).CounterSamples; if($c){ [math]::Round(($c | Measure-Object CookedValue -Sum).Sum) } else { -1 }"
  ], { timeout: 3000 }, (err, stdout) => {
    const val = Number((stdout || '').trim());
    if (!err && val >= 0) {
      latestMetrics.gpu = Math.min(100, val);
      latestMetrics.gpuText = '3D 圖形引擎';
    } else {
      latestMetrics.gpu = 0;
      latestMetrics.gpuText = '無法取得';
    }
  });
}

function broadcastEvent(eventName, data) {
  const payload = `event: ${eventName}\ndata: ${JSON.stringify(data)}\n\n`;
  clients.forEach(res => res.write(payload));
}

// 每 2 秒更新 CPU / RAM / GPU
setInterval(() => {
  const totalMem = os.totalmem();
  const usedMem = totalMem - os.freemem();
  latestMetrics.cpu = getCpuUsage();
  latestMetrics.ram = Math.round((usedMem / totalMem) * 100);
  latestMetrics.ramText = `${(usedMem / 1073741824).toFixed(1)} / ${(totalMem / 1073741824).toFixed(0)} GB`;
  pollNetwork();
  pollGpu();
  broadcastEvent('metrics', latestMetrics);
}, 2000);

// 啟動時與每 5 秒更新一次磁碟活動時間
pollDiskActivity();
setInterval(pollDiskActivity, 5000);

function readStatus() {
  try {
    const data = JSON.parse(fs.readFileSync(STATUS_FILE, 'utf8'));
    if (!Array.isArray(data.agents)) return null;
    data.agents.forEach(agent => {
      if (!Array.isArray(agent.tasks)) {
        agent.tasks = [{
          id: 'default',
          task: agent.task || '等待指派任務...',
          status: agent.status || 'idle',
          progress: agent.progress || 0,
          updatedAt: agent.updatedAt || ''
        }];
      }
      agent.tasks.forEach(task => {
        if (!Array.isArray(task.messages)) task.messages = [];
        if (!Array.isArray(task.pendingReplies)) task.pendingReplies = [];
        if (typeof task.summary !== 'string') task.summary = '';
      });
    });
    return data;
  }
  catch { return null; }
}

async function requestChatProvider(provider, prompt, conversationId) {
  if (provider === 'copilot') {
    return requestCopilotProvider(prompt, conversationId);
  }

  const config = provider === 'muse'
    ? {
        apiKey: process.env.MODEL_API_KEY,
        url: 'https://api.meta.ai/v1/responses',
        model: 'muse-spark-1.3',
        conversationField: 'previous_response_id',
        apiKeyHeader: 'Authorization'
      }
    : {
        apiKey: process.env.GEMINI_API_KEY,
        url: 'https://generativelanguage.googleapis.com/v1beta/interactions',
        model: 'gemini-4-hydrogen',
        conversationField: 'previous_interaction_id',
        apiKeyHeader: 'x-goog-api-key'
      };

  if (!config.apiKey) {
    const error = new Error(`尚未設定${provider === 'muse' ? ' Muse' : ' Gemini'} 服務金鑰`);
    error.statusCode = 503;
    throw error;
  }

  const requestBody = { model: config.model, input: prompt };
  if (conversationId) requestBody[config.conversationField] = conversationId;
  const headers = { 'Content-Type': 'application/json' };
  headers[config.apiKeyHeader] = config.apiKeyHeader === 'Authorization'
    ? `Bearer ${config.apiKey}`
    : config.apiKey;

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 30000);
  let response;
  let responseText;
  try {
    response = await fetch(config.url, {
      method: 'POST',
      headers,
      body: JSON.stringify(requestBody),
      signal: controller.signal
    });
    responseText = await response.text();
  } finally {
    clearTimeout(timeout);
  }

  let result;
  try { result = JSON.parse(responseText); }
  catch { result = null; }

  if (!response.ok) {
    const message = result && result.error && result.error.message;
    throw new Error(`聊天服務回應失敗（狀態代碼 ${response.status}）${message ? `：${message}` : ''}`);
  }

  const reply = provider === 'muse'
    ? (result.output || [])
      .filter(item => item.type === 'message' && item.role === 'assistant')
      .flatMap(item => item.content || [])
      .filter(item => item.type === 'output_text')
      .map(item => item.text)
      .join('\n')
    : (result.steps || [])
      .filter(step => step.type === 'model_output')
      .flatMap(step => step.content || [])
      .filter(item => item.type === 'text')
      .map(item => item.text)
      .join('\n');

  if (!reply || typeof result.id !== 'string') {
    throw new Error('聊天服務回覆格式無法識別');
  }
  return { reply, conversationId: result.id };
}

function supportsCopilotSdkNodeVersion(version = process.versions.node) {
  const [major, minor] = version.split('.').map(Number);
  return (major === 20 && minor >= 19) || major >= 22 && (major > 22 || minor >= 12);
}

const copilotSdkInstalled = fs.existsSync(path.join(__dirname, 'node_modules', '@microsoft', 'copilot-sdk'));
const copilotSessions = new Map();
let copilotClientPromise = null;

function getCopilotRuntimeEnv() {
  const env = { ...process.env };
  const ghCliDirectory = path.join(process.env.ProgramFiles || 'C:\\Program Files', 'GitHub CLI');
  if (fs.existsSync(path.join(ghCliDirectory, 'gh.exe'))) {
    env.PATH = [env.PATH, ghCliDirectory].filter(Boolean).join(path.delimiter);
  }
  return env;
}

async function getCopilotClient() {
  if (!supportsCopilotSdkNodeVersion()) {
    const error = new Error('Copilot SDK 需要 Node.js 20.19+ 或 22.12+。');
    error.statusCode = 503;
    throw error;
  }
  if (!copilotSdkInstalled) {
    const error = new Error('尚未安裝 Copilot SDK，請在專案資料夾執行 npm install。');
    error.statusCode = 503;
    throw error;
  }
  if (!copilotClientPromise) {
    copilotClientPromise = (async () => {
      const { CopilotClient, RuntimeConnection } = await import('@microsoft/copilot-sdk');
      const client = new CopilotClient({
        runtime: RuntimeConnection.forSpawnedStdio({
          env: getCopilotRuntimeEnv(),
          baseDirectory: path.join(os.homedir(), '.copilot')
        }),
        mode: 'empty',
        github: { useLoggedInUser: true, telemetryEnabled: false }
      });
      await client.start();
      return client;
    })().catch(error => {
      copilotClientPromise = null;
      throw error;
    });
  }
  return copilotClientPromise;
}

async function requestCopilotProvider(prompt, conversationId) {
  const client = await getCopilotClient();
  let session = conversationId ? copilotSessions.get(conversationId) : null;
  if (!session && conversationId) {
    session = await client.resumeSession(conversationId, {
      github: { telemetryEnabled: false },
      tools: { availableTools: [] }
    });
    copilotSessions.set(session.sessionId, session);
  } else if (!session) {
    session = await client.createSession({
      github: { telemetryEnabled: false },
      tools: { availableTools: [] }
    });
    copilotSessions.set(session.sessionId, session);
  }

  let response;
  try {
    response = await session.sendAndWait({ prompt }, 120000);
  } catch (error) {
    if (/not signed in/i.test(error.message)) {
      const authError = new Error('Copilot SDK 未找到可用的 GitHub 登入。它不會共用 copilot login 狀態；請以 GitHub CLI 執行 gh auth login 後重試。');
      authError.statusCode = 401;
      throw authError;
    }
    throw error;
  }
  const reply = response && response.data && response.data.content;
  if (typeof reply !== 'string' || !reply.trim()) {
    throw new Error('Copilot SDK 未傳回可顯示的文字回覆');
  }
  return { reply: reply.trim(), conversationId: session.sessionId };
}

let watchTimer = null;
fs.watch(STATUS_FILE, () => {
  clearTimeout(watchTimer);
  watchTimer = setTimeout(() => {
    const data = readStatus();
    if (data) broadcastEvent('agents', data);
  }, 100);
});

const server = http.createServer(async (req, res) => {
  if (req.url.startsWith('/api/chat') && req.headers.origin &&
      !['http://localhost:3456', 'http://127.0.0.1:3456'].includes(req.headers.origin)) {
    res.writeHead(403, { 'Content-Type': 'application/json; charset=utf-8' });
    return res.end(JSON.stringify({ error: '聊天請求必須從本機介面送出' }));
  }

  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Methods', 'GET, POST, OPTIONS');
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type');
  if (req.method === 'OPTIONS') { res.writeHead(204); return res.end(); }

  if (req.url === '/api/chat/config' && req.method === 'GET') {
    let copilotAuthenticated = null;
    if (copilotSdkInstalled && supportsCopilotSdkNodeVersion()) {
      try {
        const client = await getCopilotClient();
        const authStatus = await client.getAuthStatus();
        copilotAuthenticated = authStatus.isAuthenticated;
      } catch (error) {
        const statusCode = error.statusCode || 503;
        res.writeHead(statusCode, { 'Content-Type': 'application/json; charset=utf-8' });
        return res.end(JSON.stringify({ error: error.message || '無法檢查 Copilot 登入狀態' }));
      }
    }
    res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });
    return res.end(JSON.stringify({
      muse: Boolean(process.env.MODEL_API_KEY),
      gemini: Boolean(process.env.GEMINI_API_KEY),
      copilot: {
        installed: copilotSdkInstalled,
        nodeSupported: supportsCopilotSdkNodeVersion(),
        authenticated: copilotAuthenticated
      }
    }));
  }

  if (req.url === '/api/chat' && req.method === 'POST') {
    let body = '';
    let tooLarge = false;
    req.on('data', chunk => {
      body += chunk;
      if (body.length > 20000 && !tooLarge) {
        tooLarge = true;
        res.writeHead(413, { 'Content-Type': 'application/json; charset=utf-8' });
        res.end(JSON.stringify({ error: '聊天訊息過長，請縮短後再送出' }));
      }
    });
    req.on('end', async () => {
      if (tooLarge) return;
      try {
        const request = JSON.parse(body);
        const provider = request.provider;
        const prompt = typeof request.prompt === 'string' ? request.prompt.trim() : '';
        const conversationId = typeof request.conversationId === 'string' ? request.conversationId : '';
        if (!['muse', 'gemini', 'copilot'].includes(provider) || !prompt || prompt.length > 12000) {
          res.writeHead(400, { 'Content-Type': 'application/json; charset=utf-8' });
          return res.end(JSON.stringify({ error: '請選擇聊天服務，並輸入不超過 12,000 字的訊息' }));
        }
        const result = await requestChatProvider(provider, prompt, conversationId);
        res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });
        res.end(JSON.stringify(result));
      } catch (error) {
        const statusCode = error.statusCode || (error instanceof SyntaxError ? 400 : 502);
        res.writeHead(statusCode, { 'Content-Type': 'application/json; charset=utf-8' });
        res.end(JSON.stringify({ error: error.message || '聊天請求失敗，請稍後再試' }));
      }
    });
    return;
  }

  if (req.url === '/' && req.method === 'GET') {
    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
    return res.end(fs.readFileSync(HTML_FILE, 'utf8'));
  }

  if (req.url === '/events' && req.method === 'GET') {
    res.writeHead(200, {
      'Content-Type': 'text/event-stream',
      'Cache-Control': 'no-cache',
      'Connection': 'keep-alive'
    });
    clients.push(res);
    const current = readStatus();
    if (current) res.write(`event: agents\ndata: ${JSON.stringify(current)}\n\n`);
    res.write(`event: metrics\ndata: ${JSON.stringify(latestMetrics)}\n\n`);
    req.on('close', () => { clients = clients.filter(c => c !== res); });
    return;
  }

  if (req.url.startsWith('/api/replies') && req.method === 'GET') {
    const url = new URL(req.url, 'http://127.0.0.1');
    const data = readStatus();
    const agent = data && data.agents.find(item => item.id === url.searchParams.get('id'));
    const task = agent && agent.tasks.find(item => item.id === url.searchParams.get('taskId'));
    if (!task) {
      res.writeHead(404, { 'Content-Type': 'application/json; charset=utf-8' });
      return res.end(JSON.stringify({ error: '找不到指定任務' }));
    }
    res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });
    return res.end(JSON.stringify({ replies: task.pendingReplies }));
  }

  if (req.url === '/api/replies' && ['POST', 'DELETE'].includes(req.method)) {
    let body = '';
    req.on('data', chunk => body += chunk);
    req.on('end', async () => {
      try {
        const request = JSON.parse(body);
        const data = readStatus();
        const agent = data && data.agents.find(item => item.id === request.id);
        const task = agent && agent.tasks.find(item => item.id === request.taskId);
        if (!task) {
          res.writeHead(404, { 'Content-Type': 'application/json; charset=utf-8' });
          return res.end(JSON.stringify({ error: '找不到指定任務' }));
        }

        if (req.method === 'POST') {
          const text = typeof request.text === 'string' ? request.text.trim() : '';
          if (!text || text.length > 30000) {
            res.writeHead(400, { 'Content-Type': 'application/json; charset=utf-8' });
            return res.end(JSON.stringify({ error: '回覆不可為空或超過 30,000 字元' }));
          }
          if (request.forwardToVscode !== undefined && typeof request.forwardToVscode !== 'boolean') {
            res.writeHead(400, { 'Content-Type': 'application/json; charset=utf-8' });
            return res.end(JSON.stringify({ error: 'VS Code 轉送選項格式無效' }));
          }
          let choiceMessage = null;
          if (request.choiceMessageId !== undefined) {
            choiceMessage = typeof request.choiceMessageId === 'string'
              ? task.messages.find(message => message.id === request.choiceMessageId)
              : null;
            if (!choiceMessage || choiceMessage.role !== 'assistant' ||
                !Array.isArray(choiceMessage.choices) || !choiceMessage.choices.includes(text)) {
              res.writeHead(400, { 'Content-Type': 'application/json; charset=utf-8' });
              return res.end(JSON.stringify({ error: '所選回覆選項無效或已不存在' }));
            }
          }
          const forwardToVscode = request.forwardToVscode === true;
          if (forwardToVscode) {
            try {
              await queueVscodeChatSend(text);
            } catch (error) {
              res.writeHead(502, { 'Content-Type': 'application/json; charset=utf-8' });
              return res.end(JSON.stringify({ error: error.message || 'VS Code 轉送失敗' }));
            }
          }
          const reply = {
            id: randomUUID(),
            text,
            createdAt: new Date().toISOString(),
            ...(choiceMessage ? { choiceMessageId: choiceMessage.id } : {})
          };
          task.messages.push({
            id: reply.id,
            role: 'user',
            text,
            source: forwardToVscode ? 'vscode-chat' : 'hud',
            createdAt: reply.createdAt,
            ...(choiceMessage ? { choiceMessageId: choiceMessage.id } : {})
          });
          if (!forwardToVscode) task.pendingReplies.push(reply);
          task.updatedAt = new Date().toLocaleTimeString('zh-TW', { hour12: false });
          fs.writeFileSync(STATUS_FILE, JSON.stringify(data, null, 2), 'utf8');
          res.writeHead(201, { 'Content-Type': 'application/json; charset=utf-8' });
          return res.end(JSON.stringify({ ok: true, reply, forwarded: forwardToVscode }));
        }

        const replyIds = Array.isArray(request.replyIds) ? request.replyIds : [];
        task.pendingReplies = task.pendingReplies.filter(reply => !replyIds.includes(reply.id));
        fs.writeFileSync(STATUS_FILE, JSON.stringify(data, null, 2), 'utf8');
        res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });
        res.end(JSON.stringify({ ok: true }));
      } catch {
        res.writeHead(400, { 'Content-Type': 'application/json; charset=utf-8' });
        res.end(JSON.stringify({ error: '資料格式錯誤' }));
      }
    });
    return;
  }

  if (req.url === '/api/status' && req.method === 'GET') {
    const data = readStatus();
    if (!data) {
      res.writeHead(500, { 'Content-Type': 'application/json; charset=utf-8' });
      return res.end(JSON.stringify({ error: '無法讀取代理狀態資料' }));
    }
    res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });
    return res.end(JSON.stringify(data));
  }

  if (req.url === '/api/status' && ['POST', 'DELETE'].includes(req.method)) {
    let body = '';
    req.on('data', chunk => body += chunk);
    req.on('end', () => {
      try {
        const update = JSON.parse(body);
        const data = readStatus() || DEFAULT_DATA;
        const target = data.agents.find(a => a.id === update.id);
        if (!target) {
          res.writeHead(404, { 'Content-Type': 'application/json; charset=utf-8' });
          return res.end(JSON.stringify({ error: '找不到指定代理' }));
        }

        if (!Array.isArray(target.tasks)) target.tasks = [];
        const taskId = typeof update.taskId === 'string' && update.taskId.trim()
          ? update.taskId.trim()
          : 'default';
        if (taskId.length > 120) {
          res.writeHead(400, { 'Content-Type': 'application/json; charset=utf-8' });
          return res.end(JSON.stringify({ error: 'taskId 不可超過 120 字元' }));
        }

        const taskIndex = target.tasks.findIndex(task => task.id === taskId);
        if (req.method === 'DELETE') {
          if (taskIndex === -1) {
            res.writeHead(404, { 'Content-Type': 'application/json; charset=utf-8' });
            return res.end(JSON.stringify({ error: '找不到指定任務' }));
          }
          target.tasks.splice(taskIndex, 1);
        } else {
          const validStatuses = ['idle', 'working', 'waiting', 'done'];
          if (update.status !== undefined && !validStatuses.includes(update.status)) {
            res.writeHead(400, { 'Content-Type': 'application/json; charset=utf-8' });
            return res.end(JSON.stringify({ error: '任務狀態無效' }));
          }
          if (update.progress !== undefined && !Number.isFinite(Number(update.progress))) {
            res.writeHead(400, { 'Content-Type': 'application/json; charset=utf-8' });
            return res.end(JSON.stringify({ error: '任務進度必須是數字' }));
          }
          if (update.task !== undefined &&
              (typeof update.task !== 'string' || update.task.length > 500)) {
            res.writeHead(400, { 'Content-Type': 'application/json; charset=utf-8' });
            return res.end(JSON.stringify({ error: '任務文字不可超過 500 字元' }));
          }

          let task = taskIndex === -1 ? null : target.tasks[taskIndex];
          if (!task) {
            if (typeof update.task !== 'string' || !update.task.trim()) {
              res.writeHead(404, { 'Content-Type': 'application/json; charset=utf-8' });
              return res.end(JSON.stringify({ error: '新任務需要提供 task 內容' }));
            }
            task = {
              id: taskId, task: update.task.trim(), status: 'idle', progress: 0,
              updatedAt: '', summary: '', messages: [], pendingReplies: []
            };
            target.tasks.push(task);
          }
          if (update.status !== undefined) task.status = update.status;
          if (update.task !== undefined) task.task = update.task;
          if (update.progress !== undefined) task.progress = Math.max(0, Math.min(100, Number(update.progress)));
          if (update.summary !== undefined) {
            if (typeof update.summary !== 'string' || update.summary.length > 30000) {
              res.writeHead(400, { 'Content-Type': 'application/json; charset=utf-8' });
              return res.end(JSON.stringify({ error: '結論不可超過 30,000 字元' }));
            }
            task.summary = update.summary;
          }
          if (update.messages !== undefined) {
            if (!Array.isArray(update.messages) || update.messages.length > 100) {
              res.writeHead(400, { 'Content-Type': 'application/json; charset=utf-8' });
              return res.end(JSON.stringify({ error: 'messages 必須是最多 100 則訊息的陣列' }));
            }
            for (const message of update.messages) {
              if (!message || !['user', 'assistant'].includes(message.role) ||
                  typeof message.text !== 'string' || message.text.length > 30000) {
                res.writeHead(400, { 'Content-Type': 'application/json; charset=utf-8' });
                return res.end(JSON.stringify({ error: '對話訊息格式無效' }));
              }
              if (message.choices !== undefined &&
                  (message.role !== 'assistant' || !Array.isArray(message.choices) ||
                   message.choices.length === 0 || message.choices.length > 8 ||
                   message.choices.some(choice => typeof choice !== 'string' || !choice.trim() || choice.length > 200))) {
                res.writeHead(400, { 'Content-Type': 'application/json; charset=utf-8' });
                return res.end(JSON.stringify({ error: '回覆選項格式無效；最多 8 個，每個不可超過 200 字元' }));
              }
            }
            const knownIds = new Set(task.messages.map(message => message.id).filter(Boolean));
            update.messages.forEach(message => {
              const id = typeof message.id === 'string' && message.id.trim()
                ? message.id.trim()
                : randomUUID();
              if (knownIds.has(id)) return;
              knownIds.add(id);
              task.messages.push({
                id,
                role: message.role,
                text: message.text,
                source: message.role === 'assistant' ? 'copilot' : 'copilot-user',
                createdAt: typeof message.createdAt === 'string' ? message.createdAt : new Date().toISOString(),
                ...(message.choices ? { choices: message.choices.map(choice => choice.trim()) } : {})
              });
            });
          }
          task.updatedAt = new Date().toLocaleTimeString('zh-TW', { hour12: false });

          if (taskId === 'default') {
            target.status = task.status;
            target.task = task.task;
            target.progress = task.progress;
            target.updatedAt = task.updatedAt;
          }
        }

        fs.writeFileSync(STATUS_FILE, JSON.stringify(data, null, 2), 'utf8');
        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ ok: true, taskId }));
      } catch {
        res.writeHead(400);
        res.end(JSON.stringify({ error: '資料格式錯誤' }));
      }
    });
    return;
  }

  res.writeHead(404);
  res.end('Not found');
});

server.listen(PORT, '127.0.0.1', () => {
  console.log(`✅ 人工智能代理面板及系統監控已啟動: http://localhost:${PORT}`);
});