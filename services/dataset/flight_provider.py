"""Fliggy TOP adapter: signed server-side search and a small common quote format."""
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import hashlib
import json
import os
from zoneinfo import ZoneInfo
import httpx
from platform_core.flight_groups import seat_count

METHOD = 'alitrip.btrip.flight.distribution.newflightlist'
GATEWAY = 'https://eco.taobao.com/router/rest'
DOC_URL = 'https://open.fliggy.com/docs/api.htm?apiId=63075'
SHANGHAI = ZoneInfo('Asia/Shanghai')
CONFIG_KEYS = ('FLIGGY_APP_KEY', 'FLIGGY_APP_SECRET', 'FLIGGY_SESSION', 'FLIGGY_SUB_CHANNEL')
# City codes are required by Fliggy. Exact airport selection is applied to its response.
AIRPORTS = [
    ('PEK', 'BJS', '北京', '首都'), ('PKX', 'BJS', '北京', '大兴'),
    ('SHA', 'SHA', '上海', '虹桥'), ('PVG', 'SHA', '上海', '浦东'),
    ('CAN', 'CAN', '广州', '白云'), ('SZX', 'SZX', '深圳', '宝安'),
    ('HGH', 'HGH', '杭州', '萧山'), ('NKG', 'NKG', '南京', '禄口'),
    ('CTU', 'CTU', '成都', '双流'), ('TFU', 'CTU', '成都', '天府'),
    ('CKG', 'CKG', '重庆', '江北'), ('WUH', 'WUH', '武汉', '天河'),
    ('XIY', 'SIA', '西安', '咸阳'), ('CSX', 'CSX', '长沙', '黄花'),
    ('CGO', 'CGO', '郑州', '新郑'), ('TAO', 'TAO', '青岛', '胶东'),
    ('XMN', 'XMN', '厦门', '高崎'), ('FOC', 'FOC', '福州', '长乐'),
    ('KMG', 'KMG', '昆明', '长水'), ('HAK', 'HAK', '海口', '美兰'),
    ('SYX', 'SYX', '三亚', '凤凰'), ('TSN', 'TSN', '天津', '滨海'),
    ('DLC', 'DLC', '大连', '周水子'), ('SHE', 'SHE', '沈阳', '桃仙'),
    ('HRB', 'HRB', '哈尔滨', '太平'), ('CGQ', 'CGQ', '长春', '龙嘉'),
    ('TNA', 'TNA', '济南', '遥墙'), ('NNG', 'NNG', '南宁', '吴圩'),
    ('KWE', 'KWE', '贵阳', '龙洞堡'), ('URC', 'URC', '乌鲁木齐', '地窝堡'),
    ('LHW', 'LHW', '兰州', '中川'), ('NGB', 'NGB', '宁波', '栎社'),
]
PLACES = {code: {'code': code, 'city_code': city_code, 'city': city,
                 'name': f'{city} · {name} {code}'} for code, city_code, city, name in AIRPORTS}


class ProviderError(Exception):
    def __init__(self, message, code='provider_error', status=502):
        super().__init__(message)
        self.code = code
        self.status = status


def provider_status():
    missing = [k for k in CONFIG_KEYS if not os.getenv(k, '').strip()]
    return {'provider': 'fliggy', 'name': '飞猪商旅', 'configured': not missing,
            'state': 'configured_unverified' if not missing else 'not_configured',
            'missing': missing, 'documentation': DOC_URL,
            'message': '已配置凭证，获取航班后验证权限。' if not missing else '飞猪尚未连接，请由管理员配置授权后查询。'}


def sign_top(params, secret):
    content = secret + ''.join(k + str(params[k]) for k in sorted(params) if k != 'sign') + secret
    return hashlib.md5(content.encode('utf-8')).hexdigest().upper()


def search_params(trip):
    origin, destination = PLACES[trip['origin']], PLACES[trip['destination']]
    payload = {'sub_channel': os.environ['FLIGGY_SUB_CHANNEL'],
               'dep_city_code': origin['city_code'], 'arr_city_code': destination['city_code'],
               'dep_date': trip['flight_date'], 'trip_type': '1',
               'cabin_class': '1', 'need_multi_class_price': True}
    params = {'method': METHOD, 'app_key': os.environ['FLIGGY_APP_KEY'],
              'session': os.environ['FLIGGY_SESSION'], 'sign_method': 'md5',
              'timestamp': datetime.now(SHANGHAI).strftime('%Y-%m-%d %H:%M:%S'),
              'v': '2.0', 'format': 'json',
              'param_flight_search_list_r_q': json.dumps(payload, ensure_ascii=False, separators=(',', ':'))}
    params['sign'] = sign_top(params, os.environ['FLIGGY_APP_SECRET'])
    return params


def items(value, key):
    if isinstance(value, dict):
        value = value.get(key, [])
    if isinstance(value, dict):
        return [value]
    return value if isinstance(value, list) else []


def price_cents(value):
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or amount <= 0 or amount > 1_000_000:
            return None
        return int((amount * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
    except (InvalidOperation, TypeError, ValueError):
        return None


def local_datetime(value):
    try:
        # TOP Date values may be ISO text or Unix milliseconds.
        if isinstance(value, (int, float)) or (isinstance(value, str) and value.isdigit()):
            return datetime.fromtimestamp(float(value) / 1000, SHANGHAI)
        if len(str(value)) < 16:
            return None
        dt = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return dt.replace(tzinfo=SHANGHAI) if dt.tzinfo is None else dt.astimezone(SHANGHAI)
    except (ValueError, TypeError, OverflowError, OSError):
        return None


def normalize_response(body, trip):
    if not isinstance(body, dict):
        raise ProviderError('飞猪返回了无法识别的响应，请重试。')
    if 'error_response' in body:
        error = body['error_response']
        code = str(error.get('code', 'unknown'))
        # Do not expose upstream messages: they may echo credentials or signed parameters.
        raise ProviderError(f'飞猪查询未成功（错误码 {code}），请检查应用授权和渠道权限。', code)
    result = body.get(METHOD.replace('.', '_') + '_response', {}).get('result')
    if not isinstance(result, dict) or str(result.get('success')).lower() != 'true':
        code = str((result or {}).get('result_code', 'invalid_response'))
        raise ProviderError(f'飞猪业务查询未成功（错误码 {code}），请检查日期与商旅授权。', code)
    module = result.get('module') or {}
    if not isinstance(module, dict) or 'flight_info_list' not in module:
        raise ProviderError('飞猪返回的航班列表格式不正确。')
    rows = items(module.get('flight_info_list', []), 'flight_info_d_t_o')
    offers, skipped = [], 0
    for row in rows:
        if not isinstance(row, dict):
            skipped += 1
            continue
        dep, arr = local_datetime(row.get('dep_date')), local_datetime(row.get('arr_date'))
        dep_airport, arr_airport = row.get('dep_airport_info') or {}, row.get('arr_airport_info') or {}
        # First version deliberately supports direct, same-day, adult economy flights only.
        if (not dep or not arr or not row.get('flight_no') or arr <= dep
                or dep.date().isoformat() != trip['flight_date'] or arr.date() != dep.date()
                or dep_airport.get('airport_code') != trip['origin']
                or arr_airport.get('airport_code') != trip['destination']
                or str(row.get('is_transfer', False)).lower() == 'true'
                or str(row.get('is_stop', False)).lower() == 'true'):
            skipped += 1
            continue
        cabins = items(row.get('cabin_info_list', []), 'multi_cabin_class_info')
        for cabin in cabins or [row]:
            if not isinstance(cabin, dict):
                continue
            offer = row | cabin
            # total_price is the provider's total. Do not treat a base fare as an all-in quote.
            cents = price_cents(cabin.get('total_price'))
            if cents is None or str(offer.get('remained_seat_count', '')).strip() == '0':
                skipped += 1
                continue
            airline = row.get('airline_info') or {}
            oid = str(cabin.get('ota_item_id') or '')
            cabin_code = str(offer.get('cabin') or offer.get('cabin_class') or '')
            identity = '|'.join([str(row['flight_no']), dep.isoformat(), trip['origin'], trip['destination'], oid, cabin_code, str(cents)])
            offers.append({'id': hashlib.sha256(identity.encode()).hexdigest()[:24],
                           'provider_offer_id': oid or None, 'flight_number': str(row['flight_no']),
                           'airline': str(airline.get('airline_simple_name') or airline.get('airline_name') or row.get('carrier_air_line') or '未知航司'),
                           'origin': trip['origin'], 'destination': trip['destination'],
                           'origin_airport': PLACES[trip['origin']]['name'],
                           'destination_airport': PLACES[trip['destination']]['name'],
                           'date': dep.date().isoformat(), 'departure': dep.strftime('%H:%M'), 'arrival': arr.strftime('%H:%M'),
                           'departure_at': dep.isoformat(), 'arrival_at': arr.isoformat(),
                           'duration_minutes': int((arr - dep).total_seconds() // 60),
                           'price': cents / 100, 'currency': 'CNY', 'cabin': cabin_code,
                           'seats_indicator': str(offer.get('remained_seat_count') or '未知'),
                           'conditions': str(offer.get('class_rule') or '以供应商最终确认为准')[:1500],
                           'ontime': None, 'expires_at': None,
                           'available_seats':seat_count(offer.get('remained_seat_count')),
                           'price_scope':'party_total','quoted_passengers':1,'party_price_confirmed':True,
                           'inventory_pool':cabin_code or 'economy','inventory_source':'fliggy_offer'})
    unique = {o['id']: o for o in offers}
    if len(unique) > 2000:
        raise ProviderError('返回报价超过 2000 条，请缩小查询范围。', 'too_many_offers', 422)
    return sorted(unique.values(), key=lambda x: (x['price'], x['duration_minutes'], x['departure'])), skipped


async def fetch_offers(client, trip):
    try:
        response = await client.post(GATEWAY, data=search_params(trip))
        response.raise_for_status()
        return normalize_response(response.json(), trip)
    except (httpx.RequestError, httpx.HTTPStatusError):
        raise ProviderError('暂时无法连接飞猪，请稍后重新获取航班。', 'network_error', 503) from None
    except (ValueError, TypeError):
        raise ProviderError('飞猪返回的内容无法解析，请稍后重试。') from None
