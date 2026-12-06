import os
from pathlib import Path
import secrets

ROOT = Path(__file__).resolve().parents[1]
for line in (ROOT / '.env').read_text().splitlines() if (ROOT / '.env').exists() else []:
    if line.strip() and not line.lstrip().startswith('#') and '=' in line:
        key, value = line.split('=', 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))

RUNTIME = Path(os.environ.get('APP_RUNTIME_DIR', str(ROOT / 'runtime'))).resolve()
RUNTIME.mkdir(parents=True, exist_ok=True)
STORAGE = Path(os.environ.get('STORAGE_DIR', str(RUNTIME / 'uploads'))).resolve()
STORAGE.mkdir(parents=True, exist_ok=True)
PROFILE_URL = os.environ.get('PROFILE_URL', 'http://127.0.0.1:8011')
DATASET_URL = os.environ.get('DATASET_URL', 'http://127.0.0.1:8012')

def jwt_secret():
    value = os.environ.get('JWT_SECRET')
    if value and len(value) >= 32 and not value.startswith('replace-'):
        return value
    if os.environ.get('APP_ENV') == 'production':
        raise RuntimeError('Production requires a randomly generated JWT_SECRET of at least 32 characters')
    path = RUNTIME / 'jwt.secret'
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w') as f:
            f.write(secrets.token_hex(32))
    except FileExistsError:
        pass
    return path.read_text().strip()

JWT_SECRET = jwt_secret()
