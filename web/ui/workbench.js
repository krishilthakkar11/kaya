export const $ = s => document.querySelector(s);
export const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
export const fileUrl = path => '/files/' + path.split('/').map(encodeURIComponent).join('/');
export const nice = value => String(value || '').replaceAll('_',' ').replace(/\b\w/g, c => c.toUpperCase());

export let state;

export async function loadWorkbench() {
  state = await api('/api/bootstrap');
}

export async function api(path, body) {
  const controller = new AbortController();
  const timer = setTimeout(()=>controller.abort(), body===undefined?15000:120000);
  let response;
  try {
    response = await fetch(path, {cache:'no-store',signal:controller.signal,...(body === undefined ? {} : {method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':state.csrf},body:JSON.stringify(body)})});
  } catch (error) {
    throw new Error(error.name==='AbortError'
      ? 'The local server did not respond in time. Check that it’s running and try again.'
      : 'The local server could not be reached. Start it and try again.');
  } finally { clearTimeout(timer); }
  let value;
  try { value = await response.json(); }
  catch { throw new Error(`The server returned an unexpected response (HTTP ${response.status}). Check the address printed by the local server.`); }
  if (!response.ok) throw new Error((value.error||`Request failed (HTTP ${response.status}).`) + (value.details ? '\n' + value.details.map(d=>`${d.field}: ${d.message}`).join('\n') : ''));
  return value;
}
export function notice(message, error=false) {
  const box=$('#notice'); box.textContent=message; box.hidden=false; box.classList.toggle('error',error);
  clearTimeout(notice.timer); notice.timer=setTimeout(()=>box.hidden=true,error?12000:5500);
}
export function bind(selector, event, callback) {
  $(selector).addEventListener(event, async e => {
    const button=e.currentTarget;
    try { if(button.tagName==='BUTTON') button.disabled=true; await callback(e); }
    catch(error) { notice(error.message,true); }
    finally { if(button.tagName==='BUTTON') button.disabled=false; }
  });
}

export function message(selector, text, error=false) {
  const element = $(selector);
  element.textContent = text;
  element.hidden = !text;
  element.classList.toggle('field-error', error || element.getAttribute('role') === 'alert');
}
export function showResult(target) {
  if (target.closest('[hidden]')) return;
  target.focus({preventScroll:true});
  target.scrollIntoView({block:'nearest'});
}
export function showFailedResult(target, heading, error, retry) {
  const failure=document.createElement('div');
  failure.className='result-banner conflict request-failure';
  const title=document.createElement('strong');
  title.textContent=heading;
  const detail=document.createElement('p');
  detail.textContent=error.message;
  const action=document.createElement('button');
  action.className='text-button';
  action.textContent='Return to your upload and retry';
  if (retry==='#ask-submit') action.textContent='Return to your question and retry';
  action.addEventListener('click',()=>$(retry).focus());
  failure.append(title,detail,action);
  target.prepend(failure);
  showResult(target);
}

export function setBusy(form, busy) {
  for (const control of form.elements) control.disabled = busy;
}

export function projectOptions(selector, current) {
  $(selector).innerHTML=state.projects.map(p=>`<option value="${esc(p.project_id)}">${esc(state.manifest.projects.find(m=>m.id===p.project_id)?.name||p.project_id)}</option>`).join('');
  if(current) $(selector).value=current;
}
