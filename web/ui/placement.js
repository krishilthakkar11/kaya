import { $, api, message, setBusy, showFailedResult, showResult, state } from './workbench.js';
import { clearSubmittedMedia, drawPreview, readEvidence, releaseEvidence, rememberSubmittedMedia, uploadEvidence } from './evidence.js';
import { renderResult } from './reports.js';

let placementDraft;
let placementEvidence;
let placementFollowUp;
let placementFinished = false;
const emptyPlacement = $('#placement-result').innerHTML;

export function syncPlacement() {
  const busy=$('#placement-result').hasAttribute('aria-busy');
  $('#placement-upload').hidden=placementFinished;
  $('#placement-actions').hidden=placementFinished;
  $('#placement-submit').disabled=busy || !state.settings.configured || !!placementDraft?.error || $('#project-upload').disabled;
  $('#placement-submit').textContent=busy ? 'Checking placement…' : placementFollowUp ? 'Check follow-up evidence' : 'Run Final Check';
  $('#placement-new').hidden=!placementEvidence;
  $('#placement-clear').hidden=!placementDraft;
  $('#placement-file-label').textContent=placementDraft ? 'Replace selected file'
    : placementFollowUp ? 'Choose follow-up evidence' : 'Choose a photo or video';
}

function drawPlacementPreview() {
  drawPreview($('#placement-preview'),placementDraft || placementEvidence,
    placementDraft ? 'Ready to review' : 'Last checked file',evidence=>{
      if (evidence !== placementDraft) return;
      evidence.error='Trim the video to 30 seconds or choose a still photo.';
      message('#placement-file-error',evidence.error);
      syncPlacement();
    });
  syncPlacement();
}

export function selectPlacementFile(file) {
  releaseEvidence(placementDraft);
  placementDraft=undefined;
  message('#placement-file-error','');
  try {
    if (file) placementDraft=uploadEvidence(file);
  } catch (error) {
    $('#placement-file').value='';
    message('#placement-file-error',error.message);
  }
  drawPlacementPreview();
}

export function resetPlacement() {
  placementFollowUp=undefined;
  placementFinished=false;
  clearSubmittedMedia();
  placementEvidence=undefined;
  $('#placement-file').value='';
  selectPlacementFile();
  $('#placement-result').innerHTML=emptyPlacement;
}

export async function verifyPlacement(event) {
  event.preventDefault();
  const form=$('#placement-form');
  const button=$('#placement-submit');
  if (!state.settings.configured || button.disabled || placementFinished) return;
  if (!placementDraft) {
    message('#placement-file-error','Choose a photo or video to run this check.');
    $('#placement-file').focus();
    return;
  }
  const evidence=placementDraft;
  const target=$('#placement-result');
  const project_id=$('#placement-project').value;
  const purpose=$('#placement-purpose').value;
  setBusy(form,true);
  button.textContent='Checking placement…';
  target.setAttribute('aria-busy','true');
  const previousReport=document.createDocumentFragment();
  previousReport.append(...target.childNodes);
  target.innerHTML='<h2><span class="step-number">3</span>Review the result</h2><div class="pending-state" role="status"><strong>Checking placement…</strong><p>Reading the asset tag and room sign, then looking up the assignment.</p></div>';
  try {
    const report=await api('/api/verify-material-placement',{
      project_id, purpose, mime_type:evidence.type, media_base64:await readEvidence(evidence), follow_up_id:placementFollowUp
    });
    const digest=report.examined_views?.[0]?.document_id;
    if (digest) rememberSubmittedMedia(digest, evidence);
    placementEvidence=evidence;
    placementDraft=undefined;
    placementFollowUp=report.follow_up_id;
    placementFinished=report.next_action!=='provide_evidence';
    $('#placement-file').value='';
    renderResult(report,'#placement-result');
    drawPlacementPreview();
    showResult(target);
  } catch (error) {
    target.replaceChildren(previousReport);
    target.querySelector('.request-failure')?.remove();
    showFailedResult(target,'Couldn’t finish the Final Check',error,'#placement-submit');
  } finally {
    target.removeAttribute('aria-busy');
    setBusy(form,false);
    syncPlacement();
  }
}
