const CHAT_URLS = ['https://gemini.google.com/*', 'https://muse.ai/*'];

function providerForUrl(value) {
  try {
    const hostname = new URL(value).hostname;
    if (hostname === 'gemini.google.com') return 'gemini';
    if (hostname === 'muse.ai') return 'muse';
  } catch {
    return null;
  }
  return null;
}

function isHudUrl(value) {
  try {
    const url = new URL(value);
    return (url.origin === 'http://localhost:3456' || url.origin === 'http://127.0.0.1:3456') &&
      url.pathname === '/';
  } catch {
    return false;
  }
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (!sender.tab || !isHudUrl(sender.tab.url)) return false;

  if (message.type === 'list-chat-tabs') {
    chrome.tabs.query({ url: CHAT_URLS }, tabs => {
      if (chrome.runtime.lastError) {
        sendResponse({ ok: false, error: 'Could not list open chat tabs' });
        return;
      }
      sendResponse({
        ok: true,
        tabs: tabs
          .filter(tab => tab.id !== undefined && providerForUrl(tab.url))
          .map(tab => ({
            id: tab.id,
            provider: providerForUrl(tab.url),
            title: tab.title || providerForUrl(tab.url),
            url: tab.url
          }))
      });
    });
    return true;
  }

  if (message.type === 'send-chat-prompt') {
    if (!Number.isInteger(message.tabId) || !['gemini', 'muse'].includes(message.provider) ||
        typeof message.prompt !== 'string' || !message.prompt.trim() || message.prompt.length > 12000) {
      sendResponse({ ok: false, error: 'Invalid chat request' });
      return false;
    }

    chrome.tabs.get(message.tabId, tab => {
      if (chrome.runtime.lastError || !tab || providerForUrl(tab.url) !== message.provider) {
        sendResponse({ ok: false, error: 'The selected chat tab is no longer available' });
        return;
      }
      chrome.tabs.sendMessage(message.tabId, {
        type: 'send-chat-prompt',
        provider: message.provider,
        prompt: message.prompt
      }, result => {
        if (chrome.runtime.lastError) {
          sendResponse({ ok: false, error: 'Refresh the selected chat tab and try again' });
          return;
        }
        if (!result || !result.ok) {
          sendResponse(result || { ok: false, error: 'The chat page returned no response' });
          return;
        }
        chrome.tabs.get(message.tabId, updatedTab => {
          if (chrome.runtime.lastError || !updatedTab) {
            sendResponse({ ok: false, error: 'The chat tab closed before the reply returned' });
            return;
          }
          sendResponse({
            ...result,
            tabId: updatedTab.id,
            tabTitle: updatedTab.title || '',
            tabUrl: updatedTab.url || ''
          });
        });
      });
    });
    return true;
  }

  return false;
});
