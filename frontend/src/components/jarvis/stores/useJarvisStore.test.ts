import { describe, expect, it } from 'vitest';
import { useJarvisStore } from './useJarvisStore';
import { useJarvisPrefsStore } from './useJarvisPrefsStore';

describe('useJarvisStore & useJarvisPrefsStore', () => {
  it('updates visual and conversation state cleanly', () => {
    const store = useJarvisStore.getState();
    store.setActiveConversationId('conv-123');
    store.setAttachedImages(['data:image/png;base64,AAA']);
    expect(useJarvisStore.getState().activeConversationId).toBe('conv-123');
    expect(useJarvisStore.getState().attachedImages).toHaveLength(1);
    store.setAttachedImages([]);
    store.setActiveConversationId(null);
  });

  it('hydrates preferences from /api/jarvis/state payload', () => {
    useJarvisPrefsStore.getState().hydrateFromState({
      user: { display_name: 'Alex' },
      chrome_bridge_dir: 'C:\\bridge',
      persisted: {
        knowledge_rag_enabled: false,
        tts_mode: 'edge_hk',
      },
      wake_word: { enabled: true, word: 'Jarvis' },
    });
    const prefs = useJarvisPrefsStore.getState();
    expect(prefs.userDisplayName).toBe('Alex');
    expect(prefs.chromeBridgeDir).toBe('C:\\bridge');
    expect(prefs.knowledgeRagEnabled).toBe(false);
    expect(prefs.ttsMode).toBe('edge_hk');
  });
});
