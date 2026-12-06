import os
import secrets
import uuid
from datetime import datetime
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import String, JSON, DateTime, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from platform_core.auth import current_user, hash_password, verify_password, issue_token
from platform_core.db import database, now
from platform_core.web import application

engine, Session = database('profile')
class Base(DeclarativeBase): pass
class User(Base):
    __tablename__ = 'users'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    email: Mapped[str] = mapped_column(String(160), unique=True)
    password: Mapped[str] = mapped_column(String(200))
    name: Mapped[str] = mapped_column(String(80))
    preferences: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

Base.metadata.create_all(engine)
app = application('Flightwise User Profile', engine)

@app.get('/api/profile/config')
def public_config():
    return {'guest_enabled': os.environ.get('APP_ENV') != 'production'}

class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=160)
    password: str = Field(min_length=10, max_length=128)
    name: str = Field(default='差旅管理员', min_length=1, max_length=80)

class Preferences(BaseModel):
    budget: float = Field(default=2500, gt=0, le=1000000)
    min_ontime: float = Field(default=0.6, ge=0, le=1)
    departure_after: str = Field(default='06:00', pattern=r'^([01]\d|2[0-3]):[0-5]\d$')
    departure_before: str = Field(default='18:00', pattern=r'^([01]\d|2[0-3]):[0-5]\d$')
    arrival_before: str = Field(default='20:00', pattern=r'^([01]\d|2[0-3]):[0-5]\d$')

class ProfileUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    preferences: Preferences

def public(user):
    return {'id': user.id, 'email': user.email, 'name': user.name, 'preferences': Preferences(**(user.preferences or {})).model_dump(), 'created_at': user.created_at.isoformat()}

@app.post('/api/profile/register', status_code=201)
def register(body: Credentials):
    email = body.email.strip().lower()
    if '@' not in email or len(email) > 160:
        raise HTTPException(422, '请输入有效邮箱格式')
    with Session() as db:
        user = User(id=str(uuid.uuid4()), email=email, name=body.name.strip(), password=hash_password(body.password), preferences=Preferences().model_dump())
        db.add(user)
        try: db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, '这个邮箱已经注册')
        return {'token': issue_token(user.id), 'user': public(user)}

@app.post('/api/profile/login')
def login(body: Credentials):
    with Session() as db:
        user = db.scalar(select(User).where(User.email == body.email.strip().lower()))
        if not user or not verify_password(body.password, user.password):
            raise HTTPException(401, '邮箱或密码不正确')
        return {'token': issue_token(user.id), 'user': public(user)}

@app.post('/api/profile/guest')
def guest():
    if os.environ.get('APP_ENV') == 'production':
        raise HTTPException(403, '云端请使用注册账号登录')
    with Session() as db:
        user=db.scalar(select(User).where(User.email=='demo@local.invalid'))
        if user:return {'token':issue_token(user.id),'user':public(user)}
    return register(Credentials(email='demo@local.invalid',password=secrets.token_hex(20),name='本地演示账号'))

@app.get('/api/profile/me')
def me(uid: str = Depends(current_user)):
    with Session() as db:
        user = db.get(User, uid)
        if not user: raise HTTPException(401, '账号不存在，请重新登录')
        return public(user)

@app.patch('/api/profile/me')
def update(body: ProfileUpdate, uid: str = Depends(current_user)):
    if body.preferences.departure_after > body.preferences.departure_before:
        raise HTTPException(422, '最早起飞时间不得晚于最晚起飞时间')
    with Session() as db:
        user = db.get(User, uid)
        if not user: raise HTTPException(401, '账号不存在')
        user.name = body.name.strip()
        user.preferences = body.preferences.model_dump()
        db.commit()
        return public(user)
