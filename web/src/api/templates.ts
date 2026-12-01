import { useQuery } from '@tanstack/react-query';
import { parseDocument, type EditorDocument } from '../editor/document';
import { api, unwrap } from './client';
import type { components } from './schema';

type TemplateOut = components['schemas']['TemplateOut'];

export interface Template {
  slug: string;
  name: Record<string, string>;
  category: string;
  document: EditorDocument;
  suggestedScene: string | null;
  sortOrder: number;
}

interface Cache {
  revision: number;
  templates: TemplateOut[];
}

const STORAGE_KEY = 'aiphoto.templates';

function readCache(): Cache {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) return JSON.parse(raw) as Cache;
  } catch {
    // ignore: start from scratch
  }
  return { revision: 0, templates: [] };
}

function writeCache(c: Cache): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(c));
  } catch {
    // storage full or blocked: templates are fetched again next time
  }
}

/** Merge a "changed since" answer into the cache: new and changed ones replace, retired ones go. */
export function mergeTemplates(cache: Cache, changes: { revision: number; templates: TemplateOut[] }): Cache {
  const bySlug = new Map(cache.templates.map((t) => [t.slug, t]));
  for (const t of changes.templates) {
    if (t.active) bySlug.set(t.slug, t);
    else bySlug.delete(t.slug);
  }
  return { revision: Math.max(cache.revision, changes.revision), templates: [...bySlug.values()] };
}

function toTemplate(t: TemplateOut): Template | null {
  try {
    return {
      slug: t.slug,
      name: t.name,
      category: t.category,
      document: parseDocument(t.document),
      suggestedScene: t.suggested_scene ?? null,
      sortOrder: t.sort_order,
    };
  } catch {
    return null; // a template made for a newer app version: skip it rather than break the gallery
  }
}

/**
 * Templates from the server, kept in local storage so the gallery shows at once on a slow connection; only
 * templates changed since the last visit are downloaded.
 */
export async function fetchTemplates(): Promise<Template[]> {
  let cache = readCache();
  try {
    const changes = await unwrap(
      api.GET('/api/v1/templates', { params: { query: { since_revision: cache.revision } } }),
    );
    cache = mergeTemplates(cache, changes);
    writeCache(cache);
  } catch (e) {
    if (!cache.templates.length) throw e; // offline but cached: show what we have
  }
  return cache.templates
    .map(toTemplate)
    .filter((t): t is Template => t !== null)
    .sort((a, b) => a.sortOrder - b.sortOrder || a.slug.localeCompare(b.slug));
}

export function useTemplates() {
  return useQuery({ queryKey: ['templates'], queryFn: fetchTemplates, staleTime: 300_000 });
}
