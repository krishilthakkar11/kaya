import { $, bind, loadWorkbench, message, notice, projectOptions, state } from './ui/workbench.js';
import { openSource } from './ui/evidence.js';
import { resetPlacement, selectPlacementFile, verifyPlacement } from './ui/placement.js';
import { askProject, resetAnswer, selectAskFile, updateAskProject, updateAskType } from './ui/ask.js';
import { evaluate, importProject, renderLibrary } from './ui/library.js';
import { saveSettings, updateModelPlaceholder, updateSettings } from './ui/settings.js';

const pageNames = {placement:'Final Check',ask:'Ask Project',library:'Test Data Library',settings:'Model Settings'};
let handlersBound = false;
let currentPage;
let settingsReturn;

function page(name, focus=false) {
  if (name === 'settings' && ['placement','ask'].includes(currentPage)) settingsReturn = currentPage;
  currentPage = name;
  document.querySelectorAll('video').forEach(video=>video.pause());
  document.querySelectorAll('.page').forEach(p=>p.hidden=p.id!==`page-${name}`);
  document.querySelectorAll('.nav').forEach(n=>{
    const selected=n.dataset.page===name;
    n.classList.toggle('active',selected);
    if(selected) n.setAttribute('aria-current','page');
    else n.removeAttribute('aria-current');
  });
  $('#page-label').textContent=pageNames[name];
  $('#settings-return').hidden=!settingsReturn;
  $('#settings-return').textContent=settingsReturn ? `Back to ${pageNames[settingsReturn]}` : '';
  if(focus) $(`#${name}-title`).focus({preventScroll:true});
  window.scrollTo(0,0);
}

async function init() {
  await loadWorkbench();
  const params=new URLSearchParams(window.location.search);
  const requestedProject=params.get('project');
  const defaultProject=state.projects.some(p=>p.project_id===requestedProject) ? requestedProject
    : state.manifest.projects.find(p=>p.split==='development')?.id;
  projectOptions('#placement-project',defaultProject);
  projectOptions('#ask-project',defaultProject);
  $('#ask-check-type').value=params.get('check')==='placement'?'placement':'general';
  document.querySelectorAll('.page h1').forEach(heading=>heading.tabIndex=-1);
  updateSettings();
  updateAskProject();
  renderLibrary();
  page(params.get('page')!=='placement' && (params.has('project') || params.has('check')) ? 'ask' : 'placement');
  if (handlersBound) return;
  handlersBound=true;
  document.querySelectorAll('[data-page]').forEach(button=>button.addEventListener('click',()=>page(button.dataset.page,true)));
  $('#settings-return').addEventListener('click',()=>page(settingsReturn,true));
  bind('#placement-form','submit',verifyPlacement);
  bind('#placement-project','change',resetPlacement);
  bind('#placement-purpose','change',resetPlacement);
  $('#placement-file').addEventListener('change',e=>selectPlacementFile(e.target.files[0]));
  $('#placement-clear').addEventListener('click',()=>{
    $('#placement-file').value='';
    selectPlacementFile();
    $('#placement-file').focus();
  });
  $('#placement-new').addEventListener('click',()=>{
    resetPlacement();
    $('#placement-project').focus();
  });
  $('#ask-project').addEventListener('change',()=>{
    updateAskProject();
    resetAnswer();
    message('#ask-form-error','');
  });
  $('#ask-check-type').addEventListener('change',updateAskType);
  bind('#ask-examples','click',e=>{
    const button=e.target.closest('[data-question]');
    if(button){
      $('#ask-question').value=button.dataset.question;
      $('#ask-question').focus();
    }
  });
  $('#ask-file').addEventListener('change',e=>selectAskFile(e.target.files[0]));
  $('#ask-clear-file').addEventListener('click',()=>{
    $('#ask-file').value='';
    selectAskFile();
    $('#ask-file').focus();
  });
  bind('#ask-form','submit',askProject);
  $('#model-provider').addEventListener('change',()=>{
    $('#api-key').value='';
    $('#model-id').value='';
    updateModelPlaceholder();
    message('#settings-feedback','');
  });
  bind('#project-upload','change',importProject);
  $('#project-library').addEventListener('click',e=>{
    const button=e.target.closest('[data-ask-project]');
    if (!button) return;
    if (!$('#ask-result').hasAttribute('aria-busy')) {
      $('#ask-project').value=button.dataset.askProject;
      $('#ask-project').dispatchEvent(new Event('change'));
    }
    page('ask',true);
  });
  bind('#settings-form','submit',e=>{e.preventDefault();return saveSettings();});
  bind('#clear-key','click',()=>saveSettings(true));
  bind('#evaluate','click',evaluate);
  $('#source-dialog').addEventListener('close',()=>$('#source-body').replaceChildren());
  $('#close-source').addEventListener('click',()=>$('#source-dialog').close());
  document.addEventListener('click',async e=>{
    if(e.target.id==='placement-follow-up') {
      e.preventDefault();
      $('#placement-file').focus();
      return;
    }
    const button=e.target.closest('[data-source]');
    if(!button) return;
    try {await openSource(JSON.parse(decodeURIComponent(button.dataset.source)));}
    catch(error){notice(error.message,true);}
  });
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
