# 模块 3　可观测性数据可视化

<a id="module-3-visualizing-observability-data"></a>

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 可观测性 · 第 1 阶段 |
| Doris | Apache Doris 4.1.3 |
| Grafana | Grafana 11.4.0 和 Doris App 插件 1.0.5 |
| 预计用时 | 约 85 分钟，阅读 30 分钟，实验 45 分钟，测验 10 分钟 |

[课程说明](../../README.md) · [实验 3](lab03_data_visualization.ipynb) · [测验 3](quiz03_observability_visualization.ipynb)

<a id="module-goal"></a>

## 模块目标

在 Grafana 中检索订单日志，沿链路追踪支付故障，排除主机 CPU 过载，在仪表板上保存证据。

<a id="learning-objectives"></a>

## 学习目标

1. 用 Lucene 和 SQL 条件在 Doris App 的 Discover 页面搜索日志。
2. 解释为什么按严重级别检索会漏掉未记作错误的故障。
3. 设置与 Doris 存储时间一致的查询范围。
4. 从日志沿链路找到最先发生错误的 Span。
5. 根据各核心在不同状态的采样值计算主机 CPU 使用率。
6. 用 SQL 和 Grafana 时间宏制作仪表板面板。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 任务 |
| --- | ---: | --- |
| 3.1 Grafana 和 Doris App | 3 分钟 | 选择页面 |
| 3.2 时间范围和时区 | 4 分钟 | 查到最新记录 |
| 3.3 搜索日志 | 7 分钟 | 理解 Lucene、SQL 和倒排索引 |
| 3.4 为什么查不到错误日志 | 3 分钟 | 辨别严重级别过滤的局限 |
| 3.5 阅读链路 | 6 分钟 | 从日志追到故障源头 |
| 3.6 计算主机 CPU 使用率 | 4 分钟 | 从各核心的空闲比例推算整机负载 |
| 3.7 仪表板 | 3 分钟 | 让面板跟随时间范围 |
| 实验 3 | 45 分钟 | 调查支付故障并保存仪表板 |
| 测验 3 | 10 分钟 | 完成 6 道单选题 |

<a id="31-grafana-and-the-doris-app"></a>

## 3.1 Grafana 和 Doris App

DOG 在 Grafana 中配置了名为 **Doris** 的数据源，经 MySQL 协议查询 `otel` 库。本模块的页面与面板均通过它执行 SQL。打开 Grafana 菜单中的 **Doris App**。

| 页面 | 搜索对象 | 用途 |
| --- | --- | --- |
| **Discover** | `otel_logs` 等单张表的记录 | 检索、筛选日志，查看各时段数量 |
| **Traces** | `otel_traces` 中的完整链路 | 按属性、耗时查请求，打开瀑布图 |
| **Dashboard** | Grafana 仪表板 | 保存每分钟计数等 SQL 面板 |

前两项可匿名访问。创建仪表板需要登录。本地实验的管理员账号和密码均为 `admin`，首次登录时可跳过改密。

<a id="32-time-ranges-and-time-zones"></a>

## 3.2 时间范围和时区

导出器写入 UTC 时间，Discover 原样显示。Grafana 自带的面板将查询范围作为精确时刻发送，结果按浏览器时区展示。Doris App 1.0.5 却把浏览器本地时间转为文本，与 Doris 中的 UTC 时间直接比较。

因此在 UTC+8 选择 **Last 15 minutes** 会查到八小时后，结果为空。在 UTC 以西会查到过去，漏掉最新记录。只有浏览器使用 UTC 时相对范围才符合预期。请在 Discover 和 Traces 的 **Absolute time range** 填入实验打印的 UTC 起止时间。结果为空时先核对时间范围，再判断数据是否缺失。

Traces 的瀑布图仍用浏览器时区，UTC+1 的机器上同一 Span 在 Discover 显示 19:37，在瀑布图可能显示 20:37。

![Doris App 用本地时间文本比较 UTC 时间，仪表板则传递精确时刻并转换显示时区。](images/01-grafana-time-range-paths.png)

*插件页面填绝对 UTC 时间，仪表板可用相对范围。*

**图中术语**　TIME RANGES: ALIGN WITH UTC（按 UTC 对齐时间范围） · BROWSER-LOCAL TEXT（浏览器本地时间文本） · UTC TIMESTAMPS（UTC 时间戳） · MISMATCH OUTSIDE UTC（非 UTC 时区下时间错位） · ABSOLUTE UTC RANGE（UTC 绝对时间范围） · MATCHING TIMES（时间一致） · GRAFANA DASHBOARD（Grafana 仪表板） · EXACT INSTANTS（精确时刻） · BROWSER-LOCAL DISPLAY（按浏览器本地时间显示）

<a id="33-searching-logs"></a>

## 3.3 搜索日志

Discover 的 **Mode** 可选 Lucene 或 SQL。插件会把 Lucene 表达式转换为 SQL。

| Lucene | 含义 | SQL |
| --- | --- | --- |
| `service_name:cart` | 包含指定词 | `service_name MATCH_ANY 'cart'` |
| `body:"POST /api/checkout"` | 各词按顺序相邻 | `body MATCH_PHRASE 'POST /api/checkout'` |
| `severity_number:>=17` | 数值比较 | `severity_number >= 17` |
| `a AND b`、`a OR b`、`NOT a` | 逻辑组合 | 写法相同 |

SQL 模式直接输入 `WHERE` 后面的条件，如 `severity_number >= 17 AND service_name = 'cart'`。涉及函数或 `VARIANT` 子列时更方便。

导出器为 `otel_logs` 的 `body` 列建了**倒排索引**，导入时记录每个词出现在哪些行。`unicode` 分词器把 `"POST /api/checkout?currencyCode=USD HTTP/1.1" 500` 拆成小写词 `post`、`api`、`checkout`、`currencycode`、`usd`、`http`、`1.1`、`500`。`MATCH_ANY` 要求任一词命中，`MATCH_ALL` 要求全部命中，`MATCH_PHRASE` 还要求顺序一致且相邻。利用索引可避免遍历所有正文。

短语匹配按词比较，因此 `POST /api/checkout` 和 `post api checkout` 找到的行相同。但在网页下单时，路径为 `/api/checkout?currencyCode=USD`，`checkout` 与 `http` 之间多了查询参数，`"POST /api/checkout HTTP/1.1 500"` 会漏掉它。用 `AND` 连接两个短语，改成 `body:"POST /api/checkout" AND body:"HTTP/1.1 500"`，就能兼顾网页和压测程序发出的请求。

<a id="34-when-failures-are-not-error-logs"></a>

## 3.4 为什么查不到错误日志

`severity_number:>=17` 能找到 ERROR 和 FATAL，无论来源用什么文字标记。本次可能只查到少量 FE 或演示启动时的错误。支付和结账服务没有向 Collector 发送日志，代理访问日志又没有严重级别。应直接搜索结账请求的 HTTP `500`。只有确认故障会以相应形式上报，才能根据查询为空判断没有故障。

<a id="35-reading-a-trace"></a>

## 3.5 阅读链路

点击 Discover 中失败请求的 `trace_id`，在 **Trace Panel** 查看瀑布图。

1. 每行是一个 Span，列出加粗的服务名、操作名和耗时。缩进表示父子关系，右侧横条显示开始时间和耗时。
2. 红色图标表示错误。支付失败后，结账服务的对外调用及自身请求、前端、代理、压测程序都可能报错。
3. 沿子节点向下找，直到某个错误 Span 没有出错的子节点。本例是支付服务的 `grpc.oteldemo.PaymentService/Charge`。子节点 `charge` 等无错误。
4. 点击查看类型、状态和属性。`grpc.error_message` 为 `Payment request failed. Invalid token. app.loyalty.level=gold`。

**Traces** 页按开始时间和耗时标点，列出链路、Span 与服务。**Service**、**Operation** 过滤根 Span，压测订单的根操作为 `POST`，显示为 `load-generator:POST`，网页订单可能是 `frontend-web`。**Tags** 匹配任一 Span 的属性。`http.status_code=500` 也会命中启动阶段无关的 GET 请求，须再核对根操作及相关服务。

![从失败访问日志获取链路 ID，沿前端、结账的错误逐层找到支付 Charge。](images/02-log-to-failure-origin.png)

*上游会传播错误，沿调用关系往下找才能定位起点。*

**图中术语**　FOLLOW THE TRACE FIND THE ORIGIN（沿链路查找故障源） · ACCESS LOG（访问日志） · TRACE WATERFALL（链路瀑布图） · ERROR PROPAGATED（错误向上传播） · FAILURE STARTS HERE（故障起点） · NO ERROR（无错误） · SPAN ATTRIBUTES（Span 属性） · trace_id（链路标识）

<a id="36-measuring-a-hosts-cpu"></a>

## 3.6 计算主机 CPU 使用率

主机过载可能让多个服务同时出错。DOG Collector 每 15 秒向 `otel_metrics_gauge` 写入 Docker 主机的 `system.cpu.utilization`。macOS 和 Windows 的主机是 Docker Desktop 的 Linux 虚拟机，Linux 上则为本机。

每行表示一个核心从上次采样起处于某个状态（`user`、`system`、`idle` 等）的时间比例，范围 0 至 1，核心和状态记在 `attributes`。8 核乘以 8 种状态，每轮 64 行。空闲 97% 的核心对应 `idle` 行的值为 `0.97`，所以 `value > 0.9` 可能主要找到了空闲核心。应先求所有核心的平均空闲比例，再用 1 减它。

```sql
SELECT (1 - AVG(value)) * 100 AS busy_percent
FROM otel_metrics_gauge
WHERE metric_name = 'system.cpu.utilization'
  AND attributes['state'] = 'idle'
  AND scope_name LIKE '%hostmetricsreceiver%'
  AND resource_attributes['host.name'] IS NOT NULL
  AND timestamp >= UTC_TIMESTAMP() - INTERVAL 1 MINUTE
```

演示 Collector 和两个 Python 服务也上报同名指标。用采集范围及主机名条件锁定 DOG 数据。故障前后主机 CPU 使用率均约 5% 至 15%，可以排除过载。模块 8 将按 90% 设置告警。

![筛选 DOG 主机指标接收器的 idle 样本，按核心求均值后取补数并换算百分比。](images/03-host-cpu-from-idle-samples.png)

*空闲比例越大，核心越闲。*

**图中术语**　HOST CPU FROM IDLE SAMPLES（用空闲样本计算主机 CPU 繁忙度） · PER-CORE SAMPLES（各核心的样本） · core（核心） · state（状态） · value（值） · DOG HOST METRICS（DOG 采集的主机指标） · AVG(idle)（平均空闲占比） · HOST BUSY %（主机繁忙百分比）

<a id="37-dashboards"></a>

## 3.7 仪表板

面板由数据源、查询和可视化组成，能自动刷新。选择 Doris 数据源，在 **Code** 模式编写 SQL，**Format** 设为 **Time series**。查询返回名为 `time` 的时间列，每个序列对应一个数值列。

| 宏 | Grafana 替换后的内容 |
| --- | --- |
| `$__timeFilter(timestamp)` | 当前仪表板时间范围的筛选条件 |
| `$__timeGroupAlias(timestamp, 1m)` | 每分钟的起始时间，别名 `time` |

宏传递精确时刻，因此 **Last 30 minutes** 适用于各时区。实验的 `Payment incident` 仪表板用堆叠柱展示每分钟成功和失败订单，另一面板显示主机 CPU。Grafana 在自身数据库保存仪表板，有查看权限即可通过 API 读取，实验据此检查结果。

<a id="lab-3-investigate-the-payment-failures-in-grafana"></a>

## 实验 3　在 Grafana 中排查支付故障

打开[实验 3　在 Grafana 中排查支付故障](lab03_data_visualization.ipynb)，按顺序运行各单元格。

保留模块 1 的环境和故障。确认下单失败，设置 UTC 范围，先按级别搜索，再用 Lucene 和 SQL 查访问日志。从链路找出支付错误，核查 CPU，保存 `Payment incident` 仪表板，最后计算扣款失败比例。

<a id="summary"></a>

## 小结

- Discover 检索表记录，Traces 检索完整请求。插件里使用绝对 UTC 时间，面板用 `$__timeFilter` 和 `$__timeGroupAlias` 时间宏。
- 查询参数会打断短语。按级别查不到错误时，检查实际采集的字段，本例用代理的 HTTP 500。
- 最深的错误 Span 指向支付服务。根据平均空闲比例算出的主机 CPU 使用率一直很低。

<a id="quiz-3"></a>

## 测验 3

打开[测验 3　可观测性数据可视化](quiz03_observability_visualization.ipynb)。共 6 道单选题，无需启动实验环境。

第一阶段到此结束。第二阶段从[模块 4　可观测性数据的表模型](../../level2/module04-table-model/course.md)。

<a id="references"></a>

## 参考资料

- [Grafana 仪表板](https://grafana.com/docs/grafana/v11.4/dashboards/)
- [时间范围](https://grafana.com/docs/grafana/v11.4/dashboards/use-dashboards/)
- [MySQL 数据源、查询编辑器与宏](https://grafana.com/docs/grafana/v11.4/datasources/mysql/query-editor/)
- [倒排索引](https://doris.apache.org/docs/4.x/table-design/index/inverted-index/overview/)
- [检索运算符（MATCH_ANY、MATCH_PHRASE 等）](https://doris.apache.org/docs/4.x/table-design/index/inverted-index/search-operators/)
- [TOKENIZE](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/scalar-functions/string-functions/tokenize/)
- [主机 CPU 指标](https://github.com/open-telemetry/opentelemetry-collector-contrib/blob/v0.144.0/receiver/hostmetricsreceiver/internal/scraper/cpuscraper/documentation.md)
