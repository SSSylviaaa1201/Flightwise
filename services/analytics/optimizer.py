"""Lexicographic MILP for legacy history and fair group quote allocation."""
import time
import numpy as np
from scipy.optimize import milp, Bounds, LinearConstraint
from scipy.sparse import csc_matrix

def metrics(choices):
    return {'cost':round(sum(x['price'] for x in choices),2),'average_ontime':sum(x['ontime'] for x in choices)/len(choices)}

def solve(groups, budget, time_limit=10):
    started=time.perf_counter()
    empty=[i for i,g in enumerate(groups) if not g]
    if empty:
        return {'status':'infeasible','reason':'部分请求没有满足时间、班期和准点率条件的候选','empty_request_indices':empty,'elapsed_seconds':round(time.perf_counter()-started,3)}
    flat=[x for g in groups for x in g]
    n=len(flat);k=len(groups)
    prices=np.array([round(x['price']*100) for x in flat],dtype=float)
    scores=np.array([round(x['ontime']*1_000_000) for x in flat],dtype=float)
    cheap=[min(g,key=lambda x:(round(x['price']*100),-x['ontime'],x['source_row'])) for g in groups]
    unlimited=[min(g,key=lambda x:(-x['ontime'],round(x['price']*100),x['source_row'])) for g in groups]
    baseline={'cheapest':metrics(cheap),'unconstrained':metrics(unlimited)}
    budget_cents=round(budget*100)
    if sum(round(x['price']*100) for x in cheap)>budget_cents:
        return {'status':'infeasible','reason':'总预算低于满足全部请求所需的最低参考成本','minimum_cost':baseline['cheapest']['cost'],'budget_gap':round(baseline['cheapest']['cost']-budget,2),'baseline':baseline,'elapsed_seconds':round(time.perf_counter()-started,3)}
    a=np.zeros((k+1,n));offset=0
    for i,g in enumerate(groups):
        a[i,offset:offset+len(g)]=1;offset+=len(g)
    a[-1]=prices
    constraint=LinearConstraint(csc_matrix(a),np.r_[np.ones(k),-np.inf],np.r_[np.ones(k),budget_cents])
    first=milp(-scores,integrality=np.ones(n),bounds=Bounds(np.zeros(n),np.ones(n)),constraints=constraint,options={'time_limit':time_limit,'mip_rel_gap':0.0})
    if first.x is None:
        return {'status':'timeout' if first.status==1 else 'solver_error','reason':'求解器未取得可验证的可行解，请减少请求或收紧候选范围','baseline':baseline,'elapsed_seconds':round(time.perf_counter()-started,3)}
    solution=first.x
    cost_optimal=False
    if first.success:
        best_score=int(round(scores@np.rint(solution)))
        second=milp(prices,integrality=np.ones(n),bounds=Bounds(np.zeros(n),np.ones(n)),constraints=[constraint,LinearConstraint(csc_matrix(scores.reshape(1,-1)),[best_score],[best_score])],options={'time_limit':time_limit,'mip_rel_gap':0.0})
        if second.x is not None:solution=second.x
        cost_optimal=bool(second.success)
    selected=[];offset=0
    for g in groups:
        indices=np.flatnonzero(solution[offset:offset+len(g)]>0.5)
        if len(indices)!=1:raise RuntimeError('求解结果未通过每请求一个候选的校验')
        chosen=g[int(indices[0])]
        chosen=min((x for x in g if round(x['price']*100)==round(chosen['price']*100) and x['ontime']==chosen['ontime']),key=lambda x:x['source_row'])
        selected.append(chosen);offset+=len(g)
    if sum(round(x['price']*100) for x in selected)>budget_cents:raise RuntimeError('求解结果未通过预算校验')
    m=metrics(selected)
    return {'status':'optimal' if first.success and cost_optimal else 'feasible_limit','choices':selected,'metrics':m,'budget':budget,'remaining_budget':round(budget-m['cost'],2),'baseline':baseline,'extra_cost_vs_cheapest':round(m['cost']-baseline['cheapest']['cost'],2),'ontime_gain_percentage_points':round((m['average_ontime']-baseline['cheapest']['average_ontime'])*100,2),'candidate_counts':[len(g) for g in groups],'elapsed_seconds':round(time.perf_counter()-started,3),'method':'0–1 整数线性规划（SciPy / HiGHS）','punctuality_optimal':bool(first.success),'cost_tiebreak_optimal':cost_optimal,'mip_gap':float(first.mip_gap) if getattr(first,'mip_gap',None) is not None else None,'limitations':['价格为历史数据中的参考值，不是可购买报价。','平均表列准点率是输入指标，不代表未来准点概率或实际效果。','候选按数据内约束筛选，不包含实时库存与实际到达保证。']}


def _solve_quote_units(groups, budget, objective='duration', time_limit=10, *, party_sizes=None,
                 max_extra_minutes=None, require_inventory=False):
    """Lexicographic group allocation with a min-max extra-time fairness objective.

    Unknown stock is never called available. Provisional mode permits one group
    on an unknown-stock flight, but cannot allocate that flight to other groups.
    """
    from platform_core.flight_groups import seat_count, flight_key, stock_key
    started=time.perf_counter();elapsed=lambda:round(time.perf_counter()-started,3)
    sizes=party_sizes or [1]*len(groups)
    if len(sizes)!=len(groups) or any(type(n) is not int or not 1<=n<=9 for n in sizes):
        raise ValueError('每组人数必须是1至9的整数，并与出行小组数量一致')
    if objective not in ('fairness','duration','cost'):raise ValueError('未知优化目标')
    discarded={'insufficient_seats':0,'price_scope':0,'unknown_inventory':0,'extra_time':0}
    prepared=[];fastest=[]
    for i,group in enumerate(groups):
        eligible=[]
        for source in group:
            seats=seat_count(source.get('available_seats',source.get('seats_indicator')))
            flight_seats=seat_count(source.get('flight_available_seats'))
            if seats is not None and seats<sizes[i] or flight_seats is not None and flight_seats<sizes[i]:discarded['insufficient_seats']+=1;continue
            quoted=int(source.get('quoted_passengers',1))
            scope=source.get('price_scope','per_person')
            if scope=='party_total' and quoted!=sizes[i]:discarded['price_scope']+=1;continue
            estimate=scope!='party_total' and sizes[i]>1 or source.get('party_price_confirmed') is False
            if require_inventory and (seats is None or estimate):
                discarded['unknown_inventory' if seats is None else 'price_scope']+=1;continue
            raw_cents=round(source['price']*100)
            cost=raw_cents if scope=='party_total' else raw_cents*sizes[i]
            eligible.append(source|{'request_index':i,'passengers':sizes[i],
                'quote_price':source['price'],'price':cost/100,'price_is_estimate':bool(estimate),
                'available_seats':seats,'inventory_status':'provided' if seats is not None else 'unknown'})
        reference=min((o['duration_minutes'] for o in eligible),default=None);fastest.append(reference)
        kept=[]
        for offer in eligible:
            extra=offer['duration_minutes']-reference
            if max_extra_minutes is not None and extra>max_extra_minutes:discarded['extra_time']+=1;continue
            kept.append(offer|{'fastest_duration_minutes':reference,'extra_minutes':extra})
        prepared.append(kept)
    empty=[i for i,g in enumerate(prepared) if not g]
    common={'elapsed_seconds':elapsed(),'excluded':discarded,'party_sizes':sizes,
            'passengers':sum(sizes),'max_extra_minutes':max_extra_minutes,'require_inventory':require_inventory,
            'fairness_reference':'每组在当前时间窗口及人数/库存筛选后的最快候选；不考虑共享预算竞争'}
    if empty:return common|{'status':'infeasible','reason':'部分小组没有满足人数、报价口径、余票及时间条件的候选；不会自动放宽条件',
                            'empty_request_indices':empty}
    flat=[o for g in prepared for o in g];n=len(flat);k=len(prepared);width=n+1
    prices=np.array([round(o['price']*100) for o in flat]+[0],dtype=float)
    person_time=np.array([o['duration_minutes']*o['passengers'] for o in flat]+[0],dtype=float)
    duration=np.array([o['duration_minutes'] for o in flat]+[0],dtype=float)
    extras=np.array([o['extra_minutes'] for o in flat]+[0],dtype=float)
    cheap=[min(g,key=lambda o:(round(o['price']*100),o['duration_minutes'],o['id'])) for g in prepared]
    minimum=sum(round(o['price']*100) for o in cheap);budget_cents=round(budget*100)
    if minimum>budget_cents:return common|{'status':'infeasible','reason':'在个人额外耗时上限及人数条件下预算不足',
        'minimum_cost':minimum/100,'budget_gap':(minimum-budget_cents)/100}
    rows=[];lower=[];upper=[]
    def constraint(indices,coeffs,lo=-np.inf,hi=np.inf):
        rows.append((list(indices),list(coeffs)));lower.append(lo);upper.append(hi)
    offset=0
    for g in prepared:constraint(list(range(offset,offset+len(g))),[1]*len(g),1,1);offset+=len(g)
    constraint(list(range(n)),prices[:n],hi=budget_cents)
    offset=0
    for g in prepared:
        constraint(list(range(offset,offset+len(g)))+[n],[o['extra_minutes'] for o in g]+[-1],hi=0);offset+=len(g)
    pools={};flights={}
    for j,o in enumerate(flat):pools.setdefault(stock_key(o),[]).append(j);flights.setdefault(flight_key(o),[]).append(j)
    for indices in pools.values():
        caps=[flat[j]['available_seats'] for j in indices if flat[j]['available_seats'] is not None]
        if caps:constraint(indices,[flat[j]['passengers'] for j in indices],hi=min(caps))
    for indices in flights.values():
        total_caps=[seat_count(flat[j].get('flight_available_seats')) for j in indices]
        total_caps=[x for x in total_caps if x is not None]
        known_fare_caps=[flat[j]['available_seats'] for j in indices if flat[j]['available_seats'] is not None]
        planning_cap=min(total_caps) if total_caps else max(known_fare_caps) if known_fare_caps else None
        if planning_cap is not None:constraint(indices,[flat[j]['passengers'] for j in indices],hi=planning_cap)
        # Unknown stock must not silently be reused by independent groups.
        for group_index in set(flat[j]['request_index'] for j in indices):
            unknown=[j for j in indices if flat[j]['request_index']==group_index and flat[j]['available_seats'] is None]
            parent=flat[unknown[0]].get('_allocation_group',group_index) if unknown else None
            others=[j for j in indices if flat[j].get('_allocation_group',flat[j]['request_index'])!=parent]
            if unknown and others:
                other_groups=len(set(flat[j]['request_index'] for j in others))
                constraint(unknown+others,[1]*len(unknown)+[1/other_groups]*len(others),hi=1)
    single_use={}
    for j,o in enumerate(flat):
        if o.get('_single_use'):
            single_use.setdefault((o['_allocation_group'],o['id']),[]).append(j)
    for indices in single_use.values():constraint(indices,[1]*len(indices),hi=1)
    from scipy.sparse import coo_matrix
    rr=[];cc=[];vv=[]
    for i,(indices,coeffs) in enumerate(rows):
        rr.extend([i]*len(indices));cc.extend(indices);vv.extend(coeffs)
    matrix=coo_matrix((vv,(rr,cc)),shape=(len(rows),width)).tocsc()
    base=LinearConstraint(matrix,np.array(lower),np.array(upper))
    max_vector=np.zeros(width);max_vector[-1]=1
    stages=[max_vector,person_time,prices] if objective=='fairness' else [person_time,prices] if objective=='duration' else [prices,person_time]
    bounds=Bounds(np.zeros(width),np.r_[np.ones(n),max(o['extra_minutes'] for o in flat)]);constraints=[base];solution=None;all_optimal=True
    for target in stages:
        remaining=time_limit-(time.perf_counter()-started)
        if remaining<=0:all_optimal=False;break
        attempt=milp(target,integrality=np.ones(width),bounds=bounds,constraints=constraints,
                     options={'time_limit':remaining,'mip_rel_gap':0.0})
        if attempt.x is None:
            if solution is None:return common|{'elapsed_seconds':elapsed(),'status':'infeasible' if attempt.status==2 else 'timeout' if attempt.status==1 else 'solver_error',
                'reason':'无法同时满足共享库存、同行人数、公平性上限与预算；未知库存航班不能被多个小组重复占用'}
            all_optimal=False;break
        solution=attempt.x
        if not attempt.success:all_optimal=False;break
        best=round(target@np.rint(solution))
        constraints.append(LinearConstraint(csc_matrix(target.reshape(1,-1)),best,best))
    if solution is None:return common|{'status':'timeout','reason':'求解时间用尽，未获得可验证方案','elapsed_seconds':elapsed()}
    rounded=np.rint(solution)
    if np.max(np.abs(solution-rounded))>1e-5:raise RuntimeError('非整数方案被拒绝')
    values=matrix@rounded
    if np.any(values<np.array(lower)-1e-5) or np.any(values>np.array(upper)+1e-5):raise RuntimeError('方案未通过人数、预算或库存约束复核')
    chosen=[o for j,o in enumerate(flat) if rounded[j]==1]
    if len(chosen)!=k:raise RuntimeError('方案未满足每组选择同一航班的要求')
    cost=sum(round(o['price']*100) for o in chosen);total_time=sum(o['duration_minutes'] for o in chosen)
    person_minutes=sum(o['duration_minutes']*o['passengers'] for o in chosen)
    unknown=any(o['available_seats'] is None for o in chosen);estimated=any(o['price_is_estimate'] for o in chosen)
    return common|{'status':'optimal' if all_optimal else 'feasible_limit','choices':chosen,'objective':objective,'budget':budget,
        'elapsed_seconds':elapsed(),'remaining_budget':(budget_cents-cost)/100,
        'verification_status':'needs_verification' if unknown or estimated else 'provided_data_checked',
        'unknown_inventory':unknown,'estimated_prices':estimated,'bookable_confirmed':False,
        'metrics':{'cost':cost/100,'total_duration_minutes':total_time,'total_person_minutes':person_minutes,
                   'max_extra_minutes':max(o['extra_minutes'] for o in chosen),'passengers':sum(sizes),'average_ontime':None},
        'baseline':{'cheapest':{'cost':minimum/100,'total_duration_minutes':sum(o['duration_minutes'] for o in cheap),
                    'total_person_minutes':sum(o['duration_minutes']*o['passengers'] for o in cheap)},
                    'cheapest_is_independent_lower_bound':True},
        'extra_cost_vs_cheapest':(cost-minimum)/100,'minutes_saved_vs_cheapest':sum(o['duration_minutes'] for o in cheap)-total_time,
        'candidate_counts':list(map(len,prepared)),'method':'0–1 整数规划（SciPy / HiGHS）；公平目标为最小化最大个人额外耗时',
        'limitations':['同一小组所有成员选择同一航班；各组独立，不构成连续中转。',
            '价格与库存按快照或文件提供值校验；未知余票仅能生成待核验比较，不等于座位充足或已锁位。',
            '单人价格乘人数仅为估算；多人搜索展示价的整组口径仍需核实。',
            '未提供整班余票时，取该航班最大明确舱位余票作为保守分配上限，不相加不同舱位数量；该上限不是真实整班余票。',
            '最低价基线独立选取，可能不满足小组之间的共享库存，不能当作可购买组合。',
            '未提供实际承运航班时，代码共享航班可能无法完全归并；不保证实际可售。',
            '时长为计划飞行时间，不含地面交通或候机；未使用准点率预测。']}



def solve_quotes(groups, budget, objective='duration', time_limit=10, *, party_sizes=None,
                 max_extra_minutes=None, require_inventory=False, group_modes=None):
    """Allocate locked groups as units and flexible groups as individual passengers.

    Whole-party prices cannot be divided into invented per-person fares. Flexible
    online searches therefore obtain one-adult quotes. Seat pools remain shared
    across all passengers and groups in the same MILP.
    """
    from platform_core.flight_groups import flight_key
    sizes=party_sizes if party_sizes is not None else [1]*len(groups)
    modes=group_modes if group_modes is not None else ['together']*len(groups)
    if len(sizes)!=len(groups) or any(type(n) is not int or not 1<=n<=9 for n in sizes):
        raise ValueError('每组人数必须是1至9的整数，并与出行小组数量一致')
    if len(modes)!=len(groups) or any(m not in ('together','flexible') for m in modes):
        raise ValueError('同行方式必须与小组对应，选择必须同班或可分开乘坐')
    expanded=[];unit_sizes=[];mapping=[]
    for i,(group,size,mode) in enumerate(zip(groups,sizes,modes)):
        eligible=[o for o in group if mode=='together' or o.get('price_scope','per_person')=='per_person' or
                  o.get('price_scope')=='party_total' and o.get('quoted_passengers',1)==1]
        for member in range(size if mode=='flexible' else 1):
            expanded.append([o|{'_allocation_group':i,'_single_use':mode=='flexible' and require_inventory} for o in eligible])
            unit_sizes.append(1 if mode=='flexible' else size);mapping.append((i,member+1))
    result=_solve_quote_units(expanded,budget,objective,time_limit,party_sizes=unit_sizes,
                              max_extra_minutes=max_extra_minutes,require_inventory=require_inventory)
    result.update(party_sizes=sizes,group_modes=modes,passengers=sum(sizes))
    if 'candidate_counts' in result:
        result['candidate_counts']=[next(result['candidate_counts'][u] for u,(parent,_) in enumerate(mapping) if parent==i) for i in range(len(groups))]
    if 'empty_request_indices' in result:
        result['empty_request_indices']=sorted({mapping[i][0] for i in result['empty_request_indices']})
        if any(m=='flexible' for m in modes):
            result['reason']='部分小组没有合格候选：可分开乘坐须提供单人报价，不能拆分多人整组报价；同时请检查时间、余票和个人耗时限制'
    if 'choices' not in result:return result
    merged={}
    for o in result['choices']:
        parent,member=mapping[o['request_index']]
        key=(parent,o['id'])
        if key not in merged:
            merged[key]={k:v for k,v in o.items() if not k.startswith('_')}
            merged[key].update(request_index=parent,travel_mode=modes[parent],group_passengers=sizes[parent],passenger_indices=[])
            merged[key]['price']=0;merged[key]['passengers']=0
        row=merged[key]
        row['passengers']+=o['passengers'];row['price']=round(row['price']+o['price'],2)
        row['passenger_indices'].extend([member] if modes[parent]=='flexible' else range(1,sizes[parent]+1))
    choices=list(merged.values())
    for o in choices:
        if o['travel_mode']=='flexible' and o['passengers']>1:o['price_is_estimate']=True
    if any(sum(o['passengers'] for o in choices if o['request_index']==i)!=size for i,size in enumerate(sizes)):
        raise RuntimeError('方案未满足所有成员恰好分配一次的要求')
    result['choices']=choices
    result['group_allocations']=[{'request_index':i,'passengers':sizes[i],'travel_mode':modes[i],
        'assigned_flights':len({flight_key(o) for o in choices if o['request_index']==i})} for i in range(len(groups))]
    result['split_group_count']=sum(x['assigned_flights']>1 for x in result['group_allocations'])
    result['estimated_prices']=any(o['price_is_estimate'] for o in choices)
    if result['estimated_prices']:result['verification_status']='needs_verification'
    # Flight minutes count a selected offer once; person-minutes count every member.
    result['metrics']['total_duration_minutes']=sum(o['duration_minutes'] for o in choices)
    result.pop('minutes_saved_vs_cheapest',None)
    result['limitations'][0]='每组自行选择必须同班或可分开乘坐；允许分开不强制分开，成员仍可选同班。各组独立，不构成连续中转。'
    result['limitations'].append('可分开乘坐使用单人报价逐人分配，不拆分多人整组金额；严格核验模式不重复使用同一小组的单人报价，非严格模式重复单价时标为估算。')
    result['fairness_reference']='必须同班按整组最快合格候选，可分开按单人最快合格候选；逐人检查额外耗时上限，不考虑共享预算竞争'
    return result
