from datetime import timedelta
import logging
import threading
from sqlalchemy import select, update
from services.dataset.models import Dataset, Session
from services.dataset.ingest import process
from platform_core.db import now

log=logging.getLogger('flightwise.ingest')

def claim():
    with Session.begin() as db:
        db.execute(update(Dataset).where(Dataset.status=='processing',Dataset.heartbeat<now()-timedelta(minutes=10)).values(status='queued'))
        task=db.scalar(select(Dataset).where(Dataset.status=='queued').order_by(Dataset.created_at).limit(1))
        if task is None: return None
        result=db.execute(update(Dataset).where(Dataset.id==task.id,Dataset.status=='queued').values(status='processing',heartbeat=now()))
        return task.id if result.rowcount==1 else None

def run(stop=None):
    stop=stop or threading.Event()
    while not stop.is_set():
        task=None
        try:
            task=claim()
            if task: process(task)
        except Exception as e:
            log.exception('Dataset processing failed: %s',task)
            if task:
                with Session.begin() as db:
                    ds=db.get(Dataset,task)
                    ds.status='failed';ds.error=(str(e)[:500] if isinstance(e,(ValueError,UnicodeError)) else '导入失败，可重试；请查看服务日志中的任务编号');ds.heartbeat=now()
        if not task: stop.wait(1)

if __name__=='__main__':
    logging.basicConfig(level=logging.INFO)
    run()
