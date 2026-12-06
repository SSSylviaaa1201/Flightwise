export type ArrivalRule={mode:'direct'|'meeting';meetingTime:string;bufferMinutes:number};
export const newArrivalRule=():ArrivalRule=>({mode:'direct',meetingTime:'10:00',bufferMinutes:90});

function minutes(value:string){
  if(!/^([01]\d|2[0-3]):[0-5]\d$/.test(value))throw new Error('请填写有效的时间');
  const [h,m]=value.split(':').map(Number);return h*60+m;
}

export function arrivalDeadline(direct:string,rule:ArrivalRule){
  if(rule.mode==='direct'){minutes(direct);return direct;}
  if(!Number.isInteger(rule.bufferMinutes)||rule.bufferMinutes<0||rule.bufferMinutes>720)
    throw new Error('交通与准备时间请填写0至720分钟的整数');
  const cutoff=minutes(rule.meetingTime)-rule.bufferMinutes;
  if(cutoff<0)throw new Error('到达要求跨到前一天，请将该组出发日期改为前一天并直接设置最晚到达');
  return `${String(Math.floor(cutoff/60)).padStart(2,'0')}:${String(cutoff%60).padStart(2,'0')}`;
}

export function queryTripsKey(trips:any[]){
  return JSON.stringify(trips.map(t=>({origin:t.origin,destination:t.destination,
    flight_date:t.flight_date,passengers:t.passengers||1,travel_mode:t.travel_mode||'together'})));
}

export function returnDate(value:string){
  const d=new Date(value+'T12:00:00');
  if(!Number.isFinite(d.getTime()))throw new Error('请先填写出发日期');
  d.setDate(d.getDate()+1);
  return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
}
