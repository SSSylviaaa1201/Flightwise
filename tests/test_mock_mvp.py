from fastapi.testclient import TestClient
from services.dataset.main import app
from test_flight_search import account,trip

def test_simulated_provider_is_not_a_public_data_source():
    c=TestClient(app);auth=account()
    assert c.post('/api/datasets/flight-search',headers=auth,json={'provider':'mock','trips':[trip()]}).status_code==422
    assert 'mock' not in [p['provider'] for p in c.get('/api/datasets/flight-search/status',headers=auth).json()['providers']]
