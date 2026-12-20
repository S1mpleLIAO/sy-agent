# 森远采购系统

工作台由 Frappe 16.66.0 承载，智能助手使用 WeKnora 0.9.1 原生对话。采购员从左侧进入全屏，或从顶部打开侧栏。首次打开时自动完成个人登录和采购工具授权。流程与排障见[助手运维说明](docs/WEKNORA.md)。

## 新服务器部署

准备 Linux x86_64、Docker Compose、systemd 和 Python 环境后，在项目根目录复制 `.env.example` 为 `.env`，填写主机与客户端地址、WeKnora 管理邮箱、DeepSeek 和硅基流动密钥，按需配置代理。执行 `./manage up`。详见[首次部署说明](docs/INSTALL.md)。

首次执行会校验并编译两个框架、创建中文采购站点、配置 WeKnora 工作区、单点登录、个人 MCP、两个模型、三个技能和两次人工审批，安装成员同步服务。新站开发模式与正式备份默认关闭。

## 已有站点的启动与维护

在项目根目录运行以下命令。

```sh
./manage up
./manage status --detail
```

入口统一管理两个 Compose 项目，保留原有的数据库、附件卷和网络标识。Frappe 有 4 个常驻服务，WeKnora 有 7 个，技能执行时可以产生临时沙箱。单独执行根目录的 Docker Compose 只会操作 Frappe。KnowWork 已停用。其旧源码、配置、数据库和备份读取逻辑仅供回退，旧会话不会自动出现在新助手中。

| 命令 | 用途 |
| --- | --- |
| `./manage up` | 先启动 Frappe，再检查助手镜像和站点配置、启动 WeKnora、校验并补齐采购成员 |
| `./manage stop` | 先停助手再停 Frappe，保留持久卷 |
| `./manage restart weknora` | 仅重启助手服务，也可选 frappe 或 all |
| `./manage logs weknora` | 查看助手日志，追加 -f 持续查看。日志可能包含敏感信息 |
| `./manage check` | 检查候选文件、数据字典及单元测试 |
| `./manage sources` | 补全并校验两套上游源码 |
| `./manage build-weknora` | 重新编译助手镜像，不切换运行中的容器 |
| `./manage weknora` | 测试、构建并重建助手应用服务，保留数据库 |
| `./manage frappe` | 编译工作台并重新加载采购应用 |
| `./manage deploy` | 校验并部署两侧应用 |
| `./manage dev-on`、`./manage dev-off` | 切换 Frappe 开发模式 |

## 源码和镜像

[版本锁](frameworks/versions.json)指定仓库、提交和源码包校验值。上游目录与现场运行配置由 Git 忽略。修改业务请编辑 apps 和 extensions 下的源文件。运行目录中的部署副本可能在重新发布时被覆盖。

- `frameworks/frappe/` 和 `frameworks/weknora/` 存放源码。Frappe 镜像由 scripts/upstream.py 构建。ERPNext 基础镜像提供运行环境，采购业务在自己的 Frappe 应用中。
- `docker/weknora/` 的构建脚本使用 Rust 编译 AnyDoc，Go 编译服务端，Node 编译原生前端。文档解析服务复制同一版本的 Python 代码并校验导入。三个镜像复用锁定的官方运行层和第三方依赖。数据库、Redis、技能沙箱基础镜像继续使用预构建版本。
- `scripts/wk_stack.py` 负责缺失镜像构建、渲染扩展、启动和成员同步。首次构建需要网络及足够磁盘空间。开发机通过 runtime/proxy.sh 设置构建代理。
- `extensions/weknora/` 含连接器、技能、成员同步和嵌入资源。技能目录变化后，要在 WeKnora 重新导入并更新已安装的技能快照。模型、助手、历史消息与个人授权由站点保存。
- `runtime/weknora/` 存放独立 Compose 配置、密钥、部署副本和编译缓存。开发机原 WeKnora 路径作为兼容链接保留。请勿提交此目录。

## 迁移与备份

新服务器只用代码和环境文件可以建立空白系统。迁移旧站需要另行恢复两端数据库、附件、密钥、身份映射及配置。已有实例再次启动时复用原站，不能用首装命令重置管理员密码。

运行 `./manage backup all --dry-run` 检查前置条件。使用 `./manage backup weknora` 手动备份助手，或用 `./manage backup all` 同时备份采购和助手。使用 `./manage restore-test 备份编号 --database` 在隔离容器中检验数据库。恢复演练不会覆盖在线数据。归档中包含私密配置，需限制读取和传输。正式定时与异机备份默认关闭，备份内容与保留策略见 scripts/backup_ops.py 和 scripts/backup_store.py。

## 新建独立业务应用

用 `./manage new-app sy_quality --title 质量管理 --dry-run` 检查应用脚手架。正式创建去掉 --dry-run。开发模式下在 Desk 新建标准 DocType 时，对应模块写回 apps 目录。业务工作台、审批及 MCP 仍需单独开发和测试。

## 新同事从这里开始

采购代码在 `apps/procurement/senyuan/`。入口是 www/procurement.py、www/procurement.html 及 frontend/main.js。开发修改 frontend 源文件，发布时生成 public/workbench.js。采购计划和台账共用 services 里的业务校验。weknora.py 处理个人 OAuth 和预览确认，wk_membership.py 负责用户事件。助手不直接写采购数据库。

## 数据结构

**字段定义写在 DocType JSON 中。** 例如 [sy_ledger.json](apps/procurement/senyuan/senyuan/doctype/sy_ledger/sy_ledger.json) 定义采购台账。外层 `senyuan` 是 Python 应用包，内层 `senyuan` 是业务模块。`fields` 定义字段名、类型、标签和约束，`field_order` 定顺序，`autoname` 定编号，`permissions` 定权限。对应控制器 [sy_ledger.py](apps/procurement/senyuan/senyuan/doctype/sy_ledger/sy_ledger.py) 还检查台账写入入口、状态并禁止直接删除。

| 数据对象 | 在本系统中的含义和关联 |
| --- | --- |
| SY Plan | 一份计划，含编号、计划日期、原文件、工作表清单、导入信息。`items` 指向子表 |
| SY Plan Item | 一条原始需求。保留序号、品名、规格、编码、数量和供货时间。以子行 `name` 追踪分配 |
| SY Ledger | 一条采购执行记录。关联计划、供应商、合同和历史来源。支持手工记录、关联已有记录和一行拆多家 |
| SY Supplier / SY Contract | 供应商和合同。多条台账可以引用同一份合同，发票、到货、付款在台账中跟踪状态 |
| SY Ledger Change | 按字段保存更改前后值、操作人、原因和事件号。时间使用系统 `creation` |
| SY Archive | 保存历史 Excel 原表和原始行信息。归档后的业务记录仍在 SY Ledger |
| SY Assistant Turn | 兼容旧版采购对话。现行对话历史由 WeKnora 管理 |
| SY Dialog Draft | 旧对话卡核对进度，保留用于兼容历史数据 |

当前应用有 9 个模型、93 个定义字段，包含 1 个子表。校对范围是字段名和字段类型。完整明细见[自动生成的数据字典](docs/DATA_MODEL.md)。

### 哪些由框架生成，哪些是我们写的

1. 在独立开发站开启开发模式，通过 Desk 新建**标准** DocType 时，Frappe 通常生成模型目录、`__init__.py`、同名 JSON、控制器 `.py`，视类型和版本还可能产生表单 `.js` 与 `test_*.py` 骨架。[Frappe 官方建模教程](https://docs.frappe.io/framework/user/en/tutorial/create-a-doctype)
2. 本项目交付的每个模型目录实际都有 `__init__.py`、`<名称>.json`、`<名称>.py`。已有记录能确认部分字段由历史脚本直接追加到 JSON。无法仅凭目录判断最初每个文件是否来自 Desk。用 `./manage status` 核对当前开发模式，具体步骤见[在后台创建标准 DocType](docs/BUILD.md#在后台创建标准-doctype)。
3. 安装应用或执行 `bench --site <测试站点> migrate` 时，框架把模型定义同步到站点元数据和 `tabSY …` 数据表。标准表单、ORM 和资源接口由框架按元数据与权限提供。迁移不会生成供应商推荐、对话卡、业务审批或自定义台账页。[Frappe 迁移说明](https://docs.frappe.io/framework/user/en/bench/reference/migrate)
4. 我们编写了业务方法、生命周期、页面、外部身份绑定、对话卡、Skill 和框架适配。`scripts/schema.py` 是本仓库的字典生成工具，只更新 Markdown，不改数据库。

## 沿一份计划读代码

1. **导入**。工作台 `uploadPlan` 或 WeKnora 附件进入 `inspect_plan → parse_worksheet`，每份工作簿选一张需求表，保留全部原件。每批最多 10 份，每份最大 10 MB。`check_import` 与 `batch_import` 检查重号和内容，用户确认后 `services.plan_import.save_plan → services.plans.make_plan → services.documents.attach`。
2. **选明细和供应商**。`api.recommend_suppliers → sourcing.candidates` 返回候选、疑似重复、冲突及 `bulkVendor`。缺编码可按品名与规格匹配，缺规格可按品名与编码匹配。历史依据有效、供应商唯一且无冲突时可以一键采用。原始行保持独立。
3. **生成台账**。`services.ledger.generate` 核对剩余量和拆分，`sourcing.verify` 再查候选和已有台账。确认后创建台账或补充原记录的计划关联。`lifecycle.save` 计算状态并写变更记录。导入计划与生成台账分两次确认。
4. **持续跟踪**。`api.change` 修改预计供货、到货、付款、发票等。到货、付款、结票全部完成后进入待审核，审核通过才归档。批量审核由 `batch_archive.archive_group` 处理。历史截止日归档是一次性迁移特例。
