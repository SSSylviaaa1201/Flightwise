from datetime import date, datetime
import uuid
import logging
import httpx
from fastapi import Depends, Header, HTTPException, Query
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field, StrictInt, model_validator
from sqlalchemy import String, DateTime, JSON, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from platform_core.auth import current_user
from platform_core.config import DATASET_URL
from platform_core.db import database, now
from platform_core.web import application
from services.analytics.optimizer import solve, solve_quotes
from services.analytics.report import report_html

engine,Session=database('analytics')
class Base(DeclarativeBase):pass
class Analysis(Base):
    __tablename__='analyses'
    id:Mapped[str]=mapped_column(String(36),primary_key=True)
    owner_id:Mapped[str]=mapped_column(String(36),index=True)
    status:Mapped[str]=mapped_column(String(30))
    inputs:Mapped[dict]=mapped_column(JSON)
    result:Mapped[dict]=mapped_column(JSON)
    created_at:Mapped[datetime]=mapped_column(DateTime,default=now)
Base.metadata.create_all(engine)
app=application('Flightwise Business Analysis',engine)

TIME_PATTERN=r'^([01]\d|2[0-3]):[0-5]\d$'
class Trip(BaseModel):
    origin:str=Field(min_length=1,max_length=80)
    destination:str=Field(min_length=1,max_length=80)
    flight_date:date
    departure_after:str=Field(default='06:00',pattern=TIME_PATTERN)
    departure_before:str=Field(default='18:00',pattern=TIME_PATTERN)
    arrival_before:str=Field(default='20:00',pattern=TIME_PATTERN)
    min_ontime:float=Field(default=0.6,ge=0,le=1)
    @model_validator(mode='after')
    def time_order(self):
        if self.departure_after>self.departure_before:raise ValueError('最早起飞时间不得晚于最晚起飞时间')
        if self.origin==self.destination:raise ValueError('出发与到达城市不得相同')
        return self
class Optimize(BaseModel):
    dataset_id:str=Field(min_length=36,max_length=36)
    name:str=Field(default='差旅预算情景',min_length=1,max_length=120)
    budget:float=Field(gt=0,le=1000000)
    trips:list[Trip]=Field(min_length=1,max_length=20)

class QuoteOptimize(BaseModel):
    search_id:str=Field(min_length=36,max_length=36)
    name:str=Field(default='团队差旅方案',min_length=1,max_length=120)
    budget:float=Field(gt=0,le=1000000)
    objective:str=Field(default='fairness',pattern='^(fairness|duration|cost)$')
    currency:str=Field(default='CNY',pattern='^[A-Z]{3}$')
    departure_after:str=Field(default='00:00',pattern=TIME_PATTERN)
    departure_before:str=Field(default='23:59',pattern=TIME_PATTERN)
    arrival_before:str=Field(default='23:59',pattern=TIME_PATTERN)
    party_sizes:list[StrictInt]|None=Field(default=None,min_length=1,max_length=10)
    group_modes:list[str]|None=Field(default=None,min_length=1,max_length=10)
    max_extra_minutes:int=Field(default=30,ge=0,le=1440,strict=True)
    require_inventory:bool=False
    arrival_deadlines:list[str]|None=Field(default=None,min_length=1,max_length=10)
    @model_validator(mode='after')
    def time_order(self):
        if self.departure_after>self.departure_before:raise ValueError('最早起飞时间不得晚于最晚起飞时间')
        import re
        if self.party_sizes and any(type(n) is not int or not 1<=n<=9 for n in self.party_sizes):
            raise ValueError('每组人数必须是1至9的整数')
        if self.group_modes and any(m not in ('together','flexible') for m in self.group_modes):
            raise ValueError('同行方式请选择必须同班或可分开乘坐')
        if self.arrival_deadlines and any(not re.fullmatch(TIME_PATTERN,t) for t in self.arrival_deadlines):
            raise ValueError('请提供有效的小组到达截止时间')
        return self

def source_get(path,authorization,params=None):
    try:
        r=httpx.get(DATASET_URL+path,headers={'Authorization':authorization},params=params,timeout=60,trust_env=False)
        if r.status_code>=400:
            try:detail=r.json().get('detail','数据服务请求失败')
            except ValueError:detail='数据服务请求失败'
            raise HTTPException(r.status_code,detail)
        return r.json()
    except httpx.RequestError as error:
        logging.getLogger(__name__).warning('Dataset request failed: %s',type(error).__name__)
        raise HTTPException(503,'数据服务暂时不可用，请稍后重试')

def public(a):
    return {'id':a.id,'status':a.status,'inputs':a.inputs,'result':a.result,'created_at':a.created_at.isoformat()}

@app.get('/api/analytics/overview')
def overview(dataset_id:str,origin:str|None=None,destination:str|None=None,airline:str|None=None,date_from:date|None=None,date_to:date|None=None,uid:str=Depends(current_user),authorization:str=Header()):
    params={k:str(v) for k,v in {'origin':origin,'destination':destination,'airline':airline,'date_from':date_from,'date_to':date_to}.items() if v}
    return source_get(f'/api/datasets/{dataset_id}/summary',authorization,params)

@app.post('/api/analytics/optimizations',status_code=201)
def optimize(body:Optimize,uid:str=Depends(current_user),authorization:str=Header()):
    ds=source_get(f'/api/datasets/{body.dataset_id}',authorization)
    if ds['status']!='ready':raise HTTPException(409,'数据集尚未完成处理')
    groups=[]
    for trip in body.trips:
        candidates=source_get(f'/api/datasets/{body.dataset_id}/candidates',authorization,trip.model_dump(mode='json'))
        if candidates['total']>2000:raise HTTPException(422,'单个请求候选超过 2000 条，请收紧筛选条件')
        groups.append(candidates['candidates'])
    if sum(map(len,groups))>10000:raise HTTPException(422,'候选总数超过 10000，请减少请求或收紧条件')
    result=solve(groups,body.budget)
    inputs=body.model_dump(mode='json')|{'dataset_name':ds['name'],'dataset_sha256':ds['sha256'],'rules_version':ds['quality'].get('rules_version'),'quality_summary':{k:ds['quality'].get(k) for k in ['rows','strict_candidate_rows','issue_counts']}}
    with Session.begin() as db:
        a=Analysis(id=str(uuid.uuid4()),owner_id=uid,status=result['status'],inputs=inputs,result=result)
        db.add(a);db.flush();return public(a)

@app.get('/api/analytics/flight-overview')
def flight_overview(search_id:str,currency:str=Query('CNY',pattern='^[A-Z]{3}$'),group_index:int|None=Query(None,ge=0),passengers:int|None=Query(None,ge=1,le=9),travel_mode:str|None=Query(None,pattern='^(together|flexible)$'),uid:str=Depends(current_user),authorization:str=Header()):
    from platform_core.flight_groups import seat_count
    snapshot=source_get(f'/api/datasets/flight-search/{search_id}',authorization)
    if group_index is not None and group_index>=len(snapshot['groups']):raise HTTPException(422,'找不到这个出行小组')
    indices=range(len(snapshot['groups'])) if group_index is None else [group_index]
    offers=[];estimated=False
    for i in indices:
        size=passengers if group_index is not None and passengers is not None else snapshot['trips'][i].get('passengers',1)
        mode=travel_mode if group_index is not None and travel_mode is not None else snapshot['trips'][i].get('travel_mode','together')
        if mode=='flexible':size=1
        for o in snapshot['groups'][i]:
            seats=seat_count(o.get('available_seats',o.get('seats_indicator')))
            scope=o.get('price_scope','per_person')
            flight_seats=seat_count(o.get('flight_available_seats'))
            if o['currency']!=currency or seats is not None and seats<size or flight_seats is not None and flight_seats<size or scope=='party_total' and o.get('quoted_passengers',1)!=size:continue
            estimated=estimated or scope!='party_total' and size>1 or o.get('party_price_confirmed') is False
            offers.append(o|{'price':o['price'] if scope=='party_total' else round(o['price']*size,2)})
    airlines=sorted(set(x['airline'] for x in offers))
    return {'search_id':search_id,'currency':currency,'estimated_prices':estimated,'metrics':{'offers':len(offers),
        'minimum_price':min((x['price'] for x in offers),default=None),
        'average_price':round(sum(x['price'] for x in offers)/len(offers),2) if offers else None,'airlines':len(airlines)},
        'airline_comparison':[{'airline':a,'price':min(x['price'] for x in offers if x['airline']==a),
            'offers':sum(x['airline']==a for x in offers)} for a in airlines]}

@app.post('/api/analytics/flight-optimizations',status_code=201)
def optimize_quotes(body:QuoteOptimize,uid:str=Depends(current_user),authorization:str=Header()):
    snapshot=source_get(f'/api/datasets/flight-search/{body.search_id}',authorization)
    # A local freshness rule, not a supplier promise of quote validity.
    from datetime import timezone
    age=(datetime.now(timezone.utc)-datetime.fromisoformat(snapshot['created_at'].replace('Z','+00:00'))).total_seconds()
    if snapshot['source_type']=='live' and age>600:
        raise HTTPException(409,'这批在线报价已超过10分钟，请重新获取航班后生成方案。')
    def unexpired(offer):
        if not offer.get('expires_at'):return True
        try:
            expires=datetime.fromisoformat(offer['expires_at'].replace('Z','+00:00'))
            if expires.tzinfo is None:expires=expires.replace(tzinfo=timezone.utc)
            return expires>datetime.now(timezone.utc)
        except (ValueError,TypeError):return False
    sizes=body.party_sizes or [t.get('passengers',1) for t in snapshot['trips']]
    modes=body.group_modes or [t.get('travel_mode','together') for t in snapshot['trips']]
    if len(modes)!=len(snapshot['groups']):raise HTTPException(422,'同行方式必须与出行小组数量一致')
    if len(sizes)!=len(snapshot['groups']) or body.arrival_deadlines and len(body.arrival_deadlines)!=len(sizes):
        raise HTTPException(422,'人数和到达截止时间必须与出行小组数量一致')
    if snapshot['source_type']!='offline' and sizes!=[t.get('passengers',1) for t in snapshot['trips']]:
        raise HTTPException(409,'同行人数已改变，请按新人数重新查询，不能重复使用旧人数的报价。')
    if snapshot['source_type']!='offline' and modes!=[t.get('travel_mode','together') for t in snapshot['trips']]:
        raise HTTPException(409,'同行方式已改变，请按新方式重新查询，不能将整组报价拆成单人报价。')
    groups=[[o for o in g if o['currency']==body.currency and unexpired(o) and body.departure_after<=o['departure']<=body.departure_before and o['arrival']<=min(body.arrival_before,body.arrival_deadlines[i] if body.arrival_deadlines else body.arrival_before)] for i,g in enumerate(snapshot['groups'])]
    result=solve_quotes(groups,body.budget,body.objective,party_sizes=sizes,
                        max_extra_minutes=body.max_extra_minutes,require_inventory=body.require_inventory,group_modes=modes)
    if snapshot['source_type']=='mock':
        result['limitations']=['所有报价和航班均为人工模拟，仅供课程演示，不能代表任何实际市场情况。']+result.get('limitations',[])
    provider_name={'serpapi':'SerpApi · Google Flights','mock':'模拟数据 MVP','fliggy':'飞猪','duffel':'Duffel','amadeus':'Amadeus','csv':'文件导入'}.get(snapshot['provider'],snapshot['provider'])
    inputs=body.model_dump(mode='json')|{'source_type':snapshot['source_type'],'provider':snapshot['provider'],
        'quote_snapshot':snapshot['created_at'],'trips':[t|{'passengers':sizes[i],'travel_mode':modes[i]} for i,t in enumerate(snapshot['trips'])],'party_sizes':sizes,'group_modes':modes,'group_model_version':'flexible-fair-stock-v2','dataset_sha256':snapshot['sha256'],
        'dataset_name':provider_name+('模拟报价' if snapshot['source_type']=='mock' else '在线报价' if snapshot['source_type']=='live' else '测试报价' if snapshot['source_type']=='test' else '离线报价'),'quote_notes':snapshot['notes']}
    with Session.begin() as db:
        a=Analysis(id=str(uuid.uuid4()),owner_id=uid,status=result['status'],inputs=inputs,result=result)
        db.add(a);db.flush();return public(a)

@app.get('/api/analytics/optimizations')
def analyses(uid:str=Depends(current_user)):
    with Session() as db:
        return [public(a) for a in db.scalars(select(Analysis).where(Analysis.owner_id==uid).order_by(Analysis.created_at.desc()).limit(50))]

@app.get('/api/analytics/optimizations/{analysis_id}')
def analysis(analysis_id:str,uid:str=Depends(current_user)):
    with Session() as db:
        a=db.get(Analysis,analysis_id)
        if a is None or a.owner_id!=uid:raise HTTPException(404,'找不到这份分析')
        return public(a)

@app.get('/api/analytics/optimizations/{analysis_id}/report',response_class=HTMLResponse)
def report(analysis_id:str,download:bool=False,uid:str=Depends(current_user)):
    with Session() as db:
        a=db.get(Analysis,analysis_id)
        if a is None or a.owner_id!=uid:raise HTTPException(404,'找不到这份分析')
        headers={'Content-Disposition':f'attachment; filename="flightwise-report-{a.id[:8]}.html"'} if download else {}
        return HTMLResponse(report_html(a),headers=headers)
