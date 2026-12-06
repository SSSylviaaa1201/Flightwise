from html import escape
import json

def report_html(analysis):
    if analysis.inputs.get('source_type') in ('live','offline','test','mock'):
        return quote_report_html(analysis)
    result=analysis.result
    inp=analysis.inputs
    title=escape(inp.get('name','差旅方案分析报告'))
    metric=result.get('metrics',{})
    choices=result.get('choices',[])
    rows=''.join('<tr>'+''.join(f'<td>{escape(str(v))}</td>' for v in [i+1,x['origin']+' → '+x['destination'],x['flight_number'],x['date'],x['departure']+'–'+x['arrival'],f"¥{x['price']:,.2f}",f"{x['ontime']:.1%}",x['source_row']])+'</tr>' for i,x in enumerate(choices))
    notes=''.join(f'<li>{escape(str(s))}</li>' for s in result.get('limitations',[]))
    findings=(f'参考总成本为 ¥{metric["cost"]:,.2f}，预算余额 ¥{result["remaining_budget"]:,.2f}，平均表列准点率为 {metric["average_ontime"]:.2%}。相对最低参考成本方案，增加参考成本 ¥{result["extra_cost_vs_cheapest"]:,.2f}，输入准点率指标提高 {result["ontime_gain_percentage_points"]:.2f} 个百分点。' if choices else result.get('reason','未获得可行方案'))
    pretty=escape(json.dumps(inp,ensure_ascii=False,indent=2))
    return f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title><style>body{{font:15px/1.8 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;color:#172a40;max-width:1000px;margin:48px auto;padding:0 24px}}h1{{font-size:28px}}h2{{font-size:18px;margin-top:32px}}.meta{{color:#66758a}}table{{border-collapse:collapse;width:100%;font-size:13px}}td,th{{border-bottom:1px solid #dce3eb;padding:10px;text-align:left}}th{{background:#edf3f9}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;background:#f3f6fa;padding:18px;font-size:12px}}button{{padding:10px 20px;background:#2058a7;color:white;border:0;border-radius:6px;cursor:pointer}}@media print{{body{{margin:0;max-width:none;font-size:11pt}}button{{display:none}}table{{font-size:9pt}}tr{{break-inside:avoid}}}}@page{{size:A4;margin:20mm}}</style></head><body><button onclick="window.print()">打印或另存为 PDF</button><p class="meta">航策 Flightwise · 历史数据情景分析</p><h1>{title}</h1><p class="meta">生成时间（UTC）：{analysis.created_at.isoformat()}<br>分析编号：{analysis.id}<br>数据集：{escape(str(inp.get('dataset_name','')))}<br>数据版本 SHA-256：{escape(str(inp.get('dataset_sha256','')))}</p><h2>分析发现与业务含义</h2><p>{escape(findings)}</p><p>该结果用于比较给定数据和约束下的预算分配方案。是否接受增加成本所换取的指标改善，应由差旅管理员结合实际业务要求判断。</p><h2>推荐组合</h2><p>求解状态：{escape(result.get('status','unknown'))}；方法：{escape(result.get('method','无可行解'))}</p><table><thead><tr><th>请求</th><th>航线</th><th>航班</th><th>日期</th><th>表列时刻</th><th>参考价格</th><th>表列准点率</th><th>源行号</th></tr></thead><tbody>{rows or '<tr><td colspan="8">无可行方案</td></tr>'}</tbody></table><h2>限制</h2><ul>{notes}<li>人数未参与真实客流、库存或客座率计算；缺失延误时间保持未知。</li><li>严格候选排除了日期与班期冲突、候选键重复、无效或可能跨日的时刻记录；排除规则会影响覆盖范围。</li></ul><h2>输入条件与复现</h2><pre>{pretty}</pre><p class="meta">数据来源说明：<a href="https://bbs.pinggu.org/thread-15859491-1-1.html">经管之家数据介绍帖</a>。发布者标注上游来源为航旅纵横；统计口径限制需结合数据字典阅读。</p></body></html>'''


def quote_report_html(analysis):
    inp,result=analysis.inputs,analysis.result
    esc=lambda v:escape(str(v))
    provider_name={'serpapi':'SerpApi · Google Flights','fliggy':'飞猪','duffel':'Duffel','amadeus':'Amadeus','csv':'文件'}.get(inp.get('provider'),'供应商')
    source=provider_name+'在线查询报价' if inp['source_type']=='live' else provider_name+'测试环境报价（非真实票价）' if inp['source_type']=='test' else '用户导入离线报价（未经在线核验）'
    currency=inp.get('currency','CNY');modern=bool(inp.get('group_model_version')) or 'verification_status' in result
    has_plan=result.get('status')!='infeasible' and bool(result.get('choices'))
    verification=('未获得满足约束的方案' if modern and not has_plan else
                  '旧版单人方案，未验证同行人数和共享库存' if not modern else
                  '已按提供的数据检查人数和库存' if result.get('verification_status')=='provided_data_checked' else '比较方案，价格或库存待核验')
    rows=''
    for x in result.get('choices',[]):
        people=x.get('passengers',1)
        stock='未知，待核验' if x.get('available_seats') is None else f"提供余票{x['available_seats']}"
        price=f"{currency} {x['price']:,.2f}"+('（估算或待核价）' if x.get('price_is_estimate') else '')
        allocation=(f"{people}人，成员"+'、'.join(map(str,x.get('passenger_indices',[])))) if x.get('travel_mode')=='flexible' else f'{people}人同班'
        values=[x['request_index']+1,allocation,x['origin_airport']+' → '+x['destination_airport'],x['flight_number'],x['date'],
                x['departure']+'–'+x['arrival'],price,f"{x['duration_minutes']}分钟",f"+{x['extra_minutes']}分钟" if 'extra_minutes' in x else '未计算',stock,x.get('cabin','经济舱'),x.get('conditions','')]
        rows+='<tr>'+''.join(f'<td>{esc(v)}</td>' for v in values)+'</tr>'
    metric=result.get('metrics') or {}
    complete_metrics=has_plan and all(k in metric for k in ('cost','total_duration_minutes')) and 'remaining_budget' in result
    findings=(f"方案比较金额{currency} {metric['cost']:,.2f}，预算余额{currency} {result['remaining_budget']:,.2f}；已分配航班时长合计{metric['total_duration_minutes']}分钟。" if complete_metrics else result.get('reason','未保存完整方案指标' if has_plan else '没有可行方案'))
    if has_plan and modern and all(k in metric for k in ('passengers','total_person_minutes','max_extra_minutes')):findings+=f"同行总人数{metric['passengers']}人，总人分钟{metric['total_person_minutes']}，个人最大额外耗时{metric['max_extra_minutes']}分钟。"
    if has_plan and 'split_group_count' in result:findings+=f"实际分开乘坐的小组{result['split_group_count']}组。"
    objective={'fairness':'先降低最大个人额外耗时，再降低总人分钟，再比较金额','duration':'优先降低总人分钟，再比较金额','cost':'优先降低金额，再比较总人分钟'}.get(inp.get('objective'),'按保存的目标比较')
    notes=''.join(f'<li>{esc(n)}</li>' for n in inp.get('quote_notes',[])+result.get('limitations',[]))
    return f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(inp['name'])}</title>
<style>body{{font:15px/1.8 system-ui,sans-serif;color:#172a40;max-width:1200px;margin:40px auto;padding:0 24px}}h1{{font-size:28px}}h2{{font-size:20px;margin-top:30px}}.meta{{color:#61758a}}.verification{{background:#fff7eb;border:1px solid #decba4;padding:15px}}table{{border-collapse:collapse;width:100%;font-size:12px}}th,td{{padding:8px;border-bottom:1px solid #dce3eb;text-align:left;vertical-align:top}}th{{background:#edf3f9}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;background:#f3f6fa;padding:18px;font-size:12px}}@media print{{button{{display:none}}body{{margin:0}}tr{{break-inside:avoid}}}}@page{{size:A4 landscape;margin:15mm}}</style></head><body><button onclick="window.print()">打印或另存为 PDF</button><p class="meta">航策 Flightwise · 同行小组与公平预算分析</p><h1>{esc(inp['name'])}</h1>
<p class="meta">数据来源：{source}<br>快照时间（UTC；离线数据为导入时间）：{esc(inp['quote_snapshot'])}<br>分析编号：{esc(analysis.id)}<br>快照SHA-256：{esc(inp['dataset_sha256'])}</p>
<p class="verification">{esc(verification)}。没有锁定机票或座位；不能据此承诺可售。多人单价乘人数仅为估算，搜索展示价的整组口径也须复核。</p>
<h2>分析发现与业务含义</h2><p>{esc(findings)}</p><p>选择目标：{esc(objective)}。数学求解状态：{esc(result['status'])}。个人额外耗时上限：{esc(inp.get('max_extra_minutes','旧版未设置'))}分钟。</p>
<h2>小组比较方案</h2><table><thead><tr><th>小组</th><th>人数</th><th>机场</th><th>航班</th><th>日期</th><th>计划时刻</th><th>分配人数比较金额</th><th>时长</th><th>相对本组最快</th><th>余票</th><th>舱位</th><th>条件</th></tr></thead><tbody>{rows or '<tr><td colspan="12">没有满足条件的方案</td></tr>'}</tbody></table>
<h2>模型说明</h2><p>每组可选择必须同班或允许分开；允许分开时按单人报价逐人分配，也可能最终选择同一航班。公平性逐人比较相对本组相应同行方式下最快合格候选增加的时间，不要求不同航线一样长。总人分钟按人数加权。明确库存按相同航班与库存池汇总；未知库存航班不能由独立小组重复占用。最低价基线为独立金额下界，未必满足共享库存。</p>
<h2>数据与限制</h2><ul>{notes}</ul><h2>输入条件与复现</h2><pre>{esc(json.dumps(inp,ensure_ascii=False,indent=2))}</pre></body></html>'''
