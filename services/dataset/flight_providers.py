"""Additional authorised providers, normalised to the same quote contract."""
from datetime import datetime
import hashlib
import os
import re
import httpx
from services.dataset.flight_provider import PLACES, ProviderError, provider_status, local_datetime, price_cents

PROVIDERS = {
    'serpapi': {'name': 'SerpApi · Google Flights', 'keys': ['SERPAPI_API_KEY'],
                'documentation': 'https://serpapi.com/google-flights-api'},
    'fliggy': {'name': '飞猪商旅'},
    'duffel': {'name': 'Duffel', 'keys': ['DUFFEL_ACCESS_TOKEN'],
               'documentation': 'https://duffel.com/docs/api/offer-requests'},
    'amadeus': {'name': 'Amadeus', 'keys': ['AMADEUS_CLIENT_ID', 'AMADEUS_CLIENT_SECRET'],
                'documentation': 'https://github.com/amadeus4dev/amadeus-open-api-specification/blob/main/spec/yaml/FlightOffersSearch_v2_swagger_specification.yaml'},
}


def get_provider_status(provider):
    if provider == 'fliggy':
        return provider_status() | {'environment': 'live'}
    definition = PROVIDERS[provider]
    missing = [k for k in definition['keys'] if not os.getenv(k, '').strip()]
    environment = 'live' if provider=='serpapi' else ('live' if os.getenv('DUFFEL_ACCESS_TOKEN', '').startswith('duffel_live_') else 'test') if provider == 'duffel' else (
        'live' if os.getenv('AMADEUS_ENV', 'test') == 'production' else 'test')
    return {'provider': provider, 'name': definition['name'], 'configured': not missing,
            'state': 'configured_unverified' if not missing else 'not_configured', 'environment': environment,
            'missing': missing, 'documentation': definition['documentation'],
            'message': f"{definition['name']}尚未连接，请管理员配置授权后查询。" if missing else
                       ('已配置测试环境，返回结果仅供联调。' if environment == 'test' else '已配置正式凭证，获取航班后验证权限。')}


def make_offer(provider, trip, oid, flight, airline, dep_airport, arr_airport, departure, arrival,
               total, currency, cabin='经济舱', conditions='', expires_at=None, is_test=False):
    dep, arr = local_datetime(departure), local_datetime(arrival)
    cents = price_cents(total)
    if (dep_airport != trip['origin'] or arr_airport != trip['destination'] or not flight
            or not dep or not arr or arr <= dep or arr.date() != dep.date()
            or dep.date().isoformat() != trip['flight_date'] or cents is None
            or not re.fullmatch(r'[A-Z]{3}', str(currency))):
        return None
    passengers=trip.get('passengers',1)
    identity = '|'.join([provider, str(oid), flight, departure, str(total), currency,str(passengers)])
    return {'id': hashlib.sha256(identity.encode()).hexdigest()[:24], 'provider_offer_id': str(oid) or None,
            'flight_number': flight, 'airline': airline, 'origin': trip['origin'], 'destination': trip['destination'],
            'origin_airport': PLACES[trip['origin']]['name'], 'destination_airport': PLACES[trip['destination']]['name'],
            'date': dep.date().isoformat(), 'departure': dep.strftime('%H:%M'), 'arrival': arr.strftime('%H:%M'),
            'departure_at': dep.isoformat(), 'arrival_at': arr.isoformat(), 'duration_minutes': int((arr-dep).total_seconds()//60),
            'price': cents/100, 'currency': currency, 'cabin': cabin, 'conditions': conditions[:1500] or '退改与行李以供应商最终确认为准',
            'seats_indicator': '未知', 'available_seats':None,
            'price_scope':'party_total','quoted_passengers':passengers,
            'party_price_confirmed':provider!='serpapi' or passengers==1,
            'inventory_source':'unknown',
            'ontime': None, 'expires_at': expires_at, 'is_test': is_test}


def normalize_duffel(body, trip):
    data = body.get('data')
    if not isinstance(data, dict) or not isinstance(data.get('offers'), list):
        raise ProviderError('Duffel没有返回有效报价列表，请检查权限或稍后重试。')
    offers, skipped = [], 0
    for item in data['offers']:
        slices = item.get('slices', [])
        segments = slices[0].get('segments', []) if len(slices) == 1 else []
        if len(segments) != 1 or segments[0].get('stops'):
            skipped += 1
            continue
        if trip.get('passengers',1)>1 and len(item.get('passengers') or data.get('passengers') or [])!=trip['passengers']:
            skipped+=1;continue
        segment = segments[0]
        carrier = segment.get('marketing_carrier') or segment.get('operating_carrier') or {}
        number = segment.get('marketing_carrier_flight_number') or segment.get('operating_carrier_flight_number') or ''
        conditions = item.get('conditions') or {}
        descriptions = []
        for key, label in [('refund_before_departure', '起飞前退票'), ('change_before_departure', '起飞前改签')]:
            rule = conditions.get(key)
            if isinstance(rule, dict):
                descriptions.append(label + ('允许' if rule.get('allowed') else '不允许') +
                                    (f"；费用 {rule['penalty_currency']} {rule['penalty_amount']}" if rule.get('penalty_amount') and rule.get('penalty_currency') else ''))
        offer = make_offer('duffel', trip, item.get('id', ''), str(carrier.get('iata_code') or '')+str(number),
            str(carrier.get('name') or carrier.get('iata_code') or '未知航司'),
            (segment.get('origin') or {}).get('iata_code'), (segment.get('destination') or {}).get('iata_code'),
            segment.get('departing_at', ''), segment.get('arriving_at', ''), item.get('total_amount'), item.get('total_currency'),
            conditions='；'.join(descriptions), expires_at=item.get('expires_at'), is_test=data.get('live_mode') is not True)
        if offer:
            offers.append(offer)
        else:
            skipped += 1
    return offers, skipped


def normalize_amadeus(body, trip):
    if not isinstance(body.get('data'), list):
        raise ProviderError('Amadeus没有返回有效报价列表，请检查权限或稍后重试。')
    offers, skipped = [], 0
    carriers = (body.get('dictionaries') or {}).get('carriers') or {}
    for item in body['data']:
        routes = item.get('itineraries', [])
        segments = routes[0].get('segments', []) if len(routes) == 1 else []
        if len(segments) != 1 or segments[0].get('numberOfStops', 0) or item.get('numberOfBookableSeats', 1) == 0:
            skipped += 1
            continue
        if trip.get('passengers',1)>1 and len(item.get('travelerPricings') or [])!=trip['passengers']:
            skipped+=1;continue
        segment, price = segments[0], item.get('price') or {}
        origin, destination = segment.get('departure') or {}, segment.get('arrival') or {}
        code = str(segment.get('carrierCode') or '')
        offer = make_offer('amadeus', trip, item.get('id', ''), code+str(segment.get('number') or ''),
            str(carriers.get(code) or code), origin.get('iataCode'), destination.get('iataCode'), origin.get('at', ''), destination.get('at', ''),
            price.get('grandTotal') or price.get('total'), price.get('currency'), is_test=get_provider_status('amadeus')['environment']=='test')
        if offer:
            from platform_core.flight_groups import seat_count
            offer['available_seats']=seat_count(item.get('numberOfBookableSeats'))
            offer['inventory_source']='amadeus_offer' if offer['available_seats'] is not None else 'unknown'
            fare=(item.get('travelerPricings') or [{}])[0].get('fareDetailsBySegment') or [{}]
            offer['inventory_pool']=fare[0].get('class') or 'economy'
            offers.append(offer)
        else:
            skipped += 1
    return offers, skipped


async def prepare_auth(client, provider):
    if provider != 'amadeus':
        return None
    host = 'https://api.amadeus.com' if get_provider_status(provider)['environment']=='live' else 'https://test.api.amadeus.com'
    try:
        response = await client.post(host+'/v1/security/oauth2/token', data={
            'grant_type': 'client_credentials', 'client_id': os.environ['AMADEUS_CLIENT_ID'], 'client_secret': os.environ['AMADEUS_CLIENT_SECRET']})
        response.raise_for_status()
        token = response.json().get('access_token')
        if not token:
            raise ProviderError('Amadeus授权失败，请检查应用凭证。', 'authorization_failed')
        return {'host': host, 'token': token}
    except (httpx.HTTPError, ValueError):
        raise ProviderError('Amadeus授权失败或连接超时，请检查应用凭证与网络。', 'authorization_failed', 503) from None


async def fetch_other_offers(client, provider, trip, auth=None):
    try:
        if provider=='serpapi':
            response=await client.get('https://serpapi.com/search.json',params={
                'api_key':os.environ['SERPAPI_API_KEY'],'engine':'google_flights',
                'departure_id':trip['origin'],'arrival_id':trip['destination'],
                'outbound_date':trip['flight_date'],'type':'2','adults':trip.get('passengers',1),'travel_class':1,
                'currency':'CNY','hl':'zh-cn','stops':1,'no_cache':'true'},timeout=60)
            response.raise_for_status()
            return normalize_serpapi(response.json(),trip)
        if provider == 'duffel':
            response = await client.post('https://api.duffel.com/air/offer_requests',
                headers={'Authorization': 'Bearer '+os.environ['DUFFEL_ACCESS_TOKEN'], 'Duffel-Version': 'v2'},
                json={'data': {'slices': [{'origin': trip['origin'], 'destination': trip['destination'], 'departure_date': trip['flight_date']}],
                               'passengers': [{'type': 'adult'} for _ in range(trip.get('passengers',1))], 'cabin_class': 'economy', 'max_connections': 0}})
            response.raise_for_status()
            return normalize_duffel(response.json(), trip)
        response = await client.get(auth['host']+'/v2/shopping/flight-offers',
            headers={'Authorization': 'Bearer '+auth['token']}, params={
                'originLocationCode': trip['origin'], 'destinationLocationCode': trip['destination'],
                'departureDate': trip['flight_date'], 'adults': trip.get('passengers',1), 'travelClass': 'ECONOMY',
                'nonStop': 'true', 'currencyCode': 'CNY', 'max': 250})
        response.raise_for_status()
        return normalize_amadeus(response.json(), trip)
    except (httpx.HTTPError, ValueError, TypeError):
        raise ProviderError(f"{PROVIDERS[provider]['name']}查询失败，请检查授权、额度和网络后重试。", 'upstream_error', 503) from None


def normalize_serpapi(body,trip):
    if body.get('error') or (body.get('search_metadata') or {}).get('status')!='Success':
        raise ProviderError('SerpApi查询未成功，请检查API Key、免费额度或稍后重试。')
    params=body.get('search_parameters') or {}
    if str(params.get('adults',1)) != str(trip.get('passengers',1)):
        raise ProviderError('供应商返回的成人数不匹配，未使用单人报价替代多人报价。')
    if (params.get('departure_id')!=trip['origin'] or params.get('arrival_id')!=trip['destination']
            or params.get('outbound_date')!=trip['flight_date'] or str(params.get('type'))!='2'
            or params.get('currency')!='CNY'):
        raise ProviderError('供应商返回的行程、日期、单程类型或币种不匹配，未导入报价。')
    offers,skipped=[],0
    for item in (body.get('best_flights') or [])+(body.get('other_flights') or []):
        flights=item.get('flights') or []
        if len(flights)!=1 or item.get('layovers'):
            skipped+=1
            continue
        f=flights[0];dep=f.get('departure_airport') or {};arr=f.get('arrival_airport') or {}
        offer=make_offer('serpapi',trip,'',str(f.get('flight_number') or ''),str(f.get('airline') or '未知航司'),
            dep.get('id'),arr.get('id'),dep.get('time',''),arr.get('time',''),item.get('price'),'CNY',
            conditions='来自Google Flights搜索报价，行李及退改规则需在预订渠道确认。')
        if offer:
            offer['source_url']=(body.get('search_metadata') or {}).get('google_flights_url')
            offer['supplier_search_id']=(body.get('search_metadata') or {}).get('id')
            offer['supplier_processed_at']=(body.get('search_metadata') or {}).get('processed_at')
            if trip.get('passengers',1)>1:
                offer['conditions']+=' 已按同行人数搜索；返回price仅作搜索展示价，整组价格口径与库存需进一步核验。'
            offers.append(offer)
        else:skipped+=1
    return list({o['id']:o for o in offers}.values()),skipped
