// Synthetic pure-logic checks; no DOM, account, provider or cloud access.
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const source=path.resolve(__dirname,'..');
const ts=require(path.join(source,'node_modules/typescript'));
function load(name){
  const input=fs.readFileSync(path.join(source,'src',name),'utf8');
  const output=ts.transpileModule(input,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
  const module={exports:{}};
  vm.runInNewContext(output,{module,exports:module.exports},{filename:name});
  return module.exports;
}
const prefs=load('travelPreferences.ts');
const visual=load('planVisualData.ts');
let passed=0;
function check(name,action){action();passed++;console.log('PASS '+name);}

check('meeting-buffer becomes airport-arrival deadline',()=>{
  assert.equal(prefs.arrivalDeadline('20:00',{mode:'meeting',meetingTime:'16:00',bufferMinutes:120}),'14:00');
});
check('direct deadline remains unchanged',()=>{
  assert.equal(prefs.arrivalDeadline('19:35',prefs.newArrivalRule()),'19:35');
});
check('previous-day buffer is rejected explicitly',()=>{
  assert.throws(()=>prefs.arrivalDeadline('20:00',{mode:'meeting',meetingTime:'00:30',bufferMinutes:90}));
});
check('invalid buffer and time are rejected',()=>{
  for(const bufferMinutes of[-1,721,0.5])assert.throws(()=>prefs.arrivalDeadline('20:00',{mode:'meeting',meetingTime:'16:00',bufferMinutes}));
  assert.throws(()=>prefs.arrivalDeadline('25:00',prefs.newArrivalRule()));
});
check('quick-return date crosses month and year correctly',()=>{
  assert.equal(prefs.returnDate('2026-12-31'),'2027-01-01');
  assert.equal(prefs.returnDate('2028-02-28'),'2028-02-29');
});
check('changing passenger count or group mode invalidates query key',()=>{
  const a=[{origin:'PEK',destination:'SHA',flight_date:'2026-12-10'}];
  assert.equal(prefs.queryTripsKey(a),prefs.queryTripsKey([{...a[0],passengers:1,travel_mode:'together'}]));
  assert.notEqual(prefs.queryTripsKey(a),prefs.queryTripsKey([{...a[0],passengers:2}]));
  assert.notEqual(prefs.queryTripsKey(a),prefs.queryTripsKey([{...a[0],travel_mode:'flexible'}]));
});

const input={budget:1000,currency:'CNY',arrival_before:'18:00',arrival_deadlines:['12:00','17:00'],trips:[{group_id:'A',origin:'PEK',destination:'SHA',flight_date:'2026-12-10'},{group_id:'B',origin:'CAN',destination:'PEK',flight_date:'2026-12-10'}]};
const choices=[{request_index:0,flight_number:'CA1001',date:'2026-12-10',departure:'08:00',arrival:'10:00',price:200,currency:'CNY',passengers:1,passenger_indices:[1]},
 {request_index:0,flight_number:'CA1003',date:'2026-12-10',departure:'09:00',arrival:'11:00',price:250,currency:'CNY',passengers:1,passenger_indices:[2]},
 {request_index:1,flight_number:'CA1002',date:'2026-12-10',departure:'12:00',arrival:'15:00',price:300,currency:'CNY',passengers:2}];
check('split members are plotted separately and budget aggregated by group',()=>{
 const data=visual.planVisualData({inputs:input,result:{choices}});
 assert.equal(data.days.length,1);assert.equal(data.days[0].rows.length,3);
 assert.equal(data.days[0].rows[0].deadline,720);
 assert.equal(data.budget.groups[0].cents,45000);assert.equal(data.budget.groups[1].cents,30000);
 assert.equal(data.budget.remainingCents,25000);
});
check('legacy results without request_index still map to their trips',()=>{
 const legacy=[{...choices[0],request_index:undefined},{...choices[2],request_index:undefined}];
 const data=visual.planVisualData({inputs:input,result:{choices:legacy}});
 assert.equal(data.days[0].rows[1].group,1);assert.equal(data.budget.spentCents,50000);
});
check('invalid calendar dates are omitted from timeline',()=>{
 const data=visual.planVisualData({inputs:input,result:{choices:[{...choices[0],date:'2026-02-30'},choices[2]]}});
 assert.equal(data.skipped,1);assert.equal(data.days[0].rows.length,1);
});
check('incomplete or currency-mismatched allocations do not produce budget chart',()=>{
 assert.equal(visual.planVisualData({inputs:input,result:{choices:choices.slice(0,1)}}).budget,null);
 assert.equal(visual.planVisualData({inputs:input,result:{choices:[{...choices[0],currency:'USD'},choices[2]]}}).budget,null);
});
check('historical over-budget values are disclosed without negative remainder',()=>{
 const data=visual.planVisualData({inputs:{...input,budget:400},result:{choices:[choices[0],choices[2]]}});
 assert.equal(data.budget.overCents,10000);assert.equal(data.budget.remainingCents,0);
});
console.log(JSON.stringify({passed,synthetic:true,cloud_or_supplier_calls:0}));
