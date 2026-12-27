<a id="module-11-interfaces-and-boundaries-for-bi-and-ai-consumers"></a>

# 模块 11　面向 BI 和 AI 的数据接口与使用边界

| 课程信息 | 内容 |
| --- | --- |
| 课程 | Apache Doris 数据仓库 · 第 2 阶段 |
| Doris | Apache Doris 4.1.3 |
| 实验环境 | 模块 1 的课程沙箱。需要实验 10 的 `daily_order_metrics_l2`。选修仪表板另需约 2 GiB Docker 内存，首次安装需联网 |
| 预计用时 | 约 120 分钟，阅读 40 分钟，实验 70 分钟，测验 10 分钟 |

[课程说明](../../README.md) · [实验 11](lab11_bi_and_ai_delivery.ipynb) · [测验 11](quiz11_bi_and_ai.ipynb)

<a id="module-goal"></a>

## 模块目标

为仪表板和 AI 提供口径稳定、可验证且访问范围明确的数据接口。

<a id="learning-objectives"></a>

## 学习目标

1. 设计列名稳定、粒度单一且度量含义明确的语义视图。
2. 区分仪表板的维度、可加度量和比率。
3. 检查行数、空值、日期和总额，并验证接口与时效检查能发现故障。
4. 按日历准备特征输入，说明为何还不能据此评价模型准确率。
5. 明确 Doris、BI 工具和 AI 应用各自须验证的内容。
6. 通过独立 MCP 服务器和只能读取已发布视图的账户约束 AI 工具。

<a id="module-structure"></a>

## 模块安排

| 内容 | 用时 | 完成后你能做什么 |
| --- | ---: | --- |
| 11.1 与使用方约定数据接口 | 8 分钟 | 固定语义视图的粒度、列名和含义 |
| 11.2 发布前如何验收？ | 7 分钟 | 用缺列和过期样本验证检查 |
| 11.3 Doris 与 BI 工具各自负责什么？ | 7 分钟 | 确定性能、时效和准确性的验证责任 |
| 11.4 为 AI 准备每日特征 | 7 分钟 | 建立日历并区分无订单与无数据 |
| 11.5 限制 AI 工具的读取范围 | 7 分钟 | 限定 MCP 工具和数据库账户的访问范围 |
| 11.6 选修：搭建 Superset 仪表板 | 4 分钟 | 通过本地 Superset 验证支付指标 |
| 实验 11 | 70 分钟 | 发布语义视图并提取特征 |
| 测验 11 | 10 分钟 | 通过六道单选题检验学习成果 |

<a id="111-a-consumer-contract"></a>

## 11.1 与使用方约定数据接口

BI 团队即使能直接查表，也可能把税前订单金额误标成收款。语义视图用稳定的名称、明确的粒度和书面口径提供接口。

实验 11 基于服务表发布此视图。

**SQL 示例，仅供阅读。** 实验 11 已包含此操作，请勿重复执行。

<!-- reading-only-example -->
```sql
CREATE VIEW bi_order_metrics_l2 AS
SELECT order_date,
       SUM(order_count) AS order_count,
       SUM(gross_amount) AS gross_amount,
       CASE WHEN SUM(order_count) = 0 THEN NULL
            ELSE SUM(gross_amount) / SUM(order_count) END AS average_order_amount
FROM daily_order_metrics_l2
GROUP BY order_date;
```

| order_date | order_count | gross_amount | average_order_amount |
| --- | ---: | ---: | ---: |
| 2026-01-01 | 9 | 1200.00 | 133.333333 |
| 2026-01-02 | 1 | 110.00 | 110.000000 |

日期是维度，可分组、过滤和排序。未取消订单数和税前金额可按日相加。日均订单金额是比率，跨日要汇总分子、分母再计算。

接口还应说明以下事项。

1. 列名、类型、业务含义。下单日取版本 1 事件日期，订单金额与实收分开。
2. 有订单的日期每天一行，缺行不能直接当作零。
3. 时区为 +08:00，写明起始日期和迟到事件处理方法。
4. 约定更新触发条件、允许延迟和补数时要重建哪些日期。
5. 无订单时均值为空，不能伪造为 0。
6. 列出可读账户和批准口径变更的负责人。

![一个视图对应一份接口约定](images/01-consumer-semantic-interface.png)

*图 1　服务表支撑稳定的每日语义视图，供仪表板和特征共用。需要区域维度时另发视图，保留原接口。*

**图中术语**　Service table（服务表） · Daily semantic view（每日语义视图） · Dashboards（仪表板） · Feature projection（特征投影） · Contract（接口约定）

<a id="112-check-the-interface-before-publication"></a>

## 11.2 发布前如何验收？

```sql
SELECT COUNT(*) AS serving_days,
       SUM(CASE WHEN order_count IS NULL OR gross_amount IS NULL THEN 1 ELSE 0 END) AS days_with_nulls,
       MIN(order_date) AS first_date,
       MAX(order_date) AS last_date,
       SUM(order_count) AS served_orders,
       SUM(gross_amount) AS served_amount
FROM bi_order_metrics_l2;
```

预期两天，空度量天数为 0，首尾为 2026-01-01 和 2026-01-02，合计十单、1310.00，与服务表一致。

通过游标核对四个列名，再让同一检查识别缺少 `average_order_amount` 的错误副本。时效检查以样本日期为基准。最新日期为 1 月 2 日，1 月 3 日检查只差一天，符合一天规则。1 月 9 日差七天，必须失败。线上应按业务时钟和正式约定执行。刻意构造失败能证明检查有用。

<a id="113-what-doris-owns-and-what-a-bi-tool-owns"></a>

## 11.3 Doris 与 BI 工具各自负责什么？

Apache Superset 等 BI 工具通过 SQL 访问 Doris，自行管理图表、过滤器、缓存、用户和角色。连接 URI 形式如下。

```text
doris://<username>:<password>@<host>:<port>/internal.<database>
```

> **不要把真实密码写入 Notebook、讲义或提交的文件。** 选修实验自动生成 Doris 账户密码，传给 Superset 而不显示。

容器内使用 9030，主机使用映射端口 52030 或 `DW_FE_QUERY_PORT`。创建数据集前核对 Catalog、数据库、最小权限、模块 10 的对账结果、时区和时效。

| 目标 | Doris 侧 | 使用方 |
| --- | --- | --- |
| 性能 | Profile 中的延迟、扫描行数、算子耗时 | 核对 BI 生成的 SQL、并发和缓存 |
| 时效 | 上次刷新时间、最新事件时间 | 检查调度、迟到和 BI 缓存 |
| 准确性 | 固定预期值、明细对账、空值和计数 | 指标负责人复核口径与图表过滤条件 |

200 毫秒的响应不能说明数据是否及时，图表有数也不能证明指标正确。

<a id="114-features-for-ai-inputs-not-conclusions"></a>

## 11.4 为 AI 准备每日特征

模型要求每天都有输入，即使当天没有订单。先生成窗口内的日历，再左连接语义视图。

```sql
WITH calendar AS (
    SELECT DATE_ADD(DATE '2026-01-01', number) AS feature_date FROM numbers("number"="3")
)
SELECT c.feature_date,
       COALESCE(m.order_count, 0) AS feature_order_count,
       COALESCE(m.gross_amount, 0.00) AS feature_gross_amount,
       m.average_order_amount AS feature_average_amount,
       CASE WHEN COALESCE(m.order_count, 0) = 0 THEN 1 ELSE 0 END AS zero_order_flag
FROM calendar c
LEFT JOIN bi_order_metrics_l2 m ON m.order_date = c.feature_date
ORDER BY c.feature_date;
```

![用日历补齐缺失日期](images/02-calendar-feature-projection.png)

*图 2　1 月 3 日没有匹配行，补入订单数 0、金额 0.00、均值 NULL 和 zero_order_flag 1。*

**图中术语**　Calendar is the left side（日历放在左侧） · Feature projection（特征投影） · Order count（订单数） · Gross amount（税前订单总额） · Average order amount（平均订单金额） · zero_order_flag（零订单标记）

这个标记无法区分当天无订单和数据尚未到齐。还要结合时效检查和处理记录。特征投影提供一致输入，模型准确性、目标泄漏和训练与推理的一致性仍需 AI 应用评估。向量列和索引可用于相似性搜索，也无法保证某个度量适合作特征。

<a id="115-bound-what-an-ai-tool-can-read"></a>

## 11.5 限制 AI 工具的读取范围

[Apache Doris MCP Server](https://doris.apache.org/docs/4.x/key-features/mcp-server/) 让支持模型上下文协议（MCP）的 AI 工具查看结构和执行只读查询。它作为独立服务运行，通过 MySQL 协议用指定 Doris 账户连接。

![MCP 服务限制与数据库授权](images/03-bounded-mcp-access.png)

*图 3　AI 客户端经过独立的 MCP 服务访问 Doris。服务器限制工具、超时和返回量，数据库账户只可读取已发布视图。*

**图中术语**　MCP client（MCP 客户端） · Doris MCP Server（Doris MCP 服务） · Tools（可用工具） · Timeout（超时） · Result size（结果大小） · Named read-only Doris user（指定的 Doris 只读账户） · Published views / SELECT allowed（允许查询已发布视图） · Raw detail / Direct read denied（禁止直接读取原始明细）

勿使用 root。密码不要进入 Notebook 或提示词。审查生成的 SQL，尤其留意敏感列、大范围扫描、行数和时间范围。表中返回的文本按不可信输入处理。保留服务日志与数据库审计记录，独立校验指标。实验 11 不安装 MCP 服务，连接过程见英文课程[通过 MCP 将 AI 智能体连接到 Apache Doris](../../../../04-ai-integrations/level1/module01-doris-mcp/course.md)。

<a id="116-optional-a-real-dashboard"></a>

## 11.6 选修：搭建 Superset 仪表板

实验 11 第 5、6 步仅在 `BUILD_DASHBOARD = True` 时运行。使用模块 10 的支付口径，启动本地 Apache Superset 4.1.2，注册 Doris SQLAlchemy 驱动，创建支付 GMV、支付订单数和创建订单转化率三张图，通过 Superset 回读数值。跳过不影响测验和第三阶段。

首次联网构建 `doris-course-superset:4.1.2-pydoris1.1.0` 需数分钟。预留约 2 GiB Docker 内存，容器限制为 2 GiB 和 2 核，仅绑定 127.0.0.1:51888，可通过 `DW_BI_PORT` 更改。Compose 项目 `doris-warehousing-bi` 保留元数据卷。Superset 本地账户 `course_admin` / `course_local_only` 用于管理仪表板，图表使用只能读取 `bi_paid_kpis_l2` 的 Doris 账户 `course_bi_<suffix>`，模块 12 会将授权迁移到角色。

能读图表但不能读 `dwd_payments_l2` 验证了数据库权限，未验证 Superset 多用户隔离。固定密钥、公开演示账户和明文 HTTP 仅限本机教学。

确认不再需要仪表板后，在课程目录先断开 Doris 网络，再移除项目、元数据卷和镜像。

```bash
docker network disconnect doris-warehousing-bi_default doris-warehousing-course-doris-1
docker compose --project-name doris-warehousing-bi --file environments/bi/compose.yml down --volumes
docker image rm doris-course-superset:4.1.2-pydoris1.1.0
```

最后按实验输出的 `doris_reader` 替换后缀，执行 `DROP USER 'course_bi_<suffix>'@'%'`，再用 `DROP ROLE IF EXISTS course_bi_dashboard_l3` 删除模块 12 的角色。

<a id="lab-11-publish-a-semantic-view-and-its-features"></a>

## 实验 11　发布语义视图并提取特征

打开[实验 11　发布语义视图并提取特征](lab11_bi_and_ai_delivery.ipynb)。发布 `bi_order_metrics_l2`，补齐日历，核对两天十单、1310.00，再验证缺列和过期检查。可选搭建支付仪表板。练习中新增按日期和区域的视图。模块 12 会将原视图授权给角色。

<a id="summary"></a>

## 小结

- 语义视图按每天一行发布稳定列名与业务口径。新粒度应使用新接口。
- 日期是维度，订单数和金额可加，跨日均值要汇总分子和分母后再计算。
- 验收时核对列名、必填值、日期和总额，故意缺列和过期都应触发失败。
- 日历补齐无订单日，笔数与金额填零，平均金额保留 NULL。模型效果需另行验证。
- Doris 可提供执行和数据证据，图表筛选、缓存和模型行为仍由应用方检查。
- AI 工具通过独立 MCP 服务和受限只读账户访问发布视图，生成的 SQL 与指标都要复核。

<a id="quiz-11"></a>

## 测验 11

[测验 11　面向 BI 和 AI 的数据接口与使用边界](quiz11_bi_and_ai.ipynb) 含 6 道单选题，无需启动实验环境。

接下来学习[模块 12　数据发布、权限与审计](../../level3/module12-publishing-permissions-audit/course.md)。

<a id="references"></a>

## 参考资料

- [CREATE VIEW](https://doris.apache.org/docs/4.x/sql-manual/sql-statements/table-and-view/view/CREATE-VIEW/)
- [Superset](https://doris.apache.org/docs/4.x/connection-integration/data-integration/superset/)
- [MCP Server](https://doris.apache.org/docs/4.x/key-features/mcp-server/)
- [向量检索](https://doris.apache.org/docs/4.x/table-design/index/vector-index/overview/)
