<a id="optional-reading-continuous-ingestion"></a>

# 选读　持续导入

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 数据仓库 · 第 1 阶段 · 模块 5 |
| Doris | Apache Doris 4.1.3 |
| 选修实验 | [实验 5A](optional05_kafka_routine_load.ipynb) 使用 Kafka，Docker 需 8 GiB 内存。[实验 5B](optional05_flink_mysql_cdc.ipynb) 使用 MySQL 和 Flink CDC，需 10 GiB |
| 预计用时 | 阅读 30 分钟，测验 10 分钟。两个实验另需 30 和 40 分钟 |

[模块 5 讲义](course.md) · [持续导入测验](quiz05_continuous_ingestion.ipynb)

<a id="goal"></a>

## 阅读目标

让 Doris 持续接收消息或数据库变更，理解作业如何从中断处继续，避免遗漏或重复。本篇有独立测验，模块 6、7 与主线测验均不依赖本篇。

<a id="learning-objectives"></a>

## 学习目标

1. 解释作业为何保存进度，区分进度和业务版本。
2. 查看 Routine Load 的状态和进度，选择暂停、恢复或停止。
3. 说明 CDC 如何从快照转入增量，检查点和保存点记录了什么。
4. 为新作业选择从头、从现在或从指定位点读取。
5. 说明源库删除如何传递到 Doris 唯一键表。
6. 解释持续导入作业如何发现文件，为什么迟到且名称靠前的文件会被跳过。

<a id="structure"></a>

## 阅读安排

| 内容 | 用时 | 完成后你能做什么 |
| --- | ---: | --- |
| 进度属于作业 | 4 分钟 | 区分消息偏移量、日志位点与业务版本 |
| Kafka 与 Routine Load | 8 分钟 | 查看主题的消费进度并管理作业 |
| Flink CDC 与 Doris 连接器 | 7 分钟 | 跟踪快照、增量写入、检查点和删除 |
| 如何选择起始位置 | 4 分钟 | 比较从头、从现在和从指定位点读取 |
| Streaming Job 与 CDC_STREAM | 4 分钟 | 说明 Doris 如何持续同步源库变更 |
| 对象存储中的新增文件 | 3 分钟 | 判断哪些新文件会被发现 |
| 测验 | 10 分钟 | 通过六道单选题检验学习成果 |

<a id="progress-belongs-to-the-job"></a>

## 进度属于作业

流没有终点。作业要记住上次处理到哪里，才能在暂停、重启或故障后继续。Kafka 主题（Topic）划分为多个分区，每个分区的消息偏移量（Offset）从 0 开始。Routine Load 按分区记录最后导入的偏移量，不同分区的偏移量不能用来比较先后。CDC 则记录变更日志位点，如 MySQL 的 binlog 文件名和位置。

进度表示读到哪里，模块 7 的 `event_version` 表示订单状态的新旧。可能先收到送达确认，再读到迟来的付款事件，进度前移，状态却不能倒退。

<a id="kafka-and-routine-load"></a>

## Kafka 与 Routine Load

生产者将消息写入主题。Doris 中的 Routine Load 按小批读取，每批用一笔事务写表，同时在 Doris 中保存进度，无需依赖普通 Kafka 消费组提交的偏移量。

```text
Producers ──> Kafka topic (partitions, offsets)
                  │ the job reads continuously
                  ▼
           Routine Load job: a load task every few seconds, progress saved with each commit
                  │
                  ▼
            Doris table
```

`SHOW ROUTINE LOAD FOR <job>` 返回 `State`（RUNNING、PAUSED、STOPPED 或任务间的 NEED_SCHEDULE）、各分区的 `Progress` 和积压量 `Lag`、导入及错误计数 `Statistic`。自动暂停时查看 `ReasonOfStateChanged` 和 `ErrorLogUrls`。

| 语句 | 效果 |
| --- | --- |
| `PAUSE ROUTINE LOAD FOR <job>` | 停读并保留进度，消息留在 Kafka |
| `RESUME ROUTINE LOAD FOR <job>` | 从已保存的位置续读 |
| `STOP ROUTINE LOAD FOR <job>` | 永久结束，无法恢复 |

不要靠重建来重启，新作业可能重读旧消息。`max_error_number=0` 时首个坏行会让作业暂停，但同一任务的有效行仍可写入，进度已越过坏消息。恢复后要另发更正消息。这与 Stream Load 设置 `max_filter_ratio=0` 时整批拒收不同。

**外部环境示例，实验不执行。** 在专用主题发送两条无表头 CSV 消息 `901001,180.00` 和 `901002,80.00`，分别映射到订单号与金额。

<!-- external-service-example -->
```sql
CREATE TABLE orders_kafka_demo (
    order_id BIGINT, order_amount DECIMAL(18,2)
) DUPLICATE KEY(order_id)
DISTRIBUTED BY HASH(order_id) BUCKETS 1
PROPERTIES("replication_num"="1");

CREATE ROUTINE LOAD orders_kafka_job ON orders_kafka_demo
COLUMNS TERMINATED BY ",",
COLUMNS(order_id, order_amount)
PROPERTIES("strict_mode"="true", "max_error_number"="0")
FROM KAFKA(
    "kafka_broker_list"="<broker>:9092",
    "kafka_topic"="<dedicated_topic>",
    "property.kafka_default_offsets"="OFFSET_BEGINNING"
);
SHOW ROUTINE LOAD FOR orders_kafka_job;
SELECT COUNT(*) AS orders, SUM(order_amount) AS amount FROM orders_kafka_demo;
```

应有两行、260.00，单分区下 `Progress` 为 `{"0":"1"}`。没有新消息时作业继续等待，参阅 [Routine Load](https://doris.apache.org/docs/4.x/data-operate/import/import-way/routine-load-manual/)。

<a id="flink-cdc-and-the-doris-connector"></a>

## Flink CDC 与 Doris 连接器

变更数据捕获（CDC）从业务库日志中读取已提交的增删改。Flink 的 MySQL CDC 源先读现有行形成快照，再读 binlog。Doris 连接器将结果写入唯一键表。

```text
MySQL: the table's rows, then its binlog
        │
        ▼
Flink job: MySQL CDC source ── processing ── Doris sink
        │ checkpoints: binlog position and operator state
        ▼
Doris Unique Key table
```

作业按间隔保存检查点（Checkpoint），记录 binlog 位点与算子状态。开启两阶段提交时，Doris Sink 在检查点完成时提交对应事务，从检查点恢复可避免漏写或重写。保存点（Savepoint）由用户主动请求，如用 `flink stop` 有序停机再恢复。两者都要求源库仍保留该位点以来的日志。

更新按同键替换。删除需要开启 `sink.enable-delete`，让连接器写入删除标记，Doris 才会移除该键。核对源主键、目标唯一键和连接器设置，实测插入、更新、删除与重启。参阅 [Flink Doris Connector](https://doris.apache.org/docs/4.x/connection-integration/data-integration/flink-doris-connector/)。模块 7 会验证删除标记和版本的关系。

`SHOW MASTER STATUS` 给出 MySQL 已写到的日志末端。要了解作业读到哪里，应看检查点。实验 5B 会在停机期间继续修改源表，再从保存点追平。

<a id="where-a-new-job-starts"></a>

## 如何选择起始位置

| 目标 | Routine Load | Flink MySQL CDC |
| --- | --- | --- |
| 先读取现有数据，再接收新增 | `OFFSET_BEGINNING` | `scan.startup.mode=initial` |
| 仅从现在开始，忽略历史 | `OFFSET_END` | `latest-offset` |
| 从已知位置继续 | 原作业进度 | 检查点、保存点或 `specific-offset` 指定文件和位点 |

Kafka 起点由 `kafka_default_offsets` 指定。`timestamp` 可供新作业找起点，却无法说明同一秒的哪些变更已处理。恢复时用保存的位置。两个作业从头灌入同一张明细表会导致重复。

<a id="streaming-jobs-and-cdc_stream"></a>

## Streaming Job 与 CDC_STREAM

Doris 4.1 起支持持续同步，文档将 MySQL 和 PostgreSQL 路径标为实验性功能。以下示例不在课程中执行，试用前按版本准备源库、JDBC 驱动和同步账户，参阅 [MySQL 单表同步](https://doris.apache.org/docs/4.x/data-operate/import/import-way/streaming-job/continuous-load-mysql-table/)。

`CREATE JOB ... ON STREAMING` 让 Doris 持续执行 `INSERT INTO ... SELECT`，`CDC_STREAM` 读取源表和变更，作业记录进度。

```text
MySQL rows and binlog ──> CDC_STREAM ──> SELECT maps the columns ──> Doris Unique Key table
                     └──── Streaming Job runs it continuously and records its progress ────┘
```

`"offset"="initial"` 先读已有行，`"offset"="latest"` 只读后续变更。多表可评估 `FROM MYSQL (...) TO DATABASE ...`，自动创建目标表不意味着能跟随后续表结构变化。参阅 [CDC_STREAM](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/table-valued-functions/cdc-stream/) 和 [MySQL 整库同步](https://doris.apache.org/docs/4.x/data-operate/import/import-way/streaming-job/continuous-load-mysql-database/)。

**外部环境示例，实验不执行。** `demo.orders` 以 `order_id` 为主键，另有 `status`，初始一行 `(901001, 'CREATED')`。

<!-- external-service-example -->
```sql
CREATE TABLE orders_cdc_demo (
    order_id BIGINT NOT NULL, status VARCHAR(20)
) UNIQUE KEY(order_id)
DISTRIBUTED BY HASH(order_id) BUCKETS 1
PROPERTIES("replication_num"="1");

CREATE JOB orders_mysql_job ON STREAMING DO
INSERT INTO orders_cdc_demo (order_id, status)
SELECT order_id, status FROM CDC_STREAM(
    "type"="mysql", "jdbc_url"="jdbc:mysql://<mysql_host>:3306",
    "driver_url"="<driver_jar_url>", "driver_class"="com.mysql.cj.jdbc.Driver",
    "user"="<sync_user>", "password"="<sync_password>",
    "database"="demo", "table"="orders", "offset"="initial"
);
SELECT * FROM jobs("type"="insert")
WHERE ExecuteType = 'STREAMING' AND Name = 'orders_mysql_job';
SELECT order_id, status FROM orders_cdc_demo ORDER BY order_id;
```

先看到 CREATED，在 MySQL 改为 PAID 后应仍为一行，状态变成 PAID。用 `jobs()` 看状态与进度，查表核实数据。用 `PAUSE JOB WHERE jobName = 'orders_mysql_job'` 暂停，`RESUME JOB WHERE jobName = 'orders_mysql_job'` 恢复。参阅[持续导入作业管理](https://doris.apache.org/docs/4.x/data-operate/import/import-way/streaming-job/continuous-load-overview/)。

<a id="new-files-in-object-storage"></a>

## 对象存储中的新增文件

在 `S3` 表值函数上运行 Streaming Job，按文件名顺序发现新文件。

| 到达时间 | 文件名 | 处理 |
| --- | --- | --- |
| 09:00 | orders-001.parquet | 导入，记录进度 |
| 09:05 | orders-002.parquet | 排在进度之后，导入 |
| 09:10 | orders-000.parquet | 排在进度之前，跳过，需单独补入 |

用固定宽度递增编号发布，昨天的迟到订单也放进今天的新文件。覆盖旧名不会形成新批。`CurrentOffset` 指向上次处理的文件，`EndOffset` 是当前批末尾。数据缺失先核对文件名，参阅[从对象存储持续导入](https://doris.apache.org/docs/4.x/data-operate/import/import-way/streaming-job/continuous-load-s3/)。

**外部环境示例，实验不执行。** 复用 Routine Load 示例的两列表结构，指定只接收新文件的目录。

<!-- external-service-example -->
```sql
CREATE TABLE orders_files_demo LIKE orders_kafka_demo;
CREATE JOB orders_files_job ON STREAMING DO
INSERT INTO orders_files_demo (order_id, order_amount)
SELECT order_id, order_amount FROM S3(
    "uri"="s3://<bucket>/incremental/orders-*.parquet",
    "s3.endpoint"="<endpoint>", "s3.region"="<region>",
    "s3.access_key"="<access_key>", "s3.secret_key"="<secret_key>",
    "format"="parquet"
);
SELECT * FROM jobs("type"="insert")
WHERE ExecuteType = 'STREAMING' AND Name = 'orders_files_job';
SELECT order_id, order_amount FROM orders_files_demo ORDER BY order_id;
```

先发布含 `(901001, 180.00)` 的 `orders-001.parquet`，等数据可见再发布含 `(901002, 80.00)` 的 `orders-002.parquet`。无需手动 INSERT，应得两行、260.00。结束时执行 `PAUSE JOB WHERE jobName = 'orders_files_job'` 停止拾取文件。

<a id="summary"></a>

## 小结

恢复要用作业进度，还要保留对应日志。订单状态按业务版本判断，删除必须显式传递。Routine Load 恢复时可能已越过坏行，文件作业会跳过旧名，两种情况都要检查是否需要补发。

<a id="quiz"></a>

## 测验

[持续导入测验](quiz05_continuous_ingestion.ipynb) 含 6 道单选题，无需启动环境。可返回[模块 5](course.md) 或继续学习[模块 6　数据质量与表结构校验](../module06-data-quality/course.md)。
<a id="references"></a>

## 参考资料

- [Routine Load](https://doris.apache.org/docs/4.x/data-operate/import/import-way/routine-load-manual/)
- [Flink Doris Connector](https://doris.apache.org/docs/4.x/connection-integration/data-integration/flink-doris-connector/)
- [Flink CDC 3.4 的 MySQL 连接器](https://nightlies.apache.org/flink/flink-cdc-docs-release-3.4/docs/connectors/flink-sources/mysql-cdc/)
- [持续导入概述](https://doris.apache.org/docs/4.x/data-operate/import/import-way/streaming-job/continuous-load-overview/)
- [CREATE STREAMING JOB](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/job/CREATE-STREAMING-JOB/)
- [CDC_STREAM 表值函数](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/table-valued-functions/cdc-stream/)
- [从对象存储持续导入](https://doris.apache.org/docs/4.x/data-operate/import/import-way/streaming-job/continuous-load-s3/)
