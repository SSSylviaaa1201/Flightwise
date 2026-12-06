"""Generate local container secrets without printing or overwriting them."""
from pathlib import Path
import argparse
import os
import secrets
root=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser(description='Generate private project secrets without overwriting an existing file')
parser.add_argument('--output', default='.env', help='Project-relative output path; use runtime/cloud.env for a separate cloud installation')
args=parser.parse_args()
path=root/args.output
if path.exists():raise SystemExit('Secret file already exists; leave it intact and review missing values manually.')
path.parent.mkdir(parents=True,exist_ok=True)
fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
with os.fdopen(fd,'w') as f:
    for key in ['JWT_SECRET','MYSQL_ROOT_PASSWORD','PROFILE_DB_PASSWORD','DATASET_DB_PASSWORD','ANALYTICS_DB_PASSWORD']:
        f.write(f'{key}={secrets.token_hex(32)}\n')
print(f'Created {path.name} with project-specific secrets; values were not printed.')
