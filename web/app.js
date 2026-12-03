const $ = s => document.querySelector(s);
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fileUrl = path => '/files/' + path.split('/').map(encodeURIComponent).join('/');
const nice = value => String(value || '').replaceAll('_',' ').replace(/\b\w/g, c => c.toUpperCase());
const time = seconds => `${Math.floor(seconds / 60).toString().padStart(2,'0')}:${Math.floor(seconds % 60).toString().padStart(2,'0')}`;
let state, selectedCase, selectedPhoto, currentMeeting, extractedDraft, lastResult;
let caseKind = 'delivery';
let handlersBound = false;
let askPhoto;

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
  $('#page-label').textContent=({ask:'Ask project',checks:'Site checks',memory:'Decision memory',library:'Test data library',settings:'Model settings'})[name];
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
function renderResult(result, target='#result-card') {
  lastResult=result;
  const status=result.status || 'evidence_found';
  const title=({observed_match:'Observed evidence matches',needs_review:'Review needed',mismatch:'Location mismatch',conflict:'Records disagree',unknown:'Cannot verify from these records',evidence_found:'Supporting statements found',extracted_for_review:'Extraction ready for review'})[status] || nice(status);
  const klass=({needs_review:'review',mismatch:'conflict',conflict:'conflict',unknown:'unknown'})[status] || '';
  let html=`<div class="card-heading"><h2>Verification report</h2><button class="quiet export-result">Export JSON</button></div><div class="result-banner ${klass}"><strong>${esc(title)}</strong><p>${result.requires_human_review ? 'Review the evidence before taking action.' : 'This finding does not authorize receipt or installation.'}</p></div>`;
  if(result.execution_mode) html+='<span class="tag subtle">Reviewed fixtures · no AI call</span>';
  if(result.lines) html+=`<div class="table-wrap"><table><thead><tr><th>Model</th><th>Ordered</th><th>Earlier</th><th>Due today</th><th>Confirmed</th></tr></thead><tbody>${result.lines.map(l=>`<tr><td>${esc(l.model)}</td><td>${l.po_ordered}</td><td>${l.previously_received}</td><td>${l.expected_this_shipment}</td><td>${l.observed_confirmed}</td></tr>`).join('')}</tbody></table></div>`;
  html+=(result.findings||[]).map(f=>`<article class="finding"><h4>${esc(nice(f.code))}</h4><p>${esc(f.message)}</p><div class="sources">${(f.sources||[]).map(sourceChip).join('')}</div></article>`).join('');
  if(result.decisions) html+=result.decisions.map(d=>`<article class="decision"><span class="tag">${esc(d.superseded?'Superseded':nice(d.status))}</span><strong> ${esc(d.asset_id)} · ${esc(d.value)}</strong><blockquote>${esc(d.quote)}</blockquote>${sourceChip(d.source)}</article>`).join('');
  if(result.meeting_evidence?.decisions?.length) html+=`<details class="json-details"><summary>Related meeting statements (${result.meeting_evidence.decisions.length})</summary>${result.meeting_evidence.decisions.map(d=>`<article class="decision"><span class="tag">${esc(nice(d.status))}</span><blockquote>${esc(d.quote)}</blockquote>${sourceChip(d.source)}</article>`).join('')}</details>`;
  html+=`<div class="result-meta"><span>Evidence strength: ${Math.round((result.confidence||0)*100)}% · heuristic, not a probability</span><span>${result.elapsed_seconds!==undefined?result.elapsed_seconds+'s · ':''}Human approval retained</span></div><details class="json-details"><summary>Structured output</summary><pre>${esc(JSON.stringify(result,null,2))}</pre></details>`;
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
function renderCases() {
  const cases=state.scenarios.filter(c=>c.project_id===$('#project-select').value && c.kind===caseKind);
  $('#case-count').textContent=cases.length+' cases';
  $('#scenario-list').innerHTML=cases.map(c=>`<button class="scenario" data-case="${esc(c.id)}"><span class="case-icon">${c.kind==='delivery'?'▣':'⌖'}</span><span><strong>${esc(c.title)}</strong><small>${esc(c.split==='evaluation'?'Reserved project':'Development project')}</small></span></button>`).join('');
  if(cases.length) selectCase(cases[0].id);
  else { $('#case-title').textContent='No packaged scenarios for this project'; $('#case-description').textContent='Use the custom evidence forms below.'; $('#evidence-gallery').replaceChildren(); $('#record-summary').replaceChildren(); selectedCase=null; $('#run-case').disabled=true; }
}
function selectCase(id) {
  selectedCase=state.scenarios.find(c=>c.id===id);
  document.querySelectorAll('.scenario').forEach(b=>b.classList.toggle('selected',b.dataset.case===id));
  $('#run-case').disabled=false;
  $('#case-title').textContent=selectedCase.title;
  $('#case-description').textContent=selectedCase.description;
  $('#split-tag').textContent=selectedCase.split;
  $('#evidence-gallery').innerHTML=selectedCase.media.length?selectedCase.media.map((path,i)=>`<div class="evidence-image"><img src="${fileUrl(path)}" alt="Synthetic test evidence ${i+1}" data-image-source="${esc(path)}"><div class="image-footer"><span>${selectedCase.kind==='placement'?'SAMPLE SITE PLAN':'SYNTHETIC RENDER'} ${i+1}</span>${path.includes('/evidence/')?`<button data-photo="${esc(path)}">Use in photo test</button>`:''}</div></div>`).join(''):'<div class="info-box">No image evidence is supplied in this test case.</div>';
  const p=state.projects.find(p=>p.project_id===selectedCase.project_id);
  const meta=state.manifest.projects.find(m=>m.id===p.project_id);
  const args=selectedCase.payload;
  $('#record-summary').innerHTML=`<div class="summary-row"><span>Purchase order</span><strong>${esc(p.order_id)}</strong></div>`+(selectedCase.kind==='delivery'?`<div class="summary-row"><span>Shipment</span><strong>${esc(args.shipment_id)}</strong></div><div class="summary-row"><span>Supplied observations</span><strong>${args.observations.length}</strong></div>`:`<div class="summary-row"><span>Asset / purpose</span><strong>${esc(args.observation.asset_id)} / ${esc(args.observation.purpose)}</strong></div><div class="summary-row"><span>Observed location</span><strong>${esc(args.observation.observed_location_id||'Not established')}</strong></div>`)+`<div class="sources">${meta.documents.map((d,i)=>`<button class="source-chip" data-source="${esc(encodeURIComponent(JSON.stringify({document_id:d,locator:'sample PDF'})))}">${['Purchase order','Delivery note','Allocation register'][i]}</button>`).join('')}</div>`;
  $('#result-card').innerHTML='<div class="empty-state"><div class="empty-icon">✓</div><h3>A finding you can trace.</h3><p>Run this check to compare the supplied evidence with its project records.</p></div>';
}
function updateCustomProject() {
  const project=state.projects.find(p=>p.project_id===$('#custom-project').value);
  $('#custom-shipment').innerHTML=(project?.shipments||[]).map(s=>`<option>${esc(s.shipment_id)}</option>`).join('');
  if(project?.allocations.length) $('#asset-id').value=project.allocations[0].asset_id;
}
function updateSettings() {
  $('#model-status').textContent=state.settings.configured?'Model configured':'Offline fixtures';
  $('#settings-badge').textContent=state.settings.configured?'Configured':'Not configured';
  $('#model-id').value=state.settings.model;
  $('#model-provider').value=state.settings.provider || 'gemini';
  $('#ask-model-note').textContent=state.settings.configured
    ? `${nice(state.settings.provider)} · ${state.settings.model}. Asking sends this project's retrieved records and any attached photo to the provider; API charges may apply.`
    : 'Add your Gemini key to .env and restart the server, or configure it in Model settings. Sample checks remain available without a key.';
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
async function selectPhoto(blob, name) {
  if(blob.size>6_000_000) throw new Error('Choose an image smaller than 6 MB.');
  const reader=new FileReader();
  const data=await new Promise((resolve,reject)=>{reader.onload=()=>resolve(reader.result);reader.onerror=reject;reader.readAsDataURL(blob);});
  selectedPhoto={image_base64:data.split(',')[1],mime_type:blob.type,name};
  $('#upload-preview').innerHTML=`<img src="${esc(data)}" alt="Selected equipment evidence"><p class="help">${esc(name)}</p>`;
}
async function showMeeting(id) {
  const meta=state.manifest.meetings.find(m=>m.id===id);
  if(!meta) return;
  currentMeeting=await api(fileUrl(meta.record));
  const audio=$('#meeting-audio'); audio.pause();
  if(meta.audio) {audio.src=fileUrl(meta.audio);audio.hidden=false;$('#audio-note').textContent='Local computer-generated speech. Segment times are measured from this audio.';}
  else {audio.removeAttribute('src');audio.hidden=true;$('#audio-note').textContent='Synthetic text transcript. Audio has not been generated for this record.';}
  $('#transcript').innerHTML=currentMeeting.segments.map(s=>`<article class="segment"><button class="time-button" data-time="${s.start_seconds}">${time(s.start_seconds)}</button><p>${esc(s.text)}</p></article>`).join('');
  $('#memory-project').value=currentMeeting.project_id;
  updateMemoryCases();
  $('#memory-asset').value=currentMeeting.decisions[0]?.asset_id||'';
  $('#meeting-draft').hidden=true;$('#save-meeting-draft').hidden=true;
}
function updateMemoryCases() {
  $('#memory-case').innerHTML='<option value="">Search imported project memory</option>'+state.scenarios.filter(c=>c.project_id===$('#memory-project').value&&c.kind==='memory').map(c=>`<option value="${esc(c.id)}">${esc(c.title)}</option>`).join('');
}
function renderLibrary() {
  $('#home-lab-card').hidden=!state.home_lab;
  const c=state.manifest.counts;
  $('#dataset-stats').innerHTML=[[c.projects,'Linked sample projects'],[c.scenarios,'Test scenarios'],[c.images,'Synthetic item renders'],[c.audio,'Synthetic meeting recordings']].map(([n,t])=>`<div class="stat"><strong>${n}</strong><span>${t}</span></div>`).join('');
  $('#project-library').innerHTML=state.manifest.projects.map(p=>`<article class="card library-project"><div class="card-heading"><h2>${esc(p.name)}</h2><span class="tag subtle">${esc(p.split)}</span></div><p class="help">Linked PO, delivery expectation, prior receipt counts, asset locations and meeting evidence.</p><img src="${fileUrl(p.site_plan)}" alt="Synthetic location plan for ${esc(p.name)}"><div class="document-links">${p.documents.map((d,i)=>`<a href="${fileUrl(d)}" target="_blank" rel="noopener">${['PO PDF','Delivery PDF','Allocation PDF'][i]}</a>`).join('')}<a href="${fileUrl(p.record)}" target="_blank" rel="noopener">Project JSON</a></div></article>`).join('');
}
async function refreshProjects() {
  const current=$('#custom-project').value;
  state=await api('/api/bootstrap');
  projectOptions('#custom-project',current);projectOptions('#memory-project');projectOptions('#ask-project');updateAskProject();updateCustomProject();
}

async function init() {
  state=await api('/api/bootstrap');
  ['#project-select','#custom-project','#memory-project','#ask-project'].forEach(s=>projectOptions(s));
  const params=new URLSearchParams(window.location.search);
  const requestedProject=params.get('project');
  const defaultProject=state.projects.some(p=>p.project_id===requestedProject)?requestedProject:state.manifest.projects.find(p=>p.split==='development').id;
  ['#project-select','#custom-project','#memory-project','#ask-project'].forEach(s=>$(s).value=defaultProject);
  $('#ask-check-type').value=params.get('check')==='placement'?'placement':'general';
  updateSettings();updateAskProject();renderCases();updateCustomProject();renderLibrary();page('ask');
  $('#meeting-select').innerHTML=state.manifest.meetings.map(m=>`<option value="${esc(m.id)}">${esc(m.name)}</option>`).join('');
  await showMeeting(state.manifest.meetings[0].id);
  if (handlersBound) return;
  handlersBound = true;
  document.querySelectorAll('.nav').forEach(n=>n.addEventListener('click',()=>page(n.dataset.page)));
  bind('#model-status','click',()=>page('settings'));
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
  bind('#project-select','change',renderCases);
  bind('#case-filter','click',e=>{const button=e.target.closest('[data-kind]');if(!button)return;caseKind=button.dataset.kind;document.querySelectorAll('#case-filter button').forEach(b=>b.classList.toggle('selected',b===button));renderCases();});
  bind('#scenario-list','click',e=>{const b=e.target.closest('[data-case]');if(b)selectCase(b.dataset.case);});
  bind('#run-case','click',async()=>{const id=selectedCase.id;$('#run-case').textContent='Checking evidence…';try{const r=await api('/api/scenario',{scenario_id:id});renderResult(r);}finally{$('#run-case').textContent='Run verification';}});
  bind('#go-live','click',()=>$('#custom-checks').scrollIntoView({behavior:'smooth'}));
  bind('#custom-project','change',updateCustomProject);
  bind('#copy-fixture','click',()=>{if(!selectedCase||selectedCase.kind!=='delivery')throw new Error('Select a delivery test case first.');$('#custom-project').value=selectedCase.project_id;updateCustomProject();$('#custom-shipment').value=selectedCase.payload.shipment_id;$('#observation-json').value=JSON.stringify(selectedCase.payload.observations,null,2);notice('Fixture observations copied. These are reviewed annotations, not photo inference.');});
  bind('#photo-upload','change',async e=>{const file=e.target.files[0];if(file)await selectPhoto(file,file.name);});
  bind('#analyze-photo','click',async()=>{if(!selectedPhoto)throw new Error('Choose a photo or use a sample image first.');if(!state.settings.configured){page('settings');throw new Error('Configure an API key and model first.');}const r=await api('/api/photo',selectedPhoto);if(r.observation){let obs=[];try{obs=JSON.parse($('#observation-json').value||'[]');}catch{}if(!Array.isArray(obs))obs=[];obs.push(r.observation);$('#observation-json').value=JSON.stringify(obs,null,2);notice('Model observation added. Review it before checking the delivery.');}else notice(r.message,true);});
  bind('#check-custom','click',async()=>{const observations=JSON.parse($('#observation-json').value||'[]');const r=await api('/api/reconcile',{project_id:$('#custom-project').value,shipment_id:$('#custom-shipment').value,observations});renderResult(r);$('#result-card').scrollIntoView({behavior:'smooth',block:'start'});});
  bind('#check-location','click',async()=>{const r=await api('/api/placement',{project_id:$('#custom-project').value,observation:{asset_id:$('#asset-id').value.trim(),purpose:$('#location-purpose').value,observed_location_id:$('#location-id').value.trim()||null,confidence:$('#location-id').value.trim()?1:0,source:{document_id:'manual-location-observation',locator:'User-confirmed room/zone in local workbench'}}});renderResult(r);$('#result-card').scrollIntoView({behavior:'smooth',block:'start'});});
  bind('#project-upload','change',async e=>{const file=e.target.files[0];if(!file)return;const project=JSON.parse(await file.text());await api('/api/project',{project});await refreshProjects();$('#custom-project').value=project.project_id;updateCustomProject();notice('Project snapshot imported.');});
  bind('#meeting-upload','change',async e=>{const file=e.target.files[0];if(!file)return;await api('/api/meeting',{meeting:JSON.parse(await file.text())});notice('Reviewed meeting record imported into project memory.');});
  bind('#meeting-select','change',e=>showMeeting(e.target.value));
  bind('#transcript','click',async e=>{const b=e.target.closest('[data-time]');if(!b)return;const a=$('#meeting-audio');if(!a.getAttribute('src'))return;a.currentTime=Number(b.dataset.time);await a.play();});
  bind('#memory-project','change',()=>{updateMemoryCases();const p=state.projects.find(p=>p.project_id===$('#memory-project').value);$('#memory-asset').value=p?.allocations[0]?.asset_id||'';});
  bind('#memory-case','change',()=>{const c=state.scenarios.find(c=>c.id===$('#memory-case').value);if(c){$('#memory-asset').value=c.payload.asset_id;$('#memory-topic').value=c.payload.topic;}});
  bind('#memory-asset','input',()=>$('#memory-case').value='');
  bind('#memory-topic','change',()=>$('#memory-case').value='');
  bind('#search-decisions','click',async()=>{const example=$('#memory-case').value;const r=example?await api('/api/scenario',{scenario_id:example}):await api('/api/decisions',{project_id:$('#memory-project').value,asset_id:$('#memory-asset').value.trim(),topic:$('#memory-topic').value});renderResult(r,'#memory-result');});
  bind('#extract-meeting','click',async()=>{if(!state.settings.configured){page('settings');throw new Error('Configure an API key and model first.');}const r=await api('/api/extract-meeting',{meeting_id:currentMeeting.meeting_id+'-EXTRACTED',project_id:currentMeeting.project_id,occurred_at:currentMeeting.occurred_at,synthetic:true,segments:currentMeeting.segments});extractedDraft=r.meeting;$('#meeting-draft').textContent=JSON.stringify(extractedDraft,null,2);$('#meeting-draft').hidden=false;$('#save-meeting-draft').hidden=false;notice('Draft extracted. Review its quotes and decisions before importing.');});
  bind('#save-meeting-draft','click',async()=>{await api('/api/meeting',{meeting:extractedDraft});notice('Reviewed draft imported.');});
  bind('#settings-form','submit',async e=>{e.preventDefault();state.settings=await api('/api/settings',{provider:$('#model-provider').value,api_key:$('#api-key').value,model:$('#model-id').value});$('#api-key').value='';updateSettings();notice('Configuration saved for this server session. No model call was made.');});
  bind('#clear-key','click',async()=>{state.settings=await api('/api/settings',{provider:$('#model-provider').value,clear_key:true,model:$('#model-id').value});updateSettings();notice('Key cleared from the running server session. Restart reloads any key stored in .env.');});
  bind('#evaluate','click',async()=>{const r=await api('/api/evaluate',{});$('#evaluation-card').hidden=false;$('#evaluation-card').innerHTML=`<h2>${r.passed} / ${r.total} reserved workflow checks passed</h2><p class="help">${esc(r.note)}</p>${r.cases.map(c=>`<div class="evaluation-row"><span>${esc(c.title)} · ${esc(c.scenario_id.split('-v1')[0])}</span><strong class="${c.passed?'pass':'fail'}">${c.passed?'Passed':'Failed'}</strong></div>`).join('')}`;$('#evaluation-card').scrollIntoView({behavior:'smooth'});});
  bind('#close-source','click',()=>{$('#source-dialog').close();$('#source-body').replaceChildren();});
  document.addEventListener('click',async e=>{try{const b=e.target.closest('[data-source]');if(b)await openSource(JSON.parse(decodeURIComponent(b.dataset.source)));const img=e.target.closest('[data-image-source]');if(img)await openSource({document_id:img.dataset.imageSource,locator:'synthetic image'});const photo=e.target.closest('[data-photo]');if(photo){const blob=await(await fetch(fileUrl(photo.dataset.photo))).blob();await selectPhoto(blob,photo.dataset.photo.split('/').pop());$('#custom-checks').scrollIntoView({behavior:'smooth'});}}catch(error){notice(error.message,true);}});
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
