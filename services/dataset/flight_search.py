"""API-first quote snapshots; file-based historical ingestion remains independent."""
import asyncio
import csv
from datetime import date, datetime
import hashlib
import json
import uuid
import zipfile
from pathlib import Path
from lxml import etree as ET
from typing import Literal
import httpx
from fastapi import APIRouter, Depends, HTTPException, File, UploadFile
from sqlalchemy import select
from pydantic import BaseModel, Field, model_validator
from platform_core.auth import current_user
from services.dataset.models import FlightSearch, Session
from services.dataset.flight_provider import PLACES, SHANGHAI, METHOD, ProviderError, fetch_offers, normalize_response
from services.dataset.flight_providers import PROVIDERS, get_provider_status, prepare_auth, fetch_other_offers
from services.dataset.quote_files import quote_records

router = APIRouter(prefix='/api/datasets/flight-search', tags=['Flight search'])


class FlightRequest(BaseModel):
    origin: str = Field(pattern=r'^[A-Z]{3}$')
    destination: str = Field(pattern=r'^[A-Z]{3}$')
    flight_date: date
    passengers: int = Field(default=1, ge=1, le=9, strict=True)
    travel_mode: Literal['together','flexible'] = 'together'

    @model_validator(mode='after')
    def check_route(self):
        if self.origin not in PLACES or self.destination not in PLACES:
            raise ValueError('请从列表选择支持的机场')
        if PLACES[self.origin]['city_code'] == PLACES[self.destination]['city_code']:
            raise ValueError('出发与到达城市不得相同')
        if self.flight_date < datetime.now(SHANGHAI).date():
            raise ValueError('在线查询请选择今天或未来日期，旧数据请使用历史分析')
        return self


class SearchRequest(BaseModel):
    trips: list[FlightRequest] = Field(min_length=1, max_length=10)
    provider: Literal['serpapi','fliggy','duffel','amadeus'] = 'serpapi'


def snapshot_json(s):
    return {'id': s.id, 'provider': s.provider, 'source_type': s.source_type,
            'trips': s.requests, 'groups': s.groups, 'notes': s.notes,
            'sha256': s.sha256, 'created_at': s.created_at.isoformat() + 'Z'}


def save_snapshot(uid, trips, groups, source_type='live', notes=None, provider='fliggy'):
    digest = hashlib.sha256(json.dumps({'trips': trips, 'groups': groups}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    with Session.begin() as db:
        snapshot = FlightSearch(id=str(uuid.uuid4()), owner_id=uid, provider=provider if source_type != 'offline' else 'csv',
                                source_type=source_type, requests=trips, groups=groups, notes=notes or [], sha256=digest)
        db.add(snapshot)
        db.flush()
        return snapshot_json(snapshot)


@router.get('')
def uploaded_files(uid: str = Depends(current_user)):
    """A user's reusable file library; online searches are not uploaded files."""
    with Session() as db:
        snapshots = db.scalars(select(FlightSearch).where(
            FlightSearch.owner_id == uid, FlightSearch.source_type == 'offline'
        ).order_by(FlightSearch.created_at.desc()))
        result = []
        for s in snapshots:
            name = next((note.removeprefix('导入文件：').removesuffix('。')
                         for note in s.notes if note.startswith('导入文件：')), '报价文件')
            result.append({'id': s.id, 'name': name, 'source_type': 'offline',
                           'created_at': s.created_at.isoformat() + 'Z',
                           'records': sum(map(len, s.groups)), 'trips': s.requests,
                           'currencies': sorted({o['currency'] for g in s.groups for o in g})})
        return result


@router.get('/status')
def status(uid: str = Depends(current_user)):
    return {'airports': list(PLACES.values()), 'providers': [get_provider_status(p) for p in PROVIDERS]}


@router.post('', status_code=201)
async def search(body: SearchRequest, uid: str = Depends(current_user)):
    state = get_provider_status(body.provider)
    if not state['configured']:
        raise HTTPException(503, state['message'])
    trips = [t.model_dump(mode='json') for t in body.trips]
    if body.provider == 'fliggy' and any(t['passengers'] != 1 and t['travel_mode']=='together' for t in trips):
        raise HTTPException(422, '当前飞猪接入尚未验证多人报价，请选择其他平台或上传整组报价；不会用单人价冒充多人报价。')
    semaphore = asyncio.Semaphore(3)
    async with httpx.AsyncClient(timeout=25, trust_env=False) as client:
        try:
            auth = await prepare_auth(client, body.provider)
            async def query(trip):
                async with semaphore:
                    query_trip=trip|{'passengers':1} if trip['travel_mode']=='flexible' else trip
                    return await fetch_offers(client, query_trip) if body.provider=='fliggy' else await fetch_other_offers(client, body.provider, query_trip, auth)
            results = await asyncio.gather(*(query(t) for t in trips))
        except ProviderError as e:
            raise HTTPException(e.status, str(e)) from None
    groups = [x[0] for x in results]
    if sum(map(len, groups)) > 10000:
        raise HTTPException(422, '报价总数超过 10000，请减少出行请求。')
    skipped = sum(x[1] for x in results)
    source_type = 'test' if state['environment']=='test' or any(o.get('is_test') for g in groups for o in g) else 'live'
    notes = ['每条请求为一个出行小组；必须同班按整组成人数查询，可分开则查询单人报价供逐人分配。仅经济舱直达、同日到达航班。',
             '报价为本次查询快照，确认方案前请重新获取；不同币种分别分析。',
             '未接入历史准点率服务，当前按价格和飞行时长分析。']
    if source_type=='test':
        notes.insert(0, '测试环境数据，仅供接口联调，不代表真实可购买价格。')
    if skipped:
        notes.append(f'已排除 {skipped} 条不符合机场、同日直达或完整报价要求的返回项。')
    return save_snapshot(uid, trips, groups, source_type=source_type, notes=notes, provider=body.provider)


@router.post('/import', status_code=201)
async def import_quotes(file: UploadFile = File(...), uid: str = Depends(current_user)):
    """Import a standalone quote snapshot without contacting any external provider."""
    extension=Path(file.filename or '').suffix.lower()
    if extension not in ('.csv','.xlsx'):
        raise HTTPException(422, '请上传Excel（.xlsx）或UTF-8 CSV文件；旧版.xls请先另存为.xlsx。')
    data = await file.read(2 * 1024 * 1024 + 1)
    if len(data) > 2 * 1024 * 1024:
        raise HTTPException(413, '报价文件最多 2 MB，请拆分后导入。')
    groups, trips, positions, settings = [], [], {}, {}
    try:
        for index,row in quote_records(data,extension):
            origin, destination = (row.get('origin') or '').strip().upper(), (row.get('destination') or '').strip().upper()
            if origin not in PLACES or destination not in PLACES or PLACES[origin]['city_code'] == PLACES[destination]['city_code']:
                raise HTTPException(422, f'第 {index} 行机场无效，请使用查询列表中的三字码。')
            flight_date = date.fromisoformat(row['flight_date'].strip()).isoformat()
            from platform_core.flight_groups import seat_count
            raw_passengers=(row.get('passengers') or '1').strip()
            if not raw_passengers.isdigit():raise ValueError(f'第{index}行人数必须是1至9的整数')
            passengers = int(raw_passengers)
            if not 1 <= passengers <= 9:
                raise ValueError(f'第{index}行人数必须是1至9的整数')
            group_id = (row.get('group_id') or '').strip()
            if len(group_id)>64:raise ValueError(f'第{index}行group_id超过64字，请缩短并保持唯一')
            scope = (row.get('price_scope') or 'per_person').strip()
            if scope not in ('per_person', 'party_total'):
                raise ValueError(f'第{index}行price_scope只能是per_person或party_total')
            mode=(row.get('travel_mode') or 'together').strip()
            if mode not in ('together','flexible'):raise ValueError(f'第{index}行travel_mode只能是together或flexible')
            trip = {'origin': origin, 'destination': destination, 'flight_date': flight_date,
                    'passengers': passengers, 'travel_mode': mode}
            if group_id: trip['group_id'] = group_id
            identity = (group_id, origin, destination, flight_date)
            if identity in settings and settings[identity] != (passengers,mode):
                raise ValueError(f'第{index}行同一小组的人数或同行方式不一致')
            if group_id and any(k[0] == group_id and k != identity for k in settings):
                raise ValueError(f'第{index}行group_id跨越不同航线或日期，请为不同小组使用不同标识')
            settings[identity] = (passengers,mode)
            inventory = {}
            for column in ('available_seats', 'flight_available_seats'):
                value = (row.get(column) or '').strip()
                inventory[column] = seat_count(value) if value else None
                if value and inventory[column] is None:
                    raise ValueError(f'第{index}行{column}必须为非负整数，未知请留空')
            raw = {'flight_no': row['flight_number'].strip(), 'airline_info': {'airline_name': row['airline'].strip()},
                   'dep_airport_info': {'airport_code': origin}, 'arr_airport_info': {'airport_code': destination},
                   'dep_date': flight_date + 'T' + row['departure'].strip(),
                   'arr_date': flight_date + 'T' + row['arrival'].strip(), 'total_price': row['total_price'].strip(),
                   'ota_item_id': (row.get('offer_id') or '').strip(), 'cabin': (row.get('cabin') or '经济舱').strip(),
                   'class_rule': (row.get('conditions') or '文件未提供退改签条件').strip()}
            body = {METHOD.replace('.', '_') + '_response': {'result': {'success': True, 'module': {'flight_info_list': [raw]}}}}
            offers, _ = normalize_response(body, trip)
            if not offers:
                raise HTTPException(422, f'第 {index} 行航班号、时刻或总价无效；只支持直达且同日到达的报价。')
            for offer in offers:
                offer.update(inventory | {'price_scope':scope,
                    'quoted_passengers':passengers if scope=='party_total' else 1,
                    'party_price_confirmed':True,
                    'inventory_pool':(row.get('inventory_pool') or row.get('cabin') or '经济舱').strip(),
                    'operating_flight_number':(row.get('operating_flight_number') or '').strip(),
                    'inventory_source':'user_file' if inventory['available_seats'] is not None else 'unknown'})
            key = identity
            if key not in positions:
                if len(trips) >= 10:
                    raise HTTPException(422, '一个文件最多包含10个同行小组。')
                positions[key] = len(trips)
                trips.append(trip)
                groups.append([])
            groups[positions[key]].extend(offers)
    except ValueError as e:
        raise HTTPException(422,str(e)) from None
    except (UnicodeError,csv.Error,TypeError,KeyError,IndexError,zipfile.BadZipFile,ET.XMLSyntaxError):
        raise HTTPException(422,'文件无法读取，请使用未加密的.xlsx或UTF-8 CSV，并按模板填写。') from None
    if not trips:
        raise HTTPException(422, '文件只有表头，请填写报价后再导入。')
    groups = [list({o['id']: o for o in g}.values()) for g in groups]
    return save_snapshot(uid, trips, groups, source_type='offline',
                         notes=[f'导入文件：{Path(file.filename or "报价文件").name[:255]}。',
                                '用户提供的文件报价，未经供应商在线核验；导入时间不代表报价获取时间。',
                                'group_id区分小组，passengers填人数，travel_mode选together必须同班或flexible可分开；默认必须同班。',
                                'price_scope=party_total为整组总价，per_person为单人价；多人单价乘人数只作为待核验估算。',
                                '余票只按文件提供值检查，留空代表未知，并非库存充足。'])


@router.get('/{search_id}')
def get_search(search_id: str, uid: str = Depends(current_user)):
    with Session() as db:
        snapshot = db.get(FlightSearch, search_id)
        if snapshot is None or snapshot.owner_id != uid:
            raise HTTPException(404, '找不到这次航班查询')
        return snapshot_json(snapshot)


@router.delete('/{search_id}')
def delete_file(search_id: str, uid: str = Depends(current_user)):
    with Session.begin() as db:
        snapshot = db.get(FlightSearch, search_id)
        if snapshot is None or snapshot.owner_id != uid or snapshot.source_type != 'offline':
            raise HTTPException(404, '找不到这个上传文件')
        db.delete(snapshot)
    # Analyses contain their own saved inputs and results, and remain readable.
    return {'deleted': search_id}
