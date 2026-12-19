# 新服务器部署

[项目首页](../README.md) · [配置与验收清单](ACCEPTANCE.md) · [已有站点维护](OPERATIONS.md) · [备份与恢复](BACKUP.md)

## 先选场景

| 目标 | 操作 | 结果 |
|---|---|---|
| 新建一套空白系统 | 克隆仓库，填写项目根目录的 `.env`，执行 `./manage up` | 生成站点、工作区、登录关系、MCP 和三个采购技能 |
| 启动或重启已有系统 | 在原项目根目录执行 `./manage up` | 复用现有凭据、挂载、数据卷和应用，不重置管理员密码 |
| 把已有业务搬到新机器 | 先按[恢复手册](BACKUP.md)准备同版本代码和经校验的备份，在隔离目录恢复 | 需要恢复两端数据库、站点文件、对象存储、SSO 材料和密钥，另核对新地址及回调 |

Git 仓库不保存真实用户、采购资料和会话。新机器仅凭 Git 和环境文件只能创建空白站点。请勿先在恢复目标上初始化同名空库，也不要把原站 `runtime` 提交到仓库。

## 准备主机

当前模板面向可控内网中的单台 Linux x86_64 服务器。使用 rootful Docker 和有权管理本机 Docker、文件属主及权限的 root 账号。开发机验证使用 Docker Compose v5.0.1，需要支持 `include`、`!override`、`--wait`。准备 Git、Bash、Python 3.12 或更高版本、curl、OpenSSL、系统 CA 证书。建议安装 iproute2 便于检查路由，开发模式需要 ACL 工具。主机缺少 PyYAML 时启动器会校验下载并装入 `runtime/python`。前端构建工具在容器内运行。

首次部署需能访问 GitHub 源码归档、npm、必要时的 PyPI 和[依赖镜像库](../docker/dependencies.json)。代理由运维按主机配置。`SY_PROXY` 供源码下载、安装前端依赖和服务出站使用。Docker 拉镜像单独使用 Docker 守护进程的代理与仓库登录配置。若镜像库不可达，须先解决网络、鉴权或预载锁定摘要的依赖。

## 一次启动

以下示例假定目标仓库已有经审阅的版本。`REPOSITORY_URL` 取实际可读仓库地址。保留 `.git` 目录，构建程序使用 Git 枚举交付文件。

```bash
git clone "$REPOSITORY_URL" sy-agent
cd sy-agent
install -m 600 .env.example .env
vi .env
./manage up
```

仅在全新的目录创建 `.env`。按[环境变量样例](../.env.example)逐行填写，不能使用 shell 表达式或行尾注释。

| 字段 | 取值 |
|---|---|
| `SY_SERVER_IP` | 必填，服务器实际持有的内网 IPv4。两个入口使用同一地址 |
| `SY_CLIENT_IP` | 必填，允许访问的客户端 IPv4。存在 NAT 时使用服务端实际看到的来源地址 |
| `KNOWWORK_ADMIN_EMAIL` | 必填，KnowWork 初始管理员邮箱 |
| `DEEPSEEK_API_KEY`、`SY_MODEL` | 需使用模型时填写有效密钥和账号有权调用的模型名。密钥留空时跳过外部模型注册，后续可在管理后台配置 |
| `FRAPPE_ADMIN_PASSWORD`、`KNOWWORK_ADMIN_PASSWORD` | 可留空由系统随机生成。自行指定时各用独立的 14 至 96 位强密码 |
| `SY_FRAPPE_PORT`、`SY_KNOWWORK_PORT` | 默认 `18384` 和 `18385`。需未占用且不同，KnowWork 还使用同端口的宿主机回环入口 |
| `SY_PROXY` | 可空，或使用无账号密码的 HTTP(S) 代理地址 |
| `SY_PROJECT`、`SY_HOST_SUBNET` | 默认项目名 `sy-agent`。可选未占用的私有 IPv4 /24 作为内部主机链路，留空自动选取 |

启动器只在第一次安装时读取这些值来创建站点。已有站点的真实配置保存在 `runtime/` 下。后续编辑根目录 `.env` 不会自动轮换密码、重置模型、切换入口或迁移站点。生产部署前应另行配置加密访问和防火墙，当前模板的两个用户入口使用内网 HTTP。

## 启动时做了什么

1. [启动器](../scripts/installer.py)校验参数、检查同名实例和网络，写入 `runtime/instance.json`。检测到无记录的旧站点时停止，以免把旧站当空站重建。
2. [源码校验](../scripts/upstream.py)按[版本锁](../frameworks/versions.json)取得两个上游快照，校验归档、文件内容和权限。原始树在 `frameworks/frappe`、`frameworks/knowwork`，升级时维护锁文件和独立扩展。
3. [镜像构建](../scripts/images.py)生成 Frappe、KnowWork 服务端、运行宿主和网页网关。开发应用从 `apps/` 挂载，前端从源码编译。构建上下文不包含站点及凭据目录。依赖镜像和 Docker 构建缓存可以复用。
4. 创建站点、专用网络、数据卷、随机凭据和内部认证证书。安装 `frappe` 和[应用清单](../apps/apps.json)中的应用。中文、人民币、上海时区，新站默认关闭开发模式。
5. [工作区初始化](../scripts/provision.py)通过本机管理接口配置成员渠道、Frappe 管理员单点登录、按成员授权的采购 MCP，以及查询、导入、生成台账三个 Skill。工作台和会话调用同一套采购服务。新站不导入历史业务数据。
6. 等待服务健康并标记安装完成。日常启动会检查现有站点及挂载。已有站点上的代码发布、模型迁移、技能更新、备份计划分别管理，见[构建手册](BUILD.md)。

## 登录与验收

- 从允许访问的客户端进入 `http://<服务器地址>:18384/procurement`。使用 `Administrator` 登录。初始口令只在主机私有文件 `runtime/frappe/secrets/administrator` 中读取。开通后妥善保管并轮换凭据。
- 进入“智能助手”，使用管理员的“管理后台”入口验证单点登录。KnowWork 初始化账号保存在 `runtime/knowwork/admin.json`。采购人员通过工作台使用助手。不要在工单或截图中附带认证文件、渠道密钥或登录跳转参数。
- 执行 `./manage status`，应看到 4 个 Frappe、8 个 KnowWork 常驻服务健康，初始化任务正常结束。执行 `./manage up` 再次检查没有重复初始化。`./manage backup --dry-run` 仅验证备份前置条件。继续按[验收清单](ACCEPTANCE.md)核对权限和模拟业务。
- 首装中断后保留原目录、配置和数据卷，修复具体错误后在原目录重试。若发现站点半初始化、凭据冲突、源文件有改动或卷归属异常，先查日志和备份。不要使用清卷、删掉实例标记或强制建站来跳过检查。`runtime/site-error.log` 和服务日志只限授权人员查看。
