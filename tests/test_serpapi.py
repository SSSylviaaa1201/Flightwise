import asyncio
import httpx
import pytest
from services.dataset.flight_provider import ProviderError
from services.dataset.flight_providers import fetch_other_offers,normalize_serpapi
from test_flight_search import trip,tomorrow

def response():
    return {'search_metadata':{'status':'Success','id':'test-fixture','google_flights_url':'https://www.google.com/travel/flights'},
        'search_parameters':{'departure_id':'PEK','arrival_id':'SHA','outbound_date':tomorrow(),'type':'2','currency':'CNY'},
        'other_flights':[{'price':812,'flights':[{'flight_number':'MU1234','airline':'测试响应航司',
            'departure_airport':{'id':'PEK','time':tomorrow()+' 09:00'},
            'arrival_airport':{'id':'SHA','time':tomorrow()+' 11:00'}}]}]}

def test_serpapi_request_and_normalization(monkeypatch):
    monkeypatch.setenv('SERPAPI_API_KEY','unit-test-only')
    def handler(request):
        assert request.url.host=='serpapi.com'
        assert request.url.params['engine']=='google_flights'
        assert request.url.params['type']=='2' and request.url.params['currency']=='CNY'
        assert request.url.params['no_cache']=='true'
        assert request.url.params['api_key']=='unit-test-only'
        return httpx.Response(200,json=response())
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await fetch_other_offers(c,'serpapi',trip())
    offers,skipped=asyncio.run(run())
    assert skipped==0 and len(offers)==1 and offers[0]['price']==812
    assert offers[0]['ontime'] is None and offers[0]['duration_minutes']==120
    assert offers[0]['supplier_search_id']=='test-fixture'
    with pytest.raises(ProviderError):normalize_serpapi(response(),trip('CAN'))
    with pytest.raises(ProviderError):normalize_serpapi({'error':'Invalid key'},trip())
