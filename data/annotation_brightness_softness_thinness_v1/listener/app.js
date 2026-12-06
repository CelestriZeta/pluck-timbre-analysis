'use strict';
const $ = id => document.getElementById(id);
const attributes = [['brightness','明亮度','很暗淡','很明亮'],['softness','柔和度','很不柔和','很柔和'],['thinness','单薄度','很不单薄','很单薄']];
for (const [key,name,low,high] of attributes) {
  const f=document.createElement('fieldset');
  f.innerHTML=`<legend>${name}</legend><div class="scale">${Array.from({length:7},(_,i)=>`<label><input type="radio" name="${key}" value="${i+1}" aria-label="${name} ${i+1}分"><span>${i+1}</span></label>`).join('')}</div><div class="endpoints"><span>1 · ${low}</span><span>7 · ${high}</span></div>`;
  $('scales').append(f);
}
function hash(s){let h=2166136261;for(const c of s){h^=c.charCodeAt(0);h=Math.imul(h,16777619);}return h>>>0;}
function schedule(rater,block){
  let seed=hash(DATA.version+'|'+rater+'|'+block);
  const rand=()=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed/4294967296;};
  const unique=DATA.samples.filter(s=>s.block===block).map(s=>({...s}));
  for(let i=unique.length-1;i>0;i--){const j=Math.floor(rand()*(i+1));[unique[i],unique[j]]=[unique[j],unique[i]];}
  const n=unique.length, repeats=Math.max(2,Math.round(n*.1));
  if(n<18)throw Error('本组材料不足18条，研究者需重新平衡任务。');
  const result=unique.map(s=>({...s,repeat:false}));
  for(let i=0;i<repeats;i++){
    const slot=Math.floor(n/2+(i+1)*(n/2)/(repeats+1));
    const original=unique[i%Math.max(1,Math.floor(n/2)-8)];
    result.splice(slot+i,0,{...original,repeat:true});
  }
  return result.map((s,i)=>({...s,trial_id:`${block}-${String(i+1).padStart(3,'0')}`}));
}
let state=null,key=null,current=null,lastTime=null,lastWall=null;
const player=$('audio');
function persist(){state.updated_at=new Date().toISOString();try{localStorage.setItem(key,JSON.stringify(state));$('saved').textContent='已保存在本机';}catch(e){$('saved').textContent='本机保存失败，请立即导出 JSON 备份';}}
function emptyResponse(t){return {trial_id:t.trial_id,sample_id:t.id,brightness:null,softness:null,thinness:null,invalid_reason:'',comment:'',listened_ranges:[],play_count:0,saved_at:null};}
function response(){return state.responses[current.trial_id]||(state.responses[current.trial_id]=emptyResponse(current));}
function coverage(r){return r.listened_ranges.reduce((a,b)=>a+b[1]-b[0],0);}
function mergeRange(r,a,b){const ranges=[...r.listened_ranges,[a,b]].sort((x,y)=>x[0]-y[0]);const out=[];for(const v of ranges){const prev=out[out.length-1];if(prev&&v[0]<=prev[1]+.03)prev[1]=Math.max(prev[1],v[1]);else out.push([...v]);}r.listened_ranges=out;}
function listeningText(){if(!current)return;const r=response();const duration=Number.isFinite(player.duration)?player.duration:current.duration;const ratio=Math.min(1,coverage(r)/duration);$('listen').textContent=`已试听 ${Math.round(ratio*100)}% · 播放 ${r.play_count} 次。至少实际播放90%后可保存。`;$('next').disabled=ratio<.9;}
player.addEventListener('play',()=>{if(current){response().play_count++;lastTime=player.currentTime;lastWall=performance.now();persist();}});
player.addEventListener('timeupdate',()=>{if(!current)return;const now=performance.now();if(lastTime!==null&&lastWall!==null&&!player.seeking){const dt=player.currentTime-lastTime;const wall=(now-lastWall)/1000;if(dt>0&&dt<=wall*1.3+.1&&dt<1.5)mergeRange(response(),lastTime,player.currentTime);}lastTime=player.currentTime;lastWall=now;listeningText();});
player.addEventListener('seeking',()=>{lastTime=null;lastWall=null;});
player.addEventListener('pause',()=>{if(state)persist();});
player.addEventListener('loadedmetadata',listeningText);
player.addEventListener('ratechange',()=>{if(player.playbackRate!==1)player.playbackRate=1;});
player.addEventListener('error',()=>{$('status').textContent='音频加载失败。请完整解压整个试听包，保留 audio 文件夹。';});
function render(){
  player.pause();lastTime=null;lastWall=null;
  current=state.schedule[state.index];
  $('revisit').hidden=!!current;
  $('completion').textContent=`已保存 ${Object.values(state.responses).filter(r=>r.saved_at).length} / ${state.schedule.length} 条。建议每完成一组就导出。`;
  if(!current){$('task').hidden=true;$('completion').textContent='本组已完成。请导出评分 CSV 和 JSON 备份。';persist();return;}
  $('task').hidden=false;$('progress').textContent=`第 ${state.index+1} / ${state.schedule.length} 条`;
  const r=response();for(const [k] of attributes){document.querySelectorAll(`input[name="${k}"]`).forEach(el=>el.checked=Number(el.value)===r[k]);}
  $('invalid').value=r.invalid_reason;$('comment').value=r.comment;$('status').textContent='';
  $('prev').disabled=state.index===0;player.src=current.file;updateInvalid();listeningText();persist();
}
function updateInvalid(){document.querySelectorAll('#scales input').forEach(el=>el.disabled=!!$('invalid').value);}
function capture(){if(!current)return;const r=response();for(const [k] of attributes){const el=document.querySelector(`input[name="${k}"]:checked`);r[k]=el?Number(el.value):null;}r.invalid_reason=$('invalid').value;r.comment=$('comment').value;persist();}
document.querySelectorAll('#scales input').forEach(el=>el.addEventListener('change',capture));
$('invalid').addEventListener('change',()=>{updateInvalid();capture();});$('comment').addEventListener('input',capture);
$('start').onclick=()=>{
  const id=$('rater').value.trim(), block=$('block').value;
  if(!/^[A-Za-z0-9_-]{1,40}$/.test(id)){alert('匿名编号仅用1–40位英文字母、数字、下划线或短横线。');return;}
  if(!$('experience').value){alert('请选择音乐经历，可选不愿填写。');return;}
  key=DATA.version+'|'+id+'|'+block;
  try{state=JSON.parse(localStorage.getItem(key));}catch(e){state=null;}
  if(!state)state={version:DATA.version,rater_id:id,block,music_experience:$('experience').value,started_at:new Date().toISOString(),index:0,schedule:schedule(id,block),responses:{}};
  $('setup').hidden=true;$('backup').hidden=false;render();
};
$('next').onclick=()=>{capture();const r=response();if(!r.invalid_reason&&attributes.some(([k])=>r[k]===null)){$('status').textContent='请完成三项评分，或选择无法判断的原因。';return;}
  if(r.invalid_reason)for(const [k] of attributes)r[k]=null;
  r.saved_at=new Date().toISOString();state.index++;persist();render();};
$('prev').onclick=()=>{capture();state.index=Math.max(0,state.index-1);render();};
$('revisit').onclick=()=>{state.index=state.schedule.length-1;render();};
$('change').onclick=()=>{capture();player.pause();$('setup').hidden=false;$('task').hidden=true;$('backup').hidden=true;current=null;};
function download(name,content,type){const u=URL.createObjectURL(new Blob([content],{type}));const a=document.createElement('a');a.href=u;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(u),1000);}
function csvCell(v){let s=v==null?'':String(v);if(/^[\s]*[=+\-@\t\r]/.test(s))s="'"+s;return '"'+s.replaceAll('"','""')+'"';}
function exportRows(){return state.schedule.map((t,i)=>{const r=state.responses[t.trial_id]||emptyResponse(t);return {dataset_version:state.version,rater_id:state.rater_id,music_experience:state.music_experience,block:state.block,presentation_order:i+1,trial_id:t.trial_id,sample_id:t.id,hidden_repeat:t.repeat,...Object.fromEntries(attributes.map(([k])=>[k,r.invalid_reason?null:r[k]])),invalid_reason:r.invalid_reason,comment:r.comment,played_seconds:coverage(r).toFixed(3),play_count:r.play_count,saved_at:r.saved_at};});}
$('csv').onclick=()=>{capture();const rows=exportRows();const keys=Object.keys(rows[0]);download(`${state.rater_id}_${state.block}_ratings.csv`,'\ufeff'+[keys,...rows.map(r=>keys.map(k=>r[k]))].map(row=>row.map(csvCell).join(',')).join('\r\n'),'text/csv;charset=utf-8');};
$('json').onclick=()=>{capture();download(`${state.rater_id}_${state.block}_backup.json`,JSON.stringify(state,null,2),'application/json');};
$('import').onchange=async e=>{try{const obj=JSON.parse(await e.target.files[0].text());if(obj.version!==DATA.version||!/^[A-Za-z0-9_-]{1,40}$/.test(obj.rater_id))throw Error('版本或编号不匹配');const expected=schedule(obj.rater_id,obj.block);if(JSON.stringify(obj.schedule)!==JSON.stringify(expected))throw Error('任务顺序不匹配');if(!Number.isInteger(obj.index)||obj.index<0||obj.index>expected.length||!obj.responses)throw Error('备份结构不完整');key=obj.version+'|'+obj.rater_id+'|'+obj.block;state=obj;persist();$('rater').value=obj.rater_id;$('block').value=obj.block;$('experience').value=obj.music_experience;$('setup').hidden=true;$('backup').hidden=false;render();}catch(err){alert('无法恢复：'+err.message);}};
window.addEventListener('beforeunload',()=>{if(state)capture();});
