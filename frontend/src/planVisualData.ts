export type TimelineRow={group:number;groupName:string;flight:string;route:string;departure:string;arrival:string;start:number;end:number;deadline:number|null;passengers:number;members:number[]};
export type TimelineDay={date:string;start:number;end:number;ticks:number[];rows:TimelineRow[]};
export type BudgetGroup={group:number;name:string;cents:number};
export const groupColors=['#447fb3','#2c9a91','#b48742','#8878b6','#517e83','#a96f83','#638b58','#727db5','#a67b57','#5e91ad'];

export function timeMinute(value:unknown):number|null{
  if(typeof value!=='string'||!/^([01]\d|2[0-3]):[0-5]\d$/.test(value))return null;
  const [h,m]=value.split(':').map(Number);return h*60+m;
}
export const minuteLabel=(minute:number)=>`${String(Math.floor(minute/60)).padStart(2,'0')}:${String(minute%60).padStart(2,'0')}`;

function validDate(value:unknown):value is string{
  if(typeof value!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(value))return false;
  const date=new Date(value+'T12:00:00Z');return Number.isFinite(date.getTime())&&date.toISOString().slice(0,10)===value;
}

export function planVisualData(analysis:any){
  const inputs=analysis.inputs||{},choices=analysis.result?.choices||[],trips=inputs.trips||[];
  const currency=inputs.currency||'CNY',byDate=new Map<string,TimelineRow[]>(),costs=new Map<number,number>();
  let skipped=0,budgetValid=trips.length>1;
  choices.forEach((choice:any,index:number)=>{
    const group=Number.isInteger(choice.request_index)?choice.request_index:choices.length===trips.length?index:-1;
    const trip=trips[group]||{};
    const groupName=trip.group_id||`第${group+1}组`;
    const amount=typeof choice.price==='number'&&Number.isFinite(choice.price)&&choice.price>=0?Math.round(choice.price*100):null;
    if(group<0||group>=trips.length||amount==null||choice.currency&&choice.currency!==currency)budgetValid=false;
    else costs.set(group,(costs.get(group)||0)+amount);
    const start=timeMinute(choice.departure),end=timeMinute(choice.arrival),date=choice.date||trip.flight_date;
    if(group<0||group>=trips.length||start==null||end==null||end<=start||!validDate(date)){skipped++;return;}
    const cutoffs=[timeMinute(inputs.arrival_deadlines?.[group]),timeMinute(inputs.arrival_before),timeMinute(trip.arrival_before)].filter((x):x is number=>x!=null);
    const rows=byDate.get(date)||[];
    rows.push({group,groupName,flight:choice.flight_number||'未提供航班号',route:`${choice.origin||trip.origin||''} → ${choice.destination||trip.destination||''}`,
      departure:choice.departure,arrival:choice.arrival,start,end,deadline:cutoffs.length?Math.min(...cutoffs):null,
      passengers:choice.passengers||1,members:choice.passenger_indices||[]});
    byDate.set(date,rows);
  });
  const days:TimelineDay[]=[...byDate].sort(([a],[b])=>a.localeCompare(b)).map(([date,rows])=>{
    rows.sort((a,b)=>a.group-b.group||a.start-b.start||a.flight.localeCompare(b.flight));
    const values=rows.flatMap(row=>[row.start,row.end,...(row.deadline!=null?[row.deadline]:[])]);
    const start=Math.max(0,Math.floor((Math.min(...values)-30)/60)*60),end=Math.min(1440,Math.ceil((Math.max(...values)+30)/60)*60);
    const step=Math.max(60,Math.ceil((end-start)/360)*60),ticks=[];
    for(let minute=start;minute<=end;minute+=step)ticks.push(minute);
    if(ticks.at(-1)!==end){if(end-ticks[ticks.length-1]<step*.45&&ticks.length>1)ticks.pop();ticks.push(end);}
    return {date,start,end,ticks,rows};
  });
  const rawBudget=inputs.budget??analysis.result?.budget;
  const budgetCents=typeof rawBudget==='number'&&Number.isFinite(rawBudget)&&rawBudget>0?Math.round(rawBudget*100):0;
  const groups:BudgetGroup[]=[...costs].sort(([a],[b])=>a-b).map(([group,cents])=>({group,name:trips[group]?.group_id||`第${group+1}组`,cents}));
  const spentCents=groups.reduce((sum,g)=>sum+g.cents,0);
  const budget=budgetValid&&budgetCents>0&&groups.length===trips.length?{groups,budgetCents,spentCents,remainingCents:Math.max(0,budgetCents-spentCents),overCents:Math.max(0,spentCents-budgetCents),currency}:null;
  return {days,skipped,budget};
}
