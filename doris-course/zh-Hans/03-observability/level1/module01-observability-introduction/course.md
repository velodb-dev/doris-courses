# 模块 1　DOG 技术栈与可观测性基础

<a id="module-1-observability-foundations-in-the-dog-stack"></a>

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 可观测性 · 第 1 阶段 |
| Doris | Apache Doris 4.1.3 |
| 实验环境 | DOG 技术栈（Doris、OpenTelemetry Collector 0.144.0、Grafana 11.4.0）和 OpenTelemetry 演示应用 2.0.2 |
| 预计用时 | 约 70 分钟，阅读 25 分钟，实验 35 分钟（首次下载约 4.8 GB 镜像的时间另计），测验 10 分钟 |

[课程说明](../../README.md) · [实验 1](lab01_observability_introduction.ipynb) · [测验 1](quiz01_observability_foundations.ipynb)

<a id="module-goal"></a>

## 模块目标

启动 DOG 技术栈和它所监测的网店，确认 Doris 收到了日志、指标和链路数据，再触发贯穿课程的支付故障。

<a id="learning-objectives"></a>

## 学习目标

1. 根据排障问题选择日志、指标或链路追踪。
2. 说明链路 ID 和父 Span ID 如何串起一次请求。
3. 区分 DOG 各组件在采集、存储和可视化中的职责。
4. 追踪演示服务的遥测数据如何进入 Doris 表。
5. 判断哪些证据能证明遥测数据已写入 Doris。
6. 用功能开关触发故障并通过遥测数据确认。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 任务 |
| --- | ---: | --- |
| 1.1 为什么需要可观测性 | 3 分钟 | 提出排障问题 |
| 1.2 三种遥测信号 | 6 分钟 | 按问题选择信号 |
| 1.3 链路的组成 | 5 分钟 | 读懂 Span 及父子关系 |
| 1.4 DOG 技术栈与演示应用 | 5 分钟 | 追踪数据路径 |
| 1.5 如何确认数据已经写入 | 3 分钟 | 判断数据是否到达 |
| 1.6 本课程的支付故障 | 3 分钟 | 用功能开关模拟支付故障 |
| 实验 1 | 35 分钟 | 启动环境，查找失败订单 |
| 测验 1 | 10 分钟 | 完成 6 道单选题 |

<a id="11-what-observability-is-for"></a>

## 1.1 为什么需要可观测性

网店有商品、购物车和支付等服务。顾客说“结不了账”，值班工程师要弄清楚有多少人受影响、从何时开始、哪个服务出了什么问题、最近有什么变化。

线上环境往往无法接入调试器，只能靠服务运行时留下的记录，即**遥测数据**。如果凭这些记录连开发时没想到的问题也能回答，系统就具备了**可观测性**。本课程会在本机运行一家网店，用三个开源工具排查它的故障。

<a id="12-three-kinds-of-telemetry"></a>

## 1.2 三种遥测信号

| 信号 | 一条记录代表什么 | 适合回答的问题 | 网店示例 |
| --- | --- | --- | --- |
| 日志（Logs） | 带时间、严重级别和属性的事件 | 当时发生了什么？ | 代理记录的 `"POST /api/checkout HTTP/1.1" 500` |
| 指标（Metrics） | 特定名称和属性组合在某一时刻的测量值 | 多少、多久一次、趋势怎样？ | 主机一个 CPU 核心的空闲时间占比 |
| 链路（Traces） | 一次请求经过各服务形成的 Span 树 | 每步耗时多少，哪里出错？ | 订单经过代理、前端、结账和支付服务 |

指标每个周期只需几个数，长期存储和查询成本低，适合看趋势、分位数和设置告警，却无法定位单次请求。日志可包含报错和调用栈，前提是开发者写了这些内容，且各服务的格式可能不同。链路追踪能跨服务定位耗时和错误源头。模块 3 会在 Grafana 中结合三种信号排查故障。

![指标反映变化，日志给出具体事件，链路追踪定位出错的服务。](images/01-three-telemetry-signals.png)

*先看指标发现变化，再从日志找出请求，最后沿链路追踪根因。*

**图中术语**　THREE SIGNALS（三种信号） · ONE INVESTIGATION（一次排障） · METRICS（指标） · LOGS（日志） · TRACES（链路） · WHAT CHANGED?（什么变了？） · TRENDS + COUNTS（趋势和计数） · WHAT HAPPENED?（发生了什么？） · EVENT DETAILS（事件详情） · WHERE DID IT FAIL?（哪里出了错？） · ONE REQUEST（一次请求）

<a id="severity-and-the-opentelemetry-scale"></a>

### 日志严重级别

`severity_text` 保留程序或库给的原始标签，如 `ERROR`、`Error`、`WARN`。OpenTelemetry 用 `severity_number` 统一不同来源的级别，1 至 4 为 TRACE，5 至 8 为 DEBUG，9 至 12 为 INFO，13 至 16 为 WARN，17 至 20 为 ERROR，21 至 24 为 FATAL。访问日志等未指定级别的记录取 0。

<a id="kinds-of-metrics"></a>

### 指标类型

**Gauge** 记录瞬时值，如 CPU 占比、队列长度。**Sum** 计数器累计已处理的请求等事件，通常从起始时刻起单调增长。**Histogram** 统计请求耗时等测量值落入各区间的次数。三者所需列不同，Doris 分表存储。

<a id="13-inside-a-trace"></a>

## 1.3 链路的组成

一次入站请求、一次对外调用或服务内部的一个步骤都可记为一个 **Span**。常见字段如下。

| 字段 | 含义 |
| --- | --- |
| `trace_id` | 同一请求的所有 Span 共享的链路 ID |
| `span_id` | 当前 Span 的 ID |
| `parent_span_id` | 发起本次操作的父 Span ID，根 Span 没有父节点 |
| `span_name` | 操作名，如 `oteldemo.CheckoutService/PlaceOrder` |
| `span_kind` | 接收请求为 `SERVER`，发起调用为 `CLIENT`，内部步骤为 `INTERNAL`，接收消息为 `CONSUMER`，发送消息为 `PRODUCER` |
| `timestamp`、`end_time`、`duration` | 开始时间、结束时间、耗时 |
| `status_code` | 失败为 `STATUS_CODE_ERROR`，成功可设 `STATUS_CODE_OK`，更常见的是未设置 `STATUS_CODE_UNSET` |
| `span_attributes`、`events` | HTTP 状态码等属性，以及带时间戳的事件，如异常 |
| `resource_attributes` | 产生记录的资源，如服务名（`service.name`，也存为 `service_name`）、版本、主机 |

结账调用支付时，SDK 记录 `CLIENT` Span，通过 HTTP 或 gRPC 请求头中的 W3C `traceparent` 传递链路 ID 和该 Span ID。支付端 SDK 记录 `SERVER` Span，沿用链路 ID，并把前者记为父节点。这种**上下文传播**让我们能把十个服务各自的记录还原成一棵树。SDK 还可把当前链路 ID 和 Span ID 写入日志，方便从日志跳到链路或反查。

![结账服务的入站 Span 发起客户端调用，支付服务端 Span 以该调用为父节点。](images/02-trace-context-propagation.png)

*跨服务后链路 ID 不变，父 Span ID 指明调用关系，日志也能通过共享的 ID 关联。*

**图中术语**　CONTEXT PROPAGATION（上下文传播） · ONE TRACE（同一条链路） · CHECKOUT（结账） · PAYMENT（支付） · SERVER（服务端） · CLIENT（客户端） · LOG（日志） · traceparent（传递父链路信息的请求头）

<a id="14-the-dog-stack-and-the-demo"></a>

## 1.4 DOG 技术栈与演示应用

开源项目 [ai-observe-stack](https://github.com/ai-observe/ai-observe-stack) 组合了 Doris、OpenTelemetry Collector 和 Grafana，简称 **DOG**。OpenTelemetry 提供埋点用的 API 和 SDK、传输协议 OTLP 及采集器 Collector。每种信号有独立的处理流水线，由接收器、处理器和导出器组成。模块 2 将动手配置。

[OpenTelemetry 演示应用](https://opentelemetry.io/docs/demo/) Astronomy Shop 出售望远镜。十多个服务分别使用 Go、Java、.NET、Node.js、Python、PHP、Ruby、Rust 和 C++ 等语言的 SDK。压测程序持续浏览商品、提交订单，产生源源不断的数据。

![演示服务的遥测数据依次经过两个 Collector，把数据写入 Doris，Grafana 再用 SQL 读取。](images/03-dog-telemetry-data-path.png)

*Collector 负责采集和传输，Doris 负责存储和查询，Grafana 负责展示和告警。*

**图中术语**　DOG STACK TELEMETRY PATH（DOG 遥测数据路径） · SERVICES（服务） · DEMO COLLECTOR（演示应用的采集器） · DOG COLLECTOR（DOG 采集器） · DORIS EXPORTER（Doris 导出器） · RESULTS（查询结果） · SPAN METRICS（从 Span 派生的指标） · HOST METRICS（主机指标） · CONTAINER METRICS（容器指标） · DOCKER HOST（Docker 主机）

1. 服务 SDK 通过 OTLP 将三种信号发到演示应用的 Collector。
2. 它按服务和操作统计 Span 数量，补充主机与容器指标，统一通过 OTLP 转发给 DOG Collector。
3. DOG Collector 再加上自身所在 Docker 主机的指标，其 Doris 导出器通常在几秒内通过 HTTP Stream Load 分批导入。
4. 导出器启动时在 `otel` 库建表。Span 进入 `otel_traces`，日志进入 `otel_logs`，指标按类型进入 `otel_metrics_gauge`、`otel_metrics_sum` 等表。Doris 采用列式压缩和多核并行查询，可用 SQL 按链路 ID 关联日志与链路，并用全文索引加速检索，第二阶段会深入介绍。
5. Grafana 用 SQL 查询 Doris。Doris App 插件的 **Discover** 搜索记录，**Traces** 展示链路，仪表板和告警也使用同一数据源。

模块 8 用本地邮件服务器 Mailpit 接收告警。所有组件都在本机 Docker 运行，端口介于 23000 至 29030，绑定 127.0.0.1，详见[课程说明](../../README.md)。

<a id="15-evidence-that-telemetry-arrived"></a>

## 1.5 如何确认数据已经写入

任一段连接或某个导入批次都可能失败，链路正常时日志也可能中断。容器运行只能证明进程已启动。要逐个信号检查表中的**近期记录**，也可通过 Grafana 查看。实验按最近五分钟统计记录数和服务数。导出器写入 UTC 时间，表按 UTC 日期分区，查询用 `UTC_TIMESTAMP()` 与记录时间比较。

<a id="16-the-incident-of-this-course"></a>

## 1.6 本课程的支付故障

服务运行时从 flagd 读取功能开关，修改后无需重启。打开网店的 `/feature` 页面，把 `paymentFailure` 设为 `50%`，支付服务就会随机拒绝约一半的扣款请求。顾客会停留在购物车页，收不到任何提示。

实验 1 将看到结账服务的 `oteldemo.CheckoutService/PlaceOrder` Span 出现 `STATUS_CODE_ERROR`。此后假设尚不清楚根因，模块 2 在各张表和流水线中找证据，模块 3 用 Grafana 排除主机 CPU 问题并定位根因，模块 4 至 8 则优化存储与检索、用 SQL 衡量影响并设置告警。开关会保持生效，直到手动关闭或用 `lab.teardown()` 移除环境。

<a id="lab-1-start-the-dog-stack"></a>

## 实验 1　启动 DOG 技术栈

打开[实验 1　启动 DOG 技术栈](lab01_observability_introduction.ipynb)，按顺序运行各单元格。

1. 启动 Doris、DOG Collector、Grafana 和 Mailpit。
2. 启动演示应用，核查近五分钟的三种信号。
3. 打开网店和 Grafana。
4. 将 `paymentFailure` 设为 50%，确认设置并等待第一笔失败订单写入 Doris。
5. 按服务统计近十分钟的错误 Span。

按照[课程说明](../../README.md)准备至少 10 GB 的 Docker 内存和课程 Python 环境。首次下载约 4.8 GB 镜像，需多预留几分钟。

<a id="summary"></a>

## 小结

- 指标反映趋势，日志描述事件，链路把一次请求经过的服务串起来。
- 链路 ID 标识请求，父 Span ID 连接各步骤。
- 两个 Collector 将遥测数据送入 Doris，Grafana 负责查询展示。用每种信号对应表中的最新记录核实到达情况。
- 支付故障会反映在结账 Span 的错误状态中。

<a id="quiz-1"></a>

## 测验 1

打开[测验 1　DOG 技术栈与可观测性基础](quiz01_observability_foundations.ipynb)。共 6 道单选题，无需启动实验环境。

接着学习[模块 2　可观测性数据导入](../module02-data-ingest/course.md)。

<a id="references"></a>

## 参考资料

- [OpenTelemetry 可观测性入门](https://opentelemetry.io/docs/concepts/observability-primer/)
- [遥测信号](https://opentelemetry.io/docs/concepts/signals/)
- [链路追踪](https://opentelemetry.io/docs/concepts/signals/traces/)
- [指标](https://opentelemetry.io/docs/concepts/signals/metrics/)
- [日志](https://opentelemetry.io/docs/concepts/signals/logs/)
- [上下文传播](https://opentelemetry.io/docs/concepts/context-propagation/)
- [日志严重级别](https://opentelemetry.io/docs/specs/otel/logs/data-model/#field-severitynumber)
- [OpenTelemetry 演示应用](https://opentelemetry.io/docs/demo/)
- [功能开关](https://opentelemetry.io/docs/demo/feature-flags/)
- [Apache Doris 可观测性概览](https://doris.apache.org/docs/4.x/observability/overview/)
- [ai-observe-stack（DOG 技术栈）](https://github.com/ai-observe/ai-observe-stack)
