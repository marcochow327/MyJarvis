import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { SkillsWorkspace, buildDefaultSkillInputs, filterSkills } from './SkillsWorkspace';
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

  it('filters skills by query and safety level', () => {
    expect(filterSkills(SAMPLE_SKILLS, 'blender', 'all')).toHaveLength(1);
    expect(filterSkills(SAMPLE_SKILLS, '', 'read_only')).toHaveLength(1);
    expect(filterSkills(SAMPLE_SKILLS, '', 'offline')).toHaveLength(2);
  });

  it('renders the skills workspace header and filters', () => {
    const html = renderToStaticMarkup(<SkillsWorkspace privacyMode="guarded" />);
    expect(html).toContain('Agent / 技能呼叫中心');
    expect(html).toContain('本機離線');
  });
});
