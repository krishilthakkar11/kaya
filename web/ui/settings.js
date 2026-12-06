import { $, api, message, nice, setBusy, state } from './workbench.js';
import { syncAskSubmit } from './ask.js';
import { syncPlacement } from './placement.js';

const defaultModels = {gemini:'gemini-3.8-flash',anthropic:'claude-sonnet-5-5'};

export function updateSettings() {
  const providerName = {gemini:'Gemini',openai:'OpenAI',anthropic:'Claude'}[state.settings.provider] || nice(state.settings.provider);
  $('#placement-model').textContent = state.settings.configured
    ? `Checking sends the photo or video frames to ${providerName}. API charges may apply.`
    : 'Connect a vision model to run this check. You can preview your file now.';
  $('#model-status').textContent=state.settings.configured?'Model configured':'Offline mode';
  $('#model-status').classList.toggle('ready',state.settings.configured);
  $('#settings-badge').textContent=state.settings.configured?'Key configured':'No key configured';
  $('#settings-badge').classList.toggle('ready',state.settings.configured);
  $('#model-id').value=state.settings.model;
  $('#model-provider').value=state.settings.provider || 'gemini';
  updateModelPlaceholder();
  $('#ask-model-note').textContent=state.settings.configured
    ? `Asking sends relevant project records and any attached photo or sampled video frames to ${providerName}. API charges may apply.`
    : 'Connect a model to send your question. You can prepare your draft now.';
  $('#placement-settings').hidden=state.settings.configured;
  $('#ask-settings').hidden=state.settings.configured;
  syncAskSubmit();
  syncPlacement();
}
export function updateModelPlaceholder() {
  $('#model-id').placeholder=defaultModels[$('#model-provider').value] || 'Enter your OpenAI model ID';
}

export async function saveSettings(clear=false) {
  const form=$('#settings-form');
  const provider=$('#model-provider').value;
  const model=$('#model-id').value.trim() || defaultModels[provider] || '';
  if (!clear && !model) {
    message('#settings-feedback','Enter the OpenAI model ID you want to use.',true);
    $('#model-id').focus();
    return;
  }
  const request={provider,model};
  if (clear) request.clear_key=true;
  else request.api_key=$('#api-key').value;
  setBusy(form,true);
  message('#settings-feedback',clear ? 'Clearing session key…' : 'Saving settings…');
  try {
    state.settings=await api('/api/settings',request);
    $('#api-key').value='';
    updateSettings();
    message('#settings-feedback',clear ? 'Session key cleared. A restart reloads any key saved in .env.'
      : state.settings.configured ? 'Model settings saved. You can now run a check.' : 'Settings saved. Add an API key to run model checks.');
  } catch(error) {
    message('#settings-feedback',error.message,true);
  } finally {
    setBusy(form,false);
  }
}
