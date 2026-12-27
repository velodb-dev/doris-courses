<a id="module-12-publishing-permissions-and-audit"></a>

# 模块 12　数据发布、权限与审计

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 数据仓库 · 第 3 阶段 |
| Doris | Apache Doris 4.1.3 |
| 实验环境 | 模块 1 的课程沙箱。需要实验 9 的 `orders_fact_l2` 和实验 11 的 `bi_order_metrics_l2` |
| 预计用时 | 约 123 分钟，阅读 38 分钟，实验 75 分钟，测验 10 分钟 |

[课程说明](../../README.md) · [实验 12](lab12_publishing_permissions_audit.ipynb) · [测验 12](quiz12_publishing_permissions_audit.ipynb)

<a id="module-goal"></a>

## 模块目标

按使用方需求发布视图，为角色授予最小权限，核实访问效果并保留审计证据。

<a id="learning-objectives"></a>

## 学习目标

1. 授权前写明使用约定并选择发布对象。
2. 通过角色授予必要的对象权限，区分读取权限和管理权限。
3. 说明 SHOW GRANTS、SHOW ROLES、使用方查询、变更记录与审计表各能证明什么。
4. 通过移除角色成员或撤销角色权限终止访问，以使用方身份复核。
5. 验证并切换发布表，判断何时不再适合直接回滚。
6. 按限制要求选择表权限、列权限、行策略或数据脱敏。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 完成后你能做什么 |
| --- | ---: | --- |
| 12.1 授权前先约定交付内容 | 6 分钟 | 选择 BI 团队真正需要的对象 |
| 12.2 权限、角色与范围 | 8 分钟 | 将读取权限限制在单个视图 |
| 12.3 哪些证据能说明授权生效？ | 7 分钟 | 区分配置、实测、变更记录和审计日志 |
| 12.4 如何停用访问？ | 5 分钟 | 判断应移除成员还是撤销角色权限 |
| 12.5 表发布与回滚 | 5 分钟 | 演练原子交换并确定回滚边界 |
| 12.6 按行与按列限制访问 | 7 分钟 | 选择行策略、列权限或脱敏 |
| 实验 12 | 75 分钟 | 向角色发布视图并审计访问记录 |
| 测验 12 | 10 分钟 | 通过六道单选题检验学习成果 |

<a id="121-a-contract-before-a-grant"></a>

## 12.1 授权前先约定交付内容

仪表板上线前，BI 团队要一个读取账户。共享 root 意味着仪表板也能删表、授权，审计还无法区分使用者。全局 `SELECT_PRIV ON *.*.*` 会开放所有明细和未来建的表，范围也过大。

| 候选对象 | 一行的含义 | 仪表板需要做的事 |
| --- | --- | --- |
| orders_fact_l2 | 一笔订单，含客户、状态、支付和区域 | 每张图重复过滤和汇总 |
| bi_order_metrics_l2 | 一天的订单数、金额和均值 | 读取已发布度量 |

选择语义视图。授权前记录对象、粒度、字段口径（`gross_amount` 为订单金额，收款另计）、时效、使用者、仅可读该视图的范围、数据和仪表板负责人、审批人及验收方式。

<a id="122-privileges-roles-and-scope"></a>

## 12.2 权限、角色与范围

将对象权限授予角色，再把角色授给用户。同组五人共用一个角色，离职时只需调整成员，审计时集中检查角色。

| 权限 | 能做什么 |
| --- | --- |
| SELECT_PRIV | 读取指定对象，仪表板只需这一项 |
| LOAD_PRIV、ALTER_PRIV、DROP_PRIV | 导入、变更、删除 |
| GRANT_PRIV | 授权，管理用户和角色，本身不授予读取能力 |
| ADMIN_PRIV | 管理、读取和授权，不含节点管理 |
| NODE_PRIV | 增删 FE 和 BE 节点 |

`*.*.*` 覆盖全部 Catalog，`internal.<db>.*` 覆盖一个库，二者都包含之后新建的对象。`internal.<db>.<table>` 只限一张表或视图。`SELECT_PRIV(col1, col2)` 仅覆盖指定列，新列不自动加入。

实验 12 自动替换实验库名。

**SQL 示例，仅供阅读。** 实验 12 已包含此操作，请勿重复执行。

<!-- reading-only-example -->
```sql
CREATE ROLE course_bi_reader_l3;
GRANT SELECT_PRIV ON internal.dw_course_l1_demo.bi_order_metrics_l2 TO ROLE 'course_bi_reader_l3';
```

![通过共享角色发布单个视图](images/01-role-scoped-publication.png)

*图 1　使用方从角色继承已发布视图的 SELECT 权限，不能直接读取 daily_order_metrics_l2 和 orders_fact_l2。*

**图中术语**　Consumer A/B（使用方 A 与 B） · Role membership（角色成员资格） · Published view（已发布的视图） · View implementation（视图实现） · Source tables（源表） · Direct source read denied（禁止直接读取源表）

Doris 检查查询点名的对象。沙箱用 root 执行变更，生产应由获批管理员操作，使用方有独立账户、主机范围和受管凭据。

直接授权也能生效，但查看共享角色时看不到。用户自己的权限保存在隐藏角色 `default_role_rbac_<user>@<host>`。迁移时先给角色授权，再把角色给用户，最后撤销直接权限，避免仪表板中断。

<a id="123-evidence"></a>

## 12.3 哪些证据能说明授权生效？

| 证据 | 能回答什么 | 局限 |
| --- | --- | --- |
| SHOW ROLES | 各范围的角色权限和成员 | 未验证实际访问 |
| SHOW GRANTS、SHOW ALL GRANTS | 账户的合并权限 | 不能直接区分个人与角色来源 |
| 使用方实际查询 | 该身份能读和不能读什么 | 仅限此身份和主机 |
| 变更记录 | 编号、角色、对象、权限、原因和审批 | 不能证明已执行 |
| `__internal_schema.audit_log` | 账户、数据库、语句及结果 | 不能证明权限合理或确认账户背后的个人 |

实验先看角色 `course_bi_reader_l3` 的 `TablePrivs`，应只有语义视图的 Select_priv，全局和库级权限为空。再用临时普通用户查到两天数据，验证两张源表都返回 `Access denied`。用 root 查询无法验证使用方权限。

审计插件记录用户、库、状态和错误码，FE 也写入 `fe.audit.log`。审计表按批写入，可能要等约一分钟。

```sql
SELECT `user`, db, state, error_code, return_rows, stmt
FROM __internal_schema.audit_log
WHERE `user` = 'course_orders_l3_<random>'
ORDER BY `time`;
```

返回数据时为 EOF、错误码 0。实验中拒绝访问为 ERR、1105。集群的每台 FE 各写自己的记录，收集、留存、保护与告警需由审计系统负责。

<a id="124-retire-access"></a>

## 12.4 如何停用访问？

先查 `SHOW ROLES` 的 Users。若仪表板 A 停用，B 仍使用同一角色，只执行 `REVOKE 'course_bi_reader_l3' FROM 'dashboard_a'@'%'`。若整个角色停用，先 `REVOKE SELECT_PRIV ON ... FROM ROLE ...`，再 `DROP ROLE ...`。同时检查直接授权和其他角色是否仍能提供访问，并以使用方身份复测。实验撤销后，临时用户连实验库都无法再连接。

删角色不会自动清除行策略，删 Workload Group 也可能留下使用权限，同名重建会重新生效。先清策略和权限，最后删角色或组，再查 `SHOW ROW POLICY` 和 `SHOW ROLES`，保存审批与变更记录。

<a id="125-release-a-table-and-roll-it-back"></a>

## 12.5 表发布与回滚

在发布表旁构建候选表，回填后再切换名称。

**SQL 示例，仅供阅读。** 实验 12 已包含此操作，请勿重复执行。

<!-- reading-only-example -->
```sql
ALTER TABLE published_orders_l3 REPLACE WITH TABLE candidate_orders_l3 PROPERTIES ("swap" = "true");
```

`swap=true` 让旧版保留在候选表名下。切换是原子的，读者只会看到完整旧表或新表，但 Doris 不会代为回填、对账或追平后续写入。

![核实数据后原子交换表名](images/02-validated-table-cutover.png)

*图 2　暂停写入，给两表补齐最终增量并逐行核实，切换后趁停写演练回滚，再次发布。恢复写入后的第一笔新增会使旧表落后。*

**图中术语**　Published（已发布的表） · Retained old（保留的旧表）

此时发布表四笔、230.00，旧表三笔、205.00。若想回切，必须先让旧版追平。

<a id="126-rows-and-columns"></a>

## 12.6 按行与按列限制访问

![按行过滤，按列授权](images/03-row-column-access.png)

*图 3　行策略限定 EAST 记录，列权限决定可读取哪些字段。两种约束解决不同问题。*

**图中术语**　Row policy（行策略） · Rows after filter（过滤后的行） · Column privileges（列权限） · Denied / Allowed（拒绝与允许） · Whole-table privilege needed（需要整表权限） · Test as the consumer identity（以使用方身份测试）

若要隐藏某个值的一部分，例如卡号，可通过 Apache Ranger 脱敏。本课程不安装 Ranger。若只允许 EAST 团队看本区域，可对角色添加 RESTRICTIVE 行策略，使每次查询都受条件约束。

**SQL 示例，仅供阅读。** 实验 12 已包含此操作，请勿重复执行。

<!-- reading-only-example -->
```sql
CREATE ROW POLICY region_east_l3 ON dw_course_l1_demo.orders_fact_l2
AS RESTRICTIVE TO ROLE course_region_east_l3 USING (region = 'EAST');
```

EAST 用户能查六单、830.00，即使显式查询 WEST 也只能得到零行。仪表板过滤器不能替代这种限制。策略不适用于 root，应使用普通账户测试。

若只授予 `SELECT_PRIV(order_id, order_date, status, order_amount, region)`，则 `SUM(paid_amount)`、`SELECT *` 和 `COUNT(*)` 都会被拒。星号投影涉及未授权列，整表计数需要表级权限。可改用已授权非空列 `COUNT(order_id)`。

<a id="lab-12-publish-a-view-to-a-role-and-audit-who-read-what"></a>

## 实验 12　向角色发布视图并审计访问记录

打开[实验 12　向角色发布视图并审计访问记录](lab12_publishing_permissions_audit.ipynb)。记录基线，授权并验证普通账户的允许与拒绝路径，再停用角色、迁移仪表板授权、演练表切换、测试行列权限并查看审计。角色、用户和行策略影响整个集群，仅在课程沙箱操作。

<a id="summary"></a>

## 小结

- 授权前先约定使用方、粒度、指标含义、时效、责任人和验收方法，据此选择发布视图。
- 将视图的 SELECT_PRIV 授予共享角色，无需开放整个数据库、明细表或管理能力。
- 角色配置、用户实测、变更记录和审计日志分别回答配置、效果、原因与实际执行情况。
- 停用单个使用方时只移除其成员资格，确认没有其他权限路径。角色停用前先撤权限。
- 发布切换前暂停写入并核对最终增量，恢复写入后旧版必须先追平才能安全回滚。
- 限制记录用行策略，限制字段用列权限，隐藏部分值需脱敏。以普通用户验证允许与拒绝路径。

<a id="quiz-12"></a>

## 测验 12

[测验 12　数据发布、权限与审计](quiz12_publishing_permissions_audit.ipynb) 含 6 道单选题，无需启动实验环境。

接下来学习[模块 13　存储与生命周期管理](../module13-storage-lifecycle/course.md)。

<a id="references"></a>

## 参考资料

- [内置鉴权](https://doris.apache.org/docs/4.x/admin-manual/auth/authorization/internal/)
- [数据访问控制](https://doris.apache.org/docs/4.x/admin-manual/auth/authorization/data/)
- [GRANT TO](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/account-management/GRANT-TO)
- [REVOKE FROM](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/account-management/REVOKE-FROM)
- [SHOW GRANTS](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/account-management/SHOW-GRANTS/)
- [CREATE ROW POLICY](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/data-governance/CREATE-ROW-POLICY/)
- [ALTER TABLE REPLACE](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/table-and-view/table/ALTER-TABLE-REPLACE/)
- [审计日志](https://doris.apache.org/docs/4.x/admin-manual/audit-plugin/)
