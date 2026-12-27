<a id="module-3-loading-data-into-apache-doris"></a>

# 模块 3　将数据导入 Apache Doris

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 实时分析 · 第 1 阶段 |
| Doris | Apache Doris 4.1.3 |
| 实验环境 | 实验 1 的沙箱，实验 3 还会启动 Kafka broker |
| 预计用时 | 约 85 分钟，阅读 45 分钟，实验 30 分钟，测验 10 分钟 |

[课程说明](../../README.md) · [实验 3](lab03_load_data.ipynb) · [测验 3](quiz03_load_methods_and_retry_safety.ipynb)

<a id="module-goal"></a>

## 模块目标

本地 CSV、S3 上的 Parquet 和源源不断的 Kafka 消息都能导入 Doris。逐一确定谁发送数据、何时算成功、出了故障怎样继续。

<a id="learning-objectives"></a>

## 学习目标

1. 根据来源、数据量、延迟、转换与重试要求选择导入方式。
2. 区分 Stream Load、S3 TVF 配合 `INSERT INTO SELECT`、Routine Load 和 Group Commit。
3. 用 Stream Load 导入本地 CSV 并解读同步返回的 JSON。
4. 用 S3 TVF 查询 Parquet 文件并将结果写入内表。
5. 判断何时用 Routine Load 持续消费 Kafka 消息，说明它如何记录进度。
6. 核对导入和过滤行数，识别失败并安全重试。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 完成后你能做什么 |
| --- | ---: | --- |
| 3.1 选择导入方式 | 7 分钟 | 匹配数据源与业务要求 |
| 3.2 用 Stream Load 推送文件 | 10 分钟 | 核对解析、映射、质量计数与标签 |
| 3.3 读取 S3 并写入内表 | 7 分钟 | 区分临时查询和持久写入 |
| 3.4 用 Routine Load 消费 Kafka | 10 分钟 | 区分作业、任务、微批和已提交偏移量 |
| 3.5 用 Group Commit 合并小写入 | 5 分钟 | 判断何时可向调用方确认 |
| 3.6 核验与安全重试 | 6 分钟 | 判断重发是否会产生重复数据 |
| 实验 3 | 30 分钟 | 从文件、S3 和 Kafka 导入数据 |
| 测验 3 | 10 分钟 | 通过六道单选题检验学习成果 |

<a id="31-select-a-load-method-from-a-workload-contract"></a>

## 3.1 选择导入方式

同是 CSV，笔记本上的五行文件与远程存储中的数 TB 对象，导入方式可能完全不同。先确认来源、大小、是否有终点、延迟目标、传输方向、转换复杂度、完成凭据和重试依据。

<a id="method-selection-map"></a>

### 按场景选型

| 需求 | 首选方式 | 原因 |
| --- | --- | --- |
| 客户端持有一批 CSV 或 JSON，需要立即获知结果 | Stream Load | HTTP 推送，返回事务与质量计数 |
| 从 S3 读取固定对象并做 SQL 转换 | S3 TVF 配合 `INSERT INTO SELECT` | 可先查后存 |
| Kafka 持续收到新消息 | Routine Load | Doris 管理长期消费进度 |
| 高频小批 INSERT 或 Stream Load | 在原写入方式上启用 Group Commit | 兼容请求共享事务 |

<a id="bounded-and-continuous-sources"></a>

### 有界与持续数据源

文件、请求体、固定对象清单都有确定的终点。持续数据源在导入开始后仍可能收到新记录。上述方式按需求独立选用。

![客户端推送有界批次，Doris 读取 S3 或持续消费 Kafka，小写入可另行合并。](images/01-load-method-selection.png)

*看清数据从哪里来、如何确认完成，再选导入路径。详见[数据导入概述](https://doris.apache.org/docs/4.x/data-operate/import/load-manual/)。*

**图中术语**　Bounded client batch（有界批次） · S3 object set（对象集合） · Kafka topic（消息主题） · Frequent tiny writes（高频小写入） · Synchronous JSON response（同步 JSON 响应）

<a id="32-push-a-bounded-file-with-stream-load"></a>

## 3.2 用 Stream Load 推送文件

客户端把一批数据通过 HTTP 发给 FE，由 FE 认证后重定向至 BE。BE 解析并写入，经 FE 提交事务。客户端同步收到 JSON 响应。

<a id="make-the-parsing-contract-explicit"></a>

### 明确解析规则

```bash
curl --location-trusted -u root: \
  -H "label:module3_csv_<run_id>" \
  -H "format:csv" \
  -H "column_separator:|" \
  -H "strict_mode:true" \
  -H "max_filter_ratio:0" \
  -H "columns:event_time,event_id,user_id,event_type,region,product_id,revenue" \
  -T stream_events.csv \
  -X PUT http://127.0.0.1:18030/api/doris_course/events_stream/_stream_load
```

FE 默认 HTTP 端口 `8030` 在沙箱中映射为 `18030`。`--location-trusted` 允许 curl 在重定向时携带凭证，仅应向可信目标发送。生产环境使用 TLS 和权限适当的账户，避免照搬沙箱的空密码。

`label` 标识批次，`format` 选择解析器。CSV 默认按制表符拆分，竖线分隔的文件须指定 `column_separator:|`。`strict_mode` 控制非法类型转换，`max_filter_ratio` 限定坏行比例。

<a id="map-transform-and-select-rows"></a>

### 映射、转换与筛选

```text
columns:
  event_time,event_id,user_id,event_type,region_raw,product_id,revenue_raw,
  region=upper(region_raw),
  revenue=cast(revenue_raw as decimal(12,2))
```

`columns` 先为源字段命名，再用表达式派生目标列。可用 `where` 排除正常但不需要的记录，这些记录计为未选中（unselected）。

<a id="read-the-synchronous-response"></a>

### 解读同步响应

```json
{
  "Status": "Success",
  "Label": "module3_csv_001",
  "TxnId": 1842,
  "NumberTotalRows": 1024,
  "NumberLoadedRows": 1024,
  "NumberFilteredRows": 0,
  "NumberUnselectedRows": 0
}
```

`Status` 表示请求结果，`Label` 是批次标识，`TxnId` 与耗时会变化。成功时按下面的等式核对 `NumberTotalRows`、`NumberLoadedRows`、`NumberFilteredRows` 与 `NumberUnselectedRows`。

```text
total rows = loaded rows + filtered rows + unselected rows
```

<a id="distinguish-a-filtered-row-from-a-rejected-transaction"></a>

### 区分过滤一行和拒绝整批

无法解析或不符合类型、质量要求的行计为 filtered。若 `revenue` 有一个 `not-a-number`，而 `max_filter_ratio` 为 0，整批事务会失败，其余有效行也不可见。若有 `ErrorURL`，及时查看原始错误。

```bash
curl "<ErrorURL from the Stream Load response>"
```

错误链接会过期，源端应另行保留被拒数据和错误历史。

<a id="retry-the-same-batch-with-the-same-label"></a>

### 用原标签重试同一批数据

若 Doris 已提交而 HTTP 响应丢失，客户端只能确定结果未知。用原标签重发完全相同的内容。若返回 `Label Already Exists`，检查 `ExistingJobStatus`。`FINISHED` 表示已经成功，`RUNNING` 表示仍需等待。更换标签会发起新事务，明细表可能重复追加。

![FE 重定向至 BE，首次提交成功后用相同标签和内容重发，Doris 不再次提交。](images/02-stream-load-request-and-retry.png)

*标签只能防止同一批次重复提交，无法识别不同批次中的业务重复。详见[Stream Load](https://doris.apache.org/docs/4.x/data-operate/import/import-way/stream-load-manual/)。*

**图中术语**　Authenticate（认证） · Redirect（重定向） · Parse（解析） · Map（映射） · First attempt（首次请求） · Label check（标签检查）

<a id="33-read-s3-objects-and-persist-a-sql-result"></a>

## 3.3 读取 S3 并写入内表

S3 表值函数将 Parquet、CSV、JSON、ORC 等文件临时映射成关系。

```sql
SELECT
    event_time,
    event_id,
    user_id,
    event_type,
    region,
    product_id,
    revenue
FROM S3(
    "uri" = "s3://course-bucket/events/*.parquet",
    "s3.endpoint" = "https://s3.us-east-1.amazonaws.com",
    "s3.region" = "us-east-1",
    "s3.access_key" = "<read-only access key>",
    "s3.secret_key" = "<read-only secret key>",
    "format" = "parquet"
)
LIMIT 10;
```

单独执行 `SELECT` 只读取对象。上例私有桶使用只读密钥对，实际凭证请放在 Notebook 和 SQL 源码之外。公开课程桶改用 `"s3.credentials_provider_type" = "ANONYMOUS"`。实验把建连和请求超时从默认的 1 秒、3 秒调到 10000、30000 毫秒，以减少慢速网络下的 `curlCode: 28, Timeout was reached`。

<a id="persist-the-result-with-insert-into-select"></a>

### 用 INSERT INTO SELECT 持久化

```sql
INSERT INTO events_s3 (
    event_time,
    event_id,
    user_id,
    event_type,
    region,
    product_id,
    revenue
)
SELECT
    event_time,
    event_id,
    user_id,
    event_type,
    region,
    product_id,
    revenue
FROM S3(
    "uri" = "s3://course-bucket/events/*.parquet",
    "s3.endpoint" = "https://s3.us-east-1.amazonaws.com",
    "s3.region" = "us-east-1",
    "s3.access_key" = "<read-only access key>",
    "s3.secret_key" = "<read-only secret key>",
    "format" = "parquet"
);
```

![S3 表值函数产生临时关系，SELECT 转换数据，INSERT INTO 将结果写入 Doris 内表。](images/03-s3-tvf-to-internal-table.png)

*访问远程文件与持久化查询结果由不同步骤完成。*

**图中术语**　Temporary relation（临时关系） · Project（投影） · Filter（过滤） · Transform（转换） · Persists the SQL result（持久化查询结果）

列出目标列可避免表结构调整后错位。需要转换类型时再用 `CAST`。

<a id="completion-and-retry-state"></a>

### 完成状态与重试

语句同步返回。实验没有指定标签，直接重跑会再次写入。使用 `INSERT INTO <table> WITH LABEL <label> SELECT ...`，成功后再用同一标签会得到 `Label [...] has already been used`。编排系统还应记录精确的对象清单和执行结果，结合按批次隔离的暂存表、原子替换分区或合适的业务键实现幂等。详见[S3 表值函数](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/table-valued-functions/s3/)和[INSERT INTO SELECT](https://doris.apache.org/docs/4.x/data-operate/import/import-way/insert-into-manual/)。

<a id="34-continuously-load-kafka-data-with-routine-load"></a>

## 3.4 用 Routine Load 消费 Kafka

Kafka 主题划分为有序分区，生产者追加消息，消费者按偏移量（offset）读取。需要低延迟消费不断到来的 CSV 或 JSON 时，可以让 Doris 长期管理作业。

![生产者向 Kafka 分区追加消息，Routine Load 调度 BE 任务，同时提交数据和消费偏移量。](images/04-routine-load-kafka-flow.png)

*作业持续运行，每个短任务负责一个微批。*

**图中术语**　Producers（生产者） · Messages + offsets（消息与偏移量） · Schedule tasks（调度任务） · Consume（消费） · Commit rows + offsets（同时提交数据与偏移量）

<a id="job-and-task-responsibilities"></a>

### 作业和任务各做什么

FE 保存作业配置和进度、调度任务并提交事务。BE 消费消息、解析转换、写入。每次把目标数据与对应偏移量一起提交，任务失败后不推进未提交的进度，恢复时不重放已提交的偏移量。这里的 Exactly-Once 针对消费进度。生产者发出的两条相同业务消息仍有不同偏移量。

<a id="map-nested-json-to-target-columns"></a>

### 把嵌套 JSON 映射到列

```json
{
  "meta": {"occurred_at": "2019-12-01T03:08:44", "event_id": 1},
  "actor": {"user_id": 520569166},
  "event": {"type": "CART", "revenue": 0.0},
  "geo": {"region": "region_07"},
  "product_id": 1005115
}
```

在 `CREATE ROUTINE LOAD` 中用 `format=json`，以 `jsonpaths` 按顺序提取 `$.meta.occurred_at`、`$.event.type`、`$.event.revenue` 等字段。`COLUMNS` 分配临时名或目标列，用表达式转换时间、金额，把 `CART` 规范为 `cart`。

<a id="observe-an-asynchronous-job"></a>

### 观察异步作业

创建作业后还要检查运行状态。

```sql
SHOW ROUTINE LOAD FOR module3_events_json;
```

查看 `NEED_SCHEDULE`、`RUNNING` 或 `PAUSED` 状态、任务数、Kafka 进度、总行数、写入、错误和未选中计数。异常时看 `ReasonOfStateChanged` 与 `ErrorLogUrls`。另查目标表，确认哪些数据已可见。

<a id="pause-resume-and-stop"></a>

### 暂停、恢复与终止

`PAUSE ROUTINE LOAD` 暂停调度，保留作业、偏移量和数据。`RESUME ROUTINE LOAD` 从已提交位置继续。`STOP ROUTINE LOAD` 永久终止该作业，保留已提交数据。停止容器只会改变进程可用性。详见[Routine Load](https://doris.apache.org/docs/4.x/data-operate/import/import-way/routine-load-manual/)和[Routine Load 原理与实践](https://doris.apache.org/docs/4.x/data-operate/import/load-best-practices/routine-load-best-practices/)。

<a id="35-reduce-small-write-pressure-with-group-commit"></a>

## 3.5 用 Group Commit 合并小写入

大量小事务会增加 FE 规划和提交开销，在 BE 上留下许多小 Rowset。Group Commit 能将同一表上兼容的 `INSERT INTO VALUES`、JDBC 预处理写入或 Stream Load 小请求合并为较少的事务。

![小写入进入共享队列，同步模式在提交后确认，异步模式在 BE 预写日志持久化后确认。](images/05-group-commit-small-writes.png)

*Group Commit 优化已有写入方式，不承担读取 S3 或管理 Kafka 偏移量的任务。*

**图中术语**　Group Commit queue（合并提交队列） · Time / size trigger（按时间或大小触发） · BE WAL durable（预写日志已持久化） · Async ack（异步确认） · Sync ack（同步确认）

<a id="choose-the-acknowledgement-mode"></a>

### 选择确认模式

| 模式 | 返回时机 |
| --- | --- |
| `sync_mode` | 合并事务提交且数据可见，需等待合批 |
| `async_mode` | BE 预写日志（WAL）持久化后即可返回，稍后才提交并可见 |
| `off_mode` | 走常规独立写入路径 |

支持的语句、刷盘条件与回退规则见[Group Commit](https://doris.apache.org/docs/4.x/data-operate/import/load-best-practices/group-commit-manual/)。

<a id="36-validate-results-and-design-safe-retries"></a>

## 3.6 核验与安全重试

<a id="match-evidence-to-the-load-method"></a>

### 分别确认完成状态

Stream Load 看同步 JSON，S3 导入看 SQL 执行结果，Routine Load 看作业状态和偏移量，Group Commit 按确认模式判断何时可以查表。

<a id="validate-invariants-not-only-row-counts"></a>

### 核对关键指标

```sql
SELECT
    COUNT(*) AS row_count,
    COUNT(DISTINCT event_id) AS distinct_events,
    MIN(event_time) AS min_event_time,
    MAX(event_time) AS max_event_time,
    SUM(revenue) AS total_revenue
FROM events_stream;
```

总行数检查完整性，去重数发现业务键重复，时间边界能揭示对象或消息范围截断，金额可暴露映射、转换和默认值错误。再按固定次序抽样检查字符串规范化结果。

<a id="use-the-correct-meaning-of-retry"></a>

### 哪些操作才算重试

同标签重发同批数据、原作业暂停后恢复都保留原有身份。换标签、直接重跑无标签的插入语句、把相同 JSON 再发一遍都会产生新的写入。

<a id="lab-3-load-data-from-a-file-s3-and-kafka"></a>

## 实验 3　从文件、S3 和 Kafka 导入数据

打开[实验 3　从文件、S3 和 Kafka 导入数据](lab03_load_data.ipynb)，预计用时 30 分钟。

复用 `doris_course`，分别写入 `events_stream`、`events_s3` 和 `events_routine`。检查同标签重试和整批拒绝，读取完整 Parquet 数据，启动本地 Kafka 3.9.1（下载约 0.2 GB），分四批各发 256 条消息，观察积压、提交和可见行数，再暂停、恢复和终止作业。

<a id="shared-dataset"></a>

### 共用数据集

CSV 与 JSON Lines 使用相同的 1,024 个事件，S3 则包含实验 1 的全部 10,158,080 行。最后预测把坏行比例上限改成 `0.1` 会怎样，再动手验证。折叠的参考答案支持 Run All，结束后保留原表。

<a id="summary"></a>

## 小结

- 导入选型从生产者如何交付数据、业务何时需要看到结果以及失败如何重试开始。
- Stream Load 接收推送，S3 导入由 Doris 主动读取，Routine Load 持续消费，而 Group Commit 可合并频繁的小写入。
- CSV 必须指定正确的分隔符与列映射。同步响应中的写入、过滤和未选中行数各有含义。
- S3 TVF 提供临时关系，`INSERT INTO SELECT` 才把查询结果写入内表。
- Routine Load 将微批数据和 Kafka 偏移量一起提交，恢复后从已提交位置继续。
- 坏行比例超出上限时整批失败。响应丢失时按原批次身份重试，再用行数、唯一标识、时间边界和金额核验。

<a id="quiz-3-loading-data-into-apache-doris"></a>

## 测验 3　将数据导入 Apache Doris

打开[测验 3　将数据导入 Apache Doris](quiz03_load_methods_and_retry_safety.ipynb)。接下来学习[模块 4　在 Apache Doris 中建模](../../level2/module04-modeling/course.md)。

测验有六道单选题，无需启动 Doris。

<a id="references"></a>

## 参考资料

- [数据导入概述](https://doris.apache.org/docs/4.x/data-operate/import/load-manual/)
- [Stream Load](https://doris.apache.org/docs/4.x/data-operate/import/import-way/stream-load-manual/)
- [S3 表值函数](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/table-valued-functions/s3/)
- [INSERT INTO SELECT](https://doris.apache.org/docs/4.x/data-operate/import/import-way/insert-into-manual/)
- [Routine Load](https://doris.apache.org/docs/4.x/data-operate/import/import-way/routine-load-manual/)
- [Routine Load 原理与实践](https://doris.apache.org/docs/4.x/data-operate/import/load-best-practices/routine-load-best-practices/)
- [Group Commit](https://doris.apache.org/docs/4.x/data-operate/import/load-best-practices/group-commit-manual/)
- [Apache Doris 项目简介](https://github.com/apache/doris)
