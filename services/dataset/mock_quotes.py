"""Deterministic synthetic offers for the course MVP. Never calls an external API."""
from datetime import datetime, timedelta
import hashlib
from services.dataset.flight_provider import PLACES, SHANGHAI


def mock_offers(trip):
    seed=int(hashlib.sha256('|'.join(trip.values()).encode()).hexdigest()[:8],16)
    base=400+(seed%5)*50
    offers=[]
    for i in range(6):
        dep=datetime.fromisoformat(trip['flight_date']).replace(hour=7+i*2,tzinfo=SHANGHAI)
        duration=230-i*20
        arr=dep+timedelta(minutes=duration)
        identity=hashlib.sha256(f'{seed}:{i}'.encode()).hexdigest()[:24]
        offers.append({'id':identity,'provider_offer_id':None,'flight_number':f'DEMO-{i+1:03d}',
            'airline':f'模拟航司{chr(65+i%3)}','origin':trip['origin'],'destination':trip['destination'],
            'origin_airport':PLACES[trip['origin']]['name'],'destination_airport':PLACES[trip['destination']]['name'],
            'date':trip['flight_date'],'departure':dep.strftime('%H:%M'),'arrival':arr.strftime('%H:%M'),
            'departure_at':dep.isoformat(),'arrival_at':arr.isoformat(),'duration_minutes':duration,
            'price':base+i*100,'currency':'CNY','cabin':'模拟经济舱','seats_indicator':'不适用',
            'conditions':'人工生成的测试报价，无真实航班、余票或退改规则，不可预订。',
            'ontime':None,'expires_at':None,'is_test':True})
    return offers
