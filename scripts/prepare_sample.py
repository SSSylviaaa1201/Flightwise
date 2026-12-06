"""Create the exact first-date excerpt from the earlier read-only source audit."""
from pathlib import Path
import csv
import json

root=Path(__file__).resolve().parents[1]
sample=json.loads((root/'analysis/first_date_sample.json').read_text())
out=root/'samples'/'flights_2022-01-01.csv'
out.parent.mkdir(exist_ok=True)
with out.open('w',encoding='utf-8-sig',newline='') as f:
    writer=csv.writer(f)
    writer.writerow(sample['headers'])
    writer.writerows(r['values'] for r in sample['rows'])
print(f'Prepared {len(sample["rows"])} actual source records: {out.name}')
