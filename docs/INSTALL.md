# 从空白主机安装森远采购系统

[项目首页](../README.md) · [配置与验收清单](ACCEPTANCE.md) · [已有站点维护](OPERATIONS.md) · [备份与恢复](BACKUP.md)

首次安装会创建空白采购站点。要搬迁已有账号、采购记录、附件和对话，先按备份恢复方案准备隔离目标。不要先初始化同名空库。

## 主机准备

- 使用 Linux x86_64、systemd、常规 rootful Docker 和支持 include、--wait 的 Docker Compose 插件。以 root 执行。项目路径使用英文、数字、点、下划线或短横线。确保容器用户可读取 apps 和 docker 下的源码及脚本，建议使用常规 Git 检出权限。
- 安装 Git、Bash、curl、OpenSSL、系统 CA、Python 3.12 及以上，确保 python3 和 /usr/bin/python3 均可导入 requests。缺少 PyYAML 时启动器会按校验值下载到 runtime/python。开发模式还需 ACL 工具。
- Docker 守护进程须能拉取锁定的基础镜像。主机及构建环境须能访问 GitHub、npm、Go、Rust、Debian 和模型服务。SY_PROXY 用于下载、构建及模型访问。Docker 守护进程的拉取代理需在宿主机单独配置。
- 首次编译会使用多个 CPU 核及数 GB 临时缓存。确认内网地址、两个端口及磁盘余量。默认使用内网 HTTP，涉及真实资料前先落实 HTTPS、访问范围、模型外发审批和备份。

## 一次启动

在包含本次代码的项目根目录执行。不要复制原站 runtime、数据库、站点配置、管理员密码或令牌。

```bash
cp .env.example .env
chmod 600 .env
vi .env
./manage up
```

| 配置 | 填写方法 |
|---|---|
| SY_SERVER_IP、SY_CLIENT_IP | 主机内网 IPv4 和允许访问采购工作台的客户端 IPv4。不要填写 URL。主机自身也可访问。 |
| SY_FRAPPE_PORT、SY_WEKNORA_PORT | 默认 18384、18386。两者均应空闲并对授权终端可达。 |
| SY_PROJECT | 默认 sy-agent。多实例同机需更换项目名、目录和端口。 |
| WEKNORA_ADMIN_EMAIL | 独立 Owner 专用邮箱，须与 Frappe Administrator 和所有员工邮箱不同。日常管理从 Frappe 桌面进入。 |
| FRAPPE_ADMIN_PASSWORD、WEKNORA_ADMIN_PASSWORD | 建议留空，生成后分别保存在 runtime/frappe/secrets/administrator 和 runtime/weknora/admin/login.txt。 |
| DEEPSEEK_API_KEY、SILICONFLOW_API_KEY | 两个服务各自的密钥。首装默认 `SY_MODEL=auto`，沿用[采购快照](../agents/procurement/agent.json)里的 DeepSeek 模型名，显式填写则覆盖首装模型名。向量模型为 BAAI/bge-m3，1024 维。 |
| SY_PROXY | 可选的无认证 HTTP 或 HTTPS 代理。内网登录与业务接口直接连接。 |

## 首装执行顺序

部署输入为根目录 .env。config/project.example.json 展示非敏感字段，其中 assistant 为已停用的旧助手开关。当前页面读取站点 sy_weknora_origin，首装会自动写入。

1. 检查项目名、地址、端口和既有容器、网络、卷。生成独立实例标识。按 [版本锁](../frameworks/versions.json) 下载和逐文件校验两套框架源码，编译工作台、WeKnora 服务端、文档解析、前端和 Frappe 镜像。可复用本机的匹配镜像与依赖缓存。
2. 根据 apps/apps.json 生成应用挂载，创建 MariaDB、Redis、站点、中文设置、采购角色和注册的应用。开发模式默认关闭。仅生成备份配置，定时和异机备份均关闭。
3. 创建 Frappe 登录和个人 MCP 两个授权客户端，分开生成凭据与回调地址。先在 Docker 内网初始化 WeKnora 管理员和工作区，再关闭公开注册，切换到按角色分配工作区，开放网页端口。当前角色文件对应全新实例的首个工作区 10000，标识不符会停止安装。
4. 注册两个模型、个人 OAuth 采购工具、附件与审批只读视图。通过 Frappe 管理员登录回调验证授权和工具发现。配置查询及两个预览工具，计划导入与台账生成分别要求一次人工批准。向断网沙箱安装 sy-query、sy-import、sy-generate，创建森远采购助手并写入嵌入入口。
5. 创建项目专属的成员同步服务、文件监听和五分钟补查定时器。检查服务后将 runtime/instance.json 标记为已初始化。再次运行保留账号、密码、模型及数据。修改根目录 .env 不会自动轮换已有凭据或迁移站点。

## 验收及恢复

```bash
./manage status --detail
./manage check
./manage backup all --dry-run
./manage up
```

应显示 Frappe 4/4 和 WeKnora 7/7。两个入口使用同一主机、同一协议和各自的端口，浏览器必须可以访问两端。

1. 以 Administrator 登录 `http://<服务器地址>:<采购端口>/desk`，点击「智能体管理」，确认免二次输入密码即可看到「森远采购助手」。退出工作台，核对管理页失效。
2. 为单独的系统用户授予「森远采购员」，确认同步为 Viewer，采购助手能打开，直接访问管理页被拒绝。只授予「森远智能体管理员」的账号可以管理工作区，无采购权限。详见[角色表](../README.md#登录和授权)。
3. 用模拟资料按[助手说明](WEKNORA.md)复测两次确认。模型注册成功与外部额度、推理可用性需分别核对。

失败先检查步骤、网络与 runtime/site-error.log。用相同项目名、地址和目录再次运行 ./manage up。禁止删除实例文件绕过校验，禁止用强制建站覆盖数据库。缺失持久卷或密钥请恢复备份。日志及运行目录可能包含敏感信息，不要发到公开仓库。
