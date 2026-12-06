import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import itertools
import json
import random
import uuid
from urllib.parse import parse_qs

import httpx
import pytest
from fastapi.testclient import TestClient
from services.dataset.flight_provider import METHOD, CONFIG_KEYS, SHANGHAI, ProviderError, fetch_offers, normalize_response
from services.dataset import flight_search
from services.dataset.main import app as dataset_app
from services.dataset.models import FlightSearch, Session
from services.profile.main import app as profile_app
from services.analytics import main as analytics
from services.analytics.optimizer import solve_quotes


def tomorrow():
    return (datetime.now(SHANGHAI).date() + timedelta(days=1)).isoformat()


def trip(destination='SHA'):
    return {'origin': 'PEK', 'destination': destination, 'flight_date': tomorrow()}


def supplier_body(destination='SHA'):
    row = {'flight_no': 'MU1234', 'dep_date': tomorrow()+' 09:00:00', 'arr_date': tomorrow()+' 11:15:00',
           'dep_airport_info': {'airport_code': 'PEK'}, 'arr_airport_info': {'airport_code': destination},
           'airline_info': {'airline_name': '测试航空'}, 'ticket_price': 500, 'total_price': 650,
           'remained_seat_count': 'A', 'cabin': 'Y', 'ota_item_id': 'offer-top',
           'cabin_info_list': {'multi_cabin_class_info': [
               {'total_price': '700.01', 'cabin': 'Y', 'ota_item_id': 'offer-1', 'remained_seat_count': '2'},
               {'total_price': '800.50', 'cabin': 'M', 'ota_item_id': 'offer-2', 'remained_seat_count': '0'},
           ]}}
    return {METHOD.replace('.', '_')+'_response': {'result': {'success': True, 'module': {'flight_info_list': {'flight_info_d_t_o': [row]}}}}}


def enable_provider(monkeypatch):
    for key in CONFIG_KEYS:
        monkeypatch.setenv(key, 'test-'+key)


def account():
    response = TestClient(profile_app).post('/api/profile/register', json={
        'email': uuid.uuid4().hex+'@local.invalid', 'password': 'quote-test-password', 'name': '查询测试'})
    assert response.status_code == 201
    return {'Authorization': 'Bearer '+response.json()['token']}


def test_normalization_uses_total_airport_and_availability_without_inventing_otp():
    offers, skipped = normalize_response(supplier_body(), trip())
    assert len(offers) == 1 and skipped == 1
    assert offers[0]['price'] == 700.01  # total_price, not base fare or parent cabin's total
    assert offers[0]['provider_offer_id'] == 'offer-1'
    assert offers[0]['ontime'] is None and offers[0]['expires_at'] is None
    assert offers[0]['duration_minutes'] == 135
    assert normalize_response(supplier_body(), trip('PVG'))[0] == []
    body = supplier_body()
    row = body[METHOD.replace('.', '_')+'_response']['result']['module']['flight_info_list']['flight_info_d_t_o'][0]
    row['arr_date'] = (datetime.now(SHANGHAI).date()+timedelta(days=2)).isoformat()+' 01:00:00'
    assert normalize_response(body, trip())[0] == []


def test_signed_http_contract_and_credentials_are_not_in_public_snapshot(monkeypatch):
    enable_provider(monkeypatch)
    def handler(request):
        assert str(request.url) == 'https://eco.taobao.com/router/rest'
        params = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        sent_sign = params.pop('sign')
        text = 'test-FLIGGY_APP_SECRET'+''.join(k+params[k] for k in sorted(params))+'test-FLIGGY_APP_SECRET'
        assert sent_sign == hashlib.md5(text.encode()).hexdigest().upper()
        body = json.loads(params['param_flight_search_list_r_q'])
        assert body['dep_city_code'] == 'BJS' and body['arr_city_code'] == 'SHA'
        assert body['dep_date'] == tomorrow() and body['sub_channel'] == 'test-FLIGGY_SUB_CHANNEL'
        return httpx.Response(200, json=supplier_body())
    async def query():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await fetch_offers(client, trip())
    offers, _ = asyncio.run(query())
    assert 'FLIGGY_APP_SECRET' not in json.dumps(offers)


def test_upstream_authorization_errors_are_not_empty_flight_lists():
    with pytest.raises(ProviderError) as error:
        normalize_response({'error_response': {'code': 28, 'msg': 'secret-must-not-leak'}}, trip())
    assert '28' in str(error.value) and 'secret-must-not-leak' not in str(error.value)


def test_missing_configuration_and_invalid_dates_are_explicit(monkeypatch):
    for key in CONFIG_KEYS:
        monkeypatch.delenv(key, raising=False)
    client, auth = TestClient(dataset_app), account()
    assert client.get('/api/datasets/flight-search/status').status_code == 401
    status = client.get('/api/datasets/flight-search/status', headers=auth).json()
    fliggy = next(p for p in status['providers'] if p['provider']=='fliggy')
    assert fliggy['configured'] is False and len(fliggy['missing']) == 4
    assert client.post('/api/datasets/flight-search', headers=auth, json={'provider':'fliggy','trips': [trip()]}).status_code == 503
    assert client.post('/api/datasets/flight-search', headers=auth, json={'provider':'fliggy','trips': [trip() | {'flight_date': '2022-01-01'}]}).status_code == 422
    assert client.post('/api/datasets/flight-search', headers=auth, json={'provider':'fliggy','trips': [trip() | {'destination': 'PKX'}]}).status_code == 422


def test_search_dashboard_optimization_report_and_account_isolation(monkeypatch):
    enable_provider(monkeypatch)
    async def fake_fetch(client, request):
        return normalize_response(supplier_body(request['destination']), request)
    monkeypatch.setattr(flight_search, 'fetch_offers', fake_fetch)
    datasets, app = TestClient(dataset_app), TestClient(analytics.app)
    a, b = account(), account()
    def source(path, authorization, params=None):
        response = datasets.get(path, headers={'Authorization': authorization}, params=params)
        if response.status_code >= 400:
            from fastapi import HTTPException
            raise HTTPException(response.status_code, response.json()['detail'])
        return response.json()
    monkeypatch.setattr(analytics, 'source_get', source)
    response = datasets.post('/api/datasets/flight-search', headers=a, json={'provider':'fliggy','trips': [trip(), trip('CAN')]})
    assert response.status_code == 201, response.text
    snapshot = response.json()
    assert snapshot['source_type'] == 'live' and len(snapshot['groups']) == 2
    sid = snapshot['id']
    assert datasets.get('/api/datasets/flight-search/'+sid, headers=b).status_code == 404
    overview = app.get('/api/analytics/flight-overview', headers=a, params={'search_id': sid})
    assert overview.status_code == 200 and overview.json()['metrics']['offers'] == 2
    params = {'search_id': sid, 'budget': 1500, 'objective': 'duration'}
    assert app.post('/api/analytics/flight-optimizations', headers=b, json=params).status_code == 404
    response = app.post('/api/analytics/flight-optimizations', headers=a, json=params)
    assert response.status_code == 201, response.text
    analysis = response.json()
    assert analysis['result']['metrics']['cost'] == 1400.02
    assert analysis['result']['metrics']['average_ontime'] is None
    report = app.get('/api/analytics/optimizations/'+analysis['id']+'/report', headers=a)
    assert report.status_code == 200 and '飞猪在线查询报价' in report.text and '历史数据情景分析' not in report.text
    assert app.get('/api/analytics/optimizations/'+analysis['id']+'/report', headers=b).status_code == 404
    with Session.begin() as db:
        db.get(FlightSearch, sid).created_at = datetime.now(timezone.utc).replace(tzinfo=None)-timedelta(minutes=11)
    assert app.post('/api/analytics/flight-optimizations', headers=a, json=params).status_code == 409


def test_offline_quotes_need_no_provider_and_are_labelled(monkeypatch):
    for key in CONFIG_KEYS:
        monkeypatch.delenv(key, raising=False)
    client, auth = TestClient(dataset_app), account()
    text = 'origin,destination,flight_date,flight_number,airline,departure,arrival,total_price\n'
    text += f'PEK,SHA,{tomorrow()},MU1234,测试航空,09:00,11:00,800.01\n'
    response = client.post('/api/datasets/flight-search/import', headers=auth, files={'file': ('quotes.csv', text.encode())})
    assert response.status_code == 201, response.text
    snapshot = response.json()
    assert snapshot['source_type'] == 'offline' and snapshot['provider'] == 'csv'
    assert snapshot['groups'][0][0]['price'] == 800.01
    assert any('未经' in n for n in snapshot['notes'])
    invalid = text.replace('800.01', 'NaN')
    assert client.post('/api/datasets/flight-search/import', headers=auth, files={'file': ('quotes.csv', invalid.encode())}).status_code == 422


@pytest.mark.parametrize('objective', ['duration', 'cost'])
def test_quote_optimizer_matches_exhaustive_budget_allocation(objective):
    for seed in range(15):
        rng = random.Random(seed)
        groups = [[{'id': f'{i}-{j}', 'price': rng.randint(100, 30000)/100, 'duration_minutes': rng.randint(60, 300), 'ontime': None}
                   for j in range(3)] for i in range(3)]
        combos = list(itertools.product(*groups))
        cost = lambda c: sum(round(x['price']*100) for x in c)
        duration = lambda c: sum(x['duration_minutes'] for x in c)
        budget = min(map(cost, combos)) + 10000
        feasible = [c for c in combos if cost(c) <= budget]
        key = (lambda c: (duration(c), cost(c))) if objective == 'duration' else (lambda c: (cost(c), duration(c)))
        best = min(feasible, key=key)
        result = solve_quotes(groups, budget/100, objective)
        assert result['status'] == 'optimal' and key(result['choices']) == key(best)
    assert solve_quotes([[]], 100, objective)['status'] == 'infeasible'
    assert solve_quotes([[{'id':'a','price':100.01,'duration_minutes':60}]],100,objective)['budget_gap'] == .01
