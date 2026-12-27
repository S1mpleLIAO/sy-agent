# 森远采购系统 · sy-agent

采购员可以在工作台手工导入 Excel、生成台账，也可以在同一页面打开 WeKnora 采购助手，用对话完成这两步。**WeKnora 负责理解意图、调用工具和展示审批。Frappe 负责判断能不能办、办多少、写入哪条记录。** 两个入口共用采购规则。

[登录和授权](#登录和授权) · [概览与分工](#概览与分工) · [改智能体](#改智能体先找这里) · [系统架构](#系统架构) · [钉钉与 IM 扩展](#钉钉与-im-扩展) · [跟一次请求](#跟一次请求) · [数据模型](#数据模型) · [部署与发布](#部署与发布) · [测试与排障](#测试与排障) · [历史投标方案库的导入、检索和原文](docs/bid-library.md) · [投标助手 01 招标文件审读](docs/tender-review.md)

## 登录和授权

日常统一登录 Frappe。打开 `http://<服务器地址>:18384/desk`，点 **智能体管理**，新标签页会直接打开 WeKnora 原生的智能体列表。选择「森远采购助手」即可管理。采购员从「森远采购」进入工作台，打开「智能助手」即可对话。端口以部署配置为准。

在 Frappe 的「用户」里打开对应系统用户，勾选角色并保存。等成员同步完成后，刷新桌面或重新登录。

| Frappe 身份或角色 | 采购工作台和对话 | 智能体管理 | WeKnora 采购工作区 |
| --- | --- | --- | --- |
| 内置 `Administrator` | 可以 | 可以 | Admin |
| 仅「森远采购员」 | 可以 | 不可以 | Viewer |
| 仅「森远智能体管理员」 | 不可以 | 可以 | Admin |
| 同时授予两个角色 | 可以 | 可以 | Admin |

- 只给负责配置的同事授予「森远智能体管理员」。该角色拥有采购工作区的管理权限，范围包括助手、技能和工具设置。操作采购数据另需采购权限。
- 两端按已核实的唯一邮箱关联，员工只输入 Frappe 密码。WeKnora 保留个人身份以保存对话和工作区权限。独立 Owner 用于初始化、自动同步和应急维护，请为它保留单独的邮箱和密码。
- **统一退出请在工作台点「退出登录」**。这会结束 Frappe 会话并请求 WeKnora 注销本人会话。已打开的管理页在重新聚焦或下次检查时清除登录状态。关闭标签页不等于退出。
- 入口排障、撤权步骤和验收场景见 [WeKnora 身份和权限](docs/WEKNORA.md#身份和权限)。

## 概览与分工

从 Frappe 桌面选择「森远采购」进入 `/procurement`。首页为「概览」，原有 `#plans` 和 `#ledger` 链接仍可直达列表。点击指标、趋势柱、任务或类别数字可以查看对应明细。首次使用请先检查「待分配」和「未分类」。

1. 系统管理员进入「分工设置」或 Frappe 的 `/desk/sy-purchase-category`。初始仅启用液压类，匹配出处「液压」或编号前缀 `YY-`。后续可在后台独立维护各类别的出处、计划前缀、默认负责人和启用状态。同一份计划若命中不同类别，留待人工选择。停用类别保留历史记录。
2. 在「用户」为采购员启用账号并分配「森远采购员」角色，再回到采购类别选择默认负责人并保存。回工作台点「刷新数据」。新计划带出默认分工，手工导入时可调整。助手导入也沿用此配置。新生成及拆分的台账继承计划分工，关联旧台账仅补空缺。
3. 变更默认值不会重写已有计划或台账。需要交接时，打开「采购计划管理 → 查看明细 → 调整分工」。勾选联动后只更新该计划进行中及待确认的台账。也可在台账列表单独或批量调整负责人。
4. **我的采购**按登录账号与采购负责人匹配。部门采购、类别及负责人只作为筛选条件。原有访问权限保持不变。物料类别仍在台账的「更多筛选」中。

看板的采购动态和采购趋势按录入日期统计新增计划，导入和手动创建的计划每份计一次。待生成台账按计划明细行统计。下单和到货按台账登记日期逐条统计。当前待办及交付风险覆盖所有日期，超期未下单与已下单逾期分开。数量按单位汇总。完整计算说明见「概览 → 统计口径」。

「供应商排行」按当前分工筛选，覆盖全部日期。仅统计有供应商且未取消的台账，按条数显示前 6 家，点击可查看对应明细。

| 排行 | 计数范围 |
|---|---|
| 历史采购 | 累计台账，含历史导入、已归档、下单情况待确认和未下单 |
| 当前待交付 | 未归档，已下单或部分下单且尚未到齐 |
| 逾期未交付 | 当前待交付中，预计供货日早于今天的台账 |

- [分工服务](apps/procurement/senyuan/services/assignment.py) 负责默认匹配、选人校验和交接。[工作台接口](apps/procurement/senyuan/services/workspace.py) 返回按现有权限读取的数据、交期天数和金额。[统计规则](apps/procurement/senyuan/frontend/dashboard/metrics.js) 同时服务看板与列表筛选。[看板页面](apps/procurement/senyuan/frontend/dashboard/home.js) 使用本地样式，不依赖外部图表服务。
- 在已有开发站升级，备份后执行 `./manage dev-on` 核对新增模型目录的开发权限，再执行 `docker compose -p sy-agent exec -T backend bench --site procurement.localhost migrate` 和 `./manage frappe`。新站安装时自动初始化液压类。
- 运行 `./manage check` 检查分工逻辑。在项目根目录执行 `docker compose -p sy-agent exec -T backend node --input-type=module - apps/senyuan/senyuan/frontend/dashboard/metrics.js < tests/dashboard.mjs` 验证统计规则。

## 改智能体先找这里

**提示词、技能和现有 MCP 的设置，统一在 WeKnora 采购工作区修改。** 选中工作台绑定的「森远采购助手」保存。修改技能后还要把该版本安装到采购沙箱，等待状态变成 `ready`，并核对助手选中了它。新开对话验证效果。需要改变采购计算、审批校验或工具参数时再改代码。

后台保存后，主机上的定时器约每 5 分钟检查一次，通过 WeKnora 接口读取配置，更新 [agents/procurement/](agents/procurement/)。同步只写本机文件，**不会提交或推送 Git**。新机器只能拿到随项目交付的版本。发布前建议执行以下命令。

```sh
./manage agent-sync       # 立即拉取，不必等定时器
./manage agent-check      # 核对后台、快照、技能及工具状态
./manage agent-status     # 查看定时器和最近一次执行结果
git status --short -- agents/procurement
./manage check            # 项目检查和自动化测试
```

已有站点执行 `./manage up` 保留后台设置。项目快照被单独修改时，自动同步停止覆盖，先用 `./manage agent-diff` 比对。[查看版本冲突处理、历史恢复和迁机说明](docs/AGENT_SYNC.md)。

**先分清是助手理解错了，还是业务结果算错了。** 例如采购员说“第 2 行换乙厂，其他不变”，先看助手调用 `preview_ledger` 时传的是哪种操作。如果传成了重选范围，查提示词和技能。如果传的是 `assign`，结果却丢了第 1 行，查草稿合并逻辑。如果人工入口推荐的供应商也不对，直接查采购服务。

| 想改什么 | 从哪里开始 | 改完如何确认 |
| --- | --- | --- |
| 助手的职责、语言、何时提请审批 | WeKnora 助手的系统提示词，导出到 [prompt.md](agents/procurement/prompt.md) | 新开对话验证“只改草稿，暂不提审” |
| 查询问法、日期口径、汇总示例 | WeKnora 技能 `sy-query` | 对比“今天导入的计划”和“今天生成的台账”，检查工具的 `by` 参数 |
| 上传文件、选择工作表、查重后怎么追问 | WeKnora 技能 `sy-import` | 上传双工作表样例，核对所选页和第一次审批 |
| 选行、拆单、换厂、关联旧台账时怎么问 | WeKnora 技能 `sy-generate` | 连续追加、移除、换厂，核对每轮返回的范围 |
| 现有采购 MCP 的说明、开关和审批 | WeKnora 工作区的采购 MCP 服务及工具策略 | 对照 [mcp.json](agents/procurement/mcp.json) 和 [approvals.json](agents/procurement/approvals.json)，两项确认写入都须审批 |
| 工具名称、参数、必填项、调用转发 | [采购 MCP 工具定义和 dispatch](extensions/weknora/procurement_tools.py) → [Frappe 分发入口 invoke](apps/procurement/senyuan/weknora.py) | 核对个人账号实际看到的工具参数。新增工具还要更新 [工具清单](scripts/agent_snapshot.py) 和站点配置 |
| 查询结果、筛选字段、统计口径 | [native.py](apps/procurement/senyuan/native.py) → [查询服务](apps/procurement/senyuan/services/query.py) | 对同一计划用手工列表和助手查询，核对总数、单位和明细 |
| 行范围丢失、换厂误改其他行 | [wk_scope.py 的 merge](apps/procurement/senyuan/wk_scope.py) | 跑 [范围测试](tests/test_wk_scope.py)，核对未修改的行及其他计划 |
| 刷新后恢复、旧单失效、审批有效期 | [wk_review.py 的 run、details、displayed](apps/procurement/senyuan/wk_review.py) | 跑 [审批测试](tests/test_wk_review.py)，再用两个标签页验收 |
| 供应商推荐、一键采用、重复采购判断 | [sourcing.py](apps/procurement/senyuan/sourcing.py) 和 [suppliers.py](apps/procurement/senyuan/services/suppliers.py) | 用同一组样例对比人工与助手的推荐，再检查提交时的复核 |
| 审批清单列、展开和视觉样式 | [后端清单内容](apps/procurement/senyuan/weknora.py) → [清单渲染](extensions/weknora/frame/review.js) 和 [样式](extensions/weknora/frame/layout.css) | 用 14 行样例展开两次审批，检查末行。通过、拒绝按钮由 WeKnora 提供 |
| 工作台全屏、侧栏、退出及跨窗口消息 | [工作台宿主](apps/procurement/senyuan/frontend/assistant/weknora.js) ↔ [WeKnora 嵌入入口](extensions/weknora/frame/start.js) | 测试切换模式、刷新、退出和换账号 |
| 哪些人能用、撤权后还能否访问 | [桌面与退出](apps/procurement/senyuan/wk_portal.py)、[业务权限](apps/procurement/senyuan/access.py)、[成员同步](extensions/weknora/ops/members.py)、[请求检查](extensions/weknora/portal.py) | 普通采购员验证本人访问、跨账号拒绝和撤权后的旧会话 |

> `agents/procurement/skills/<技能名>/SKILL.md` 保存已安装的技能内容。仓库根目录的 `skills/`、`apps/procurement/skills/` 和 `extensions/knowwork/` 仅用于兼容旧版。请勿直接修改运行目录或把密钥、真实采购资料写进助手配置。

## 系统架构

锁定版本见 [frameworks/versions.json](frameworks/versions.json)。当前使用 Frappe 16.66.0、WeKnora 0.9.1。两个 Compose 项目由根目录的 `./manage` 统一管理。

```mermaid
flowchart TB
    Desk["Frappe 登录 /desk"] --> User["森远采购 /procurement"]
    Desk -->|"管理员点击智能体管理 · OIDC"| Console["WeKnora 原生管理页 /platform/agents"]
    Console -->|"工作区配置"| WKDB
    Ding["三个钉钉机器人"] <-->|"Stream"| Host["wk-im-plugins<br/>守护程序和钉钉进程"]
    Host <-->|"私有 Unix 套接字"| App["WeKnora app<br/>原生 IM 路由和智能体"]
    App --> WKDB
    User --> UI["人工操作<br/>自研中文工作台"]
    User --> Chat["采购助手<br/>WeKnora 原生会话、附件、技能与审批"]
    Chat <-->|"对话推理"| Model["DeepSeek 官方 API"]
    Chat -->|"向量化"| Emb["硅基流动 Embedding"]
    Chat -->|"个人 OAuth · 5 个工具"| MCP["wk-procure 采购连接器"]
    Chat --> WKDB[("WeKnora PostgreSQL 与文件卷<br/>会话、审批、上传附件")]
    MCP -->|"只读核对附件和批准记录"| WKDB
    MCP -->|"Frappe MCP call_method"| Entry["senyuan.weknora.invoke"]
    UI -->|"工作台接口与本人确认"| Manual["senyuan.api / senyuan.agent"]
    Entry --> Review["查询、草稿、预览和版本校验"]
    Manual --> Business["Frappe 采购服务<br/>解析、查重、推荐、余量、确认、审计"]
    Review --> Business
    Review --> Cache[("Frappe Redis<br/>临时草稿与核对单")]
    Business --> DB[("Frappe MariaDB 与站点文件<br/>计划、台账、供应商、合同、原件")]
```

| 服务分组 | 常驻服务 | 维护入口 |
| --- | --- | --- |
| Frappe · 4 个 | `frontend`、`backend`、`db`、`redis-queue` | [应用清单](apps/apps.json) · [编排模板](docker/frappe/compose.yaml.in) |
| WeKnora 基础 · 7 个 | `frontend`、`app`、`postgres`、`redis`、`docreader`、`wk-procure`、`wk-skill-gate` | [编排模板](docker/weknora/compose.yaml.in) · [构建和启动](scripts/wk_stack.py) |
| 渠道插件 · 1 个 | `wk-im-plugins` | [独立发布](scripts/im_plugins.py) · [运行与回滚](extensions/weknora/im-runtime/manager.py) |
| 按需启用 · 最多 3 个 | `wk-bid`、`wk-attendance`、`neo4j` | 投标服务、考勤服务、知识图谱 |

技能运行时可能出现临时沙箱。模型和向量服务走外部 API。即使服务器在公司内网，问题、工具结果及文件提取内容仍可能发往外部服务。联调请使用模拟资料，不要把真实采购原件、密钥或会话日志放进仓库。

### 登录、数据和权限

- **身份**　Frappe 是登录入口。嵌入助手通过 OIDC 登录 WeKnora，再用当前用户的 OAuth 授权访问采购 MCP。普通采购员通过成员同步加入采购工作区，权限见 [角色定义](extensions/weknora/roles/procurement/role.json)。登录授权与采购 MCP 授权分开配置。
- **采购数据**　同一采购部门可以按权限共享计划和台账。WeKnora 只通过 [连接器](extensions/weknora/server.py) 调用 Frappe。业务记录、修改历史和归档以 Frappe 为准。
- **对话数据**　历史对话由 WeKnora 保存。连接器通过 [PostgreSQL 只读视图](scripts/wk_views.sql.in) 校验本人当前会话的附件和审批。上传到对话的附件与确认导入后保存在 Frappe 的计划原件有各自的生命周期。
- **会话识别**　[构建适配脚本](docker/weknora/with_session.py) 给内部采购与考勤连接器补传服务端会话、消息和工具调用标识。[编译脚本](docker/weknora/compile.sh) 将适配后的 Go 文件只读挂载到构建容器，保留上游检出目录原样。升级时要复查 MCP 调用位置、服务地址和原生审批面板结构。

### 钉钉与 IM 扩展

三个智能体沿用 WeKnora 原生钉钉 Stream 渠道。消息先经过钉钉适配器，再进入 IM 会话与对应智能体。服务端在钉钉完成文件投递后追加发送状态。**不要在模型提示词中承诺文件已送达。**

| 智能体 | 在钉钉里怎样验证 | 预期结果 |
|---|---|---|
| 森远投标助手 | 私聊上传一份模拟 DOCX，收到收件提示后发送「帮我分析这份招标文件，导出原文节选」 | 沿用本轮附件，回复审读结果，回传能打开的 Word。可继续追问，上传另一份标书时开启新一轮 |
| 历史投标方案检索 | 发送「从不同项目找售后支持相关章节，说明匹配理由」 | 查看候选项目、章节和来源。该助手按知识库查询配置，查看原文和 Word 下载在知识库阅读窗口 |
| 森远考勤审核助手 | 在同一会话依次上传模拟纸表照片和 XLSX 月报。收到材料清单后回复「确认」 | 缺少材料时补传，确认后再核对。生成的 Excel 应只回传一次，也可在确认前回复「重新上传」 |

线上操作会接触真实机器人、模型和会话。验收请使用专用测试会话和模拟材料。重建后端前先完成进行中的考勤批次，待确认状态保存在 WeKnora 后端内存中。单独发布钉钉插件时保留这部分状态。

#### 开发入口

| 位置 | 修改范围 |
|---|---|
| [common](extensions/weknora/im/common/) | 共享的文件发送接口、裸文件收件、换轮、处理提示、产物回传与实际投递状态 |
| [dingtalk](extensions/weknora/im/dingtalk/) | 钉钉附件下载、代理、下载地址和重定向校验、媒体上传与失败重试 |
| [attendance](extensions/weknora/im/attendance/) | 考勤材料收集、确认、重传、报告投递与去重。核对规则仍由考勤助手和考勤服务维护 |
| [patches](extensions/weknora/im/patches/) | 在临时副本中接入原生服务、钉钉适配器和上游测试。握手完成后打印渠道摘要，日志不需要凭据 |
| [tests](extensions/weknora/im/tests/) | 模拟 Stream、文件和文本路由、确认及失败处理，测试容器的考勤目录使用独立内存盘 |
| [投标助手](agents/tender/) | 维护项目名称、编号、导出命名和提示词。通用导出逻辑沿用 Skill，传输逻辑放在 IM 扩展 |

#### 单独更新钉钉

| 要改什么 | 在哪里操作 | 生效范围 |
|---|---|---|
| 机器人凭据、智能体绑定、启停 | WeKnora 管理后台 → 发布渠道 → IM 渠道，保存配置 | 原生服务更新对应绑定，插件从后端读取生效的配置 |
| 钉钉渠道代码 | [im/dingtalk](extensions/weknora/im/dingtalk/) 或 [im-runtime/worker](extensions/weknora/im-runtime/worker/) | 执行 `./manage plugin reload dingtalk`。只更换钉钉子进程，三个钉钉机器人一起重连 |
| 共用收件、考勤逻辑、其他渠道、代理、通信协议、构建补丁或上游版本 | [im](extensions/weknora/im/)、[im-runtime](extensions/weknora/im-runtime/) 和版本清单 | 执行 `./manage up`，按变化构建部署，可能替换 WeKnora 后端并重连所有渠道 |
| 插件守护程序或编排 | [manager.py](extensions/weknora/im-runtime/manager.py)、[im_plugins.py](scripts/im_plugins.py) | 执行 `./manage up`，管理服务配置或守护程序有变化时重建该容器 |

**首次接入**时执行一次 `./manage up`，替换后端使其使用钉钉代理，并增加一个常驻容器 `wk-im-plugins`。已有机器人和智能体绑定继续使用。以后只改钉钉代码时，在项目根目录执行以下命令。保存文件不会触发自动发布。

```sh
./manage plugin status
./manage plugin reload dingtalk
./manage plugin status
```

- 先看 `synced`、`ready`、`expected` 和 `busy`。确认同步完成，已握手数和后台启用的钉钉机器人数相同，且没有正在处理的收发请求或流式回复。三个机器人都启用时应看到 `true`、`3`、`3`、`0`。状态只反映当前进程观测到的握手和活动。过一段时间断网或有排队任务时还需核对实际投递。
- `reload` 先在独立构建目录编译并自检，旧进程继续服务。自检失败、正在收发或未同步时不切换。检测到后端或协议也有变化时，先用 `./manage up` 协调部署。当前版本与源码版本相同会跳过切换。
- 切换时停止旧钉钉进程再启动新版，避免两份连接重复消费。新进程会向 WeKnora 重新获取配置。45 秒内未恢复相同数量的握手会尝试启动旧版。发布报错时用 `status` 再查 `active`、`previous`、`pid` 和握手数。
- 选择空闲时段操作。同一渠道的机器人会短暂断线，切换期间新到消息或尚未回传的文件可能受影响。该操作保留 WeKnora 后端、其他渠道以及页面会话。暂不支持单个机器人的代码更新。

**手动回滚**需要 `previous` 有值，适用于同一版后端和通信协议。回滚后普通 `./manage up` 会保留回滚结果，避免自动重发刚退掉的版本。后续显式执行 `reload` 或部署更新的源码时再切换。

```sh
./manage plugin rollback dingtalk
./manage plugin status dingtalk
```

#### 原生能力和项目扩展

WeKnora 继续负责绑定、权限、会话、消息路由与智能体执行。后端通过 [代理](extensions/weknora/im-runtime/proxy/) 把钉钉收发交给独立进程，进程复用官方 Stream 客户端和适配器及项目附件扩展。守护程序负责版本切换和进程退出后的拉起。管理服务不挂载 Docker 套接字、完整环境文件、数据库或业务文件卷，不新增对外端口。配置经[本机 Unix 套接字](extensions/weknora/im-runtime/wire/)传递，凭据只在进程内存中使用。

[版本锁](frameworks/versions.json) 固定上游提交及源码摘要。[组装程序](scripts/im_overlay.py) 依据[扩展清单](extensions/weknora/im/upstream.json)校验并复制官方 `internal/im/`，仅在临时副本中应用项目补丁和扩展。[编译脚本](docker/weknora/compile.sh) 将上游和副本只读挂载，退出后删除临时目录。后端编入稳定代理，钉钉进程编入真实适配器。两者分别计算版本，单独修改 `im/dingtalk/` 不改变后端镜像标签。升级上游时检查接口、用户身份、补丁与摘要。不要直接修改 `frameworks/weknora/`。

#### 新增其他渠道扩展

其他渠道继续使用构建时自动发现。以飞书为例，在 `extensions/weknora/im/feishu/` 新建 `sy_receipt.go`，使用 `package feishu`，文件名与上游错开。新增函数要有调用方，需要调整上游调用点时将最小补丁放入 `patches/` 并更新清单。执行 `./manage up` 后再检查服务状态。构建日志 `IM build: app channel extensions: dingtalk, feishu` 仅表示发现扩展，机器人在线情况需另外确认。

- 可识别的包来自上游 `internal/im/<包名>/factory.go`。当前有 `dingtalk`、`feishu`（含 Lark）、`wecom`、`wechat`、`qqbot`、`slack`、`telegram`、`mattermost` 和 `yunzhijia`。全新平台还需实现并注册适配器、接入后台配置。独立进程发布目前仅支持钉钉。
- `common/`、`attendance/`、`tests/` 和 `patches/` 保留原用途。空目录、仅含说明文件的目录会略过。含 Go 文件的未知目录、符号链接、重名或缺少 `required_channels` 指定的必需渠道会阻止构建。

#### 测试与发布

首次构建准备好工具链、Rust 库和 Go 缓存后，可在根目录执行 `./manage sources`、`./manage check` 和 `./manage test-im`。IM 测试在断网容器中验证渠道、代理、回调隔离和模拟附件收发，使用独立的测试目录。

**实机检查**　先用 `./manage status` 和 `./manage plugin status` 查看服务和连接。用 `./manage logs weknora` 查看 `wk-im-plugins` 的启动记录及 `[sy-im] dingtalk stream ready`。按本次进程启动后的 `channel_ref` 去重统计握手。连接数异常时检查渠道启用状态、代理与白名单，以及共享套接字目录是否可由两个服务的运行用户访问。当前两个进程均以 UID 1000 访问专用目录。最后按上表从钉钉客户端检查实际收件和回传。

**配置和迁移**　渠道、绑定和凭据由 WeKnora 在数据库管理。已有环境重建镜像不需要重建机器人。新服务器应恢复数据库、配套密钥和文件卷，或在后台逐个配置渠道。只克隆项目无法还原真实绑定。保留现有代理与白名单，首次安装脚本会加入 `api.dingtalk.com` 和 `oapi.dingtalk.com`。不要提交运行配置、聊天数据、密钥或用户上传的文件。

**整体回退**　若更新涉及后端及协议，按同一版源码恢复后端、插件与编排配置，保留网络和数据卷。若回退到接入独立进程之前的旧版，先停用管理服务以免重复连接。

## 跟一次请求

以“导入这份计划，先做第 1 行，再追加第 2、3 行”为例。助手和工作台都先预览，再由采购员确认。**第一次批准保存计划及原件，第二次批准生成或关联台账。** 拒绝第二次会保留已经导入的计划，生成台账也不会自动给供应商下单或付款。

| 采购工具 | 调用后发生什么 | 需要人工批准 |
| --- | --- | --- |
| `query_procurement` | 读取 `plan`、`ledger` 或 `fields`。查询列表分页，统计用汇总模式 | 否 |
| `preview_import` | 核验本人当前会话最近 45 分钟内上传的原件，要求同一文件名只有一份，读取需求工作表、识别异常并查重 | 否 |
| `confirm_import` | 对照本次批准的预览，保存计划、明细及工作簿原件 | 第一次 |
| `preview_ledger` | 选择范围、计算供应商候选、检查重复与余量，返回草稿或待审清单 | 否 |
| `confirm_ledger` | 复核分配和版本，创建台账或补充已有台账的计划关联，返回台账编号 | 第二次 |

### 两个入口在哪里汇合

1. **人工入口**　从 [计划导入](apps/procurement/senyuan/frontend/plans/import.js) 或 [供应商选择](apps/procurement/senyuan/frontend/suppliers/selection.js) 进入。工作台通过 [confirmation.js](apps/procurement/senyuan/frontend/api/confirmation.js) 调用 `agent.inspect_plan`、`agent.prepare`，最终用当前浏览器登录态调用 `agent.confirm`。
2. **助手入口**　WeKnora 选择 Skill 并调用工具。`wk-procure` 校验个人授权和原生批准记录，通过 `/api/v2/mcp` 的 `call_method` 调用 `senyuan.weknora.invoke`。[hooks.py](apps/procurement/senyuan/hooks.py) 注册请求校验。只读查询分给 `native.py`，预览和确认交给 `wk_review.py`。
3. **共同业务规则**　[confirmation.py](apps/procurement/senyuan/services/confirmation.py) 的 `prepare` 生成预览，`_apply_confirmed` 消费单次凭据。[计划服务](apps/procurement/senyuan/services/plan_import.py) 负责批量导入与查重，[台账服务](apps/procurement/senyuan/services/ledger.py) 负责最终写入，[分配服务](apps/procurement/senyuan/services/allocation.py) 计算已分配数量和剩余量。要改两端共用的规则，优先改这里。
4. **后续跟进**　预计供货、到货、付款、发票、合同等在工作台修改。追踪 [api.py](apps/procurement/senyuan/api.py) 的 `change` 和 [lifecycle.py](apps/procurement/senyuan/lifecycle.py) 的 `phase`、`save`。到货、付款和发票三项完成后进入待审核，审核通过才归档。[批量归档](apps/procurement/senyuan/batch_archive.py) 有独立处理路径。

### 多轮修改如何保留范围

每个账号的每段对话使用独立草稿。后续编辑带上最新 `revision`，客户端不要自行拼接上轮对话来推断当前行。下表为 `preview_ledger` 的操作示例，数字指计划原序号。

| 采购员说 | operation | 预期结果 |
| --- | --- | --- |
| 只做第 1 行，给甲厂 | `replace` | 仅第 1 行 |
| 再加第 2、3 行，也给甲厂 | `add` | 第 1、2、3 行 |
| 本次去掉第 3 行 | `remove` | 第 1、2 行 |
| 只把第 2 行换成乙厂 | `assign` | 保留第 1 行甲厂，只换第 2 行 |
| 读一下当前草稿 | `inspect` | 读取范围、分配和版本，不提交 |
| 按原分配重新预览 | `resume` | 生成新预览，旧核对单失效 |
| 这份计划剩余的全部都做 | `all` | 仅在明确全选时使用，省略 `numbers` |

空行号数组不会展开成全部。移除最后一行后清空草稿。草稿写入 Redis，通常保留 24 小时，普通 `bench clear-cache` 会保留草稿，缓存重置或淘汰仍可能丢失。核对单限 10 分钟、仅可执行一次。刷新后回到原对话，先读取草稿再重新预览。

**审批清单和聊天摘要有不同用途。** 工作台嵌入页会向 Frappe 获取完整列表，超过 6 项默认折叠。用户应展开后核对到最后一行。系统校验清单是否加载成功，不能判断人是否逐行阅读。请在采购工作台内完成审批。分配有误时先点“拒绝”，调整后重新提审。

## 数据模型

标准模型放在 [apps/procurement/senyuan/senyuan/doctype/](apps/procurement/senyuan/senyuan/doctype/)。外层 `senyuan` 是 Python 应用包，内层是业务模块。以台账为例，先读 [sy_ledger.json](apps/procurement/senyuan/senyuan/doctype/sy_ledger/sy_ledger.json) 中的 `fields`、`field_order`、`autoname` 和 `permissions`，再读 [sy_ledger.py](apps/procurement/senyuan/senyuan/doctype/sy_ledger/sy_ledger.py) 中的写入、状态和删除限制。

| 对象 | 一条记录代表什么 | 如何关联 |
| --- | --- | --- |
| SY Purchase Category | 一项采购分工规则 | 计划和台账分别保存 `purchase_category` 和 `purchaser`，对应类别和 Frappe 用户 |
| SY Plan | 一份计划及其原件、工作表清单、计划日期和导入时间 | `items` 指向原始需求子表 |
| SY Plan Item | 计划中的一条需求，保留序号、编码、品名、规格、数量和供货时间 | 子行 `name` 追踪分配。同编码的两行也要分别保留 |
| SY Ledger | 一条采购执行记录，有独立台账编号 | 可以手工新增、由计划生成或关联已有台账。同一需求可拆给多家 |
| SY Supplier、SY Contract | 供应商、合同 | 多条台账可共用。到货、付款和发票按台账跟踪 |
| SY Ledger Change | 一次修改中的一个字段变化 | 记录前后值、操作人、原因和事件号，时间见 `creation` |
| SY Archive | 历史 Excel 导入留下的来源资料 | 日常审核归档仍保留原 SY Ledger 记录 |
| SY Assistant Turn、SY Dialog Draft | 旧版助手的历史与核对进度 | 新版历史查 WeKnora，多轮草稿查 `wk_review.py` |

### 哪些文件会自动生成

- **标准 DocType**　开发站运行 `./manage dev-on`，从 Frappe Desk 在对应应用模块下新建或修改标准 DocType。框架写回模块目录，通常包含 `__init__.py`、模型 JSON 和 Python 控制器，还可能生成表单或测试骨架。仅在站点添加的 Custom Field 不会自动变成标准模型文件。查看 `git status` 核对写回路径。
- **模型迁移**　新站安装应用或在目标站点执行 `bench --site <站点> migrate` 时同步数据库。已有业务数据先准备备份、补丁与回退方案。执行 `python3 scripts/schema.py` 从 JSON 更新[数据字典](docs/DATA_MODEL.md)，该命令只生成文档。
- **采购工作台**　页面入口是 [procurement.py](apps/procurement/senyuan/www/procurement.py) 和 [procurement.html](apps/procurement/senyuan/www/procurement.html)。修改 [frontend/main.js](apps/procurement/senyuan/frontend/main.js) 及其导入的模块。`./manage frappe` 打包生成 `public/workbench.js`，提交源文件和生成结果，检查模板中的资源版本。不要手改打包产物。
- **新增业务**　普通扩展字段先看 [extra_fields.py](apps/procurement/senyuan/extra_fields.py)。复杂校验、定制页面、审批和助手工具需要开发。新增独立应用先用 `./manage new-app sy_quality --title 质量管理 --dry-run` 检查路径与挂载。详见[开发指南](docs/DEVELOPMENT.md)。

## 部署与发布

### 新服务器第一次启动

适用于空白环境。准备 Linux x86_64、systemd、Docker 和 Compose 插件、Python 3.12 及以上。主机依赖、代理、目录权限和端口要求见[首次部署](docs/INSTALL.md)。

```sh
git clone https://github.com/S1mpleLIAO/sy-agent.git
cd sy-agent
cp .env.example .env
# 按部署说明填写主机、允许访问的终端、管理邮箱和模型密钥
./manage up
./manage status --detail
```

默认工作台入口为 `http://<服务器地址>:18384/procurement`，WeKnora 默认端口为 `18386`。从工作台左侧打开全屏和历史会话，顶部按钮打开侧栏。默认端口可在首装配置中调整。

[安装器](scripts/installer.py) 读取环境变量及版本锁，拉取并校验两套上游源码、构建镜像、创建站点。[工作区初始化](scripts/provision.py) 从项目快照读取助手配置，用新站点的模型、MCP 和沙箱标识重建绑定，安装技能并核验内容。OIDC 和个人授权使用本站配置。默认 `SY_MODEL=auto` 采用快照中的 DeepSeek 模型名。再次执行 `./manage up` 会复用已就绪的站点，并按本机开关维护同步定时器。**新装得到空白系统**，迁移已有记录、附件和对话需另行恢复数据及配置。

### 改完代码怎样生效

| 改动 | 已有站点怎么发布 |
| --- | --- |
| 提示词、技能、采购 MCP 策略 | 后台修改并验证，等自动同步或执行 `./manage agent-sync`，无需重建镜像。跨站点发布先预览 `./manage agent-import` |
| 采购服务、工作台前端、Frappe 钩子 | `./manage frappe` 编译工作台、重新加载采购服务并清理缓存。标准字段变化另行执行站点迁移 |
| 钉钉扩展 | `./manage plugin reload dingtalk`，见[渠道更新和回滚](#单独更新钉钉) |
| 连接器、嵌入页、构建适配 | `./manage weknora` 做检查、构建并重建助手应用服务。首次进入嵌入页会按版本刷新个人工具元数据，参数变更后检查实际工具描述 |
| 两侧代码一起变化 | `./manage deploy`。如果同时改了技能、助手配置、权限或数据库视图，逐项同步已有站点并核验 |
| 只改文档或测试 | `./manage check` 即可，无需重建服务 |

**新增工具示例**　若只是新增“按供应商汇总延期件”的问法，先检查 `query_procurement` 现有筛选、日期和分组能否表达。能表达就补 `sy-query` 示例。需要新增计算时，先在采购服务定义日期与状态口径，再补 `native.py` 的校验和查询、连接器参数及 Skill 示例。新增独立工具还要同步 `scripts/agent_snapshot.py` 的 `TOOLS` 和 `WRITES`、实际站点的授权与审批设置。新增写入操作必须有预览、本人单次审批、后端复核和审计，并检查 [审批视图](scripts/wk_views.sql.in) 对工具名的限制。

### 源码、构建产物和数据分别放在哪

| 位置 | 用途 | 是否进 Git |
| --- | --- | --- |
| [agents/procurement/](agents/procurement/) | 采购助手的可迁移设置和技能文件 | 人工审阅后随项目交付 |
| `apps/`、`extensions/`、`scripts/`、`docker/` | 自研应用、框架扩展、安装运维脚本和构建模板 | 是 |
| `frameworks/versions.json`、[docker/dependencies.json](docker/dependencies.json) | 上游仓库、锁定提交、源码归档摘要与基础依赖 | 是 |
| `frameworks/frappe/`、`frameworks/weknora/` | 按锁拉取的上游源码。Frappe 复用 ERPNext 基础镜像依赖，移除 ERPNext 业务应用并重编资源。WeKnora 从源码构建服务端、网页和解析服务 | 否 |
| `.env`、`runtime/`、Docker 数据卷 | 站点配置、模型凭据、数据库、附件、成员映射、运行副本和构建缓存 | 否，单独备份 |

以下路径相对于项目根目录。临时目录末尾是每次自动生成的随机字符。

| 目录 | 生命周期和用途 |
|---|---|
| `/tmp/sy-verify-*/candidate/` | 上次发布前单独导出 Git 候选版本做测试的隔离副本。测试完成即删除，不承载站点或生产服务 |
| `runtime/weknora/build/overlay.*/` | 每次编译和运行 IM 测试时创建。内含 IM 临时副本、采购会话与考勤适配文件，脚本退出后清理 |
| `runtime/weknora/im-plugins/` | `plugins/dingtalk/` 保存按版本命名的可执行文件、目标版本和回滚标记，`state/` 保存当前和上一版状态，`sockets/` 用于进程通信。交由管理命令维护 |
| `runtime/weknora/build/out/` | 持久保留的镜像构建输入，含 WeKnora 可执行文件、配置模板和迁移脚本 |
| `runtime/weknora/build/{gomod,gocache,cargo,rustsrc}/` | 可复用依赖、编译缓存和 Rust 依赖源码。离线测试依赖这些缓存 |

### 常用管理命令

在仓库根目录执行。单独启动根目录 Compose 只会涉及 Frappe。不要从上游示例目录再启一套服务。

| 命令 | 作用 |
| --- | --- |
| `./manage up`、`./manage status --detail` | 启动两组服务、查看健康状态和开发模式 |
| `./manage logs weknora`、`./manage logs frappe` | 分组查看日志。分享前去掉密钥、会话信息和业务内容 |
| `./manage restart weknora`、`./manage stop` | 重启助手，或停止整套服务并保留卷。重启也可指定 `frappe`、`all` |
| `./manage plugin status` | 查看钉钉进程、活动版本、上版、握手及在途收发 |
| `./manage plugin reload dingtalk`、`./manage plugin rollback dingtalk` | 独立发布或回滚钉钉，保留后端进程 |
| `./manage test-im` | 在断网容器内测试 IM 及全部渠道子包 |
| `./manage sources` | 补全并检查锁定的上游源码 |
| `./manage build-frappe`、`./manage build-weknora` | 仅构建对应镜像，不切换正在运行的容器 |
| `./manage dev-on`、`./manage dev-off` | 开启或关闭开发模式 |
| `./manage backup all --dry-run` | 预检备份条件，不生成正式备份 |

完整备份用 `./manage backup all`，隔离数据库演练用 `./manage restore-test <备份编号> --database`。迁移还要核对两端文件卷、站点密钥、成员映射及系统服务。正式定时与异机备份默认关闭。参见[运维](docs/OPERATIONS.md)、[构建](docs/BUILD.md)、[备份恢复](docs/BACKUP.md)、[升级回退](docs/UPGRADE.md)。

## 测试与排障

先跑与改动有关的测试，再执行仓库检查。以下命令从仓库根目录运行。

```sh
python3 -B -m unittest discover -s tests -p 'test_wk_*.py'
./manage check
git diff --check
```

`./manage check` 覆盖候选交付文件、忽略规则、模型字典、文档链接与单元测试。真实登录、浏览器审批和外部模型仍需在开发站用模拟数据联调。发布前复查实际暂存文件，排除凭据、业务样本、备份及日志。

| 现象 | 先检查 |
| --- | --- |
| 文件迟迟未更新 | 运行 `./manage agent-status` 和 `./manage agent-diff`。核对技能安装状态、工作区、项目改动和[同步限制](docs/AGENT_SYNC.md) |
| 改了 Skill，回答仍像旧版 | 核对当前工作区、实际选中的助手、已安装技能版本和助手的系统提示词。用新会话复测 |
| 管理图标未出现或进入后被拒绝 | 核对 Frappe 用户状态和两个角色、两边邮箱、工作区成员级别及成员同步。两个入口必须使用相同主机名。检查完重新登录 |
| 能对话但看不到采购工具 | 核对采购角色、成员同步、个人 OAuth 授权和 MCP 工具元数据。查看 `wk-procure` 日志 |
| 附件已上传却找不到 | 核对同一账号、同一对话、45 分钟内、同名唯一和 `.xlsx` 格式。每批最多 10 份，每份最多 10 MB |
| 只看到摘要，无法批准 | 从工作台打开助手，检查完整清单是否加载。升级后复核 `review.js` 的面板选择器、跨窗口来源和 Frappe 校验接口 |
| 老页面的审批已失效 | 先查计划和已生成台账，再回原对话读取草稿、重新预览。不要重复点击提交 |
| 换供应商后行数变化 | 按顺序核对操作类型、`revision`、返回的 `scope`、最终完整清单和入库记录 |

**最小回归场景**　使用三行分别为 5、12、8 件的模拟计划。手工入口全选应生成 3 条共 25 件。助手使用另一份计划，走完上面的限定、追加、移除和换厂步骤，刷新并从历史恢复，再批准。应新增甲厂 5 件、乙厂 12 件，第 3 行剩余 8 件。另测 14 行长表、拒绝审批、跨页重复提交和两个普通账号互访。验收后清理模拟数据，保留正常审计记录。

更多操作细节见 [WeKnora 助手维护](docs/WEKNORA.md) 和 [部署验收清单](docs/ACCEPTANCE.md)。
