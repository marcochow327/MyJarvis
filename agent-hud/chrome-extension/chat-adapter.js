const provider = location.hostname === 'gemini.google.com' ? 'gemini' : 'muse';

function isVisible(element) {
  const rect = element.getBoundingClientRect();
  return rect.width > 0 && rect.height > 0 && getComputedStyle(element).visibility !== 'hidden';
}

function findComposer() {
  const selector = provider === 'gemini'
    ? '[role="textbox"][aria-label="Enter a prompt for Gemini"]'
    : 'textarea[aria-label="Message"]';
  return [...document.querySelectorAll(selector)].find(isVisible) || null;
}

function findSendButton() {
  const selector = provider === 'gemini'
    ? 'button[aria-label="Send message"]'
    : 'button[aria-label="Send"]';
  return [...document.querySelectorAll(selector)].find(button => isVisible(button) && !button.disabled) || null;
}

function setComposerValue(composer, value) {
  composer.focus();
  if (provider === 'gemini') {
    document.execCommand('selectAll', false);
    const inserted = document.execCommand('insertText', false, value);
    if (!inserted || !composer.innerText.includes(value.slice(0, 24))) {
      composer.textContent = value;
      composer.dispatchEvent(new InputEvent('input', {
        bubbles: true,
        inputType: 'insertText',
        data: value
      }));
    }
    return;
  }

  const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
  setter.call(composer, value);
  composer.dispatchEvent(new InputEvent('input', {
    bubbles: true,
    inputType: 'insertText',
    data: value
  }));
}

function readConversationText() {
  const region = provider === 'muse'
    ? document.querySelector('[role="log"][aria-label="Chat messages"]')
    : document.querySelector('main');
  return region ? region.innerText : '';
}

function isGenerating() {
  return [...document.querySelectorAll('button')].some(button =>
    isVisible(button) && /stop/i.test(`${button.getAttribute('aria-label') || ''} ${button.title || ''}`)
  );
}

function extractReply(text, prompt) {
  let index = text.lastIndexOf(prompt);
  if (index >= 0) {
    return text.slice(index + prompt.length)
      .replace(/^\s+/, '')
      .replace(/(?:Copy response|React|Reply|More options|Share response)\s*$/i, '')
      .trim();
  }

  const normalizedText = text.replace(/\s+/g, ' ');
  const normalizedPrompt = prompt.replace(/\s+/g, ' ').trim();
  index = normalizedText.lastIndexOf(normalizedPrompt);
  if (index < 0) return '';
  return normalizedText.slice(index + normalizedPrompt.length)
    .replace(/^\s+/, '')
    .replace(/(?:Copy response|React|Reply|More options|Share response)\s*$/i, '')
    .trim();
}

function delay(milliseconds) {
  return new Promise(resolve => setTimeout(resolve, milliseconds));
}

async function sendPrompt(prompt) {
  const composer = findComposer();
  if (!composer) throw new Error('Open a chat thread and make sure its message box is visible');

  const baseline = readConversationText();
  setComposerValue(composer, prompt);
  let sendButton = null;
  for (let attempt = 0; attempt < 30 && !sendButton; attempt++) {
    sendButton = findSendButton();
    if (!sendButton) await delay(100);
  }
  if (!sendButton) throw new Error('Could not find the chat page send button');

  sendButton.click();
  const startedAt = Date.now();
  let latestReply = '';
  let stableSince = 0;
  while (Date.now() - startedAt < 120000) {
    const text = readConversationText();
    const reply = text !== baseline ? extractReply(text, prompt) : '';
    if (reply && reply !== latestReply) {
      latestReply = reply;
      stableSince = Date.now();
    }
    if (latestReply && Date.now() - stableSince >= 4000 && !isGenerating()) {
      return latestReply.slice(0, 30000);
    }
    await delay(300);
  }
  throw new Error('Timed out waiting for a visible text reply');
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (message.type !== 'send-chat-prompt' || message.provider !== provider) return false;
  sendPrompt(message.prompt)
    .then(reply => sendResponse({ ok: true, reply }))
    .catch(error => sendResponse({ ok: false, error: error.message || 'Chat page request failed' }));
  return true;
});
