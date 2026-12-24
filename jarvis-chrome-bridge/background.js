const API_BASE = 'http://127.0.0.1:8000/api/jarvis/web-bridge';
const WS_URL = 'ws://127.0.0.1:8000/api/jarvis/web-bridge/ws';
const CHAT_URLS = [
  'https://gemini.google.com/*',
  'https://grok.com/*',
  'https://x.com/*',
  'https://muse.ai/*',
];

function providerForUrl(value) {
  try {
    const u = new URL(value);
    if (u.hostname === 'gemini.google.com') return 'gemini';
    if (u.hostname === 'grok.com' || (u.hostname === 'x.com' && u.pathname.includes('grok'))) return 'grok';
    if (u.hostname === 'muse.ai') return 'muse';
  } catch {
    return null;
  }
  return null;
}

async function listSupportedTabs() {
  const tabs = await chrome.tabs.query({ url: CHAT_URLS });
  return tabs
    .filter((t) => t.id !== undefined && providerForUrl(t.url))
    .map((t) => ({
      id: t.id,
      provider: providerForUrl(t.url),
      title: t.title || providerForUrl(t.url),
      url: t.url || '',
    }));
}

function sendMessageOnce(tabId, provider, prompt) {
  return new Promise((resolve) => {
    chrome.tabs.sendMessage(
      tabId,
      { type: 'jarvis-send-prompt', provider, prompt },
      (res) => {
        if (chrome.runtime.lastError) {
          resolve({ ok: false, noReceiver: true, error: chrome.runtime.lastError.message });
          return;
        }
        resolve(res || { ok: false, error: '網頁沒有回應' });
      },
    );
  });
}

async function sendToTab(tabId, provider, prompt) {
  const first = await sendMessageOnce(tabId, provider, prompt);
  if (!first.noReceiver) return first;

  try {
    await chrome.scripting.executeScript({
      target: { tabId },
      files: ['chat-adapter.js'],
    });
    await new Promise((r) => setTimeout(r, 350));
    const retry = await sendMessageOnce(tabId, provider, prompt);
    if (!retry.noReceiver) return retry;
  } catch {
    // ignore injection error
  }
  return { ok: false, error: '請重新整理該 Chrome 分頁或桌面程式視窗後再試' };
}

async function handleJob(job) {
  const tabs = await listSupportedTabs();
  const target = tabs.find((t) => t.provider === job.provider);
  if (!target) {
    return { ok: false, error: `Chrome 未開啟 ${job.provider} 分頁或桌面程式` };
  }
  return sendToTab(target.id, job.provider, job.prompt);
}

let ws = null;
let wsConnecting = false;
let reconnectTimer = null;

async function sendWsHeartbeat() {
  if (!ws || ws.readyState !== WebSocket.OPEN) return;
  try {
    const tabs = await listSupportedTabs();
    ws.send(JSON.stringify({ type: 'heartbeat', tabs }));
  } catch {
    // ignore
  }
}

function scheduleReconnect() {
  if (reconnectTimer) return;
  reconnectTimer = setTimeout(() => {
    reconnectTimer = null;
    connectWebSocket();
  }, 3000);
}

function connectWebSocket() {
  if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
    return;
  }
  if (wsConnecting) return;
  wsConnecting = true;
  try {
    const sock = new WebSocket(WS_URL);
    ws = sock;
    sock.onopen = () => {
      wsConnecting = false;
      void sendWsHeartbeat();
    };
    sock.onmessage = async (event) => {
      try {
        const data = JSON.parse(event.data);
        if (data.type === 'job' && data.job && data.job.request_id) {
          const job = data.job;
          const result = await handleJob(job);
          const payload = {
            request_id: job.request_id,
            ok: Boolean(result.ok),
            reply: result.reply || '',
            raw_text: result.raw_text || '',
            visuals: result.visuals || [],
            error: result.error || '',
          };
          if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ type: 'reply', ...payload }));
          } else {
            await fetch(`${API_BASE}/reply`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify(payload),
            });
          }
        }
      } catch {
        // ignore
      }
    };
    sock.onclose = () => {
      wsConnecting = false;
      if (ws === sock) ws = null;
      scheduleReconnect();
    };
    sock.onerror = () => {
      wsConnecting = false;
      try {
        sock.close();
      } catch {
        // ignore
      }
    };
  } catch {
    wsConnecting = false;
    ws = null;
    scheduleReconnect();
  }
}

let polling = false;
async function tick() {
  if (ws && ws.readyState === WebSocket.OPEN) {
    await sendWsHeartbeat();
    return;
  }
  connectWebSocket();
  if (polling) return;
  polling = true;
  try {
    const tabs = await listSupportedTabs();
    await fetch(`${API_BASE}/heartbeat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ tabs }),
    });

    const pollResp = await fetch(`${API_BASE}/poll`);
    if (pollResp.ok) {
      const data = await pollResp.json();
      const job = data.job;
      if (job && job.request_id && job.provider && job.prompt) {
        const result = await handleJob(job);
        await fetch(`${API_BASE}/reply`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            request_id: job.request_id,
            ok: Boolean(result.ok),
            reply: result.reply || '',
            raw_text: result.raw_text || '',
            visuals: result.visuals || [],
            error: result.error || '',
          }),
        });
      }
    }
  } catch {
    // 本機 Jarvis 未啟動時靜默忽略
  } finally {
    polling = false;
  }
}

chrome.runtime.onConnect.addListener((port) => {
  if (port.name === 'jarvis-keepalive') {
    port.onDisconnect.addListener(() => {
      // keepalive port closed
    });
  }
});

chrome.tabs.onUpdated.addListener((_tabId, changeInfo, tab) => {
  if (changeInfo.status === 'complete' && tab.url && providerForUrl(tab.url)) {
    void sendWsHeartbeat();
  }
});

chrome.tabs.onRemoved.addListener(() => {
  void sendWsHeartbeat();
});

chrome.alarms.create('jarvis-bridge-tick', { periodInMinutes: 0.5 });
chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === 'jarvis-bridge-tick') void tick();
});
setInterval(() => {
  void tick();
}, 15000);
connectWebSocket();
void tick();
