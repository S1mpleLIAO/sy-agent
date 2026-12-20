# 源码组装、构建与测试

[首页](../README.md) · [开发指南](DEVELOPMENT.md) · [升级手册](UPGRADE.md)

## 镜像来源

从空白服务器开始请阅读[首次部署说明](INSTALL.md)。两个框架的上游版本由[版本锁](../frameworks/versions.json)固定。Git 保存自研代码、模板、锁和补丁，首次运行按提交号恢复两棵完整框架源码。当前构建复用带依赖的基础镜像，应用代码从本机核验过的源码进入镜像。

| 运行角色 | 构建方式 |
|---|---|
| Frappe 的 backend、frontend | [Dockerfile](../docker/frappe/Dockerfile)对比上游依赖文件，保留构建所需的 node_modules，替换框架目录，移除 ERPNext 应用目录，用 `bench build --app frappe --production --force` 重新编译资源。采购及后续独立应用由宿主机 `apps/` 挂载 |
| WeKnora app | [编译脚本](../docker/weknora/compile.sh)用 Rust 构建 AnyDoc 静态库，编译 Go 服务端时只读挂载[带采购会话上下文的 MCP 适配文件](../docker/weknora/with_session.py)生成结果，沿用兼容的运行层 |
| WeKnora frontend 和 docreader | 分别用 Node 构建原生网页、用同一提交替换解析服务代码并校验导入 |
| wk-procure 和 wk-skill-gate | 复用采购镜像，分别挂载连接器和独立的沙箱网关 |
| 数据库、缓存和离线沙箱 | 使用锁定的预构建依赖，见[采购模板](../docker/frappe/compose.yaml.in)、[助手模板](../docker/weknora/compose.yaml.in)和[首装配置](../scripts/wk_install.py) |

## 构建及测试

- `./manage sources` 校验归档摘要、文件内容、可执行位和额外路径。不要直接修改上游快照。
- `./manage up` 首装生成项目镜像并创建站点。再次启动复用已有匹配镜像。仅编译可用 `./manage build-frappe` 或 `./manage build-weknora`。
- `./manage check` 运行交付检查和单元测试。`./manage build` 还会重新编译工作台和助手。发布现有站点用 `./manage deploy`，发布前保留备份。
- 运行时资源、凭据和业务数据不放入构建上下文。模型、已安装 Skill 和用户权限存储在实例中，更新镜像后还应复核[助手配置](WEKNORA.md)。
