export type AutoStartMicInput = {
  autoListen: boolean;
  tourOpen: boolean;
  onPhone: boolean;
  alreadyAttempted: boolean;
  micActive: boolean;
};

const VOICE_CANCEL_PHRASES = new Set([
  '冇事',
  '冇事啦',
  '關閉',
  '關掉',
  '停止',
  '取消',
  '算了',
  '算啦',
  '唔使啦',
  '唔洗啦',
  'cancel',
  'never mind',
  'nevermind',
  'no need',
  'stop',
]);

export function isVoiceCancelPhrase(text: string): boolean {
  return VOICE_CANCEL_PHRASES.has(normalizeVoicePhrase(text));
}

function normalizeVoicePhrase(text: string): string {
  return text
    .normalize('NFKC')
    .toLowerCase()
    .replace(/[，,。.!！?？、:：;；"'“”‘’「」『』（）()]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

export function isVoiceFillerTranscript(text: string): boolean {
  return /^嗯+$/.test(normalizeVoicePhrase(text).replace(/\s/g, ''));
}

/**
 * Decide whether the HUD should automatically open the microphone on mount or
 * when returning from the onboarding tour. Uses `alreadyAttempted` so a manual
 * mute/stop by the user is respected for the rest of the session.
 */
export function shouldAutoStartMic({
  autoListen,
  tourOpen,
  onPhone,
  alreadyAttempted,
  micActive,
}: AutoStartMicInput): boolean {
  if (!autoListen) return false;
  if (tourOpen || onPhone || alreadyAttempted || micActive) return false;
  return true;
}

/**
 * Standby hint shown in the empty transcript area so new users know how to
 * talk either by hotkey/orb or with Hands-free enabled.
 */
export function transcriptStandbyHint(autoListen: boolean, wakeWord: boolean): string {
  if (autoListen) {
    return wakeWord
      ? 'Hands-free is on — say “Ultron”, then speak. You can also press Space or type below.'
      : 'Hands-free is on — speak anytime without pressing Space. You can also type below.';
  }
  return 'Press Space, tap the core, or enable Hands-free to speak. You can also type below.';
}
