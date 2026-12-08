export function safeUrl(value) {
  try {
    const url = new URL(value);
    return url.protocol === 'https:' && !url.username && !url.password ? url.href : null;
  } catch {
    return null;
  }
}

export function providerFromInput(input) {
  const value = input.trim();
  const looksLikeWebsite = /^https?:\/\//i.test(value) || /^[\w-]+(?:\.[\w-]+)+(?:[/?#].*)?$/.test(value);
  if (!looksLikeWebsite) return value;

  const url = new URL(/^https?:\/\//i.test(value) ? value : `https://${value}`);
  if (url.username || url.password || !/^[a-z0-9.-]+\.[a-z]+$/i.test(url.hostname)) {
    throw new Error('Enter an application name or a website with a public domain.');
  }
  const labels = url.hostname.split('.');
  const countrySuffix = labels.length > 2 && labels.at(-1).length === 2 && ['co', 'com', 'org', 'net'].includes(labels.at(-2));
  return labels.at(countrySuffix ? -3 : -2);
}

export function isPublicReport(report) {
  return report && !report.privateSession && !report.contains_session_evidence &&
    !['session', 'private', 'session_private'].includes(report.visibility) &&
    !report.sources?.some((source) => source.storage_scope === 'session' || source.source_trust === 'user_confirmed');
}

export function reportPlanning(report) {
  const level = report.assessment?.difficulty?.level;
  const effort = report.assessment?.engineering_effort?.total_estimate;
  const hasRange = Number.isFinite(effort?.minimum) && Number.isFinite(effort?.maximum) && effort.unit;
  return {
    difficulty: level && level !== 'Unknown' ? level : report.difficulty || 'Unknown',
    setup: hasRange
      ? `${effort.minimum}–${effort.maximum} ${effort.unit} of engineering time (heuristic)`
      : report.setup_estimate || 'Unknown',
  };
}

export function guideMarkdown(report) {
  if (!isPublicReport(report)) return '';
  const planning = reportPlanning(report);
  const lines = [
    `# ${report.provider} OAuth guide`, '',
    ...(report.guide_scope ? [report.guide_scope, ''] : []),
    `- Status: ${report.status || 'Unknown'}`,
    `- Difficulty (estimate): ${planning.difficulty}`,
    `- Setup effort (estimate): ${planning.setup}`,
    `- Approval wait: ${report.approval_estimate || 'Unknown'}`, '',
    report.testing_status || 'Documentation research only.', '',
  ];
  if (report.implementation_steps?.length) {
    lines.push('## Implementation steps', '');
    report.implementation_steps.forEach((step, index) => {
      const url = safeUrl(step.url);
      lines.push(`${index + 1}. **${step.title}** — ${step.detail}${url ? ` ([documentation](${url}))` : ''}`);
    });
    lines.push('');
  }
  if (report.next_checks?.length) {
    lines.push('## What to verify next', '', ...report.next_checks.map((check) => `- ${check}`), '');
  }
  for (const claim of report.claims || []) {
    if (claim.status !== 'SUPPORTED') continue;
    lines.push(`## ${claim.category.replaceAll('_', ' ')}`, '', claim.statement);
    for (const citation of claim.evidence || []) {
      const source = report.sources?.find((item) => item.source_id === citation.source_id);
      const url = safeUrl(citation.source_url || source?.source_url);
      if (url) lines.push(`- Source: <${url}>`);
    }
    lines.push('');
  }
  if (report.unanswered_questions?.length) lines.push('## Open questions', '', ...report.unanswered_questions.map((question) => `- ${question}`));
  return lines.join('\n');
}
