window.addEventListener('message', event => {
  if (event.source !== window || event.origin !== window.location.origin ||
      !event.data || event.data.source !== 'agent-hud') return;

  const { requestId, type, ...payload } = event.data;
  if (typeof requestId !== 'string' || !['list-chat-tabs', 'send-chat-prompt'].includes(type)) return;

  chrome.runtime.sendMessage({ type, ...payload }, result => {
    const runtimeError = chrome.runtime.lastError;
    window.postMessage({
      source: 'agent-hud-extension',
      requestId,
      ok: !runtimeError && Boolean(result && result.ok),
      ...(runtimeError ? { error: 'Browser extension could not complete the request' } : result)
    }, window.location.origin);
  });
});
