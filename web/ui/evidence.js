import { $, api, esc, fileUrl, nice, state } from './workbench.js';

const videoTypes = new Set(['video/mp4','video/quicktime']);
export const videoPath = /\.(mp4|mov)$/i;
const submittedMedia = new Map();

export function rememberSubmittedMedia(digest, evidence) {
  releaseEvidence(submittedMedia.get(digest));
  submittedMedia.set(digest, evidence);
}

export function clearSubmittedMedia() {
  new Set(submittedMedia.values()).forEach(releaseEvidence);
  submittedMedia.clear();
}

function mediaElement(evidence, start, previewStatus) {
  const media = document.createElement(videoTypes.has(evidence.type) ? 'video' : 'img');
  if (media.tagName === 'VIDEO') {
    media.controls = true;
    media.playsInline = true;
    media.preload = 'metadata';
    media.setAttribute('aria-label', evidence.file?.name || 'Uploaded video');
    if (start !== undefined) media.addEventListener('loadedmetadata',()=>{media.currentTime=start;});
  } else {
    media.alt = 'Selected evidence: ' + evidence.file.name;
  }
  media.addEventListener('error',()=>previewStatus('Preview unavailable in this browser'),{once:true});
  media.src = evidence.url;
  return media;
}
function showMedia(evidence, title=evidence.file.name, start) {
  document.querySelectorAll('.upload-preview video').forEach(video=>video.pause());
  const status=document.createElement('p');
  status.className='help';
  status.setAttribute('role','status');
  status.hidden=true;
  const media=mediaElement(evidence,start,text=>{
    status.textContent=text;
    status.hidden=false;
  });
  media.addEventListener('loadedmetadata',()=>{status.hidden=true;});
  $('#source-body').replaceChildren(status,media);
  $('#source-title').textContent = title;
  $('#source-dialog').showModal();
}
export function drawPreview(target, evidence, caption, onTooLong) {
  target.replaceChildren();
  target.hidden = !evidence;
  if (!evidence) return;
  const metadata = document.createElement('div');
  metadata.className = 'preview-caption';
  const title = document.createElement('strong');
  title.textContent = evidence.file.name;
  const detail = document.createElement('span');
  const size = evidence.file.size < 1_000_000 ? `${Math.ceil(evidence.file.size / 1000)} KB` : `${(evidence.file.size / 1_000_000).toFixed(1)} MB`;
  const summary = `${caption} · ${size}`;
  detail.textContent = summary;
  const media = mediaElement(evidence,undefined,status=>{
    detail.textContent = status;
    expand.hidden = true;
  });
  if (media.tagName === 'VIDEO') {
    media.addEventListener('loadedmetadata',()=>{
      detail.textContent = Number.isFinite(media.duration) ? `${summary} · ${Math.ceil(media.duration)} sec` : summary;
      if (media.duration > 30) onTooLong?.(evidence);
    });
  }
  const expand = document.createElement('button');
  expand.type = 'button';
  expand.className = 'text-button';
  expand.textContent = 'Open larger preview';
  expand.addEventListener('click',()=>showMedia(evidence));
  metadata.append(title, detail, expand);
  target.append(media, metadata);
}
export function uploadEvidence(file) {
  if (/\.mov$/i.test(file.name) || file.type === 'video/quicktime')
    throw new Error('Choose an MP4 video. QuickTime MOV uploads are not supported.');
  const type = /\.mp4$/i.test(file.name) ? 'video/mp4' : file.type;
  const video = type === 'video/mp4';
  if (!['image/png','image/jpeg','image/webp'].includes(type) && !video)
    throw new Error('Choose a JPEG, PNG, WebP or MP4 file.');
  if (!file.size) throw new Error('This file is empty. Choose another file.');
  if (file.size > (video ? 18_000_000 : 6_000_000))
    throw new Error(video ? 'Choose an MP4 up to 18 MB.' : 'Choose a photo up to 6 MB.');
  return {file, type, url:URL.createObjectURL(file)};
}
export function readEvidence(evidence) {
  return new Promise((resolve,reject)=>{
    const reader = new FileReader();
    reader.onload = ()=>resolve(reader.result.split(',')[1]);
    reader.onerror = ()=>reject(new Error('Could not read the selected file. Choose it again and retry.'));
    reader.readAsDataURL(evidence.file);
  });
}
export function releaseEvidence(evidence) {
  if (evidence) URL.revokeObjectURL(evidence.url);
}

export function sourceChip(source) {
  const label = submittedMedia.has(source.document_id)
    ? nice(source.locator)
    : source.document_id.startsWith('runtime/uploads/')
      ? (videoPath.test(source.document_id) ? 'Uploaded video' : 'Uploaded photo')
      : `${source.document_id.split('/').pop()} · ${source.locator}`;
  return `<button class="source-chip" data-source="${esc(encodeURIComponent(JSON.stringify(source)))}">${esc(label)}</button>`;
}
export async function openSource(source) {
  $('#source-title').textContent=source.document_id;
  const body=$('#source-body'); body.replaceChildren();
  let path=source.document_id;
  if (submittedMedia.has(path)) {
    showMedia(submittedMedia.get(path),nice(source.locator),Number(source.locator.match(/at ([\d.]+)s/)?.[1] || 0));
    return;
  }
  const meeting=state.manifest.meetings.find(m=>m.id===path);
  if(meeting) path=meeting.record;
  if(!/^(dataset|runtime\/uploads|samples)\//.test(path)) {
    const pre=document.createElement('pre'); pre.textContent=JSON.stringify(source,null,2); body.append(pre);
    const note=document.createElement('p'); note.textContent='The original file is not available in this local dataset.'; body.append(note);
  } else if(/\.(png|jpg|webp)$/i.test(path)) {
    const img=document.createElement('img'); img.src=fileUrl(path); img.alt='Source evidence: '+path; body.append(img);
    if (path.startsWith('runtime/uploads/')) $('#source-title').textContent='Uploaded photo';
  } else if(videoPath.test(path)) {
    const type=/\.mov$/i.test(path) ? 'video/quicktime' : 'video/mp4';
    showMedia({type,url:fileUrl(path)},'Uploaded video');
    return;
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
