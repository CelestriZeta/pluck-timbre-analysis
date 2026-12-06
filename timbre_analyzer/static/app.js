'use strict';
const $ = id => document.getElementById(id);
const state = {file:null, payload:null, decoded:null, peaks:null, duration:0, start:0, end:0, result:null, busy:false, url:null, spectrumMode:'phases', drag:null, lastExampleId:null};
const labels = {brightness:'明亮度', softness:'柔和度', thinness:'单薄度'};
const palette = {brightness:'#ae711b', softness:'#218174', thinness:'#6476a5'};
const audio = $('audioPlayer');

function showNotice(message, kind='info') {
  $('notice').textContent=message; $('notice').className=`notice ${kind}`; $('notice').hidden=!message;
}
function controls() {
  for (const id of ['chooseButton','exampleButton']) $(id).disabled=state.busy;
  for (const id of ['startInput','endInput','onsetMode','resetButton','playButton']) $(id).disabled=!state.file || state.busy;
  $('analyzeButton').disabled=!state.file || state.busy;
  $('exportButton').disabled=!state.result || state.busy;
  document.body.classList.toggle('busy',state.busy);
  $('analyzeButton').querySelector('span').textContent=state.busy?'正在分析…':'分析所选片段';
}
function clearResult() {
  state.result=null; $('diagnostics').hidden=true;
  document.querySelectorAll('.attribute-card').forEach(card=>{
    card.querySelector('.score-value').textContent='—'; card.querySelector('.score-word').textContent='等待分析';
    card.querySelector('.score-track span').style.width='0'; card.querySelector('.score-track i').style.display='none';
    if (card.dataset.placeholders) card.querySelector('.parameter-list').innerHTML=card.dataset.placeholders;
    card.querySelector('.parameter-details>div').replaceChildren();
  });
  document.querySelectorAll('.plot-empty').forEach(el=>el.hidden=false);
  clearCanvas('spectrogramCanvas'); clearCanvas('spectrumCanvas'); controls();
}
document.querySelectorAll('.attribute-card').forEach(card=>card.dataset.placeholders=card.querySelector('.parameter-list').innerHTML);

function mixedChannel(buffer) {
  const count=buffer.numberOfChannels, length=buffer.length;
  const mixed=new Float32Array(length), energy=new Float64Array(count);
  for(let c=0;c<count;c++) { const channel=buffer.getChannelData(c); for(let i=0;i<length;i++) {mixed[i]+=channel[i]/count; energy[c]+=channel[i]*channel[i];} }
  let mixedEnergy=0; for(let i=0;i<length;i++) mixedEnergy+=mixed[i]*mixed[i];
  let best=0; for(let c=1;c<count;c++) if(energy[c]>energy[best]) best=c;
  return mixedEnergy<.25*energy[best] ? buffer.getChannelData(best).slice() : mixed;
}
function makePeaks(channel, count=1800) {
  const peaks=[]; let maximum=1e-7;
  for(let i=0;i<count;i++) {
    const a=Math.floor(i*channel.length/count), b=Math.max(a+1,Math.floor((i+1)*channel.length/count)); let lo=1,hi=-1;
    for(let j=a;j<Math.min(b,channel.length);j++) {lo=Math.min(lo,channel[j]);hi=Math.max(hi,channel[j]);}
    maximum=Math.max(maximum,Math.abs(lo),Math.abs(hi));peaks.push([lo,hi]);
  }
  return {peaks,maximum};
}
function encodeWav(channel, rate) {
  const buffer=new ArrayBuffer(44+channel.length*4), view=new DataView(buffer);
  const text=(at,s)=>{for(let i=0;i<s.length;i++)view.setUint8(at+i,s.charCodeAt(i));};
  text(0,'RIFF');view.setUint32(4,36+channel.length*4,true);text(8,'WAVE');text(12,'fmt ');
  view.setUint32(16,16,true);view.setUint16(20,3,true);view.setUint16(22,1,true);view.setUint32(24,rate,true);
  view.setUint32(28,rate*4,true);view.setUint16(32,4,true);view.setUint16(34,32,true);text(36,'data');view.setUint32(40,channel.length*4,true);
  for(let i=0;i<channel.length;i++)view.setFloat32(44+i*4,channel[i],true);
  return buffer;
}
async function loadFile(file, example=false) {
  if(state.busy)return;
  state.busy=true;audio.pause();clearResult();controls();showNotice('正在读取音频…');
  try {
    if(!file || file.size>48*1024*1024)throw new Error('请选择不超过48 MB的音频。');
    const bytes=await file.arrayBuffer();
    const decoder=new OfflineAudioContext(1,1,44100);
    let decoded;
    try {decoded=await decoder.decodeAudioData(bytes.slice(0));} catch {throw new Error('浏览器无法解码此音频，请尝试PCM WAV、MP3或FLAC文件。');}
    if(decoded.duration>120 || decoded.duration<.35)throw new Error('请选择0.35–120秒的音频；可在载入后截取单次发声。');
    const channel=mixedChannel(decoded);
    const head=new Uint8Array(bytes,0,Math.min(12,bytes.byteLength));
    const isWav=String.fromCharCode(...head.slice(0,4))==='RIFF' && String.fromCharCode(...head.slice(8,12))==='WAVE';
    if(state.url)URL.revokeObjectURL(state.url);
    state.file=file;state.decoded=channel;state.peaks=makePeaks(channel);state.duration=decoded.duration;
    state.start=0;state.end=Math.min(state.duration,6.1);state.payload=isWav?bytes:encodeWav(channel,decoded.sampleRate);
    state.url=URL.createObjectURL(file);audio.src=state.url;
    $('fileName').textContent=file.name;
    $('fileMeta').textContent=`${decoded.duration.toFixed(2)} 秒 · ${example?'研究示例单音':(isWav?'WAV原文件分析':'浏览器解码为WAV后分析')}`;
    $('dropzone').classList.add('has-file');$('waveEmpty').hidden=true;
    $('onsetMode').value='auto';$('manualOnsetLabel').hidden=true;syncSelection();drawWave();
    showNotice(state.duration>6.1?'音频已载入。请在波形上选择一次发声，再开始分析。':'音频已载入，可调整片段后分析。');
    state.busy=false;controls();
    if(example || state.duration<=6.1)await analyze();
  } catch(error) {showNotice(error.message,'error');}
  finally {state.busy=false;controls();$('fileInput').value='';}
}
function syncSelection() {
  $('startInput').value=state.start.toFixed(3);$('endInput').value=state.end.toFixed(3);
  $('startInput').max=Math.max(0,state.end-.35).toFixed(3);$('endInput').max=state.duration.toFixed(3);
  $('manualOnset').max=Math.max(0,state.end-state.start-.15).toFixed(3);
  $('selectionLabel').textContent=`已选 ${(state.end-state.start).toFixed(2)} 秒`;
}
function updateSelection(start,end) {
  if(state.busy||!state.file)return;
  if(!Number.isFinite(start)||!Number.isFinite(end)||start<0||end>state.duration+.002||end-start<.35||end-start>12) {
    showNotice('请在音频内选择0.35–12秒的片段。','warning');syncSelection();return;
  }
  state.start=start;state.end=Math.min(end,state.duration);audio.pause();clearResult();syncSelection();drawWave();
  showNotice('片段已更改，请点击“分析所选片段”。');
}
async function analyze() {
  if(!state.payload||state.busy)return;
  state.busy=true;controls();showNotice('正在计算波形、频谱和研究参数…');
  try {
    const query=new URLSearchParams({start:String(state.start),end:String(state.end)});
    if($('onsetMode').value==='manual')query.set('onset',$('manualOnset').value);
    const response=await fetch(`/api/analyze?${query}`,{method:'POST',headers:{'Content-Type':'audio/wav'},body:state.payload});
    const result=await response.json();if(!response.ok)throw new Error(result.error||'分析未完成，请重试。');
    state.result=result;renderResult(result);
    const warnings=[...result.quality.blockers,...result.quality.messages];
    showNotice(warnings.length?warnings.join(' '):'分析完成。已计算三个属性的研究参数与个人模型参考分。',warnings.length?'warning':'info');
  } catch(error) {clearResult();showNotice(error.message,'error');}
  finally {state.busy=false;controls();}
}
function formatValue(value,scale=1) {
  if(value===null||!Number.isFinite(value))return '—';
  const v=value*scale;return v.toFixed(Math.abs(v)>=100?1:(Math.abs(v)<1?3:2));
}
function textElement(tag,text,className) {const el=document.createElement(tag);el.textContent=text;if(className)el.className=className;return el;}
function renderResult(result) {
  const a=result.audio;
  $('fileMeta').textContent=`${a.duration_s.toFixed(2)} 秒 · ${(a.sample_rate/1000).toFixed(1)} kHz · ${a.channels===1?'单声道':a.channels+'声道'} · ${a.research_sample?'研究样本 '+a.research_sample:a.downmix}`;
  for(const attribute of Object.keys(labels)) {
    const card=document.querySelector(`[data-attribute="${attribute}"]`), score=result.scores[attribute];
    card.querySelector('.score-value').textContent=score.value===null?'—':score.value.toFixed(1);
    card.querySelector('.score-word').textContent=score.value===null?'参数可查看':'个人模型估计';
    const position=score.value===null?0:(score.value-1)/6*100;
    card.querySelector('.score-track span').style.width=`${position}%`;
    card.querySelector('.score-track i').style.cssText=`display:${score.value===null?'none':'block'};left:calc(${position}% - 5px)`;
    const list=card.querySelector('.parameter-list'), detail=card.querySelector('.parameter-details>div');list.replaceChildren();detail.replaceChildren();
    for(const p of result.parameters.filter(item=>item.attribute===attribute)) {
      const row=textElement('div','','parameter-row'),top=textElement('div','','parameter-top');
      top.append(textElement('span',p.label,'parameter-name'));
      const value=textElement('span',formatValue(p.value,p.scale),'parameter-value');value.append(textElement('small',p.unit));top.append(value);row.append(top);
      const track=textElement('div','','reference-track');
      if(p.percentile!==null){const marker=document.createElement('i');marker.style.left=`calc(${Math.min(100,Math.max(0,p.percentile))}% - 1px)`;track.append(marker);row.title=`P001研究样本分位 ${p.percentile.toFixed(0)}%；这不是评分。`;}
      row.append(track);list.append(row);
      const paragraph=document.createElement('p');paragraph.append(textElement('b',p.label+'：'),document.createTextNode(p.explanation+' '+p.formula));
      paragraph.append(document.createElement('br'),document.createTextNode(`调整后 r=${p.r.toFixed(3)}，BY q=${p.q<.001?'<0.001':p.q.toFixed(3)}；有效声音 ${p.n} 条。`));
      if(p.percentile!==null)paragraph.append(document.createElement('br'),document.createTextNode(`当前样本分位：${p.percentile.toFixed(0)}%。参考中位数：${formatValue(p.p50,p.scale)} ${p.unit}。`));
      detail.append(paragraph);
    }
  }
  const diagnostics=$('diagnosticValues');diagnostics.replaceChildren();
  for(const [name,value] of [['估计基频',a.f0_hz===null?'无法估计':a.f0_hz.toFixed(1)+' Hz'],['片段长度',a.selected_duration_s.toFixed(3)+' s'],['起音位置',a.onset_s.toFixed(3)+' s'],['定位方式',a.alignment]]) {
    const item=textElement('span',name);item.append(textElement('b',value));diagnostics.append(item);
  }
  $('diagnostics').hidden=false;document.querySelectorAll('.plot-empty').forEach(el=>el.hidden=true);
  drawWave();drawSpectrogram();drawSpectrum();
}

function canvasSize(id) {
  const canvas=$(id),rect=canvas.getBoundingClientRect(),ratio=window.devicePixelRatio||1;
  canvas.width=Math.round(rect.width*ratio);canvas.height=Math.round(rect.height*ratio);
  const ctx=canvas.getContext('2d');ctx.scale(ratio,ratio);return {canvas,ctx,w:rect.width,h:rect.height};
}
function clearCanvas(id){const {ctx,w,h}=canvasSize(id);ctx.clearRect(0,0,w,h);}
function drawWave() {
  const {ctx,w,h}=canvasSize('waveCanvas');ctx.clearRect(0,0,w,h);
  if(!state.peaks)return;
  const margin={left:14,right:14,top:12,bottom:26}, pw=w-margin.left-margin.right, mid=(h-margin.bottom+margin.top)/2, amplitude=(h-margin.bottom-margin.top)*.43;
  const x=t=>margin.left+t/state.duration*pw;
  const selected=state.drag&&Math.abs(state.drag.end-state.drag.start)>.03?[Math.min(state.drag.start,state.drag.end),Math.max(state.drag.start,state.drag.end)]:[state.start,state.end];
  ctx.fillStyle='#eaf3f0';ctx.fillRect(x(selected[0]),margin.top,x(selected[1])-x(selected[0]),h-margin.bottom-margin.top);
  if(state.result&&!state.drag) {
    const onset=state.start+state.result.audio.onset_s;
    ctx.fillStyle='#f4dfb875';ctx.fillRect(x(onset),margin.top,Math.max(2,x(onset+.05)-x(onset)),h-margin.bottom-margin.top);
    ctx.fillStyle='#79b8ac30';ctx.fillRect(x(onset+.08),margin.top,x(onset+.2)-x(onset+.08),h-margin.bottom-margin.top);
    ctx.strokeStyle='#a16d29';ctx.setLineDash([3,3]);ctx.beginPath();ctx.moveTo(x(onset),margin.top);ctx.lineTo(x(onset),h-margin.bottom);ctx.stroke();ctx.setLineDash([]);
  }
  ctx.strokeStyle='#e6eded';ctx.lineWidth=1;
  for(const t of [mid-amplitude,mid,mid+amplitude]){ctx.beginPath();ctx.moveTo(margin.left,t);ctx.lineTo(w-margin.right,t);ctx.stroke();}
  const {peaks,maximum}=state.peaks;
  ctx.strokeStyle='#317d75';ctx.lineWidth=Math.max(.75,pw/peaks.length);
  ctx.beginPath();for(let i=0;i<peaks.length;i++){const xx=margin.left+i/(peaks.length-1)*pw;ctx.moveTo(xx,mid-peaks[i][0]/maximum*amplitude);ctx.lineTo(xx,mid-peaks[i][1]/maximum*amplitude);}ctx.stroke();
  ctx.fillStyle='#486c69';ctx.strokeStyle='#83aaa4';ctx.lineWidth=1;
  for(const t of selected){const xx=x(t);ctx.beginPath();ctx.moveTo(xx,margin.top);ctx.lineTo(xx,h-margin.bottom);ctx.stroke();ctx.fillRect(xx-2,mid-11,4,22);}
  if(!audio.paused){ctx.strokeStyle='#be713b';ctx.beginPath();ctx.moveTo(x(audio.currentTime),margin.top);ctx.lineTo(x(audio.currentTime),h-margin.bottom);ctx.stroke();}
  ctx.font='12px "Segoe UI",sans-serif';ctx.fillStyle='#7e9398';
  for(let i=0;i<=5;i++){const t=i*state.duration/5;ctx.textAlign=i===0?'left':(i===5?'right':'center');ctx.fillText(t.toFixed(state.duration<10?1:0)+' s',x(t),h-8);}
}
function plotFrame(id,{xTicks=[],yTicks=[],xLabel='',yLabel=''}={}) {
  const c=canvasSize(id),{ctx,w,h}=c,m={left:48,right:16,top:14,bottom:37},pw=w-m.left-m.right,ph=h-m.top-m.bottom;
  ctx.clearRect(0,0,w,h);ctx.font='12px "Segoe UI",sans-serif';ctx.lineWidth=1;
  for(const [position,label] of yTicks){const y=m.top+(1-position)*ph;ctx.strokeStyle='#edf1f2';ctx.beginPath();ctx.moveTo(m.left,y);ctx.lineTo(w-m.right,y);ctx.stroke();ctx.fillStyle='#7c9197';ctx.textAlign='right';ctx.fillText(label,m.left-8,y+4);}
  for(const [position,label] of xTicks){ctx.fillStyle='#7c9197';ctx.textAlign='center';ctx.fillText(label,m.left+position*pw,h-17);}
  ctx.textAlign='right';ctx.fillStyle='#90a0a5';ctx.font='12px "Microsoft YaHei",sans-serif';if(xLabel)ctx.fillText(xLabel,w-m.right,h-1);
  if(yLabel){ctx.textAlign='left';ctx.fillText(yLabel,2,10);}
  return {...c,m,pw,ph};
}
function drawSpectrogram() {
  if(!state.result)return;
  const s=state.result.charts.spectrogram,duration=state.result.audio.selected_duration_s;
  const min=s.frequencies[0],max=s.frequencies.at(-1),log=v=>Math.log(v/min)/Math.log(max/min);
  const {ctx,m,pw,ph}=plotFrame('spectrogramCanvas',{xTicks:[0,.25,.5,.75,1].map(t=>[t,(t*duration).toFixed(1)]),yTicks:[100,500,1000,5000,10000].filter(f=>f>=min&&f<=max).map(f=>[log(f),f>=1000?f/1000+'k':String(f)]),xLabel:'时间 / 秒',yLabel:'Hz'});
  const image=document.createElement('canvas');image.width=s.times.length;image.height=s.frequencies.length;
  const ic=image.getContext('2d'),pixels=ic.createImageData(image.width,image.height);
  const stops=[[13,30,52],[24,58,82],[27,105,120],[61,153,143],[224,202,120]];
  for(let y=0;y<image.height;y++)for(let x=0;x<image.width;x++) {
    const t=Math.max(0,Math.min(.9999,(s.db[image.height-1-y][x]+80)/80))*(stops.length-1),i=Math.floor(t),f=t-i,offset=(y*image.width+x)*4;
    for(let c=0;c<3;c++)pixels.data[offset+c]=Math.round(stops[i][c]*(1-f)+stops[Math.min(i+1,stops.length-1)][c]*f);pixels.data[offset+3]=255;
  }
  ic.putImageData(pixels,0,0);ctx.drawImage(image,m.left,m.top,pw,ph);
  const onset=state.result.audio.onset_s;ctx.strokeStyle='#ffffffaa';ctx.setLineDash([3,4]);ctx.beginPath();ctx.moveTo(m.left+onset/duration*pw,m.top);ctx.lineTo(m.left+onset/duration*pw,m.top+ph);ctx.stroke();ctx.setLineDash([]);
}
function drawSpectrum() {
  if(!state.result)return;
  const s=state.result.charts.spectrum,min=s.frequencies[0],max=s.frequencies.at(-1),log=f=>Math.log(f/min)/Math.log(max/min);
  const {ctx,m,pw,ph}=plotFrame('spectrumCanvas',{xTicks:[100,500,1000,2000,10000].filter(f=>f>=min&&f<=max).map(f=>[log(f),f>=1000?f/1000+'k':String(f)]),yTicks:[-60,-40,-20,0].map(v=>[(v+65)/65,String(v)]),xLabel:'频率 / Hz（对数）',yLabel:'相对 dB'});
  ctx.fillStyle='#eaf0f8';ctx.fillRect(m.left+log(1000)*pw,m.top,(log(2000)-log(1000))*pw,ph);
  const names=state.spectrumMode==='all'?['all']:['early','body'];
  const available=names.map(k=>s.curves[k]).filter(Boolean), ceiling=available.length?Math.max(...available.flat()):0;
  ctx.save();ctx.beginPath();ctx.rect(m.left,m.top,pw,ph);ctx.clip();
  for(const name of names){const values=s.curves[name];if(!values)continue;ctx.strokeStyle={all:'#3e7c8f',early:'#cc8b33',body:'#218174'}[name];ctx.lineWidth=1.6;ctx.beginPath();values.forEach((v,i)=>{const x=m.left+log(s.frequencies[i])*pw,y=m.top+(1-(v-ceiling+65)/65)*ph;i?ctx.lineTo(x,y):ctx.moveTo(x,y);});ctx.stroke();}
  ctx.restore();
  document.querySelector('.spectrum-legend').style.visibility=state.spectrumMode==='all'?'hidden':'visible';
}

function waveformTime(event){const rect=$('waveCanvas').getBoundingClientRect();return Math.max(0,Math.min(state.duration,(event.clientX-rect.left-14)/(rect.width-28)*state.duration));}
$('waveCanvas').addEventListener('pointerdown',event=>{if(!state.file||state.busy)return;state.drag={start:waveformTime(event),end:waveformTime(event)};$('waveCanvas').setPointerCapture(event.pointerId);});
$('waveCanvas').addEventListener('pointermove',event=>{if(!state.drag)return;state.drag.end=waveformTime(event);drawWave();});
$('waveCanvas').addEventListener('pointerup',event=>{if(!state.drag)return;const {start,end}=state.drag;state.drag=null;if(Math.abs(end-start)<.1){audio.currentTime=waveformTime(event);drawWave();return;}const a=Math.min(start,end),b=Math.max(start,end);updateSelection(a,Math.min(b,a+12));});
$('waveCanvas').addEventListener('pointercancel',()=>{state.drag=null;drawWave();});
$('chooseButton').onclick=()=>$('fileInput').click();
$('fileInput').onchange=()=>{if($('fileInput').files[0])loadFile($('fileInput').files[0]);};
$('exampleButton').onclick=async()=>{
  if(state.busy)return;
  state.busy=true;controls();showNotice('正在随机选择示例…');
  try {
    const query=state.lastExampleId?`?exclude=${encodeURIComponent(state.lastExampleId)}`:'';
    const response=await fetch(`/api/example${query}`);
    if(!response.ok)throw new Error('示例文件不可用。');
    const id=response.headers.get('X-Example-Id');
    const name=decodeURIComponent(response.headers.get('X-Example-Name')||'研究单音');
    const file=new File([await response.blob()],`示例 ${name} ${id}.wav`,{type:'audio/wav'});
    state.lastExampleId=id;state.busy=false;
    await loadFile(file,true);
  } catch(error) {showNotice(error.message,'error');}
  finally {state.busy=false;controls();}
};
for(const event of ['dragenter','dragover'])$('dropzone').addEventListener(event,e=>{e.preventDefault();$('dropzone').classList.add('dragging');});
for(const event of ['dragleave','drop'])$('dropzone').addEventListener(event,e=>{e.preventDefault();$('dropzone').classList.remove('dragging');if(event==='drop'&&e.dataTransfer.files[0])loadFile(e.dataTransfer.files[0]);});
$('startInput').onchange=()=>updateSelection(Number($('startInput').value),state.end);
$('endInput').onchange=()=>updateSelection(state.start,Number($('endInput').value));
$('resetButton').onclick=()=>updateSelection(0,Math.min(state.duration,6.1));
$('onsetMode').onchange=()=>{$('manualOnsetLabel').hidden=$('onsetMode').value!=='manual';clearResult();drawWave();showNotice('起音设置已更改，请重新分析。');};
$('manualOnset').onchange=()=>{clearResult();drawWave();};
$('analyzeButton').onclick=analyze;
$('playButton').onclick=async()=>{if(!state.file)return;if(!audio.paused){audio.pause();return;}if(audio.currentTime<state.start||audio.currentTime>=state.end-.02)audio.currentTime=state.start;try{await audio.play();}catch{showNotice('无法播放该音频，请尝试WAV或MP3格式。','error');}};
audio.addEventListener('timeupdate',()=>{if(audio.currentTime>=state.end&&state.file)audio.pause();$('playTime').textContent=`${String(Math.floor(audio.currentTime/60)).padStart(2,'0')}:${(audio.currentTime%60).toFixed(2).padStart(5,'0')}`;drawWave();});
for(const event of ['play','pause','ended'])audio.addEventListener(event,()=>{$('playIcon').setAttribute('d',audio.paused?'m9 5 11 7-11 7z':'M7 5h4v14H7zM14 5h4v14h-4z');$('playButton').setAttribute('aria-label',audio.paused?'播放所选片段':'暂停播放');drawWave();});
document.querySelectorAll('#spectrumMode button').forEach(button=>button.onclick=()=>{state.spectrumMode=button.dataset.mode;document.querySelectorAll('#spectrumMode button').forEach(b=>{b.classList.toggle('active',b===button);b.setAttribute('aria-pressed',String(b===button));});drawSpectrum();});
$('researchButton').onclick=()=>$('researchDialog').showModal();$('exportButton').onclick=()=>$('exportDialog').showModal();
document.querySelectorAll('[data-close]').forEach(button=>button.onclick=()=>$(button.dataset.close).close());
document.querySelectorAll('dialog').forEach(dialog=>dialog.addEventListener('click',event=>{if(event.target===dialog){const r=dialog.getBoundingClientRect();if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)dialog.close();}}));
function download(content,type,extension){const blob=new Blob([content],{type}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=(state.file.name.replace(/\.[^.]+$/,'')||'音色分析')+'_分析.'+extension;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);$('exportDialog').close();}
$('exportJson').onclick=()=>{if(state.result)download(JSON.stringify({filename:state.file.name,...state.result},null,2),'application/json;charset=utf-8','json');};
$('exportCsv').onclick=()=>{if(!state.result)return;const quote=value=>'"'+String(value??'').replace(/"/g,'""')+'"';const rows=[['属性','参数','数值','单位','研究调整后r','研究BY q','参考分位百分比'],...state.result.parameters.map(p=>[labels[p.attribute],p.label,p.value===null?'':p.value*p.scale,p.unit,p.r,p.q,p.percentile??''])];download('\uFEFF'+rows.map(r=>r.map(quote).join(',')).join('\r\n'),'text/csv;charset=utf-8','csv');};
let resizeTimer;window.addEventListener('resize',()=>{clearTimeout(resizeTimer);resizeTimer=setTimeout(()=>{drawWave();drawSpectrogram();drawSpectrum();},80);});
document.addEventListener('keydown',event=>{if((event.ctrlKey||event.metaKey)&&event.key==='Enter')analyze();});
controls();
fetch('/api/health').then(r=>{if(!r.ok)throw new Error();}).catch(()=>showNotice('本机分析服务未连接，请使用“启动分析器.bat”打开软件。','error'));
