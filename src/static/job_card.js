import {element} from './abstract.js';

const BREAKDOWN = [
  ['skills', 'Skill evidence', 40],
  ['relevance', 'Role fits your field', 35],
  ['location', 'Location', 10],
  ['level', 'Degree level', 10],
  ['timing', 'Timing', 5],
];
const PENALTIES = {
  penalty_international: 'Outside the US',
  penalty_degree_level: 'Above your degree level',
  penalty_after_graduation: 'After your expected graduation',
};

function dateLabel(value) {
  if (!value) return 'Not listed';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat('en-US', {
    month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC',
  }).format(date);
}

export function postedLabel(value) {
  if (!value) return '';
  const days = Math.floor((Date.now() - new Date(value).getTime()) / 86400000);
  if (Number.isNaN(days) || days < 0) return '';
  if (days === 0) return 'Posted today';
  if (days < 31) return `Posted ${days} day${days === 1 ? '' : 's'} ago`;
  const months = Math.floor(days / 30);
  return `Posted ${months} month${months === 1 ? '' : 's'} ago`;
}

function chipRow(label, items, className) {
  const wrap = element('div', '', 'skill-row');
  wrap.append(element('span', label, 'skill-label'));
  const chips = element('div', '', 'chips');
  items.forEach(item => chips.append(element('span', item, `chip ${className}`)));
  wrap.append(chips);
  return wrap;
}

export function jobCard(role) {
  const card = element('article', '', 'job-card');
  const top = element('div', '', 'job-top');
  const heading = element('div', '', 'job-heading');
  heading.append(element('p', role.company, 'company-name'), element('h3', role.title));
  const meta = element('div', '', 'job-meta');
  const place = element('span', role.location);
  if ((role.locations || []).length > 1) place.title = role.locations.join(' · ');
  meta.append(place);
  if (role.work_mode !== role.location) {
    meta.append(element('span', role.work_mode === 'Unspecified' ? 'Work mode not listed' : role.work_mode, 'badge'));
  }
  (role.terms || []).slice(0, 2).forEach(term => meta.append(element('span', term, 'badge term')));
  if (role.verified_open) {
    const badge = element('span', '✓ Verified open', 'badge verified');
    badge.title = 'Read live from the employer’s or agency’s own job board during this scan.';
    meta.append(badge);
  }
  if (role.sponsorship) meta.append(element('span', role.sponsorship, 'badge caution'));
  heading.append(meta);
  const score = element('div', '', `score-pill ${role.score >= 75 ? '' : role.score >= 55 ? 'mid' : 'low'}`);
  score.append(element('strong', `${role.score}%`), element('small', 'MATCH'));
  score.title = role.score_basis || 'Deterministic match score';
  score.setAttribute('aria-label', `${role.score}% match`);
  top.append(heading, score);

  const direct = ['greenhouse', 'lever', 'ashby'].includes(role.source_type);
  const logistics = element('dl', '', 'job-logistics');
  for (const [label, value] of [
    ['Deadline', dateLabel(role.deadline)],
    ['Salary / stipend', role.salary || 'Not listed'],
    ['Degree', (role.degrees || []).join(', ') || 'Not listed'],
  ]) {
    const group = element('div');
    group.append(element('dt', label), element('dd', value));
    logistics.append(group);
  }

  const reasoning = element('div', '', 'match-reasoning');
  reasoning.append(element('h4', 'Why this match'));
  if ((role.fit_notes || []).length) {
    const notes = element('ul', '', 'fit-notes');
    role.fit_notes.forEach(note => {
      const item = element('li', note.text, `fit-note ${note.tone}`);
      item.prepend(element('span', note.tone === 'good' ? '✓' : note.tone === 'warn' ? '!' : 'i', 'fit-icon'));
      notes.append(item);
    });
    reasoning.append(notes);
  }
  const keywords = role.matched_keywords ?? role.matched_skills ?? [];
  const titleOnly = role.match_evidence === 'title_only';
  if (keywords.length) reasoning.append(chipRow(titleOnly ? 'In the title' : 'You have', keywords, 'have'));
  if ((role.missing_skills || []).length) reasoning.append(chipRow('Brush up on', role.missing_skills, 'missing'));
  if (!keywords.length && !titleOnly) {
    reasoning.append(element('p', (role.missing_skills || []).length
      ? 'None of your listed skills appear in this posting. Review the requirements before applying.'
      : 'This posting doesn’t name specific technical skills, so skill evidence is neutral. Read the description before applying.'));
  }
  if (titleOnly) reasoning.append(element('p', 'Limited evidence: this feed gave only the title, so skill evidence is neutral. Open the posting to check requirements.', 'evidence-note'));

  const math = element('details', '', 'score-details');
  math.append(element('summary', 'How the score adds up'));
  const breakdown = element('dl', '', 'score-breakdown');
  const parts = role.score_breakdown || {};
  for (const [key, label, max] of BREAKDOWN) {
    if (!(key in parts)) continue;
    const row = element('div');
    row.append(element('dt', label), element('dd', `${Number(parts[key]).toFixed(1)} / ${max}`));
    breakdown.append(row);
  }
  for (const [key, label] of Object.entries(PENALTIES)) {
    if (!(key in parts)) continue;
    const row = element('div', '', 'penalty');
    row.append(element('dt', label), element('dd', Number(parts[key]).toFixed(1)));
    breakdown.append(row);
  }
  if (breakdown.children.length) math.append(breakdown);
  math.append(element('p', `Rounded to ${role.score}%. ${role.score_basis || ''} A guide to where to look first, not a prediction of hiring or eligibility.`));
  reasoning.append(math);

  const bottom = element('div', '', 'job-bottom');
  const source = role.is_sample ? 'Sample listing'
    : role.source_type === 'github' ? 'Community feed · availability reported by maintainers'
    : role.source_type === 'usajobs_public' ? 'USAJobs · public search'
    : role.source_type === 'usajobs_rss' ? 'USAJobs · public feed'
    : role.source_type === 'usajobs' ? 'USAJobs · federal API'
    : `${role.source_name} · ${direct ? 'direct ATS' : 'external'}`;
  const sourceLine = element('small', [source, postedLabel(role.posted_at)].filter(Boolean).join(' · '));
  bottom.append(sourceLine);
  if (!role.is_sample && /^https?:\/\//i.test(role.url)) {
    const link = element('a', 'Apply ↗');
    link.href = role.url;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    link.setAttribute('aria-label', `Apply for ${role.title} at ${role.company}`);
    bottom.append(link);
  }
  card.append(top, logistics, reasoning, bottom);
  return card;
}
