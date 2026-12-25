import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { HoloVisualHUD } from './HoloVisualHUD';
import { SkillsWorkspace, buildDefaultSkillInputs, classifySkillCategory, filterSkills } from './SkillsWorkspace';
import type { SkillManifestItem } from './types';

const SAMPLE_SKILLS: SkillManifestItem[] = [
  {
    name: 'local-system-inspect',
    description: 'Inspect local hardware and models',
    version: '1.0.0',
    safety_level: 'read_only',
    offline_ready: true,
    timeout_seconds: 30,
    input_schema: {
      type: 'object',
      properties: {
        mode: { type: 'string', enum: ['summary', 'models'], default: 'summary' },
      },
    },
    tags: ['system', 'offline'],
    required_capabilities: [],
  },
  {
    name: 'blender-3d-create',
    description: 'Create 3D scene in Blender',
    version: '1.0.0',
    safety_level: 'reversible',
    offline_ready: true,
    timeout_seconds: 120,
    tags: ['3d', 'blender'],
    required_capabilities: [],
  },
];

describe('SkillsWorkspace', () => {
  it('builds default inputs from schema properties', () => {
    const defaults = buildDefaultSkillInputs(SAMPLE_SKILLS[0]);
    expect(defaults).toEqual({ mode: 'summary' });
  });

  it('filters skills by query, safety level, and category', () => {
    expect(classifySkillCategory(SAMPLE_SKILLS[0])).toBe('system');
    expect(classifySkillCategory(SAMPLE_SKILLS[1])).toBe('3d');
    expect(filterSkills(SAMPLE_SKILLS, 'blender', 'all')).toHaveLength(1);
    expect(filterSkills(SAMPLE_SKILLS, '', 'read_only')).toHaveLength(1);
    expect(filterSkills(SAMPLE_SKILLS, '', 'offline')).toHaveLength(2);
    expect(filterSkills(SAMPLE_SKILLS, '', 'all', '3d')).toHaveLength(1);
    expect(filterSkills(SAMPLE_SKILLS, '', 'all', 'video')).toHaveLength(0);
  });

  it('renders the skills workspace header, category tabs, and filters', () => {
    const html = renderToStaticMarkup(<SkillsWorkspace privacyMode="guarded" />);
    expect(html).toContain('Agent / 技能呼叫中心');
    expect(html).toContain('3D / MapBible');
    expect(html).toContain('Image / LoRA');
    expect(html).toContain('Video / Brag');
    expect(html).toContain('本機離線');
  });

  it('renders HoloVisualHUD for model3d and image visuals', () => {
    const html3d = renderToStaticMarkup(
      <HoloVisualHUD
        activeVisual={{
          kind: 'model3d',
          title: '3D 模型預覽 · blender-glb-export',
          glb_url: '/api/jarvis/media/file?path=test.glb',
          engine: 'rust',
          file_path: 'test.glb',
        }}
        history={[]}
        onSelectVisual={() => {}}
        onBackToCore={() => {}}
      />,
    );
    expect(html3d).toContain('線框模式');
    expect(html3d).toContain('RUST');

    const htmlImg = renderToStaticMarkup(
      <HoloVisualHUD
        activeVisual={{
          kind: 'image',
          title: '本機生成圖像 · local-image-create',
          src: '/api/jarvis/media/file?path=test.png',
          file_path: 'test.png',
        }}
        history={[]}
        onSelectVisual={() => {}}
        onBackToCore={() => {}}
      />,
    );
    expect(htmlImg).toContain('test.png');
  });
});
