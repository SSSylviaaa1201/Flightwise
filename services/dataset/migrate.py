"""Add covering query indexes to an existing dataset database without rewriting data."""
from services.dataset.models import Flight, engine

if __name__=='__main__':
    names={'ix_flight_overview_airline','ix_flight_overview_date','ix_flight_options'}
    for index in sorted(Flight.__table__.indexes,key=lambda item:item.name):
        if index.name in names:
            index.create(bind=engine,checkfirst=True)
            print('Dataset index ready:',index.name,flush=True)
