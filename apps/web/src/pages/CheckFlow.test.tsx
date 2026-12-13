import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { ApiRecourseStatus, DecisionResponse } from '../api/types';
import { clearLiveReport, getLiveReport } from '../state/liveReport';
import {
  hasRecordedDemo,
  jsonResponse,
  liveReportFrom,
  MINI_SCHEMA,
  recordedCase,
} from '../test/liveFixtures';
import { renderApp } from '../test/render';

const FORBIDDEN = /guarantee|complian|certified|bank-grade|RBI-approved/i;

interface Call {
  path: string;
  method: string;
  body: unknown;
}

/** Mock the deployed API: only the endpoints it really has. Everything else is a 404. */
function mockApi(options: {
  decisions: DecisionResponse;
  recourse?: unknown;
  recourseStatus?: number;
}) {
  const calls: Call[] = [];
  vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
    const path = String(input);
    const method = init?.method ?? 'GET';
    calls.push({ path, method, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    if (path === '/v1/schema') {
      return Promise.resolve(jsonResponse(MINI_SCHEMA));
    }
    if (path === '/v1/decisions' && method === 'POST') {
      return Promise.resolve(jsonResponse(options.decisions));
    }
    if (path === '/v1/recourse' && method === 'POST') {
      return Promise.resolve(jsonResponse(options.recourse ?? {}, options.recourseStatus ?? 200));
    }
    return Promise.resolve(jsonResponse({ key: 'not_found' }, 404));
  });
  return calls;
}

/** The calls that carry an applicant: only POSTs (the form also tries GET /v1/samples, which 404s). */
const apiCalls = (calls: Call[]) => calls.filter((call) => call.method === 'POST');

describe.skipIf(!hasRecordedDemo)('Apply and demo flows against the stateless API', () => {
  beforeEach(() => {
    clearLiveReport();
  });

  afterEach(() => {
    clearLiveReport();
    vi.restoreAllMocks();
    window.localStorage.clear();
    window.sessionStorage.clear();
  });

  async function submitExample(user: ReturnType<typeof userEvent.setup>) {
    await user.click(await screen.findByRole('button', { name: 'Load example applicant' }));
    await user.click(screen.getByRole('button', { name: 'See decision report' }));
  }

  it('Apply: posts decisions then recourse, then shows the report without a server id', async () => {
    const recorded = recordedCase('feasible');
    const calls = mockApi({
      decisions: recorded.decisions_response.body,
      recourse: recorded.recourse_response.body,
    });
    const user = userEvent.setup();
    renderApp(['/check']);

    await submitExample(user);

    // The report route has no id, and the data is held in memory only.
    expect(await screen.findByRole('heading', { level: 1, name: 'Applicant decision report' })).toBeVisible();
    expect(getLiveReport()?.response.decision.risk).toBe(0.71);
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);

    // Exactly two API calls, in order, with the same flat body of input features only.
    const posts = apiCalls(calls);
    expect(posts.map((call) => `${call.method} ${call.path}`)).toEqual([
      'POST /v1/decisions',
      'POST /v1/recourse',
    ]);
    expect(posts[1]?.body).toEqual(posts[0]?.body);
    const body = posts[0]?.body as Record<string, unknown>;
    for (const protectedName of ['SEX', 'EDUCATION', 'MARRIAGE', 'AGE', 'ID']) {
      expect(body).not.toHaveProperty(protectedName);
    }

    // Real fields only: decision, risk against the bar, the step with its schema label.
    expect(screen.getByText(/Risk score 71 against the approval bar 30/)).toBeInTheDocument();
    expect(
      screen.getByText(/Reduce Repayment status, latest month \(months past due\) from 2 to 1/),
    ).toBeInTheDocument();
    expect(screen.getByText('Recourse warranty: 90% (95% CI: 70–97%)')).toBeInTheDocument();
    expect(screen.getByText(/Estimated robustness under an assumed noise model/)).toBeInTheDocument();
    expect(screen.getByText('Estimated risk after these changes: 19%')).toBeInTheDocument();
  });

  it('hides what-if and review with a short note instead of calling a missing endpoint', async () => {
    const recorded = recordedCase('feasible');
    const calls = mockApi({
      decisions: recorded.decisions_response.body,
      recourse: recorded.recourse_response.body,
    });
    const user = userEvent.setup();
    renderApp(['/check']);
    await submitExample(user);

    const note = await screen.findByRole('note');
    expect(within(note).getByText('Not available in this version')).toBeInTheDocument();
    expect(screen.queryByRole('slider')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Ask for a human review' })).not.toBeInTheDocument();
    expect(calls.some((call) => /what-if|review/.test(call.path))).toBe(false);
  });

  it('does not call recourse for an approved applicant', async () => {
    const recorded = recordedCase('feasible');
    const approved: DecisionResponse = {
      ...recorded.decisions_response.body,
      decision: { ...recorded.decisions_response.body.decision, decision: 'approved', risk: 0.12 },
    };
    const calls = mockApi({ decisions: approved });
    const user = userEvent.setup();
    renderApp(['/check']);
    await submitExample(user);

    expect(await screen.findByText('Approved')).toBeInTheDocument();
    expect(apiCalls(calls).map((call) => call.path)).toEqual(['/v1/decisions']);
    expect(screen.getByText('This application is approved, so there are no next steps to show.')).toBeInTheDocument();
  });

  it('keeps the decision and says so when the recourse call fails', async () => {
    const recorded = recordedCase('feasible');
    mockApi({ decisions: recorded.decisions_response.body, recourseStatus: 500 });
    const user = userEvent.setup();
    renderApp(['/check']);
    await submitExample(user);

    expect(await screen.findByText('Not approved right now')).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('We could not work out next steps right now');
    expect(screen.queryByText(/undefined/)).not.toBeInTheDocument();
  });

  it('shows no_feasible_path plainly, with no invented path or warranty', async () => {
    const recorded = recordedCase('no_feasible_path');
    mockApi({
      decisions: recorded.decisions_response.body,
      recourse: recorded.recourse_response.body,
    });
    const user = userEvent.setup();
    renderApp(['/check']);
    await submitExample(user);

    expect(await screen.findByText('Rejected, no reliable path')).toBeInTheDocument();
    expect(screen.getByText(/No reliable path to approval was found/)).toBeInTheDocument();
    expect(screen.queryByText(/Recourse warranty: \d/)).not.toBeInTheDocument();
  });

  it('shows a failed decision call as the form error, with no report', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation((input) =>
      Promise.resolve(
        String(input) === '/v1/schema' ? jsonResponse(MINI_SCHEMA) : jsonResponse({}, 500),
      ),
    );
    const user = userEvent.setup();
    renderApp(['/check']);
    await submitExample(user);

    expect(await screen.findByText('We could not submit the form. Please try again.', { selector: 'p[role="alert"]' })).toBeVisible();
    expect(getLiveReport()).toBeNull();
  });

  it('Demo: "Open report" uses the same path and opens a report', async () => {
    const recorded = recordedCase('low_warranty');
    const calls = mockApi({
      decisions: recorded.decisions_response.body,
      recourse: recorded.recourse_response.body,
    });
    const user = userEvent.setup();
    renderApp(['/demo']);

    const buttons = await screen.findAllByRole('button', { name: /Open report/ });
    await user.click(buttons[0]!);

    expect(await screen.findByRole('heading', { level: 1, name: 'Applicant decision report' })).toBeVisible();
    expect(apiCalls(calls).map((call) => call.path)).toEqual(['/v1/decisions', '/v1/recourse']);
    expect(
      screen.getByText(/No path reaches the 80% warranty target; the best reached 65% at a 10 point margin\./),
    ).toBeInTheDocument();
  });

  it('every tab reads cleanly, without raw keys, "undefined" or forbidden words', async () => {
    const recorded = recordedCase('low_warranty');
    mockApi({
      decisions: recorded.decisions_response.body,
      recourse: recorded.recourse_response.body,
    });
    const user = userEvent.setup();
    const { container } = renderApp(['/check']);
    await submitExample(user);
    await screen.findByRole('heading', { level: 1, name: 'Applicant decision report' });

    for (const tab of ['Decision', 'Why', 'Paths', 'Warranty', 'Audit']) {
      await user.click(screen.getByRole('tab', { name: tab }));
      const text = container.textContent ?? '';
      expect(text, tab).not.toMatch(/undefined|NaN|\bnull\b/);
      expect(text, tab).not.toMatch(/\b(path|recourse|report|explanation)\.[a-z_]+\.[a-z_]+/);
      expect(text, tab).not.toMatch(FORBIDDEN);
    }

    await user.click(screen.getByRole('tab', { name: 'Audit' }));
    expect(screen.getByText(recorded.decisions_response.body.decision.input_hash)).toBeInTheDocument();
  });
});

describe('Report page with no data', () => {
  beforeEach(() => {
    clearLiveReport();
  });

  it.each(['/report', '/report/dec-12345'])(
    '%s shows a friendly message and a "Start a new check" button, not "undefined"',
    async (path) => {
      const { container } = renderApp([path]);

      expect(await screen.findByRole('heading', { name: 'There is no report to show' })).toBeVisible();
      expect(screen.getByRole('link', { name: 'Start a new check' })).toHaveAttribute('href', '/check');
      expect(container.textContent).not.toMatch(/undefined|NaN/);
    },
  );
});

describe('statuses covered by the recorded cases', () => {
  const cases: ApiRecourseStatus[] = ['feasible', 'low_warranty', 'no_feasible_path'];

  it.skipIf(!hasRecordedDemo).each(cases)('builds a report from the recorded %s case', (status) => {
    const report = liveReportFrom(recordedCase(status));
    expect(report.recourse?.status).toBe(status);
    expect(report.response.decision.decision).toBe('rejected');
  });
});
