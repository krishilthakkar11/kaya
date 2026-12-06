import { $, api, esc, fileUrl, loadWorkbench, message, nice, projectOptions, setBusy, showResult, state } from './workbench.js';
import { resetAnswer, syncAskSubmit, updateAskProject } from './ask.js';
import { resetPlacement, syncPlacement } from './placement.js';

export function renderLibrary() {
  $('#home-lab-card').hidden=!state.home_lab;
  const c=state.manifest.counts;
  $('#dataset-stats').innerHTML=[[c.projects,'Projects'],[c.scenarios,'Test scenarios'],[c.images,'Sample images'],[c.audio,'Meeting recordings']].map(([n,t])=>`<div class="stat"><strong>${n}</strong><span>${t}</span></div>`).join('');
  $('#project-library').innerHTML=state.manifest.projects.map(p=>`<article class="card library-project"><div class="card-heading"><h3>${esc(p.name)}</h3><span class="tag">${esc(nice(p.split))}</span></div><img loading="lazy" src="${fileUrl(p.site_plan)}" alt="Sample location plan for ${esc(p.name)}"><div class="document-links">${p.documents.map((d,i)=>`<a href="${fileUrl(d)}" target="_blank" rel="noopener">${['Purchase order','Delivery','Room assignments'][i]||'Document'}</a>`).join('')}<a href="${fileUrl(p.record)}" target="_blank" rel="noopener">Project JSON</a></div><button class="text-button" type="button" data-ask-project="${esc(p.id)}">Ask about this project</button></article>`).join('');
}
async function refreshProjects(imported) {
  await loadWorkbench();
  projectOptions('#placement-project',imported);
  resetPlacement();
  projectOptions('#ask-project',imported);
  updateAskProject();
  resetAnswer();
  renderLibrary();
}

export async function importProject(event) {
  const input=event.target;
  const file=input.files[0];
  if (!file) return;
  if ($('#placement-result').hasAttribute('aria-busy') || $('#ask-result').hasAttribute('aria-busy')) {
    message('#import-message','Wait for the active check to finish before importing a project.',true);
    input.value='';
    return;
  }
  input.disabled=true;
  const tools=['#placement-form','#ask-form'];
  tools.forEach(selector=>setBusy($(selector),true));
  $('#import-placement').hidden=true;
  $('#import-ask').hidden=true;
  message('#import-message','Importing project…');
  try {
    let project;
    try { project=JSON.parse(await file.text()); }
    catch { throw new Error('Choose a project file with valid JSON.'); }
    await api('/api/project',{project});
    await refreshProjects(project.project_id);
    message('#import-message',`Imported ${project.project_id} and selected it in both tools.`);
    $('#import-placement').hidden=false;
    $('#import-ask').hidden=false;
  } catch(error) {
    message('#import-message',error.message,true);
  } finally {
    input.disabled=false;
    tools.forEach(selector=>setBusy($(selector),false));
    syncPlacement();
    syncAskSubmit();
    input.value='';
  }
}

export async function evaluate() {
  const button=$('#evaluate');
  const target=$('#evaluation-card');
  button.textContent='Running test cases…';
  message('#evaluation-error','');
  try {
    const result=await api('/api/evaluate',{});
    target.hidden=false;
    target.innerHTML=`<h2>${result.passed} of ${result.total} reserved checks passed</h2><p class="help">${esc(result.note)}</p>${result.cases.map(c=>`<div class="evaluation-row"><span>${esc(c.title)}</span><strong class="${c.passed?'pass':'fail'}">${c.passed?'Passed':'Failed'}</strong></div>`).join('')}`;
    showResult(target);
  } catch(error) {
    message('#evaluation-error',error.message);
  } finally {
    button.textContent='Run reserved test cases';
  }
}
