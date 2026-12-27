# 模块 7　链路分析与 Litefuse

<a id="module-7-trace-analysis-and-litefuse"></a>

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 可观测性 · 第 2 阶段 |
| Doris | Apache Doris 4.1.3 |
| 实验环境 | 模块 1 中的 DOG 技术栈和 OpenTelemetry 演示应用，已开启支付故障模拟，实验还会启动 Litefuse 26.3.0 |
| 预计用时 | 约 90 分钟，阅读 30 分钟，实验 50 分钟（首次下载约 1.2 GB 镜像的时间另计），测验 10 分钟 |

[课程说明](../../README.md) · [实验 7](lab07_data_analysis_litefuse.ipynb) · [测验 7](quiz07_analysis_and_litefuse.ipynb)

<a id="module-goal"></a>

## 模块目标

用 SQL 分析支付故障期间的全部链路。再用 Litefuse 追踪一个大语言模型（LLM）应用，在 Doris 中查询它的调用记录。

<a id="learning-objectives"></a>

## 学习目标

1. 从服务端 Span 计算每个操作的失败率和延迟。
2. 结合样本量正确解读延迟分位数。
3. 用 SQL 从多条链路中找出每次故障的起源服务。
4. 用窗口函数根据相关行计算每一行的结果。
5. 说明大模型应用链路相对服务 Span 还记录了哪些信息。
6. 在 Doris 中定位大模型应用的链路并用 SQL 查询。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 任务 |
| --- | ---: | --- |
| 7.1 从一笔订单到全部请求 | 4 分钟 | 统计各操作的请求、错误和耗时 |
| 7.2 分位数 | 4 分钟 | 解读 P50 和 P99 |
| 7.3 批量查找错误起点 | 6 分钟 | 逐条定位失败源头 |
| 7.4 窗口函数 | 5 分钟 | 保留原始行并计算窗口指标 |
| 7.5 追踪大模型应用 | 5 分钟 | 识别大模型调用的关键数据 |
| 7.6 Litefuse 如何使用 Doris | 6 分钟 | 了解 Litefuse 的存储和查询路径 |
| 实验 7 | 50 分钟 | 分析支付故障，追踪大模型应用 |
| 测验 7 | 10 分钟 | 完成 6 道单选题 |

<a id="71-from-one-trace-to-all-of-them"></a>

## 7.1 从一笔订单到全部请求

模块 3 沿一条链路定位了失败订单。值班时还要回答哪些操作出错、失败多少次、耗时多长、是否都由同一服务引起。对 `otel_traces` 执行 SQL 就能批量分析。

常见的 RED 方法关注请求速率（Rate）、错误（Errors）和耗时（Duration）。筛选故障时段内 `span_kind = 'SPAN_KIND_SERVER'` 的记录，按 `GROUP BY service_name, span_name` 统计各操作。

| 服务和操作 | 请求数 | 失败数 | 失败率（%） |
| --- | ---: | ---: | ---: |
| `checkout` 的 `oteldemo.CheckoutService/PlaceOrder` | 57 | 31 | 54.4 |
| `payment` 的 `grpc.oteldemo.PaymentService/Charge` | 57 | 31 | 54.4 |
| `frontend` 的 `POST` | 207 | 30 | 14.5 |
| `frontend-proxy` 的 `ingress` | 75,022 | 30 | 0.0 |

每笔订单扣款一次，扣款失败就无法下单，`PlaceOrder` 和 `Charge` 的失败率相同。前端还处理其他 POST 请求，代理处理全站流量。分母越来越大，代理层失败率四舍五入后接近零，会掩盖单个操作的严重故障。

导出器的 `duration` 单位是微秒，除以 1,000 才是毫秒。一次实测中失败订单的中位耗时约 6 ms，成功订单约 11 ms。失败时流程在扣款处终止，成功后还要发货、清空购物车、发送确认邮件和写入 Kafka。只对延迟告警可能完全漏掉这次故障。

<a id="72-percentiles"></a>

## 7.2 分位数

平均值容易掩盖少数慢请求。约一半请求耗时不超过 P50（中位数），约 99% 不超过 P99。`PERCENTILE_APPROX(duration, 0.99)` 通过紧凑的统计摘要近似计算 P99，处理百万级 Span 时比全量排序便宜。

只有 57 笔订单时，最慢的一两笔就会左右 P99。75,000 次请求时估计更稳定。若 P50 为 90 ms，P99 为 2 秒，说明约 1% 的请求达到或超过 2 秒，无法据此推出受影响的用户数。`flagd` 的流式连接最长可保持十分钟，其耗时反映连接持续时间，应单独分析。

<a id="73-where-failures-start"></a>

## 7.3 批量查找错误起点

支付失败时，结账、前端、代理和压测程序也会报错。把瀑布图的观察转为 SQL 要避开两个陷阱。

- **只看直接子节点。** 前端的 `POST /api/checkout` 位于两个出错 Span 之间，自身却没报错。只看直接子节点会把前端的 `POST` 和支付的 `Charge` 都判成起点。
- **取最早结束的错误。** 跨服务时钟和 SDK 可能相差不到一毫秒。实测有一条链路中前端调用结账的结束时间比它所等待的结账操作还早 0.7 ms。

本例改按服务比较。同一链路里，若服务端 Span 失败，而该服务自身发出的调用均未报错，就把它列为起点。`NOT EXISTS` 在子查询没有命中时保留当前行。下方省略号代表失败订单的链路 ID 集合。

```sql
SELECT s.service_name, s.span_name, COUNT(DISTINCT s.trace_id) AS failed_orders
FROM otel_traces AS s
WHERE s.span_kind = 'SPAN_KIND_SERVER'
  AND s.status_code = 'STATUS_CODE_ERROR'
  AND s.trace_id IN (... the traces of the failed orders ...)
  AND NOT EXISTS (
      SELECT 1 FROM otel_traces AS c
      WHERE c.trace_id = s.trace_id
        AND c.service_name = s.service_name
        AND c.span_kind = 'SPAN_KIND_CLIENT'
        AND c.status_code = 'STATUS_CODE_ERROR')
GROUP BY s.service_name, s.span_name
```

实验中每笔失败订单都指向 `payment` 的 `Charge`。其他服务各有失败的外部调用，被排除。查询略过最近一分钟，避免支付 Span 尚未到达导致找不到源头。

![前端和结账既有失败的服务端 Span，又有失败的对外调用。支付服务只有前者，因此被保留。](images/01-find-origin-with-service-calls.png)

*在同一链路、同一服务内对比入站请求和对外调用，排除仅传播错误的上游服务。*

**图中术语**　FIND A FAILED SERVER WITHOUT A FAILED OUTGOING CALL（找出自身失败但下游调用未失败的服务） · COMPARE SERVICE CALLS（比较服务调用） · SAME trace_id / SAME service_name（同一链路中的同一服务） · SERVER（服务端） · CLIENT（客户端） · ERROR（错误） · NO FAILED CLIENT CALL（没有失败的客户端调用） · EXCLUDED（排除） · ORIGIN（故障源）

<a id="74-window-functions"></a>

## 7.4 窗口函数

`GROUP BY` 将一组压成一行。窗口函数为每行选出一组相关行计算结果，同时保留所有原始行。`OVER` 子句定义窗口，`ORDER BY` 决定顺序，`PARTITION BY` 将数据分组，各组单独计算。

- `ROW_NUMBER() OVER (ORDER BY timestamp)` 按时间为订单编号。
- `AVG(x) OVER (ORDER BY timestamp ROWS BETWEEN 9 PRECEDING AND CURRENT ROW)` 对当前行及前九行求均值。
- `ROW_NUMBER() OVER (PARTITION BY service_name ORDER BY duration DESC)` 在每个服务内按耗时降序编号。再筛选编号 `<= 3`，得到各服务最慢的三条 Span 及链路 ID。全局 `ORDER BY ... LIMIT 3` 只会保留所有服务合计最慢的三条。

每分钟只有一到四笔订单，失败率可能在 0 和 100% 之间跳动。实验按最近十笔订单计算滚动失败率，故障期间通常在 0.5 上下波动。模块 8 会针对失败率告警。

![每个窗口含当前订单和此前九笔订单，计算一次失败比例后向前移动一行。](images/02-window-functions-keep-each-order.png)

*窗口函数在原始订单旁显示滚动指标。*

**图中术语**　WINDOW FUNCTIONS（窗口函数） · KEEP EACH ORDER（保留每笔订单） · 9 PRECEDING + CURRENT（前九行和当前行） · CURRENT ROW（当前行） · NEXT ROW（下一行） · TEN-ORDER FRAME（十笔订单的窗口） · Order 1–12（第 1 至 12 笔订单） · AVG(failed)（失败比例）

<a id="75-traces-of-an-llm-application"></a>

## 7.5 追踪大模型应用

服务 Span 能描述调用关系和耗时。分析大模型应用还要知道提示词、回答、模型及参数、Token 数、费用和调用前后的步骤，例如检索哪些文档来组装提示词。每个请求对应一条链路，每步对应一个观测记录（Observation），例如请求用 Span、文档检索用 Retriever、模型调用用 Generation。

Langfuse 的 SDK 以 OpenTelemetry Span 发送观测记录。Litefuse 是其开源分支，保留相同 API，将链路存到 Apache Doris。只需把 SDK 指向 Litefuse 地址。Litefuse 补充 DOG 的大模型观测能力，日志、主机指标和服务 Span 仍由 DOG 采集。

实验 7 使用课程问答助手。模拟模型返回预设回答，代码上报提示词、模型名、Token 数及示例费用，无需 API 密钥。选修实验 7A 可改用真实模型和 Langfuse 集成。

<a id="76-litefuse-on-doris"></a>

## 7.6 Litefuse 如何使用 Doris

Litefuse 使用五个容器。Web UI 和 API 共用一个，Worker 负责导入，PostgreSQL 保存用户、项目和 API 密钥，Redis 维护队列，兼容 S3 的 Silo 保存批次。API 存储批次后将任务入队，Worker 用 Stream Load 写入 DOG 共享的 Doris 实例中的 `litefuse` 库，UI 和 API 用 SQL 读取。

Worker 通过 FE 导入，FE 会重定向到 BE 的注册地址。单容器 Doris 注册的是 `127.0.0.1`，在其他容器里会指向容器自身。用 `ALTER SYSTEM MODIFY BACKEND ... SET ("tag.location" = "default", "tag.private_endpoint" = "doris-obs:8040")` 设置私有端点，重定向即可使用客户端访问的主机名和该端口。

项目首条链路到达时，Litefuse 按项目 ID 建表。

- `spans_llm_app` 为明细表，每个观测一行，按 `trace_id`、`start_time`、`span_id` 排序。同步物化视图按天、按链路汇总 Token 和费用。14 列有倒排索引，`input` 和 `output` 使用 `unicode` 分词器，可用 `input MATCH_ANY 'litefuse'` 搜索提示词。
- `traces_scalar_llm_app` 为唯一键表，每条链路一行，后续观测到达时更新。

两表均按天自动分区，按链路 ID 哈希分桶，使用 `BUCKETS AUTO`。查一条链路时，每个命中分区只读一个 Tablet。可直接用 SQL 按用户统计用量和费用。

![Langfuse SDK 把观测数据送到 Litefuse，API 写入 Silo 并在 Redis 排队，Worker 导入 Doris，UI 和 API 查询链路。](images/03-litefuse-llm-data-path.png)

*批次存储、排队和写入是分开的步骤，发送后需等待数据可查。*

**图中术语**　LITEFUSE LLM TRACE PATH（Litefuse 大模型调用链路） · LLM APPLICATION（大模型应用） · OBSERVATIONS（观测记录） · WORK QUEUE（任务队列） · CONSUME（消费） · WORKER（后台工作进程） · STORED BATCHES（已保存的批次） · READ BATCH（读取批次） · USERS（用户） · PROJECTS（项目） · API KEYS（API 密钥） · WEB UI / API（网页和接口）

<a id="lab-7-analyze-traces-with-sql-and-litefuse"></a>

## 实验 7　用 SQL 和 Litefuse 分析链路

打开[实验 7　用 SQL 和 Litefuse 分析链路](lab07_data_analysis_litefuse.ipynb)，按顺序运行各单元格。

检查故障时段的服务端 Span，按操作分析失败率、延迟和源头，计算滚动失败比例。启动 Litefuse，用 Langfuse SDK 追踪问答助手，在 Doris 和 Web 界面对照链路，查看表设计、搜索提示词，再按用户统计链路、Token 和费用。

保持模块 1 的故障环境运行，给 Litefuse 额外预留约 1 GB 内存。[选修实验 7A](optional07_trace_a_real_model.ipynb) 可在本机运行小型开放模型，也可自备密钥调用 OpenAI API。

<a id="summary"></a>

## 小结

- 按操作分析失败率和延迟，结合样本量读分位数。汇总全站请求可能掩盖结账故障。
- 用 `NOT EXISTS` 排除对外调用出错的服务，用窗口函数为每笔订单计算滚动指标。
- Litefuse 在明细表中记录观测，在唯一键表中维护链路，均可用 Doris SQL 分析。

<a id="quiz-7"></a>

## 测验 7

打开[测验 7　链路分析与 Litefuse](quiz07_analysis_and_litefuse.ipynb)。共 6 道单选题，无需启动实验环境。

接着学习[模块 8　使用 Grafana 配置告警](../module08-alerting/course.md)。

<a id="references"></a>

## 参考资料

- [OpenTelemetry 链路追踪](https://opentelemetry.io/docs/concepts/signals/traces/)
- [Apache Doris 链路分析](https://doris.apache.org/docs/4.x/observability/trace/)
- [窗口函数](https://doris.apache.org/docs/4.x/query-data/window-function/)
- [PERCENTILE_APPROX](https://doris.apache.org/docs/4.x/sql-manual/sql-functions/aggregate-functions/percentile-approx/)
- [复杂网络环境下的 Stream Load](https://doris.apache.org/docs/4.x/data-operate/import/load-best-practices/stream-load-in-complex-network/)
- [Litefuse](https://github.com/litefuse/litefuse)
- [Langfuse 可观测性概述](https://langfuse.com/docs/observability/overview)
