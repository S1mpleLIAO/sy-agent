# 森远采购系统

供采购员导入采购计划、选择供应商、生成台账、跟踪交付和审核归档。采购工作台和 KnowWork 对话共用 Frappe 采购应用。**业务规则先改 Frappe，再检查两个入口。**

**现有开发站只维护本仓库这一份源码。** Frappe 按[应用清单](apps/apps.json)直接挂载 `apps/` 下的各个应用。KnowWork 从本仓库的扩展和补丁生成运行镜像与网页。不要编辑容器里的文件，也无需在目录之间同步。

## 新服务器一键部署

在一台全新的 Linux x86_64 内网服务器上准备 Docker Engine、Docker Compose、Git、Bash、Python 3.12 或更新版本、curl、OpenSSL 和系统 CA 证书。使用可管理本机 Docker 和文件权限的 root 账号。Compose 必须支持 `include`、`!override` 和 `--wait`。已在 Compose v5.0.1 验证。

```bash
git clone https://github.com/S1mpleLIAO/sy-agent.git
cd sy-agent
install -m 600 .env.example .env
vi .env
./manage up
```

只在全新目录运行上面的 `install` 命令，已有站点请保留原配置。首次部署前按 [环境变量模板](.env.example) 填写参数。

| 参数 | 用途 |
|---|---|
| `SY_SERVER_IP`、`SY_CLIENT_IP` | 服务器内网 IPv4 和获准访问的客户端 IPv4 |
| `KNOWWORK_ADMIN_EMAIL` | KnowWork 初始管理员邮箱 |
| `DEEPSEEK_API_KEY`、`SY_MODEL` | 配置服务端推理。密钥留空可完成安装，之后在 KnowWork 后台配置模型 |
| `FRAPPE_ADMIN_PASSWORD`、`KNOWWORK_ADMIN_PASSWORD` | 留空时自动生成独立口令，保存在服务器私有目录 |
| `SY_PROXY` | 可选，用于源码下载、前端依赖与服务出站。拉取基础镜像的代理需要在 Docker 守护进程中单独配置 |

第一次启动需要访问源码归档、镜像仓库和 npm 等依赖源。主机缺少 PyYAML 时还需要访问 PyPI。端口、代理、网段及初始口令位置见[新服务器部署手册](docs/INSTALL.md)。

### 执行 `./manage up` 时如何构建

Git 保存自研代码、补丁、构建脚本和[上游版本锁](frameworks/versions.json)。完整的框架源码、镜像、密钥及业务数据留在服务器。新机器无需手工下载框架、删除 ERPNext 文件或执行 `docker build`。

```mermaid
flowchart TD
    Start["./manage up"] --> Check{"已有完成初始化的实例？"}
    Check -->|是| Reuse["核对原站配置、挂载和数据卷"]
    Check -->|否| Guard["检查旧站痕迹、参数与资源归属"]
    Guard --> Source["按锁定的提交号下载并校验两个框架"]
    Source --> F["Frappe 源码及基础镜像"]
    F --> FBuild["替换框架源码，移除 ERPNext 应用，重新编译前端"]
    Source --> K["KnowWork 源码、扩展和补丁"]
    K --> KBuild["构建服务端、运行宿主与网页网关"]
    FBuild --> Init["初始化站点、业务应用和工作区"]
    KBuild --> Init
    Init --> Connect["配置登录、成员权限、MCP、Skill 和可选模型"]
    Connect --> Health["启动并检查服务健康状态"]
    Reuse --> Health
```

| 阶段 | 自动完成的工作 | 维护入口 |
|---|---|---|
| 源码准备 | 按锁定版本恢复 `frameworks/frappe/` 和 `frameworks/knowwork/`，校验归档摘要、文件内容及可执行位。发现本地改动时停止并提示 | [源码校验](scripts/upstream.py) |
| Frappe | 复用 `frappe/erpnext:v16.64.0` 提供的 Bench、Python、Node 及依赖。核对依赖锁，在新镜像中移除原有应用目录，放入本地 Frappe 16.66.0 源码并运行 `bench build`。站点安装 `frappe` 和应用清单中的业务应用 | [Frappe Dockerfile](docker/frappe/Dockerfile) · [基础镜像摘要](docker/frappe/compose.yaml.in) |
| KnowWork | 在临时目录对 0.1.9 源码应用补丁和森远扩展，编译工作台和助手界面，生成服务端、运行宿主及网关镜像。数据库、缓存、对象存储和通用沙箱复用锁定的依赖镜像 | [镜像构建](scripts/images.py) · [依赖锁](docker/dependencies.json) |
| 首次初始化 | 创建专用网络、卷、站点及中文应用。绑定成员渠道、管理员单点登录和采购 MCP，发布查询、导入、生成台账三个技能 | [安装流程](scripts/installer.py) · [工作区配置](scripts/provision.py) |

初次部署得到**空白业务站点**。要迁移原有账号、采购计划、台账、附件和会话，先阅读[备份与恢复](docs/BACKUP.md)，不要在恢复目标上提前初始化同名空库。仅在内网使用默认 HTTP 入口，正式上线前按环境配置加密访问。

### 登录和验收

1. 执行 `./manage status`，确认 Frappe 4/4 和 KnowWork 8/8 健康，`bootstrap` 正常退出。
2. 从已授权客户端打开 `http://<服务器地址>:18384/procurement`，使用 `Administrator` 登录。自动生成的初始口令存放在 `runtime/frappe/secrets/administrator`，请妥善保管。
3. 打开“智能助手”检查对话及上传入口。管理员可从助手进入管理后台，普通采购员只使用助手。按[验收清单](docs/ACCEPTANCE.md)继续验证权限、模拟业务和备份。

## 已有站点的启动与维护

在原工作目录执行 `./manage up`，沿用 `runtime/` 中的配置和已有 Docker 数据卷。重复启动复用未变化的容器，不重置密码、清空业务数据或重新发布技能。修改根目录 `.env` 不会自动迁移已配置的站点。两个框架共用 [compose.yaml](compose.yaml)，默认项目名 `sy-agent`。

| 命令 | 作用 |
|---|---|
| `./manage up` | 核对挂载、启动全部服务并等待健康检查。重复执行会复用未变化的服务 |
| `./manage stop` | 停止整套服务，保留容器、数据卷和网络 |
| `./manage restart` | 停止后按依赖顺序启动，可加 `frappe` 或 `knowwork` |
| `./manage logs knowwork -f` | 跟踪助手日志，也可选 `frappe` 或省略分组查看全项目 |
| `./manage sources` | 从本地原包校验或恢复上游源码。原包缺失时从 GitHub 按提交号下载并核验摘要 |
| `./manage build-frappe` | 用锁定源码和带依赖的原始镜像构建 Frappe，切换运行镜像另执行 `./manage up` |

日常运行 12 个容器。Frappe 的后端独立保留开发写权限，前端容器运行 Nginx、实时消息、调度和长短队列。缓存与任务队列在同一容器分端口启动，数据和淘汰策略独立。KnowWork 的 API 与任务进程共用一个容器，初始化任务 `bootstrap` 成功退出是正常现象。数据库、对象存储、沙箱和受限的 Docker 访问服务保持隔离。动态会话可能临时增加容器。详见[服务与数据](docs/OPERATIONS.md)。

## 常用命令

在当前开发站的 `sy-agent` 目录执行。修改 Frappe 的 Python 文件可能在进程重载时立即生效，修改模板、CSS 和独立静态文件也可能直接影响正在使用的页面。

| 命令 | 作用 |
| --- | --- |
| `./manage status` | 按组查看健康数量和异常。加 `--detail` 展开全部容器 |
| `./manage dev-on` | 开启 Frappe 开发模式，允许后台保存标准 DocType 到应用源码 |
| `./manage dev-off` | 关闭开发模式并恢复应用源码的只读挂载，保留已生成的代码与数据 |
| `./manage check` | 检查源码、DocType、受限文件、链接及离线业务测试 |
| `./manage build` | 校验源码、编译工作台和 KnowWork，检查部署参数并构建候选镜像，不切换服务 |
| `./manage new-app sy_quality --title 质量管理 --dry-run` | 临时生成示例代码，检查部署配置，退出时清除预览 |
| `./manage new-app sy_quality --title 质量管理` | 创建独立应用，备份数据库，更新挂载并安装到当前 Frappe 站点，会短暂重建服务 |
| `./manage frappe` | 核对所有应用挂载和安装清单，重新生成采购工作台脚本，重启后端、队列和定时任务，刷新站点缓存 |
| `./manage knowwork` | 构建采购助手页面与服务端镜像，切换现有网关、扩展服务和沙箱适配服务 |
| `./manage all` | 同时更新两个入口 |

`new-app` 会写入站点的应用安装信息。日常发布不自动迁移已有模型、发布 Skill、升级框架或向 GitHub 上传代码。改部署模板、路由、站点参数和表结构时按[构建说明](docs/BUILD.md)和[升级手册](docs/UPGRADE.md)分别核对。

## 数据保护

定时与异机传输默认关闭。`./manage backup-status` 查看开关、定时器和最近一次成功时间。`./manage backup --dry-run` 检查库、目录和服务依赖，不创建备份。手动执行 `./manage backup all` 会立即采集两个系统并短暂暂停 KnowWork 运行时。正式上线前请先阅读[备份、验证与恢复](docs/BACKUP.md)。

## 新建独立业务应用

开发模式下新增的应用自动获得本模块的 DocType 写入目录。以上命令中的 `sy_quality` 只是示例。选择一个未占用的英文包名，中文标题可选。首次创建用 `new-app`，之后直接维护 `apps/应用名/`，不用再运行创建命令。所有应用共用当前站点、登录、数据库和 Frappe 服务。新应用先生成标准代码骨架，具体表单、菜单、权限和助手工具按业务需求开发。

采购仍在 `apps/procurement/`，Python 包名为 `senyuan`。新增应用的目录与包名相同。详见[创建步骤和中断恢复](docs/BUILD.md#新建-frappe-应用)。

## 新同事从这里开始

| 想做什么 | 第一个文件 | 再看哪里 |
| --- | --- | --- |
| 看业务流程及分工 | 本页下面的架构图和调用链 | [开发指南](docs/DEVELOPMENT.md) |
| 查数据表、字段、关系 | [数据字典](docs/DATA_MODEL.md) | [标准模型目录](apps/procurement/senyuan/senyuan/doctype) |
| 改供应商推荐 | [sourcing.py](apps/procurement/senyuan/sourcing.py) 的 `candidates`、`bulk_vendor` 和 `verify` | [自动测试](tests/test_procurement.py) |
| 改上传模板、批量导入或拆单 | [服务实现](apps/procurement/senyuan/services) | [工作台表单](apps/procurement/senyuan/frontend/plans/import.js) 和 [对话卡片](extensions/knowwork/web/src/ProcurementCard.tsx) |
| 加物流单号或新字段 | [extra_fields.py](apps/procurement/senyuan/extra_fields.py) | [普通字段和标准字段的区别](docs/DEVELOPMENT.md) |
| 改智能助手 | [技能目录](skills) 与 [native.py](apps/procurement/senyuan/native.py) | [权限校验](apps/procurement/senyuan/native_auth.py) 和 [对话确认接口](apps/procurement/senyuan/dialog.py) |
| 准备开发环境 | [新服务器部署](docs/INSTALL.md)和[组装、构建与测试](docs/BUILD.md) | [环境配置样例](.env.example) |
| 评估升级或增加部门 | [架构评估与升级手册](docs/UPGRADE.md) | [KnowWork 基线](extensions/knowwork/upstream.lock.json) 和 [补丁目录](extensions/knowwork/patches) |

在仓库根目录执行以下离线检查。需要 Git 和 Python 3.12 或更高版本，运行采购应用另需适配 Frappe 的 Python 环境。

```bash
python3 -B scripts/check.py
python3 -B -m unittest discover -s tests -v
```

## 一、系统怎么分工

```mermaid
flowchart TB
    Buyer["采购员用 Frappe 账号登录"] --> Desk["中文工作台 /procurement"]
    Desk -->|列表、编辑、审核| API["Frappe 自定义应用 senyuan"]
    Desk -->|手工查询与预览| API
    Desk -->|成员登录票据、嵌入| KW["KnowWork 对话与附件"]
    KW -->|调用技能、模型推理| Model["外部模型服务"]
    KW -->|按成员身份调用业务工具| MCP["Frappe /api/v2/mcp"]
    MCP --> API
    KW --> Card["KnowWork 采购核对卡"]
    Card -->|跨窗口消息| Bridge["工作台消息桥"]
    Bridge -->|本人会话与确认| API
    API -->|正式采购记录、修改日志| SQL["MariaDB"]
    API -->|导入预览、确认票据、短期回执| Cache["Redis"]
    API --> File["Frappe 私有附件"]
    KW --> ChatStore["KnowWork 会话、对象存储与运行服务"]
```

- **Frappe** 管登录、角色、数据模型、采购校验、分配、状态和审计。实际站点安装 `frappe 16.66.0`、`senyuan 0.1.0`。从本地框架源码构建应用镜像和前端资源。`frappe/erpnext:v16.64.0` 提供 Bench、Python 和前端依赖，站点未安装 ERPNext 业务应用。详见[镜像来源](docs/BUILD.md#镜像来源)。
- **采购工作台** 使用 Frappe 网站模板和自写 JavaScript。`www/procurement.html` 加载 `icons.js`、`plan-batch.js` 和 `workbench.js`。从 [frontend/main.js](apps/procurement/senyuan/frontend/main.js) 开始读，修改模块后构建工作台脚本。Frappe Desk 的表单布局改动不会自动改写自定义页面。
- **KnowWork v0.1.9** 负责对话、历史、文件、模型调用、Skill 和 MCP 编排。采购卡片基于 KnowWork React 页面扩展。采购员通过嵌入成员通道进入，管理后台另走管理员 OAuth2。运行在本地的应用仍会向配置的外部模型发送推理请求，应单独核对对话、附件摘要和工具返回的范围。
- **共同边界** 是 Frappe 业务方法。工作台通过接口调用，对话由模型提供操作建议，用户在对话卡内完成最后确认。MCP 的 `call_method` 受白名单限制，新写的流程不会自动成为智能体工具。

### 对话中哪些由我们维护

普通嵌入地址沿用 KnowWork 的默认页。采购入口带 `sy=1`，由 [SyAssistant.tsx](extensions/knowwork/web/src/SyAssistant.tsx) 加载上游 `EmbeddedChat`。对话消息保存在 KnowWork。我们维护成员历史列表及查询接口、采购卡片、文件下载、回复导出和 Frappe 确认桥。`chat.top` 插槽提供任务入口，消息内的操作还需前端补丁。

[服务端扩展](extensions/knowwork/server/sy_kw) 使用 Python 包元数据注册。会话沙箱、插件试装使用 KnowWork 的 Docker 实现。[本机适配服务](docker/knowwork/guard.py) 按固定配置创建两类临时容器。它需要访问宿主 Docker 套接字，随版本升级单独检查。只在 KnowWork 后台试装插件不会改变上述页面或采购权限。

### 在对话里接着办理采购

看到“草稿已自动保存”后，可以刷新或从历史记录切换对话。原始 Excel 留在 KnowWork，返回时重新读取所选工作表，恢复编号、日期、出处和排除项。生成台账时重新获取计划、可分配余量和供应商候选，核对版本后恢复选择范围、供应商、拆分数量、关联和普通扩展字段。计划或余量变化会停止恢复，避免沿用过期分配。补充上传的附件需重选，人工确认需重新勾选。确认导入或生成后显示回执，结束核对后清除草稿内容。

- [会话桥](apps/procurement/senyuan/dialog.py) 只允许当前浏览器会话提交。由 [草稿服务](apps/procurement/senyuan/services/dialog_drafts.py) 绑定账号、对话和版本。写入草稿、预览与确认均锁定同一行检查版本，确认后在同一事务内写回执并更新版本。取消也保留新的版本号，旧页面无法复活记录。
- [同步逻辑](extensions/knowwork/web/src/useDraftSync.ts) 串行保存，标签页间仅通知变更。切回页面和定时检查会向服务端校验版本。出现冲突时旧页停止操作，点击“载入最新进度”查看最新结果。浏览器会话存储仅记录本标签页上次打开的会话编号，重新进入时用当前账号验证。
- 老站点首次更新到包含此模型的版本时，先在项目根目录检查 `./manage status`。已开开发模式的站点再执行一次 `./manage dev-on`，给新增模型目录配置开发权限。随后执行 `docker compose exec -T -u 1000 backend bench --site procurement.localhost reload-doc senyuan doctype sy_dialog_draft`，再执行 `./manage deploy`。新站安装应用时自动创建模型。更新前还没有保存到服务器的旧页面输入无法补回。

## 二、项目目录与数据结构

```text
compose.yaml  manage             统一编排和操作入口
.env.example                     新服务器环境变量模板
docker/dependencies.json         KnowWork 及配套工具的依赖镜像和摘要
scripts/installer.py             站点安装与原有部署保护
scripts/provision.py             工作区、渠道、登录、模型、工具和技能配置
scripts/images.py                KnowWork 源码构建和容器镜像映射
frameworks/versions.json         两个上游版本、提交号与下载校验值
frameworks/frappe/               Frappe 完整上游源码快照
frameworks/knowwork/             KnowWork 完整上游源码快照
config/project.example.json      可分享的配置模板
runtime/                         站点、私有配置、原包、缓存、证书和备份，Git 忽略
apps/apps.json                 应用目录与 Python 包名的对应关系
apps/procurement/
  pyproject.toml                 应用依赖和 Frappe 主版本范围
  senyuan.pth                    当前容器加载应用源码的路径
  senyuan/
    hooks.py                     安装角色、应用入口和请求校验
    senyuan/doctype/             9 个标准 DocType 的定义与控制器
    www/                         工作台页面、成员票据入口
    frontend/                    原生 JS 模块，主入口为 main.js
    public/                      样式、共享批量组件与工作台构建结果
    api.py  agent.py             保留原有接口路径、签名和方法限制
    services/                    导入、选择、分配、确认、台账、审计等 14 个模块
    settings.py                  从站点 private 读集成配置
    sourcing.py  lifecycle.py    推荐、状态、修改记录
  skills/sy-query/               旧版解析器读取的本地提示文件
extensions/knowwork/
  upstream.lock.json             版本、提交号和上游文件校验值
  patches/                       修改上游已有文件的两组差异
  web/                采购嵌入页、历史栏、任务卡、下载与导出
  server/             Python 扩展入口、历史查询、成员和 MCP 绑定
skills/                          KnowWork 使用的三份业务技能
docker/                          Frappe 与 KnowWork 部署模板
scripts/  tests/  docs/          源码组装、校验、测试、交接文档
```

**字段定义写在 DocType JSON 中。** 例如 [sy_ledger.json](apps/procurement/senyuan/senyuan/doctype/sy_ledger/sy_ledger.json) 定义采购台账。外层 `senyuan` 是 Python 应用包，内层 `senyuan` 是业务模块。`fields` 定义字段名、类型、标签和约束，`field_order` 定顺序，`autoname` 定编号，`permissions` 定权限。对应控制器 [sy_ledger.py](apps/procurement/senyuan/senyuan/doctype/sy_ledger/sy_ledger.py) 还检查台账写入入口、状态并禁止直接删除。

| 数据对象 | 在本系统中的含义和关联 |
| --- | --- |
| SY Plan | 一份计划，含编号、计划日期、原文件、工作表清单、导入信息。`items` 指向子表 |
| SY Plan Item | 一条原始需求。保留序号、品名、规格、编码、数量和供货时间。以子行 `name` 追踪分配 |
| SY Ledger | 一条采购执行记录。关联计划、供应商、合同和历史来源。支持手工记录、关联已有记录和一行拆多家 |
| SY Supplier / SY Contract | 供应商和合同。多条台账可以引用同一份合同，发票、到货、付款在台账中跟踪状态 |
| SY Ledger Change | 按字段保存更改前后值、操作人、原因和事件号。时间使用系统 `creation` |
| SY Archive | 保存历史 Excel 原表和原始行信息。归档后的业务记录仍在 SY Ledger |
| SY Assistant Turn | 兼容旧版采购对话。现行对话历史由 KnowWork 管理 |
| SY Dialog Draft | 每个采购账号、每个 KnowWork 对话一份当前核对进度，含版本和可恢复内容 |

当前应用有 9 个模型、93 个定义字段，包含 1 个子表。校对范围是字段名和字段类型。完整明细见[自动生成的数据字典](docs/DATA_MODEL.md)。

### 哪些由框架生成，哪些是我们写的

1. 在独立开发站开启开发模式，通过 Desk 新建**标准** DocType 时，Frappe 通常生成模型目录、`__init__.py`、同名 JSON、控制器 `.py`，视类型和版本还可能产生表单 `.js` 与 `test_*.py` 骨架。[Frappe 官方建模教程](https://docs.frappe.io/framework/user/en/tutorial/create-a-doctype)
2. 本项目交付的每个模型目录实际都有 `__init__.py`、`<名称>.json`、`<名称>.py`。已有记录能确认部分字段由历史脚本直接追加到 JSON。无法仅凭目录判断最初每个文件是否来自 Desk。用 `./manage status` 核对当前开发模式，具体步骤见[在后台创建标准 DocType](docs/BUILD.md#在后台创建标准-doctype)。
3. 安装应用或执行 `bench --site <测试站点> migrate` 时，框架把模型定义同步到站点元数据和 `tabSY …` 数据表。标准表单、ORM 和资源接口由框架按元数据与权限提供。迁移不会生成供应商推荐、对话卡、业务审批或自定义台账页。[Frappe 迁移说明](https://docs.frappe.io/framework/user/en/bench/reference/migrate)
4. 我们编写了业务方法、生命周期、页面、外部身份绑定、对话卡、Skill 和框架适配。`scripts/schema.py` 是本仓库的字典生成工具，只更新 Markdown，不改数据库。

## 三、沿一份计划读代码

在 KnowWork 中上传一批计划后，同一张卡依次显示两个确认点。首先核对识别结果并确认导入，随后自动匹配供应商并校验，采购员确认后才生成或关联台账。正常明细默认收起。中途结束第二步会保留已经导入的计划。开发入口见[采购任务卡维护说明](docs/DEVELOPMENT.md)。

1. **导入**。工作台 `uploadPlan` 或 KnowWork 附件进入 `inspect_plan → parse_worksheet`，每份工作簿选一张需求表，保留全部原件。每批最多 10 份，每份最大 10 MB。`check_import` 与 `batch_import` 检查重号和内容，用户确认后 `services.plan_import.save_plan → services.plans.make_plan → services.documents.attach`。
2. **选明细和供应商**。`api.recommend_suppliers → sourcing.candidates` 返回候选、疑似重复、冲突及 `bulkVendor`。缺编码可按品名与规格匹配，缺规格可按品名与编码匹配。历史依据有效、供应商唯一且无冲突时可以一键采用。原始行保持独立。
3. **生成台账**。`services.ledger.generate` 核对剩余量和拆分，`sourcing.verify` 再查候选和已有台账。确认后创建台账或补充原记录的计划关联。`lifecycle.save` 计算状态并写变更记录。导入计划与生成台账分两次确认。
4. **持续跟踪**。`api.change` 修改预计供货、到货、付款、发票等。到货、付款、结票全部完成后进入待审核，审核通过才归档。批量审核由 `batch_archive.archive_group` 处理。历史截止日归档是一次性迁移特例。

## 四、准备新增功能或升级

新增普通字段先看 `extra_fields.schema`。新增采购规则先改共用业务方法和测试。新增对话能力再检查 `native.py`、`native_auth.METHODS`、技能以及是否需要卡片确认。新增部门可复用登录、对话与基础资料，业务模型、角色、接口和审计需独立设计。

**目前不能承诺两个框架都能无感升级。** Frappe 有独立应用边界，仍依赖会话、MCP、容器路径等细节。KnowWork 保留两处补丁。`MessageList.tsx` 让消息显示操作按钮和核对卡，`attachments/types.py` 接受旧版 Excel 附件。原生附件处理依赖已启用的会话沙箱。优先按[升级手册](docs/UPGRADE.md)在隔离环境验证，再安排切换。
