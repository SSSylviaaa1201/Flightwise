from pathlib import Path
import uuid
from fastapi.testclient import TestClient
from services.profile.main import app as profile_app
from services.dataset.main import app as dataset_app
from services.dataset.ingest import process

def test_upload_processing_and_account_isolation():
    profiles=TestClient(profile_app);datasets=TestClient(dataset_app)
    def account():
        r=profiles.post('/api/profile/register',json={'email':uuid.uuid4().hex+'@local.invalid','password':'a-secure-test-password','name':'测试'})
        assert r.status_code==201
        return {'Authorization':'Bearer '+r.json()['token']}
    a,b=account(),account()
    assert datasets.get('/api/datasets').status_code==401
    sample=Path(__file__).resolve().parents[1]/'samples/flights_2022-01-01.csv'
    with sample.open('rb') as f:r=datasets.post('/api/datasets',headers=a,files={'file':(sample.name,f)})
    assert r.status_code==202,r.text
    did=r.json()['id'];process(did)
    ds=datasets.get('/api/datasets/'+did,headers=a).json()
    assert ds['status']=='ready' and ds['processed_rows']==945
    bad_dates=datasets.get('/api/datasets/'+did+'/summary',headers=a,params={'date_from':'2023-01-01','date_to':'2022-01-01'})
    assert bad_dates.status_code==422
    assert datasets.get('/api/datasets/'+did,headers=b).status_code==404
    r=datasets.get('/api/datasets/'+did+'/candidates',headers=a,params={'origin':'北京','destination':'上海','flight_date':'2022-01-01'})
    assert r.status_code==200 and r.json()['total']==7
    assert all(x['flags']==[] or '平均误点时间缺失' in x['flags'] for x in r.json()['candidates'])

def test_production_does_not_allow_shared_guest_identity(monkeypatch):
    monkeypatch.setenv('APP_ENV','production')
    profiles=TestClient(profile_app)
    assert profiles.get('/api/profile/config').json()=={'guest_enabled':False}
    assert profiles.post('/api/profile/guest').status_code==403
