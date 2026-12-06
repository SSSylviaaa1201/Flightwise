from datetime import datetime
from types import SimpleNamespace
from services.analytics.report import report_html

def test_report_escapes_user_content_and_exposes_input_provenance():
    analysis=SimpleNamespace(id='test-analysis',created_at=datetime(2026,10,25),inputs={'name':'<script>alert(1)</script>','dataset_name':'<img src=x onerror=alert(2)>','dataset_sha256':'test-source-hash'},result={'status':'infeasible','reason':'<b>预算不足</b>'})
    report=report_html(analysis)
    assert '<script>alert(1)</script>' not in report
    assert '<img src=x' not in report
    assert '&lt;script&gt;' in report
    assert 'test-source-hash' in report and '输入条件与复现' in report
