import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { ActivityCenter } from './ActivityCenter';

describe('ActivityCenter', () => {
  it('shows searchable action history and exposes a retry for current-session prompts', () => {
    const html = renderToStaticMarkup(
      <ActivityCenter
        actions={[{ ts: '18:00', kind: 'plan', title: '整理下載資料夾', status: 'done', detail: '完成 3 項' }]}
        messages={[{ id: 'user-1', role: 'user', text: '檢查 Git 變更' }]}
        onRetry={vi.fn()}
        onClear={vi.fn()}
      />,
    );
    expect(html).toContain('搜尋活動紀錄');
    expect(html).toContain('整理下載資料夾');
    expect(html).toContain('檢查 Git 變更');
    expect(html).toContain('重試此指令');
  });
});
