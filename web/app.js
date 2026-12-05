const $ = s => document.querySelector(s);
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fileUrl = path => '/files/' + path.split('/').map(encodeURIComponent).join('/');
const nice = value => String(value || '').replaceAll('_',' ').replace(/\b\w/g, c => c.toUpperCase());
const time = seconds => `${Math.floor(seconds / 60).toString().padStart(2,'0')}:${Math.floor(seconds % 60).toString().padStart(2,'0')}`;
let state;
let handlersBound = false;
let askPhoto;
let placementEvidence;
let placementFollowUp;
let placementFinished = false;

async function api(path, body) {
  const controller = new AbortController();
  const timer = setTimeout(()=>controller.abort(), body===undefined?15000:120000);
  let response;
  try {
    response = await fetch(path, {cache:'no-store',signal:controller.signal,...(body === undefined ? {} : {method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':state.csrf},body:JSON.stringify(body)})});
  } catch (error) {
    throw new Error(error.name==='AbortError'
      ? 'The local server did not respond in time. Keep the Start Web.cmd terminal open and retry.'
      : 'The browser could not reach the local server. Keep the Start Web.cmd terminal open, then retry.');
  } finally { clearTimeout(timer); }
  let value;
  try { value = await response.json(); }
  catch { throw new Error(`The server returned an unexpected response (HTTP ${response.status}). Open the address printed by Start Web.cmd.`); }
  if (!response.ok) throw new Error((value.error||`Request failed (HTTP ${response.status}).`) + (value.details ? '\n' + value.details.map(d=>`${d.field}: ${d.message}`).join('\n') : ''));
  return value;
}
function notice(message, error=false) {
  const box=$('#notice'); box.textContent=message; box.hidden=false; box.classList.toggle('error',error);
  clearTimeout(notice.timer); notice.timer=setTimeout(()=>box.hidden=true,error?12000:5500);
}
function bind(selector, event, callback) {
  $(selector).addEventListener(event, async e => {
    const button=e.currentTarget;
    try { if(button.tagName==='BUTTON') button.disabled=true; await callback(e); }
    catch(error) { notice(error.message,true); }
    finally { if(button.tagName==='BUTTON') button.disabled=false; }
  });
}
function page(name) {
  document.querySelectorAll('.page').forEach(p=>p.hidden=p.id!==`page-${name}`);
  document.querySelectorAll('.nav').forEach(n=>n.classList.toggle('active',n.dataset.page===name));
  $('#page-label').textContent=({placement:'FinalCheck',ask:'Ask project',library:'Test data library',settings:'Model settings'})[name];
  window.scrollTo({top:0,behavior:'smooth'});
}
function sourceChip(source) {
  const label=source.document_id.split('/').pop();
  return `<button class="source-chip" data-source="${esc(encodeURIComponent(JSON.stringify(source)))}">${esc(label)} · ${esc(source.locator)}</button>`;
}
async function openSource(source) {
  $('#source-title').textContent=source.document_id;
  const body=$('#source-body'); body.replaceChildren();
  let path=source.document_id;
  if (placementEvidence && path === placementEvidence.digest) {
    const video = placementEvidence.type === 'video/mp4';
    const media = document.createElement(video ? 'video' : 'img');
    if (video) {
      media.controls = true;
      media.addEventListener('loadedmetadata', () => {
        media.currentTime = Number(source.locator.match(/at ([\d.]+)s/)?.[1] || 0);
      }, {once:true});
    } else media.alt = 'Submitted placement photo';
    media.src = placementEvidence.url;
    body.append(media);
    $('#source-title').textContent = source.locator;
    $('#source-dialog').showModal();
    return;
  }
  const meeting=state.manifest.meetings.find(m=>m.id===path);
  if(meeting) path=meeting.record;
  if(!/^(dataset|runtime\/uploads|samples)\//.test(path)) {
    const pre=document.createElement('pre'); pre.textContent=JSON.stringify(source,null,2); body.append(pre);
    const note=document.createElement('p'); note.textContent='The original file is not available in this local dataset.'; body.append(note);
  } else if(/\.(png|jpg|webp)$/i.test(path)) {
    const img=document.createElement('img'); img.src=fileUrl(path); img.alt='Source evidence: '+path; body.append(img);
  } else if(path.endsWith('.pdf')) {
    const frame=document.createElement('iframe'); frame.src=fileUrl(path); frame.title='Sample PDF document'; body.append(frame);
  } else {
    let record=await api(fileUrl(path));
    if(source.locator.startsWith('/')) {
      const pointer=source.locator.split(' ')[0];
      try { record=pointer.split('/').slice(1).reduce((v,k)=>v[k],record); } catch {}
    }
    if(meeting?.audio) {
      const audio=document.createElement('audio'); audio.src=fileUrl(meeting.audio); audio.controls=true; body.append(audio);
      const match=source.locator.match(/,\s*([\d.]+)-/);
      if(match) audio.addEventListener('loadedmetadata',()=>audio.currentTime=Number(match[1]),{once:true});
    }
    const pre=document.createElement('pre'); pre.textContent=JSON.stringify(record,null,2);
    if(typeof record?.statement==='string'&&typeof record?.subject==='string') {
      $('#source-title').textContent=nice(record.subject.replace(/^any\s+/i,''))+' rule';
      const text=document.createElement('p');text.textContent=record.statement;body.append(text);
      const details=document.createElement('details');const summary=document.createElement('summary');summary.textContent='Record details';details.append(summary,pre);body.append(details);
    }else body.append(pre);
  }
  if(!$('#source-dialog').open) $('#source-dialog').showModal();
}
function renderResult(result, target) {
  const status=result.status || 'evidence_found';
  const title=result.next_action === 'provide_evidence' ? 'More evidence needed' : ({manual_review:'Engineer review needed',observed_match:'Correct location',needs_review:'Review needed',mismatch:'Wrong location',conflict:'Records disagree',unknown:'Cannot verify from these records',evidence_found:'Supporting statements found',extracted_for_review:'Extraction ready for review'})[status] || nice(status);
  const klass=({needs_review:'review',mismatch:'conflict',conflict:'conflict',unknown:'unknown'})[status] || '';
  const placementCompared = result.examined_views && result.next_action === 'complete';
  const guidance = result.placement_guidance || result.message || (placementCompared ? 'The observed location was checked against the saved assignment.' :
    result.next_action === 'provide_evidence' ? 'Choose a follow-up file to check the same placement.' :
    result.requires_human_review ? 'Review the evidence before taking action.' : 'This finding does not authorize receipt or installation.');
  let html=`<div class="card-heading"><h2>Verification report</h2><button class="quiet export-result">Export JSON</button></div><div class="result-banner ${klass}"><strong>${esc(title)}</strong><p>${esc(guidance)}</p></div>`;
  if(result.execution_mode) html+='<span class="tag subtle">Reviewed fixtures · no AI call</span>';
  if(result.lines) html+=`<div class="table-wrap"><table><thead><tr><th>Model</th><th>Ordered</th><th>Earlier</th><th>Due today</th><th>Confirmed</th></tr></thead><tbody>${result.lines.map(l=>`<tr><td>${esc(l.model)}</td><td>${l.po_ordered}</td><td>${l.previously_received}</td><td>${l.expected_this_shipment}</td><td>${l.observed_confirmed}</td></tr>`).join('')}</tbody></table></div>`;
  html+=(result.findings||[]).map(f=>`<article class="finding"><h4>${esc(nice(f.code))}</h4><p>${esc(f.message)}</p><div class="sources">${(f.sources||[]).map(sourceChip).join('')}</div></article>`).join('');
  if(result.decisions) html+=result.decisions.map(d=>`<article class="decision"><span class="tag">${esc(d.superseded?'Superseded':nice(d.status))}</span><strong> ${esc(d.asset_id)} · ${esc(d.value)}</strong><blockquote>${esc(d.quote)}</blockquote>${sourceChip(d.source)}</article>`).join('');
  if(result.meeting_evidence?.decisions?.length) html+=`<details class="json-details"><summary>Related meeting statements (${result.meeting_evidence.decisions.length})</summary>${result.meeting_evidence.decisions.map(d=>`<article class="decision"><span class="tag">${esc(nice(d.status))}</span><blockquote>${esc(d.quote)}</blockquote>${sourceChip(d.source)}</article>`).join('')}</details>`;
  const strength = result.examined_views ? '' : `Evidence strength: ${Math.round((result.confidence||0)*100)}% · heuristic, not a probability`;
  html+=`<div class="result-meta"><span>${strength}</span><span>${result.elapsed_seconds!==undefined?result.elapsed_seconds+'s · ':''}Human approval retained</span></div><details class="json-details"><summary>Structured output</summary><pre>${esc(JSON.stringify(result,null,2))}</pre></details>`;
  $(target).innerHTML=html;
  $(target).querySelector('.export-result').addEventListener('click',()=>{
    const url=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:'application/json'}));
    const a=document.createElement('a'); a.href=url; a.download='site-context-report.json'; a.click(); URL.revokeObjectURL(url);
  });
}
function projectOptions(selector, current) {
  $(selector).innerHTML=state.projects.map(p=>`<option value="${esc(p.project_id)}">${esc(state.manifest.projects.find(m=>m.id===p.project_id)?.name||p.project_id)}</option>`).join('');
  if(current) $(selector).value=current;
}
function updateSettings() {
  $('#placement-model').textContent = state.settings.configured
    ? `Checking sends your photo or sampled video frames to ${state.settings.provider} (${state.settings.model}). An unreadable photo may get one rotated retry. API charges may apply.`
    : 'Configure a vision model in Model settings to check a photo or video.';
  $('#model-status').textContent=state.settings.configured?'Model configured':'Offline fixtures';
  $('#settings-badge').textContent=state.settings.configured?'Configured':'Not configured';
  $('#model-id').value=state.settings.model;
  $('#model-provider').value=state.settings.provider || 'gemini';
  $('#ask-model-note').textContent=state.settings.configured
    ? `${nice(state.settings.provider)} · ${state.settings.model}. Asking sends this project's retrieved records and any attached photo to the provider; API charges may apply.`
    : 'Add your Gemini key to .env and restart the server, or configure it in Model settings. The test data library remains available without a key.';
}

function updateAskProject() {
  const p=state.projects.find(p=>p.project_id===$('#ask-project').value);
  $('#ask-shipment').innerHTML='<option value="">No delivery comparison</option>'+(p?.shipments||[]).map(s=>`<option value="${esc(s.shipment_id)}">${esc(s.shipment_id)}</option>`).join('');
  $('#ask-asset').value='';$('#ask-location').value='';
  $('#ask-context-note').textContent=p?`Order ${p.order_id} · ${p.order_lines.length} order lines · ${p.allocations.length} location allocations${p.sample_data?' · synthetic data':''}`:'';
  const requirements=(state.requirements||[]).filter(r=>r.project_id===p?.project_id);
  $('#ask-requirements').hidden=!requirements.length;
  $('#ask-requirement-list').innerHTML=requirements.map(r=>`<article class="finding"><h4>${esc(r.subject)}</h4><p>${esc(r.statement)}</p><div class="sources">${sourceChip(r.source)}</div></article>`).join('');
  const asset=p?.allocations[0]?.asset_id;
  const questions=[asset?`Where should ${asset} be installed?`:'What locations are recorded?',`What quantities are expected for order ${p?.order_id||''}?`,asset?`What was decided about storing ${asset}?`:'What decisions are recorded?'];
  $('#ask-examples').innerHTML=questions.map(q=>`<button type="button" class="source-chip" data-question="${esc(q)}">${esc(q)}</button>`).join('');
}

async function selectAskPhoto(file) {
  askPhoto=undefined;$('#ask-preview').replaceChildren();$('#ask-clear-photo').hidden=true;
  if(!file)return;
  if(file.size>6_000_000 || !['image/png','image/jpeg','image/webp'].includes(file.type))throw new Error('Choose a JPEG, PNG or WebP image up to 6 MB.');
  const reader=new FileReader();
  const data=await new Promise((resolve,reject)=>{reader.onload=()=>resolve(reader.result);reader.onerror=()=>reject(new Error('Could not read the photo.'));reader.readAsDataURL(file);});
  askPhoto={image_base64:data.split(',')[1],mime_type:file.type};
  $('#ask-preview').innerHTML=`<img src="${esc(data)}" alt="Your selected site evidence"><p class="help">${esc(file.name)}</p>`;
  $('#ask-clear-photo').hidden=false;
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
  return [...collected.values()].map(({source,citation})=>{
    let record;
    try{record=JSON.parse(citation?.record_text||'null');}catch{}
    const requirement=(state.requirements||[]).find(r=>r.source.document_id===source.document_id&&r.source.locator===source.locator)
      || (record?.statement&&record?.subject?record:null);
    if(requirement)return {source,label:`${nice(requirement.subject.replace(/^any\s+/i,''))} rule`,quote:requirement.statement,action:'View rule'};
    if(/\.(png|jpg|jpeg|webp)$/i.test(source.document_id)||/submitted photo/i.test(source.locator))return {source,label:'Uploaded photo',quote:'',action:'View photo'};
    const meeting=state.manifest.meetings.find(m=>m.id===source.document_id||m.record===source.document_id);
    if(meeting){const stamp=source.locator.match(/,\s*([\d.]+)-/);return {source,label:`${meeting.name}${stamp?' · '+time(Number(stamp[1])):''}`,quote:citation?.quote||'',action:'View meeting'};}
    if(source.document_id==='user-confirmed-location'||source.document_id==='user-supplied-context')return {source,label:'Details you supplied',quote:'',action:'View details'};
    const label=/\/order_lines\//.test(source.locator)?'Purchase order':/\/allocations\//.test(source.locator)?'Location record':/\/shipments\//.test(source.locator)?'Delivery record':'Saved project record';
    return {source,label,quote:'',action:'View record'};
  });
}

function renderAnswer(result, question) {
  const labels={supported:'Supported by the records',mismatch:"Doesn't match",conflict:'Records disagree',unknown:"Can't confirm yet",needs_review:'Needs a closer look'};
  const klass=({mismatch:'conflict',conflict:'conflict',unknown:'unknown',needs_review:'review'})[result.status]||'';
  const references=answerReferences(result);
  const statements=[...new Set((result.claims||[]).map(c=>c.statement))].slice(0,2);
  const missing=(result.missing_information||[]).filter(m=>!m.startsWith('Review the deterministic check below')).slice(0,2);
  $('#ask-result').innerHTML=`<div class="card-heading"><h2>Answer</h2></div>
    <p class="asked-question">${esc(question)}</p><div class="result-banner ${klass}"><strong>${esc(labels[result.status]||nice(result.status))}</strong></div>
    <div class="short-answer">${statements.map(s=>`<p>${esc(s)}</p>`).join('')}${!statements.length&&!missing.length?'<p>There is not enough information to answer this yet.</p>':''}</div>
    ${missing.length?`<div class="answer-missing">${missing.map(m=>`<p>${esc(m)}</p>`).join('')}</div>`:''}
    ${references.length?`<section class="answer-references" aria-label="References"><h3>Reference${references.length===1?'':'s'}</h3>${references.map(ref=>`<div class="answer-reference"><div><strong>${esc(ref.label)}</strong>${ref.quote?`<p>${esc(ref.quote)}</p>`:''}</div><button class="text-button" data-source="${esc(encodeURIComponent(JSON.stringify(ref.source)))}">${esc(ref.action)}</button></div>`).join('')}</section>`:''}
    <details class="json-details answer-technical"><summary>Technical details</summary>
      <div class="action-row"><span class="help">Original records and full checks</span><button id="ask-export" class="quiet">Export JSON</button></div>
      ${(result.claims||[]).map(c=>`<article class="finding"><p>${esc(c.statement)}</p>${(c.citations||[]).map(cite=>`<details class="answer-citation"><summary>${esc(cite.evidence_id)} · ${esc(cite.source.document_id)} · ${esc(cite.source.locator)}</summary><blockquote>${esc(cite.quote)}</blockquote><pre>${esc(cite.record_text)}</pre>${sourceChip(cite.source)}</details>`).join('')}</article>`).join('')}
      ${(result.checks||[]).length?'<div id="ask-checks"></div>':''}
      ${result.retrieval?`<p class="help">Retrieved ${result.retrieval.retrieved_records} of ${result.retrieval.total_records} project records. ${esc(result.metrics?.model||'')}</p>`:''}
      <p class="help">${esc(result.note||'')}</p><pre>${esc(JSON.stringify(result,null,2))}</pre>
    </details>`;
  (result.checks||[]).forEach((check,i)=>{const div=document.createElement('div');div.id=`ask-check-${i}`;div.className='ask-check-report';$('#ask-checks').append(div);renderResult(check,`#${div.id}`);});
  $('#ask-export').addEventListener('click',()=>{const url=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='project-answer.json';a.click();URL.revokeObjectURL(url);});
}
function renderLibrary() {
  $('#home-lab-card').hidden=!state.home_lab;
  const c=state.manifest.counts;
  $('#dataset-stats').innerHTML=[[c.projects,'Linked sample projects'],[c.scenarios,'Test scenarios'],[c.images,'Synthetic item renders'],[c.audio,'Synthetic meeting recordings']].map(([n,t])=>`<div class="stat"><strong>${n}</strong><span>${t}</span></div>`).join('');
  $('#project-library').innerHTML=state.manifest.projects.map(p=>`<article class="card library-project"><div class="card-heading"><h2>${esc(p.name)}</h2><span class="tag subtle">${esc(p.split)}</span></div><p class="help">Linked PO, delivery expectation, prior receipt counts, asset locations and meeting evidence.</p><img src="${fileUrl(p.site_plan)}" alt="Synthetic location plan for ${esc(p.name)}"><div class="document-links">${p.documents.map((d,i)=>`<a href="${fileUrl(d)}" target="_blank" rel="noopener">${['PO PDF','Delivery PDF','Allocation PDF'][i]}</a>`).join('')}<a href="${fileUrl(p.record)}" target="_blank" rel="noopener">Project JSON</a></div></article>`).join('');
}
async function refreshProjects(current = $('#ask-project').value) {
  state=await api('/api/bootstrap');
  projectOptions('#placement-project',current);
  resetPlacement();
  projectOptions('#ask-project',current);updateAskProject();renderLibrary();
}

function resetPlacement() {
  placementFollowUp = undefined;
  placementFinished = false;
  if (placementEvidence) URL.revokeObjectURL(placementEvidence.url);
  placementEvidence = undefined;
  $('#placement-file').value = '';
  $('#placement-submit').hidden = false;
  $('#placement-submit').textContent = 'Verify placement';
  $('#placement-new').hidden = true;
  $('#placement-result').textContent = 'Choose a file to check this placement.';
}

async function verifyPlacement(event) {
  event.preventDefault();
  if (!state.settings.configured) {
    page('settings');
    throw new Error('Configure a vision model to verify placement.');
  }
  const file = $('#placement-file').files[0];
  const form = $('#placement-form');
  const button = $('#placement-submit');
  if (button.disabled || placementFinished) return;
  if (!file || !['image/png','image/jpeg','image/webp','video/mp4'].includes(file.type))
    throw new Error('Choose a JPEG, PNG, WebP or MP4 file.');
  if (file.size > (file.type === 'video/mp4' ? 18000000 : 6000000))
    throw new Error('Use a photo up to 6 MB or MP4 up to 18 MB.');
  const project_id = $('#placement-project').value;
  const purpose = $('#placement-purpose').value;
  for (const control of form.elements) control.disabled = true;
  const target = $('#placement-result');
  target.textContent = 'Reading the asset tag and room sign…';
  if (placementEvidence) URL.revokeObjectURL(placementEvidence.url);
  placementEvidence = undefined;
  try {
    const data = await new Promise((resolve,reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(new Error('Could not read the selected file.'));
      reader.readAsDataURL(file);
    });
    const report = await api('/api/verify-material-placement', {
      project_id, purpose, mime_type:file.type, media_base64:data.split(',')[1], follow_up_id:placementFollowUp
    });
    placementEvidence = {digest:report.examined_views[0].document_id, type:file.type, url:URL.createObjectURL(file)};
    renderResult(report, '#placement-result');
    const summary = document.createElement('p');
    const roomLabel = report.observed_room_label || report.observed_location_id;
    const assignment = report.expected_location_id &&
      `${report.asset_id} is assigned to ${report.expected_location_id} for ${purpose}.`;
    const room = roomLabel && `Room sign reads ${roomLabel}.`;
    const possibleMismatch = report.room_number_differs &&
      'If that sign shows the unit’s current room, the unit is in the wrong room.';
    summary.textContent = [assignment || [project_id, purpose, report.asset_id].filter(Boolean).join(' · '),
      room, possibleMismatch].filter(Boolean).join(' ');
    target.prepend(summary);
    const labels = [['asset',report.asset_candidates],['room',report.room_candidates]];
    for (const [kind, ids] of labels) {
      if (ids?.length) {
        const hint = document.createElement('p');
        hint.textContent = 'Possible '+kind+' IDs in this project (unconfirmed): '+ids.join(', ');
        summary.after(hint);
      }
    }
    if (report.asset_match_method === 'word_spelling' || report.room_match_method === 'word_spelling'
        || (report.observed_asset_label && report.observed_asset_label !== report.asset_id && report.asset_id)) {
      const detail = document.createElement('p');
      const rawLabels = [report.observed_asset_label, report.observed_room_label].filter(Boolean);
      const ids = [report.asset_id, report.observed_location_id].filter(Boolean);
      detail.textContent = `Labels read as ${rawLabels.join(' / ')}. Project lookup returned ${ids.join(' / ')}.`;
      summary.after(detail);
    }
    placementFollowUp = report.follow_up_id;
    placementFinished = report.next_action !== 'provide_evidence';
    $('#placement-file').value = '';
    button.hidden = placementFinished;
    button.textContent = 'Check follow-up evidence';
    $('#placement-new').hidden = false;
  } catch (error) {
    target.textContent = error.message;
  } finally {
    for (const control of form.elements) control.disabled = false;
  }
}

async function init() {
  state=await api('/api/bootstrap');
  projectOptions('#placement-project');
  projectOptions('#ask-project');
  const params=new URLSearchParams(window.location.search);
  const requestedProject=params.get('project');
  const defaultProject=state.projects.some(p=>p.project_id===requestedProject)?requestedProject:state.manifest.projects.find(p=>p.split==='development').id;
  $('#ask-project').value=defaultProject;
  $('#ask-check-type').value=params.get('check')==='placement'?'placement':'general';
  updateSettings();updateAskProject();renderLibrary();page(params.has('project') || params.has('check') ? 'ask' : 'placement');
  if (handlersBound) return;
  handlersBound = true;
  document.querySelectorAll('.nav').forEach(n=>n.addEventListener('click',()=>page(n.dataset.page)));
  bind('#model-status','click',()=>page('settings'));
  bind('#placement-form','submit',verifyPlacement);
  bind('#placement-project','change',resetPlacement);
  bind('#placement-purpose','change',resetPlacement);
  bind('#placement-new','click',resetPlacement);
  bind('#ask-project','change',updateAskProject);
  bind('#ask-examples','click',e=>{const b=e.target.closest('[data-question]');if(b){$('#ask-question').value=b.dataset.question;$('#ask-question').focus();}});
  bind('#ask-photo','change',e=>selectAskPhoto(e.target.files[0]));
  bind('#ask-clear-photo','click',()=>{$('#ask-photo').value='';return selectAskPhoto();});
  bind('#ask-form','submit',async e=>{
    e.preventDefault();
    if(!state.settings.configured){page('settings');throw new Error('Configure your Gemini key first.');}
    const button=$('#ask-submit');if(button.disabled)return;
    const question=$('#ask-question').value.trim();if(!question)throw new Error('Enter a project question.');
    button.disabled=true;button.textContent='Checking the project…';
    $('#ask-result').innerHTML='<div class="empty-state" role="status"><h3>Checking the supplied evidence…</h3><p>Retrieving project records and validating the answer sources.</p></div>';
    try{
      const r=await api('/api/ask',{project_id:$('#ask-project').value,question,check_type:$('#ask-check-type').value,asset_id:$('#ask-asset').value.trim(),location_id:$('#ask-location').value.trim(),purpose:$('#ask-purpose').value,shipment_id:$('#ask-shipment').value,...(askPhoto||{})});
      renderAnswer(r,question);
    }catch(error){$('#ask-result').innerHTML=`<div class="info-box"><h3>Could not complete this check</h3><p>${esc(error.message)}</p><p>No match or approval was recorded. Check Model settings and try again.</p></div>`;throw error;}
    finally{button.disabled=false;button.textContent='Ask project';}
  });
  bind('#model-provider','change',()=>{$('#api-key').value='';$('#model-id').value=$('#model-provider').value==='gemini'?'gemini-3.8-flash':'';});
  bind('#project-upload','change',async e=>{const file=e.target.files[0];if(!file)return;const project=JSON.parse(await file.text());await api('/api/project',{project});await refreshProjects(project.project_id);e.target.value='';notice('Project imported. Select Ask project to use its records.');});
  bind('#settings-form','submit',async e=>{e.preventDefault();state.settings=await api('/api/settings',{provider:$('#model-provider').value,api_key:$('#api-key').value,model:$('#model-id').value});$('#api-key').value='';updateSettings();notice('Configuration saved for this server session. No model call was made.');});
  bind('#clear-key','click',async()=>{state.settings=await api('/api/settings',{provider:$('#model-provider').value,clear_key:true,model:$('#model-id').value});updateSettings();notice('Key cleared from the running server session. Restart reloads any key stored in .env.');});
  bind('#evaluate','click',async()=>{const r=await api('/api/evaluate',{});$('#evaluation-card').hidden=false;$('#evaluation-card').innerHTML=`<h2>${r.passed} / ${r.total} reserved workflow checks passed</h2><p class="help">${esc(r.note)}</p>${r.cases.map(c=>`<div class="evaluation-row"><span>${esc(c.title)} · ${esc(c.scenario_id.split('-v1')[0])}</span><strong class="${c.passed?'pass':'fail'}">${c.passed?'Passed':'Failed'}</strong></div>`).join('')}`;$('#evaluation-card').scrollIntoView({behavior:'smooth'});});
  bind('#close-source','click',()=>{$('#source-dialog').close();$('#source-body').replaceChildren();});
  document.addEventListener('click',async e=>{try{const b=e.target.closest('[data-source]');if(b)await openSource(JSON.parse(decodeURIComponent(b.dataset.source)));}catch(error){notice(error.message,true);}});
}
async function boot() {
  const panel=$('#connection-help');
  const retry=$('#retry-connection');
  if(panel)panel.hidden=true;
  if(retry){retry.disabled=true;retry.textContent='Connecting…';}
  try {
    await init();
    $('#notice').hidden=true;
  } catch(error) {
    if(panel){panel.hidden=false;$('#connection-message').textContent=error.message;}
    notice('Could not load the workbench: '+error.message,true);
  } finally {
    if(retry){retry.disabled=false;retry.textContent='Retry connection';}
  }
}
$('#retry-connection')?.addEventListener('click',boot);
boot();
