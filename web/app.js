import {STEPS, primaryStep, summarizeSamples, sampleAt, waterText} from "./logic.mjs";

const $=id=>document.getElementById(id);
const state={mode:"photo",file:null,url:null,analysis:null,summary:null,timeline:[],samples:[],stream:null,
  busy:false,version:0,abort:null,jobId:null,started:0,report:null,paintFrame:0};
const video=$("media-video"), photo=$("photo-preview"), canvas=$("overlay"), context=canvas.getContext("2d");
const COLORS=["#128673","#3673c4","#895fba","#b35a9b","#c98038","#3195a9","#af6270"];
const MODES={
  photo:{title:"用一張照片，看看現在的動作",description:"讓雙手完整入鏡，辨識結果會顯示在右側。",tag:"單張辨識",button:"開始照片測試",upload:"拖曳照片到這裡，或",help:"支援 JPG、PNG、WebP，最大 20 MB",accept:"image/jpeg,image/png,image/webp",footnote:"照片測試僅辨識當下動作；想觀察七步驟，試試影片或即時攝影機。"},
  video:{title:"用一段影片，回顧你的七步驟",description:"上傳洗手影片，完成分析後可播放並查看辨識紀錄。",tag:"每秒抽樣 2 張",button:"開始影片分析",upload:"拖曳影片到這裡，或",help:"支援 MP4、MOV、WebM、AVI；最大 100 MB、最長 5 分鐘",accept:"video/mp4,video/quicktime,video/webm,video/x-msvideo,.avi",footnote:"每秒抽樣 2 張畫面，可能略過短暫動作；顯示時間為估計值。建議使用 MP4（H.264）。"},
  camera:{title:"打開鏡頭，一起練習七步驟",description:"雙手對準鏡頭，動作會即時累積在右側清單。",tag:"即時練習",button:"開啟攝影機",footnote:"辨識速度取決於設備效能。完成練習後，按「停止偵測」查看摘要。"},
};

$("guide-steps").innerHTML=STEPS.map(s=>`<div class="guide-step"><strong>${s.name}</strong><small>${s.detail}</small></div>`).join("");
$("checklist").innerHTML=STEPS.map((s,i)=>`<div class="checklist-row" id="row-${s.key}"><span class="step-number">${String(i+1).padStart(2,"0")}</span><div><strong>${s.name}</strong><span class="step-detail">${s.detail}</span></div><span class="row-status">尚未辨識</span></div>`).join("");

function notice(message="",error=false){$("notice").hidden=!message;$("notice").textContent=message;$("notice").classList.toggle("error",error);}
function status(text,running=false){$("session-status").textContent=text;$("session-status").classList.toggle("running",running);}
function thresholds(){return Object.fromEntries(["steps","hands","water"].map(key=>[key,Number($(`${key}-threshold`).value)]));}
function query(){return new URLSearchParams(thresholds()).toString();}
function setBusy(busy){state.busy=busy;document.body.classList.toggle("busy",busy);$("start-button").disabled=busy||(!state.file&&state.mode!=="camera");$("start-button").hidden=busy&&state.mode!=="photo";$("stop-button").hidden=!busy||state.mode==="photo";$("reset-button").hidden=!state.file&&!state.stream&&!state.samples.length;}
function clearAux(){for(const key of ["hand","water","bubble"]){$(`${key}-state`).textContent="等待偵測";$(`${key}-dot`).className="status-dot";}}
function renderProgress(summary=null,current=null){
  for(const [key,field] of [["water","water_on_samples"],["bubble","bubble_samples"]]){
    const count=summary?.auxiliary?.[field]||0,done=count>=1;
    $(`process-${key}`).classList.toggle("completed",done);
    $(`process-${key}-status`).querySelector("span").textContent=done?"已出現":"尚未出現";
  }
  const seen=new Set(summary?.detected_steps||[]);
  $("step-count").textContent=seen.size;$("seven-progress-fill").style.width=`${seen.size/7*100}%`;
  for(const step of STEPS){const row=$(`row-${step.key}`);row.classList.toggle("detected",seen.has(step.key));row.classList.toggle("active",current?.class===step.key);row.querySelector(".row-status").textContent=seen.has(step.key)?"已辨識":"尚未辨識";}
  $("current-step").textContent=current?.step||"—";$("current-confidence").textContent=current?`信心 ${(current.confidence*100).toFixed(1)}%`:state.analysis?"未辨識到七步驟":"開始測試後顯示";
  $("results-note").textContent=seen.size===7?"七個動作都已出現！這是動作紀錄，不代表清潔效果或時間已達標。":"七個步驟都值得練習。依自己的節奏，讓每個動作清楚入鏡。";
}
function renderAnalysis(analysis){
  state.analysis=analysis;
  const current=primaryStep(analysis);renderProgress(state.summary,current);
  const values={hand:[analysis.has_hand?"有手":"沒有手",analysis.has_hand],water:[waterText(analysis.water.has_water),analysis.water.has_water],bubble:[analysis.has_bubble?"有泡泡":"無泡泡",analysis.has_bubble]};
  for(const [key,[text,value]]of Object.entries(values)){$(`${key}-state`).textContent=text;$(`${key}-dot`).className=`status-dot ${value===null?"unknown":value?"yes":"no"}`;}
  if(state.mode!=="camera")drawOverlay();
}
function stageSize(){const rect=$("media-stage").getBoundingClientRect();return [rect.width,rect.height];}
function drawOverlay(){
  const [w,h]=stageSize();if(!w||!h)return;const ratio=window.devicePixelRatio||1;
  if(canvas.width!==Math.round(w*ratio)||canvas.height!==Math.round(h*ratio)){canvas.width=Math.round(w*ratio);canvas.height=Math.round(h*ratio);}
  context.setTransform(ratio,0,0,ratio,0,0);context.clearRect(0,0,w,h);
  paintBoxes(context,w,h,state.analysis);
}
function paintBoxes(context,w,h,a){
  if(!a)return;
  const frameWidth=a.width,frameHeight=a.height;if(!frameWidth||!frameHeight)return;
  const scale=Math.min(w/frameWidth,h/frameHeight),offsetX=(w-frameWidth*scale)/2,offsetY=(h-frameHeight*scale)/2;
  const boxes=[...a.steps,...($("show-hands").checked?a.hands:[])];
  for(const box of boxes){const idx=STEPS.findIndex(s=>s.key===box.class);context.strokeStyle=idx>=0?COLORS[idx]:box.class==="soapy"?"#218b50":"#3c79b5";context.fillStyle=context.strokeStyle;context.lineWidth=2;
    const [x1,y1,x2,y2]=box.box.map((v,i)=>v*scale+(i%2?offsetY:offsetX));context.strokeRect(x1,y1,x2-x1,y2-y1);
    const label=`${box.step||box.label} ${(box.confidence*100).toFixed(0)}%`;context.font='500 12px "Microsoft JhengHei",sans-serif';const tw=context.measureText(label).width+14;const tx=Math.max(0,Math.min(x1,w-tw)),ty=Math.max(0,y1-23);context.fillRect(tx,ty,tw,23);context.fillStyle="white";context.fillText(label,tx+7,ty+16);
  }
}
new ResizeObserver(drawOverlay).observe($("media-stage"));
$("show-hands").addEventListener("change",drawOverlay);
function paintCamera(){if(state.mode!=="camera"||!state.stream)return;drawOverlay();state.paintFrame=requestAnimationFrame(paintCamera);}

function releaseCamera(){if(state.stream){state.stream.getTracks().forEach(t=>t.stop());state.stream=null;}cancelAnimationFrame(state.paintFrame);video.pause();video.srcObject=null;$("live-badge").hidden=true;}
function cancelRequests(){state.version++;state.abort?.abort();state.abort=null;if(state.jobId){fetch(`/api/videos/${state.jobId}`,{method:"DELETE",keepalive:true}).catch(()=>{});state.jobId=null;}releaseCamera();}
function clearResults(){state.analysis=null;state.summary=null;state.timeline=[];state.samples=[];state.report=null;$("report").hidden=true;$("job-progress").hidden=true;$("inference-label").textContent="尚未開始辨識";notice();status("等待開始");renderProgress();clearAux();drawOverlay();}
function reset(){cancelRequests();setBusy(false);clearResults();if(state.url){URL.revokeObjectURL(state.url);state.url=null;}state.file=null;video.onloadedmetadata=null;video.onerror=null;video.removeAttribute("src");video.load();photo.removeAttribute("src");$("file-input").value="";$("viewer").hidden=true;$("dropzone").hidden=state.mode==="camera";$("camera-intro").hidden=state.mode!=="camera";$("reset-button").hidden=true;$("start-button").disabled=state.mode!=="camera";}
function changeMode(mode){reset();state.mode=mode;const info=MODES[mode];for(const button of document.querySelectorAll("[data-mode]")){const active=button.dataset.mode===mode;button.setAttribute("aria-selected",active);button.tabIndex=active?0:-1;}$("mode-panel").setAttribute("aria-labelledby",`tab-${mode}`);$("mode-title").textContent=info.title;$("mode-description").textContent=info.description;$("mode-tag").textContent=info.tag;$("start-button").querySelector("span").textContent=info.button;$("mode-footnote").textContent=info.footnote;$("dropzone").hidden=mode==="camera";$("camera-intro").hidden=mode!=="camera";$("start-button").disabled=mode!=="camera";$("photo-preview").hidden=mode!=="photo";video.hidden=mode==="photo";video.controls=mode==="video";
  if(mode!=="camera"){$("file-input").accept=info.accept;$("upload-title").replaceChildren(document.createTextNode(info.upload+" "));const span=document.createElement("span");span.textContent="選擇檔案";$("upload-title").append(span);$("upload-help").textContent=info.help;$("dropzone").setAttribute("aria-label",mode==="photo"?"選擇照片或拖曳照片至此":"選擇影片或拖曳影片至此");}
}
for(const tab of document.querySelectorAll("[data-mode]")){tab.addEventListener("click",()=>changeMode(tab.dataset.mode));tab.addEventListener("keydown",event=>{if(!["ArrowLeft","ArrowRight","Home","End"].includes(event.key))return;event.preventDefault();const modes=Object.keys(MODES);let idx=modes.indexOf(state.mode);idx=event.key==="Home"?0:event.key==="End"?2:(idx+(event.key==="ArrowRight"?1:2))%3;changeMode(modes[idx]);$(`tab-${modes[idx]}`).focus();});}
$("reset-button").addEventListener("click",reset);
$("dropzone").addEventListener("keydown",event=>{if(["Enter"," "].includes(event.key)){event.preventDefault();$("file-input").click();}});
for(const event of ["dragenter","dragover"]){$("dropzone").addEventListener(event,e=>{e.preventDefault();$("dropzone").classList.add("dragging");});}
for(const event of ["dragleave","drop"]){$("dropzone").addEventListener(event,e=>{e.preventDefault();$("dropzone").classList.remove("dragging");});}
$("dropzone").addEventListener("drop",event=>selectFile(event.dataTransfer.files[0]));
$("file-input").addEventListener("change",event=>selectFile(event.target.files[0]));
function selectFile(file){
  if(!file)return;const mode=state.mode;reset();const limit=mode==="photo"?20:100;
  if(file.size>limit*1024*1024){notice(`檔案過大，請選擇 ${limit} MB 以下的檔案。`,true);return;}
  const valid=mode==="photo"?/\.(jpe?g|png|webp)$/i:/\.(mp4|mov|webm|avi)$/i;
  if(!valid.test(file.name)){notice("檔案格式不支援，請依提示選擇照片或影片。",true);return;}
  state.file=file;state.url=URL.createObjectURL(file);$("dropzone").hidden=true;$("viewer").hidden=false;$("file-name").textContent=file.name;$("photo-preview").hidden=mode!=="photo";video.hidden=mode!=="video";
  if(mode==="photo"){photo.onload=drawOverlay;photo.onerror=()=>{notice("無法開啟照片，請重新選擇有效的圖片。",true);$("start-button").disabled=true;};photo.src=state.url;}
  else{video.srcObject=null;video.src=state.url;video.controls=true;video.onloadedmetadata=()=>{drawOverlay();if(video.duration>300){notice("影片最長 5 分鐘，請裁切後再試。",true);$("start-button").disabled=true;}};video.onerror=()=>notice("瀏覽器無法預覽這個影片格式，仍可嘗試分析；建議轉成 MP4（H.264）。");}
  setBusy(false);$("reset-button").hidden=false;
}

async function api(url,options={}){const response=await fetch(url,options);const json=await response.json().catch(()=>({error:"服務回應異常，請確認本機服務正在執行。"}));if(!response.ok)throw new Error(json.error||"無法完成請求，請稍後再試。");return json;}
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
function createReport(summary){
  state.summary=summary;renderProgress(summary,primaryStep(state.analysis));
  const count=summary.detected_steps.length,missing=STEPS.filter(s=>!summary.detected_steps.includes(s.key)).map(s=>s.name).join("、");
  $("report").hidden=false;$("report-description").textContent=count===7?"七個步驟都在畫面中出現了！你也可以再練習一次，讓每個動作更熟悉。":`這次辨識到 ${count} 個步驟。${missing?`下次可以練習「${missing}」，或調整拍攝角度再試試。`:""}`;
  $("report-steps").innerHTML=STEPS.map(s=>{const done=summary.detected_steps.includes(s.key),seconds=summary.step_seconds_estimate?.[s.key];return `<div class="report-step ${done?"done":""}"><strong>${s.name}</strong><small>${done?(seconds!=null?`約 ${seconds.toFixed(1)} 秒`:`${summary.step_samples[s.key]} 次辨識`):"尚未辨識"}</small></div>`;}).join("");
  $("report-meta").textContent=state.mode==="photo"?"單張照片 · 僅代表當下動作":`${state.mode==="video"?"影片抽樣":"即時攝影機"} · ${summary.duration.toFixed(1)} 秒 · ${summary.samples} 張分析畫面${state.mode==="video"?" · 時間為抽樣估計":""}`;
  $("download-image").hidden=state.mode!=="photo";
  state.report={version:1,mode:state.mode,filename:state.file?.name||null,created_at:new Date().toISOString(),thresholds:thresholds(),summary,timeline:state.mode==="video"?state.timeline:state.samples,note:"辨識紀錄不代表清潔效果、洗手合格或動作持續時間已達標。"};
}
async function startPhoto(){
  if(!state.file)return;clearResults();setBusy(true);status("照片辨識中",true);const version=++state.version;state.abort=new AbortController();
  try{const result=await api(`/api/analyze/photo?${query()}`,{method:"POST",body:state.file,signal:state.abort.signal});if(version!==state.version)return;
    state.samples=[{time:0,analysis:result}];state.summary=summarizeSamples(state.samples,0);renderAnalysis(result);createReport(state.summary);status("照片測試完成");$("inference-label").textContent=`辨識完成 · ${result.inference_seconds.toFixed(2)} 秒`;
    if(!result.steps.length)notice("目前未辨識到七步驟動作。可以換個角度、讓雙手更清楚入鏡，或調低進階設定中的門檻。");
  }catch(error){if(version===state.version&&error.name!=="AbortError"){notice(error.message,true);status("請重試");}}
  finally{if(version===state.version)setBusy(false);}
}
async function startVideo(){
  if(!state.file)return;clearResults();video.pause();setBusy(true);status("影片分析中",true);$("job-progress").hidden=false;$("job-message").textContent="正在上傳至本機服務…";$("progress-bar").value=0;$("job-percent").textContent="0%";
  const version=++state.version;state.abort=new AbortController();let uploadedId=null;
  try{const data=await api(`/api/videos?${query()}&filename=${encodeURIComponent(state.file.name)}`,{method:"POST",body:state.file,signal:state.abort.signal});uploadedId=data.id;
    if(version!==state.version){fetch(`/api/videos/${data.id}`,{method:"DELETE"}).catch(()=>{});return;}state.jobId=data.id;
    while(version===state.version){const job=await api(`/api/videos/${data.id}`,{signal:state.abort.signal});if(version!==state.version)return;
      $("job-message").textContent=job.status==="queued"?"等待模型處理…":`正在分析影片 · 已分析 ${job.samples||0} 張畫面`;$("job-percent").textContent=`${job.progress}%`;$("progress-bar").value=job.progress;
      if(job.status==="error")throw new Error(job.error);if(job.status==="cancelled")throw new Error("影片分析已停止。");
      if(job.status==="done"){state.timeline=job.result.timeline;state.summary=job.result.summary;const sample=state.timeline[0];if(sample)renderAnalysis({...sample.analysis,width:sample.width,height:sample.height});createReport(state.summary);status("影片分析完成");$("job-progress").hidden=true;$("inference-label").textContent="播放影片，可查看對應時間的辨識結果";video.currentTime=0;notice("分析完成。按影片播放鍵查看動作；右側清單顯示整段影片曾辨識到的步驟。");break;}
      await delay(700);
    }
  }catch(error){if(version===state.version&&error.name!=="AbortError"){notice(error.message,true);status("請重試");$("job-progress").hidden=true;}}
  finally{if(version===state.version){setBusy(false);if(uploadedId)fetch(`/api/videos/${uploadedId}`,{method:"DELETE"}).catch(()=>{});state.jobId=null;}}
}
video.addEventListener("timeupdate",()=>{if(state.mode!=="video"||!state.timeline.length)return;const sample=sampleAt(state.timeline,video.currentTime,state.summary.duration);if(sample)renderAnalysis({...sample.analysis,width:sample.width,height:sample.height});else{state.analysis=null;drawOverlay();}});

async function startCamera(){
  clearResults();setBusy(true);status("開啟攝影機中",true);const version=++state.version;
  if(!window.isSecureContext||!navigator.mediaDevices?.getUserMedia){notice("攝影機需要安全連線。請在這台電腦使用 http://localhost:8501，或透過 HTTPS 開啟服務。",true);status("無法開啟攝影機");setBusy(false);return;}
  try{const stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:$("camera-facing").value},width:{ideal:960},height:{ideal:720}},audio:false});
    if(version!==state.version){stream.getTracks().forEach(t=>t.stop());return;}
    state.stream=stream;video.removeAttribute("src");video.srcObject=stream;video.controls=false;video.hidden=false;photo.hidden=true;$("viewer").hidden=false;$("camera-intro").hidden=true;$("file-name").textContent="即時攝影機";$("live-badge").hidden=false;$("reset-button").hidden=false;
    await video.play();if(version!==state.version)return;
    state.started=performance.now();status("練習進行中",true);paintCamera();
    const capture=document.createElement("canvas"),ctx=capture.getContext("2d");
    while(version===state.version&&state.stream){
      if(!stream.active)throw new Error("攝影機已中斷，請重新開啟。");
      if(state.samples.length>=1200||performance.now()-state.started>10*60*1000){notice("本次練習已達 10 分鐘或 1,200 張分析畫面，已結束並保留摘要。");stopActive();return;}
      const begin=performance.now(),scale=Math.min(1,960/video.videoWidth);capture.width=Math.round(video.videoWidth*scale);capture.height=Math.round(video.videoHeight*scale);ctx.drawImage(video,0,0,capture.width,capture.height);
      const blob=await new Promise(resolve=>capture.toBlob(resolve,"image/jpeg",0.82));if(version!==state.version)return;if(!blob)throw new Error("無法擷取攝影機畫面，請重新開啟。");
      state.abort=new AbortController();const result=await api(`/api/analyze/photo?${query()}`,{method:"POST",body:blob,signal:state.abort.signal});if(version!==state.version)return;
      const timestamp=(begin-state.started)/1000;state.samples.push({time:Number(timestamp.toFixed(3)),analysis:result});state.summary=summarizeSamples(state.samples,(performance.now()-state.started)/1000);renderAnalysis(result);$("inference-label").textContent=`練習 ${Math.floor(state.summary.duration)} 秒 · 本次推論 ${result.inference_seconds.toFixed(2)} 秒`;
      await delay(Math.max(50,600-(performance.now()-begin)));
    }
  }catch(error){if(version===state.version&&error.name!=="AbortError"){const message={NotAllowedError:"攝影機權限未開啟。請在瀏覽器允許攝影機權限後，再試一次。",NotFoundError:"找不到可用的攝影機，請確認裝置已連接。",NotReadableError:"攝影機可能正被其他程式使用，請關閉後再試。"}[error.name]||error.message;stopActive();notice(message,true);status("偵測已停止");}}
  finally{if(version===state.version)setBusy(false);}
}
function stopActive(){const wasCamera=state.mode==="camera";const duration=wasCamera&&state.started?(performance.now()-state.started)/1000:0;cancelRequests();setBusy(false);$("job-progress").hidden=true;
  if(wasCamera&&state.samples.length){createReport(summarizeSamples(state.samples,duration));status("本次練習已結束");$("viewer").hidden=true;$("camera-intro").hidden=false;$("inference-label").textContent="攝影機已關閉";}
  else{status("已停止");if(wasCamera){$("viewer").hidden=true;$("camera-intro").hidden=false;}}
}
$("stop-button").addEventListener("click",stopActive);
$("start-button").addEventListener("click",()=>{if(state.mode==="photo")startPhoto();else if(state.mode==="video")startVideo();else startCamera();});
for(const key of ["steps","hands","water"]){$(`${key}-threshold`).addEventListener("input",()=>{$(`${key}-output`).value=Number($(`${key}-threshold`).value).toFixed(2);cancelRequests();setBusy(false);clearResults();if(state.mode==="camera"){$("viewer").hidden=true;$("camera-intro").hidden=false;}notice("設定已更新，請重新開始測試。");});}
function download(blob,name){const url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
$("download-report").addEventListener("click",()=>{if(state.report)download(new Blob([JSON.stringify(state.report,null,2)],{type:"application/json;charset=utf-8"}),"washwell-report.json");});
$("download-image").addEventListener("click",()=>{if(!photo.naturalWidth||!state.analysis)return;const output=document.createElement("canvas");output.width=photo.naturalWidth;output.height=photo.naturalHeight;const ctx=output.getContext("2d");ctx.drawImage(photo,0,0);paintBoxes(ctx,output.width,output.height,state.analysis);output.toBlob(blob=>{if(blob)download(blob,"washwell-photo.png");});});
window.addEventListener("pagehide",cancelRequests);
document.addEventListener("visibilitychange",()=>{if(document.hidden&&state.mode==="camera"&&state.busy){stopActive();notice("頁面已切至背景，攝影機偵測已停止。按開啟攝影機可開始新練習。");}});
changeMode("photo");
