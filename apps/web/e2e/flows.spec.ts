import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';

const SAMPLE_SCHEMA = {
  dataset_id: 'taiwan_default',
  version: '1.0.0',
  features: [
    {
      name: 'applicant_id',
      label_key: 'home.eyebrow',
      type: 'numeric',
      role: 'id',
      mutability: 'immutable',
      bounds: { min: 1, max: 999999 },
    },
    {
      name: 'age_years',
      label_key: 'home.eyebrow',
      type: 'numeric',
      role: 'protected',
      mutability: 'immutable',
      bounds: { min: 18, max: 100 },
    },
    {
      name: 'balance',
      label_key: 'report.reasons.impactColumn',
      type: 'numeric',
      role: 'feature',
      mutability: 'mutable',
      bounds: { min: 0, max: 50000 },
      step: 500,
    },
    {
      name: 'on_time_months',
      label_key: 'report.paths.title',
      type: 'numeric',
      role: 'feature',
      mutability: 'time_gated',
      bounds: { min: 0, max: 36 },
      step: 1,
    },
    {
      name: 'has_guarantor',
      label_key: 'home.trust.verify.title',
      type: 'binary',
      role: 'feature',
      mutability: 'mutable',
    },
  ],
};

const SAMPLE_DECISION = {
  id: 'dec-sample-1',
  created_at: '2026-12-10T10:00:00Z',
  status: 'rejected_with_path',
  score: 0.42,
  threshold: 0.6,
  summary_key: 'status.rejected_with_path.description',
  review_requested: false,
  inputs: {
    balance: 24000,
    on_time_months: 6,
    has_guarantor: false,
  },
  reasons: [
    {
      feature: 'balance',
      label_key: 'report.reasons.impactColumn',
      direction: 'hurts',
      impact: -0.28,
      display_value: '24000',
      plain_text_key: 'status.rejected_with_path.description',
    },
    {
      feature: 'on_time_months',
      label_key: 'report.paths.title',
      direction: 'helps',
      impact: 0.16,
      display_value: '6',
      plain_text_key: 'home.steps.two.body',
    },
  ],
  recourse_paths: [
    {
      id: 'path-1',
      title_key: 'home.steps.three.title',
      estimated_months: 3,
      effort_level: 'low',
      warranty_level: 'high',
      warranty_score: 0.91,
      warranty_ci: [0.85, 0.96],
      verification_status: 'verified',
      steps: [
        {
          feature: 'balance',
          label_key: 'report.reasons.impactColumn',
          from_value: 24000,
          to_value: 12000,
          action_key: 'home.steps.three.body',
        },
      ],
    },
  ],
  lender_detail: {
    bundle_hash: 'sha256:abc123def456',
    model_version: 'v1.2.0',
    policy_version: 'p-2026-12',
    shap_lime_agreement: 0.88,
    reliability_score: 0.91,
    attributions: [
      {
        feature: 'balance',
        label_key: 'report.reasons.impactColumn',
        shap_value: -0.281,
        lime_value: -0.264,
      },
      {
        feature: 'on_time_months',
        label_key: 'report.paths.title',
        shap_value: 0.162,
        lime_value: 0.149,
      },
    ],
  },
};

async function mockCredPathApi(page: Page) {
  let reviewRequested = false;

  await page.route('**/v1/schema', (route) =>
    route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(SAMPLE_SCHEMA) }),
  );

  await page.route('**/v1/samples', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify([
        {
          id: 'sample-1',
          label_key: 'home.preview.title',
          summary_key: 'status.rejected_with_path.description',
          decision_id: 'dec-sample-1',
          values: SAMPLE_DECISION.inputs,
        },
      ]),
    }),
  );

  await page.route('**/v1/decisions', (route) => {
    if (route.request().method() === 'POST') {
      return route.fulfill({
        status: 201,
        contentType: 'application/json',
        body: JSON.stringify(SAMPLE_DECISION),
      });
    }
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify([
        {
          id: SAMPLE_DECISION.id,
          created_at: SAMPLE_DECISION.created_at,
          status: SAMPLE_DECISION.status,
          score: SAMPLE_DECISION.score,
          review_requested: reviewRequested,
          warranty_level: 'high',
        },
      ]),
    });
  });

  await page.route('**/v1/decisions/dec-sample-1', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ ...SAMPLE_DECISION, review_requested: reviewRequested }),
    }),
  );

  await page.route('**/v1/decisions/dec-sample-1/what-if', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        ...SAMPLE_DECISION,
        status: 'approved_verified',
        score: 0.74,
        summary_key: 'status.approved_verified.description',
      }),
    }),
  );

  await page.route('**/v1/decisions/dec-sample-1/review', (route) => {
    reviewRequested = true;
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        ...SAMPLE_DECISION,
        review_requested: true,
        review_status: 'pending',
      }),
    });
  });

  await page.route('**/v1/fairness', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        attribute_key: 'home.trust.audit.title',
        parity_gap: 0.03,
        groups: [
          {
            group_key: 'home.trust.explain.title',
            approval_rate: 0.62,
            recourse_rate: 0.81,
            sample_size: 420,
          },
          {
            group_key: 'home.trust.verify.title',
            approval_rate: 0.59,
            recourse_rate: 0.79,
            sample_size: 380,
          },
        ],
      }),
    }),
  );

  await page.route('**/v1/audit/verify', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        valid: true,
        checked_entries: 128,
        last_hash: 'sha256:998877',
        verified_at: '2026-12-10T10:05:00Z',
      }),
    }),
  );

  await page.route('**/v1/metrics/evidence', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        generated_at: '2026-12-10T09:00:00Z',
        charts: [
          {
            id: 'validity',
            title_key: 'evidence.title',
            summary_key: 'evidence.intro',
            methodology_key: 'home.trust.verify.body',
            unit_key: 'console.decisions.colScore',
            sample_size: 500,
            points: [
              { label_key: 'app.name', value: 0.91, ci_low: 0.88, ci_high: 0.94 },
              { label_key: 'home.trust.explain.title', value: 0.64, ci_low: 0.59, ci_high: 0.69 },
            ],
          },
        ],
      }),
    }),
  );
}

const ROUTES = ['/', '/demo', '/check', '/report/dec-sample-1', '/console', '/fairness', '/evidence'] as const;
const VIEWPORTS = [
  { name: '360x800', width: 360, height: 800 },
  { name: '1280x800', width: 1280, height: 800 },
] as const;

for (const vp of VIEWPORTS) {
  test.describe(`accessibility & layout at ${vp.name}`, () => {
    test.use({ viewport: { width: vp.width, height: vp.height } });

    for (const route of ROUTES) {
      test(`${route} has 0 serious/critical axe violations and no horizontal overflow`, async ({
        page,
      }) => {
        await mockCredPathApi(page);
        await page.goto(route);
        await page.waitForLoadState('networkidle');

        const overflow = await page.evaluate(
          () => document.documentElement.scrollWidth - window.innerWidth,
        );
        expect(overflow).toBeLessThanOrEqual(1);

        const results = await new AxeBuilder({ page })
          .withTags(['wcag2a', 'wcag2aa', 'wcag22aa'])
          .analyze();
        const blocking = results.violations.filter(
          (v) => v.impact === 'serious' || v.impact === 'critical',
        );
        expect(blocking).toEqual([]);
      });
    }
  });
}

test.describe('keyboard, draft locale, charts, and end-to-end flows', () => {
  test('keyboard-only flow: skip link -> sample applicant -> report -> popover Escape -> what-if -> review', async ({
    page,
  }) => {
    await mockCredPathApi(page);
    await page.goto('/');

    // Skip link is first tab stop and jumps to #main-content
    await page.keyboard.press('Tab');
    const skipLink = page.getByRole('link', { name: 'Skip to main content' });
    await expect(skipLink).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(page.locator('#main-content')).toBeFocused();

    // Activate sample applicant CTA via keyboard
    await page.getByRole('button', { name: 'Try the demo' }).focus();
    await page.keyboard.press('Enter');
    await expect(page).toHaveURL(/\/report\/dec-sample-1$/);

    // Chart has semantic table alternative with caption and th scope
    await page.getByText('Data table view').click();
    const table = page.locator('table').first();
    await expect(table).toBeVisible();
    await expect(table.locator('caption')).toHaveCount(1);
    await expect(table.locator('th[scope="col"]').first()).toBeVisible();
    await expect(table.locator('th[scope="row"]').first()).toBeVisible();

    // Open Warranty popover and close with Escape
    const warrantyTrigger = page.getByRole('button', { name: /Strong warranty/ });
    await warrantyTrigger.focus();
    await page.keyboard.press('Enter');
    await expect(page.getByRole('region', { name: 'Warranty explanation' })).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.getByRole('region', { name: 'Warranty explanation' })).toBeHidden();
    await expect(warrantyTrigger).toBeFocused();

    // What-if slider triggers debounced API call and updates status
    const slider = page.locator('input[type="range"]').first();
    await slider.focus();
    await slider.fill('12000');
    await expect(page.getByText('Approved, verified reliable').first()).toBeVisible();

    // Request human review via keyboard
    const reviewBtn = page.getByRole('button', { name: 'Ask for a human review' });
    await reviewBtn.focus();
    await page.keyboard.press('Enter');
    await expect(
      page.getByText('A human review has been requested for this decision.'),
    ).toBeVisible();
  });

  test('/check intake validates with focusable error summary and submits sample', async ({
    page,
  }) => {
    await mockCredPathApi(page);
    await page.goto('/check');

    // Submit empty form -> error summary receives focus
    await page.getByRole('button', { name: 'See decision report' }).click();
    const errorSummary = page.getByRole('alert').first();
    await expect(errorSummary).toBeVisible();
    await expect(errorSummary).toBeFocused();

    // Load sample and submit
    await page.getByRole('button', { name: 'Use a sample applicant' }).click();
    await page.getByRole('button', { name: 'See decision report' }).click();
    await expect(page).toHaveURL(/\/report\/dec-sample-1$/);
  });

  test('/console and /evidence render tables, SHAP/LIME, audit verify, and accordion', async ({
    page,
  }) => {
    await mockCredPathApi(page);
    await page.goto('/console');

    await page.getByRole('button', { name: 'Inspect' }).click();
    await expect(page.getByRole('heading', { name: 'SHAP attributions' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'LIME attributions' })).toBeVisible();

    await page.getByRole('button', { name: 'Show raw JSON' }).click();
    await expect(page.getByRole('region', { name: 'Raw decision JSON' })).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.getByRole('region', { name: 'Raw decision JSON' })).toBeHidden();

    await page.getByLabel('Console view').selectOption('audit');
    await page.getByRole('button', { name: 'Verify audit chain' }).click();
    await expect(page.getByText('Audit chain valid')).toBeVisible();

    await page.goto('/evidence');
    const evidenceTable = page.locator('table').first();
    await expect(evidenceTable).toBeVisible();
    await expect(evidenceTable.locator('caption')).toHaveCount(1);
    await page.getByRole('button', { name: 'How this was measured' }).click();
    await expect(page.getByText('Next steps are tested across updated scoring models')).toBeVisible();
  });

  test('switching English <-> Hindi updates html lang and shows draft translation notice', async ({
    page,
  }) => {
    await mockCredPathApi(page);
    await page.goto('/');

    await expect(page.getByRole('note', { name: 'Draft translation' })).toHaveCount(0);

    await page.getByRole('button', { name: 'हिन्दी' }).click();
    await expect(page.locator('html')).toHaveAttribute('lang', 'hi');
    await expect(page.getByRole('note', { name: /प्रारूप अनुवाद/ })).toBeVisible();

    await page.getByRole('button', { name: 'English' }).click();
    await expect(page.locator('html')).toHaveAttribute('lang', 'en');
    await expect(page.getByRole('note', { name: 'Draft translation' })).toHaveCount(0);
  });

  test('zero external font or asset requests across routes', async ({ page }) => {
    const externalRequests: string[] = [];
    page.on('request', (request) => {
      const url = new URL(request.url());
      if (url.protocol.startsWith('http') && url.hostname !== '127.0.0.1') {
        externalRequests.push(request.url());
      }
    });

    await mockCredPathApi(page);
    for (const route of ROUTES) {
      await page.goto(route);
      await page.waitForLoadState('networkidle');
    }

    expect(externalRequests).toEqual([]);
  });
});
