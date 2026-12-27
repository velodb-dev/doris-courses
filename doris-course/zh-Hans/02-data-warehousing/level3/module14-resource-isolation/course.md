<a id="module-14-resource-isolation-and-query-protection"></a>

# 模块 14　资源隔离与查询保护

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 数据仓库 · 第 3 阶段 |
| Doris | Apache Doris 4.1.3 |
| 实验环境 | 模块 1 的课程沙箱 |
| 预计用时 | 约 100 分钟，阅读 45 分钟，实验 45 分钟，测验 10 分钟 |

[课程说明](../../README.md) · [实验 14](lab14_resource_isolation.ipynb) · [测验 14](quiz14_resource_isolation.ipynb)

<a id="module-goal"></a>

## 模块目标

为仪表板和即席分析分配不同的 Workload Group，限制排队和高开销查询，并验证路由。

<a id="learning-objectives"></a>

## 学习目标

1. 说明 Doris 为查询选择 Workload Group 的优先顺序。
2. 根据 max_concurrency、max_queue_size 和 queue_timeout 判断查询会运行、等待还是被拒绝。
3. 说明内存和 CPU 限制的生效范围及 CPU 限制的前提。
4. 用 USAGE_PRIV 和 default_workload_group 路由账户，说明为何不能依赖 bypass_workload_group 实现隔离。
5. 按生效阶段和范围区分 query_timeout、Workload Policy 与 SQL Block Rule。
6. 编写涵盖分组、路由、防护、观测与依赖顺序回滚的资源操作手册。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 完成后你能做什么 |
| --- | ---: | --- |
| 14.1 谁在和仪表板争资源？ | 6 分钟 | 识别两类负载并判断路由优先级 |
| 14.2 运行、等待还是拒绝？ | 9 分钟 | 根据并发、队列和时间预测准入结果 |
| 14.3 每台 BE 的内存与 CPU | 6 分钟 | 确认资源限制范围和 CPU 生效前提 |
| 14.4 把账户路由到指定组 | 8 分钟 | 验证使用权限、默认组与绕过排队的边界 |
| 14.5 如何限制单条高开销查询？ | 10 分钟 | 区分超时、运行中取消与执行前拦截 |
| 14.6 资源操作手册与回滚 | 6 分钟 | 按依赖顺序实施和撤销配置 |
| 实验 14 | 45 分钟 | 隔离仪表板与即席查询的资源 |
| 测验 14 | 10 分钟 | 通过六道单选题检验学习成果 |

<a id="141-who-competes-with-the-dashboard"></a>

## 14.1 谁在和仪表板争资源？

平时不到一秒刷新的仪表板，月度复盘时要等 20 秒甚至超时。分析人员临时发起大聚合或忘加日期条件，与每次刷新都发出多条小查询的仪表板共用默认组 `normal`。该组默认并发几乎不受限，也没有等待队列。即席查询可以等几十秒，仪表板却要求约一秒响应。

![FE 管理准入，BE 分配执行资源](images/01-fe-be-control-boundaries.png)

*图 1　各 FE 分别控制仪表板和即席查询的执行名额与队列。每台 BE 在共享进程内限制各组的执行资源。*

**图中术语**　Dashboard group（仪表板组） · Ad hoc group（即席分析组） · Slots（执行名额） · Queue（等待队列） · Wait timeout（等待超时） · Shared BE process（共享的 BE 进程） · Memory（内存） · Scans（扫描）

FE 使用 `max_concurrency`、`max_queue_size` 和 `queue_timeout` 决定准入。BE 用 `max_memory_percent`、`max_cpu_percent`、`scan_thread_num`、`read_bytes_per_second` 控制资源。分组能减少干扰，但仍共享缓存和线程，必须完全分开的负载应使用独立节点。

查询选择 Workload Group 的优先顺序如下。

1. 查询提示 `SET_VAR(workload_group = ...)`。
2. 非空会话变量 `workload_group`。
3. 账户属性 `default_workload_group`。
4. 所有账户都可用、无法删除的 `normal`。

<a id="142-run-wait-or-be-rejected"></a>

## 14.2 运行、等待还是拒绝？

有空位时立即执行，满员后有队列位置则等待。队列也满时返回 `query waiting queue is full`。等待超时则报 `query queue timeout`。

![默认准入流程](images/02-fe-admission-control.png)

*图 2　一组只有一个执行名额和一个排队位置时，第一条运行，第二条等待，第三条立即被拒绝。*

**图中术语**　Workload group（工作负载组） · One execution slot（一个执行名额） · One queue place（一个排队位置） · Running（运行中） · WAIT_IN_QUEUE（排队中） · Queue / Query timeout（队列超时或查询超时） · Rejected / Queue full（队列已满而拒绝） · Slot becomes free（名额释放） · Skips FE admission（跳过 FE 准入队列）

| 参数 | 默认值 | 含义 |
| --- | ---: | --- |
| max_concurrency | 2147483647 | 并发几乎不受限 |
| max_queue_size | 0 | 不排队，超出名额即拒绝 |
| queue_timeout | 0 | 未单独设等待上限，受查询自身超时约束 |

只设并发数不会创建队列。正的 `queue_timeout` 以毫秒计，`query_timeout` 以秒计，等待时取先到者。

FE 针对扫描数据的查询排队。`SELECT 1`、只查 `information_schema` 以及命中 SQL 缓存的查询无需排队。沙箱中表约 30 秒不变后重复查询可能命中缓存，因此实验关闭 SQL 缓存。每台 FE 独立计数，三台各八个名额需要连接分散才能用满 24 个。`SHOW WORKLOAD GROUPS` 看 `running_query_num` 和 `waiting_query_num`，`information_schema.active_queries` 可区分 RUNNING 与 WAIT_IN_QUEUE。

<a id="143-memory-and-cpu-on-each-be"></a>

## 14.3 每台 BE 的内存与 CPU

| 参数 | 默认值 | 作用 |
| --- | ---: | --- |
| max_memory_percent | 100% | 本组占 BE 进程 mem_limit 的最大比例 |
| min_memory_percent | 0% | 内存紧张时为组保留的份额 |
| memory_high_watermark | 85% | 达到组上限的这一比例后，新内存请求可能失败 |
| memory_low_watermark | 75% | 低于这一比例后通常恢复暂停的查询 |
| max_cpu_percent | 100% | CPU 硬上限，空闲时也生效，需配置 cgroup |
| min_cpu_percent | 0% | CPU 忙时为本组保留的份额 |

各组最小份额之和不能超过 100%，最大份额之和可以超过。内存压力下，查询可能暂停、中间数据落盘、资源释放后恢复，或被取消并提示 `memory limit is exceeded while handling workload group memory pressure`。结果取决于当时负载，实验只设置限制，不刻意过载。

内存由 Doris 自身计量。CPU 依赖 Linux CPU cgroup。沙箱 BE 的 `doris_cgroup_cpu_path` 为空，不创建对应 cgroup，设置的 CPU 百分比不会强制执行。

<a id="144-route-an-account-to-its-group"></a>

## 14.4 把账户路由到指定组

以下语句针对实验 14 的临时用户。

**SQL 示例，仅供阅读。** 不要在实验外运行。

<!-- reading-only-example -->
```sql
GRANT USAGE_PRIV ON WORKLOAD GROUP 'course_dashboard_l3' TO ROLE 'course_dashboard_reader_l3';
SET PROPERTY FOR 'bi_dashboard_user' 'default_workload_group' = 'course_dashboard_l3';
```

只给 USAGE_PRIV 不会自动路由，未另设组时仍进 normal。只设默认组却未授权，查询会报缺少 USAGE/ADMIN 权限。两者配合才能顺利运行。

临时用户的慢查询默认进入 `course_dashboard_l3`。将会话组设为无权使用的 `course_adhoc_l3` 时，SET 成功，下一条查询才因权限不足被拒。用户可以改自己的默认组，但仍需使用权限。`query_timeout` 和 `sql_block_rules` 等账户属性由管理员通过 `SET PROPERTY FOR` 设置。只要某账户还以该组为默认值，就不能删组。

普通用户也能设 `bypass_workload_group = true` 跳过 FE 并发与队列限制，组本身、使用权限检查与 BE 内存限制仍在。不能仅依靠队列强制隔离，还应结合 BE 限制、管理员设置的超时与 SQL 拦截规则。

<a id="145-stop-an-excessive-query"></a>

## 14.5 如何限制单条高开销查询？

![不同阶段的查询保护措施](images/03-query-protection-stages.png)

*图 3　SQL Block Rule 在执行前拒绝不合规扫描。查询开始后，超时或 Workload Policy 可取消执行。*

**图中术语**　SQL Block Rule（SQL 拦截规则） · Before execution（执行前） · Match（命中条件） · Reject before scan（扫描前拒绝） · Allowed（放行） · Execution（执行） · Ends a wait（结束等待） · Cancel when time is up（到时取消） · Workload Policy（工作负载策略） · Cancel on condition（命中条件时取消）

**执行超时。** `query_timeout` 默认 900 秒。用户可上调会话值，管理员指定的同名账户属性优先且普通用户无法修改。

**SQL 示例，仅供阅读。** 实验不执行。

<!-- reading-only-example -->
```sql
SET PROPERTY FOR 'adhoc_analyst' 'query_timeout' = '600';
```

实验把会话超时改成两秒。执行超时前查询已消耗资源，排队超时则尚未在 BE 运行。

**Workload Policy。** 下例取消执行超过一分钟的即席查询。

**SQL 示例，仅供阅读。** 实验不执行。

<!-- reading-only-example -->
```sql
CREATE WORKLOAD POLICY course_adhoc_guard_l3
CONDITIONS (query_time > 60000)
ACTIONS (cancel_query)
PROPERTIES ("workload_group" = "course_adhoc_l3");
```

`query_time` 以毫秒计，还可使用 `be_scan_rows`、`be_scan_bytes`、`query_be_memory_bytes`。FE 周期下发，BE 约每半秒检查一次，取消有延迟，提示包含 `cancelled by workload policy` 和策略名。未指定组会影响全部查询。通过 `information_schema.workload_policy` 查看引用，先移除策略才能删组。

**SQL Block Rule。** 可按原文正则 `sql` 或 `sqlHash` 匹配，也可按计划中的 `partition_num`、`tablet_num` 和估算行数 `cardinality` 限制扫描。以下全局规则仅限实验内创建，结束时立即清除。

**SQL 示例，仅供阅读。** 不要在实验外运行。

<!-- reading-only-example -->
```sql
CREATE SQL_BLOCK_RULE course_scan_guard_l3
PROPERTIES ("partition_num" = "2", "global" = "true", "enable" = "true");
```

`orders_monthly_l3` 有三个月分区。全表 `SUM(amount)` 超过两区的限制，被拒并提示 `reach partition_num : 2`。只查三月则裁剪至一区，可以执行。

- `global` 默认 false，管理员用账户属性 `sql_block_rules` 绑定目标账户。全局规则连 root 和仪表板都会限制。
- 文本匹配默认区分大小写，改写大小写或加库名前缀可能避开匹配。限制扫描范围时用扫描规则。
- 明细表无条件 `COUNT(*)` 可能直接读 FE 统计信息。用 SUM 确保生成扫描计划。
- 已缓存的查询可能仍返回旧结果，验证新规则时先关闭 SQL 缓存。

<a id="146-a-resource-runbook-and-its-rollback"></a>

## 14.6 资源操作手册与回滚

| 项目 | 实验方案 |
| --- | --- |
| 仪表板组 | 并发 8、队列 20、等 10 秒、内存 50% |
| 即席组 | 并发 1、队列 1、等 30 秒、内存 30%、CPU 30%（本沙箱不强制） |
| 路由 | 给 course_dashboard_reader_l3 仪表板组使用权，设置账户默认组 |
| 防护 | course_scan_guard_l3 限制最多两区，管理员设置账户超时 |
| 观测 | 运行数、等待数、WAIT_IN_QUEUE、完整错误信息 |

指定变更负责人。回滚时先清除引用组的策略，转移账户默认组，撤销使用权限，再删不用的角色、组和规则，逐项用 SHOW 验证。删组不会自动清除使用授权，若遗留，同名重建时 SHOW ROLES 会再次显示旧权限。练习中验证三台 FE 能否承接仪表板 20 条并发，先检查连接分布。

<a id="lab-14-separate-dashboard-and-ad-hoc-resources"></a>

## 实验 14　隔离仪表板与即席查询的资源

打开[实验 14　隔离仪表板与即席查询的资源](lab14_resource_isolation.ipynb)。观察默认组，清理上次残留，创建两组并授权。提交五条查询，区分排队和执行超时，测试普通账户路由和扫描拦截。最后按依赖清理并在临时组上验证方案。所有集群级操作仅限课程沙箱，不改 normal 和 root。

<a id="summary"></a>

## 小结

- 查询提示、会话组、账户默认组和 normal 按顺序决定查询归属。
- 每台 FE 独立管理并发与队列，超出容量会被拒，等待还受超时限制。
- 内存和 CPU 按每台 BE 生效。沙箱没有 CPU cgroup，CPU 百分比不会被强制执行。
- USAGE_PRIV 控制可用范围，默认组负责路由。跳过排队仍受权限检查和 BE 内存限制。
- SQL Block Rule 能在执行前拒绝扫描，执行超时或 Workload Policy 则取消已运行的查询。
- 回滚前先解除策略和账户默认值对组的引用，撤销使用权后再删除对象，最后核对状态。

<a id="quiz-14"></a>

## 测验 14

[测验 14　资源隔离与查询保护](quiz14_resource_isolation.ipynb) 含 6 道单选题，无需启动实验环境。

本模块是本课程的最后一个模块。回到[课程说明](../../README.md)查看清理步骤，或继续学习[Apache Doris 实时分析](../../../01-real-time-analytics/README.md)。

<a id="references"></a>

## 参考资料

- [Workload Group](https://doris.apache.org/docs/4.x/admin-manual/workload-management/workload-group/)
- [并发控制与排队](https://doris.apache.org/docs/4.x/admin-manual/workload-management/concurrency-control-and-queuing/)
- [SQL 拦截与 Workload Policy](https://doris.apache.org/docs/4.x/admin-manual/workload-management/sql-blocking/)
- [CREATE SQL_BLOCK_RULE](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/data-governance/CREATE-SQL_BLOCK_RULE/)
- [CREATE WORKLOAD POLICY](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/cluster-management/compute-management/CREATE-WORKLOAD-POLICY/)
- [SET PROPERTY](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/account-management/SET-PROPERTY/)
- [active_queries](https://doris.apache.org/docs/4.x/admin-manual/system-tables/information_schema/active_queries/)
- [SQL 缓存](https://doris.apache.org/docs/4.x/query-acceleration/sql-cache-manual/)
