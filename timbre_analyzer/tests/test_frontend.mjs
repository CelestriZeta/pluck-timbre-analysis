// Pure JavaScript logic tests; no browser automation or simulated UI claims.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import {fileURLToPath} from 'node:url';
const nodes=new Map(); let savedBlob=null,lastAnchor=null;
const context2d=new Proxy({}, {get:(object,key)=>object[key]??(()=>{}),set:(object,key,value)=>{object[key]=value;return true;}});
function node(id='') {
  return {id,disabled:false,hidden:false,value:'',textContent:'',style:{},dataset:{},
    classList:{toggle(){},add(){},remove(){}},querySelector(){return node();},querySelectorAll(){return [];},
    addEventListener(){},replaceChildren(){},append(){},setAttribute(){},getBoundingClientRect(){return {width:1000,height:180,left:0};},
    getContext(){return context2d;},pause(){this.paused=true;},close(){},click(){lastAnchor=this;}};
}
const document={body:node(),getElementById(id){if(!nodes.has(id))nodes.set(id,node(id));return nodes.get(id);},
  querySelectorAll(){return [];},createElement(){return node();},addEventListener(){}};
const URLMock={createObjectURL(blob){savedBlob=blob;return 'blob:test';},revokeObjectURL(){}};
const sandbox={document,window:{devicePixelRatio:1,addEventListener(){}},console,Blob,URL:URLMock,URLSearchParams,
  ArrayBuffer,DataView,Uint8Array,Float32Array,Float64Array,setTimeout:fn=>{fn();return 1;},clearTimeout(){},
  fetch:async()=>({ok:true})};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(fileURLToPath(new URL('../static/app.js',import.meta.url)),'utf8'),sandbox);
const run=script=>vm.runInContext(script,sandbox);

const wav=run('encodeWav(new Float32Array([0,.25,-.5]),44100)');
assert.equal(new TextDecoder().decode(new Uint8Array(wav,0,4)),'RIFF');
assert.equal(new DataView(wav).getUint16(20,true),3);
assert.equal(new DataView(wav).getFloat32(52,true),-.5);
console.log('PASS: browser-side conversion emits valid float WAV header and samples');

assert.equal(run('formatValue(null)'), '—');
assert.equal(run('formatValue(.0038732695,100)'), '0.387');
console.log('PASS: missing values and percentage-point display');

const peaks=run('makePeaks(new Float32Array([0,-.5,.8,.2]),2)');
assert.equal(peaks.peaks.length,2);assert.ok(Math.abs(peaks.maximum-.8)<1e-6);
console.log('PASS: waveform min/max envelope retains signal peaks');

const mixed=run('mixedChannel({numberOfChannels:2,length:3,getChannelData(c){return c?new Float32Array([-.1,-.2,.1]):new Float32Array([.1,.2,-.1]);}})');
assert.ok(mixed[1]>.19);
console.log('PASS: browser preview handles opposite-phase stereo');

run('state.file={name:"测试音频.wav"};state.result={parameters:[{attribute:"brightness",label:"起音高频变化",value:.02,scale:100,unit:"百分点",r:.367,q:.019,percentile:50}],scores:{brightness:{value:4}}};');
nodes.get('exportCsv').onclick();
const csv=await savedBlob.text();assert.ok(csv.includes('"2"'));assert.ok(csv.includes('"百分点"'));
assert.ok(lastAnchor.download.endsWith('_分析.csv'));
console.log('PASS: CSV export uses displayed units and UTF-8 labels');

nodes.get('exportJson').onclick();
const data=JSON.parse(await savedBlob.text());assert.equal(data.filename,'测试音频.wav');assert.equal(data.scores.brightness.value,4);
assert.ok(!Object.hasOwn(data,'total'));
console.log('PASS: JSON export preserves independent attribute results');

run('state.duration=4;state.start=0;state.end=2;updateSelection(3,2);');
assert.equal(run('state.end'),2);
assert.ok(nodes.get('notice').textContent.includes('0.35'));
console.log('PASS: invalid selection is rejected without corrupting range');

sandbox.File=class extends Blob {constructor(parts,name,options){super(parts,options);this.name=name;}};
const exampleRequests=[];
sandbox.fetch=async url=>{
  exampleRequests.push(url);
  return {ok:true,headers:new Map([['X-Example-Id','S0167'],['X-Example-Name',encodeURIComponent('古筝')]]),blob:async()=>new Blob(['test audio'])};
};
run('state.busy=false;state.lastExampleId=null;globalThis.loadedExamples=[];loadFile=async(file,example)=>{loadedExamples.push({name:file.name,example});};');
await nodes.get('exampleButton').onclick();
assert.equal(exampleRequests[0],'/api/example');
assert.equal(run('loadedExamples[0].name'),'示例 古筝 S0167.wav');
assert.equal(run('loadedExamples[0].example'),true);
await nodes.get('exampleButton').onclick();
assert.equal(exampleRequests[1],'/api/example?exclude=S0167');
assert.equal(run('state.busy'),false);
console.log('PASS: random example loading carries its name and excludes the last sample');

run('state.busy=true');
await nodes.get('exampleButton').onclick();assert.equal(exampleRequests.length,2);
run('state.busy=false');sandbox.fetch=async()=>{throw new Error('example network failure');};
await nodes.get('exampleButton').onclick();
assert.equal(run('state.busy'),false);
assert.equal(nodes.get('exampleButton').disabled,false);
assert.ok(nodes.get('notice').textContent.includes('example network failure'));
console.log('PASS: random example requests prevent double submission and recover from errors');

console.log('9 frontend logic tests passed.');
