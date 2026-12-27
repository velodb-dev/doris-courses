<a id="module-9-sharding-replication-and-distributed-execution-in-apache-doris"></a>

# 模块 9　Apache Doris 的分片、副本与分布式执行

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 实时分析 · 第 3 阶段 |
| Doris | Apache Doris 4.1.3 |
| 实验环境 | 停止单节点沙箱，给 Docker 分配至少 4 个 CPU 和 8 GB 内存。实验中启动 3 个 FE、3 个 BE 和 HAProxy |
| 预计用时 | 约 145 分钟，阅读 65 分钟，实验 70 分钟，测验 10 分钟 |

[课程说明](../../README.md) · [实验 9](lab09_observe_sharding_and_replication.ipynb) · [测验 9](quiz09_distribution_and_availability.ipynb)

<a id="module-goal"></a>

## 模块目标

从单节点沙箱转到三个 FE 和三个 BE 的集群。观察扩容怎样改变副本位置、FE 故障怎样影响现有连接、一次写入如何在一个副本离线时成功，以及哪些 BE 实际执行了查询。

<a id="learning-objectives"></a>

## 学习目标

1. 说明分区、分桶、Tablet 和副本的关系并计算各自数量。
2. 解释新增 BE 为何只需移动现有副本就能重新均衡数据。
3. 区分 FE 元数据选举与故障后的客户端重连。
4. 从选中的 Tablet 追踪到 Profile 中 BE 实际执行的扫描任务。
5. 应用默认的多数派写入规则，区分 BE 在线和副本追平。
6. 解释 Bucket Shuffle 和 Colocate Join 如何减少分布式连接的数据传输。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 完成后你能做什么 |
| --- | ---: | --- |
| 9.1 分布式请求中的角色 | 7 分钟 | 区分客户端、代理、FE 与 BE |
| 9.2 分区、分桶、Tablet 和副本 | 10 分钟 | 计算数量并核对扩容后的放置位置 |
| 9.3 FE 选举与客户端路由 | 9 分钟 | 区分元数据恢复与重新连接 |
| 9.4 跟踪分布式查询 | 9 分钟 | 从计划范围找到实际扫描任务 |
| 9.5 多数派提交与副本追赶 | 8 分钟 | 判断心跳和数据是否恢复 |
| 9.6 比较两种分布式连接 | 12 分钟 | 识别只移动一侧或两侧都无需移动的布局 |
| 9.7 实验的验证范围 | 6 分钟 | 说明单台主机无法模拟的故障与性能条件 |
| 9.8 从副本健康到数据生命周期 | 4 分钟 | 区分在线副本、保留策略和备份 |
| 实验 9 | 70 分钟 | 观察分片、副本与分布式执行 |
| 测验 9 | 10 分钟 | 通过六道单选题检验学习成果 |

<a id="91-identify-the-roles-in-a-distributed-doris-request"></a>

## 9.1 分布式请求中的角色

客户端通过 MySQL 协议连接一个 FE，或由代理为新会话选定一个 FE。它不需要逐一连接 BE。

<a id="frontend-responsibilities"></a>

### FE 的职责

FE 接收 SQL、管理元数据、规划查询并协调执行。Follower 参与元数据复制和选举，其中一个是当前 Master。Observer 可复制元数据并分担读请求，不参与投票。三个投票 FE 中有两个正常即可形成多数派。

<a id="backend-responsibilities"></a>

### BE 的职责

在本模块的存算一体部署里，BE 保存 Tablet 的本地副本，执行分配的扫描、聚合和连接任务，参与写入、版本发布和副本修复。

<a id="proxy-and-client-responsibilities"></a>

### 代理与客户端的职责

代理检查目标端口并分配新连接。客户端负责断线重连、恢复会话环境，并根据原事务是否提交决定重试方式。Docker 显示进程运行、Doris 心跳正常、代理端口可连、SQL 执行成功和副本版本完整，需要分别验证。

<a id="92-relate-partitions-buckets-tablets-and-replicas"></a>

## 9.2 分区、分桶、Tablet 和副本

![两个分区各六个桶，对应十二个逻辑 Tablet。加入第三个 BE 后部分副本移动，配置的副本数不变。](images/01-tablets-replicas-expansion.png)

*逻辑 Tablet 数是各分区桶数之和。每个 Tablet 有两份副本时，12 个 Tablet 对应 24 份物理副本。*

**图中术语**　Logical Tablets（逻辑分片） · Physical copies（物理副本） · Rebalance（重新均衡） · Representative Tablets（示例分片）

查询每个所需 Tablet 只读一份合适的副本，结果不会因副本数而翻倍。

<a id="when-every-be-stores-every-tablet"></a>

### 每个 BE 都有全部 Tablet 的情况

只有两个可用 BE，且每个 Tablet 配两份副本时，同一 Tablet 的两个副本必须放在不同 BE 上。这两个 BE 各有 12 份，都能保存一套完整数据。

<a id="when-bes-store-different-tablet-subsets"></a>

### 每个 BE 只存部分 Tablet 的情况

增加到三个 BE 后，12 个 Tablet 仍各有两份副本。可以把不同 Tablet 的副本放在不同节点组合上。每个 BE 可能只保存一部分数据，同一查询也未必动用全部 BE 参与扫描。

<a id="expansion-does-not-reshard-the-table"></a>

### 扩容后分片数是否变化

新 BE 增加可放置副本的位置。后台均衡可把现有副本迁入新节点。已有表的分区、桶数和 `replication_num` 不会因启动新 BE 自动改变。

<a id="read-placement-metadata-with-the-correct-scope"></a>

### 按层次检查放置元数据

| 语句 | 能回答的问题 |
| --- | --- |
| `SHOW BACKENDS` | 哪些节点已注册、存活，容量和版本如何？ |
| `SHOW REPLICA DISTRIBUTION` | 表的副本分布在哪些 BE？ |
| `SHOW TABLETS` | 每个 Tablet 的副本 ID、BE、版本和健康状态如何？ |
| `SELECT COUNT(*)` | 业务上可见多少行？ |

设定等待上限并轮询元数据。若小表在观察期内未迁移，就记录这一情况。手动移动不能用来证明自动均衡。详见[弹性扩容](https://doris.apache.org/docs/4.x/admin-manual/cluster-management/elastic-expansion/)与[副本管理](https://doris.apache.org/docs/4.x/admin-manual/maint-monitor/tablet-repair-and-balance/)。

<a id="93-separate-fe-election-from-client-load-balancing"></a>

## 9.3 FE 选举与客户端路由

![原 Master 离线后，剩余投票节点选出新 Master。原客户端连接断开，客户端必须新建会话。](images/02-fe-election-client-session.png)

*元数据选举维护集群服务，另一个 FE 无法接管已断开的 TCP 连接。*

**图中术语**　Old session ends（原会话结束） · Surviving voting majority（仍在线的多数派） · Metadata election（元数据选举） · Healthy entry point（可用接入点）

<a id="choose-an-entry-mechanism"></a>

### 选择接入方式

Java 客户端可使用 JDBC 负载均衡 URL，由每个应用和连接池配置。Nginx 可用 TCP 转发，ProxySQL 可按 MySQL 协议路由。本实验用 Python 客户端，选择便于查看 TCP 健康和连接计数的 HAProxy。

<a id="understand-what-haproxy-counts"></a>

### 理解 HAProxy 的计数

![代理为新连接选出一个可用 FE，由该 FE 规划请求，多个 BE 执行。](images/03-distributed-request-roles.png)

*一个会话可提交多条 SQL。连接均衡不代表查询量均衡。*

**图中术语**　TCP leg（一段 TCP 连接） · Connected FE（当前连接的 FE） · Plan + coordinate（规划和协调） · Partial results（局部结果）

`active connections` 是当前转发的会话数，`total connections` 是本次代理进程启动后分配的会话总数。`L4OK` 只证明 TCP 端口能建立连接，不能验证身份认证、SQL 或 Master 身份。

<a id="use-distinct-evidence-for-distinct-behavior"></a>

### 分别验证选举和路由

先记录直连 FE，再停止它，复用原连接确认失败。用 `SHOW FRONTENDS` 检查剩余两个 FE 中有且只有一个 Master。检查 HAProxy 新连接计数增量，确认避开故障目标，再经代理执行实际业务查询。详见[FE 负载均衡](https://doris.apache.org/docs/4.x/admin-manual/cluster-management/load-balancing/)。

<a id="94-follow-a-query-from-sql-to-be-scan-tasks"></a>

## 9.4 跟踪分布式查询

```sql
SELECT region,
       COUNT(*) AS event_count,
       SUM(revenue) AS total_revenue
FROM event_detail
GROUP BY region
ORDER BY region;
```

FE 确定扫描的分区与 Tablet，为各 Tablet 选择可用副本，并安排执行实例。

![各 BE 的 PipelineTask 扫描本地副本，局部聚合后经 Exchange 交换结果再汇总。](images/04-sql-to-tablet-scan-tasks.png)

*存有某表的副本只能说明有机会承担工作，实际参与者要看 Profile。*

**图中术语**　Select one healthy replica（选择一份健康副本） · Fragment Instance（片段实例） · PipelineTasks（流水线任务） · OLAP_SCAN_OPERATOR（扫描算子）

<a id="distinguish-the-execution-units"></a>

### 理解执行单元

| 名称 | 含义 |
| --- | --- |
| Plan Fragment | 由数据交换边界分出的物理计划片段 |
| Fragment Instance | 在一个 BE 上调度的一次片段执行 |
| Pipeline | 实例内可流水执行的算子路径 |
| PipelineTask | 该流水线中可调度的并行任务 |
| Tablet replica | 逻辑分片被选中读取的本地副本 |

<a id="read-the-plan-from-the-scan-upward"></a>

### 从扫描向上读计划

```text
PLAN FRAGMENT: scan and partial aggregation
  TABLE: event_detail(base index)
  partitions = selected/total
  tablets = selected/total
  numNodes = planned node count

EXCHANGE

PLAN FRAGMENT: merge or final aggregation
```

底层先扫描并按地区局部聚合，再通过 Exchange 把同一地区送到一起，完成最终聚合和结果合并。`tablets=12/12` 指逻辑分片，不能据此认为扫描了 24 份副本。

<a id="read-the-detailprofile-as-runtime-evidence"></a>

### 查看 DetailProfile

```text
Fragment
  Pipeline(host=<BE address>)
    PipelineTask
      OLAP_SCAN_OPERATOR
        TabletIds: [...]
        ScanRows: ...
```

逐个检查 `host`、`TabletIds`、`ScanRows`。不同主机表示扫描分布在多个 BE，Tablet ID 指明任务负责的分片，扫描行数表示实际工作量。实例划分和副本选择都可能变化。详见[基本概念](https://doris.apache.org/docs/4.x/features-architecture/product-concepts/)和[EXPLAIN](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/data-query/EXPLAIN/)。

<a id="95-commit-through-a-majority-and-recover-the-lagging-replica"></a>

## 9.5 多数派提交与副本追赶

默认规则要求每个涉及的 Tablet 有超过一半的副本成功。

| 副本数 | 所需成功数 | 一份副本离线时 |
| ---: | ---: | --- |
| 1 | 1 | 无可写副本 |
| 2 | 2 | 无法达到多数 |
| 3 | 2 | 另外两份可以提交 |

表级或全局 `min_load_replica_num` 配置可能改变要求。降低门槛会以较少的即时副本覆盖换取导入可用性，判断前应先检查实际设置。

<a id="follow-the-commit-and-recovery-states"></a>

### 从提交跟踪到恢复

![版本 V 的三个副本中一个离线，另两个发布 V+1。离线节点重启后，落后副本追到新版本。](images/05-majority-commit-recovery.png)

*实验用独立的三副本表，避免把两副本事件表误作可容忍一份离线写入的例子。*

**图中术语**　Outage（中断） · Heartbeat returns（心跳恢复） · Catch-up（追平版本） · All replicas current（所有副本均为最新）

<a id="heartbeat-recovery-is-not-data-recovery"></a>

### 心跳恢复后还要核对版本

`SHOW BACKENDS` 报告节点存活之后，再等目标 Tablet 的所有副本恢复正常并达到最新完整版本。若第一次采样时已经追平，就说明没有捕捉到中间状态，不要推测落后持续了多久。详见[导入高可用](https://doris.apache.org/docs/4.x/data-operate/import/load-best-practices/load-high-availability/)与[副本管理](https://doris.apache.org/docs/4.x/admin-manual/maint-monitor/tablet-repair-and-balance/)。

<a id="96-compare-bucket-shuffle-and-colocate-join-data-movement"></a>

## 9.6 比较两种分布式连接

保持业务查询不变。先选事件表一个时间分区，按用户聚合，再连接用户维表，将用户划为 `new`、`returning`、`loyal`，最后按群体汇总事件数和收入。

<a id="reuse-the-event-side-layout-with-bucket-shuffle"></a>

### Bucket Shuffle 复用事件侧布局

按用户聚合后，中间结果为每个用户一行，并保留用户编号的 Hash 分布。

```text
(user_id, event_count, total_revenue)
```

<a id="route-only-the-user-side"></a>

#### 仅路由用户侧

![随机分布的用户行经 Exchange 到达对应事件桶所在的执行实例，与本地用户汇总匹配。](images/06-bucket-shuffle-user-routing.png)

*保留事件侧布局，只重分布用户表。桶号是逻辑位置，实际执行主机由本次副本选择决定。*

**图中术语**　Random user row（随机分布的用户行） · Retained event Bucket mapping（保留的事件分桶映射） · Routed user row（重新路由后的用户行）

实验仅选一个物理分区，满足直接复用该布局的要求。中间算子若能保留分布属性，其结果也可能成为被复用的一侧。

<a id="read-the-plan-evidence-locally-around-the-join"></a>

#### 检查连接附近的计划

```text
VHASH JOIN
  join op: INNER JOIN(BUCKET_SHUFFLE)
  equal join conjunct: user_id = user_id
  input VEXCHANGE for the moved side

event scan: one selected time Partition
user scan: RANDOM-distributed table
```

`[shuffle]` 用于阻止小维表走广播，是否采用 Bucket Shuffle 要以 `INNER JOIN(BUCKET_SHUFFLE)` 为准。连接上方仍可能需要交换数据，以便按用户群体聚合和排序。见[Doris 连接](https://doris.apache.org/docs/4.x/query-data/join/)与[连接优化](https://doris.apache.org/docs/4.x/query-acceleration/join-optimization-intro/)。

<a id="pre-position-both-inputs-for-colocate-join"></a>

### Colocate Join 预先安排两侧位置

![共置组内两张表相应桶的副本落在相同 BE，各实例可以直接做本地哈希连接。](images/07-colocate-event-user-layout.png)

*相同的业务查询，可通过预先放置兼容的桶省去连接输入的重新分发。*

**图中术语**　Stable Colocation Group（稳定共置组） · Event Bucket（事件表的桶） · User Bucket（用户表的桶） · Local Hash Join（本地哈希连接）

<a id="matching-ddl-is-necessary-but-insufficient"></a>

#### 建表声明相同还不够

两表都按 `user_id` 分六桶、两副本，加入同一共置组。建组可能引发迁移，要等 `IsStable=true` 并验证实际计划。

<a id="compare-the-same-business-answer"></a>

#### 先比较业务结果

```text
INNER JOIN(COLOCATE)
```

确认三组事件数和收入完全一致，再看哈希连接到两个输入之间是否还需要 Exchange。桶数会限制并行度，共置组也限制副本放置与均衡。应先证实频繁连接的数据移动是瓶颈，再考虑这项长期约束。详见[Colocate Join](https://doris.apache.org/docs/4.x/query-acceleration/colocation-join/)。

<a id="97-state-the-availability-and-performance-boundary"></a>

## 9.7 实验的验证范围

成功选举不保证所有请求无中断。代理能绕过故障 FE，并不能证明代理自身有冗余。副本迁入第三个 BE，不代表表自动增加分片。多个 BE 参与扫描也不意味着性能线性增长。

<a id="shared-host-limitations"></a>

### 共用主机的限制

容器共用 CPU、内存、文件系统和主机网络。实验能验证路径、位置和状态变化。要判断生产吞吐与容灾效果，还需有代表性的数据量、并发、独立主机和故障域。

<a id="preserve-the-intended-failure-experiment"></a>

### 保持故障实验的前提

`stop/start` 保留容器可写层，可观察原副本回归和追赶。删除容器或存储则变成副本重建。实验期间不要用 `docker compose down` 模拟短暂故障。

<a id="98-move-from-replica-health-to-data-lifecycle"></a>

## 9.8 从副本健康到数据生命周期

多副本保护在线可用性，均衡与修复让当前状态收敛。一次合规但错误的写入也可能同步到所有副本。模块 10 将讨论如何控制存储成本、清理历史范围、接纳迟到数据以及恢复误删对象。

<a id="lab-9-observe-sharding-replication-and-distributed-execution"></a>

## 实验 9　观察分片、副本与分布式执行

打开[实验 9　观察分片、副本与分布式执行](lab09_observe_sharding_and_replication.ipynb)，预计用时 70 分钟。

先执行 `docker stop doris-rta` 停止单节点沙箱。实验检测到它仍运行时会停止并提示。独立项目包含 3 个 FE、3 个 BE 和 HAProxy，Docker 至少需要 4 个 CPU、8 GB 内存和 20 GiB 空闲空间。实测七个容器峰值约 6.4 GiB。已有 Doris 镜像时含 HAProxy 下载初次启动约一分钟。

首次读取七小时样本，12,062 行分散在全部 40 个文件中，约需读取 59 MB。网络慢时可能超过实验 1 完整导入耗时的一半。以后可从已提交样本重建本地布局。

按顺序观察BE 从两个扩到三个、直连失败和代理重连、分布式扫描、三副本写入与修复，再比较 Bucket Shuffle 和 Colocate。最后先计算另外两张表的分片与副本数，再用元数据核对。

若容器已删除或 FE 丧失多数，实验无法自行恢复，可从课程目录执行以下命令重置。**这会删除模块 9 的容器、其中的数据和网络。** 单节点沙箱不受影响。

```bash
docker compose --file level3/module09-sharding-replication/compose.multinode.yml down
```

重置后从 1.1 节重新开始并再次导入样本。课程结束后也可以用同一命令清理。

<a id="summary"></a>

## 小结

- 各分区的桶数相加得到逻辑 Tablet 数，乘副本数得到物理副本总数。一次扫描只选每个所需 Tablet 的一份副本。
- 扩容后可迁移现有副本，原表的分区数、桶数和副本配置不随之改变。
- FE 多数派可选出新 Master。断开的 TCP 会话需要客户端重建，代理为新连接选择健康目标。
- 计划给出分片范围。DetailProfile 的主机、Tablet ID 和扫描行数说明本次任务实际在哪里执行。
- 默认三副本有两份成功即可形成多数派。离线节点回归后，要继续检查副本版本是否追平。
- Bucket Shuffle 重用现有分桶，只移动一侧。稳定共置让连接两侧在本地匹配，仍可能为上层汇总交换数据。

<a id="quiz-9-sharding-replication-and-distributed-execution-in-apache-doris"></a>

## 测验 9　Apache Doris 的分片、副本与分布式执行

打开[测验 9　Apache Doris 的分片、副本与分布式执行](quiz09_distribution_and_availability.ipynb)。接下来学习[模块 10　管理 Apache Doris 存储成本与数据生命周期](../module10-managing-data/course.md)。

测验有六道单选题，无需启动 Doris。

<a id="references"></a>

## 参考资料

- [弹性扩容](https://doris.apache.org/docs/4.x/admin-manual/cluster-management/elastic-expansion/)
- [副本管理](https://doris.apache.org/docs/4.x/admin-manual/maint-monitor/tablet-repair-and-balance/)
- [FE 负载均衡](https://doris.apache.org/docs/4.x/admin-manual/cluster-management/load-balancing/)
- [基本概念](https://doris.apache.org/docs/4.x/features-architecture/product-concepts/)
- [EXPLAIN](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/data-query/EXPLAIN/)
- [导入高可用](https://doris.apache.org/docs/4.x/data-operate/import/load-best-practices/load-high-availability/)
- [Doris 连接](https://doris.apache.org/docs/4.x/query-data/join/)
- [连接优化](https://doris.apache.org/docs/4.x/query-acceleration/join-optimization-intro/)
- [Colocate Join](https://doris.apache.org/docs/4.x/query-acceleration/colocation-join/)
- [All-in-One 镜像](https://doris.apache.org/community/developer-guide/all-in-one-image)
