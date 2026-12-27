# Apache Doris 数据仓库

用订单数据搭建一套可核对、可追溯的数据仓库。你将分批导入订单和历史数据，保留原始输入和拒绝原因，跟踪订单变更，设计事实表和维度表，再把指标发布给仪表板和模型。最后，你会通过角色管理访问权限，演练误删恢复，用资源组隔离不同负载。每个实验都在本机的 Doris 沙箱中运行，提供可验证的结果。

<a id="who-this-course-is-for"></a>

## 适合谁

适合准备或正在用 Doris 建仓的数据工程师和分析工程师。你需要会用 `SELECT`、`WHERE`、`GROUP BY`、`JOIN`，能看懂包含 `try` 和 `finally` 的简短 Python 函数、修改字典或调用参数，会运行 `docker ps` 和 `docker logs`。实验 5 会发起 HTTP 请求，需要了解方法、URL、请求头和状态码。无需 Doris 经验。

<a id="what-you-will-learn"></a>

## 学习目标

- 理解 FE 与 BE、Tablet 和 Rowset 的关系。选择表模型、分区与分桶方式，通过 Catalog 访问湖表，并安全重试批量导入。
- 保存原始输入，分流不合格数据并注明原因。按业务版本维护当前状态和历史，在中断后重放批次。
- 明确事实表和维度表的粒度，核对连接前后的订单数和金额。定义指标口径，检查物化视图和服务表是否与明细一致。
- 通过语义视图给仪表板和模型提供数据，区分 Doris、BI 工具和 AI 应用各自需要检查的事项。
- 通过角色授权并核验审计记录，按保留规则清理和恢复分区，使用 Workload Group 和查询限制隔离负载。

<a id="course-outline"></a>

## 课程大纲

每个模块先读讲义（`course.md`），再运行实验笔记本，最后做测验。测验不需要数据库。实验按模块顺序进行，后面的实验要读取前面留下的表。

| 阶段 | 模块 | 实验与学习重点 | 用时 |
| --- | --- | --- | --- |
| 1 | [模块 1　初识 Doris，分析第一批订单](level1/module01-introduction/course.md) | 连接 Doris，导入订单样本，核对订单明细与金额。 | 55 分钟 |
| 1 | [模块 2　Doris 存储架构与写入机制](level1/module02-architecture/course.md) | 跟踪一批数据的写入过程，分析写入频率对存储的影响。 | 55 分钟 |
| 1 | [模块 3　Doris 表模型、分区与分桶](level1/module03-table-design/course.md) | 根据业务粒度和查询条件选择表模型、分区和分桶方式。 | 60 分钟 |
| 1 | [模块 4　查询外部数据与关联湖表](level1/module04-external-access/course.md) | 直接查询外部文件，关联湖表和内表，判断何时需要导入数据。 | 65 分钟 |
| 1 | [模块 5　批量导入与持续导入](level1/module05-ingestion/course.md) | 批量导入订单并验证重试行为，了解持续导入的适用场景。 | 90 分钟 |
| 1 | [模块 6　数据质量与表结构校验](level1/module06-data-quality/course.md) | 校验输入字段，保留原始记录，追踪每条被拒数据的原因。 | 70 分钟 |
| 1 | [模块 7　数据更新、删除与事件重放](level1/module07-state-changes/course.md) | 处理订单状态的更新与删除，验证乱序和重放后的结果。 | 90 分钟 |
| 2 | [模块 8　视图与物化视图](level2/module08-views-materialized-views/course.md) | 用视图定义查询接口，检查物化视图的刷新与查询改写。 | 117 分钟 |
| 2 | [模块 9　数仓建模与表连接](level2/module09-modeling-and-joins/course.md) | 设计订单事实表和维度表，检查连接是否遗漏或重复计算订单。 | 112 分钟 |
| 2 | [模块 10　指标计算与交付](level2/module10-metric-processing/course.md) | 按统一口径汇总指标，逐组与明细核对后再交付。 | 146 分钟 |
| 2 | [模块 11　面向 BI 和 AI 的数据接口与使用边界](level2/module11-bi-and-ai/course.md) | 用语义视图向报表和模型提供数据，检查指标含义和数据时效。 | 120 分钟 |
| 3 | [模块 12　数据发布、权限与审计](level3/module12-publishing-permissions-audit/course.md) | 通过角色授予最小读取权限，验证授权、撤权和审计记录。 | 123 分钟 |
| 3 | [模块 13　存储与生命周期管理](level3/module13-storage-lifecycle/course.md) | 按月规划分区的保留、归档和清理，验证数据能否恢复。 | 108 分钟 |
| 3 | [模块 14　资源隔离与查询保护](level3/module14-resource-isolation/course.md) | 用 Workload Group 隔离资源，限制高开销查询。 | 100 分钟 |

三个阶段分别约需 8、8 和 5.5 小时，包括阅读、实验和测验，不含首次下载。完成所在阶段的实验、练习和测验后即可继续。

<a id="optional-parts"></a>

### 选修内容

主线课程不依赖这些选修内容。

| 选修项目 | 练习内容 | 前置条件和额外用时 |
| --- | --- | --- |
| [持续导入](level1/module05-ingestion/optional05_continuous_ingestion.md)及[独立测验](level1/module05-ingestion/quiz05_continuous_ingestion.ipynb) | Kafka 与 Routine Load、Flink CDC、Streaming Jobs 与 CDC_STREAM、持续文件导入 | 模块 5 |
| [WWI 发票与账户收款](level1/module05-ingestion/optional05_invoice_and_receipts.md) | 区分 WWI 历史数据中的三种金额 | 实验 5 |
| [实验 5A　Kafka → Routine Load → Doris](level1/module05-ingestion/optional05_kafka_routine_load.ipynb) | 用 Routine Load 消费真实 Kafka 主题 | Docker 分配 4 个 CPU、8 GiB 内存，30 分钟 |
| [实验 5B　MySQL → Flink CDC → Doris](level1/module05-ingestion/optional05_flink_mysql_cdc.ipynb) | 在保存点停止 Flink CDC 作业并恢复 | Docker 分配 4 个 CPU、10 GiB 内存，40 分钟 |
| [模块 2 至 3 拓展实验](level1/extensions/extension23_physical_design.ipynb) | 在 100,000 行数据上比较批次、分区和 Profile | 实验 2、3，25 至 35 分钟 |
| [模块 4 至 5 拓展实验](level1/extensions/extension45_files_and_group_commit.ipynb) | 文件直查、Broker Load、默认列和生成列、三种 Group Commit 模式 | 实验 4、5，按[快速开始](#get-started)安装 PyArrow，30 至 45 分钟 |
| [模块 6 至 7 拓展实验](level1/extensions/extension67_schema_and_delete.ipynb) | 表结构变更、导入删除标记和事件冲突 | 实验 6、7，25 至 35 分钟 |
| 实验 11 第 5 至 6 节 | 根据实验 10 的支付指标约定制作三张 Superset 图表 | 另需约 2 GiB 内存，首次构建需联网，15 分钟 |
| 实验 13 第 6 至 8 节 | 备份到对象存储，再恢复到另一数据库 | 另需 512 MiB 内存，15 分钟 |

完成对应主实验后再逐个做拓展实验，每次只重建自己的 `ext_*` 表。实验 11 和 13 的选修步骤须在笔记本中主动开启。

实验 5A 和 5B 会重建 Doris 容器，把内存上限设为 6 GiB，其中 BE 可用 2.4 GiB。**回到主线前，请重新运行实验 1 的启动与连接步骤。** 这会取消内存限制，保留数据，并恢复之前接入的数据湖、仪表板和备份网络。

<a id="lab-dependencies"></a>

### 实验依赖

各实验共用沙箱中的一个数据库，默认名为 `dw_course_l1_demo`，可用 `DW_DATABASE` 指定。每个实验只重建自己的表，若前置表缺失，会在修改前暂停并给出需要补做的实验。

| 实验 | 前置条件 | 供后续使用的内容 |
| --- | --- | --- |
| 1 | Docker | 运行中的沙箱和数据库 |
| 2、3 | 沙箱 | 无 |
| 4 | 沙箱，实验会启动数据湖 | 模块 4 至 5 的拓展实验复用此数据湖 |
| 5 | 沙箱 | 十张 `wwi_*` 历史表 |
| 6 | 实验 5 的 `wwi_customers`，若缺失则从随附数据包导入 | `orders_clean`、`customers` |
| 7 | 实验 6 的 `orders_clean` 和 `customers`，实验 5 的 `wwi_products`（缺失时补导） | `orders_current`、`order_events` 以及支付、退款、发货记录 |
| 8 | 实验 7 的 `orders_current` 和 `order_events` | 无 |
| 9 | 实验 6 的 `customers` 和实验 7 的两张订单表 | `orders_fact_l2`、`customers_dim_l2` 和数仓案例表 |
| 10 | 实验 9 的 `orders_fact_l2` 和 `dwd_*` 案例表 | `daily_order_metrics_l2` 和案例支付指标 |
| 11 | 实验 10 的 `daily_order_metrics_l2` | `bi_order_metrics_l2` |
| 12 | 实验 9 的 `orders_fact_l2` 和实验 11 的 `bi_order_metrics_l2` | 无 |
| 13、14 | 沙箱 | 无 |

实验 5 至 7 不依赖实验 4 的数据湖，可以单独安排。第一阶段表名中的 `sample` 表示小样本，`raw` 表示原始输入，`current` 表示当前状态。第二、三阶段的表分别以 `_l2` 和 `_l3` 结尾。

<a id="environment"></a>

## 环境要求

- **平台**　原课程在 Apple Silicon 的 macOS 上完整运行过。Linux x86-64 使用相同镜像，未做全程验证。Windows 请用 WSL 2。Jupyter 与 Docker 必须在同一台计算机上运行，笔记本通过 `127.0.0.1` 连接 Doris。浏览器可在另一台计算机上使用。
- **资源**　Docker 至少分配 4 个 CPU、8 GB 内存，预留约 20 GB 磁盘。选修部分的额外要求见上表。
- **版本**　Apache Doris 4.1.3 使用 `apache/doris:all-in-one-4.1.3`，摘要为 `sha256:82a5cabc7900ebcd3d080412d636c0cebd6602799fffe2605c652b2ea7d42609`。`SHOW FRONTENDS` 和 `SHOW BACKENDS` 显示的 `doris-4.1.3-rc02-7126cf65d96` 即本发行版的构建号。

镜像在首次使用时下载。课程使用 Pigsty 维护的 Silo，它是 MinIO 服务端的开源分支（AGPLv3），兼容 MinIO 的 S3 API。

| 镜像 | 用途 | 下载量 | 磁盘占用 |
| --- | --- | --- | --- |
| `apache/doris:all-in-one-4.1.3` | 全部实验，同一容器内一个 FE、一个 BE | 1.9 GB | 4.5 GB |
| `pgsty/silo:RELEASE.2026-10-18T00-00-00Z` | 实验 4、模块 4 至 5 拓展、实验 13 备份 | 60 MB | 210 MB |
| `apache/iceberg-rest-fixture:1.10.0` | 实验 4 的数据湖 | 300 MB | 820 MB |
| `apache/kafka:3.9.0` | 实验 5A | 220 MB | 630 MB |
| `mysql:8.0.33` | 实验 5B | 170 MB | 800 MB |
| `flink:1.20.1-scala_2.12-java11` 和 Maven Central 的三个连接器 JAR，构建为 `doris-course-flink` | 实验 5B | 650 MB | 1.5 GB |
| `apache/superset:4.1.2` 和 PyPI 上的 Doris 驱动，构建为 `doris-course-superset` | 实验 11 的仪表板 | 310 MB 和依赖包 | 1.7 GB |

含 JupyterLab 的 Python 依赖约占 470 MB。仓库内 WWI 数据约 10 MiB，实验 5 将其解压到 `.runtime/wwi/`。

**账号和密钥**　无需云账号或付费数据服务。沙箱的 `root` 为空密码。湖、备份存储和仪表板使用 `environments/` 中的固定凭据，只能用于本地沙箱，切勿在其他系统复用或把密码写进笔记本。实验 11、12、14 创建的 Doris 账号使用自动生成的密码，实验不会显示密码。

端口只绑定 `127.0.0.1`。若需修改，请在启动 Jupyter 前设置环境变量，各次启动保持一致。实验和 Docker Compose 都会读取这些值。

| 端口 | 用途 | 环境变量 |
| --- | --- | --- |
| 52030 | FE MySQL 协议 | `DW_FE_QUERY_PORT` |
| 51030 | FE HTTP | `DW_FE_HTTP_PORT` |
| 51040 | BE HTTP，供 Stream Load 使用 | `DW_BE_HTTP_PORT` |
| 51900 | 实验 4 对象存储 | `DW_LAKE_S3_PORT` |
| 51818 | 实验 4 Iceberg REST Catalog | `DW_LAKE_REST_PORT` |
| 51888 | 实验 11 选修 Superset | `DW_BI_PORT` |
| 51910 | 实验 13 选修备份存储 | `DW_BACKUP_S3_PORT` |

例如运行 `DW_FE_QUERY_PORT=62030 DW_FE_HTTP_PORT=61030 DW_BE_HTTP_PORT=61040 .venv/bin/jupyter lab`。实验 5B 的 Flink 网页端口由 Docker 分配，实验会打印地址。

| Compose 项目 | 启动位置 | 服务 | 卷 |
| --- | --- | --- | --- |
| `doris-warehousing-course` | 实验 1 | `doris` | `fe-meta`、`be-storage` |
| `doris-warehousing-lake` | 实验 4 | `silo`、`rest` | `lake-data`、`lake-catalog` |
| `doris-warehousing-streaming` | 实验 5A、5B | `kafka`、`mysql`、`jobmanager`、`taskmanager` | `kafka-data`、`mysql-data`、`flink-state` |
| `doris-warehousing-bi` | 实验 11 第 5 节 | `superset` | `bi-metadata` |
| `doris-warehousing-backup` | 实验 13 第 6 节 | `silo` | `backup-objects` |

每个项目有独立的 `<project>_default` 网络。实验会将 Doris 接入湖、仪表板和备份网络。容器和卷名包含项目名，例如 `doris-warehousing-course-doris-1`、`doris-warehousing-course_fe-meta`。

多人共用沙箱时，在启动 Jupyter 前为每人设置不同的 `DW_DATABASE`，名称必须以 `dw_course_l1_` 开头。实验 5A 和 5B 使用 `dw_course_l1_streaming`，实验 13 选修恢复到 `<your database>_restore_l3`。角色、用户、行策略、资源组和 SQL 拦截规则由整个沙箱共享。实验 12 和 14 会清理自己创建的临时对象。实验 11 的选修仪表板保留账号 `course_bi_<suffix>`，实验 12 将其授权转交给保留的角色 `course_bi_dashboard_l3`。

<a id="get-started"></a>

## 快速开始

1. 在完整仓库根目录执行以下命令。支持 Python 3.10 至 3.13，若默认版本为 3.14，请指定 `python3.12` 或 `python3.13`。依赖文件会从 `../../common` 安装共享运行库。

   ```bash
   cd doris-course/zh-Hans/02-data-warehousing
   python3.12 -m venv .venv
   .venv/bin/python -m pip install -r requirements.txt
   ```

   模块 4 至 5 的拓展实验另需 PyArrow，可执行 `.venv/bin/python -m pip install -e '.[extensions]'`。

2. 启动 Docker，确认 `docker info` 成功后，在同一目录启动 Jupyter，选择当前 `.venv` 的内核。

   ```bash
   .venv/bin/jupyter lab
   ```

3. 打开[模块 1](level1/module01-introduction/course.md) 和 `level1/module01-introduction/lab01_connect_and_query.ipynb`。若 Markdown 显示源码，右键选择 **Show Markdown Preview**。依次初始化工具、阅读重置提示、启动并连接沙箱。首次下载镜像可能需要几分钟，等 `connection_ok` 显示 1 后继续。

<a id="working-through-a-lab"></a>

### 实验操作

- 按顺序运行各单元格，结合“预期结果”解读输出。绿色卡片表示通过，红色卡片会停止实验并指出差异。先查看详情和执行顺序再修改。
- 在末尾的空白单元格中完成练习，再展开参考答案。**Run All** 会连参考答案一起运行，独立练习时请逐格执行。
- 各实验开头会说明将重建哪些表。重启内核后请重跑开头的连接步骤。需要启动沙箱时回到实验 1。实验结束后可关闭内核释放连接，数据表会保留。

<a id="dataset"></a>

## 数据集

**WWI 历史数据**来自微软的 [Wide World Importers 示例数据库 v1.0](https://github.com/microsoft/sql-server-samples/releases/tag/wide-world-importers-v1.0)，模拟批发业务，采用 MIT 许可（`datasets/wwi/LICENSE.txt`）。模块 1 取十笔订单，税前总额 12220.60。实验 5 导入十张表的 701,846 行，只保留课程所需字段。日期保留在 2013 至 2016 年。客户收款归属账户，不能算作某笔订单的支付。

**模拟新订单**为 2026 年的 900001 至 900011，标为 `COURSE_SIMULATION`。它们引用 WWI 客户和编号 1 至 11 的商品。价格、EAST 和 WEST 地区及 Asia/Shanghai 时间的事件均为教学设定。实验 7 后共 11 单，合计 1510.00，扣除取消订单为 1310.00，第二阶段以此开始。实验 9 另有 5 位客户的 8 笔订单，包含投递、支付和部分退款。

| `datasets/` 中的文件 | 内容 | 使用位置 |
| --- | --- | --- |
| `wwi/sample.json` | 十笔 WWI 订单及关联客户、商品 | 实验 1 至 4 |
| `wwi/wwi-core.tar.gz`、`wwi/manifest.json` | 十张 WWI 表的 Parquet 文件、哈希与行数 | 实验 5 至 7 |
| `orders.csv`、`orders.json` | 900001 至 900010 共十笔模拟订单，合计 1400.00 | 实验 5 至 7、模块 4 至 5 拓展 |
| `malformed_orders.csv`、`orders_reordered.csv` | 含一条坏记录的批次，两笔列顺序不同的订单 | 实验 5 |
| `raw_orders.json` | 十笔订单及三条异常输入，分别为非数字金额、空订单号和未知客户 | 实验 6 |
| `deliveries.json`、`business_events.json`、`expected_current.json` | 重复和乱序投递，独立的商品、支付、退款与发货台账，预期当前状态 | 实验 7 |
| `warehouse_case.json` | 数仓案例及预期结果 | 实验 9 至 11 |

实验 5 按清单逐个校验文件。若已解压，可在启动 Jupyter 前让 `DW_WWI_DATA_DIR` 指向该目录。实验 10 和模块 2 至 3 拓展实验按固定规则各生成 100,000 行。

<a id="clean-up"></a>

## 清理环境

临时暂停时保留数据。以下第一条命令停止沙箱，需要继续时再运行第二条。

```bash
docker compose --project-name doris-warehousing-course --file environments/single-node/compose.yml stop
docker compose --project-name doris-warehousing-course --file environments/single-node/compose.yml start --wait
```

暂停其他项目时，沿用下方相应项目和文件，将 `down --volumes` 换成 `stop`。实验 4 再次运行时会启动数据湖。

**以下操作会删除课程数据。** 彻底清理时请在本课程目录中按顺序操作。

1. 先移除接入沙箱网络的实验 5A 和 5B 流服务，作业也会结束。

   ```bash
   docker compose --project-name doris-warehousing-streaming --file environments/streaming/compose.yml --profile kafka --profile cdc down --volumes
   ```

2. 再移除沙箱及其数据库、账号、角色和资源组。

   ```bash
   docker compose --project-name doris-warehousing-course --file environments/single-node/compose.yml down --volumes
   ```

3. Doris 容器退出其他网络后，再移除数据湖、仪表板和备份存储。

   ```bash
   docker compose --project-name doris-warehousing-lake --file environments/lakehouse/compose.yml down --volumes
   docker compose --project-name doris-warehousing-bi --file environments/bi/compose.yml down --volumes
   docker compose --project-name doris-warehousing-backup --file environments/backup/compose.yml down --volumes
   ```

4. 可选用 `docker image rm` 删除课程构建的 `doris-course-superset:4.1.2-pydoris1.1.0`、`doris-course-flink:1.20.1-cdc3.4.0-doris25.0.0` 及下载的镜像，再移除本目录的 `.runtime/` 和 `.venv/`。

清理后 `docker ps -a --filter name=doris-warehousing` 和 `docker volume ls --filter name=doris-warehousing` 应不再列出资源。

<a id="troubleshooting"></a>

## 常见问题

| 现象 | 处理方法 |
| --- | --- |
| 端口被占用 | 提示会给出端口与变量，如 `52030 (DW_FE_QUERY_PORT)`。运行 `lsof -nP -iTCP:52030 -sTCP:LISTEN` 找到占用程序，确认是自己的程序再停止，或换空闲端口后重启 Jupyter。 |
| 缺少前置实验 | 按[实验依赖](#lab-dependencies)在同一数据库补做提示中的实验，再重跑当前单元格。 |
| 安装失败或无法导入 `doris_labkit`、`dw_course` | 确认 Python 为 3.10 至 3.13，已在完整仓库的中文课程目录中安装依赖并选中对应内核。 |
| 连接被拒、Doris 停止或重启 | 检查 `docker info`、`docker compose --project-name doris-warehousing-course --file environments/single-node/compose.yml ps`，再将末尾的 `ps` 换成 `logs --tail 100 doris`。确保 Docker 至少有 8 GB 内存，重新执行实验 1 的启动与连接步骤，切勿删除数据卷。 |
| 主实验提示 `MEM_ALLOC_FAILED` | 若刚做过实验 5A 或 5B，先回到实验 1 重建无限制的容器，保留原数据，然后重试。 |
| 数据湖、仪表板或备份存储未就绪 | 根据提示检查镜像下载、内存和服务健康状态。用 `docker compose --project-name <project> --file environments/<directory>/compose.yml logs --tail 80` 查日志。 |
| 扫描超过两个分区时报 `sql hits sql block rule: course_scan_guard_l3` | 实验 14 中断后可能遗留规则。从第一个单元格重新运行到第 2 步，清理规则。 |
