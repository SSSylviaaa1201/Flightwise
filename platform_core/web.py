import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from platform_core.db import check_database

def application(title, engine, lifespan=None):
    app = FastAPI(title=title, version='0.1.0', lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=os.environ.get('CORS_ORIGINS', 'http://127.0.0.1:5173,http://localhost:5173').split(','), allow_credentials=False, allow_methods=['GET','POST','PATCH'], allow_headers=['Authorization','Content-Type'])
    @app.get('/health')
    def health():
        return {'status': 'ok', 'service': title}
    @app.get('/ready')
    def ready():
        return check_database(engine)
    return app
