"""Read quote CSV or the first Excel worksheet into the same import format."""
import csv
import io
from datetime import datetime, timedelta
import math
import zipfile
from lxml import etree as ET
from services.dataset.ingest import iter_xlsx, parsed_date, minutes, NS

REQUIRED={'origin','destination','flight_date','flight_number','airline','departure','arrival','total_price'}


def quote_records(data,extension):
    excel=extension=='.xlsx'
    epoch=datetime(1899,12,30)
    if excel:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist())>25*1024*1024:
                raise ValueError('Excel解压后超过25 MB，请拆分文件。')
            wb=ET.fromstring(z.read('xl/workbook.xml'),ET.XMLParser(resolve_entities=False,no_network=True))
            props=wb.find(NS+'workbookPr')
            if props is not None and props.get('date1904','').lower() in ('1','true'):
                epoch=datetime(1904,1,1)
        rows=iter_xlsx(io.BytesIO(data))
    else:
        rows=enumerate(csv.reader(io.StringIO(data.decode('utf-8-sig'))),1)
    headers=None
    count=0
    for row_number,values in rows:
        if not any(v not in (None,'') for v in values):continue
        if headers is None:
            headers=[str(v or '').strip() for v in values]
            if not REQUIRED.issubset(headers):
                raise ValueError('缺少字段，请按报价模板填写。必需：'+', '.join(sorted(REQUIRED)))
            continue
        count+=1
        if count>2000:raise ValueError('报价导入最多2000行。')
        row={k:str(v if v is not None else '').strip() for k,v in zip(headers,values) if k}
        dt=parsed_date(row.get('flight_date','').replace('T',' '))
        if dt is None and excel:
            try:
                serial=float(row.get('flight_date',''))
                if not math.isfinite(serial) or not 1<=serial<=2958465:raise ValueError()
                dt=(epoch+timedelta(days=serial)).date()
            except (ValueError,OverflowError):pass
        if dt is None:raise ValueError(f'第{row_number}行日期无效，请使用Excel日期或YYYY-MM-DD。')
        row['flight_date']=dt.isoformat()
        for key in ('departure','arrival'):
            value=minutes(row.get(key))
            if value is None:raise ValueError(f'第{row_number}行时刻无效，请使用Excel时间或HH:MM。')
            row[key]=f'{value//60:02d}:{value%60:02d}'
        yield row_number,row
