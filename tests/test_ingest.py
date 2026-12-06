from services.dataset.ingest import normalized, minutes, parsed_date, STRICT_EXCLUDE

def valid_row():
    return {'出发城市':'北京','到达城市':'上海','航班班次':'TEST1','航空公司':'测试航司','日期':'2022/1/1','价格(元)':'10.01','准点率':'.8','起飞时间':'09:00','降落时间':'11:00','周六班期':'周六有班期'}

def test_missing_delay_is_unknown_and_invalid_date_not_repaired():
    row=valid_row();f=normalized('test',2,row)
    assert f['delay_minutes'] is None and f['flags']&8
    assert f['price_cents']==1001 and f['basic_valid']
    f=normalized('test',3,{**row,'日期':'2024/12/32'})
    assert f['flight_date'] is None and f['flags']&1 and not f['basic_valid']

def test_schedule_conflict_and_overnight_flags():
    f=normalized('test',2,{**valid_row(),'周六班期':'周六没有班期','起飞时间':.9,'降落时间':.1})
    assert f['flags']&2 and f['flags']&128
    assert minutes('24:00') is None and minutes('12:61') is None
    assert minutes(.5)==720 and parsed_date('2024/2/29') is not None

def test_unknown_weekday_schedule_is_not_a_strict_candidate():
    row=valid_row();row.pop('周六班期')
    f=normalized('test',2,row)
    assert f['basic_valid'] and f['flags']&512 and f['flags']&STRICT_EXCLUDE
