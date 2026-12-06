from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
import hashlib
import os
import shutil
import threading
import uuid
from fastapi import Depends, HTTPException, UploadFile, File, Query
from sqlalchemy import select, func, delete
from platform_core.auth import current_user
from platform_core.config import ROOT, STORAGE
from platform_core.web import application
from services.dataset.models import Dataset, Flight, Session, engine
from services.dataset.ingest import FLAG_NAMES, STRICT_EXCLUDE

@asynccontextmanager
async def lifespan(app):
    stop=threading.Event()
    if os.environ.get('RUN_DATASET_WORKER','true').lower()=='true':
        from services.dataset.worker import run
        threading.Thread(target=run,args=(stop,),daemon=True).start()
    yield
    stop.set()

app=application('Flightwise Dataset Management',engine,lifespan)
from services.dataset.flight_search import router as flight_search_router
app.include_router(flight_search_router)

def public(ds):
    return {'id':ds.id,'name':ds.name,'status':ds.status,'size':ds.size,'sha256':ds.sha256,'processed_rows':ds.processed_rows,'quality':ds.quality,'error':ds.error,'created_at':ds.created_at.isoformat()}

def owned(db,dataset_id,uid,ready=False):
    ds=db.get(Dataset,dataset_id)
    if ds is None or ds.owner_id!=uid: raise HTTPException(404,'找不到这个数据集')
    if ready and ds.status!='ready': raise HTTPException(409,'数据集尚未完成处理')
    return ds

def register_file(file,name,uid):
    ext=Path(name).suffix.lower()
    if ext not in ('.xlsx','.csv'): raise HTTPException(422,'请上传 .xlsx 或 UTF-8 CSV 文件')
    did=str(uuid.uuid4());target=STORAGE/f'{did}{ext}';size=0;sha=hashlib.sha256()
    try:
        with target.open('wb') as out:
            while chunk:=file.read(1024*1024):
                size+=len(chunk)
                if size>300*1024*1024: raise HTTPException(413,'文件超过 300 MB，请拆分后上传')
                out.write(chunk);sha.update(chunk)
        if not size: raise HTTPException(422,'文件为空')
        with Session.begin() as db:
            ds=Dataset(id=did,owner_id=uid,name=Path(name).name[:255],path=str(target),sha256=sha.hexdigest(),size=size,status='queued')
            db.add(ds);db.flush()
            return public(ds)
    except Exception:
        target.unlink(missing_ok=True)
        raise

@app.post('/api/datasets',status_code=202)
def upload(file: UploadFile=File(...),uid: str=Depends(current_user)):
    return register_file(file.file,file.filename or 'upload.csv',uid)

@app.post('/api/datasets/demo',status_code=202)
def demo(uid: str=Depends(current_user)):
    path=ROOT/'samples'/'flights_2022-01-01.csv'
    if not path.exists(): raise HTTPException(404,'示例数据尚未准备')
    with path.open('rb') as f: return register_file(f,'真实数据节选_2022-01-01.csv',uid)

@app.get('/api/datasets')
def datasets(uid: str=Depends(current_user)):
    with Session() as db:
        return [public(x) for x in db.scalars(select(Dataset).where(Dataset.owner_id==uid).order_by(Dataset.created_at.desc()))]

@app.get('/api/datasets/{dataset_id}')
def dataset(dataset_id:str,uid:str=Depends(current_user)):
    with Session() as db:return public(owned(db,dataset_id,uid))

@app.delete('/api/datasets/{dataset_id}')
def delete_dataset(dataset_id:str,uid:str=Depends(current_user)):
    with Session.begin() as db:
        ds=owned(db,dataset_id,uid)
        if ds.status not in ('ready','failed'):
            raise HTTPException(409,'请等待数据处理完成后再删除')
        path=Path(ds.path)
        if not path.resolve().is_relative_to(STORAGE.resolve()):
            raise HTTPException(409,'数据文件路径异常，请联系管理员')
        db.execute(delete(Flight).where(Flight.dataset_id==dataset_id))
        db.delete(ds)
    path.unlink(missing_ok=True)
    return {'deleted':dataset_id}

@app.post('/api/datasets/{dataset_id}/retry')
def retry(dataset_id:str,uid:str=Depends(current_user)):
    with Session.begin() as db:
        ds=owned(db,dataset_id,uid)
        if ds.status!='failed': raise HTTPException(409,'只有失败的导入任务可以重试')
        ds.status='queued';ds.error=None
        return public(ds)

def conditions(dataset_id,origin=None,destination=None,airline=None,date_from=None,date_to=None):
    args=[Flight.dataset_id==dataset_id,Flight.basic_valid.is_(True)]
    for value,column in [(origin,Flight.origin),(destination,Flight.destination),(airline,Flight.airline)]:
        if value:args.append(column==value)
    if date_from:args.append(Flight.flight_date>=date_from)
    if date_to:args.append(Flight.flight_date<=date_to)
    return args

def flight_json(f):
    tm=lambda v: f'{v//60:02d}:{v%60:02d}' if v is not None else None
    return {'id':f.id,'source_row':f.source_row,'origin':f.origin,'destination':f.destination,'airline':f.airline,'flight_number':f.flight_number,'aircraft':f.aircraft,'origin_airport':f.origin_airport,'destination_airport':f.destination_airport,'price':f.price_cents/100 if f.price_cents is not None else None,'ontime':f.ontime,'departure':tm(f.departure_minute),'arrival':tm(f.arrival_minute),'date':f.flight_date.isoformat() if f.flight_date else f.raw_date,'delay_minutes':f.delay_minutes,'flags':[label for bit,label in FLAG_NAMES.items() if f.flags&bit]}

@app.get('/api/datasets/{dataset_id}/options')
def options(dataset_id:str,origin:str|None=None,uid:str=Depends(current_user)):
    with Session() as db:
        owned(db,dataset_id,uid,True)
        base=conditions(dataset_id)
        origins=list(db.scalars(select(Flight.origin).where(*base).distinct().order_by(Flight.origin)))
        dest=list(db.scalars(select(Flight.destination).where(*conditions(dataset_id,origin)).distinct().order_by(Flight.destination)))
        airlines=list(db.scalars(select(Flight.airline).where(*base).distinct().order_by(Flight.airline)))
        dr=db.execute(select(func.min(Flight.flight_date),func.max(Flight.flight_date)).where(*base)).one()
        return {'origins':origins,'destinations':dest,'airlines':airlines,'date_min':str(dr[0]) if dr[0] else None,'date_max':str(dr[1]) if dr[1] else None}

@app.get('/api/datasets/{dataset_id}/summary')
def summary(dataset_id:str,origin:str|None=None,destination:str|None=None,airline:str|None=None,date_from:date|None=None,date_to:date|None=None,uid:str=Depends(current_user)):
    if date_from and date_to and date_from>date_to:raise HTTPException(422,'开始日期不能晚于结束日期')
    with Session() as db:
        ds=owned(db,dataset_id,uid,True);args=conditions(dataset_id,origin,destination,airline,date_from,date_to)
        n,price,otp,carriers,routes_from=db.execute(select(func.count(),func.avg(Flight.price_cents),func.avg(Flight.ontime),func.count(func.distinct(Flight.airline)),func.count(func.distinct(Flight.origin))).where(*args)).one()
        carriers_data=db.execute(select(Flight.airline,func.count(),func.avg(Flight.price_cents),func.avg(Flight.ontime)).where(*args).group_by(Flight.airline).order_by(func.count().desc()).limit(10)).all()
        trends=db.execute(select(Flight.flight_date,func.avg(Flight.price_cents),func.avg(Flight.ontime),func.count()).where(*args).group_by(Flight.flight_date).order_by(Flight.flight_date).limit(1100)).all()
        samples=list(db.scalars(select(Flight).where(*args).order_by(Flight.source_row).limit(300)))
        return {'dataset':public(ds),'metrics':{'records':n,'average_price':round(price/100,2) if price is not None else None,'average_ontime':otp,'airlines':carriers,'origin_cities':routes_from},'airline_comparison':[{'airline':a,'records':b,'price':round(c/100,2),'ontime':d} for a,b,c,d in carriers_data],'trends':[{'date':str(a),'price':round(b/100,2),'ontime':c,'records':d} for a,b,c,d in trends],'scatter':[{'price':f.price_cents/100,'ontime':f.ontime,'airline':f.airline,'flight':f.flight_number} for f in samples],'records':[flight_json(f) for f in samples[:30]],'notes':['均值按所选记录计算，非实际执行航班加权指标。','记录数与样本占比不代表全国航班量或真实市场份额。','散点图显示筛选结果中按源行号排序的前 300 条记录。']}

@app.get('/api/datasets/{dataset_id}/candidates')
def candidates(dataset_id:str,origin:str,destination:str,flight_date:date,departure_after:str='06:00',departure_before:str='18:00',arrival_before:str='20:00',min_ontime:float=Query(0.6,ge=0,le=1),limit:int=Query(2000,ge=1,le=2000),uid:str=Depends(current_user)):
    from services.dataset.ingest import minutes
    lower,upper,arrival=map(minutes,[departure_after,departure_before,arrival_before])
    if any(x is None for x in (lower,upper,arrival)) or lower>upper: raise HTTPException(422,'请提供有效的起飞与到达时间窗口')
    with Session() as db:
        owned(db,dataset_id,uid,True)
        args=conditions(dataset_id,origin,destination)+[Flight.flight_date==flight_date,Flight.flags.op('&')(STRICT_EXCLUDE)==0,Flight.ontime>=min_ontime,Flight.departure_minute>=lower,Flight.departure_minute<=upper,Flight.arrival_minute<=arrival]
        total=db.scalar(select(func.count()).select_from(Flight).where(*args))
        rows=db.scalars(select(Flight).where(*args).order_by(Flight.source_row).limit(limit))
        return {'total':total,'candidates':[flight_json(f) for f in rows],'strict':True}
