import { $, esc, nice } from './workbench.js';
import { sourceChip } from './evidence.js';

export function confidenceLine(result) {
  if (!Number.isFinite(result.confidence)) return '';
  const explanation = result.room_link_verified === false
    ? 'The sign conflicts with the assignment. The footage did not establish the item’s room.'
    : 'Estimated strength of the evidence.';
  return `<p class="help"><strong>Evidence confidence ${result.confidence.toFixed(2)} / 1</strong> · ${explanation}</p>`;
}
export function renderResult(result, target) {
  const status=result.status || 'evidence_found';
  const placement = target === '#placement-result';
  const followUp = result.next_action === 'provide_evidence';
  const title=followUp ? 'More evidence needed' : ({manual_review:'Engineer review needed',observed_match:'Location matches',needs_review:'Review needed',mismatch:'Location differs',conflict:'Records disagree',unknown:'Couldn’t verify',evidence_found:'Supporting statements found',extracted_for_review:'Extraction ready for review'})[status] || nice(status);
  const klass=({manual_review:'review',needs_review:'review',mismatch:'conflict',conflict:'conflict',unknown:'unknown'})[status] || '';
  const guidance=followUp ? result.findings?.[0]?.message
    : result.placement_guidance || result.message || (result.next_action === 'review_with_engineer'
      ? 'Review the cited evidence with the project engineer.' : placement && status === 'observed_match'
        ? 'The room in the evidence matches the saved assignment.' : '');
  const heading = placement ? '<span class="step-number">3</span>Review the result' : 'Verification check';
  let html=`<div class="card-heading"><h2>${heading}</h2><button class="quiet export-result">Export JSON</button></div>
    <div class="result-banner ${klass}"><strong>${esc(title)}</strong>${guidance ? `<p>${esc(guidance)}</p>` : ''}</div>`;
  if (placement) html+=placementComparison(result);
  html+=confidenceLine(result);
  if (result.metrics?.readings_reused) html+='<p class="help">Reused the saved readings for this video.</p>';
  if (result.label_corrections?.length) html+=renderLabelCorrections(result.label_corrections);
  if(result.execution_mode) html+='<span class="tag subtle">Reviewed fixtures · no AI call</span>';
  if(result.lines) html+=`<div class="table-wrap"><table><thead><tr><th>Model</th><th>Ordered</th><th>Earlier</th><th>Due today</th><th>Confirmed</th></tr></thead><tbody>${result.lines.map(l=>`<tr><td>${esc(l.model)}</td><td>${l.po_ordered}</td><td>${l.previously_received}</td><td>${l.expected_this_shipment}</td><td>${l.observed_confirmed}</td></tr>`).join('')}</tbody></table></div>`;
  html+=(result.findings||[]).map(f=>`<article class="finding">${f.message!==guidance?`<p>${esc(f.message)}</p>`:''}<div class="sources">${(f.sources||[]).map(sourceChip).join('')}</div></article>`).join('');
  if(result.decisions) html+=result.decisions.map(d=>`<article class="decision"><span class="tag">${esc(d.superseded?'Superseded':nice(d.status))}</span><strong> ${esc(d.asset_id)} · ${esc(d.value)}</strong><blockquote>${esc(d.quote)}</blockquote>${sourceChip(d.source)}</article>`).join('');
  if(result.meeting_evidence?.decisions?.length) html+=`<details class="json-details"><summary>Related meeting statements (${result.meeting_evidence.decisions.length})</summary>${result.meeting_evidence.decisions.map(d=>`<article class="decision"><span class="tag">${esc(nice(d.status))}</span><blockquote>${esc(d.quote)}</blockquote>${sourceChip(d.source)}</article>`).join('')}</details>`;
  const videoFrames = (result.examined_views || []).filter(source=>source.locator.startsWith('video at '));
  if (videoFrames.length) {
    html+=`<details class="json-details"><summary>${videoFrames.length} sampled video frame${videoFrames.length===1?'':'s'}</summary><div class="sources">${videoFrames.map(sourceChip).join('')}</div></details>`;
  }
  html+=`<details class="json-details"><summary>Report data</summary><pre>${esc(JSON.stringify(result,null,2))}</pre></details>`;
  $(target).innerHTML=html;
  $(target).querySelector('.export-result').addEventListener('click',()=>{
    const url=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:'application/json'}));
    const a=document.createElement('a'); a.href=url; a.download='site-context-report.json'; a.click(); URL.revokeObjectURL(url);
  });
}
function renderLabelCorrections(corrections) {
  const labels = {
    room_sign:'Room sign',asset_id:'Asset ID',model:'Model on box label',printed_assignment:'Assignment on box label'
  };
  const guidance = {
    room_sign:'Confirm the current room against the site plan or with the site lead.',
    asset_id:'Confirm the asset ID against the barcode or asset register.',
    model:'If you need to verify the model, check the equipment nameplate.',
    printed_assignment:'Use the project assignment shown above for this check.'
  };
  return `<aside class="result-banner review" aria-label="Visible label corrections">
    <strong>Visible label corrections</strong>
    ${corrections.map(({field,corrected_id,source})=>`<p><b>${esc(labels[field])}</b>${corrected_id ? ` reads <b>${esc(corrected_id)}</b> after the correction.` : ' shows a visible correction.'} ${esc(guidance[field])}</p>
      <div class="sources">${sourceChip(source)}</div>`).join('')}
  </aside>`;
}
function placementComparison(report) {
  const observed = report.observed_location_id || report.observed_room_label;
  const project = $('#placement-project').selectedOptions[0]?.textContent;
  const purpose = $('#placement-purpose').selectedOptions[0]?.textContent;
  const candidates = [
    ['asset IDs',report.asset_candidates],['room IDs',report.room_candidates]
  ].filter(([, ids])=>ids?.length);
  const labels = [
    [report.observed_asset_label,report.asset_id],[report.observed_room_label,report.observed_location_id]
  ].filter(([read,matched])=>read && matched && read!==matched);
  return `<p class="result-context">${esc(project)} · ${esc(purpose)}</p>
    <dl class="comparison">
      <div><dt>Asset ID</dt><dd>${esc(report.asset_id || report.observed_asset_label || 'Unconfirmed')}</dd></div>
      <div><dt>Room in evidence</dt><dd>${esc(observed || 'Unconfirmed')}</dd></div>
      <div><dt>Assigned room</dt><dd>${esc(report.expected_location_id || 'Unconfirmed')}</dd></div>
    </dl>
    ${report.room_number_differs ? '<p class="help">The sign shows a different room number. Confirm the sign belongs to the room the item is in.</p>' : ''}
    ${labels.map(([read,matched])=>`<p class="help">Label read as <strong>${esc(read)}</strong>. Matched record <strong>${esc(matched)}</strong>.</p>`).join('')}
    ${candidates.map(([kind,ids])=>`<p class="help">Possible ${kind} <strong>${esc(ids.join(', '))}</strong> (unconfirmed)</p>`).join('')}
    ${report.next_action==='provide_evidence' ? '<a class="button secondary" href="#placement-file" id="placement-follow-up">Add follow-up evidence</a>' : ''}`;
}
