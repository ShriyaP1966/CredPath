import { afterEach, describe, expect, it, vi } from 'vitest';
import { credPathApi } from './client';

describe('credPathApi.createDecision', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('sends a flat inputs object without an inputs wrapper', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(JSON.stringify({ id: 'dec-1' }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    );

    const payload = { feature_a: 100, feature_b: 'group_1' };
    await credPathApi.createDecision(payload);

    expect(fetchSpy).toHaveBeenCalledTimes(1);
    const [, init] = fetchSpy.mock.calls[0]!;
    expect(JSON.parse(String(init?.body))).toEqual(payload);
  });
});
