// DOM integration tests, not a substitute for a real camera/browser check.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import {JSDOM} from 'jsdom';
import * as logic from '../web/logic.mjs';
const html=await fs.readFile(new URL('../web/index.html',import.meta.url),'utf8');
const source=(await fs.readFile(new URL('../web/app.js',import.meta.url),'utf8')).replace(/^import .*?;\n/,'const {STEPS, primaryStep, summarizeSamples, sampleAt, waterText}=window.logic;\n');
const result={width:640,height:480,steps:[{class:'step1',step:'內',confidence:.95,box:[10,20,200,200]}],hands:[],has_hand:false,has_bubble:false,water:{class:'water_off',has_water:null,confidence:.6},inference_seconds:.1};
const tick=()=>new Promise(resolve=>setTimeout(resolve,5));
async function setup(fetcher=async()=>result){
  const dom=new JSDOM(html,{url:'http://localhost:8501',runScripts:'outside-only',pretendToBeVisual:true});
  const w=dom.window;
  w.logic=logic;w.ResizeObserver=class{observe(){}};w.URL.createObjectURL=()=> 'blob:photo';w.URL.revokeObjectURL=()=>{};
  w.requestAnimationFrame=()=>0;w.cancelAnimationFrame=()=>{};
  w.HTMLElement.prototype.getBoundingClientRect=()=>({width:640,height:480});
  w.HTMLCanvasElement.prototype.getContext=()=>({setTransform(){},clearRect(){},strokeRect(){},fillRect(){},fillText(){},drawImage(){},measureText(){return {width:30};}});
  w.HTMLCanvasElement.prototype.toBlob=function(cb){cb(new w.Blob(['jpeg'],{type:'image/jpeg'}));};
  for(const method of ['pause','load'])w.HTMLMediaElement.prototype[method]=()=>{};
  w.HTMLMediaElement.prototype.play=async()=>{};
  Object.defineProperties(w.HTMLVideoElement.prototype,{videoWidth:{get:()=>640},videoHeight:{get:()=>480}});
  Object.defineProperty(w,'isSecureContext',{value:true});
  w.fetch=async(url,options)=>({ok:true,json:async()=>fetcher(url,options)});
  w.eval(source);
  const $=id=>w.document.getElementById(id);
  const upload=(name,type)=>{const input=$('file-input');Object.defineProperty(input,'files',{configurable:true,value:[new w.File(['test'],name,{type})]});input.dispatchEvent(new w.Event('change'));};
  return {dom,w,$,upload};
}
test('photo updates primary checklist, auxiliary states and report; reset clears all',async()=>{
  const {dom,$,upload}=await setup();
  assert.equal($('start-button').disabled,true);
  upload('test.jpg','image/jpeg');assert.equal($('start-button').disabled,false);
  $('start-button').click();await tick();
  assert.equal($('step-count').textContent,'1');assert.equal($('current-step').textContent,'內');
  assert.equal($('hand-state').textContent,'沒有手');assert.equal($('water-state').textContent,'不確定');
  assert.equal($('report').hidden,false);assert.equal($('start-button').disabled,false);
  $('reset-button').click();assert.equal($('step-count').textContent,'0');assert.equal($('report').hidden,true);assert.equal($('viewer').hidden,true);dom.window.close();
});
test('late photo response cannot overwrite new mode',async()=>{
  let finish;const pending=new Promise(resolve=>finish=resolve);const {dom,$,upload}=await setup(()=>pending);
  upload('test.jpg','image/jpeg');$('start-button').click();$('tab-video').click();finish(result);await tick();
  assert.equal($('step-count').textContent,'0');assert.equal($('report').hidden,true);assert.equal($('start-button').disabled,true);assert.equal($('mode-title').textContent,'用一段影片，回顧你的七步驟');dom.window.close();
});
test('video submission polls job and enables playback summary',async()=>{
  const timeline=[{time:0,width:640,height:480,analysis:result}];const summary=logic.summarizeSamples(timeline,1);
  const {dom,$,upload}=await setup((url,options)=>options?.method==='DELETE'?{status:'cancelling'}:url.startsWith('/api/videos?')?{id:'test-job'}:{status:'done',progress:100,result:{timeline,summary}});
  $('tab-video').click();upload('test.mp4','video/mp4');$('start-button').click();await tick();
  assert.equal($('step-count').textContent,'1');assert.equal($('report').hidden,false);assert.equal($('job-progress').hidden,true);assert.equal($('media-video').controls,true);assert.equal($('download-image').hidden,true);dom.window.close();
});
test('camera permission rejection displays a useful error and leaves retry enabled',async()=>{
  const {dom,w,$}=await setup();Object.defineProperty(w.navigator,'mediaDevices',{value:{getUserMedia:async()=>{const e=new Error('denied');e.name='NotAllowedError';throw e;}}});
  $('tab-camera').click();$('start-button').click();await tick();
  assert.match($('notice').textContent,/權限/);assert.equal($('start-button').disabled,false);assert.equal($('stop-button').hidden,true);dom.window.close();
});
test('stopping while permission is pending closes a late camera stream',async()=>{
  let finish,stopped=0;const pending=new Promise(resolve=>finish=resolve);const {dom,w,$}=await setup();
  Object.defineProperty(w.navigator,'mediaDevices',{value:{getUserMedia:()=>pending}});
  $('tab-camera').click();$('start-button').click();$('stop-button').click();finish({getTracks:()=>[{stop:()=>stopped++}]});await tick();
  assert.equal(stopped,1);assert.equal($('live-badge').hidden,true);assert.equal($('start-button').disabled,false);dom.window.close();
});
test('live frames update checklist and stopping closes camera and creates summary',async()=>{
  let stopped=0;const {dom,w,$}=await setup();const stream={active:true,getTracks:()=>[{stop:()=>stopped++}]};
  Object.defineProperty(w.navigator,'mediaDevices',{value:{getUserMedia:async()=>stream}});
  $('tab-camera').click();$('start-button').click();await tick();
  assert.equal($('step-count').textContent,'1');assert.equal($('live-badge').hidden,false);
  $('stop-button').click();assert.equal(stopped,1);assert.equal($('report').hidden,false);assert.equal($('viewer').hidden,true);dom.window.close();
});
test('threshold edits clear results without dropping selected photo',async()=>{
  const {dom,w,$,upload}=await setup();upload('test.jpg','image/jpeg');$('start-button').click();await tick();
  $('hands-threshold').value='.6';$('hands-threshold').dispatchEvent(new w.Event('input'));
  assert.equal($('step-count').textContent,'0');assert.equal($('report').hidden,true);assert.equal($('start-button').disabled,false);assert.equal($('viewer').hidden,false);dom.window.close();
});
test('session water and bubble completion count independently and survive video seeking',async()=>{
  const observations=[
    {...result,water:{...result.water,has_water:true}},
    {...result,has_bubble:true},
    {...result,water:{...result.water,has_water:true}},
    {...result,has_bubble:true},
    {...result},
  ];
  const timeline=observations.map((analysis,i)=>({time:i/2,width:640,height:480,analysis}));
  const summary=logic.summarizeSamples(timeline,2.5);
  const {dom,w,$,upload}=await setup((url,options)=>options?.method==='DELETE'?{}:url.startsWith('/api/videos?')?{id:'process-job'}:{status:'done',progress:100,result:{timeline,summary}});
  $('tab-video').click();upload('process.mp4','video/mp4');$('start-button').click();await tick();
  for(const key of ['water','bubble']){
    assert.equal($(`process-${key}`).classList.contains('completed'),true);
    assert.equal($(`process-${key}-count`),null);
    assert.equal($(`process-${key}-status`).textContent,'已出現');
  }
  const player=$('media-video');
  for(const time of [2,0,2,0]){player.currentTime=time;player.dispatchEvent(new w.Event('timeupdate'));}
  assert.equal($('bubble-state').textContent,'無泡泡');
  assert.equal($('process-bubble').classList.contains('completed'),true);
  assert.equal($('process-water-status').textContent,'已出現');
  $('reset-button').click();
  for(const key of ['water','bubble']){assert.equal($(`process-${key}`).classList.contains('completed'),false);assert.equal($(`process-${key}-status`).textContent,'尚未出現');}
  dom.window.close();
});
test('one positive sample completes both items including photo retries',async()=>{
  const positive={...result,has_bubble:true,water:{...result.water,has_water:true}};
  const {dom,$,upload}=await setup(()=>positive);upload('positive.jpg','image/jpeg');
  for(let i=0;i<2;i++){
    $('start-button').click();await tick();
    for(const key of ['water','bubble']){assert.equal($(`process-${key}`).classList.contains('completed'),true);assert.equal($(`process-${key}-status`).textContent,'已出現');}
  }
  dom.window.close();
});
test('one water observation completes water but does not complete unseen bubbles',async()=>{
  const samples=[{...result,water:{...result.water,has_water:true}},{...result}];
  const timeline=samples.map((analysis,time)=>({analysis,time,width:640,height:480}));
  const summary=logic.summarizeSamples(timeline,2);
  const {dom,$,upload}=await setup((url,options)=>options?.method==='DELETE'?{}:url.startsWith('/api/videos?')?{id:'independent-job'}:{status:'done',progress:100,result:{timeline,summary}});
  $('tab-video').click();upload('test.mp4','video/mp4');$('start-button').click();await tick();
  assert.equal($('process-water').classList.contains('completed'),true);
  assert.equal($('process-bubble').classList.contains('completed'),false);
  assert.equal($('process-bubble-status').textContent,'尚未出現');dom.window.close();
});
