export const STEPS = [
  {key:"step1", name:"內", detail:"掌心搓揉"},
  {key:"step2", name:"外", detail:"手背搓揉"},
  {key:"step3", name:"夾", detail:"指縫搓揉"},
  {key:"step4", name:"弓", detail:"指背搓揉"},
  {key:"step5", name:"大", detail:"拇指旋轉"},
  {key:"step6", name:"立", detail:"指尖搓揉"},
  {key:"step7", name:"腕", detail:"手腕搓揉"},
];
export function primaryStep(analysis) {
  return [...(analysis?.steps || [])].sort((a,b)=>b.confidence-a.confidence)[0] || null;
}
export function summarizeSamples(samples, duration) {
  const counts = Object.fromEntries(STEPS.map(s=>[s.key,0]));
  for (const sample of samples) {
    const step = primaryStep(sample.analysis);
    if (step && Object.hasOwn(counts, step.class)) counts[step.class]++;
  }
  return {detected_steps:STEPS.filter(s=>counts[s.key]>0).map(s=>s.key), step_samples:counts,
    samples:samples.length, duration, auxiliary:{
      hand_samples:samples.filter(s=>s.analysis.has_hand).length,
      bubble_samples:samples.filter(s=>s.analysis.has_bubble).length,
      water_on_samples:samples.filter(s=>s.analysis.water.has_water===true).length,
      water_uncertain_samples:samples.filter(s=>s.analysis.water.has_water===null).length,
    }};
}
export function sampleAt(timeline, time, duration=Infinity) {
  if (!timeline?.length || time < timeline[0].time || time > duration) return null;
  let left=0, right=timeline.length-1;
  while(left<right) {const mid=Math.ceil((left+right)/2);if(timeline[mid].time<=time)left=mid;else right=mid-1;}
  return timeline[left];
}
export function waterText(value) {return value===null?"不確定":value?"有水流":"無水流";}
