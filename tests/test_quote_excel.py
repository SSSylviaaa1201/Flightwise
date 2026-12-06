import io
import zipfile
from datetime import date
from xml.sax.saxutils import escape
from fastapi.testclient import TestClient
from services.dataset import flight_search
from services.dataset.main import app
from services.dataset.quote_files import quote_records
from test_flight_search import account,trip,supplier_body
from services.dataset.flight_provider import normalize_response

HEADERS=['origin','destination','flight_date','flight_number','airline','departure','arrival','total_price']


def workbook(day='2026-12-09',date1904=False):
    # Native Excel date/time numeric cells, including the alternative date system.
    epoch=date(1904,1,1) if date1904 else date(1899,12,30)
    serial=(date.fromisoformat(day)-epoch).days
    rows=[HEADERS,['PEK','SHA',serial,'FILE101','文件报价航司',9/24,11/24,800.01]]
    data=[]
    for i,row in enumerate(rows,1):
        cells=[]
        for j,v in enumerate(row):
            ref=f'{chr(65+j)}{i}'
            cells.append(f'<c r="{ref}"><v>{v}</v></c>' if isinstance(v,(int,float)) else f'<c r="{ref}" t="inlineStr"><is><t>{escape(v)}</t></is></c>')
        data.append(f'<row r="{i}">'+''.join(cells)+'</row>')
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
        z.writestr('_rels/.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr('xl/workbook.xml',f'<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><workbookPr date1904="{int(date1904)}"/><sheets><sheet name="报价" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr('xl/worksheets/sheet1.xml','<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'+''.join(data)+'</sheetData></worksheet>')
    return buf.getvalue()


def test_excel_native_date_and_time_both_date_systems():
    for system in (False,True):
        _,row=list(quote_records(workbook(date1904=system),'.xlsx'))[0]
        assert row['flight_date']=='2026-12-09' and row['departure']=='09:00' and row['arrival']=='11:00'
        assert row['total_price']=='800.01'


def test_file_and_api_are_separate_snapshots_and_import_never_fetches(monkeypatch):
    calls=[]
    async def supplier(client,request):
        calls.append(request)
        return normalize_response(supplier_body(),request)
    monkeypatch.setattr(flight_search,'fetch_offers',supplier)
    for key in ('FLIGGY_APP_KEY','FLIGGY_APP_SECRET','FLIGGY_SESSION','FLIGGY_SUB_CHANNEL'):
        monkeypatch.setenv(key,'unit-only')
    c,auth=TestClient(app),account()
    api=c.post('/api/datasets/flight-search',headers=auth,json={'provider':'fliggy','trips':[trip()]}).json()
    assert len(calls)==1
    uploaded=c.post('/api/datasets/flight-search/import',headers=auth,files={'file':('报价.xlsx',workbook())})
    assert uploaded.status_code==201,uploaded.text
    file=uploaded.json()
    assert file['source_type']=='offline' and file['id']!=api['id'] and len(calls)==1
    assert file['groups'][0][0]['flight_number']=='FILE101' and file['groups'][0][0]['price']==800.01
    assert c.get('/api/datasets/flight-search/'+api['id'],headers=auth).json()['groups']==api['groups']
    assert c.post('/api/datasets/flight-search/import',headers=auth,files={'file':('bad.xlsx',b'not an Excel file')}).status_code==422
    assert c.post('/api/datasets/flight-search/import',headers=auth,files={'file':('old.xls',b'old format')}).status_code==422
    assert len(calls)==1
