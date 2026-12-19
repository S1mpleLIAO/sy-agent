# 统一编排与运行维护

新主机先阅读[首次部署说明](INSTALL.md)。从项目根目录运行 `./manage up`。需要支持 Compose include 和 !override 的 Docker Compose，本机验证使用 v5.0.1。管理命令会检查私有配置、应用挂载与共享目录，配置缺失时停止，防止启动空白站点。用 `./manage status` 查看状态。重启单组时，两组间的登录和业务调用会短暂中断。不要再从某个子目录单独启动第二套服务。

## 服务分组

| 分组 | 常驻容器 | 保留边界 |
|---|---|---|
| Frappe | backend、frontend、db、redis-queue | 站点仅 backend 按开发模式挂载模块 doctype 写目录。frontend 包含 WebSocket、定时器和两个队列工作进程 |
| KnowWork | gateway、api、model-gateway、runtime-host、sy-engine、postgres、redis、rustfs | api 先启动并通过健康检查，再启动 worker。Docker 套接字仍只挂给 sy-engine。模型代理、沙箱、数据库和对象存储各自保留原权限 |

组内任一常驻进程退出，管理进程会停止组内其余进程，由容器重启策略恢复。Frappe 队列仍运行在 6379 并保留 AOF。缓存运行在 6380，不持久化。别名 `redis-cache` 和 `redis-queue` 延续原站点配置。KnowWork 的 `worker` 服务定义只供备份按需使用，无需手动启动。切勿使用全 profile 同时启动备用 worker。

## 数据与恢复

- `runtime/config` 保存开发参数、模型凭据和备份策略。`runtime/sso` 保存认证材料。`runtime/proxy.sh` 保留服务器下载代理，仅在需要访问外网时加载。
- `runtime/frappe/state` 存放数据库、队列、附件、日志和站点配置。`runtime/frappe/compose.yaml` 由应用清单、模板和开发模式生成。模板改动先校验，避免手改生成文件。`runtime/knowwork` 保存环境参数和构建缓存，当前网页位于网关镜像。
- 复用外部网络 `sy-frappe_default`、`sy-login`、`sy-knowwork_backend`、`sy-knowwork_edge`、`sy-knowwork_egress`、`sy-knowwork_host-link` 和原有七个 `sy-knowwork_` 命名卷。卷名和网络名保留旧前缀，便于原地复用。新建站点时自动创建独立资源。搬迁原站时需要恢复站点、卷、网络、镜像和配置。[备份手册](BACKUP.md)列出恢复条件。
- `./manage stop` 保留数据。恢复故障时先核对 `./manage logs`、磁盘空间、数据卷与登录证书。不要清理带旧前缀的卷或网络。定时和异机备份由管理员在正式启用时单独配置。

## 站点专用查询词

需要为本地检索补充项目简称或供应商别名时，在站点的 `private/sy-query-terms.json` 中保存 UTF-8 JSON 字符串数组，例如 `["样例泵业", "示例项目", "加急", "备货"]`。将文件权限设为只允许站点服务账号读写，避免在源码、提示文案和测试中填写实际交易对象。文件缺失时仍可按有权查看的记录匹配供应商和物料，并识别“加急”和“备货”。站点的私有 JSON 配置已纳入配置备份范围。

## 框架升级

[锁文件](../frameworks/versions.json)记录两个上游快照。Git 保留版本锁、自研代码、补丁和示例配置。上游快照无需手工编辑，源码检验会拒绝本地差异。Frappe 在版本对应的基础镜像上复制框架源码，复用版本相符的依赖并在本机重新编译前端资源。跨版本更新需同步基础镜像、资源和依赖。KnowWork 先校验本地源码，再在临时构建目录应用补丁和扩展，复用固定版本的服务底图。检查新版本的进程启动参数、入口、网络和健康检查，再按[升级手册](UPGRADE.md)执行。
