import assert from 'node:assert/strict';
import { test } from 'node:test';
import { guideMarkdown, isPublicReport, providerFromInput, reportPlanning, safeUrl } from '../src/reportUtils.js';

test('provider lookup accepts a name or website without sending the URL to research', () => {
  assert.equal(providerFromInput('Google Drive'), 'Google Drive');
  assert.equal(providerFromInput('https://www.asana.com/developers?x=1'), 'asana');
  assert.equal(providerFromInput('docs.example.co.uk'), 'example');
  assert.throws(() => providerFromInput('https://name:secret@example.com'));
});

test('private reports are ineligible for history and public export', () => {
  for (const report of [
    { privateSession: true },
    { visibility: 'session' },
    { contains_session_evidence: true },
    { sources: [{ storage_scope: 'session' }] },
    { sources: [{ source_trust: 'user_confirmed' }] },
  ]) {
    assert.equal(isPublicReport(report), false);
    assert.equal(guideMarkdown(report), '');
  }
});

test('public Markdown includes supported claims and safe citations', () => {
  const report = {
    provider: 'Example',
    claims: [
      { category: 'oauth_flow', status: 'SUPPORTED', statement: 'Exchange the code.', evidence: [{ source_id: 'S1' }] },
      { category: 'approval', status: 'UNVERIFIED', statement: 'Immediate approval.' },
    ],
    sources: [{ source_id: 'S1', source_url: 'https://example.com/oauth' }],
  };
  assert.match(guideMarkdown(report), /Exchange the code\.[\s\S]*https:\/\/example\.com\/oauth/);
  assert.doesNotMatch(guideMarkdown(report), /Immediate approval/);
  assert.equal(safeUrl('javascript:alert(1)'), null);
});

test('known assessment estimates take precedence over unknown report fields', () => {
  const report = {
    provider: 'LinkedIn',
    difficulty: 'Unknown',
    setup_estimate: 'Unknown',
    assessment: {
      difficulty: { level: 'Moderate' },
      engineering_effort: { total_estimate: { minimum: 2.5, maximum: 6, unit: 'hours' } },
    },
  };
  assert.deepEqual(reportPlanning(report), {
    difficulty: 'Moderate', setup: '2.5–6 hours of engineering time (heuristic)',
  });
  assert.match(guideMarkdown(report), /2\.5–6 hours/);
  assert.equal(reportPlanning({}).difficulty, 'Unknown');
});

test('exported live guides include verified steps and open checks', () => {
  const report = {
    provider: 'Example', status: 'partial',
    implementation_steps: [{ title: 'Register the OAuth app', detail: 'Open the developer console.', url: 'https://example.com/oauth' }],
    next_checks: ['Confirm which scopes the integration needs.'],
  };
  const markdown = guideMarkdown(report);
  assert.match(markdown, /Implementation steps[\s\S]*https:\/\/example\.com\/oauth/);
  assert.match(markdown, /What to verify next[\s\S]*Confirm which scopes/);
});
