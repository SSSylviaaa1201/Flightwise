"""Streaming ingestion. Keep raw files and row lineage; never invent missing observations."""
from collections import Counter
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
import csv
import hashlib
import math
import re
import zipfile
from lxml import etree as ET
from sqlalchemy import delete, insert, select, func, update
from services.dataset.models import Dataset, Flight, Session
from platform_core.db import now

HEADERS = ['出发城市','出发城市y','出发城市x','到达城市','到达城市y','到达城市x','里程（公里）','航班班次','航空公司','机型','起飞机场','起飞机场y','起飞机场x','降落机场','降落机场y','降落机场x','准点率','平均误点时间','周一班期','周二班期','周三班期','周四班期','周五班期','周六班期','周日班期','城市_x','出发省份','城市_y','到达省份','起飞时间','降落时间','日期','价格(元)','人数']
ENGLISH = ['DepartureCity','DepartureCityY','DepartureCityX','ArrivalCity','ArrivalCityY','ArrivalCityX','DistanceKm','FlightNumber','Airline','AircraftType','DepartureAirport','DepartureAirportY','DepartureAirportX','ArrivalAirport','ArrivalAirportY','ArrivalAirportX','OnTimeRate','AvgDelayTime','MondaySchedule','TuesdaySchedule','WednesdaySchedule','ThursdaySchedule','FridaySchedule','SaturdaySchedule','SundaySchedule','City_x','DepartureProvince','City_y','ArrivalProvince','DepartureTime','ArrivalTime','Date','Price','PassengerCount']
FLAG_NAMES = {1:'非法日期',2:'日期与班期冲突',4:'里程缺失或非正数',8:'平均误点时间缺失',16:'坐标不完整',32:'候选键存在多条记录',64:'关键字段无效',128:'可能跨日到达',256:'时刻无效',512:'班期信息缺失或不可识别'}
STRICT_EXCLUDE = 1 | 2 | 32 | 64 | 128 | 256 | 512
NS = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'

def number(x):
    try:
        n = float(x)
        return n if math.isfinite(n) else None
    except (ValueError, TypeError): return None

def parsed_date(x):
    if isinstance(x, (date, datetime)): return x.date() if isinstance(x, datetime) else x
    try: return date.fromisoformat(str(x).strip().replace('/', '-').split(' ')[0])
    except (ValueError, TypeError):
        try:
            y,m,d = map(int, re.split(r'[-/]', str(x).strip()))
            return date(y,m,d)
        except (ValueError, TypeError): return None

def minutes(x):
    if x in (None, ''): return None
    n = number(x)
    if n is not None:
        return round(n * 1440) % 1440 if 0 <= n < 1 else None
    try:
        parts = str(x).strip().split(':')
        if len(parts) not in (2,3): return None
        h,m = int(parts[0]),int(parts[1])
        sec = int(parts[2]) if len(parts)==3 else 0
        return h*60+m if 0<=h<24 and 0<=m<60 and 0<=sec<60 else None
    except ValueError: return None

def delay(x):
    if x in (None, ''): return None
    n = number(str(x).strip().removesuffix('分钟'))
    return n if n is not None and n >= 0 else None

def cents(x):
    try:
        n = Decimal(str(x))
        if not n.is_finite() or not 0 < n <= 1000000: return None
        return int((n * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
    except (InvalidOperation, ValueError, TypeError): return None

def weekly(x):
    s = str(x or '').strip().lower()
    if '没有' in s or s in ('0','false','no'): return '0'
    if '有班' in s or s in ('1','true','yes'): return '1'
    return '?'

def iter_xlsx(path):
    with zipfile.ZipFile(path) as z:
        if sum(i.file_size for i in z.infolist()) > 3_000_000_000:
            raise ValueError('Excel 解压后超过 3 GB 限制，请拆分文件')
        parser = ET.XMLParser(resolve_entities=False, no_network=True)
        strings = [''.join(x.itertext()) for x in ET.fromstring(z.read('xl/sharedStrings.xml'), parser).findall(NS+'si')] if 'xl/sharedStrings.xml' in z.namelist() else []
        wb = ET.fromstring(z.read('xl/workbook.xml'), parser)
        sheets = wb.find(NS+'sheets')
        if sheets is None or not len(sheets): raise ValueError('工作簿没有数据工作表')
        rid = sheets[0].get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')
        rels = ET.fromstring(z.read('xl/_rels/workbook.xml.rels'), parser)
        target = next((e.get('Target') for e in rels if e.get('Id') == rid), None)
        if target is None: raise ValueError('无法识别第一个工作表')
        member = target.lstrip('/') if target.startswith('/') else 'xl/'+target
        if '..' in member.split('/'): raise ValueError('不支持的工作表路径')
        with z.open(member) as f:
            for _, row in ET.iterparse(f, events=('end',), tag=NS+'row', resolve_entities=False, no_network=True):
                values = [None]*64
                for cell in row:
                    col = 0
                    for c in cell.get('r','').rstrip('0123456789'): col=col*26+ord(c)-64
                    if not 1 <= col <= 64: continue
                    v = cell.find(NS+'v')
                    x = v.text if v is not None else None
                    if cell.get('t') == 's' and x is not None: x = strings[int(x)]
                    elif cell.get('t') == 'inlineStr': x = ''.join(cell.itertext())
                    values[col-1] = x
                yield int(row.get('r')), values
                row.clear()
                while row.getprevious() is not None: del row.getparent()[0]

def iter_records(path):
    if Path(path).suffix.lower()=='.xlsx':
        rows = iter_xlsx(path)
    else:
        def csv_rows():
            csv.field_size_limit(100000)
            with open(path, encoding='utf-8-sig', newline='') as f:
                for i,row in enumerate(csv.reader(f),1): yield i,row
        rows=csv_rows()
    headers = None
    for row_num, values in rows:
        if not any(v not in (None,'') for v in values): continue
        if headers is None:
            incoming = [str(v or '').strip() for v in values]
            aliases = dict(zip(ENGLISH,HEADERS))
            incoming = [aliases.get(x,x) for x in incoming]
            incoming = ['平均误点时间' if x=='误点时间' else x for x in incoming]
            required = ['出发城市','到达城市','航班班次','航空公司','准点率','起飞时间','降落时间','日期','价格(元)']
            absent = [x for x in required if x not in incoming]
            if absent: raise ValueError('缺少必要列：'+'、'.join(absent))
            headers = incoming
            continue
        if row_num > 1_200_001: raise ValueError('单文件最多支持 120 万条记录')
        record = dict(zip(headers,values))
        yield row_num, record

def normalized(dataset_id, source_row, r):
    text = lambda k: str(r.get(k) or '').strip()
    flags = 0
    dt = parsed_date(r.get('日期'))
    dep,arr = minutes(r.get('起飞时间')),minutes(r.get('降落时间'))
    price,otp = cents(r.get('价格(元)')),number(r.get('准点率'))
    if otp is not None and not 0<=otp<=1: otp=None
    dist,late = number(r.get('里程（公里）')),delay(r.get('平均误点时间'))
    if dt is None: flags |= 1
    schedule = ''.join(weekly(r.get(f'周{d}班期')) for d in '一二三四五六日')
    if dt and schedule[dt.weekday()]=='0': flags |= 2
    if dt and schedule[dt.weekday()]=='?': flags |= 512
    if dist is None or dist<=0: flags |= 4;dist=None
    if late is None: flags |= 8
    olat,olon,dlat,dlon = [number(r.get(k)) for k in ['出发城市y','出发城市x','到达城市y','到达城市x']]
    if any(x is None for x in (olat,olon,dlat,dlon)): flags |= 16
    if dep is None or arr is None: flags |= 256
    elif arr<dep: flags |= 128
    valid = bool(dt and price is not None and otp is not None and dep is not None and arr is not None and text('出发城市') and text('到达城市') and text('航班班次') and text('航空公司'))
    if not valid: flags |= 64
    key = repr((text('日期'),text('航班班次'),text('起飞机场'),text('降落机场'),dep))
    return {'dataset_id':dataset_id,'source_row':source_row,'origin':text('出发城市')[:80],'destination':text('到达城市')[:80],'airline':text('航空公司')[:80],'flight_number':text('航班班次')[:40],'aircraft':text('机型')[:80],'origin_airport':text('起飞机场')[:120],'destination_airport':text('降落机场')[:120],'origin_province':text('出发省份')[:80] or None,'destination_province':text('到达省份')[:80] or None,'origin_lat':olat,'origin_lon':olon,'destination_lat':dlat,'destination_lon':dlon,'distance_km':dist,'ontime':otp,'delay_minutes':late,'departure_minute':dep,'arrival_minute':arr,'flight_date':dt,'raw_date':text('日期')[:80],'price_cents':price,'people_raw':int(number(r.get('人数'))) if number(r.get('人数')) is not None else None,'schedule':schedule,'flags':flags,'candidate_key':hashlib.md5(key.encode()).hexdigest(),'basic_valid':valid}

def process(dataset_id):
    with Session() as db:
        ds = db.get(Dataset,dataset_id)
        if ds is None: return
        path = ds.path
        ds.processed_rows=0;ds.quality={};ds.error=None
        db.execute(delete(Flight).where(Flight.dataset_id==dataset_id));db.commit()
    counts=Counter();examples={};batch=[];total=0;basic=0
    for source_row,r in iter_records(path):
        f=normalized(dataset_id,source_row,r)
        total+=1;basic+=int(f['basic_valid'])
        for bit,label in FLAG_NAMES.items():
            if f['flags'] & bit:
                counts[label]+=1
                if len(examples.setdefault(label,[]))<3: examples[label].append({'source_row':source_row,'flight':f['flight_number'],'raw_date':f['raw_date']})
        batch.append(f)
        if len(batch)>=4000:
            with Session.begin() as db:
                db.execute(insert(Flight),batch)
                db.execute(update(Dataset).where(Dataset.id==dataset_id).values(processed_rows=total,heartbeat=now()))
            batch=[]
    if batch:
        with Session.begin() as db: db.execute(insert(Flight),batch)
    if not total: raise ValueError('文件中没有数据记录')
    with Session() as db:
        keys = list(db.scalars(select(Flight.candidate_key).where(Flight.dataset_id==dataset_id,Flight.basic_valid.is_(True)).group_by(Flight.candidate_key).having(func.count()>1)))
        duplicate_rows=0
        for i in range(0,len(keys),500):
            result=db.execute(update(Flight).where(Flight.dataset_id==dataset_id,Flight.candidate_key.in_(keys[i:i+500])).values(flags=Flight.flags.op('|')(32)))
            duplicate_rows+=result.rowcount
        if duplicate_rows: counts[FLAG_NAMES[32]]=duplicate_rows
        strict=db.scalar(select(func.count()).select_from(Flight).where(Flight.dataset_id==dataset_id,Flight.basic_valid.is_(True),Flight.flags.op('&')(STRICT_EXCLUDE)==0))
        ds=db.get(Dataset,dataset_id)
        ds.status='ready';ds.processed_rows=total;ds.heartbeat=now()
        ds.quality={'rows':total,'basic_valid_rows':basic,'strict_candidate_rows':strict,'issue_counts':dict(counts),'examples':examples,'duplicate_key_groups':len(keys),'rules_version':'2026-10-25-v1','notes':['质量问题可在同一行重叠，计数不能相加作为删除行数。','平均误点时间缺失保持未知；人数不作为实际客流。','严格候选排除班期冲突、候选键重复、无效日期和时刻、可能跨日记录。']}
        db.commit()
