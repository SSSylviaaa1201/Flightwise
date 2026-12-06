"""Explicit passenger, fare and stock semantics shared by ingestion and analytics."""
import re

def seat_count(value):
    if isinstance(value, bool):return None
    text=str(value).strip()
    return int(text) if re.fullmatch(r'\d{1,4}',text) else None

def flight_key(offer):
    number=offer.get('operating_flight_number') or offer.get('flight_number','')
    if not number or not offer.get('origin') or not offer.get('date'):
        return 'unidentified:'+str(offer['id'])
    return '|'.join(str(x).strip().replace(' ','').upper() for x in [
        offer.get('origin',''),offer.get('destination',''),offer.get('date',''),
        offer.get('departure',''),number])

def stock_key(offer):
    return flight_key(offer)+'|'+str(offer.get('inventory_pool') or offer.get('cabin') or 'economy').strip().upper()
