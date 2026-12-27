# Apache Doris 实时分析

从 10,158,080 条电商事件出发，搭建一套实时分析系统。你会从文件、S3 和 Kafka 导入数据，建立明细表和汇总表，编写分析查询，并在不改变答案的前提下加速查询。最后，你会在 3 个 FE、3 个 BE 的集群上模拟故障，再演练分区过期和误删恢复。每个实验都提供可核对的结果。

<a id="who-this-course-is-for"></a>

## 适合谁

适合开发实时仪表板或分析服务的数据工程师、分析工程师和后端开发者。你需要会写含 `SELECT`、`WHERE`、`GROUP BY` 和 `JOIN` 的 SQL，能读懂简短的 Python 代码并修改参数，会使用 `docker ps`、`docker logs` 等命令。模块 3 会用 `curl` 发 HTTP 请求，模块 9 需要启停容器，实验会给出命令。无需 Doris 使用经验。

<a id="what-you-will-learn"></a>

## 学习目标

- 从 FE 的计划到 BE 的执行，解释列式存储、向量化执行、分区、Tablet、Rowset 和 Segment 怎样影响扫描量。
- 在 Stream Load、S3 表值函数与 `INSERT INTO SELECT`、Kafka Routine Load 和 Group Commit 之间做选择，判断导入是否完成并安全重试。
- 确定数据粒度、表模型、类型和布局，用函数、CTE、窗口和连接分析数据，检查漏行和重复。通过更新、部分列更新、`MERGE INTO` 和删除维护当前状态。
- 用视图、物化视图、索引和统计信息优化查询，通过 `EXPLAIN` 和 Query Profile 验证。
- 观察副本放置、FE 故障转移、多数派写入与跨 BE 的数据移动。比较压缩算法，设置滚动保留窗口并恢复误删分区。

<a id="course-outline"></a>

## 课程大纲

每个模块先读讲义（`course.md`），再按顺序运行实验笔记本，最后做测验。测验无需连接数据库。实验之间会复用数据表。

| 阶段 | 模块 | 实验与学习重点 | 用时 |
| --- | --- | --- | --- |
| 1 | [模块 1　Apache Doris 入门](level1/module01-introduction/course.md) | 启动 Doris，导入电商事件，为后续实验建立基准数据集。 | 70 分钟 |
| 1 | [模块 2　深入理解 Apache Doris 架构](level1/module02-architecture/course.md) | 从 FE 制订计划、BE 执行查询入手，分析分区、分桶和 Tablet 对扫描量的影响。 | 75 分钟 |
| 1 | [模块 3　将数据导入 Apache Doris](level1/module03-loading-data/course.md) | 根据数据源、时延、重放和重试要求选择导入方式。 | 85 分钟 |
| 2 | [模块 4　在 Apache Doris 中建模](level2/module04-modeling/course.md) | 分别为事件明细、最新状态和汇总指标选择表模型。 | 90 分钟 |
| 2 | [模块 5　用 Apache Doris 分析数据](level2/module05-analyzing/course.md) | 用标量函数转换数据，用聚合函数统计指标，用表函数展开行。 | 90 分钟 |
| 2 | [模块 6　在 Apache Doris 中连接数据](level2/module06-joining/course.md) | 区分连接的逻辑语义、物理实现和数据分布策略。 | 95 分钟 |
| 2 | [模块 7　在 Apache Doris 中更新与删除数据](level2/module07-updating-deleting/course.md) | 根据业务需要选择整行写入或更新、部分列更新、删除或 MERGE INTO。 | 65 分钟 |
| 3 | [模块 8　用 Apache Doris 加速查询](level3/module08-query-acceleration/course.md) | 比较普通视图、物化视图、查询改写和二级索引的适用场景。 | 120 分钟 |
| 3 | [模块 9　Apache Doris 的分片、副本与分布式执行](level3/module09-sharding-replication/course.md) | 分析分片与副本的分布、连接时的数据移动和节点故障对可用性的影响。 | 145 分钟 |
| 3 | [模块 10　管理 Apache Doris 存储成本与数据生命周期](level3/module10-managing-data/course.md) | 比较压缩方式，制定分区保留策略，验证误删后的恢复流程。 | 115 分钟 |

时间包括阅读、实验和测验，不含首次下载。三个阶段分别约需 4、6 和 6.5 小时。完成阶段内的实验、练习和测验即可进入下一阶段。

<a id="optional-parts"></a>

### 选修内容

- [连接 Metabase 并制作仪表板](level1/module01-introduction/optional01_metabase_dashboard.ipynb) 使用实验 1 的 `events` 表。需要浏览器，另下载约 0.7 GB，耗时约 20 至 30 分钟。
- 实验 10 第 3 节末尾可以按真实时钟观察分区过期，最多要等到下一个整点。

<a id="lab-dependencies"></a>

### 实验依赖

除实验 9 外，各实验都使用单节点沙箱的 `doris_course` 数据库。每个实验只重建自己的表。若缺少前置表，实验会在修改前停下，提示先运行哪个实验。

| 实验 | 前置条件 | 建表和后续用途 |
| --- | --- | --- |
| 1 | Docker | 启动沙箱，建立含 10,158,080 行的 `events` |
| 2 | 实验 1 的 `events` | 建立 `events_v2`、`events_v3` 和三张小表 |
| 3 | 沙箱，实验会启动 Kafka | 建立 `events_stream`、`events_s3`、`events_routine` |
| 4 | 实验 1 的 `events` | `events_modelled` 供实验 5、6、8、10 使用，另建 `modeling_raw_events`、`modeling_typed_events`、`daily_event_metrics` |
| 5 | 实验 4 的 `events_modelled` | 只读 |
| 6 | 实验 4 的 `events_modelled` | `dim_products` 共 204,231 行，供实验 8 使用，另建 `join_event_cases` 和 `join_product_cases` |
| 7 | 沙箱 | 建立 `order_*` 小表 |
| 8 | 实验 4 的 `events_modelled` 和实验 6 的 `dim_products` | 对象以 `m08_` 开头 |
| 9 | Docker，先停止单节点沙箱 | 使用独立集群，对象以 `m09_` 开头 |
| 10 | 实验 4 的 `events_modelled`，先停止实验 9 集群 | 对象以 `m10_` 开头 |

<a id="environment"></a>

## 环境要求

| 项目 | 要求 |
| --- | --- |
| 平台 | 原课程在 Apple silicon 的 macOS 和 Docker Desktop 上完整运行过。Linux x86_64 使用 Docker Engine。Ubuntu 24.04 EC2（8 vCPU、32 GiB 内存、200 GiB 磁盘）上验证过十个主实验的默认流程和测验入口，不含手动浏览器步骤及选修。Windows 请启用 Docker Desktop 的 WSL 2 集成，在 x86_64 的 WSL 2 Linux 发行版中启动 Jupyter。此版本尚未在 WSL 2 上验证。 |
| 其他平台 | Intel Mac 或 Linux arm64 等组合未验证。即使有对应架构的 Doris、Kafka 和 HAProxy 镜像，实验 1 也会在第一步停止。 |
| 资源 | Docker 至少分配 4 个 CPU、8 GB 内存和 20 GiB 可用磁盘。实验 1 导入时 Doris 内存峰值约 3.1 GiB。实验 9 的 3 个 FE、3 个 BE 和 HAProxy 合计峰值约 6.4 GiB。先停单节点沙箱，若只分配了 8 GB，还要停 Kafka 和 Metabase，参见[清理环境](#clean-up)。 |
| 下载 | `apache/doris:all-in-one-4.1.3` 下载约 1.9 GB，落盘约 4.5 GB。实验 3 用 `apache/kafka:3.9.1`（0.2 GB），实验 9 用 `haproxy:3.0.30-alpine3.24`（20 MB），选修用 `metabase/metabase:v0.59.6.3`（0.7 GB）及 GitHub 上的 Doris 驱动（19 KB）。已有镜像会复用。实验 1 和 3 各读取 72 MiB 的 S3 数据，实验 3 另下载三个小文件。实验 9 首次读取分布于 40 个文件中的七小时数据，约需读取 59 MB。Python 包来自 PyPI。 |
| Doris 版本 | Apache Doris 4.1.3，镜像摘要为 `sha256:82a5cabc7900ebcd3d080412d636c0cebd6602799fffe2605c652b2ea7d42609`。`SHOW FRONTENDS` 和 `SHOW BACKENDS` 显示的 `doris-4.1.3-rc02-7126cf65d96` 即发行版所用构建。 |
| 网络 | 需访问 Docker Hub、PyPI、`s3.us-east-1.amazonaws.com` 和 `doris-public-dataset.s3.us-east-1.amazonaws.com`（HTTPS），选修还要访问 GitHub。在中国大陆等地区，Docker Hub 和 AWS 美国东部节点可能较慢或不可达，可用所在网络提供的镜像站或代理。实验延长了 S3 超时时间。原课程测试中，直连导入 72 MiB 用时 11 秒至 2 分钟，经约 60 KB/s 的代理用时 22 分钟，同一代理下实验 9 首次导入用了 13 分钟。 |
| 账号和密钥 | 无需账号或密钥，匿名读取公开数据。 |
| Python | 3.9 至 3.13。若 `python3 --version` 显示 3.14 或更高版本，请指定受支持的解释器创建环境。 |

<a id="ports-and-docker-objects"></a>

### 端口与 Docker 资源

资源名以 `doris-rta` 开头，宿主端口只绑定 `127.0.0.1`。如需改端口，请在启动 Jupyter 前设置变量，每次启动使用相同的值。笔记本、Shell 单元格和 Compose 文件共用这些配置。

| 组件 | Docker 资源 | 宿主端口及环境变量 |
| --- | --- | --- |
| 单节点沙箱 | 容器和网络 `doris-rta`，卷 `doris-rta-fe-meta`、`doris-rta-be-storage` | FE 查询 19030（`DORIS_RTA_QUERY_PORT`），FE HTTP 18030（`DORIS_RTA_HTTP_PORT`），BE HTTP 18040（`DORIS_RTA_BE_HTTP_PORT`） |
| 实验 3 的 Kafka | 项目和容器 `doris-rta-kafka` | 19092（`DORIS_RTA_KAFKA_PORT`） |
| 选修 Metabase | 容器 `doris-rta-metabase`，卷 `doris-rta-metabase-data` | 13000（`DORIS_RTA_METABASE_PORT`） |
| 实验 9 集群 | 项目 `doris-rta-m09`，3 个 FE、3 个 BE 和 HAProxy | FE 查询 19130、19131、19132（`DORIS_RTA_M09_FE1_QUERY_PORT`、`DORIS_RTA_M09_FE2_QUERY_PORT`、`DORIS_RTA_M09_FE3_QUERY_PORT`），FE HTTP 18130、18131、18132（`DORIS_RTA_M09_FE1_HTTP_PORT`、`DORIS_RTA_M09_FE2_HTTP_PORT`、`DORIS_RTA_M09_FE3_HTTP_PORT`），BE HTTP 18140（`DORIS_RTA_M09_BE_HTTP_PORT`），HAProxy 19230（`DORIS_RTA_M09_PROXY_PORT`），统计页 18230（`DORIS_RTA_M09_PROXY_STATS_PORT`） |

例如可用 `DORIS_RTA_QUERY_PORT=29030 DORIS_RTA_HTTP_PORT=28030 DORIS_RTA_BE_HTTP_PORT=28040 .venv/bin/jupyter lab` 启动。沙箱内部的 FE 仍监听 9030 和 8030。FE 会把 Stream Load 请求重定向到 BE 注册的地址，因此 BE 的 HTTP 端口在容器内外必须一致。

沙箱是供学习使用的单 FE、单 BE、单副本存算一体环境。具名卷保留元数据和表数据。实验 9 前请执行 `docker stop doris-rta`，实验 10 前要停掉实验 9 的集群。

<a id="get-started"></a>

## 快速开始

1. 在完整仓库的根目录执行以下命令。依赖文件会从 `../../common` 安装共享的 `doris_labkit`。

   ```bash
   cd doris-course/zh-Hans/01-real-time-analytics
   python3.12 -m venv .venv
   .venv/bin/python -m pip install -r requirements.txt
   ```

2. 启动 Docker，确认 `docker info` 成功后，在同一目录启动 Jupyter。若有多个内核，请选择当前 `.venv`。

   ```bash
   .venv/bin/jupyter lab
   ```

3. 阅读[模块 1](level1/module01-introduction/course.md)，打开 `level1/module01-introduction/lab01_start_doris_and_build_baseline.ipynb`。先运行初始化单元格，再依次往下运行。第 2 节启动沙箱，首次下载镜像可能需要几分钟。后续实验复用这个沙箱，若已停止则会重新启动。

<a id="working-through-a-lab"></a>

### 实验操作

- 每步下方的“预期结果”解释如何读懂输出。绿色卡片表示通过，红色卡片会暂停实验并指出差异。先核对详情和运行顺序，再修改数据。
- 每个实验末尾有练习。先预测结果，在空白单元格里编写代码，再展开参考答案。想先独立尝试时请逐格运行，**Run All** 也会运行参考答案。
- 重启内核后请重新初始化。实验 2 至 8 和实验 10 会在开头启动或重连沙箱。实验结束时关闭内核以释放连接，表会保留。

<a id="dataset"></a>

## 数据集

课程数据改编自 Michael Kechinov 发布、[REES46 Marketing Platform](https://rees46.com/en/datasets) 提供的 [eCommerce behavior data from multi category store](https://www.kaggle.com/datasets/mkechinov/ecommerce-behavior-data-from-multi-category-store/data)。保留 `event_time`、`event_type`、`product_id`、`user_id`，增加稳定的 `event_id`，把每个用户分配到八个模拟 `region` 之一，只把购买事件的价格记为 `revenue`。详见模块 1。

- 共 10,158,080 条事件，时间从 2019-12-01 00:00:12 到 2020-03-11 04:53:08，覆盖 2019 年 12 月和 2020 年 3 月中的 26 天，只有 7 天有购买事件。
- AWS `us-east-1` 的 `s3://doris-public-dataset/doris-course/events/v1/events-*.parquet` 包含 40 个 Parquet 文件，共约 72 MiB。S3 TVF 用 `"s3.credentials_provider_type" = "ANONYMOUS"` 读取。根目录和所有前缀支持匿名列举，写入、覆盖和删除需要授权。
- 实验 3 另从 `https://doris-public-dataset.s3.us-east-1.amazonaws.com/doris-course/lab3/v2/` 下载三个样本（共约 250 KB）到 `level1/module03-loading-data/downloads/`。数据位置、字段、预期行数和时间范围见 `datasets/events.yaml`。

<a id="clean-up"></a>

## 清理环境

暂停沙箱并保留数据，下一实验会自动启动，也可运行 `docker start doris-rta`。

```bash
docker stop doris-rta
```

在课程目录中，还可按需停止 Kafka、Metabase 和实验 9 的集群。

```bash
docker compose --file level1/module03-loading-data/compose.kafka.yml stop
docker stop doris-rta-metabase
docker compose --file level3/module09-sharding-replication/compose.multinode.yml stop
```

**下列命令会删除本课程数据。** 只有确定要彻底清理时才在课程目录中执行。

```bash
docker compose --file level3/module09-sharding-replication/compose.multinode.yml down --volumes
docker compose --file level1/module03-loading-data/compose.kafka.yml down --volumes
docker rm -f doris-rta doris-rta-metabase
docker volume rm doris-rta-fe-meta doris-rta-be-storage doris-rta-metabase-data
docker network rm doris-rta
```

未创建过的资源会提示不存在。清理后 `docker ps -a --filter name=doris-rta` 和 `docker volume ls --filter name=doris-rta` 应不再列出资源。还可按需用 `docker image rm` 删除镜像，清理 `.venv/`、实验 3 的下载目录和 `level1/module01-introduction/assets/` 中的 Metabase 驱动。

<a id="troubleshooting"></a>

## 常见问题

| 现象 | 处理方法 |
| --- | --- |
| 实验 1 提示 Unsupported host | 核对[环境要求](#environment)中的平台和架构。 |
| 宿主端口占用 | 单元格会显示端口和占用程序，尚未启动服务。停止占用程序，或按[端口与 Docker 资源](#ports-and-docker-objects)更改变量后重启 Jupyter。 |
| 提示先做另一个实验 | 按[实验依赖](#lab-dependencies)补做后重新运行当前单元格。 |
| 安装或导入 `doris_labkit`、`doris_course` 失败 | 确认 Python 版本、完整仓库、当前课程目录和所选内核。 |
| 连接被拒或沙箱不健康 | 依次查看 `docker info`、`docker ps -a --filter name=doris-rta`、`docker logs --tail 200 doris-rta`。分配至少 8 GB 内存后重跑启动步骤。保留数据卷，以免丢失各实验的表。 |
| 镜像下载失败 | 检查 Docker Hub 连通性，配置可用镜像站或代理后重试。 |
| S3 提示 `curlCode: 28, Timeout was reached` | 确认能访问 `s3.us-east-1.amazonaws.com` 后重跑。对应单元格先清空目标表，可以安全重试。 |
| 实验 9 未能启动 | 核对 CPU、内存、磁盘和单节点沙箱状态。若实验无法自行恢复，执行 `docker compose --file level3/module09-sharding-replication/compose.multinode.yml down`，再从第 1.1 节开始。 |
| 实验 10 第一个单元格停止 | 按提示停止模块 9 集群。 |
