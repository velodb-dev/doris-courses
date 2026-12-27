# 模块 2　可观测性数据导入

<a id="module-2-ingesting-observability-data"></a>

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 可观测性 · 第 1 阶段 |
| Doris | Apache Doris 4.1.3 |
| Collector | OpenTelemetry Collector Contrib 0.144.0，内含 Doris 导出器 |
| 预计用时 | 约 70 分钟，阅读 30 分钟，实验 30 分钟，测验 10 分钟 |

[课程说明](../../README.md) · [实验 2](lab02_ingest_observability_data.ipynb) · [测验 2](quiz02_ingesting_observability_data.ipynb)

<a id="module-goal"></a>

## 模块目标

为三种信号配置 OpenTelemetry Collector 流水线，将数据导入 Doris。了解各环节的作用和保障范围，从三种信号中寻找同一笔失败订单的证据。

<a id="learning-objectives"></a>

## 学习目标

1. 说明接收器、处理器、导出器和扩展的职责。
2. 根据数据源主动推送或等待抓取的特点选择接收器。
3. 判断批次何时发出，解释发送队列与重试的保障范围。
4. 识别 Doris 导出器中仅在建表时生效的设置。
5. 区分导出调用成功和在 Doris 中查到记录各自能证明什么。
6. 从三种信号中查找请求证据，辨别各服务上报的信号。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 任务 |
| --- | ---: | --- |
| 2.1 Collector 的流水线 | 5 分钟 | 读懂 Collector 配置 |
| 2.2 接收数据 | 6 分钟 | 选择推送、拉取或文件接收器 |
| 2.3 处理数据 | 4 分钟 | 标记来源并组批 |
| 2.4 导入 Doris | 7 分钟 | 理解写入和建表行为 |
| 2.5 OTLP 字段与表列 | 4 分钟 | 定位各字段 |
| 2.6 如何验证记录送达 | 2 分钟 | 验证数据落表 |
| 2.7 一笔失败订单的三种信号 | 2 分钟 | 识别信号来源 |
| 实验 2 | 30 分钟 | 配置三条流水线，追踪失败订单 |
| 测验 2 | 10 分钟 | 完成 6 道单选题 |

<a id="21-a-collector-is-a-set-of-pipelines"></a>

## 2.1 Collector 的流水线

模块 1 的遥测数据经两个 Collector 才到 Doris。本节直接配置 Collector。YAML 文件分为五部分。

| 配置项 | 职责 |
| --- | --- |
| `receivers` | 接收 OTLP 请求、抓取 URL 或读取文件 |
| `processors` | 添加属性、过滤、组批 |
| `exporters` | 将数据发往目标系统，本课使用 Doris 导出器 |
| `extensions` | 提供健康检查、状态存储等辅助服务 |
| `service` | 启用组件，并把组件连接为流水线 |

仅声明组件不会让它运行。每条流水线只处理 `logs`、`metrics`、`traces` 中的一种信号。数据从接收器进入，依次经过列出的处理器，再到导出器。以下是实验 2 日志采集配置的简化版。

```yaml
extensions:
  file_storage:
    directory: /var/lib/otelcol/file_storage

receivers:
  filelog:
    include: [ /var/log/doris-fe/fe.log ]
    start_at: beginning
    storage: file_storage

processors:
  resource:
    attributes:
      - key: service.name
        value: doris-fe
        action: upsert
  batch:
    send_batch_size: 10000
    timeout: 2s

exporters:
  doris:
    endpoint: http://doris-obs:8040
    database: otel
    table:
      logs: otel_logs
    create_schema: false

service:
  extensions: [file_storage]
  pipelines:
    logs:
      receivers: [filelog]
      processors: [resource, batch]
      exporters: [doris]
```

DOG Collector 同样配置了三条独立的流水线，接收 OTLP 并导出到 Doris。日志流水线出错时，链路仍可能正常。

<a id="22-getting-telemetry-in"></a>

## 2.2 接收数据

**推送。** `otlp` 接收器监听 4317（gRPC）或 4318（HTTP），由 SDK 决定发送时间。实验把链路采集容器的 4318 映射到 `127.0.0.1:24328`，方便 Notebook 中的 Python 代码发送请求。没有发送方能访问的接收端口没有用，实验的指标采集器就没有配置 OTLP 接收器。

**拉取。** Doris FE（8030）和 BE（8040）在 HTTP 路径 `/metrics` 暴露 Prometheus 文本指标。`prometheus` 接收器每 15 秒主动抓取一次，将样本转换为 OpenTelemetry 数据点。任务名 `doris_cluster` 成为 `service_name`，目标地址成为 `service_instance_id`。目标宕机时抓取失败，该目标就缺少数据点，被采集程序本身不会察觉。

**读文件。** `filelog` 接收器跟踪 `include` 匹配的文件，如 FE 的 `fe.log`。它用首行模式将 Java 堆栈等多行内容拼成一条记录，再用正则等操作符提取时间和级别。要注意两个细节。

- 日志轮转时 FE 重命名旧文件并新建同名文件。应挂载整个目录，只挂载单个文件会一直指向旧文件。
- `start_at: beginning` 从新文件的首行开始读。`file_storage` 扩展为每个文件保存读取位置，否则重启后会从头重读，产生重复记录。

![OTLP 被动接收，Prometheus 主动抓取，filelog 读取文件并用 file_storage 保存进度。](images/01-collector-receiver-paths.png)

*先确认数据源如何提供数据，再选接收器。*

**图中术语**　SOURCE TO PIPELINE RECEIVERS（数据源与管道接收器） · SERVICE SDK（服务使用的 SDK） · PUSH（主动推送） · METRICS ENDPOINTS（指标端点） · SCRAPE（抓取） · SAMPLES（样本） · LOG DIRECTORY（日志目录） · READ POSITION（读取位置） · PROCESS（处理） · EXPORT（导出） · RESOURCE（资源） · BATCH（批次）

<a id="23-processing-on-the-way"></a>

## 2.3 处理数据

处理器按配置顺序执行。

- `resource` 补充描述来源的资源属性。日志文件缺少服务标识，采集器将 `service.name` 设为 `doris-fe`。链路采集器添加的 `deployment.environment.name` 也能在 Doris 查到。
- `batch` 将记录打包。一次写一万行比逐行导入一万次开销小。达到 `send_batch_size` 或等待达到 `timeout` 就发送，以先到者为准。配置 `timeout: 10s` 后，单条 Span 最多等十秒，高负载时批次满了就发。
- DOG Collector 的 `memory_limiter` 在内存紧张时拒收数据，`transform` 给缺时间戳的日志补上采集器观测到它的时间。

<a id="24-loading-into-doris"></a>

## 2.4 导入 Doris

Doris 导出器将每批数据转为逐行 JSON，用 Stream Load 向 `<endpoint>/api/<database>/<table>/_stream_load` 发送 HTTP `PUT` 请求。Doris 用一个事务写入一张表，响应中给出导入行数及过滤的无效行数。课程容器无法访问单容器 Doris 向 FE 注册的 BE 重定向地址，所以 `endpoint` 直连 BE 的 HTTP 端口 8040。各采集器的 `timezone` 均为 UTC。

- `sending_queue` 用内存保存最多 `queue_size` 个待发送批次，`num_consumers` 控制并发。队列满时拒收新数据，发送方不重试就会丢失。
- `retry_on_failure` 从 `initial_interval` 开始递增重试间隔，最大间隔为 `max_interval`，总时长超过 `max_elapsed_time` 后放弃。

![组批达到大小或时间阈值就进入内存队列，再由 Stream Load 发往 Doris，失败时有限重试。](images/02-batch-queue-stream-load.png)

*短暂中断后有机会恢复。Collector 崩溃或重启会丢失队列，长时间中断也会耗尽重试机会或填满队列。*

**图中术语**　BATCHING（组批） · DELIVERY BOUNDARIES（交付边界） · RECORDS（记录） · BATCH（批次） · OR（或） · SIZE（批量大小） · TIMEOUT（超时） · SENDING QUEUE（发送队列） · IN MEMORY（存放在内存中） · RESTART LOSES QUEUED BATCHES（重启会丢失队列中的批次） · DORIS EXPORTER（Doris 导出器） · RETRY（重试） · TIME LIMIT（时限）

<a id="creating-the-tables"></a>

### 自动建表

设为 `create_schema: true` 时，导出器启动后通过 `mysql_endpoint` 连接 FE 的 MySQL 端口建库，并执行 `CREATE TABLE IF NOT EXISTS`。

| 导出器设置 | 新表属性 |
| --- | --- |
| `history_days: 7` | `dynamic_partition.start = -7`，删除早于七天前的日分区 |
| `create_history_days: 3` | `dynamic_partition.history_partition_num = 3`，初始回建三天 |
| `replication_num: 1` | 每个 Tablet 一份副本，适用于单 BE |

`IF NOT EXISTS` 会跳过已有表，所以 `history_days` 等设置**只在新建表时生效**。DOG Collector 在模块 1 已建好表，实验 2 用 `create_schema: false` 直接写入，用 `SHOW DYNAMIC PARTITION TABLES FROM otel` 检查实际配置。

导出器还创建按分钟统计服务调用的 `otel_traces_graph` 表。`otel_traces_graph_job` 每十分钟处理过去十分钟的 Span。Span 结束几秒后才写入，本轮可能暂时少算。下一轮会重算边界分钟，早于重算窗口的迟到数据仍可能漏掉。开启建表且配置链路流水线的每个 Collector 在启动时都会重建任务，下一轮因此推迟十分钟。导出器还尝试创建 `<table>_services` 物化视图，Doris 4.1.3 会报 `Duplicate column name 'service_name'`。看到 `failed to create materialized view` 警告时，导入仍可继续。

<a id="25-from-otlp-fields-to-columns"></a>

## 2.5 OTLP 字段与表列

| 日志内容 | `otel_logs` 对应列 |
| --- | --- |
| 记录时间 | `timestamp`，UTC 的 `DATETIME(6)` |
| `service.name`、`service.instance.id` | `service_name`、`service_instance_id` |
| 链路与 Span ID | `trace_id`、`span_id`，十六进制文本 |
| 级别、正文 | `severity_number`、`severity_text`、`body` |
| 资源及记录属性 | `resource_attributes`、`log_attributes` |
| 埋点范围名称和版本 | `scope_name`、`scope_version` |

`otel_traces` 还有 `span_name`、`span_kind`、`parent_span_id`、`end_time`、`duration`（微秒）、`status_code`、`status_message`、`span_attributes` 和 `events`。指标进入 `otel_metrics_gauge`、`otel_metrics_sum`、`otel_metrics_histogram`、`otel_metrics_exponential_histogram` 或 `otel_metrics_summary`。各表都有 `metric_name`、`attributes` 和相应类型的数值列。

属性列使用 `VARIANT`。Doris 根据键值推断类型并按子列存储，查询单个键时只读对应子列。`log.file.name` 这类带点的键按嵌套路径存储，实验通过 `log_attributes['log.file.name']` 找到 FE 日志。

![日志的时间、来源、链路上下文映射到固定列，其余属性进入 VARIANT。](images/03-otlp-record-to-columns.png)

*SQL 可以单独读取嵌套属性。*

**图中术语**　OTLP LOG RECORD TO DORIS COLUMNS（OTLP 日志到 Doris 列的映射） · OTLP RECORD（OTLP 记录） · OTLP LOG RECORD（OTLP 日志记录） · DORIS COLUMNS（Doris 表列） · Time（时间） · Trace ID（链路 ID） · span ID（调用片段 ID） · Attributes（属性） · READ ONE PATH（读取指定路径）

<a id="26-what-proves-that-a-record-arrived"></a>

## 2.6 如何验证记录送达

Python 结束 Span 后，SDK 的 `BatchSpanProcessor` 等待后台发送。`provider.force_flush()` 立即发起发送并等待尝试结束。`force_flush()` 返回并不保证写入成功。连接失败可能只记警告，即使 Collector 收到了 Span，后面还有组批和导入。要按链路 ID 轮询 Doris。考虑到十秒组批超时和事务提交后的几秒可见性延迟，通常二十秒内可查到。

<a id="27-one-failed-order-three-signals"></a>

## 2.7 一笔失败订单的三种信号

| 表 | 证据 | 来源 |
| --- | --- | --- |
| `otel_traces` | 约十个服务的 25 至 40 个 Span，`payment` 及其上游出现错误 | 服务 SDK |
| `otel_logs` | 代理的 `"POST /api/checkout HTTP/1.1" 500` 无级别，`cart`、`currency` 等有 `INFO` 记录 | 上报日志的服务 |
| `otel_metrics_sum` | `traces.span.metrics.calls` 统计扣款成功和失败次数，无法区分单笔订单 | 演示 Collector 的 Span 指标 |

`checkout`、`payment`、`frontend`、`product-catalog`、`shipping`、`email` 上报链路却只把日志写到容器输出。用 `docker logs doris-obs-demo-payment` 能看到支付错误，在 Doris 按错误级别查不到。没有记录既可能是没有事件，也可能是没有上报。

<a id="lab-2-ingest-observability-data-into-dog"></a>

## 实验 2　用 OpenTelemetry 向 DOG 导入可观测性数据

打开[实验 2　用 OpenTelemetry 向 DOG 导入可观测性数据](lab02_ingest_observability_data.ipynb)，按顺序运行各单元格。

保持模块 1 的 DOG、演示应用和支付故障运行。依次采集 FE 日志、FE 和 BE 指标、Python 发出的 Span。检查表配置，修改采集器后再发一个 Span 验证变化。最后在三张表中追踪一笔失败订单，按 HTTP 状态统计结账请求。

<a id="summary"></a>

## 小结

- 接收器匹配数据源，处理器依次执行，导出器按批写入，扩展保存读取位置等状态。
- 批次满或超时就发送。内存队列与重试只适合应对短时故障，导出器的建表设置不会修改已有表。
- 按链路 ID 查表核实送达。结合各服务实际发送的信号解读访问日志、Span 和汇总指标。

<a id="quiz-2"></a>

## 测验 2

打开[测验 2　可观测性数据导入](quiz02_ingesting_observability_data.ipynb)。共 6 道单选题，无需启动实验环境。

接着学习[模块 3　可观测性数据可视化](../module03-data-visualization/course.md)。

<a id="references"></a>

## 参考资料

- [OpenTelemetry Collector 配置](https://opentelemetry.io/docs/collector/configuration/)
- [OpenTelemetry 协议（OTLP）](https://opentelemetry.io/docs/specs/otlp/)
- [Filelog 接收器](https://github.com/open-telemetry/opentelemetry-collector-contrib/tree/v0.144.0/receiver/filelogreceiver)
- [Prometheus 接收器](https://github.com/open-telemetry/opentelemetry-collector-contrib/tree/v0.144.0/receiver/prometheusreceiver)
- [文件存储扩展](https://github.com/open-telemetry/opentelemetry-collector-contrib/tree/v0.144.0/extension/storage/filestorage)
- [批处理器](https://github.com/open-telemetry/opentelemetry-collector/tree/main/processor/batchprocessor)
- [发送队列与重试设置](https://github.com/open-telemetry/opentelemetry-collector/blob/main/exporter/exporterhelper/README.md)
- [Doris 导出器](https://github.com/open-telemetry/opentelemetry-collector-contrib/tree/v0.144.0/exporter/dorisexporter)
- [Stream Load](https://doris.apache.org/docs/4.x/data-operate/import/import-way/stream-load-manual/)
- [VARIANT](https://doris.apache.org/docs/4.x/sql-manual/basic-element/sql-data-types/semi-structured/VARIANT/)
- [动态分区](https://doris.apache.org/docs/4.x/table-design/data-partitioning/dynamic-partitioning/)
