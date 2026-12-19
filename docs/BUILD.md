# 源码组装、构建与测试

[首页](../README.md) · [开发指南](DEVELOPMENT.md) · [升级手册](UPGRADE.md)

## 镜像来源

从空白服务器开始请阅读[首次部署说明](INSTALL.md)。两个框架的上游版本由[版本锁](../frameworks/versions.json)固定。Git 保存自研代码、模板、锁和补丁，首次运行按提交号恢复两棵完整框架源码。当前构建复用带依赖的基础镜像，应用代码从本机核验过的源码进入镜像。

| 运行角色 | 构建方式 |
|---|---|
| Frappe 的 backend、frontend | [Dockerfile](../docker/frappe/Dockerfile)对比上游依赖文件，保留构建所需的 node_modules，替换框架目录，移除 ERPNext 应用目录，用 `bench build --app frappe --production --force` 重新编译资源。采购及后续独立应用由宿主机 `apps/` 挂载 |
| KnowWork 的 api、worker、model-gateway、bootstrap、sy-engine | [服务端镜像](../docker/knowwork/server.Dockerfile)替换完整 Python 服务包，装入森远扩展和入口信息。只有需要采购扩展的进程设置扩展加载路径 |
| KnowWork 的 runtime-host | [运行宿主镜像](../docker/knowwork/host.Dockerfile)使用源码中的插件、profile、部署补丁和入口脚本。复用镜像内的 Node 与 Harness 运行依赖 |
| KnowWork 的 gateway | [网页镜像](../docker/knowwork/web.Dockerfile)打包本地编译的主站、采购嵌入页和组件，运行时挂载路由与认证证书 |
| 数据库、缓存、对象存储、通用沙箱 | 继续使用按摘要锁定的依赖镜像。依赖见 [Frappe 模板](../docker/frappe/compose.yaml.in)和[依赖清单](../docker/dependencies.json) |

**ERPNext 基础镜像的作用。** 本版本从镜像站取得上游 `frappe/erpnext:v16.64.0`，复用其中的 Bench、Python 虚拟环境、Node 依赖、浏览器和系统库。基础镜像的版本标签与 `frappe` 的框架版本分开管理。当前框架版本为 `16.66.0`。实际安装的应用可在站点执行 `bench --site procurement.localhost list-apps` 核对。基础镜像仍占用底层缓存空间。升级时须复核 Python、Node 和依赖锁的兼容性。

`runtime/images.json` 记录 KnowWork 的实际制品，Frappe 镜像名由 [topology.py](../scripts/topology.py) 与锁文件决定。核对运行容器时查看 `.Config.Image` 及标签 `org.opencontainers.image.revision`。公开日志中避免输出完整 `docker inspect` 或未经处理的 Compose 配置。

## 已有开发站

日常从项目根目录执行[常用命令](../README.md)。统一的 `sy-agent` 项目通过 `./manage up` 启动。Compose 引用私有参数和现有外部网络、数据卷，细节见[运行手册](OPERATIONS.md)。

站点的 `runtime/knowwork/src/deploy` 保留实际编排参数和 PostgreSQL 初始化文件。网页制品打入网关镜像，`runtime/knowwork/cache` 存放依赖缓存。公开的框架源码放在 `frameworks`，业务代码放在 `apps` 和 `extensions`。

- 修改工作台从 `frontend/main.js` 和各模块入手，`public/workbench.js` 由编译器覆盖。浏览器缓存需要刷新时一并更新页面所引用的资源版本。
- 修改 KnowWork 先检查 Web 扩展、Python 扩展和业务 Skill。修改上游文件只维护两个补丁及其基线。`./manage build` 可在切换前检查兼容性，不会替换运行中的容器。
- 站点参数变化需用下面的组装步骤生成并核对配置。日常发布命令在检测到配置差异时停止，避免用模板覆盖现有站点配置。变更路由模板或其他文件挂载后要重新创建对应容器。
- `./manage frappe` 仅用于现有业务代码和网页。标准 DocType 变化还需要备份、核对迁移并执行对应的 `bench migrate`。`./manage knowwork` 不会自动发布后台的 Skill。
- 更新前保存当前工作树变更。现有开发站直接挂载 Frappe 业务应用代码，网页与助手切换分别执行。新版本异常时应按[升级手册](UPGRADE.md)恢复相应版本的源码及配置。

## 在后台创建标准 DocType

在 `sy-agent` 执行 `./manage status` 核对模式。开发站使用 `./manage dev-on`，生产站保持 `./manage dev-off`。实际切换会短暂重建 Frappe 后端并刷新缓存，已经打开的后台页面需要刷新。重复执行同一命令会复核挂载及权限。

1. 以 `Administrator` 登录 Frappe Desk，打开 `/desk/doctype`，点击新建。给模型取唯一名称，选择所属模块。采购应用选 `Senyuan`，其他应用查看相应包内的 `modules.txt`。保持 `Custom?（自定义）` 未勾选。
2. 点击“创建并继续”。普通标准 DocType 会生成 `__init__.py`、模型 JSON、Python 控制器、表单 JS 和测试骨架。子表生成的文件种类会有所不同。
3. 在表单设计器中配置字段并保存。站点数据库与同一份模型 JSON 都会更新。已有控制器中的业务逻辑仍由开发人员维护。`Custom?` 和 `Customize Form` 的自定义字段不走这个流程。
4. 在 `apps/<应用目录>/<包名>/<模块目录>/doctype/<模型目录>/` 核对生成文件。采购应用的路径是 `apps/procurement/senyuan/senyuan/doctype/`。用 `git status --short --untracked-files=all` 检查新增文件。若修改了采购标准模型，先执行 `python3 -B scripts/schema.py` 更新采购数据字典，再执行 `./manage check`。这一步只维护文档，模型文件无需手工同步。
5. 关闭开发模式会收回容器对应用的写权限，保留已经生成的文件及站点变更。发布到另一站点时仍需备份和审核迁移。后台修改模型不会自动开发采购工作台页面或智能体工具。

[模式切换脚本](../scripts/dev_mode.py)使用站点的 `developer_mode` 开关和应用清单生成仅后端可写的挂载，按需使用主机的 `setfacl` 给后端用户分配目录及模型文件权限。授权记录保存在运行目录 `runtime/frappe/state/doctype-access.json`。关闭时只撤销由工具添加且仍匹配的权限。出现配置差异先核对现场文件。切换失败时程序尝试还原原配置和权限。

## 新建 Frappe 应用

在现有服务器的 `sy-agent` 根目录执行。示例用于说明命令，正式创建前将 `sy_quality` 和中文名替换为实际需求。请在服务可以短暂重建时执行第二条命令。

```bash
./manage new-app sy_quality --title 质量管理 --dry-run
./manage new-app sy_quality --title 质量管理
```

应用包名用 2 至 64 位小写英文、数字和单下划线，以英文开头，推荐统一用 `sy_` 前缀。`--title` 设置 `hooks.py` 中的应用显示名。模块名由英文包名生成，因此中文标题不影响 Python 导入。预览会在离线临时容器生成应用，再校验 Compose 配置，不会注册应用、改数据库或重启业务服务。

### 正式创建时发生的操作

1. [命令入口](../scripts/manage.py)与日常发布使用同一把锁。[创建程序](../scripts/new_app.py)核对应用名、现有配置与已安装应用，使用当前后端镜像内 Frappe 原生的 `bench make-app` 生成代码，跳过嵌套 Git 初始化。
2. 站点数据库备份成功后，源码进入 `apps/sy_quality/`，包括 `pyproject.toml`、`sy_quality.pth` 和应用包里的 `hooks.py`、`modules.txt`、`public/` 及模块目录。`.gitignore` 放行新目录，原有凭据和数据排除规则继续生效。命令不提交 Git。
3. [应用清单](../apps/apps.json)的键是仓库内的目录名，值是 Bench 应用名。采购保留 `procurement → senyuan`。其他新应用如 `sy_quality → sy_quality`。[挂载程序](../scripts/app_registry.py)将清单代入 [Compose 模板](../docker/frappe/compose.yaml.in)。不要手工维护运行时 Compose 中的应用列表。
4. 两个应用容器都以只读方式挂载应用根目录、Python 搜索路径文件和静态资源。开发模式下，后端额外挂载每个模块的可写 `doctype/` 子目录。部署重新创建这两个应用容器，再核对实际挂载与 Python 导入路径。沿用原数据库、Redis 和 KnowWork，不新增端口。
5. 程序更新外层 `runtime/frappe/state/sites/apps.txt`，在现有 `procurement.localhost` 执行 `install-app`，清理缓存并核对安装清单。该流程新建的是同一站点中的独立应用，账号和数据库由站点管理。业务角色、数据可见范围、DocType、菜单和 KnowWork 工具需单独设计。

`new-app` 使用[站点备份脚本](../scripts/site_backup.py)调用 Frappe 的 `BackupGenerator`，将数据库和站点配置写入当前站点的备份目录，遇到重名文件会停止。该步骤不执行历史备份清理。常规 `bench backup` 和计划任务仍使用 Frappe 自身的保留规则。需要长期保留的恢复点请放到站点备份目录之外。

### 日常修改和中断恢复

- 以后修改 `apps/sy_quality/` 的普通业务代码，运行 `./manage check` 和 `./manage frappe`。`public/` 下的文件从 `/assets/sy_quality/` 访问。当前打包脚本专门编译采购工作台，新应用若需要独立前端构建或额外 Python 依赖，需要补充相应构建步骤。
- 创建或修改标准模型请参见[后台建模流程](#在后台创建标准-doctype)。站点后台创建的自定义表和字段不会自动变成仓库文件。涉及已有模型结构的变更，先备份并审核，再按迁移流程执行 `bench migrate`。
- 发现重名、已有目录、配置偏差、备份失败时会停止。挂载或校验失败且尚未写入安装信息时，程序会尝试恢复原配置及服务。若恢复也失败，先核对 `./manage status` 与日志，保留现场文件。
- 若安装已经开始且程序提示保留代码和挂载，排除报错后执行 `./manage new-app sy_quality --resume`。恢复使用已登记的源码，已安装的应用跳过安装步骤。不要手动删除目录、重复执行首次创建或直接卸载。若站点数据需要恢复，请参考[升级手册](UPGRADE.md)。

以下为新环境的离线还原说明。日常开发无需再建一套目录或部署。

## 交接边界

源码目录是独立 Git 工作树。上游 KnowWork 保留锁文件、差异、新增源码和许可文本。请保留上游 [LICENSE](../extensions/knowwork/LICENSE) 与 [NOTICE](../extensions/knowwork/NOTICE)。采购应用本身的许可标记在 [hooks.py](../apps/procurement/senyuan/hooks.py)。公开发布前应确认公司对自研代码、标识、第三方组件和部署信息的发布范围。

未包含运行站点、数据库、办公文件、旧原型、密钥、证书、聊天历史、初始账号、原始整包、KnowWork 编译产物和历史一次性迁移工具。`./manage up` 在新服务器上准备依赖和初始站点，原有数据需要通过备份恢复。

## 1. 离线组装

使用 Python 3.12 或更高版本、PyYAML 和 Git。准备锁文件指定提交的原始 tar.gz。下列命令在仓库根目录执行。`OUT` 指向仓库以外、尚未创建的目录。`ARCHIVE` 指向原始归档。默认示例使用文档保留地址，仅供离线测试。

```bash
./manage sources
python3 -B scripts/check.py
python3 -B -m unittest discover -s tests -v
python3 -B scripts/assemble.py --archive "$ARCHIVE" --out "$OUT"
```

如需另一台主机的配置，把 [config/project.example.json](../config/project.example.json) 复制到仓库外，追加参数 `--config "$CONFIG"`。此模板支持同一内网 IPv4、两个 HTTP 端口。填写允许访问的客户端、渠道、工作区、MCP 服务、OAuth 客户端及回调。保持 `sandbox_internet=false`。启用原生附件处理时保留 `sandbox=true`。插件试装模式有 `docker` 和 `off`。代理脚本 `proxy_env` 由部署者按需加载，组装器不执行脚本。需要代理时在组装和 Compose 操作前导出 `SY_HTTPS_PROXY`，使用无认证信息的代理 URL。

## 2. 构建

在已部署目录使用 `./manage build` 编译工作台、KnowWork 网页和服务端候选制品，核对站点参数，保留当前运行版本。`./manage build-frappe` 重建框架与资源，随后运行 `./manage up` 使用重建后的 Frappe 镜像。需要把应用代码和 KnowWork 一同发布时使用 `./manage deploy`。运行环境缺失依赖时可能访问外网。

需要单独排查组装产物时，可在前一步得到的临时目录内用 Node 24 运行下列命令。它们只负责构建和验证，不替换站点。

```bash
(cd "$OUT/knowwork/src/web" && npm ci --ignore-scripts)
bash scripts/build-web.sh "$OUT"
bash scripts/build-server.sh "$OUT"
```

## 3. 离线浏览器测试

默认样例配置搭配含 Chromium 的 Frappe 测试镜像即可验证两条入口。`PLAYWRIGHT_PACKAGE` 指向容器可挂载的 Playwright 包目录。可按本机镜像名设置 `TEST_IMAGE`。测试使用模拟接口，浏览器容器禁用网络。

```bash
export WEB_DIST="$OUT/knowwork/src/web/dist"
bash scripts/test_browser.sh
```

## 4. 从源码到新的测试环境

按[首次部署说明](INSTALL.md)准备独立目录。若在同机验证，请使用专用项目名、空闲的两个端口、独立私有目录及未占用网段。本机验证可将服务器地址设为 `127.0.0.2`、客户端设为 `127.0.0.1`。仅此类回环部署允许对应的 Docker 网桥来源。不要复用开发站的登录凭据、会话和工作区。

## 5. 后续改动怎样进入版本库

统一在当前 Git 工作树中修改，检查后按影响范围重新构建和加载。变更记录至少保留源码版本、实际依赖、数据库迁移、技能发布版本、制品和回滚版本。

- 按 `apps/apps.json` 在对应应用目录修改源码。采购应用位于 `apps/procurement`。工作台的批量上传组件编辑 `senyuan/public/plan-batch.js`。
- KnowWork 自研组件在 `extensions/knowwork` 修改。对上游既有文件，在干净基线的临时副本开发并导出统一 diff 到 `extensions/knowwork/patches`。补丁路径从上游仓库根目录开始。新增或移除上游修改点，同步锁文件的 `base_files` ，检查共享脚本 `shared`。
- 更新 Skill 后还要在目标工作区发布。仅修改本地 `SKILL.md` 不会刷新服务器。
- 原始配置、私钥、站点备份和渠道实例信息应由授权运维单独保管。提交前复查 `git status` 和实际差异。新仓库若显示 Public，请先确认可见范围。

## 定时备份

部署不会自动开通定时器。运维检查、服务模板和恢复演练见[备份与恢复](BACKUP.md)。
