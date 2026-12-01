import type { Background } from './document';

export const SOLID_COLORS = [
  '#FFFFFF',
  '#F5F0E8',
  '#E8E8E8',
  '#1F1F1F',
  '#0E7C5A',
  '#1F6F5C',
  '#F7B801',
  '#D62828',
  '#1D4ED8',
  '#FADADD',
  '#DCEFE6',
  '#3A2E2A',
];

export const GRADIENTS: Background[] = [
  { type: 'linear', colors: ['#FDFBFB', '#E2D1C3'], angle: 90 },
  { type: 'linear', colors: ['#E0EAFC', '#CFDEF3'], angle: 90 },
  { type: 'linear', colors: ['#FFF1EB', '#ACE0F9'], angle: 90 },
  { type: 'linear', colors: ['#F6D365', '#FDA085'], angle: 90 },
  { type: 'linear', colors: ['#0E7C5A', '#0B3D2E'], angle: 90 },
  { type: 'radial', colors: ['#FFFFFF', '#D9D9D9'] },
  { type: 'radial', colors: ['#3A3A3A', '#0D0D0D'] },
  { type: 'radial', colors: ['#FFF8E1', '#F7B801'] },
];

export const TEXT_COLORS = [
  '#111111',
  '#FFFFFF',
  '#0E7C5A',
  '#D62828',
  '#F7B801',
  '#1D4ED8',
  '#7C3AED',
  '#EC4899',
];
