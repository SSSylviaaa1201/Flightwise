"""Render saved quote-report shapes without HTTP, databases or supplier calls."""
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
import sys

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from services.analytics.report import report_html


def analysis(result,modern=True):
    inputs={'source_type':'offline','provider':'csv','name':'Synthetic saved report',
            'quote_snapshot':'2026-12-05T00:00:00Z','dataset_sha256':'synthetic-snapshot-sha',
            'currency':'CNY','objective':'fairness'}
    if modern:inputs['group_model_version']='flexible-fair-stock-v2'
    return SimpleNamespace(id='synthetic-report',created_at=datetime(2026,12,5),inputs=inputs,result=result)


def choice():
    return {'request_index':0,'origin_airport':'北京首都','destination_airport':'上海虹桥',
            'flight_number':'SYNTHETIC100','date':'2026-12-12','departure':'08:00','arrival':'10:00',
            'price':300,'duration_minutes':120}


@pytest.mark.parametrize('metrics',['missing',None,{}, {'cost':300}])
def test_new_infeasible_without_verification_or_complete_metrics_has_no_false_legacy_label(metrics):
    result={'status':'infeasible','reason':'<b>预算及余票不足</b>'}
    if metrics!='missing':result['metrics']=metrics
    html=report_html(analysis(result))
    assert '未获得满足约束的方案' in html
    assert '旧版单人方案' not in html and '已按提供的数据检查人数和库存' not in html
    assert '&lt;b&gt;预算及余票不足&lt;/b&gt;' in html and '<b>预算及余票不足</b>' not in html
    assert '没有锁定机票或座位' in html and 'synthetic-snapshot-sha' in html


def test_infeasible_status_does_not_inherit_a_verified_label_or_metric_claim():
    html=report_html(analysis({'status':'infeasible','choices':[],
        'verification_status':'provided_data_checked','metrics':{'cost':300,'total_duration_minutes':120},
        'remaining_budget':0,'reason':'没有符合条件的航班'}))
    assert '未获得满足约束的方案' in html and '没有符合条件的航班' in html
    assert '已按提供的数据检查人数和库存' not in html and '方案比较金额CNY' not in html


def test_legacy_saved_feasible_report_keeps_its_unverified_legacy_description():
    html=report_html(analysis({'status':'optimal','choices':[choice()],
        'metrics':{'cost':300,'total_duration_minutes':120},'remaining_budget':100},modern=False))
    assert '旧版单人方案，未验证同行人数和共享库存' in html
    assert '300.00' in html and '没有锁定机票或座位' in html


def test_new_feasible_partial_result_does_not_invent_verification_or_metrics():
    html=report_html(analysis({'status':'optimal','choices':[choice()],'metrics':{'cost':300}}))
    assert '比较方案，价格或库存待核验' in html and '未保存完整方案指标' in html
    assert '旧版单人方案' not in html and '已按提供的数据检查人数和库存' not in html


def test_explicitly_checked_new_feasible_report_retains_provided_data_scope():
    html=report_html(analysis({'status':'optimal','choices':[choice()],
        'verification_status':'provided_data_checked','remaining_budget':100,
        'metrics':{'cost':300,'total_duration_minutes':120,'passengers':1,'total_person_minutes':120,'max_extra_minutes':0}}))
    assert '已按提供的数据检查人数和库存' in html and '同行总人数1人' in html
    assert '没有锁定机票或座位' in html and '不能据此承诺可售' in html
