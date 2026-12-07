import { $, api, esc, fileUrl, message, showResult, state } from './workbench.js';

export function renderLibrary(project) {
  if (!project) return;
  $('#project-library').innerHTML = `<article class="card library-project">
    <img loading="lazy" src="${esc(fileUrl(project.site_plan))}" alt="Home lab installation plan">
    <div><h3>${esc(project.name)}</h3><div class="document-links">${project.documents.map((path, index) =>
      `<a href="${esc(fileUrl(path))}" target="_blank" rel="noopener">${['Purchase order','Delivery','Room assignments'][index] || 'Document'}</a>`
    ).join('')}<a href="${esc(fileUrl(project.record))}" target="_blank" rel="noopener">Project JSON</a></div>
      <button class="text-button" type="button" data-page="ask">Ask about this project</button></div></article>`;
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
    button.textContent='Run reserved tests';
  }
}
