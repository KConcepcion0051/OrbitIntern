export function element(tag, text='', className=''){const node=document.createElement(tag);node.textContent=text;if(className)node.className=className;return node;}
function arrow(){const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 28 20');svg.classList.add('flow-arrow');svg.setAttribute('aria-hidden','true');const path=document.createElementNS(svg.namespaceURI,'path');path.setAttribute('d','M1 10H25 M19 4L25 10L19 16');path.setAttribute('stroke','currentColor');path.setAttribute('fill','none');svg.append(path);return svg;}
export function renderAbstract(data,labels){const host=document.querySelector('#abstract-flow');host.replaceChildren();const skills=element('div','','abstract-step');skills.append(element('small','01 / YOUR PROFILE VECTOR'));skills.append(element('strong',data.fields.map(key=>labels[key]||key).join(' + ')||'Exploring across fields'));const chips=element('div','','chips');data.skills.slice(0,12).forEach(skill=>chips.append(element('span',skill,'chip')));if(!data.skills.length)chips.append(element('p','No known skills detected. Add skills for a more useful match score.'));skills.append(chips);
  const sources=element('div','','abstract-step');sources.append(element('small','02 / CONNECTED SOURCES'),element('strong',data.is_sample ? 'Built-in sample sources' : `${data.successful_sources} live feeds · ${data.total_queried} queried`),element('p',data.entities.join(' · ')));if(data.leaders.length)sources.append(element('p',`Related employers to explore: ${data.leaders.join(', ')}. Coverage varies by feed.`));
  const roles=element('div','','abstract-step');roles.append(element('small','03 / OPEN ROLE DISTRIBUTION'));[['strong','Strong match · 75–100%','#709864'],['promising','Promising · 55–74%','#d3a166'],['explore','Explore · 0–54%','#a4b99d']].forEach(([key,label,color])=>{const row=element('div','','tier-row');row.append(element('span',label),element('strong',String(data.tiers[key])));const track=element('div','','tier-track');const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 100 5');svg.setAttribute('preserveAspectRatio','none');const rect=document.createElementNS(svg.namespaceURI,'rect');rect.setAttribute('width',String(100*data.tiers[key]/(data.active_openings||1)));rect.setAttribute('height','5');rect.setAttribute('fill',color);svg.append(rect);track.append(svg);roles.append(row,track);});host.append(skills,arrow(),sources,arrow(),roles);
  document.querySelector('#digest-note').textContent=data.is_sample ? `${data.active_openings} fictional listings · ${data.tiers.strong} strong matches · No live feeds queried.` : [`${data.active_openings} open listings`, `${data.tiers.strong} strong matches`, data.verified_open != null ? `${data.verified_open} verified open today` : '', data.merged_duplicates ? `${data.merged_duplicates} duplicate postings merged` : '', data.enrichment?.closed ? `${data.enrichment.closed} closed postings removed` : '', `${data.unavailable_sources} unavailable or unconfigured sources`].filter(Boolean).join(' · ') + '. Community availability is reported by maintainers unless verified.';document.querySelector('#digest').hidden=false;}

export function exportResults(roles, format, isSample = false) {
  const columns = ['title', 'company', 'location', 'locations', 'work_mode', 'score', 'tier', 'matched_keywords', 'missing_skills',
    'match_evidence', 'verified_open', 'terms', 'degrees', 'sponsorship', 'posted_at', 'salary', 'application_type',
    'matched_skills', 'category', 'source_type', 'source_name', 'url', 'deadline', 'is_sample'];
  const quote = value => {
    let text = Array.isArray(value) ? value.map(item => typeof item === 'object' ? item.text : item).join('; ') : String(value ?? '');
    if (/^[\s]*[=+\-@\t\r]/.test(text)) text = "'" + text;
    return '"' + text.replaceAll('"', '""') + '"';
  };
  const content = format === 'json' ? JSON.stringify(roles, null, 2)
    : '\ufeff' + [columns.join(','), ...roles.map(role => columns.map(key => quote(role[key])).join(','))].join('\r\n');
  const blob = new Blob([content], {type: format === 'json' ? 'application/json' : 'text/csv;charset=utf-8'});
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = `orbitintern-${isSample ? 'sample' : 'results'}.${format}`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
