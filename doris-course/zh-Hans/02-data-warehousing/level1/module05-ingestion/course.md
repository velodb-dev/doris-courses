<a id="module-5-batch-and-continuous-data-ingestion"></a>

# 模块 5　批量导入与持续导入

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 数据仓库 · 第 1 阶段 |
| Doris | Apache Doris 4.1.3 |
| 实验环境 | 模块 1 的课程沙箱 |
| 预计用时 | 约 90 分钟，阅读 35 分钟，实验 45 分钟，测验 10 分钟 |

[课程说明](../../README.md) · [实验 5](lab05_stream_load.ipynb) · [测验 5](quiz05_load_methods_and_retry_safety.ipynb)

<a id="module-goal"></a>

## 模块目标

分批导入文件，核实写入结果，处理错误和响应丢失，并为持续到达的数据选择合适的导入方式。

<a id="learning-objectives"></a>

## 学习目标

1. 按本地文件、对象存储、消息流、数据库变更或高频小批写入选择导入方式。
2. 将 CSV 列位置、Parquet 字段和默认值映射到目标列。
3. 结合响应、目标行、表间关系和金额判断导入结果。
4. 用 Label 安全重试批次，区分批次重试与业务去重。
5. 说明 Group Commit 如何合并小批写入，以及何时可查。
6. 区分 WWI 历史订单、账户收款和模拟新订单的粒度及金额口径。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 完成后你能做什么 |
| --- | ---: | --- |
| 5.1 如何选择导入方式 | 5 分钟 | 按数据来源和到达方式选方案 |
| 5.2 类型、列映射与默认值 | 6 分钟 | 映射文件字段与目标列 |
| 5.3 Stream Load 请求、响应与重试 | 15 分钟 | 核对响应，处理失败和重复提交 |
| 5.4 用 Group Commit 合并小批写入 | 4 分钟 | 比较三种模式的事务与可见时间 |
| 5.5 导入对象存储文件 | 3 分钟 | 选择同步写入或异步作业 |
| 5.6 历史数据与模拟新订单的粒度 | 2 分钟 | 区分历史明细、账户收款和模拟订单 |
| 实验 5 | 45 分钟 | 批量导入、失败处理与重试 |
| 测验 5 | 10 分钟 | 通过六道单选题检验学习成果 |

<a id="51-choose-a-load-method"></a>

## 5.1 如何选择导入方式

先看数据存在哪里、怎样到达。同样是 Parquet，本地单文件、对象存储中的固定文件集和不断新增文件的目录就需要不同的处理方式。

| 来源与需求 | 方式 | 核实内容 |
| --- | --- | --- |
| 本地 CSV、JSON 或 Parquet，一次一批 | HTTP Stream Load | 响应与目标表 |
| 对象存储中的固定文件，先用 SQL 预览 | S3 表值函数加 INSERT INTO SELECT | 查询结果与目标表 |
| 对象存储中的大批文件，异步处理 | Broker Load | 作业终态与目标表 |
| 应用高频小批写入 | Stream Load 或 INSERT 配合 Group Commit | 数据何时可查 |
| Kafka 消息流 | Routine Load | 作业状态与进度 |
| 业务库增删改 | Flink CDC 等 | 快照、变更与恢复位点 |

这些方法可按场景选择，也可以像模块 4 一样直接查湖表。实验 5 用模拟 CSV 和 WWI 历史 Parquet 练习批量导入，持续导入为选修内容，模块 6、7 无需完成这些选修实验。流式场景见[持续导入](optional05_continuous_ingestion.md)。

<a id="52-types-columns-and-defaults"></a>

## 5.2 类型、列映射与默认值

表结构规定列名、类型和是否允许 `NULL`。金额用 `DECIMAL(18, 2)` 表示共 18 位、两位小数，编号用 `BIGINT`，日期用 `DATE`，事件时刻用 `DATETIME`。约定好空值含义，如未知支付时间不能当成零。参阅[数据类型](https://doris.apache.org/docs/4.x/table-design/data-type/)。

`not-a-number` 无法转成金额，属于类型错误。`999999` 可以转成整数，却可能找不到对应客户，需用模块 6 的客户维度校验。

<a id="tell-the-load-which-column-each-value-fills"></a>

### 把源字段映射到目标列

`orders.csv` 无表头，每行一单，逗号分隔的 11 个字段按下列顺序排列。

```text
order_id,customer_id,order_amount,status,event_version,event_id,
event_time,paid_amount,refund_amount,region,data_source
```

设 `format=csv` 和 `column_separator=,`，用 `columns` 按文件顺序列出目标列名。若客户号和订单号位置互换而映射没换，两者都能转型，导入仍会成功，所以要抽查明细。JSON 数组用 `format=json`、`strip_outer_array=true` 按键名映射。WWI 文件用 `format=parquet`，按同名字段匹配。

源系统用分计价，可在 `columns` 中写 `order_amount = amount_cents / 100.0` 将 18000 转成 180.00。若所有来源都遵循相同规则，可在表定义中使用生成列。参阅[文件与 Group Commit 拓展实验](../extensions/extension45_files_and_group_commit.ipynb)。

<a id="defaults-fill-only-what-a-load-leaves-out"></a>

### 只有省略列时才用默认值

只接新订单的表可将状态默认设为 `CREATED`。若状态多样则应从源读取。不能用默认值推断是否发生支付。

若要尝试，请确认独立实验库中不存在 `orders_defaults_reading`，仅执行一次，勿写入 `orders_imported`。

**SQL 示例，仅供阅读。** 实验不执行。

<!-- reading-only-example -->
```sql
CREATE TABLE orders_defaults_reading (
    order_id BIGINT NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT "CREATED"
) DUPLICATE KEY(order_id)
DISTRIBUTED BY HASH(order_id) BUCKETS 1
PROPERTIES("replication_num"="1");
INSERT INTO orders_defaults_reading (order_id) VALUES (901001);
INSERT INTO orders_defaults_reading (order_id, status) VALUES (901002, 'PAID');
SELECT order_id, status FROM orders_defaults_reading ORDER BY order_id;
```

901001 省略状态，得到 CREATED。901002 指定 PAID，保留原值。默认值不能修复错误数据。

<a id="53-stream-load-request-response-and-retries"></a>

## 5.3 Stream Load 请求、响应与重试

一次 HTTP `PUT` 发送文件，Doris 解析校验后用一笔导入事务提交通过检查的行。参阅[Stream Load 手册](https://doris.apache.org/docs/4.x/data-operate/import/import-way/stream-load-manual/)。

<a id="the-request"></a>

### 读取请求

实验先用 Python 写出完整请求，之后用 `lab.stream_load()` 封装相同操作。

```text
PUT <BE HTTP address>/api/<database>/orders_imported/_stream_load
label: <a name for this batch, kept for retries>
format: csv
column_separator: ,
columns: <the column order of 5.2>
strict_mode: true
max_filter_ratio: 0
group_commit: off_mode
Request body: the bytes of orders.csv
```

严格模式拒绝类型转换失败的行，`max_filter_ratio=0` 令一条拒收就导致整批失败，`off_mode` 让该请求独立提交。

通常客户端先访问 FE，按重定向转到 BE，如 `curl --location-trusted`。沙箱中 BE 注册的是容器内 `127.0.0.1:8040`，映射到主机端口 51040，因此实验直连 BE 并禁用重定向。

<a id="the-response-then-the-table"></a>

### 先看响应，再查目标表

HTTP 200 只说明收到请求，导入结果看 JSON。

```json
{
  "Status": "Success",
  "NumberLoadedRows": 10,
  "NumberFilteredRows": 0
}
```

```sql
SELECT COUNT(*) AS orders, SUM(order_amount) AS amount
FROM orders_imported;
```

应为十笔、1400.00。历史表还要检查键唯一，确保明细关联订单、客户和商品后无丢失或重复。

| Status | 处理方法 |
| --- | --- |
| Success | 核对写入和过滤行数，再查表 |
| Label Already Exists | 本次没有新增，查原批次结果 |
| Fail | 未导入，保存响应并及时读取 ErrorURL |
| Publish Timeout 或没有响应 | 结果未定，保留 Label，重试前先查原事务 |

<a id="a-label-makes-a-retry-safe-for-a-while"></a>

### Label 保护重试有期限

Label 在库内标识批次。若响应丢失，重发相同批次沿用原 Label。若原批次已提交，Doris 返回 `Label Already Exists`。若确认原批次失败，则可重新提交。

Stream Load 和 INSERT 完成后默认保留 Label 12 小时（`streaming_label_keep_max_second`）。单库完成记录超过 2,000 条（`label_num_threshold`）时，最旧的可能提前清除。过期或换 Label 重发会被当作新批，明细表会保留两份。业务去重还需要稳定的键和版本，详见模块 7。

<a id="a-bad-row-fails-the-whole-batch"></a>

### 一行错误如何影响整批

用新 Label 提交两行，其中一行金额为 `not-a-number`。严格模式且过滤比例为零时，响应 `Fail`，`NumberFilteredRows` 为 1，正确行也不会写入，表中仍是十笔、1400.00。`ErrorURL` 中的错误日志仅短期保留，模块 6 会把拒收记录存入表中。

<a id="54-many-small-loads-group-commit"></a>

## 5.4 用 Group Commit 合并小批写入

每笔事务都要提交，并给涉及的 Tablet 新增版本，后续还需合并。Group Commit 将时间相近的小请求合为一笔事务。

| 模式 | 返回时点 | 数据可查时点 |
| --- | --- | --- |
| off_mode | 单次提交后 | 单次提交发布后 |
| sync_mode | 整组提交后 | 整组提交发布后 |
| async_mode | 写入预写日志（WAL）后 | 整组提交发布后 |

达到 `group_commit_interval_ms`（默认 10,000 毫秒）或 `group_commit_data_bytes`（默认 128 MB）就提交。实验将间隔调为两秒。十次单行写入独立提交时版本升至 11，异步合并时通常只到 2，最后一次响应后可能仍查不到，约两秒后一起出现。

![Group Commit 的确认与可见时间](images/01-group-commit-visibility.png)

*图 1　独立写入分别提交，异步 Group Commit 在写入 WAL 后即确认，随后才统一提交并对查询可见。*

**图中术语**　10 small loads（十次小批导入） · 10 transactions（十笔事务） · Rows visible（行已可见） · WAL + response（写入预写日志后响应） · Not visible yet（暂不可见） · One transaction（一笔事务）

`sync_mode` 只合并同时在途的请求，单客户端串行等待可能每笔都要等一个间隔。Group Commit 不能指定自定义 Label，否则报 `label and group_commit can't be set at the same time`。应查看响应的 `GroupCommit` 和自动生成的 Label，不能照搬手动 Label 重试。参阅[Group Commit](https://doris.apache.org/docs/4.x/data-operate/import/load-best-practices/group-commit-manual/)。

<a id="55-files-in-object-storage"></a>

## 5.5 导入对象存储文件

![对象存储文件的两条导入路径](images/02-object-storage-load-choices.png)

*图 2　用 S3 表值函数直接查询，用 INSERT INTO SELECT 保存结果，或提交异步 Broker Load，等 SHOW LOAD 显示 FINISHED。*

**图中术语**　Fixed files（固定文件集） · S3 table function（S3 表值函数） · Inspect（检查文件） · Stores nothing（不写入内表） · Internal table（内表） · Async job（异步作业） · FINISHED（已完成） · Check the table（核实目标表）

以下模板用于外部环境，尖括号为待替换项。[拓展实验](../extensions/extension45_files_and_group_commit.ipynb) 会在课程的 Silo 上运行同类作业。

<!-- external-service-example -->
```sql
LOAD LABEL <database>.orders_files_202601 (
    DATA INFILE("s3://<bucket>/orders/2026-01/*.parquet")
    INTO TABLE <target_table>
    FORMAT AS "parquet"
)
WITH S3 (
    "AWS_ENDPOINT" = "<endpoint>", "AWS_REGION" = "<region>",
    "AWS_ACCESS_KEY" = "<access_key>", "AWS_SECRET_KEY" = "<secret_key>"
)
PROPERTIES ("timeout" = "3600", "max_filter_ratio" = "0");
SHOW LOAD WHERE Label = 'orders_files_202601';
```

重跑前先确定追加、按键更新还是替换一段范围。明细表若重复追加同月文件，该月金额就会翻倍。参阅[Broker Load](https://doris.apache.org/docs/4.x/data-operate/import/import-way/broker-load-manual/) 和 [S3 表值函数](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/table-valued-functions/s3/)。

<a id="56-two-kinds-of-data-two-grains"></a>

## 5.6 历史数据与模拟新订单的粒度

![历史数据、导入练习和已校验的输入](images/03-course-data-lineage.png)

*图 3　WWI 历史表提供业务背景，CSV 用来练习导入，含错误的 JSON 另行暂存并校验，合格数据进入后续模块。*

**图中术语**　WWI history（WWI 历史数据） · 10 business tables（十张业务表） · Loading practice（导入练习） · 10 orders（十笔订单） · Quality input / Raw JSON（用于质量校验的原始 JSON） · Current state + history（当前状态和事件历史）

`orders_imported` 只供本实验使用。模块 6 在新订单中加入三条错误输入，参考 `wwi_customers` 生成 `orders_clean`。模块 7 用 `wwi_products` 和合格订单构建 `orders_current`、`order_events`，供第二阶段使用。

历史包的十张表共 701,846 行，含订单、订单行、客户、商品、发票、账户流水和字典表。订单关联明细后，一行表示一项商品。`COUNT(*)` 数的是商品行，订单数要对订单号去重。

```sql
SELECT o.OrderDate,
       COUNT(DISTINCT o.OrderID) AS orders,
       SUM(l.Quantity * l.UnitPrice) AS order_amount
FROM wwi_orders o
JOIN wwi_order_lines l ON o.OrderID = l.OrderID
GROUP BY o.OrderDate
ORDER BY o.OrderDate
LIMIT 10;
```

WWI 的发票和收款记在客户账户上，无法直接分配到具体订单，详见[发票与账户收款](optional05_invoice_and_receipts.md)。模拟订单 900001 至 900010 沿用 WWI 客户和商品，但价格、区域和时间独立，标记为 `COURSE_SIMULATION`。

<a id="lab-5-batch-loading-failures-and-retries"></a>

## 实验 5　批量导入、失败处理与重试

打开[实验 5　批量导入、失败处理与重试](lab05_stream_load.ipynb)。只需模块 1 的沙箱。提交模拟订单、用同一 Label 重试、观察坏行导致整批失败。再比较两种提交方式的事务数、版本和可见时间。导入 WWI 十张表后验证键、关系与金额，最后为列序变化的 CSV 编写映射。

<a id="summary"></a>

## 小结

- 本地文件、远程固定文件集、异步批次、Kafka、数据库变更和高频小请求各有适用的导入方式。
- CSV 按位置映射，Parquet 按字段名匹配。默认值仅填补省略的列，不能纠正错误输入。
- HTTP 成功后还要看 JSON 中的状态和计数，再检查目标行、键、表间关系和金额。
- Label 只在有效期内保护同一批次重试，业务事件去重还要使用业务键和版本。
- Group Commit 可以减少事务和版本，异步响应表示已写入 WAL，查询可见要等整组提交。
- WWI 历史、模拟订单与质量校验输入用途各异。统计订单要区分商品行，账户收款也不能直接按单分配。

<a id="quiz-5"></a>

## 测验 5

[测验 5　批量导入与持续导入](quiz05_load_methods_and_retry_safety.ipynb) 含 6 道单选题，无需启动实验环境。

选修部分另有[持续导入测验](quiz05_continuous_ingestion.ipynb)。

接下来学习[模块 6　数据质量与表结构校验](../module06-data-quality/course.md)。

<a id="references"></a>

## 参考资料

- [导入概述](https://doris.apache.org/docs/4.x/data-operate/import/load-manual/)
- [Stream Load](https://doris.apache.org/docs/4.x/data-operate/import/import-way/stream-load-manual/)
- [Group Commit](https://doris.apache.org/docs/4.x/data-operate/import/load-best-practices/group-commit-manual/)
- [S3 表值函数](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/table-valued-functions/s3/)
- [INSERT INTO SELECT](https://doris.apache.org/docs/4.x/data-operate/import/import-way/insert-into-manual/)
- [Broker Load](https://doris.apache.org/docs/4.x/data-operate/import/import-way/broker-load-manual/)
- [数据类型](https://doris.apache.org/docs/4.x/table-design/data-type/)
