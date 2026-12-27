# 模块 6　表属性、物化视图与索引

<a id="module-6-table-properties-materialized-views-and-indexes"></a>

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 可观测性 · 第 2 阶段 |
| Doris | Apache Doris 4.1.3 |
| 实验环境 | 模块 1 中的 DOG 技术栈和 OpenTelemetry 演示应用，已开启支付故障模拟 |
| 预计用时 | 约 85 分钟，阅读 35 分钟，实验 40 分钟，测验 10 分钟 |

[课程说明](../../README.md) · [实验 6](lab06_properties_mv_index.ipynb) · [测验 6](quiz06_properties_mv_and_indexes.ipynb)

<a id="module-goal"></a>

## 模块目标

从日志倒排索引、分钟级物化视图、数据合并和压缩设置入手，测量排查支付故障时的读取量和存储成本。

<a id="learning-objectives"></a>

## 学习目标

1. 从 SHOW CREATE TABLE 及版本默认值判断实际存储属性。
2. 设计仅改变压缩算法的对照实验。
3. 解释文本倒排索引如何匹配 MATCH_ANY、MATCH_ALL 和 MATCH_PHRASE。
4. 解读 Query Profile 的行数计数器，明确能得出哪些结论。
5. 说明同步物化视图如何构建、更新和存储。
6. 判断 Doris 能否用物化视图回答某个查询。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 任务 |
| --- | ---: | --- |
| 6.1 读懂建表语句 | 4 分钟 | 结合默认值读建表语句 |
| 6.2 导入、Rowset 与数据合并 | 5 分钟 | 理解时序合并与 Group Commit |
| 6.3 压缩 | 5 分钟 | 公平比较 ZSTD 和 LZ4 |
| 6.4 用倒排索引检索日志 | 6 分钟 | 理解短语匹配 |
| 6.5 用 Query Profile 测量检索 | 5 分钟 | 测量实际过滤行数 |
| 6.6 同步物化视图 | 5 分钟 | 建立实时汇总 |
| 6.7 哪些查询能使用视图 | 5 分钟 | 判断能否改写查询 |
| 实验 6 | 40 分钟 | 测量倒排索引、分钟视图和压缩效果 |
| 测验 6 | 10 分钟 | 完成 6 道单选题 |

<a id="61-what-a-tables-definition-says"></a>

## 6.1 读懂建表语句

模块 3 从访问日志找出失败订单，模块 4 用单独的表汇总。查询和存储开销都受表定义影响。`SHOW CREATE TABLE otel_logs` 约有 60 行，从上到下看四部分。

- **列。** `body` 为文本。`resource_attributes` 和 `log_attributes` 使用 `VARIANT`。Doris 将键拆成子列，`variant_max_subcolumns_count` 上限为 2048。查询 `log_attributes['log.file.name']` 时可只读相应子列。
- **索引。** 各列分别建倒排索引，只有 `idx_body` 配了 `"parser" = "unicode"`、`"lower_case" = "true"` 和 `"support_phrase" = "true"`。
- **键、分区和分桶。** `DUPLICATE KEY(timestamp, service_name)`、动态日分区和 `RANDOM BUCKETS AUTO`。
- **属性。** 包括动态分区、合并策略、`group_commit_interval_ms`、`group_commit_data_bytes`，以及导出器显式指定的 `inverted_index_storage_format` 为 `V2`。

部分默认值会省略。导出器指定了 `"compression" = "zstd"`，恰好是 Doris 4.x 的默认值，因此看不到该行。读表定义要结合当前版本的默认设置。

<a id="62-loads-rowsets-and-compaction"></a>

## 6.2 导入、Rowset 与数据合并

一次导入在每个写入的 Tablet 上生成一个有独立版本的文件集合，称为 **Rowset**。导出器每几秒写一批，每个 Tablet 每天可能增加几千个小 Rowset。为减少查询需打开的文件，Doris 在后台执行 **Compaction**，把小 Rowset 合成大 Rowset，移除已删除的行，并合并聚合表和唯一键表中的同键记录。

`compaction_policy` 决定合并策略。

- 默认 `size_based` 逐级合并，数据可能被反复重写，产生写放大。导出器的唯一键表 `otel_traces_graph` 需要替换旧值，保留此策略。
- 导出器的明细表按时间追加，适用 `time_series`。新增 Rowset 达到目标大小 `time_series_compaction_goal_size_mbytes`（1024 MB）、达到文件数阈值 `time_series_compaction_file_count_threshold`（1000）或等待达到 `time_series_compaction_time_threshold_seconds`（一小时），任一条件满足就进行合并。每行通常只重写一次，节省磁盘 I/O 和 CPU。

**Group Commit** 在 BE 写入前将多个小批次合为一个事务和一个 Rowset。可用 Stream Load 请求头 `group_commit: async_mode` 开启，Doris 4.1 起也能通过表属性 `group_commit_mode` 指定默认方式。值为 `off_mode` 时 `SHOW CREATE TABLE` 会省略该属性。`group_commit_interval_ms`（10 秒）和 `group_commit_data_bytes`（128 MB）只在使用 Group Commit 时决定提交时机。导出器没有启用该模式或发送相应请求头，因为 `batch` 已将约 10,000 条记录合成一次导入。

![独立导入先各自生成 Rowset，再由 Compaction 合并。Group Commit 先把参与的小批次合为一次写入。](images/01-rowsets-compaction-and-group-commit.png)

*前者整理已有文件，后者提前减少小文件的产生。*

**图中术语**　TWO STAGES（两个阶段） · COMPACTION（后台合并） · SMALL LOADS（小批量导入） · ROWSETS（版本数据集） · BACKGROUND MERGE（后台合并） · LARGER ROWSET（更大的 Rowset） · GROUP COMMIT（合并提交） · ENABLED LOADS ONLY（仅限已启用的导入） · COLLECTED TRANSACTION（合并后的事务） · ONE ROWSET（一个 Rowset）

<a id="63-compression"></a>

## 6.3 压缩

Doris 按表的 `compression` 属性逐列逐页压缩后落盘。ZSTD 压缩率高但消耗更多 CPU，LZ4 及其变体 LZ4F 速度快，压缩率适中。日志通常写一次、存多天、每次只读少量，节省空间往往更重要，Doris 文档也推荐 ZSTD。更换算法需要建新表并复制数据。

做对照实验时只变更算法。用两张无索引、单桶的表，各执行一次 `INSERT` 写入同样的行，使布局一致。不要用经几千次小批导入且带索引的原表和新表对比。`SHOW DATA` 和 `information_schema.tables` 使用 BE 约每分钟上报的大小，导入后可能暂时为 0，待两表都报告全部行再比较。

某次实验 79,000 行日志用 ZSTD 占 6.7 MB，用 LZ4 占 10.5 MB，约为前者的 1.6 倍。另一组 27,000 行分别为 2.2 和 3.3 MB，约 1.5 倍。结果只适用于这些数据和布局，无法推断速度。

<a id="64-inverted-indexes-for-log-search"></a>

## 6.4 用倒排索引检索日志

倒排索引记录每个值出现在哪些行。带分词器的文本列以词为单位。`unicode` 适用多种语言，也可用 `english` 或 `chinese`。`lower_case` 将词转为小写，`support_phrase` 额外记录位置，支持短语匹配。

用 `TOKENIZE(text, '"parser" = "unicode", "lower_case" = "true"')` 查看分词。`"POST /api/checkout HTTP/1.1" 500` 得到 `post`、`api`、`checkout`、`http`、`1.1`、`500`。

| 查询 | 匹配条件 |
| --- | --- |
| `body MATCH_ANY 'checkout payment'` | 至少一个词出现 |
| `body MATCH_ALL 'checkout payment'` | 所有词都出现，位置不限 |
| `body MATCH_PHRASE 'POST /api/checkout'` | 各词按顺序紧邻 |

有索引时查词和位置即可筛出要读的行。无索引时需逐行读取并分词。`LIKE '%...%'` 按字符匹配，此处的分词索引帮不上忙。其他列的索引未分词，保存完整值，适用于 `=`、`IN` 和范围查询，如 `service_name = 'cart'`。

![分词器生成小写词，索引记录行号和位置，短语查询用相邻位置筛选命中行。](images/02-inverted-index-token-lookup.png)

*短语按词比较，LIKE 需要读取正文。*

**图中术语**　INVERTED INDEX PHRASE SEARCH（用倒排索引检索短语） · LOG EVENT（日志事件） · TOKENIZE（分词） · unicode + lowercase（使用 unicode 分词并转小写） · TOKENS + POSITIONS（词元及位置） · INVERTED INDEX（倒排索引） · POSTING LISTS（倒排列表） · MATCHING ROWS（命中行） · READ ONLY MATCHES（只读取命中行） · ADJACENT + IN ORDER（相邻且顺序一致） · READ LOG TEXT（读取日志正文）

<a id="65-measuring-a-search-with-a-query-profile"></a>

## 6.5 用 Query Profile 测量检索

将会话变量设为 `enable_profile = true`、`profile_level = 2`，关闭 SQL 缓存和条件缓存，使重复查询仍扫描表。紧接着执行 `SELECT last_query_id()` 获取 Profile ID。`SHOW QUERY PROFILE` 列出记录，FE HTTP API 返回文本。查看每个扫描实例的 `DetailProfile` 中的 `SegmentIterator`。

| 计数器 | 行的去向 |
| --- | --- |
| `RowsStatsFiltered` | 由 Segment 和页的列最小值、最大值（Zone Map）排除，未读 |
| `RowsInvertedIndexFiltered` | 由倒排索引排除，未读 |
| `RowsVectorPredFiltered` | 已读，被列值条件排除 |
| `RowsExprPredFiltered` | 已读，被 `LIKE` 或无索引的 `MATCH` 等表达式排除 |
| `RowsRead` | 已读并保留 |

一次检索中，启用索引时约 80,000 行被索引排除，保留 27 行。禁用后，同样约 80,000 行落在 `RowsExprPredFiltered`，需要读完正文才排除。若只查 `COUNT(*)`，计划可能出现 `COUNT_ON_INDEX`，直接从索引计数，此时 `RowsRead` 不能表示实际读取行数。实验通过按服务分组避开该优化。计数器反映这一次扫描，无法说明提速多少、其他算子的耗时或其他查询的效果。

<a id="66-synchronous-materialized-views"></a>

## 6.6 同步物化视图

模块 4 的 `requests_per_minute` 需要自行调度且避免重复写入。同步物化视图可让 Doris 自动维护汇总。

```sql
CREATE MATERIALIZED VIEW server_minutes_mv AS
SELECT date_trunc(end_time, 'minute') AS mv_request_minute,
       service_name AS mv_service_name,
       COUNT(*) AS mv_requests,
       SUM(IF(status_code = 'STATUS_CODE_ERROR', 1, 0)) AS mv_failed_requests
FROM otel_traces
WHERE span_kind = 'SPAN_KIND_SERVER'
GROUP BY date_trunc(end_time, 'minute'), service_name
```

- `CREATE MATERIALIZED VIEW` 提交成功仅表示任务受理，后台任务会处理已有记录。等 `SHOW ALTER TABLE MATERIALIZED VIEW` 显示 `FINISHED` 后才能使用。
- 后续每次导入在同一事务更新基表和视图，代价是更多写入工作和磁盘空间。
- `DESC otel_traces ALL` 会列出 `AGG_KEYS` 索引，其 `COUNT` 和 `SUM` 列均通过 `SUM` 合并。一次实验中约 175,000 条服务端 Span 汇总为约 1,800 行。
- Doris 4.1.3 的视图列不能与基表或其他视图列重名，否则报 `Duplicate column name`。这里加了 `mv_` 前缀。模块 2 中导出器的 `<table>_services` 正因同名而失败。该版本的 `IF NOT EXISTS` 也不会跳过已有视图，重建前要先删除。

同步视图属于一张表。跨表汇总或定期刷新可用异步物化视图，由 Doris 维护独立的表。

<a id="67-when-doris-uses-a-view"></a>

## 6.7 哪些查询能使用视图

SQL 仍查询基表。若可从视图得到结果，Doris 会改写查询。用 `EXPLAIN` 查看扫描对象是 `otel_traces(server_minutes_mv)` 还是 `otel_traces(otel_traces)`，并检查选择或拒绝视图的原因。

| 查询 | 使用视图 | 原因 |
| --- | --- | --- |
| 按服务和分钟统计请求及失败数 | 是 | 表达式、过滤和聚合一致 |
| 仅按服务或指定服务汇总 | 是 | 可以进一步累加 |
| 按 `date_trunc(end_time, 'minute') >= ...` 过滤 | 是 | 使用相同表达式 |
| 按 `end_time >= ...` 过滤 | 否 | 只存分钟，未保留 `end_time`，`Rewrite compensate predicate by view fail` |
| 查询所有类型的 Span | 否 | 视图只有服务端 Span，`Predicate compensate fail` |
| `MAX(duration)` | 否 | 未存耗时，`Query function roll up fail` |
| 按 `DATE_FORMAT(end_time, ...)` 分组 | 否 | 表达式不同，`View dimensions doesn't not cover the query dimensions` |

Doris 按表达式结构匹配。为仪表板和告警中反复使用的固定查询建立视图时，尽量沿用视图表达式，并检查计划。按词或值查明细可用倒排索引，要独立保留汇总或自行整合多源数据可用聚合表和导入任务，减少磁盘用量则在建表时选压缩算法。

![同一事务更新原始表和分钟视图，计数查询可读视图，耗时查询仍需原表。](images/03-synchronous-mv-lifecycle-and-rewrite.png)

*视图只保留汇总所需的信息，查询能否改写取决于这些信息是否足够。*

**图中术语**　A SYNCHRONOUS VIEW ALWAYS CURRENT（同步物化视图随基表更新） · LOAD（导入） · BASE INDEX（基础索引） · RAW SPANS（原始 Span） · BUILD JOB（构建任务） · FINISHED（已完成） · SERVER SPANS ONLY（仅服务端 Span） · MINUTE + SERVICE（分钟和服务） · SAME TRANSACTION（同一事务） · COUNTS BY SERVICE + MINUTE（按服务和分钟计数） · COVERED（视图可满足查询） · BASE INDEX REQUIRED（需读取基础索引）

<a id="lab-6-compression-materialized-views-and-inverted-indexes"></a>

## 实验 6　比较压缩算法、物化视图与倒排索引

打开[实验 6　比较压缩算法、物化视图与倒排索引](lab06_properties_mv_index.ipynb)，按顺序运行各单元格。

在模块 1 的故障环境中统计失败订单，查看 `otel_logs` 定义，比较有无 `body` 索引的扫描结果。创建 `server_minutes_mv` 并检查改写，比较同一日志用两种算法的大小，最后练习让支付请求的分钟统计命中视图。

<a id="summary"></a>

## 小结

- 结合 `compression = zstd` 等默认值读表定义，区分写前组批和写后合并。
- 控制数据、索引和导入布局，等 BE 上报后再比较压缩率。
- `MATCH_ANY`、`MATCH_ALL` 和 `MATCH_PHRASE` 都按词匹配。用 Profile 判断索引跳过了多少行，用计划确认是否选中同步物化视图。

<a id="quiz-6"></a>

## 测验 6

打开[测验 6　表属性、物化视图与索引](quiz06_properties_mv_and_indexes.ipynb)。共 6 道单选题，无需启动实验环境。

接着学习[模块 7　链路分析与 Litefuse](../module07-data-analysis-litefuse/course.md)。

<a id="references"></a>

## 参考资料

- [列压缩](https://doris.apache.org/docs/4.x/table-design/column-compression/)
- [数据合并](https://doris.apache.org/docs/4.x/admin-manual/trouble-shooting/compaction/)
- [CREATE TABLE 属性](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/table-and-view/table/CREATE-TABLE/)
- [Group Commit](https://doris.apache.org/docs/4.x/data-operate/import/load-best-practices/group-commit-manual/)
- [日志存储与分析](https://doris.apache.org/docs/4.x/observability/log/)
- [倒排索引](https://doris.apache.org/docs/4.x/table-design/index/inverted-index/overview/)
- [检索运算符](https://doris.apache.org/docs/4.x/table-design/index/inverted-index/search-operators/)
- [Query Profile](https://doris.apache.org/docs/4.x/query-acceleration/query-profile/)
- [同步物化视图](https://doris.apache.org/docs/4.x/query-acceleration/materialized-view/sync-materialized-view/)
