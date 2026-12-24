let _sessionToken: string | null = null;
let _pendingToken: Promise<string> | null = null;

export async function getSessionToken(forceRefresh = false): Promise<string> {
  if (_sessionToken && !forceRefresh) return _sessionToken;
  if (_pendingToken && !forceRefresh) return _pendingToken;
  _pendingToken = fetch('/api/jarvis/session')
    .then(async (r) => {
      if (!r.ok) return '';
      const d = await r.json().catch(() => ({}));
      const tok = typeof d.token === 'string' ? d.token : '';
      _sessionToken = tok;
      return tok;
    })
    .catch(() => '')
    .finally(() => {
      _pendingToken = null;
    });
  return _pendingToken ?? '';
}

export async function jarvisFetch(input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> {
  const method = (init.method || 'GET').toUpperCase();
  const needsToken = ['POST', 'PUT', 'DELETE', 'PATCH'].includes(method);
  const headers = new Headers(init.headers || undefined);

  if (needsToken) {
    const tok = await getSessionToken();
    if (tok) headers.set('X-Jarvis-Token', tok);
  }

  const res = await fetch(input, { ...init, headers });
  if (needsToken && res.status === 403) {
    const fresh = await getSessionToken(true);
    if (fresh) {
      headers.set('X-Jarvis-Token', fresh);
      return fetch(input, { ...init, headers });
    }
  }
  return res;
}
