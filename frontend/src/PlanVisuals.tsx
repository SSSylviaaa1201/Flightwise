import {groupColors,minuteLabel,planVisualData} from './planVisualData';

const money=(cents:number,currency:string)=>new Intl.NumberFormat('zh-CN',{style:'currency',currency,maximumFractionDigits:2}).format(cents/100);

export default function PlanVisuals({analysis}:{analysis:any}){
 const {days,skipped,budget}=planVisualData(analysis);
 if(!days.length&&!budget)return null;
 return <div className="plan-visuals">
  {!!days.length&&<section className="plan-timeline" aria-label="出行时间轴">
   <div className="visual-heading"><div><h3>出行时间轴</h3><p>按日期查看各组的计划起降时间；同一小组分开乘坐时逐班展示。</p></div><span className="timeline-key"><i/> 机场最晚到达</span></div>
   {days.map(day=>{const position=(minute:number)=>(minute-day.start)/(day.end-day.start)*100;
    return <div className="timeline-day" key={day.date}><h4>{day.date} <span>{new Date(day.date+'T12:00:00').toLocaleDateString('zh-CN',{weekday:'long'})}</span></h4>
     <div className="timeline-axis" aria-hidden="true">{day.ticks.map((t,i)=><span key={t} style={{left:`${position(t)}%`,transform:i===0?'none':i===day.ticks.length-1?'translateX(-100%)':'translateX(-50%)'}}>{minuteLabel(t)}</span>)}</div>
     {day.rows.map((row,i)=><div className="timeline-row" key={i}>
      <div className="timeline-label"><b>{row.groupName} · {row.flight}</b><span>{row.route} · {row.passengers}人{row.members.length?`（成员${row.members.join('、')}）`:''}</span><small>{row.departure}—{row.arrival}{row.deadline!=null?` · 最晚到达 ${minuteLabel(row.deadline)}`:''}</small></div>
      <div className="timeline-track" role="img" aria-label={`${row.groupName} ${row.flight}，${row.passengers}人，${row.departure}起飞，${row.arrival}到达${row.deadline!=null?`，最晚到达${minuteLabel(row.deadline)}`:''}`}>
       {day.ticks.map(t=><i className="timeline-grid-line" key={t} style={{left:`${position(t)}%`}}/>)}
       <div className="timeline-flight-bar" title={`${row.flight} · ${row.departure}—${row.arrival} · ${row.passengers}人`} style={{left:`${position(row.start)}%`,width:`${position(row.end)-position(row.start)}%`,background:groupColors[row.group%groupColors.length]}}><span>{row.flight}</span></div>
       {row.deadline!=null&&<i className={`timeline-deadline ${row.end>row.deadline?'missed':''}`} style={{left:`${position(row.deadline)}%`}}/>}
      </div>
     </div>)}
    </div>;
   })}
   <p className="visual-footnote">按方案中的北京时间展示计划时刻，不是实时航班动态。{skipped>0?`${skipped}条记录缺少有效日期或时刻，未绘入时间轴。`:''}</p>
  </section>}
  {budget&&<section className="plan-budget" aria-label="团队预算分配">
   <div className="visual-heading"><div><h3>团队预算分配</h3><p>按小组汇总方案比较金额；剩余部分为未分配预算。</p></div><strong>总预算 {money(budget.budgetCents,budget.currency)}</strong></div>
   <div className="budget-allocation-bar" role="img" aria-label={`总预算${money(budget.budgetCents,budget.currency)}，已分配${money(budget.spentCents,budget.currency)}，未分配${money(budget.remainingCents,budget.currency)}`}>
    {budget.groups.map(g=>{const width=g.cents/Math.max(budget.budgetCents,budget.spentCents)*100;return <div key={g.group} title={`${g.name}：${money(g.cents,budget.currency)}`} style={{width:`${width}%`,background:groupColors[g.group%groupColors.length]}}>{width>=12&&<span>{g.name}</span>}</div>;})}
    {budget.remainingCents>0&&<div className="budget-unallocated" title={`未分配：${money(budget.remainingCents,budget.currency)}`} style={{width:`${budget.remainingCents/budget.budgetCents*100}%`}}/>}
   </div>
   <div className="budget-allocation-legend">{budget.groups.map(g=><div key={g.group}><i style={{background:groupColors[g.group%groupColors.length]}}/><span>{g.name}</span><b>{money(g.cents,budget.currency)}</b></div>)}<div><i className="budget-unallocated"/><span>未分配预算</span><b>{money(budget.remainingCents,budget.currency)}</b></div></div>
   <p className="visual-footnote">金额沿用已保存方案，估算或待核价状态不因绘图而改变。{budget.overCents>0?`此历史方案超出预算${money(budget.overCents,budget.currency)}。`:''}</p>
  </section>}
 </div>;
}
