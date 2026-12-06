import { $, api, esc, message, nice, setBusy, showFailedResult, showResult, state } from './workbench.js';
import { drawPreview, readEvidence, releaseEvidence, sourceChip, uploadEvidence, videoPath } from './evidence.js';
import { confidenceLine, renderResult } from './reports.js';

const time = seconds => `${Math.floor(seconds / 60).toString().padStart(2,'0')}:${Math.floor(seconds % 60).toString().padStart(2,'0')}`;
let askEvidence;
const emptyAnswer = $('#ask-result').innerHTML;

export function resetAnswer() {
  $('#ask-result').innerHTML = emptyAnswer;
}

export function syncAskSubmit() {
  $('#ask-submit').disabled=!state.settings.configured || $('#ask-result').hasAttribute('aria-busy')
    || $('#project-upload').disabled || !$('#ask-file-error').hidden;
}

export function updateAskProject() {
  const p=state.projects.find(p=>p.project_id===$('#ask-project').value);
  $('#ask-shipment').innerHTML='<option value="">No delivery comparison</option>'+(p?.shipments||[]).map(s=>`<option value="${esc(s.shipment_id)}">${esc(s.shipment_id)}</option>`).join('');
  $('#ask-asset').value='';$('#ask-location').value='';
  $('#ask-context-note').textContent=p?`Order ${p.order_id} · ${p.order_lines.length} order lines · ${p.allocations.length} room assignments${p.sample_data?' · sample data':''}`:'';
  const requirements=(state.requirements||[]).filter(r=>r.project_id===p?.project_id);
  $('#ask-requirements').hidden=!requirements.length;
  $('#ask-requirement-list').innerHTML=requirements.map(r=>`<article class="finding"><h4>${esc(r.subject)}</h4><p>${esc(r.statement)}</p><div class="sources">${sourceChip(r.source)}</div></article>`).join('');
  updateAskType();
}
export function updateAskType() {
  const p=state.projects.find(p=>p.project_id===$('#ask-project').value);
  const placement=$('#ask-check-type').value==='placement';
  $('#ask-location-hint').hidden=!placement;
  if (placement) $('#ask-context').open=true;
  const asset=p?.allocations[0]?.asset_id;
  const questions=placement ? ['Does this exact unit belong in this room?']
    : [asset?`Where should ${asset} be installed?`:'What locations are recorded?',
      p?.order_id?`What is due for order ${p.order_id}?`:'What is due for delivery?',
      asset?`What was decided about storing ${asset}?`:'What decisions are recorded?'];
  $('#ask-examples').innerHTML=questions.map(q=>`<button type="button" class="source-chip" data-question="${esc(q)}">${esc(q)}</button>`).join('');
}

export function selectAskFile(file) {
  releaseEvidence(askEvidence);
  askEvidence=undefined;
  message('#ask-file-error','');
  try {
    if(file) askEvidence=uploadEvidence(file);
  } catch(error) {
    $('#ask-file').value='';
    message('#ask-file-error',error.message);
  }
  drawPreview($('#ask-preview'),askEvidence,'Selected attachment',evidence=>{
    if (evidence !== askEvidence) return;
    message('#ask-file-error','Trim the video to 30 seconds or choose a still photo.');
    syncAskSubmit();
  });
  $('#ask-file-label').textContent=askEvidence ? 'Replace attachment' : 'Choose a photo or video';
  $('#ask-clear-file').hidden=!file;
  syncAskSubmit();
}

function answerReferences(result) {
  const collected=new Map();
  function add(source,citation) {
    if(!source || source.document_id==='verification-engine')return;
    const key=source.document_id+'|'+source.locator;
    if(!collected.has(key)||citation?.record_text)collected.set(key,{source,citation});
  }
  (result.claims||[]).forEach(c=>(c.citations||[]).forEach(cite=>add(cite.source,cite)));
  (result.checks||[]).forEach(c=>(c.findings||[]).forEach(f=>(f.sources||[]).forEach(s=>add(s))));
  if (result.photo?.video_path) add(result.photo.observation?.source);
  return [...collected.values()].map(({source,citation})=>{
    let record;
    try{record=JSON.parse(citation?.record_text||'null');}catch{}
    const requirement=(state.requirements||[]).find(r=>r.source.document_id===source.document_id&&r.source.locator===source.locator)
      || (record?.statement&&record?.subject?record:null);
    if(requirement)return {source,label:`${nice(requirement.subject.replace(/^any\s+/i,''))} rule`,quote:requirement.statement,action:'View rule'};
    if(videoPath.test(source.document_id))return {source,label:'Uploaded video',quote:'',action:'Play video'};
    if(/\.(png|jpg|jpeg|webp)$/i.test(source.document_id)||/submitted photo/i.test(source.locator))return {source,label:'Uploaded photo',quote:'',action:'View photo'};
    const meeting=state.manifest.meetings.find(m=>m.id===source.document_id||m.record===source.document_id);
    if(meeting){const stamp=source.locator.match(/,\s*([\d.]+)-/);return {source,label:`${meeting.name}${stamp?' · '+time(Number(stamp[1])):''}`,quote:citation?.quote||'',action:'View meeting'};}
    if(source.document_id==='user-confirmed-location'||source.document_id==='user-supplied-context')return {source,label:'Details you supplied',quote:'',action:'View details'};
    const label=/\/order_lines\//.test(source.locator)?'Purchase order':/\/allocations\//.test(source.locator)?'Location record':/\/shipments\//.test(source.locator)?'Delivery record':'Saved project record';
    return {source,label,quote:'',action:'View record'};
  });
}

function renderAnswer(result, question, project) {
  const labels={supported:'Supported by the records',mismatch:"Doesn't match",conflict:'Records disagree',unknown:"Can't confirm yet",needs_review:'Needs a closer look'};
  const displayStatus = result.status === 'supported' && result.next_action === 'review_with_engineer' ? 'needs_review' : result.status;
  const klass=({mismatch:'conflict',conflict:'conflict',unknown:'unknown',needs_review:'review'})[displayStatus]||'';
  const references=answerReferences(result);
  const statements=[...new Set((result.claims||[]).map(c=>c.statement))];
  const missing=(result.missing_information||[]).filter(m=>!m.startsWith('Review the deterministic check below'));
  $('#ask-result').innerHTML=`<div class="card-heading"><h2>Project answer</h2></div>
    <p class="result-context">${esc(project)}</p>
    <p class="asked-question">${esc(question)}</p><div class="result-banner ${klass}"><strong>${esc(labels[displayStatus]||nice(displayStatus))}</strong></div>
    ${confidenceLine(result)}
    ${result.next_action==='review_with_engineer' ? '<p class="help">Review the cited evidence with the project engineer before acting on this answer.</p>' : ''}
    <div class="short-answer">${statements.map(s=>`<p>${esc(s)}</p>`).join('')}${!statements.length&&!missing.length?'<p>There is not enough information to answer this yet.</p>':''}</div>
    ${missing.length?`<div class="answer-missing"><h3>What’s still needed</h3><ul>${missing.map(m=>`<li>${esc(m)}</li>`).join('')}</ul></div>`:''}
    ${(result.checks||[]).length?'<div id="ask-checks"></div>':''}
    ${references.length?`<section class="answer-references" aria-label="References"><h3>Reference${references.length===1?'':'s'}</h3>${references.map(ref=>`<div class="answer-reference"><div><strong>${esc(ref.label)}</strong>${ref.quote?`<p>${esc(ref.quote)}</p>`:''}</div><button class="text-button" data-source="${esc(encodeURIComponent(JSON.stringify(ref.source)))}">${esc(ref.action)}</button></div>`).join('')}</section>`:''}
    <details class="json-details answer-technical"><summary>Technical details</summary>
      <div class="action-row"><span class="help">Original records and full checks</span><button id="ask-export" class="quiet">Export JSON</button></div>
      ${(result.claims||[]).map(c=>`<article class="finding"><p>${esc(c.statement)}</p>${(c.citations||[]).map(cite=>`<details class="answer-citation"><summary>${esc(cite.evidence_id)} · ${esc(cite.source.document_id)} · ${esc(cite.source.locator)}</summary><blockquote>${esc(cite.quote)}</blockquote><pre>${esc(cite.record_text)}</pre>${sourceChip(cite.source)}</details>`).join('')}</article>`).join('')}
      ${result.retrieval?`<p class="help">Retrieved ${result.retrieval.retrieved_records} of ${result.retrieval.total_records} project records. ${esc(result.metrics?.model||'')}</p>`:''}
      <p class="help">${esc(result.note||'')}</p><pre>${esc(JSON.stringify(result,null,2))}</pre>
    </details>`;
  (result.checks||[]).forEach((check,i)=>{const div=document.createElement('div');div.id=`ask-check-${i}`;div.className='ask-check-report';$('#ask-checks').append(div);renderResult(check,`#${div.id}`);});
  $('#ask-export').addEventListener('click',()=>{const url=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='project-answer.json';a.click();URL.revokeObjectURL(url);});
}

export async function askProject(event) {
  event.preventDefault();
  const form=$('#ask-form');
  const button=$('#ask-submit');
  if (!state.settings.configured || button.disabled) return;
  const question=$('#ask-question').value.trim();
  if (!question) {
    message('#ask-form-error','Enter a project question.');
    $('#ask-question').focus();
    return;
  }
  const target=$('#ask-result');
  const project=$('#ask-project').selectedOptions[0]?.textContent;
  const request={
    project_id:$('#ask-project').value, question, check_type:$('#ask-check-type').value,
    asset_id:$('#ask-asset').value.trim(), location_id:$('#ask-location').value.trim(),
    purpose:$('#ask-purpose').value, shipment_id:$('#ask-shipment').value
  };
  message('#ask-form-error','');
  setBusy(form,true);
  button.textContent='Asking project…';
  target.setAttribute('aria-busy','true');
  target.innerHTML='<h2>Project answer</h2><div class="pending-state" role="status"><strong>Looking through project records…</strong><p>The answer will include the records it used.</p></div>';
  try {
    if (askEvidence?.type === 'video/mp4') {
      request.video_base64=await readEvidence(askEvidence);
    } else if (askEvidence) {
      request.mime_type=askEvidence.type;
      request.image_base64=await readEvidence(askEvidence);
    }
    renderAnswer(await api('/api/ask',request),question,project);
  } catch (error) {
    target.innerHTML='<h2>Project answer</h2>';
    showFailedResult(target,'Couldn’t answer the question',error,'#ask-submit');
    return;
  } finally {
    target.removeAttribute('aria-busy');
    setBusy(form,false);
    syncAskSubmit();
    button.textContent='Ask Project';
  }
  showResult(target);
}
