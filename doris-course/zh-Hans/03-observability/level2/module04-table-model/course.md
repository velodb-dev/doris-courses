# 模块 4　可观测性数据的表模型

<a id="module-4-table-models-for-observability-data"></a>

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 可观测性 · 第 2 阶段 |
| Doris | Apache Doris 4.1.3 |
| 实验环境 | 模块 1 中的 DOG 技术栈和 OpenTelemetry 演示应用，已开启支付故障模拟 |
| 预计用时 | 约 70 分钟，阅读 25 分钟，实验 35 分钟，测验 10 分钟 |

[课程说明](../../README.md) · [实验 4](lab04_table_models.ipynb) · [测验 4](quiz04_observability_table_models.ipynb)

<a id="module-goal"></a>

## 模块目标

按相同键下各行的业务含义选择表模型，用更小的表保存支付故障的统计结果与告警状态。

<a id="learning-objectives"></a>

## 学习目标

1. 根据同键记录的处理方式选择明细、聚合或唯一键模型。
2. 解释为什么原始日志、Span 和指标点应使用明细模型。
3. 按查询需要的粒度选择聚合表的键。
4. 推算重叠或重复导入后的聚合结果。
5. 为反复出现的同类错误生成稳定的告警标识。
6. 判断唯一键表保留哪一行，以及它与发生次数的关系。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 任务 |
| --- | ---: | --- |
| 4.1 键与表模型 | 4 分钟 | 判断同键行如何处理 |
| 4.2 明细模型保留每个事件 | 4 分钟 | 保留全部遥测事件 |
| 4.3 聚合模型保存计数 | 6 分钟 | 设计汇总粒度 |
| 4.4 唯一键模型保存当前状态 | 6 分钟 | 维护一条告警的状态 |
| 4.5 导出器的唯一键表 | 2 分钟 | 理解边界分钟重算 |
| 4.6 如何选模型 | 3 分钟 | 比较各模型代价 |
| 实验 4 | 35 分钟 | 按分钟汇总请求，按错误类型维护告警 |
| 测验 4 | 10 分钟 | 完成 6 道单选题 |

<a id="41-keys-and-models"></a>

## 4.1 键与表模型

支付故障期间和事后复盘时，人们都会反复问，每个服务每分钟处理了多少请求、失败了多少、哪些问题还没解决？每次刷新仪表板都扫描全部 Span 很浪费。把常用结果提前存到小表中，首先要决定相同键下的记录如何处理。

`CREATE TABLE` 的键子句指定表开头的一列或多列。建表时确定**表模型**，Doris 在每个 Tablet 内按键排序，有利于按键的前几列过滤。

| 模型 | 全部键列均相同时 | 用途 |
| --- | --- | --- |
| 明细模型 `DUPLICATE KEY` | 保留每一行，键只决定排序 | 原始日志、Span、指标点 |
| 聚合模型 `AGGREGATE KEY` | 按各值列的函数合并，如 `SUM` | 预先按时段汇总 |
| 唯一键模型 `UNIQUE KEY` | 默认保留最后写入的版本 | 告警等对象的当前状态 |

![同一个键 K 先写 4 再写 7，明细表保留两行，聚合表求和得 11，唯一键表留下 7。](images/01-same-key-three-table-models.png)

*同键行可以是独立事件、同一总量的组成部分，也可以是先后两个状态。*

**图中术语**　SAME KEY, THREE MODELS（相同的键，三种模型） · FIRST LOAD（首次导入） · SECOND LOAD（第二次导入） · KEY（键） · VALUE（值） · KEEP BOTH（保留两行） · COMBINE（合并） · LAST LOADED（最后写入的值） · K（示例键）

<a id="42-duplicate-keep-every-event"></a>

## 4.2 明细模型保留每个事件

前端 SDK 的时间精度为毫秒，同一请求可能同时启动多个 Span。实验会找到十多个 Span 共用服务名和起始时间的情况。它们的 Span ID 各不相同，若每个键只留一行，其他事件就丢了。

所以导出器对 `otel_logs`、`otel_traces` 和五张 `otel_metrics_*` 表均使用明细模型，以时间和服务名排序，使同一服务某时段的数据相邻。建表未指定键子句时默认也是明细模型。

完全相同的副本同样会保留。重复导入会使计数翻倍，需在导入端防重。这也是模块 2 保存 FE 日志读取位置的原因。

<a id="43-aggregate-keep-the-counts"></a>

## 4.3 聚合模型保存计数

按服务和分钟统计请求数及失败数，可用以下表。

```sql
CREATE TABLE IF NOT EXISTS requests_per_minute (
    request_minute  DATETIME,
    service_name    VARCHAR(200),
    requests        BIGINT SUM,
    failed_requests BIGINT SUM
)
AGGREGATE KEY(request_minute, service_name)
DISTRIBUTED BY HASH(service_name) BUCKETS 1
```

每个服务端 Span 写一行，`requests = 1`，失败时 `failed_requests = 1`，否则为 0。相同键的值通过 `SUM` 相加。Doris 在导入时聚合、后台合并（Compaction），查询时再合并剩余记录，最终每个键只返回一行。其他函数包括 `MAX`、`MIN`、保留最后值的 `REPLACE`、`REPLACE_IF_NOT_NULL`，以及用于去重统计的 `HLL_UNION`、`BITMAP_UNION`。

**按问题确定粒度。** 键中使用 `DATE_TRUNC(end_time, 'minute')`。若精确到微秒，几乎无法合并，表就会接近 `otel_traces` 的大小。分钟汇总还能累加到小时，却无法指出哪个请求失败或耗时多久，详细分析仍要保留原表。

**选对统计时段。** `timestamp` 是开始时间，Span 却要等操作结束后才发出。`flagd` 的流式请求最长可持续十分钟，按开始时间统计可能错过该请求。应按结束分钟统计，调度任务还要等该时段数据到齐。

**每个事件只计一次。** 聚合表无法分辨新数据和重放数据。两个批次可以在同一分钟内交接，同键的 4 和 7 合为 11。但若批次重叠或重复，`SUM` 仍会累加且不报错。实验会与原始 Span 逐组核对。

![按结束分钟和服务合并服务端 Span，可再汇总到小时。重放同一批数据会再次累加。](images/02-aggregate-grain-and-repeat-loads.png)

*时间范围可以跨越同一个分钟，各批次包含的源事件必须互不重复。*

**图中术语**　SUMMARY GRAIN: COUNT INPUT ONCE（汇总粒度与避免重复计入） · SERVER SPANS（服务端 Span） · RAW DETAILS（原始明细） · END MINUTE + SERVICE（结束时间所在分钟和服务） · HOUR + SERVICE（小时和服务） · REPEATED BATCH（重复批次） · EXISTING TOTAL（已有总数） · REPEATED CONTRIBUTION（重复计入的部分） · SUM TOTAL（累加后的总数）

<a id="44-unique-keep-the-current-state"></a>

## 4.4 唯一键模型保存当前状态

一笔失败订单会在支付、结账、前端、代理和压测程序留下多个错误 Span。逐条告警会反复打扰值班人员。用日期和告警标识作键，可让同一类问题每天只有一条当前记录。

```sql
CREATE TABLE IF NOT EXISTS error_alerts (
    alert_date   DATE,
    alert_hash   VARCHAR(32),
    service_name VARCHAR(200),
    span_name    STRING,
    status       VARCHAR(16),
    message      STRING
)
UNIQUE KEY(alert_date, alert_hash)
DISTRIBUTED BY HASH(alert_hash) BUCKETS 1
```

唯一键表须按键列做哈希分桶，使同键行进入同一 Tablet。Doris 4.x 默认采用写时合并（Merge-on-Write，MoW），写入新版本时给旧行打删除标记，查询只读当前版本。

**稳定的告警标识。** 实验对服务名、操作名 `span_name` 和规范化后的状态消息计算 `MD5`。消息中的时间、地址、端口和 ID 经常变化，把各段数字替换为 `0`，就能将 `connect ECONNREFUSED 169.254.169.254:80` 与其他地址的同类报错归并。推荐服务每十分钟出现一次带时间的 `DEADLINE_EXCEEDED`，也能归为一类。

**更新顺序。** 重复写入相同错误不会增加行数。问题解决后写入 `status = 'resolved'` 即可，但后到的旧记录可能再次覆盖状态。若配置 `"function_column.sequence_col" = "last_seen"`，Doris 保留 `last_seen` 最大的行，即使旧的未解决记录迟到，也不会覆盖较新的已解决状态。

**告警数不等于发生次数。** 每笔支付失败都有一个错误 Span，`error_alerts` 中同日同类告警却只有一行。要看发生频率，请统计 `otel_traces` 或另建聚合表。

![规范化消息后生成稳定键，默认保留最后写入的状态，指定 Sequence 列后按最大 last_seen 保留。](images/03-unique-alert-state-and-sequence.png)

*同类错误归为一条告警，Sequence 列可防止旧数据重新打开告警。*

**图中术语**　UNIQUE ALERTS CURRENT STATE（唯一键表中的告警当前状态） · SERVICE（服务） · OPERATION（操作） · NORMALIZED MESSAGE（规范化后的消息） · WITHOUT SEQUENCE（未指定版本列） · WITH last_seen（按最后出现时间比较） · CURRENT（当前状态） · open（未解决） · resolved（已解决） · NEWER（较新） · OLDER（较旧） · LAST LOADED WINS（最后写入的状态生效） · LARGEST last_seen WINS（最后出现时间最大的状态生效）

<a id="45-the-exporters-unique-table"></a>

## 4.5 导出器的唯一键表

`otel_traces_graph` 按分钟统计服务间的 `count` 和 `error_count`。`otel_traces_graph_job` 每十分钟从十分钟前那一分钟的起点算到当前时刻，可能重算上次只统计了一部分的边界分钟。唯一键表会用新计数覆盖旧值。若用 `SUM` 就会重复累计，明细模型则会多留一行。对反复重算近期窗口的任务，按键覆盖更合适。

开启故障后，`checkout` 调用 `payment` 的 `error_count` 约为 `count` 的一半。

<a id="46-choosing-a-model"></a>

## 4.6 如何选模型

| 数据关系 | 模型与代价 | 示例 |
| --- | --- | --- |
| 独立事件 | 明细模型保留全部细节，占用空间最多 | `otel_logs`、`otel_traces`、指标表 |
| 可合并的增量 | 聚合表小而快，受粒度约束，求和时要防止重放 | `requests_per_minute`、`daily_log_counts` |
| 同一对象的多个版本 | 唯一键表写入时需要查键，只保留当前版本，乱序时可指定 Sequence 列 | `error_alerts`、`otel_traces_graph` |

<a id="lab-4-table-models-for-observability-data"></a>

## 实验 4　为可观测性数据选择表模型

打开[实验 4　为可观测性数据选择表模型](lab04_table_models.ipynb)，按顺序运行各单元格。

保持演示网店和支付故障运行。检查八张表的键和同键 Span，分两批导入分钟汇总并与原表核对，重复写入告警再解决一条。查看服务调用图表及其调度任务，最后练习按天汇总日志，解释为何从中看不到支付错误。

<a id="summary"></a>

## 小结

- 同键事件应保留，增量应合并，状态应更新。
- 以服务和结束分钟为键，每个 Span 只统计一次。保留明细以便继续追查。
- 先规范化告警消息，再按稳定键更新状态。乱序时按 Sequence 列判断新旧，发生次数另行统计。

<a id="quiz-4"></a>

## 测验 4

打开[测验 4　可观测性数据的表模型](quiz04_observability_table_models.ipynb)。共 6 道单选题，无需启动实验环境。

接着学习[模块 5　可观测性数据的分区与分桶](../module05-partition-bucket/course.md)。

<a id="references"></a>

## 参考资料

- [表模型概述](https://doris.apache.org/docs/4.x/table-design/data-model/intro/)
- [明细模型](https://doris.apache.org/docs/4.x/table-design/data-model/duplicate/)
- [聚合模型](https://doris.apache.org/docs/4.x/table-design/data-model/aggregate/)
- [唯一键模型](https://doris.apache.org/docs/4.x/table-design/data-model/unique/)
- [写时合并](https://doris.apache.org/docs/4.x/table-design/data-model/merge-on-write/)
- [用 Sequence 列控制并发更新](https://doris.apache.org/docs/4.x/data-operate/update/unique-update-concurrent-control/)
- [DATE_TRUNC](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/scalar-functions/date-time-functions/date-trunc/)
- [OpenTelemetry Collector 的 Doris 导出器](https://github.com/open-telemetry/opentelemetry-collector-contrib/tree/v0.144.0/exporter/dorisexporter)
