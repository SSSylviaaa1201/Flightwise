# 数据与样例

## 历史数据

`samples/flights_2022-01-01.csv` 保留用户提供工作簿中 2022 年 1 月 1 日的 945 行原始记录和原有质量问题，用于验证历史导入、清洗、筛选及优化流程。它不是完整的全国当日航班表，也不是当前报价。

来源记录见 [samples/SOURCE.md](../samples/SOURCE.md)。原始百万行 Excel 未纳入仓库；历史价格只作参考，表列准点指标不应解释为未来准点概率。

## 人工报价文件

所有 `SYNTHETIC` 文件均为人工构造，不是供应商报价。打开 CSV 可查看出行日期、航线与字段；在网页中设置相同日期和航线后上传。

| 文件 | 验证重点 |
|---|---|
| `objective-comparison-SYNTHETIC.csv` | 费用、总时长与公平目标的取舍 |
| `three-person-capacity-SYNTHETIC.csv` | 三人同班与允许拆分时的余票约束 |
| `shared-flight-capacity-SYNTHETIC.csv` | 多组选择同一实际航班时不重复计算库存 |
| `unknown-inventory-SYNTHETIC.csv` | 库存未知时的待核验状态与严格模式 |
| `whole-party-total-SYNTHETIC.csv` | 整组价格不再次乘人数、不拆成虚构单人价格 |

CSV 的日期用于固定功能演示。在线查询应使用供应商支持的未来日期和自己的密钥。

## 结果边界

报价快照反映查询或导入时的记录，可能已失效。单人价格乘人数得到的比较金额不代表供应商确认的多人总价。检查通过仍不意味着锁定库存、出票成功或保证可售。
