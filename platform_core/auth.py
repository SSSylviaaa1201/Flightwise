from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from platform_core.config import JWT_SECRET

bearer = HTTPBearer(auto_error=False)

def hash_password(password):
    salt = secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()
    return salt + ':' + digest

def verify_password(password, encoded):
    try:
        salt, expected = encoded.split(':', 1)
        actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False

def issue_token(user_id):
    return jwt.encode({'sub': user_id, 'exp': datetime.now(timezone.utc) + timedelta(hours=12), 'iss': 'flightwise', 'aud': 'flightwise-services'}, JWT_SECRET, algorithm='HS256')

def current_user(auth: HTTPAuthorizationCredentials | None = Depends(bearer)):
    if auth is None:
        raise HTTPException(401, '请先登录')
    try:
        return jwt.decode(auth.credentials, JWT_SECRET, algorithms=['HS256'], issuer='flightwise', audience='flightwise-services')['sub']
    except jwt.PyJWTError:
        raise HTTPException(401, '登录已过期，请重新登录')
