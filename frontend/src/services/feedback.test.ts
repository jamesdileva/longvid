import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { getProjectFeedbackSummary, getProjectPreferences, listProjectFeedback } from './feedback';

const BASE = 'http://127.0.0.1:8790/api';
const PROJECT_ID = 'a'.repeat(32);

describe('feedback service', () => {
  const fetchMock = vi.fn();

  beforeEach(() => {
    vi.stubGlobal('fetch', fetchMock);
    fetchMock.mockReset();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('listProjectFeedback calls GET with kind and limit params', async () => {
    fetchMock.mockResolvedValue({ ok: true, json: async () => [] });

    await listProjectFeedback(PROJECT_ID, { kind: 'accepted', limit: 10 });

    const [url] = fetchMock.mock.calls[0];
    expect(url).toBe(`${BASE}/projects/${PROJECT_ID}/feedback?kind=accepted&limit=10`);
  });

  it('listProjectFeedback omits the query string without options', async () => {
    fetchMock.mockResolvedValue({ ok: true, json: async () => [] });

    await listProjectFeedback(PROJECT_ID);

    const [url] = fetchMock.mock.calls[0];
    expect(url).toBe(`${BASE}/projects/${PROJECT_ID}/feedback`);
  });

  it('getProjectPreferences calls the preferences endpoint', async () => {
    fetchMock.mockResolvedValue({ ok: true, json: async () => ({ enough_data: false }) });

    await getProjectPreferences(PROJECT_ID);

    const [url] = fetchMock.mock.calls[0];
    expect(url).toBe(`${BASE}/projects/${PROJECT_ID}/preferences`);
  });

  it('getProjectFeedbackSummary calls the summary endpoint', async () => {
    const summary = { accepted: 1, rejected: 0, edited: 0, exported: 0, total: 1 };
    fetchMock.mockResolvedValue({ ok: true, json: async () => summary });

    const result = await getProjectFeedbackSummary(PROJECT_ID);

    expect(result).toEqual(summary);
    const [url] = fetchMock.mock.calls[0];
    expect(url).toBe(`${BASE}/projects/${PROJECT_ID}/feedback/summary`);
  });
});
