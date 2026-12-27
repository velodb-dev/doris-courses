# Apache Doris 可观测性

在自己的电脑上运行一家网店，模拟支付故障，再用 DOG 技术栈排查。OpenTelemetry Collector 采集日志、指标和链路，Apache Doris 负责存储和查询，Grafana 用来搜索、绘图和告警。八个模块围绕同一次故障展开，从第一笔失败订单一直跟踪到告警解除。你还会为遥测数据设计表，并测量每种设计的效果。

<a id="who-this-course-is-for"></a>

## 适合谁

适合负责服务运维的工程师、想了解应用运行情况的开发者，以及计划用 Doris 分析遥测数据的数据工程师。需要能写包含 `SELECT`、`WHERE`、`GROUP BY` 和连接的 SQL，会启动 Docker 容器、查看日志、调整内存，能运行 Jupyter 单元格并读懂简短的 Python 代码。无需 Doris、OpenTelemetry 或 Grafana 经验。

<a id="what-you-will-learn"></a>

## 学习目标

- 配置 OpenTelemetry Collector 的采集管道，用 SQL 验证三类信号是否到达 Doris。
- 在 Grafana 中用 Lucene 和 SQL 搜索日志，沿链路定位最先出错的 Span，建立故障仪表板。
- 为遥测数据选择表模型、分区、分桶、合并方式、压缩算法、倒排索引和物化视图，通过 `EXPLAIN` 与 Query Profile 评估效果。
- 用 SQL 计算失败率和延迟分位数，寻找故障源，编写窗口函数。用 Litefuse 追踪大模型应用，在 Doris 中查询调用记录。
- 用 Grafana 对 Doris 查询结果设置告警，配置通知路由，用代码维护规则。

<a id="course-outline"></a>

## 课程大纲

每个模块先阅读讲义，再运行实验笔记本，最后做六道单选题。下表用时包含这三部分。

| 阶段 | 模块 | 实验与学习重点 | 用时 |
| --- | --- | --- | --- |
| 1 | [模块 1　DOG 技术栈与可观测性基础](level1/module01-observability-introduction/course.md) | 在示例商城复现支付故障，跟踪日志、指标和链路数据如何进入 Doris。 | 70 分钟 |
| 1 | [模块 2　可观测性数据导入](level1/module02-data-ingest/course.md) | 配置 OpenTelemetry Collector，检查接收、处理、批量写入和字段映射。 | 70 分钟 |
| 1 | [模块 3　可观测性数据可视化](level1/module03-data-visualization/course.md) | 在 Grafana 中定位失败订单，沿调用链找出故障服务并绘制指标图。 | 85 分钟 |
| 2 | [模块 4　可观测性数据的表模型](level2/module04-table-model/course.md) | 比较重复写入对遥测明细、汇总指标和告警状态的影响。 | 70 分钟 |
| 2 | [模块 5　可观测性数据的分区与分桶](level2/module05-partition-bucket/course.md) | 按时间范围和查询条件设计分区与分桶，验证数据裁剪效果。 | 75 分钟 |
| 2 | [模块 6　表属性、物化视图与索引](level2/module06-property-mv-index/course.md) | 检查写入与压缩开销，使用倒排索引和物化视图加速查询。 | 85 分钟 |
| 2 | [模块 7　链路分析与 Litefuse](level2/module07-data-analysis-litefuse/course.md) | 分析跨服务调用和延迟，在 Litefuse 中追踪大模型请求。 | 90 分钟 |
| 2 | [模块 8　使用 Grafana 配置告警](level2/module08-alerting/course.md) | 配置 Grafana 告警规则和通知路由，区分无数据与单台主机失联。 | 95 分钟 |

全程约 11 小时。请按顺序学习，后续实验需要模块 1 启动的服务和故障场景。[选修实验 7A](level2/module07-data-analysis-litefuse/optional07_trace_a_real_model.ipynb) 可在本机追踪真实模型，也可使用你自己的 OpenAI 密钥。

<a id="environment"></a>

## 环境要求

实验在 Docker 中运行。模块 1 启动 DOG 技术栈和 OpenTelemetry 演示商城，压测程序会持续下单。两者来自 [ai-observe-stack](https://github.com/ai-observe/ai-observe-stack) 的固定提交 `2c1fbee`（2026-09-23）。环境单元格将该版本检出到 Git 忽略的 `.runtime/` 目录，不自动更新。`environments/dog-stack/` 下的配置为容器、网络和卷统一加上 `doris-obs` 前缀，增加 Mailpit，并给主机指标加上 Docker 主机名标签。

| 组件 | 镜像 | 容器 |
| --- | --- | --- |
| Apache Doris 4.1.3 | `apache/doris:all-in-one-4.1.3` | `doris-obs` |
| OpenTelemetry Collector | `otel/opentelemetry-collector-contrib:0.144.0` | `doris-obs-otel-collector` |
| Grafana 和 Doris App 插件 | `grafana/grafana:11.4.0` | `doris-obs-grafana` |
| Mailpit，本地邮件服务器和收件箱 | `axllent/mailpit:v1.31.3` | `doris-obs-mailpit` |
| OpenTelemetry 演示商城 Astronomy Shop 2.0.2 | 23 个镜像，大部分为 `ghcr.io/open-telemetry/demo:2.0.2-*` | `doris-obs-demo-*`（23 个） |
| 模块 2 的采集器 | `otel/opentelemetry-collector-contrib:0.144.0` | `doris-obs-log2doris`、`doris-obs-metric2doris`、`doris-obs-traces2doris` |
| 模块 7 的 Litefuse 网页、API 和后台任务 | `litefuse/litefuse-web:26.3.0`、`litefuse/litefuse-worker:26.3.0` | `doris-obs-litefuse-web`、`doris-obs-litefuse-worker` |
| Litefuse 使用的 PostgreSQL、Redis 和对象存储 [Silo](https://github.com/pgsty/silo)（MinIO 的维护分支） | `postgres:17.11`、`redis:7.4.11`、`pgsty/silo:RELEASE.2026-10-18T00-00-00Z` | `doris-obs-litefuse-postgres`、`doris-obs-litefuse-redis`、`doris-obs-litefuse-silo` |
| 选修实验 7A 的 llama.cpp 和 Qwen2.5 0.5B Instruct（4 位量化，Apache 2.0） | `ghcr.io/ggml-org/llama.cpp:server-b11429`，模型来自 [Hugging Face](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF) | `doris-obs-llm` |
| 模块 8 短时产生 CPU 负载 | `busybox:1.37.0` | `doris-obs-cpu-load` |

Doris 镜像摘要为 `sha256:82a5cabc7900ebcd3d080412d636c0cebd6602799fffe2605c652b2ea7d42609`。`SHOW FRONTENDS` 和 `SHOW BACKENDS` 显示的 `doris-4.1.3-rc02-7126cf65d96` 即 4.1.3 发行版使用的构建。

- **平台与软件**　镜像支持 linux/amd64 和 linux/arm64。原课程在 Apple silicon 的 macOS 和 Docker Desktop 上验证过，环境单元格会加上 M4 及之后芯片上 Java 服务所需的选项。Linux 尚未验证，差异见 [Linux 环境](#on-linux)。需安装 Docker、Docker Compose 2.24.4 或更高版本、Git 和 Python 3.10 至 3.13。
- **内存**　给 Docker 至少分配 10 GB。DOG 约用 5 GB，主要由 Doris 使用。商城约用 3 GB，模块 7 起 Litefuse 约用 1 GB，选修实验 7A 的模型服务另需约 0.4 GB。
- **CPU**　模块 8 会以最低优先级让 Docker 主机的所有 CPU 繁忙，最长 5 分钟，用来触发告警。电脑风扇可能加速。
- **磁盘**　镜像约占 21 GB，其中 Litefuse 约占 5 GB。还要预留 Doris 数据空间。选修实验 7A 的镜像和模型另占约 1.7 GB。
- **下载**　DOG 镜像约 2.1 GB，演示商城约 2.7 GB，Litefuse 约 1.2 GB。选修实验 7A 下载约 300 MB 的模型服务及 491 MB 的模型。Grafana 首次启动会下载两个小插件，模块 8 下载约 2 MB 的 busybox 镜像。
- **等待时间**　镜像就绪后模块 1 启动约需一分钟。开启故障后第一笔失败订单通常要等 1 至 3 分钟。模块 8 还有三处需要各等 3 至 6 分钟。
- **账号和密钥**　主线不需要外部账号或密钥。模块 7 使用模拟模型，Litefuse 首次启动时创建本地账号和 API 密钥。选修实验 7A 也能在本机运行模型。若改用 OpenAI API，需自行设置 `OPENAI_API_KEY`。

所有端口只绑定 `127.0.0.1`。需要修改时，在启动 Jupyter 前设置相应变量，例如 `DORIS_OBS_GRAFANA_PORT=23001 .venv/bin/jupyter lab`。环境单元格会预检端口，发现占用就会停止并提示要设置的变量。

| 宿主端口 | 服务 | 环境变量 |
| --- | --- | --- |
| 29030 | Doris FE 查询，MySQL 协议，`root` 空密码 | `DORIS_OBS_QUERY_PORT` |
| 28030 | Doris FE HTTP | `DORIS_OBS_HTTP_PORT` |
| 28040 | Doris BE HTTP | `DORIS_OBS_BE_HTTP_PORT` |
| 23000 | Grafana，用户名和密码均为 `admin` | `DORIS_OBS_GRAFANA_PORT` |
| 24317 | Collector OTLP gRPC | `DORIS_OBS_OTLP_GRPC_PORT` |
| 24318 | Collector OTLP HTTP | `DORIS_OBS_OTLP_HTTP_PORT` |
| 24328 | 模块 2 链路采集器 OTLP HTTP | `DORIS_OBS_TRACES_OTLP_HTTP_PORT` |
| 28082 | 演示商城和开关页面 `/feature` | `DORIS_OBS_DEMO_PORT` |
| 28025 | Mailpit 收件箱 | `DORIS_OBS_MAILPIT_PORT` |
| 23100 | Litefuse 网页及 API，用户 `learner@example.com`，密码 `doris-course-1` | `DORIS_OBS_LITEFUSE_PORT` |
| 28080 | 选修实验 7A 本地模型服务，兼容 OpenAI API | `DORIS_OBS_LLM_PORT` |

<a id="on-linux"></a>

### Linux 环境

- 从 [Docker 软件仓库](https://docs.docker.com/engine/install/) 安装 Docker Engine 和 Compose 插件。发行版自带的 Compose 可能过旧，环境单元格会检查版本。
- 笔记本需以当前用户身份直接运行 `docker`。可以执行 `sudo usermod -aG docker "$USER"`，退出并重新登录后生效。
- Docker Engine 与 Jupyter 和浏览器共享主机内存，请为容器留出至少 10 GB。
- Debian 和 Ubuntu 创建虚拟环境需要 `python3-venv`，可执行 `sudo apt install python3-venv`。
- Doris 会以 root 身份写入 `.runtime/doris-logs/`。删除 `.runtime/` 前用 `lab.teardown()` 将这些文件的所有权转回当前用户。
- 未测试 Rootless Docker 和 Podman。演示采集器需要挂载 `/var/run/docker.sock`。

<a id="get-started"></a>

## 快速开始

1. 安装并启动 Docker，至少分配 10 GB 内存。Linux 用户请先阅读 [Linux 环境](#on-linux)。
2. 在完整仓库中进入 `doris-course/zh-Hans/03-observability`，用 Python 3.10 至 3.13 创建环境。`requirements.txt` 还会从 `../../common` 安装共享的 `doris_labkit`。

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   python -m pip install -r requirements.txt
   ```

3. 在同一目录执行 `.venv/bin/jupyter lab` 启动 JupyterLab。
4. 阅读[模块 1](level1/module01-observability-introduction/course.md)，打开对应实验，按顺序运行单元格。

每个实验的第一个代码单元格会创建 `lab` 对象，用来启动环境、向 Doris 提交 SQL，以及访问 Grafana、Mailpit 和 Litefuse。实验会显示发出的 SQL 或 HTTP 请求，便于用 MySQL 客户端或 `curl` 复现。每个实验在使用数据前都会检查数据，单元格可以重复运行。

<a id="dataset"></a>

## 数据集

本课程无需单独下载数据集，所有遥测数据都来自实验系统。

- [OpenTelemetry 演示商城](https://opentelemetry.io/docs/demo/)（Apache 2.0）由十余个不同语言编写的服务组成。压测程序模拟浏览，每分钟下 1 至 4 单。每分钟约有 10,000 个 Span 和 3,000 行日志写入 Doris，另有服务、主机与容器指标。
- 模块 1 将 `paymentFailure` 设为 50%，支付服务随机拒绝约一半的扣款请求，约一半订单会失败。
- 模块 2 的采集器还会导入 Doris FE 本身的日志和指标。
- 模块 7 向 Litefuse 发送模拟大模型应用的链路。

Doris 导出器在 `otel` 数据库中建表，时间使用 UTC，按 UTC 自然日分区，保留 7 天。Litefuse 使用同一个 Doris 实例中的 `litefuse` 数据库。

<a id="clean-up"></a>

## 清理环境

- `lab.stop_demo()` 停止并移除演示容器和 Docker 为其创建的卷，已写入 Doris 的数据和开关设置会保留。用 `lab.start_demo()` 重新启动。模块 8 会把 `paymentFailure` 恢复到 `off`。
- `lab.stop_litefuse()` 停止并移除 Litefuse 容器，用户、密钥和链路保留在卷及 Doris 中。用 `lab.start_litefuse()` 重新启动。
- `lab.stop_local_model()` 停止选修实验 7A 的模型服务，模型仍留在卷中。
- **若要保留数据，请用 `lab.teardown(keep_data=True)`。** 它保留 DOG、Litefuse、本地模型的数据卷、日志读取位置和开关设置。之后用 `lab.prepare_environment()` 与 `lab.start_litefuse()` 恢复。
- **`lab.teardown()` 会移除本课程的全部容器、网络和卷**，包括演示商城、Litefuse、本地模型、模块 2 的采集器、模块 8 仍在运行的 CPU 负载和 DOG。Grafana 卷中的仪表板和告警也会删除。此操作还会清理 `.runtime/collector-state/` 中的读取位置并关闭故障开关。
- 上游代码与 FE 日志仍留在 `.runtime/`。确定不再需要后可删除该目录。清理函数会把日志文件的所有权转给当前用户。

<a id="troubleshooting"></a>

## 常见问题

| 现象 | 处理方法 |
| --- | --- |
| 端口被占用 | 环境检查会在启动容器前提示变量名。停止占用程序，或指定空闲端口后重启 Jupyter。 |
| 商城无法启动或容器反复重启 | 检查 Docker 是否至少有 10 GB 内存。按单元格列出的容器名运行 `docker logs <container>` 查看原因。 |
| Linux 报 permission denied | 按上文配置 Docker 用户组，重新登录并重启 Jupyter。 |
| Linux 无法删除 `.runtime/` | 先运行 `lab.teardown()`，如需保留数据则运行 `lab.teardown(keep_data=True)`，再删除目录。 |
| Discover 或 Traces 查不到记录 | Doris App 1.0.5 用电脑本地时间和库中的 UTC 时间比较，非 UTC 时区使用 Last 15 minutes 可能漏掉新记录。输入实验 3 打印的 UTC 绝对时间范围。Grafana 仪表板不受影响。 |
| 没有订单失败 | 在[开关页面](http://127.0.0.1:28082/feature)确认 `paymentFailure` 为 `50%`，并检查商城正在运行。每分钟只下 1 至 4 单，首次失败可能要等几分钟。 |
| 模块 8 的 Grafana 不接受管理员密码 | 如果首次登录时改过密码，请在实验中把 `GRAFANA_ADMIN_PASSWORD` 设为新值。其余单元格读取 Grafana 无需登录。 |
| 选修实验 7A 下载模型失败 | 若无法访问 huggingface.co，在启动 Jupyter 前把 `DORIS_OBS_LLM_MODEL_URL` 设为镜像站上同一模型文件的地址。 |
