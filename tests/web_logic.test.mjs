import test from 'node:test';
import assert from 'node:assert/strict';
import {STEPS, primaryStep, summarizeSamples, sampleAt, waterText} from '../web/logic.mjs';
const analysis=(key=null,confidence=0.8)=>({steps:key?[{class:key,step:STEPS.find(s=>s.key===key).name,confidence}]:[],has_hand:!!key,has_bubble:false,water:{has_water:null}});
test('highest confidence action is counted once per sample',()=>{
  const a=analysis('step1');a.steps.push({class:'step2',step:'外',confidence:0.9});
  assert.equal(primaryStep(a).class,'step2');
  const summary=summarizeSamples([{time:0,analysis:a},{time:1,analysis:analysis('step2')},{time:2,analysis:analysis()}],3);
  assert.deepEqual(summary.detected_steps,['step2']);assert.equal(summary.step_samples.step2,2);assert.equal(summary.step_samples.step1,0);assert.equal(summary.auxiliary.water_uncertain_samples,3);
});
test('all seven actions accumulate without claiming cleanliness',()=>{
  const summary=summarizeSamples(STEPS.map((s,i)=>({time:i,analysis:analysis(s.key)})),7);
  assert.equal(summary.detected_steps.length,7);assert.equal(summary.samples,7);assert.equal('passed' in summary,false);
});
test('video seeking finds prior sample and rejects out of range',()=>{
  const timeline=[{time:0},{time:0.5},{time:1}];
  assert.equal(sampleAt(timeline,0.8,1.5),timeline[1]);assert.equal(sampleAt(timeline,0,1.5),timeline[0]);assert.equal(sampleAt(timeline,1.4,1.5),timeline[2]);assert.equal(sampleAt(timeline,2,1.5),null);assert.equal(sampleAt([],0),null);
});
test('uncertain water stays distinct from off',()=>{assert.equal(waterText(null),'不確定');assert.equal(waterText(false),'無水流');assert.equal(waterText(true),'有水流');});
