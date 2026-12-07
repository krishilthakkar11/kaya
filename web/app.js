import { $, bind, loadWorkbench, message, notice, state } from './ui/workbench.js';
import { openSource } from './ui/evidence.js';
import { resetPlacement, selectPlacementFile, verifyPlacement } from './ui/placement.js';
import { askProject, selectAskFile, updateAskProject, updateAskType } from './ui/ask.js';
import { evaluate, renderLibrary } from './ui/library.js';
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
  const project=state.manifest.projects.find(p=>p.id===state.demo_project_id);
  document.querySelectorAll('[data-demo-project]').forEach(label=>label.textContent=project?.name || state.demo_project_id);
  $('#ask-check-type').value=params.get('check')==='placement'?'placement':'general';
  document.querySelectorAll('.page h1').forEach(heading=>heading.tabIndex=-1);
  updateSettings();
  updateAskProject();
  renderLibrary(project);
  const requestedPage=params.get('page');
  const initialPage=Object.hasOwn(pageNames,requestedPage) ? requestedPage
    : params.has('project') || params.has('check') ? 'ask' : 'placement';
  page(initialPage);
  if (handlersBound) return;
  handlersBound=true;
  document.addEventListener('click',e=>{
    const button=e.target.closest('[data-page]');
    if (button) page(button.dataset.page,true);
  });
  $('#settings-return').addEventListener('click',()=>page(settingsReturn,true));
  bind('#placement-form','submit',verifyPlacement);
  $('#placement-file').addEventListener('change',e=>selectPlacementFile(e.target.files[0]));
  $('#placement-clear').addEventListener('click',()=>{
    $('#placement-file').value='';
    selectPlacementFile();
    $('#placement-file').focus();
  });
  $('#placement-new').addEventListener('click',()=>{
    resetPlacement();
    $('#placement-file').focus();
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
