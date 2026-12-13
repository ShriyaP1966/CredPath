import { afterEach, describe, expect, it, vi } from 'vitest';
import { credPathApi } from './client';

describe('credPathApi decision and recourse calls', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  function stubFetch() {
    return vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(JSON.stringify({ decision: {} }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    );
  }

  it('posts a flat inputs object to /v1/decisions without an inputs wrapper', async () => {
    const fetchSpy = stubFetch();

    const payload = { feature_a: 100, feature_b: 'group_1' };
    await credPathApi.postDecision(payload);

    expect(fetchSpy).toHaveBeenCalledTimes(1);
    const [url, init] = fetchSpy.mock.calls[0]!;
    expect(String(url)).toBe('/v1/decisions');
    expect(init?.method).toBe('POST');
    expect(JSON.parse(String(init?.body))).toEqual(payload);
  });

  it('posts the same flat body to /v1/recourse', async () => {
    const fetchSpy = stubFetch();

    const payload = { feature_a: 100 };
    await credPathApi.postRecourse(payload);

    const [url, init] = fetchSpy.mock.calls[0]!;
    expect(String(url)).toBe('/v1/recourse');
    expect(init?.method).toBe('POST');
    expect(JSON.parse(String(init?.body))).toEqual(payload);
  });
});
