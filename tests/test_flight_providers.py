import asyncio
from datetime import datetime, timedelta, timezone
import json
from urllib.parse import parse_qs
import httpx
from fastapi.testclient import TestClient
from services.dataset import flight_search
from services.dataset.flight_providers import get_provider_status, prepare_auth, fetch_other_offers, normalize_duffel, normalize_amadeus
from services.dataset.main import app as dataset_app
from services.dataset.flight_search import save_snapshot
from services.analytics import main as analytics
from test_flight_search import account, trip, tomorrow


def duffel_response():
    return {'data': {'live_mode': False, 'offers': [{'id': 'duffel-offer', 'total_amount': '123.45', 'total_currency': 'USD',
        'expires_at': (datetime.now(timezone.utc)+timedelta(minutes=20)).isoformat(),
        'slices': [{'segments': [{'origin': {'iata_code': 'PEK'}, 'destination': {'iata_code': 'SHA'},
            'departing_at': tomorrow()+'T09:00:00', 'arriving_at': tomorrow()+'T11:00:00',
            'marketing_carrier': {'iata_code': 'MU', 'name': '测试航空'}, 'marketing_carrier_flight_number': '1234', 'stops': []}]}]}]}}


def amadeus_response():
    return {'dictionaries': {'carriers': {'MU': '测试航空'}}, 'data': [{'id': 'amadeus-offer', 'numberOfBookableSeats': 9,
        'price': {'total': '800.10', 'grandTotal': '850.20', 'currency': 'CNY'},
        'itineraries': [{'segments': [{'carrierCode': 'MU', 'number': '1234', 'numberOfStops': 0,
            'departure': {'iataCode': 'PEK', 'at': tomorrow()+'T09:00:00'},
            'arrival': {'iataCode': 'SHA', 'at': tomorrow()+'T11:00:00'}}]}]}]}


def test_duffel_request_normalization_and_test_environment(monkeypatch):
    monkeypatch.setenv('DUFFEL_ACCESS_TOKEN', 'duffel_test_unit-only')
    assert get_provider_status('duffel')['environment']=='test'
    def handler(request):
        assert str(request.url)=='https://api.duffel.com/air/offer_requests'
        assert request.headers['Duffel-Version']=='v2'
        payload=json.loads(request.content)['data']
        assert payload['slices'][0]['origin']=='PEK' and payload['passengers']==[{'type':'adult'}]
        assert payload['max_connections']==0
        return httpx.Response(201,json=duffel_response())
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await fetch_other_offers(client,'duffel',trip())
    offers,_=asyncio.run(run())
    assert offers[0]['currency']=='USD' and offers[0]['price']==123.45
    assert offers[0]['is_test'] is True and offers[0]['expires_at'] is not None
    assert normalize_duffel(duffel_response(),trip('PVG'))[0]==[]


def test_amadeus_oauth_then_search_uses_correct_host_and_total(monkeypatch):
    monkeypatch.setenv('AMADEUS_CLIENT_ID','unit-client')
    monkeypatch.setenv('AMADEUS_CLIENT_SECRET','unit-secret')
    monkeypatch.setenv('AMADEUS_ENV','test')
    requests=[]
    def handler(request):
        requests.append(request)
        assert request.url.host=='test.api.amadeus.com'
        if request.url.path.endswith('/token'):
            payload=parse_qs(request.content.decode())
            assert payload['grant_type']==['client_credentials'] and payload['client_id']==['unit-client']
            return httpx.Response(200,json={'access_token':'unit-token','expires_in':1800})
        assert request.headers['Authorization']=='Bearer unit-token'
        assert request.url.params['currencyCode']=='CNY' and request.url.params['nonStop']=='true'
        return httpx.Response(200,json=amadeus_response())
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            auth=await prepare_auth(client,'amadeus')
            return await fetch_other_offers(client,'amadeus',trip(),auth)
    offers,_=asyncio.run(run())
    assert len(requests)==2 and offers[0]['price']==850.20 and offers[0]['is_test'] is True
    assert normalize_amadeus(amadeus_response(),trip('PVG'))[0]==[]


def test_provider_switching_keeps_test_provenance(monkeypatch):
    monkeypatch.setenv('DUFFEL_ACCESS_TOKEN','duffel_test_unit-only')
    async def fake(client,provider,request,auth):
        assert provider=='duffel'
        return normalize_duffel(duffel_response(),request)
    monkeypatch.setattr(flight_search,'fetch_other_offers',fake)
    client,auth=TestClient(dataset_app),account()
    status=client.get('/api/datasets/flight-search/status',headers=auth).json()
    assert {p['provider'] for p in status['providers']}=={'serpapi','fliggy','duffel','amadeus'}
    response=client.post('/api/datasets/flight-search',headers=auth,json={'provider':'duffel','trips':[trip()]})
    assert response.status_code==201,response.text
    assert response.json()['source_type']=='test' and response.json()['provider']=='duffel'


def test_analytics_never_mixes_currencies_or_uses_expired_quotes(monkeypatch):
    datasets,client,auth=TestClient(dataset_app),TestClient(analytics.app),account()
    def source(path,authorization,params=None):
        return datasets.get(path,headers={'Authorization':authorization},params=params).json()
    monkeypatch.setattr(analytics,'source_get',source)
    usd=normalize_duffel(duffel_response(),trip())[0][0]
    cny=usd|{'id':'cny','currency':'CNY','price':800.01,'expires_at':None}
    expired=usd|{'id':'expired-cheap','price':.01,'expires_at':'2020-01-01T00:00:00Z'}
    uid=__import__('jwt').decode(auth['Authorization'][7:],options={'verify_signature':False})['sub']
    snapshot=save_snapshot(uid,[trip()],[[usd,cny,expired]],source_type='test',provider='duffel')
    response=client.post('/api/analytics/flight-optimizations',headers=auth,json={'search_id':snapshot['id'],'budget':200,'currency':'USD'})
    assert response.status_code==201,response.text
    analysis=response.json()
    assert analysis['result']['metrics']['cost']==123.45
    report=client.get('/api/analytics/optimizations/'+analysis['id']+'/report',headers=auth)
    assert '测试环境报价' in report.text and 'USD 123.45' in report.text
    overview=client.get('/api/analytics/flight-overview',headers=auth,params={'search_id':snapshot['id'],'currency':'CNY'}).json()
    assert overview['metrics']['offers']==1 and overview['metrics']['minimum_price']==800.01
