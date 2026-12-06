import {useEffect, useRef, useState} from 'react';
import * as echarts from 'echarts';
import {arrivalDeadline,newArrivalRule,queryTripsKey,returnDate} from './travelPreferences';
import type {ArrivalRule} from './travelPreferences';
import PlanVisuals from './PlanVisuals';

type TravelMode='together'|'flexible';
type Trip={origin:string;destination:string;flight_date:string;passengers:number;travel_mode:TravelMode;group_id?:string};
const normalTrips=(trips:any[]):Trip[]=>trips.map(t=>({...t,passengers:t.passengers||1,travel_mode:t.travel_mode||'together'}));
type Api=(path:string,options?:RequestInit)=>Promise<any>;
const base='/api/datasets/flight-search';
const money=(v:number|null,currency='CNY')=>v==null?'—':`${currency==='CNY'?'¥':currency+' '}${v.toLocaleString('zh-CN',{maximumFractionDigits:2})}`;
const providerNames:Record<string,string>={serpapi:'SerpApi · Google Flights',fliggy:'飞猪商旅',duffel:'Duffel',amadeus:'Amadeus',csv:'文件导入'};
const sourceLabel=(s:any)=>s.source_type==='offline'?'离线报价 · 未经在线核验':`${providerNames[s.provider]||s.provider} · ${s.source_type==='test'?'测试环境（非真实票价）':'在线报价快照'}`;
const clock=(v:string)=>new Date(v).toLocaleString('zh-CN',{hour12:false});
const nextDate=(days=7)=>{const d=new Date();d.setDate(d.getDate()+days);return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;};
function save(name:string,text:string,type='application/json'){
  const url=URL.createObjectURL(new Blob([text],{type}));const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),5000);
}
function Plot({option}:{option:any}){
  const el=useRef<HTMLDivElement>(null);
  useEffect(()=>{if(!el.current)return;const c=echarts.init(el.current);c.setOption(option);const ro=new ResizeObserver(()=>c.resize());ro.observe(el.current);return()=>{ro.disconnect();c.dispose();};},[option]);
  return <div className="chart quote-chart" ref={el}/>;
}
const stockText=(o:any)=>o.available_seats!=null?`提供余票 ${o.available_seats}`:'余票未知 · 待核验';
const priceText=(o:any)=>o.request_index!=null?(o.price_is_estimate?'待核验比较金额':`${o.passengers||1}人整组金额`):o.party_price_confirmed===false?'多人搜索展示价 · 待核价':o.price_scope==='party_total'?`${o.quoted_passengers||1}人报价`:'单人参考价';
export function QuoteTable({rows}:{rows:any[]}){
 return <div className="table-wrap"><table className="quote-table"><thead><tr><th>航班 / 航司</th><th>机场 / 日期</th><th>计划时刻</th><th>时长 / 同行人数</th><th className="numeric">报价 / 比较金额</th><th>余票 / 舱位 / 条件</th></tr></thead><tbody>{rows.map((o,i)=><tr key={`${o.id}-${i}`}><td><b>{o.flight_number}</b><small>{o.airline}</small>{o.request_index!=null&&<small>第{o.request_index+1}组{o.travel_mode==='flexible'?` · 成员${(o.passenger_indices||[]).join('、')}`:' · 必须同班'}</small>}</td><td>{o.origin_airport} → {o.destination_airport}<small>{o.date}</small></td><td>{o.departure} — {o.arrival}</td><td>{o.duration_minutes} 分钟<small>{o.passengers||o.quoted_passengers||1} 人{o.extra_minutes!=null?` · 比本组最快多 ${o.extra_minutes} 分钟`:''}</small></td><td className="numeric"><b>{money(o.price,o.currency)}</b><small>{priceText(o)}</small></td><td><b>{stockText(o)}</b><small>{o.cabin||'经济舱'}</small><small title={o.conditions}>{o.conditions}</small></td></tr>)}</tbody></table>{!rows.length&&<p className="table-empty">没有符合条件的报价，请调整筛选。</p>}</div>;
}
export function QuoteResult({analysis}:{analysis:any}){
 const r=analysis.result,currency=analysis.inputs.currency||'CNY',modern=r.verification_status!=null;
 return <><div className="context-bar"><span>{sourceLabel(analysis.inputs)}</span><span>{clock(analysis.inputs.quote_snapshot)}</span></div>
 {r.choices?<>
 <div className={r.verification_status==='provided_data_checked'?'inventory-check':'quote-error'}><b>{!modern?'旧版单人方案，未检查同行人数与共享库存':r.verification_status==='needs_verification'?'比较方案 · 价格或库存待核验':'已按提供的数据检查人数和库存'}</b><p>结果没有锁定座位或价格，不是可直接出票的承诺。{r.estimated_prices?'部分金额是多人搜索展示价或单价乘人数的估算，不能当作已确认的整组票价。':''}</p></div>
 <div className="result-metrics"><div><span>方案比较金额</span><strong>{money(r.metrics.cost,currency)}</strong></div><div><span>已分配航班时长合计</span><strong>{r.metrics.total_duration_minutes} <small>分钟</small></strong></div><div><span>预算余额</span><strong>{money(r.remaining_budget,currency)}</strong></div></div>
 {modern&&<div className="group-result-summary"><span>同行总人数 <b>{r.metrics.passengers} 人</b></span><span>合计人分钟 <b>{r.metrics.total_person_minutes}</b></span><span>个人最大额外耗时 <b>{r.metrics.max_extra_minutes} 分钟</b></span></div>}
 <PlanVisuals analysis={analysis}/>
 {r.split_group_count!=null&&<p className="quote-caption">本次有 {r.split_group_count} 个小组实际分开乘坐；表中列出每个航班分配人数与组内成员编号。</p>}<QuoteTable rows={r.choices}/><div className="comparison"><p>逐组独立选择最低价的金额下界为 <b>{money(r.baseline.cheapest.cost,currency)}</b>。该下界未处理小组之间的库存竞争，可能不是可购买组合。</p></div>
 </>:<div className="no-solution"><h3>{r.reason}</h3>{r.minimum_cost!=null&&<p>当前条件下金额下界 {money(r.minimum_cost,currency)}，预算至少还差 {money(r.budget_gap,currency)}。不会自动放宽个人耗时或同行条件。</p>}{r.empty_request_indices&&<p>没有合格候选的小组：{r.empty_request_indices.map((i:number)=>i+1).join('、')}。</p>}</div>}
 <p className="quote-caption">{r.status==='optimal'?'已证明当前数学模型的目标最优':r.status==='feasible_limit'?'取得限时可行比较方案，尚未证明最优':'未取得满足条件的方案'} · {r.elapsed_seconds} 秒。公平性逐人按本组相应方式下最快合格候选的额外耗时计算，不要求不同航线时长一样。</p></>;
}

export default function FlightSearchWorkspace({api,ownerId,fileId,defaultBudget,defaultTimes,onSaved,onDownload,onManageData,onMissingFile}:{api:Api;ownerId:string;fileId:string|null;defaultBudget:number;defaultTimes:any;onSaved:()=>void;onDownload:(a:any)=>void;onManageData:()=>void;onMissingFile:()=>void}){
 const freshTrip=():Trip=>({origin:'PEK',destination:'SHA',flight_date:nextDate(),passengers:1,travel_mode:'together'});
 const [provider,setProvider]=useState('serpapi'),[currency,setCurrency]=useState('CNY');
 const [config,setConfig]=useState<any>(null),[trips,setTrips]=useState<Trip[]>([freshTrip()]);
 const [snapshot,setSnapshot]=useState<any>(null),[result,setResult]=useState<any>(null),[resultKey,setResultKey]=useState('');
 const [busy,setBusy]=useState(''),[error,setError]=useState(''),[loadingSnapshot,setLoadingSnapshot]=useState(false);
 const [name,setName]=useState('团队差旅方案'),[budget,setBudget]=useState(defaultBudget),[objective,setObjective]=useState('fairness');
 const [times,setTimes]=useState({departure_after:defaultTimes?.departure_after||'06:00',departure_before:defaultTimes?.departure_before||'18:00'});
 const [maxExtra,setMaxExtra]=useState(30),[requireInventory,setRequireInventory]=useState(false);
 const [deadlines,setDeadlines]=useState<string[]>([defaultTimes?.arrival_before||'20:00']);
 const [arrivalRules,setArrivalRules]=useState<ArrivalRule[]>([newArrivalRule()]);
 const [groupIndex,setGroupIndex]=useState(0),[airline,setAirline]=useState(''),[sort,setSort]=useState('price');
 const [view,setView]=useState<'plan'|'candidates'>('plan'),[tick,setTick]=useState(Date.now());
 const runId=useRef(0),resultsRef=useRef<HTMLDivElement>(null);
 const storageKey=`flightwise-real-search-${ownerId}`,onlineKey=`flightwise-last-online-search-${ownerId}`,fileMode=!!fileId;
 const selectedProvider=config?.providers?.find((p:any)=>p.provider===provider);
 const airports=config?.airports||[],airportName=(code:string)=>airports.find((p:any)=>p.code===code)?.name||code;
 const currencies=[...new Set<string>((snapshot?.groups.flat()||[]).map((o:any)=>o.currency))];
 const dirty=!!snapshot&&(fileMode?snapshot.id!==fileId:queryTripsKey(trips)!==queryTripsKey(snapshot.trips)||snapshot.source_type==='offline'||provider!==snapshot.provider);
 const stale=!!snapshot&&snapshot.source_type==='live'&&tick-new Date(snapshot.created_at).getTime()>600000;
 const needsFetch=!fileMode&&(!snapshot||dirty||stale);
 let deadlineError='',resolvedDeadlines:string[]=[];
 try{resolvedDeadlines=trips.map((_,i)=>arrivalDeadline(deadlines[i]||defaultTimes?.arrival_before||'20:00',arrivalRules[i]||newArrivalRule()));}
 catch(e:any){deadlineError=e.message;}
 const policyKey=(s:any,t:Trip[],code:string)=>JSON.stringify({id:s?.id,trips:queryTripsKey(t),provider,budget,objective,currency:code,name,maxExtra,requireInventory,deadlines:resolvedDeadlines,...times});
 const outdated=!!result&&resultKey!==policyKey(snapshot,trips,currency);
 useEffect(()=>{let alive=true;api(base+'/status').then(c=>{if(alive){setConfig(c);const ready=c.providers.find((p:any)=>p.configured&&p.environment==='live')||c.providers.find((p:any)=>p.configured);if(ready)setProvider(ready.provider);}}).catch(e=>{if(alive)setError(e.message);});return()=>{alive=false;};},[ownerId]);
 useEffect(()=>{
  let alive=true;runId.current++;setBusy('');setSnapshot(null);setResult(null);setResultKey('');setError('');setGroupIndex(0);setAirline('');setView('plan');setLoadingSnapshot(true);
  setTrips([freshTrip()]);setDeadlines([defaultTimes?.arrival_before||'20:00']);setArrivalRules([newArrivalRule()]);
  const id=fileId||localStorage.getItem(onlineKey)||localStorage.getItem(storageKey);
  if(!id){setLoadingSnapshot(false);return()=>{alive=false;runId.current++;};}
  api(base+'/'+id).then(s=>{if(!alive)return;if(!fileId&&s.source_type==='offline')return;
   setSnapshot(s);setTrips(normalTrips(s.trips));setDeadlines(s.trips.map(()=>defaultTimes?.arrival_before||'20:00'));setArrivalRules(s.trips.map(newArrivalRule));
   if(!fileId)setProvider(s.provider);setCurrency(s.groups.flat().find((o:any)=>o.currency==='CNY')?.currency||s.groups.flat()[0]?.currency||'CNY');setTick(Date.now());
  }).catch(e=>{if(alive){setError(e.message);if(!fileId){localStorage.removeItem(onlineKey);localStorage.removeItem(storageKey);}else onMissingFile();}}).finally(()=>{if(alive)setLoadingSnapshot(false);});
  return()=>{alive=false;runId.current++;};
 },[ownerId,fileId]);
 useEffect(()=>{setBudget(defaultBudget);},[defaultBudget]);
 useEffect(()=>{setTimes({departure_after:defaultTimes?.departure_after||'06:00',departure_before:defaultTimes?.departure_before||'18:00'});},[defaultTimes?.departure_after,defaultTimes?.departure_before]);
 useEffect(()=>{const id=setInterval(()=>setTick(Date.now()),30000);return()=>clearInterval(id);},[]);
 useEffect(()=>{if(!result)return;const id=requestAnimationFrame(()=>resultsRef.current?.scrollIntoView({behavior:'smooth',block:'start'}));return()=>cancelAnimationFrame(id);},[result?.id]);
 function updateTrip(i:number,patch:Partial<Trip>){setTrips(trips.map((t,j)=>i===j?{...t,...patch}:t));}
 function updateRule(i:number,patch:Partial<ArrivalRule>){setArrivalRules(trips.map((_,j)=>j===i?{...(arrivalRules[j]||newArrivalRule()),...patch}:arrivalRules[j]||newArrivalRule()));}
 function addTrip(returnIndex?:number){
  if(trips.length>=10)return;
  let trip=freshTrip();
  if(returnIndex!=null){const t=trips[returnIndex];try{trip={...t,origin:t.destination,destination:t.origin,flight_date:returnDate(t.flight_date),group_id:undefined};}catch(e:any){setError(e.message);return;}}
  setTrips([...trips,trip]);setDeadlines([...deadlines,defaultTimes?.arrival_before||'20:00']);setArrivalRules([...arrivalRules,newArrivalRule()]);setError('');
 }
 function removeTrip(i:number){setTrips(trips.filter((_,j)=>i!==j));setDeadlines(deadlines.filter((_,j)=>i!==j));setArrivalRules(arrivalRules.filter((_,j)=>i!==j));}
 async function generate(forceRefresh=false){
  setError('');
  if(deadlineError){setError(deadlineError);return;}
  if(!name.trim()||!Number.isFinite(budget)||budget<=0||budget>1000000){setError('请填写方案名称和有效的共享预算');return;}
  if(!Number.isInteger(maxExtra)||maxExtra<0||maxExtra>1440||trips.some(t=>!Number.isInteger(t.passengers)||t.passengers<1||t.passengers>9)){setError('请检查同行人数和个人额外耗时上限');return;}
  if(!times.departure_after||!times.departure_before){setError('请填写有效的起飞时间范围');return;}
  if(times.departure_after>times.departure_before){setError('最早起飞时间不得晚于最晚起飞时间');return;}
  if(!fileMode&&trips.some(t=>t.flight_date<nextDate(0))){setError('在线查询请选择今天或未来日期；历史报价请使用文件数据。');return;}
  const job=++runId.current;let active=snapshot,activeTrips=trips,code=currency;
  try{
   if(!fileMode&&(forceRefresh||needsFetch)){
    setBusy('search');
    active=await api(base,{method:'POST',body:JSON.stringify({trips,provider})});
    if(job!==runId.current)return;
    activeTrips=normalTrips(active.trips);code=active.groups.flat().some((o:any)=>o.currency===currency)?currency:active.groups.flat().find((o:any)=>o.currency==='CNY')?.currency||active.groups.flat()[0]?.currency||'CNY';
    setSnapshot(active);setTrips(activeTrips);setCurrency(code);setGroupIndex(0);setAirline('');setTick(Date.now());setResult(null);
    localStorage.setItem(onlineKey,active.id);localStorage.setItem(storageKey,active.id);
   }
   if(!active)throw new Error('请先选择已保存的报价文件');
   setBusy('solve');
   const a=await api('/api/analytics/flight-optimizations',{method:'POST',body:JSON.stringify({search_id:active.id,name,budget,objective,currency:code,party_sizes:activeTrips.map(t=>t.passengers),group_modes:activeTrips.map(t=>t.travel_mode),max_extra_minutes:maxExtra,require_inventory:requireInventory,arrival_deadlines:resolvedDeadlines,arrival_before:'23:59',...times})});
   if(job!==runId.current)return;
   setResult(a);setResultKey(policyKey(active,activeTrips,code));setView('plan');onSaved();
  }catch(e:any){if(job===runId.current)setError(e.message);}
  finally{if(job===runId.current)setBusy('');}
 }
 function submit(e:React.FormEvent){e.preventDefault();generate();}
 const rawGroupOffers=(snapshot?.groups[groupIndex]||[]).filter((o:any)=>o.currency===currency);
 const flexible=trips[groupIndex]?.travel_mode==='flexible',quoteSize=flexible?1:trips[groupIndex]?.passengers||1;
 const compatible=rawGroupOffers.filter((o:any)=>(o.available_seats==null||o.available_seats>=quoteSize)&&(o.flight_available_seats==null||o.flight_available_seats>=quoteSize)&&(o.price_scope!=='party_total'||(o.quoted_passengers||1)===quoteSize)&&times.departure_after<=o.departure&&o.departure<=times.departure_before&&o.arrival<=(resolvedDeadlines[groupIndex]||'23:59')&&(!requireInventory||o.available_seats!=null&&o.party_price_confirmed!==false&&!(o.price_scope!=='party_total'&&quoteSize>1)));
 const fastest=Math.min(...compatible.map((o:any)=>o.duration_minutes));
 const groupOffers=compatible.filter((o:any)=>o.duration_minutes-fastest<=maxExtra);
 const comparePrice=(o:any)=>o.price_scope==='party_total'?o.price:o.price*quoteSize;
 const visible=groupOffers.filter((o:any)=>!airline||o.airline===airline).sort((a:any,b:any)=>(sort==='price'?comparePrice(a)-comparePrice(b):a[sort]-b[sort])||a.departure.localeCompare(b.departure));
 const airlines=[...new Set<string>(groupOffers.map((o:any)=>o.airline))];
 const comparison=airlines.map(a=>({airline:a,price:Math.min(...groupOffers.filter((o:any)=>o.airline===a).map(comparePrice))})).sort((a,b)=>a.price-b.price);
 const prices=groupOffers.map(comparePrice),minimum=prices.length?Math.min(...prices):null,average=prices.length?prices.reduce((a:number,b:number)=>a+b,0)/prices.length:null;
 return <div className="flight-workspace">
  <div className="workflow-intro"><div><h2>填写需求，直接获得推荐</h2><p>先确定预算与时间要求，再一次生成方案。候选航班可展开比较，调整偏好后可再次计算。</p></div><span className={`connection-badge ${fileMode||selectedProvider?.configured?'blue':'amber'}`}>{fileMode?'文件数据 · 无外部查询':selectedProvider?`${selectedProvider.name} · ${selectedProvider.configured?'已配置':'待连接'}`:'正在检查连接'}</span></div>
  {loadingSnapshot?<section className="panel"><p role="status">正在读取保存的数据…</p></section>:<form onSubmit={submit}>
  <fieldset className="workflow-fields" disabled={!!busy}>
   <section className="panel request-panel">
    <div className="panel-heading"><div><h2><span className="step-number">2</span> 出行安排</h2><p>每组是一段单程，支持1至9人。不同小组可设置不同的到达要求。</p></div>{!fileMode&&<button type="button" className="secondary" disabled={trips.length>=10} onClick={()=>addTrip()}>＋ 添加同行小组</button>}</div>
    {!fileMode?<label className="workflow-provider">报价平台<select aria-label="报价平台" value={provider} onChange={e=>setProvider(e.target.value)}>{(config?.providers||[]).map((p:any)=><option key={p.provider} value={p.provider}>{p.name} · {p.configured?p.environment==='test'?'测试环境':'已配置':'待连接'}</option>)}</select></label>:<p className="source-caption">使用文件中的航线、日期和报价；调整人数或同行方式后重新计算即可。</p>}
    {trips.map((t,i)=>{const rule=arrivalRules[i]||newArrivalRule();return <div className="travel-request" key={i}>
     <div className="request-title"><b>{t.group_id||`第 ${i+1} 组`}</b>{!fileMode&&<div><button type="button" className="text-button" disabled={trips.length>=10} aria-label={`为小组${i+1}添加返程`} onClick={()=>addTrip(i)}>＋ 添加返程</button><button type="button" className="text-button remove-trip" disabled={trips.length===1} aria-label={`删除在线请求${i+1}`} onClick={()=>removeTrip(i)}>删除</button></div>}</div>
     <div className="request-grid">
      <label>出发机场{fileMode?<span className="fixed-field">{airportName(t.origin)}</span>:<select aria-label={`在线请求${i+1}出发机场`} required value={t.origin} onChange={e=>updateTrip(i,{origin:e.target.value})}>{airports.map((p:any)=><option key={p.code} value={p.code}>{p.name}</option>)}</select>}</label>
      <label>到达机场{fileMode?<span className="fixed-field">{airportName(t.destination)}</span>:<select aria-label={`在线请求${i+1}到达机场`} required value={t.destination} onChange={e=>updateTrip(i,{destination:e.target.value})}>{airports.map((p:any)=><option key={p.code} value={p.code}>{p.name}</option>)}</select>}</label>
      <label>出发日期{fileMode?<span className="fixed-field">{t.flight_date}</span>:<input aria-label={`在线请求${i+1}日期`} required type="date" min={nextDate(0)} value={t.flight_date} onChange={e=>updateTrip(i,{flight_date:e.target.value})}/>}</label>
      <label>同行人数<input aria-label={`小组${i+1}同行人数`} type="number" required min="1" max="9" step="1" value={t.passengers} onChange={e=>updateTrip(i,{passengers:Number(e.target.value)})}/></label>
      <label>同行方式<select aria-label={`小组${i+1}同行方式`} value={t.travel_mode} onChange={e=>updateTrip(i,{travel_mode:e.target.value as TravelMode})}><option value="together">必须同班</option><option value="flexible">允许分开乘坐</option></select></label>
     </div>
     <div className="arrival-grid"><label>到达要求<select aria-label={`小组${i+1}到达要求`} value={rule.mode} onChange={e=>updateRule(i,{mode:e.target.value as ArrivalRule['mode']})}><option value="direct">直接设置最晚到达</option><option value="meeting">任务开始前预留时间</option></select></label>
      {rule.mode==='direct'?<label>当日最晚到达<input aria-label={`小组${i+1}最晚到达`} type="time" required value={deadlines[i]||'20:00'} onChange={e=>setDeadlines(trips.map((_,j)=>i===j?e.target.value:deadlines[j]||'20:00'))}/></label>:<><label>当日任务开始<input aria-label={`小组${i+1}任务开始`} type="time" required value={rule.meetingTime} onChange={e=>updateRule(i,{meetingTime:e.target.value})}/></label><label>交通与准备（分钟）<input aria-label={`小组${i+1}交通缓冲`} type="number" required min="0" max="720" step="1" value={rule.bufferMinutes} onChange={e=>updateRule(i,{bufferMinutes:Number(e.target.value)})}/></label></>}
      <p className="arrival-summary">机场最晚到达 <strong>{resolvedDeadlines[i]||'请检查时间'}</strong>{rule.mode==='meeting'&&<small>由你预留交通与准备时间，不预测地面路程。</small>}</p>
     </div>
    </div>;})}
    {!fileMode&&<p className="quote-caption">成人经济舱、直达且同日到达。添加返程会新建一段独立单程，请核对返程日期；往返按共享预算一同计算。</p>}
   </section>
   <section className="panel preference-panel">
    <div className="panel-heading"><div><h2><span className="step-number">3</span> 预算与偏好</h2><p>先满足到达与同行要求，再按所选倾向比较；不会为了省钱自动放宽个人时间上限。</p></div></div>
    <div className="preference-grid"><label>方案名称<input aria-label="方案名称" required maxLength={120} value={name} onChange={e=>setName(e.target.value)} placeholder="例如：上海客户项目"/></label><label>共享总预算（{currency}）<input aria-label={`共享总预算（${currency}）`} type="number" required min="0.01" max="1000000" step="0.01" value={budget} onChange={e=>setBudget(Number(e.target.value))}/></label><label>优化倾向<select aria-label="选择目标" value={objective} onChange={e=>setObjective(e.target.value)}><option value="fairness">照顾每个人 · 优先减少最大额外耗时</option><option value="cost">尽量省钱 · 优先减少总金额</option><option value="duration">减少总耗时 · 优先减少人分钟</option></select></label></div>
    <div className="departure-grid"><label>最早起飞<input aria-label="最早起飞" required type="time" value={times.departure_after} onChange={e=>setTimes({...times,departure_after:e.target.value})}/></label><label>最晚起飞<input aria-label="最晚起飞" required type="time" value={times.departure_before} onChange={e=>setTimes({...times,departure_before:e.target.value})}/></label>{currencies.length>1&&<label>预算与报价币种<select aria-label="报价与预算币种" value={currency} onChange={e=>setCurrency(e.target.value)}>{currencies.map(c=><option key={c}>{c}</option>)}</select></label>}</div>
    <details className="advanced-preferences"><summary>更多偏好 <span>个人最多多花 {maxExtra} 分钟 · {requireInventory?'仅明确库存':'库存未知时标为待核验'}</span></summary><div className="advanced-grid"><label>个人额外耗时上限（分钟）<input aria-label="个人额外耗时上限" type="number" required min="0" max="1440" step="1" value={maxExtra} onChange={e=>setMaxExtra(Number(e.target.value))}/></label><label className="inventory-toggle"><input type="checkbox" checked={requireInventory} onChange={e=>setRequireInventory(e.target.checked)}/>仅使用有明确余票和已提供所需人数价格的候选</label></div><p className="quote-caption">额外耗时按本组相应同行方式下的最快合格候选计算。允许分开的小组在严格模式下不重复使用同一份单人报价。当前数据不足以筛选免费行李、免费退改或预测延误，相关条件仍需在预订渠道确认。</p></details>
    {deadlineError&&<p className="error" role="alert">{deadlineError}</p>}
    <div className="generate-actions"><p>{busy==='search'?'正在获取候选航班…':busy==='solve'?'正在检查预算、人数和时间，生成方案…':fileMode?'使用当前文件计算，不调用外部报价平台。':needsFetch?'点击后获取报价并自动生成方案。':'沿用当前报价重新计算偏好，不重复查询平台。'}</p><button className="primary" disabled={!!busy||loadingSnapshot||!!deadlineError||!fileMode&&!selectedProvider?.configured||fileMode&&!snapshot}>{busy?'正在处理…':needsFetch?'查询并生成方案':result?'重新生成方案':'生成差旅方案'}</button></div>
   </section>
  </fieldset>
  </form>}
  {error&&<div className="quote-error" role="alert">{error}</div>}
  {!!snapshot&&<div className="workspace-results" ref={resultsRef}>
   <div className="results-toolbar"><div><h2>方案与候选</h2><p>{sourceLabel(snapshot)} · {clock(snapshot.created_at)}</p></div>{!fileMode&&<button type="button" className="secondary" disabled={!!busy} onClick={()=>generate(true)}>重新获取报价并计算</button>}</div>
   <div className="result-tabs" role="tablist" aria-label="查看方案或候选"><button type="button" id="plan-tab" role="tab" aria-selected={view==='plan'} aria-controls="plan-content" onClick={()=>setView('plan')}>推荐方案{result?' · 已保存':''}</button><button type="button" id="candidates-tab" role="tab" aria-selected={view==='candidates'} aria-controls="candidates-content" onClick={()=>setView('candidates')}>候选航班与看板</button></div>
   {view==='plan'?<section className="panel plan-content" role="tabpanel" aria-labelledby="plan-tab" id="plan-content">
    {outdated&&<div className="library-notice" role="status">需求或偏好已调整，下面仍是上一次保存的结果。请重新生成方案。</div>}
    {result?<><div className="panel-heading"><div><h2>{result.inputs.name}</h2><p>已保存到“方案与报告”，可以展开候选继续比较。</p></div></div><QuoteResult analysis={result}/><div className="button-row"><button type="button" className="secondary" onClick={()=>onDownload(result)}>下载报告</button><button type="button" className="text-button" onClick={()=>save(`flightwise-${result.id}.json`,JSON.stringify(result,null,2))}>导出方案数据</button><button type="button" className="text-button" onClick={()=>setView('candidates')}>查看其他候选航班 →</button></div></>:<div className="quote-empty"><h3>需求已准备好</h3><p>设置上方预算与偏好，点击“生成差旅方案”。也可以先切换到候选查看这批数据。</p></div>}
   </section>:<section role="tabpanel" aria-labelledby="candidates-tab" id="candidates-content">
    {needsFetch?<div className="panel quote-empty"><h3>{stale?'当前报价需要更新':'出行需求已调整'}</h3><p>请点击上方生成按钮，获取与当前需求一致的报价和方案。</p></div>:<>
     <div className="candidate-controls"><label>当前分析小组<select aria-label="当前分析小组" value={groupIndex} onChange={e=>{setGroupIndex(Number(e.target.value));setAirline('');}}>{trips.map((t,i)=><option key={i} value={i}>{i+1}. {airportName(t.origin)} → {airportName(t.destination)} · {t.flight_date} · {t.passengers}人</option>)}</select></label><p>候选已按当前时间、人数及额外耗时上限过滤；{flexible?'按单人金额比较。':'按当前小组金额比较。'}列表筛选与排序只改变展示，不改变优化约束。</p></div>
     <div className="kpi-grid quote-kpis">{[['符合条件的候选',groupOffers.length,'不代表全市场全部航班'],[flexible?'单人最低比较金额':'本组最低比较金额',money(minimum,currency),'估算金额需在预订渠道复核'],[flexible?'单人比较金额均值':'本组比较金额均值',money(average,currency),'仅统计当前小组合格候选'],['覆盖航空公司',airlines.length,'当前小组的候选航司']].map(([label,value,detail])=><div className="kpi" key={label}><div>{label}</div><strong>{value}</strong><small>{detail}</small></div>)}</div>
     <div className="chart-grid"><section className="panel"><div className="panel-heading"><div><h2>各航司最低报价</h2><p>{flexible?'按单人报价比较；方案按实际人数汇总金额。':'按当前小组人数计算的比较金额。'}</p></div></div><Plot option={{tooltip:{trigger:'axis'},grid:{left:85,right:25,top:10,bottom:35},xAxis:{type:'value',name:currency},yAxis:{type:'category',inverse:true,data:comparison.map(r=>r.airline),axisTick:{show:false},axisLine:{show:false}},series:[{type:'bar',barMaxWidth:20,data:comparison.map(r=>r.price),itemStyle:{color:'#397bb0',borderRadius:[0,4,4,0]}}]}}/></section><section className="panel"><div className="panel-heading"><div><h2>价格与飞行时长</h2><p>计划飞行分钟与{flexible?'单人':'小组'}比较金额。</p></div></div><Plot option={{tooltip:{trigger:'item',formatter:(p:any)=>`${echarts.format.encodeHTML(p.data[2])}<br/>${p.data[0]} 分钟 · ${currency} ${p.data[1]}`},grid:{left:60,right:20,top:15,bottom:40},xAxis:{type:'value',name:'分钟'},yAxis:{type:'value',name:currency},series:[{type:'scatter',symbolSize:10,itemStyle:{color:'#398b99',opacity:.65},data:groupOffers.map((o:any)=>[o.duration_minutes,comparePrice(o),o.flight_number])}]}}/></section></div>
     <section className="panel"><div className="panel-heading"><div><h2>候选航班</h2><p>{rawGroupOffers.length-groupOffers.length} 条记录因当前条件未纳入比较。</p></div><span className="badge blue">{visible.length} 个报价</span></div><div className="quote-filter-row"><label>列表中的航空公司<select aria-label="候选列表航空公司" value={airline} onChange={e=>setAirline(e.target.value)}><option value="">全部航司</option>{airlines.map(a=><option key={a}>{a}</option>)}</select></label><label>列表排序<select value={sort} onChange={e=>setSort(e.target.value)}><option value="price">价格从低到高</option><option value="duration_minutes">飞行时长从短到长</option></select></label></div><QuoteTable rows={visible}/></section>
    </>}
   </section>}
   <details className="quote-caption source-details"><summary>查看数据来源与报价说明</summary><p>{snapshot.notes.join(' ')}</p></details>
  </div>}
 </div>;
}
