/* Health Dashboard Community — dashboard logic.
   Data: JSON files in data/ built by tools/build_health_data.py (or the
   bundled sample data). Optional datasets (waist, glucose, stress,
   Health Connect, scores) may be absent/empty; their sections hide. */
let DAILY=[], WEIGHT=[], WAIST=[], EXERCISE=[], GLUCOSE=[], STRESS=[], HC=null, META=null;
let CONFIG={displayName:"", weightUnit:"lb", waistUnit:"in", baseline:{enabled:false}};
let charts={};
let period={days:90, start:null, end:null, label:"90D"};
let MAX_DATE=null;
const wUnit=()=>CONFIG.weightUnit==="kg"?"kg":"lb";
const wVal=w=>w==null?null:(wUnit()==="kg"?w.kg:w.lb);
const $=id=>document.getElementById(id);
const isDark=()=>document.documentElement.getAttribute("data-theme")==="dark";
const gridColor=()=>isDark()?"rgba(255,255,255,.08)":"rgba(0,0,0,.08)";
const tickColor=()=>isDark()?"#9fb0c0":"#66788a";

function fmtMin(m){ if(m==null) return "—"; m=Math.round(m); return Math.floor(m/60)+"h "+String(m%60).padStart(2,"0")+"m"; }
function fmtNum(v,d=0){ return v==null?"—":Number(v).toLocaleString("en-US",{minimumFractionDigits:d,maximumFractionDigits:d}); }
function statsOf(vals){
  const v=vals.filter(x=>x!=null&&!isNaN(x));
  if(!v.length) return {n:0,mean:null,median:null,min:null,max:null};
  const s=[...v].sort((a,b)=>a-b);
  const mean=v.reduce((a,b)=>a+b,0)/v.length;
  const med=s.length%2?s[(s.length-1)/2]:(s[s.length/2-1]+s[s.length/2])/2;
  return {n:v.length,mean,median:med,min:s[0],max:s[s.length-1]};
}
function statLine(s,fmt,unit){
  if(!s.n) return "No data in this period.";
  const f=x=>fmt?fmt(x):fmtNum(x);
  return `<b>${f(s.mean)}</b>${unit||""} avg · median ${f(s.median)}${unit||""} · range ${f(s.min)}–${f(s.max)}${unit||""} · <b>${s.n}</b> days with data`;
}
function inPeriod(d){ return (!period.start||d>=period.start)&&(!period.end||d<=period.end); }
function filteredDaily(){ return DAILY.filter(r=>inPeriod(r.date)); }
function rollingAvg(arr,win){
  const out=[]; let sum=0; const q=[];
  for(let i=0;i<arr.length;i++){ const v=arr[i]; q.push(v); if(v!=null) sum+=v;
    if(q.length>win){ const old=q.shift(); if(old!=null) sum-=old; }
    const n=q.filter(x=>x!=null).length;
    out.push(n?sum/n:null); }
  return out;
}
// Weekly aggregation for long periods so charts stay readable
function maybeWeekly(rows){
  const span=(new Date(period.end)-new Date(period.start))/864e5;
  if(span<=400) return {rows, label:r=>r.date};
  const by={};
  rows.forEach(r=>{ const d=new Date(r.date+"T00:00:00"); const wk=new Date(d); wk.setDate(d.getDate()-((d.getDay()+6)%7));
    const k=wk.toISOString().slice(0,10); (by[k]=by[k]||[]).push(r); });
  const keys=Object.keys(by).sort();
  const agg=keys.map(k=>{
    const rs=by[k]; const o={date:k};
    ["hr_mean","hr_night_mean","shr_average","shrv_average","spo2_mean","resp_rate_mean","skin_temp_mean","vitality_total","sleep_score","sleep_efficiency","sleep_light_min","sleep_rem_min","sleep_awake_min","sleep_light_stage_min","sleep_deep_min","sleep_rem_stage_min","heart_health_sleep_score","heart_health_exercise_score","heart_health_bmi_score"].forEach(c=>{
      const s=statsOf(rs.map(r=>r[c])); o[c]=s.mean; });
    ["sleep_minutes","steps_max","distance_m","calories_active","floors"].forEach(c=>{
      const s=statsOf(rs.map(r=>r[c])); o[c]=c==="sleep_minutes"?s.mean:s.mean; });
    o._n=rs.length; return o; });
  return {rows:agg, weekly:true};
}
function baseOpts(yLabel){
  return {responsive:true,maintainAspectRatio:false,
    interaction:{mode:"index",intersect:false},
    plugins:{legend:{labels:{color:tickColor(),boxWidth:12,font:{size:11}}},
      tooltip:{backgroundColor:isDark()?"#232e3a":"#1c2530"}},
    scales:{x:{ticks:{color:tickColor(),maxTicksLimit:10},grid:{color:gridColor()}},
      y:{ticks:{color:tickColor()},grid:{color:gridColor()},title:{display:!!yLabel,text:yLabel||"",color:tickColor()}}}};
}
function lineChart(id,datasets,labels,yLabel,extra){
  if(charts[id]) charts[id].destroy();
  const ctx=$(id).getContext("2d");
  charts[id]=new Chart(ctx,{type:"line",
    data:{labels,datasets:datasets.map(d=>({...d,borderWidth:2,pointRadius:0,pointHoverRadius:4,spanGaps:true,tension:.25}))},
    options:{...baseOpts(yLabel),...(extra||{})}});
}
function barChart(id,datasets,labels,yLabel,stacked){
  if(charts[id]) charts[id].destroy();
  const ctx=$(id).getContext("2d");
  charts[id]=new Chart(ctx,{type:"bar",
    data:{labels,datasets:datasets.map(d=>({...d,borderWidth:0,borderRadius:2}))},
    options:{...baseOpts(yLabel),scales:{...baseOpts(yLabel).scales,
      x:{...baseOpts(yLabel).scales.x,stacked:!!stacked},y:{...baseOpts(yLabel).scales.y,stacked:!!stacked}}}});
}
function kpi(label,value,unit,sub,subId){
  return `<div class="kpi"><div class="label">${label}</div><div class="value">${value} <small>${unit||""}</small></div><div class="sub">${sub||""}</div></div>`;
}

function render(){
  const rows=filteredDaily();
  const agg=maybeWeekly(rows);
  const labels=agg.rows.map(r=>r.date);
  const wk=agg.weekly?" (weekly avg)":"";
  // ---------- KPIs ----------
  const shr=statsOf(rows.map(r=>r.shr_average));
  const hr=statsOf(rows.map(r=>r.hr_mean));
  const slp=statsOf(rows.map(r=>r.sleep_minutes));
  const stp=statsOf(rows.map(r=>r.steps_max));
  const spo=statsOf(rows.map(r=>r.spo2_mean));
  const hrv=statsOf(rows.map(r=>r.shrv_average));
  const cal=statsOf(rows.map(r=>r.calories_active));
  const flr=statsOf(rows.map(r=>r.floors));
  const wInPeriod=WEIGHT.filter(w=>inPeriod(w.date));
  const latestW=wInPeriod.length?wInPeriod[wInPeriod.length-1]:null;
  $("kpis").innerHTML =
    kpi("Resting HR (sleeping)", shr.mean==null?"—":shr.mean.toFixed(1), "bpm", `${shr.n} days · median ${shr.median==null?"—":shr.median.toFixed(0)} · ${shr.min==null?"—":shr.min}–${shr.max==null?"—":shr.max}`) +
    kpi("All-day HR", hr.mean==null?"—":hr.mean.toFixed(1), "bpm", `${hr.n} days · median ${hr.median==null?"—":hr.median.toFixed(1)} · ${hr.min==null?"—":hr.min}–${hr.max==null?"—":hr.max}`) +
    kpi("Sleep / night", slp.mean==null?"—":fmtMin(slp.mean), "", `${slp.n} nights · median ${fmtMin(slp.median)} · ${fmtMin(slp.min)}–${fmtMin(slp.max)}`) +
    kpi("Steps / day", stp.mean==null?"—":fmtNum(Math.round(stp.mean)), "", `${stp.n} days · median ${fmtNum(Math.round(stp.median||0))} · max ${fmtNum(stp.max||0)}`) +
    kpi("Weight (latest in period)", latestW?wVal(latestW).toFixed(1):"—", wUnit(), latestW?`${latestW.date} · ${latestW.kg} kg · BMI ${latestW.bmi==null?"—":latestW.bmi} · ${wInPeriod.length} weigh-in(s) in period`:"No weigh-ins in this period") +
    kpi("SpO₂", spo.mean==null?"—":spo.mean.toFixed(1), "%", `${spo.n} days · median ${spo.median==null?"—":spo.median.toFixed(0)}% · ${spo.min==null?"—":spo.min}–${spo.max==null?"—":spo.max}%`) +
    kpi("HRV", hrv.mean==null?"—":hrv.mean.toFixed(1), "ms", `${hrv.n} days · median ${hrv.median==null?"—":hrv.median.toFixed(0)} · ${hrv.min==null?"—":hrv.min}–${hrv.max==null?"—":hrv.max}`) +
    kpi("Active calories / day", cal.mean==null?"—":fmtNum(Math.round(cal.mean)), "kcal", `${cal.n} days · median ${fmtNum(Math.round(cal.median||0))}`) +
    kpi("Floors / day", flr.mean==null?"—":flr.mean.toFixed(1), "", `${flr.n} days · median ${flr.median==null?"—":flr.median.toFixed(0)} · max ${flr.max==null?"—":flr.max}`);
  // ---------- HR ----------
  $("hrStats").innerHTML = "Resting (sleeping) HR: "+statLine(shr,x=>x.toFixed(1)," bpm")+"<br>All-day HR: "+statLine(hr,x=>x.toFixed(1)," bpm")+"<br>Raw night 02:00–05:00 (biased, reference only): "+statLine(statsOf(rows.map(r=>r.hr_night_mean)),x=>x.toFixed(1)," bpm");
  lineChart("hrChart",[
    {label:"Resting HR (sleeping, vitals.daily)",data:agg.rows.map(r=>r.shr_average),borderColor:"#0b7a6e",backgroundColor:"rgba(11,122,110,.08)",fill:true},
    {label:"All-day mean HR",data:agg.rows.map(r=>r.hr_mean),borderColor:"#2f80ed",backgroundColor:"transparent"},
    {label:"Night 02:00–05:00 raw (biased)",data:agg.rows.map(r=>r.hr_night_mean),borderColor:"#b45309",backgroundColor:"transparent",borderDash:[5,4]}
  ],labels,"bpm"+wk);
  // ---------- Sleep ----------
  const sc=statsOf(rows.map(r=>r.sleep_score));
  const eff=statsOf(rows.map(r=>r.sleep_efficiency));
  $("sleepStats").innerHTML = "Duration: "+statLine(slp,x=>fmtMin(x))+"<br>Sleep score: "+statLine(sc,x=>x.toFixed(1))+"<br>Efficiency: "+statLine(eff,x=>x.toFixed(1)," %");
  if(charts.sleepChart) charts.sleepChart.destroy();
  charts.sleepChart=new Chart($("sleepChart"),{type:"bar",
    data:{labels,datasets:[
      {label:"Sleep (min)",data:agg.rows.map(r=>r.sleep_minutes),backgroundColor:"rgba(47,128,237,.55)",borderRadius:3,yAxisID:"y"},
      {label:"Sleep score",data:agg.rows.map(r=>r.sleep_score),type:"line",borderColor:"#0b7a6e",backgroundColor:"transparent",borderWidth:2,pointRadius:0,spanGaps:true,tension:.25,yAxisID:"y1"}]},
    options:{responsive:true,maintainAspectRatio:false,interaction:{mode:"index",intersect:false},
      plugins:{legend:{labels:{color:tickColor(),boxWidth:12,font:{size:11}}},tooltip:{backgroundColor:isDark()?"#232e3a":"#1c2530"}},
      scales:{x:{ticks:{color:tickColor(),maxTicksLimit:10},grid:{color:gridColor()}},
        y:{ticks:{color:tickColor()},grid:{color:gridColor()},title:{display:true,text:"minutes"+wk,color:tickColor()}},
        y1:{position:"right",min:0,max:100,ticks:{color:tickColor()},grid:{drawOnChartArea:false},title:{display:true,text:"score",color:tickColor()}}}}});
  // ---------- Sleep stages ----------
  const hasStages=rows.some(r=>r.sleep_light_stage_min!=null);
  const stageNote=META&&META.methods?META.methods.sleep_stages:"";
  $("stageDesc").textContent = hasStages
    ? "Minutes per night by stage. "+stageNote
    : "Stage breakdown unavailable for this period. "+stageNote;
  if(charts.stageChart) charts.stageChart.destroy();
  if(hasStages){
    barChart("stageChart",[
      {label:"Light",data:agg.rows.map(r=>r.sleep_light_stage_min),backgroundColor:"rgba(47,128,237,.6)"},
      {label:"Deep",data:agg.rows.map(r=>r.sleep_deep_min),backgroundColor:"rgba(11,122,110,.75)"},
      {label:"REM",data:agg.rows.map(r=>r.sleep_rem_stage_min),backgroundColor:"rgba(139,92,246,.65)"},
      {label:"Awake",data:agg.rows.map(r=>r.sleep_awake_min),backgroundColor:"rgba(180,83,9,.55)"}
    ],labels,"minutes"+wk,false);
  } else { const c=$("stageChart").getContext("2d"); c.clearRect(0,0,600,200); }
  // ---------- Steps / calories / floors ----------
  $("stepsStats").innerHTML = statLine(stp,x=>fmtNum(Math.round(x)))+" steps/day";
  const stepAvg=rollingAvg(agg.rows.map(r=>r.steps_max),7);
  if(charts.stepsChart) charts.stepsChart.destroy();
  charts.stepsChart=new Chart($("stepsChart"),{type:"bar",
    data:{labels,datasets:[
      {label:"Steps",data:agg.rows.map(r=>r.steps_max),backgroundColor:"rgba(11,122,110,.5)",borderRadius:2},
      {label:"7-day avg",data:stepAvg,type:"line",borderColor:"#b45309",backgroundColor:"transparent",borderWidth:2,pointRadius:0,spanGaps:true,tension:.25}]},
    options:{...baseOpts("steps"+wk)}});
  $("calStats").innerHTML = statLine(cal,x=>fmtNum(Math.round(x))," kcal");
  barChart("calChart",[{label:"Active calories",data:agg.rows.map(r=>r.calories_active),backgroundColor:"rgba(47,128,237,.55)"}],labels,"kcal"+wk);
  $("floorStats").innerHTML = statLine(flr,x=>x.toFixed(1)," floors");
  barChart("floorChart",[{label:"Floors",data:agg.rows.map(r=>r.floors),backgroundColor:"rgba(139,92,246,.55)"}],labels,"floors"+wk);
  // ---------- Weight ----------
  const wRows=wInPeriod;
  const wStats=statsOf(wRows.map(w=>wVal(w)));
  const latestOverall=WEIGHT.length?WEIGHT[WEIGHT.length-1]:null;
  $("weightStats").innerHTML = wRows.length
    ? `Latest in period: <b>${wVal(wRows[wRows.length-1]).toFixed(1)} ${wUnit()}</b> (${wRows[wRows.length-1].date}) · mean ${wStats.mean.toFixed(1)} ${wUnit()} · range ${wStats.min.toFixed(1)}–${wStats.max.toFixed(1)} ${wUnit()} · <b>${wRows.length}</b> weigh-in(s)`
    : (latestOverall?`No weigh-ins in this period. Latest overall: ${wVal(latestOverall).toFixed(1)} ${wUnit()} on ${latestOverall.date}.`:"No weigh-ins in the data.");
  const flags=(META&&META.implausible_flagged)||[];
  $("weightFlag").classList.toggle("hidden",!flags.length);
  $("weightFlag").innerHTML = flags.length?"⚠️ <b>Flagged in the data:</b><ul class='tight'>"+flags.map(f=>`<li>${f}</li>`).join("")+"</ul>":"";
  if(charts.weightChart) charts.weightChart.destroy();
  charts.weightChart=new Chart($("weightChart"),{type:"line",
    data:{labels:wRows.map(w=>w.date),datasets:[{label:"Weight ("+wUnit()+")",data:wRows.map(w=>wVal(w)),borderColor:"#0b7a6e",backgroundColor:"rgba(11,122,110,.12)",fill:true,borderWidth:2,pointRadius:4,pointHoverRadius:6,spanGaps:false,tension:.2}]},
    options:{...baseOpts(wUnit()),plugins:{...baseOpts().plugins,tooltip:{...baseOpts().plugins.tooltip,callbacks:{afterLabel:c=>{const w=wRows[c.dataIndex]; return w?`BMI ${w.bmi==null?"—":w.bmi} · ${w.kg} kg`:"";}}}}}});
  // ---------- Waist (all measurements; not period-filtered) ----------
  const waistRows=WAIST||[];
  const hasWaist=waistRows.length>0;
  $("waistSection").classList.toggle("hidden",!hasWaist);
  if(hasWaist){
    const firstW=waistRows[0], lastW=waistRows[waistRows.length-1];
    const useCm=CONFIG.waistUnit==="cm";
    const wv=w=>useCm?w.cm:w.inches, wu=useCm?"cm":"in";
    const delta=wv(lastW)-wv(firstW);
    $("waistStats").innerHTML = `Latest: <b>${wv(lastW).toFixed(1)} ${wu}</b> (${useCm?lastW.inches.toFixed(1)+" in":lastW.cm.toFixed(1)+" cm"}, ${lastW.date})` +
      (waistRows.length>1?` · change since ${firstW.date}: <b>${delta>0?"+":""}${delta.toFixed(1)} ${wu}</b>`:"") +
      ` · <b>${waistRows.length}</b> measurement(s)`;
  } else {
    $("waistStats").innerHTML = "";
  }
  if(charts.waistChart) charts.waistChart.destroy();
  if(hasWaist){
    charts.waistChart=new Chart($("waistChart"),{type:"line",
      data:{labels:waistRows.map(w=>w.date),datasets:[{label:"Waist ("+(CONFIG.waistUnit==="cm"?"cm":"in")+")",data:waistRows.map(w=>CONFIG.waistUnit==="cm"?w.cm:w.inches),borderColor:"#8b5cf6",backgroundColor:"rgba(139,92,246,.12)",fill:true,borderWidth:2,pointRadius:4,pointHoverRadius:6,spanGaps:false,tension:.2}]},
      options:{...baseOpts(CONFIG.waistUnit==="cm"?"cm":"inches"),plugins:{...baseOpts().plugins,tooltip:{...baseOpts().plugins.tooltip,callbacks:{afterLabel:c=>{const w=waistRows[c.dataIndex]; return w?`${w.cm.toFixed(1)} cm`:"";}}}}}});
  }
  // ---------- SpO2 / HRV / resp / temp ----------
  $("spo2Stats").innerHTML = statLine(spo,x=>x.toFixed(1)," %");
  lineChart("spo2Chart",[{label:"SpO₂ mean",data:agg.rows.map(r=>r.spo2_mean),borderColor:"#2f80ed",backgroundColor:"rgba(47,128,237,.08)",fill:true}],labels,"%"+wk,{scales:{...baseOpts().scales,y:{...baseOpts().scales.y,min:85,max:100}}});
  $("hrvStats").innerHTML = statLine(hrv,x=>x.toFixed(1)," ms")+"";
  lineChart("hrvChart",[{label:"HRV (shrv)",data:agg.rows.map(r=>r.shrv_average),borderColor:"#0b7a6e",backgroundColor:"rgba(11,122,110,.08)",fill:true}],labels,"ms"+wk);
  const resp=statsOf(rows.map(r=>r.resp_rate_mean));
  $("respStats").innerHTML = statLine(resp,x=>x.toFixed(1)," /min");
  lineChart("respChart",[{label:"Respiratory rate",data:agg.rows.map(r=>r.resp_rate_mean),borderColor:"#8b5cf6",backgroundColor:"rgba(139,92,246,.08)",fill:true}],labels,"/min"+wk);
  const tmp=statsOf(rows.map(r=>r.skin_temp_mean));
  $("tempStats").innerHTML = statLine(tmp,x=>x.toFixed(1)," °C");
  lineChart("tempChart",[{label:"Skin temp (sleep)",data:agg.rows.map(r=>r.skin_temp_mean),borderColor:"#b45309",backgroundColor:"rgba(180,83,9,.08)",fill:true}],labels,"°C"+wk);
  // ---------- Scores ----------
  const vit=statsOf(rows.map(r=>r.vitality_total));
  const hhs=statsOf(rows.map(r=>r.heart_health_sleep_score));
  const hhe=statsOf(rows.map(r=>r.heart_health_exercise_score));
  const hhb=statsOf(rows.map(r=>r.heart_health_bmi_score));
  $("scoreStats").innerHTML = `Vitality: ${statLine(vit,x=>x.toFixed(1))}<br>Heart-health sleep sub-score: ${statLine(hhs,x=>x.toFixed(0))} · exercise sub-score: ${statLine(hhe,x=>x.toFixed(0))} (of 20) · BMI sub-score: ${statLine(hhb,x=>x.toFixed(0))}`;
  lineChart("vitalityChart",[{label:"Vitality total",data:agg.rows.map(r=>r.vitality_total),borderColor:"#0b7a6e",backgroundColor:"rgba(11,122,110,.08)",fill:true}],labels,"score"+wk);
  lineChart("hhChart",[
    {label:"Sleep score",data:agg.rows.map(r=>r.heart_health_sleep_score),borderColor:"#2f80ed",backgroundColor:"transparent"},
    {label:"Exercise score (/20)",data:agg.rows.map(r=>r.heart_health_exercise_score),borderColor:"#b45309",backgroundColor:"transparent"},
    {label:"BMI score",data:agg.rows.map(r=>r.heart_health_bmi_score),borderColor:"#8b5cf6",backgroundColor:"transparent"}
  ],labels,"score"+wk);
  const tlRows=rows.filter(r=>r.training_load_acute!=null);
  const tlNonzero=tlRows.filter(r=>r.training_load_acute>0||r.training_load_chronic>0).length;
  const scoreNotes=[];
  if(tlRows.length&&!tlNonzero) scoreNotes.push("Training load values are <b>0.0 on every row</b> in this export, so no training-load chart is shown — the data simply isn't there.");
  if(!vit.n&&!hhs.n&&!hhe.n&&!hhb.n) scoreNotes.push("No vitality or heart-health scores in this period — your export may not contain them.");
  $("scoreNote").classList.toggle("hidden",!scoreNotes.length);
  $("scoreNote").innerHTML=scoreNotes.join("<br>");
  // ---------- Exercise table ----------
  const exIn=EXERCISE.filter(e=>inPeriod(e.date));
  const exDur=exIn.reduce((a,e)=>a+(e.duration_min||0),0);
  const exDist=exIn.reduce((a,e)=>a+(e.distance_m||0),0);
  const exCal=exIn.reduce((a,e)=>a+(e.calories||0),0);
  const exByType={}; exIn.forEach(e=>{exByType[e.type_label]=(exByType[e.type_label]||0)+1;});
  $("exStats").innerHTML = exIn.length
    ? `<b>${exIn.length}</b> sessions · <b>${fmtMin(exDur)}</b> total · <b>${fmtNum(Math.round(exDist))} m</b> · <b>${fmtNum(Math.round(exCal))} kcal</b> · ${Object.entries(exByType).map(([k,v])=>k+": "+v).join(" · ")}`
    : "No exercise sessions logged in this period.";
  const recent=[...exIn].reverse().slice(0,15);
  $("exTable").querySelector("tbody").innerHTML = recent.map(e=>
    `<tr><td>${e.date}</td><td>${e.type_label}${e.type_code!=="1001"?` <span class="note">(${e.type_code})</span>`:""}</td><td class="num">${e.duration_min==null?"—":fmtMin(e.duration_min)}</td><td class="num">${e.distance_m==null?"—":fmtNum(e.distance_m)+" m"}</td><td class="num">${e.calories==null?"—":fmtNum(e.calories)}</td><td class="num">${e.mean_hr==null?"—":e.mean_hr}</td></tr>`).join("")
    || `<tr><td colspan="6" class="note">No sessions in this period.</td></tr>`;
  // ---------- Glucose / stress ----------
  $("glucoseSection").classList.toggle("hidden",!GLUCOSE.length);
  $("stressSection").classList.toggle("hidden",!STRESS.length);
  const gIn=GLUCOSE.filter(g=>inPeriod(g.date));
  const gVals=statsOf(gIn.map(g=>g.mmol_l));
  $("gluStats").innerHTML = gIn.length
    ? `${statLine(gVals,x=>x.toFixed(1)," mmol/L")} · ${fmtNum(Math.round((gVals.mean||0)*18.018))} mg/dL mean · <b>${gIn.length}</b> readings, ${gIn[0].date} – ${gIn[gIn.length-1].date}`
    : "No glucose readings in this period.";
  if(charts.gluChart) charts.gluChart.destroy();
  charts.gluChart=new Chart($("gluChart"),{type:"line",
    data:{labels:gIn.map(g=>g.datetime.slice(0,16)),datasets:[{label:"Glucose (mmol/L)",data:gIn.map(g=>g.mmol_l),borderColor:"#2f80ed",backgroundColor:"rgba(47,128,237,.12)",fill:true,borderWidth:2,pointRadius:4,spanGaps:true,tension:.2}]},
    options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{labels:{color:tickColor()}},tooltip:{backgroundColor:isDark()?"#232e3a":"#1c2530",callbacks:{label:c=>`${c.raw} mmol/L (${gIn[c.dataIndex].mg_dl} mg/dL)`}}},
      scales:{x:{ticks:{color:tickColor(),maxTicksLimit:8},grid:{color:gridColor()}},y:{ticks:{color:tickColor()},grid:{color:gridColor()},title:{display:true,text:"mmol/L",color:tickColor()}}}}});
  const sIn=STRESS.filter(s=>inPeriod(s.date));
  const sVals=statsOf(sIn.map(s=>s.score));
  $("stressStats").innerHTML = sIn.length
    ? `${statLine(sVals,x=>x.toFixed(1))} · <b>${sIn.length}</b> readings, ${sIn[0].date} – ${sIn[sIn.length-1].date}`
    : "No stress readings in this period.";
  if(charts.stressChart) charts.stressChart.destroy();
  charts.stressChart=new Chart($("stressChart"),{type:"line",
    data:{labels:sIn.map(s=>s.datetime.slice(0,10)),datasets:[{label:"Stress score",data:sIn.map(s=>s.score),borderColor:"#b45309",backgroundColor:"rgba(180,83,9,.12)",fill:true,borderWidth:2,pointRadius:4,spanGaps:true,tension:.2}]},
    options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{labels:{color:tickColor()}},tooltip:{backgroundColor:isDark()?"#232e3a":"#1c2530"}},
      scales:{x:{ticks:{color:tickColor(),maxTicksLimit:8},grid:{color:gridColor()}},y:{min:0,max:100,ticks:{color:tickColor()},grid:{color:gridColor()},title:{display:true,text:"score (0–100)",color:tickColor()}}}}});
  // ---------- Health Connect ----------
  const hcRows=HC?HC.daily:[];
  $("hcSection").classList.toggle("hidden",!(hcRows.length||(HC&&HC.sleep_sessions&&HC.sleep_sessions.length)));
  if(HC&&HC.coverage) $("hcDesc").innerHTML="Data from Android Health Connect ("+HC.coverage+"). These numbers are <b>not merged</b> into the Samsung export series above — they are a different feed and may disagree with it.";
  const hcCav=(HC&&HC.caveats)||[];
  $("hcCaveats").classList.toggle("hidden",!hcCav.length);
  $("hcCaveats").innerHTML = hcCav.length?"<b>Read before trusting these numbers:</b><ul class='tight'>"+hcCav.map(c=>`<li>${c}</li>`).join("")+"</ul>":"";
  $("hcTable").querySelector("tbody").innerHTML = hcRows.map(r=>
    `<tr><td>${r.date}</td><td class="num">${r.hr_average_bpm==null?"—":r.hr_average_bpm.toFixed(1)}</td><td class="num">${r.hr_max_bpm==null?"—":r.hr_max_bpm.toFixed(0)}</td><td class="num">${r.step_count==null?"—":fmtNum(Math.round(r.step_count))}</td><td class="num">${r.distance_walking_running_meters==null?"—":fmtNum(Math.round(r.distance_walking_running_meters))+" m"}</td><td class="num">${r.basal_energy_burned_kcal==null?"—":fmtNum(Math.round(r.basal_energy_burned_kcal))}</td><td class="num">${r.active_energy_burned_kcal==null?"—":fmtNum(Math.round(r.active_energy_burned_kcal),1)}</td><td class="num">${r.total_energy_burned_kcal==null?"—":fmtNum(Math.round(r.total_energy_burned_kcal))}</td></tr>`).join("");
  const hs=HC&&HC.sleep_sessions&&HC.sleep_sessions.length?HC.sleep_sessions[HC.sleep_sessions.length-1]:null;
  $("hcSleep").innerHTML = hs
    ? `Latest sleep session: <b>${hs.start_datetime?hs.start_datetime+" – "+hs.end_datetime:(hs.date||"")}</b>`+
      (hs.sleep_in_bed_duration_sec!=null?` · in bed ${fmtMin(hs.sleep_in_bed_duration_sec/60)}`:"")+
      (hs.sleep_core_duration_sec!=null?` · core ${fmtMin(hs.sleep_core_duration_sec/60)}`:"")+
      (hs.sleep_deep_duration_sec!=null?` · deep ${fmtMin(hs.sleep_deep_duration_sec/60)}`:"")+
      (hs.sleep_rem_duration_sec!=null?` · REM ${fmtMin(hs.sleep_rem_duration_sec/60)}`:"")+
      (hs.sleep_awake_duration_sec!=null?` · awake ${fmtMin(hs.sleep_awake_duration_sec/60)}`:"")+"."
    : "";
  // ---------- Footer ----------
  if(META){
    const bits=[];
    if(META.sample_data) bits.push("<b>Sample data</b> — generated demo data, not real health records.");
    if(META.export_date) bits.push(`Source: Samsung Health export <b>${META.export_date}</b>.`);
    if(META.coverage) bits.push(META.coverage+".");
    if(META.generated) bits.push(`Data generated ${META.generated}.`);
    bits.push("Watch data are consumer-device estimates, <b>not clinical measurements</b>.");
    bits.push("Serve this page on your home LAN only — do not expose it publicly; it contains personal health data.");
    bits.push("Rebuild data after a new export: <code>python3 tools/build_health_data.py --export &lt;export.zip&gt;</code> (see README).");
    $("footer").innerHTML=bits.join(" ");
  }
}

function renderBaseline(){
  const b=CONFIG.baseline||{};
  const panel=$("baselinePanel");
  if(!b.enabled||!b.date){ panel.classList.add("hidden"); return; }
  // 90 days ending on the baseline date (or the last data day before it)
  const end=b.date;
  const startD=new Date(end+"T00:00:00"); startD.setDate(startD.getDate()-89);
  const start=startD.toISOString().slice(0,10);
  const rows=DAILY.filter(r=>r.date>=start&&r.date<=end);
  const shr=statsOf(rows.map(r=>r.shr_average));
  const hr=statsOf(rows.map(r=>r.hr_mean));
  const slp=statsOf(rows.map(r=>r.sleep_minutes));
  const stp=statsOf(rows.map(r=>r.steps_max));
  const wBefore=WEIGHT.filter(w=>w.date<=end);
  const lw=wBefore.length?wBefore[wBefore.length-1]:null;
  const items=[];
  if(shr.mean!=null) items.push(`<span>Resting HR <b>${shr.mean.toFixed(1)}</b> bpm</span>`);
  if(hr.mean!=null) items.push(`<span>All-day HR <b>${hr.mean.toFixed(1)}</b> bpm (90d)</span>`);
  if(slp.mean!=null) items.push(`<span>Sleep <b>${fmtMin(slp.mean)}</b>/night (90d)</span>`);
  if(stp.mean!=null) items.push(`<span>Steps <b>~${fmtNum(Math.round(stp.mean))}</b>/day (90d)</span>`);
  if(lw) items.push(`<span>Weight <b>${wVal(lw).toFixed(1)} ${wUnit()}</b> <span class="note">${lw.date}</span></span>`);
  $("baselineTitle").textContent=b.label||"Baseline";
  $("baselineDate").textContent=b.date;
  $("baselineGrid").innerHTML=items.join("")||"<span>No data in the 90 days before the baseline date.</span>";
  $("baselineNote").textContent=b.note||"Averages over the 90 days ending on the baseline date. Compare future data against these numbers.";
  panel.classList.remove("hidden");
}
function renderGaps(){
  const items=[];
  const has=(rows,col)=>rows.some(r=>r[col]!=null);
  if(!has(DAILY,"shr_average")) items.push("<b>Resting (sleeping) HR:</b> no vitals.daily data in this export — the resting-HR series will be empty.");
  if(!has(DAILY,"sleep_light_stage_min")) items.push("<b>Sleep stages:</b> no validated stage breakdown in this export.");
  if(!WEIGHT.length) items.push("<b>Weight:</b> no weigh-ins in this export.");
  else items.push(`<b>Weight:</b> ${WEIGHT.length} weigh-in(s), ${WEIGHT[0].date} – ${WEIGHT[WEIGHT.length-1].date}. Sparse weigh-ins can't show short-term trends.`);
  if(!GLUCOSE.length) items.push("<b>Blood glucose:</b> no readings in this export.");
  if(!STRESS.length) items.push("<b>Stress:</b> no readings in this export.");
  if(!has(DAILY,"vitality_total")) items.push("<b>Vitality score:</b> not present in this export.");
  if(!has(DAILY,"heart_health_sleep_score")) items.push("<b>Heart-health scores:</b> not present in this export.");
  if(!HC||!(HC.daily||[]).length) items.push("<b>Health Connect:</b> no snapshot supplied (optional — see README).");
  items.push("<b>Blood pressure:</b> shown only if your export contains it; many Samsung Health exports have none.");
  const warns=(META&&META.warnings)||[];
  warns.forEach(w=>items.push(w));
  $("gapsList").innerHTML=items.map(i=>`<li>${i}</li>`).join("");
}
function setPeriod(days,label){
  period.days=days; period.label=label;
  const end=new Date(MAX_DATE+"T00:00:00");
  if(days==="all"){ period.start=DAILY.length?DAILY[0].date:MAX_DATE; period.end=MAX_DATE; }
  else { const s=new Date(end); s.setDate(end.getDate()-(days-1)); period.start=s.toISOString().slice(0,10); period.end=MAX_DATE; }
  $("startDate").value=period.start; $("endDate").value=period.end;
  document.querySelectorAll(".period-btn").forEach(b=>b.classList.toggle("active",b.dataset.days===String(days)));
  render();
}
document.querySelectorAll(".period-btn").forEach(b=>b.addEventListener("click",()=>{
  const d=b.dataset.days; setPeriod(d==="all"?"all":parseInt(d,10),b.textContent);
}));
$("applyCustom").addEventListener("click",()=>{
  const s=$("startDate").value, e=$("endDate").value;
  if(!s||!e||s>e){ alert("Pick a valid start and end date (start ≤ end)."); return; }
  period.start=s; period.end=e; period.days="custom"; period.label=s+" – "+e;
  document.querySelectorAll(".period-btn").forEach(b=>b.classList.remove("active"));
  render();
});
$("themeToggle").addEventListener("click",()=>{
  const cur=document.documentElement.getAttribute("data-theme");
  const next=cur==="dark"?"light":"dark";
  document.documentElement.setAttribute("data-theme",next);
  $("themeToggle").textContent=next==="dark"?"☀️ Light":"🌙 Dark";
  try{ localStorage.setItem("health-theme",next); }catch(e){}
  render();
});
try{ const saved=localStorage.getItem("health-theme"); if(saved){ document.documentElement.setAttribute("data-theme",saved); $("themeToggle").textContent=saved==="dark"?"☀️ Light":"🌙 Dark"; } }catch(e){}

async function loadAll(){
  const opt=(u,fallback)=>fetch(u).then(r=>r.ok?r.json():fallback).catch(()=>fallback);
  const [config,daily,weight,waist,exercise,glucose,stress,hc,meta]=await Promise.all([
    opt("config.json",{}),
    fetch("data/daily.json").then(r=>{ if(!r.ok) throw new Error("data/daily.json → "+r.status+" (build data first — see README)"); return r.json(); }),
    opt("data/weight.json",[]), opt("data/waist.json",[]),
    opt("data/exercise.json",[]), opt("data/glucose.json",[]),
    opt("data/stress.json",[]), opt("data/healthconnect.json",null),
    opt("data/meta.json",null)
  ]);
  CONFIG={...CONFIG,...config,baseline:{...CONFIG.baseline,...(config.baseline||{})}};
  DAILY=daily; WEIGHT=weight; WAIST=waist; EXERCISE=exercise; GLUCOSE=glucose; STRESS=stress; HC=hc; META=meta;
  MAX_DATE=DAILY.length?DAILY[DAILY.length-1].date:new Date().toISOString().slice(0,10);
  if(CONFIG.displayName){
    document.title="Health Data Dashboard — "+CONFIG.displayName;
    $("subtitle").textContent="Samsung Health export · "+CONFIG.displayName+" · LAN-only";
  }
  if(META&&META.sample_data) $("sampleBanner").classList.remove("hidden");
  renderBaseline(); renderGaps();
  $("loading").style.display="none"; $("content").style.display="block";
  setPeriod(90,"90D");
}
loadAll().catch(e=>{ $("loading").textContent="Could not load data: "+e.message; });
