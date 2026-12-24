(() => {
  if (window.__JARVIS_CHAT_ADAPTER_LOADED__) return;
  window.__JARVIS_CHAT_ADAPTER_LOADED__ = true;

  function detectProvider() {
    const h = location.hostname;
    if (h === 'gemini.google.com') return 'gemini';
    if (h === 'grok.com' || h === 'x.com') return 'grok';
    if (h === 'muse.ai') return 'muse';
    return null;
  }

  const provider = detectProvider();

  function connectKeepalive() {
    try {
      const port = chrome.runtime.connect({ name: 'jarvis-keepalive' });
      port.onDisconnect.addListener(() => {
        setTimeout(connectKeepalive, 5000);
      });
    } catch {
      // ignore if extension context invalidated
    }
  }
  connectKeepalive();

  function isVisible(el) {
    if (!el) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== 'hidden';
  }

  function findComposer() {
    const selectors =
      provider === 'gemini'
        ? [
            'rich-textarea .ql-editor[contenteditable="true"]',
            'div.ql-editor[contenteditable="true"]',
            '[role="textbox"][aria-label*="Gemini"]',
            '[role="textbox"][contenteditable="true"]',
            'rich-textarea [contenteditable="true"]',
          ]
        : provider === 'grok'
          ? ['textarea[placeholder*="Ask"]', 'textarea[aria-label*="Grok"]', 'textarea', '[role="textbox"][contenteditable="true"]']
          : ['textarea[aria-label="Message"]', 'textarea', '[role="textbox"][contenteditable="true"]'];
    for (const sel of selectors) {
      const el = [...document.querySelectorAll(sel)].find(isVisible);
      if (el) return el;
    }
    return null;
  }

  function findSendButton() {
    const selectors = [
      'button.send-button',
      'button[data-test-id="send-button"]',
      'button[aria-label="Send message"]',
      'button[aria-label="Send"]',
      'button[aria-label*="傳送"]',
      'button[aria-label*="發送"]',
      'button[aria-label*="提交"]',
      'button[aria-label*="Submit"]',
      'button[type="submit"]',
    ];
    for (const sel of selectors) {
      const btn = [...document.querySelectorAll(sel)].find(
        (b) => isVisible(b) && !b.disabled && b.getAttribute('aria-disabled') !== 'true',
      );
      if (btn) return btn;
    }
    return null;
  }

  function setComposerValue(el, value) {
    el.focus();
    if (el.tagName === 'TEXTAREA') {
      const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value')?.set;
      if (setter) setter.call(el, value);
      else el.value = value;
      el.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'insertText', data: value }));
      return;
    }
    document.execCommand('selectAll', false);
    const ok = document.execCommand('insertText', false, value);
    if (!ok) {
      el.textContent = value;
      el.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'insertText', data: value }));
    }
  }

  function getGeminiResponseTexts() {
    let nodes = [...document.querySelectorAll('model-response message-content, model-response .markdown, message-content.model-response-text')];
    if (nodes.length === 0) {
      nodes = [...document.querySelectorAll('model-response')];
    }
    return nodes
      .map((n) => (n.innerText || '').replace(/^(?:顯示思考過程|Show thinking)\s*/i, '').trim())
      .filter(Boolean);
  }

  function readConversationText() {
    const region =
      provider === 'muse'
        ? document.querySelector('[role="log"][aria-label="Chat messages"]') || document.body
        : document.querySelector('main') || document.body;
    return region ? region.innerText : '';
  }

  function isGenerating() {
    return [...document.querySelectorAll('button')].some(
      (b) => isVisible(b) && /stop|停止/i.test(`${b.getAttribute('aria-label') || ''} ${b.title || ''}`),
    );
  }

  function extractReply(text, prompt) {
    let idx = text.lastIndexOf(prompt);
    let offset = prompt.length;
    if (idx < 0) {
      const lastLine = prompt.split(/\r?\n/).map((s) => s.trim()).filter(Boolean).pop() || '';
      if (lastLine) {
        idx = text.lastIndexOf(lastLine);
        offset = lastLine.length;
      }
    }
    if (idx >= 0) {
      return text
        .slice(idx + offset)
        .replace(/^\s+/, '')
        .replace(/(?:Copy response|React|Reply|More options|Share response)\s*$/i, '')
        .trim();
    }
    return '';
  }

  const delay = (ms) => new Promise((r) => setTimeout(r, ms));

  async function sendPrompt(prompt) {
    const composer = findComposer();
    if (!composer) throw new Error('找不到網頁輸入框，請確認已登入並開啟對話頁');

    const beforeList = provider === 'gemini' ? getGeminiResponseTexts() : [];
    const beforeCount = beforeList.length;
    const beforeLast = beforeCount > 0 ? beforeList[beforeCount - 1] : '';
    const baseline = readConversationText();

    setComposerValue(composer, prompt);
    let sendBtn = null;
    for (let i = 0; i < 25 && !sendBtn; i++) {
      sendBtn = findSendButton();
      if (!sendBtn) await delay(100);
    }
    if (!sendBtn) {
      composer.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', shiftKey: false, bubbles: true }));
    } else {
      sendBtn.click();
    }

    const startedAt = Date.now();
    let latest = '';
    let stableSince = 0;
    while (Date.now() - startedAt < 110000) {
      let reply = '';
      if (provider === 'gemini') {
        const curList = getGeminiResponseTexts();
        if (curList.length > beforeCount || (curList.length > 0 && curList[curList.length - 1] !== beforeLast)) {
          reply = curList[curList.length - 1];
        }
      }
      if (!reply) {
        const text = readConversationText();
        if (text !== baseline) {
          reply = extractReply(text, prompt);
        }
      }
      if (reply && reply !== latest) {
        latest = reply;
        stableSince = Date.now();
      }
      if (latest && Date.now() - stableSince >= 2200 && !isGenerating()) {
        return latest.slice(0, 30000);
      }
      await delay(300);
    }
    if (latest) return latest.slice(0, 30000);
    throw new Error('等待網頁回覆逾時');
  }

  function extractGeminiStructuredPayload() {
    const responses = [...document.querySelectorAll('model-response')];
    const latestNode = responses.length > 0 ? responses[responses.length - 1] : null;
    if (!latestNode) return { raw_text: '', prose_text: '', visuals: [] };

    const raw_text = (latestNode.innerText || '').replace(/^(?:顯示思考過程|Show thinking)\s*/i, '').trim();
    const visuals = [];

    for (const tbl of latestNode.querySelectorAll('table')) {
      const rowsAll = [...tbl.querySelectorAll('tr')].map((tr) =>
        [...tr.querySelectorAll('th, td')].map((cell) => (cell.innerText || '').trim()),
      );
      if (rowsAll.length >= 2) {
        visuals.push({
          kind: 'table',
          title: '',
          headers: rowsAll[0],
          rows: rowsAll.slice(1).filter((r) => r.some(Boolean)),
        });
      }
    }

    for (const canvas of latestNode.querySelectorAll('canvas')) {
      if (canvas.width >= 180 && canvas.height >= 100) {
        try {
          visuals.push({ kind: 'image', title: '圖表投影', src: canvas.toDataURL('image/png') });
        } catch {
          // ignore tainted canvas
        }
      }
    }

    for (const img of latestNode.querySelectorAll('img')) {
      if (
        img.naturalWidth >= 220 &&
        img.naturalHeight >= 130 &&
        img.src &&
        (img.src.startsWith('http') || img.src.startsWith('data:'))
      ) {
        visuals.push({ kind: 'image', title: img.alt || '圖表投影', src: img.src });
      }
    }

    const proseNodes = [...latestNode.querySelectorAll('message-content p, .markdown p, message-content li, .markdown li')].filter(
      (el) => !el.closest('table') && !el.closest('button') && !el.closest('[class*="weather"]'),
    );
    const prose_text = proseNodes
      .map((el) => (el.innerText || '').trim())
      .filter((t) => t && !/^Google$/i.test(t))
      .join('\n')
      .trim();

    return { raw_text, prose_text, visuals };
  }

  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    if (msg.type !== 'jarvis-send-prompt' || msg.provider !== provider) return false;
    sendPrompt(msg.prompt)
      .then((reply) => {
        if (provider === 'gemini') {
          const structured = extractGeminiStructuredPayload();
          sendResponse({
            ok: true,
            reply: structured.prose_text || reply,
            raw_text: structured.raw_text || reply,
            visuals: structured.visuals || [],
          });
        } else {
          sendResponse({ ok: true, reply, raw_text: reply, visuals: [] });
        }
      })
      .catch((err) => sendResponse({ ok: false, error: err?.message || '網頁橋接失敗' }));
    return true;
  });
})();
