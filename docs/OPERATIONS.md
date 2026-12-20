# 统一编排与运行维护

新主机先阅读[首次部署说明](INSTALL.md)。从项目根目录运行 `./manage up`。需要支持 Compose include 和 !override 的 Docker Compose，本机验证使用 v5.0.1。管理命令会检查私有配置、应用挂载与共享目录，配置缺失时停止，防止启动空白站点。用 `./manage status` 查看状态。重启单组时，两组间的登录和业务调用会短暂中断。不要再从某个子目录单独启动第二套服务。

## 服务分组

| 分组 | 常驻容器 | 保留边界 |
|---|---|---|
| Frappe | backend、frontend、db、redis-queue | 站点仅 backend 按开发模式挂载模块 doctype 写目录。frontend 包含 WebSocket、定时器和两个队列工作进程 |
| WeKnora | frontend、app、postgres、redis、docreader、wk-procure、wk-skill-gate | 仅受限网关挂载 Docker 套接字。连接器访问 Frappe 和只读视图。 |

## 数据与恢复

- `runtime/config` 保存实例参数、模型凭据和备份策略。`runtime/sso` 保存认证材料。`runtime/proxy.sh` 保存下载代理。
- `runtime/frappe/state` 存放数据库、队列、附件、日志和站点配置。`runtime/frappe/compose.yaml` 由应用清单、模板和开发模式生成。
- `runtime/weknora` 保存连接器、配置、技能副本、账号及编译缓存。PostgreSQL、Redis、上传文件和文档解析临时文件由独立命名卷管理。成员服务和登录故障参阅[助手维护](WEKNORA.md)。
- `./manage stop` 保留数据。检查 `./manage logs`、磁盘与挂载后再恢复。禁止用新建空卷代替原数据。定时和异机备份默认关闭，见[备份手册](BACKUP.md)。

## 站点专用查询词

需要为本地检索补充项目简称或供应商别名时，在站点的 `private/sy-query-terms.json` 中保存 UTF-8 JSON 字符串数组，例如 `["样例泵业", "示例项目", "加急", "备货"]`。将文件权限设为只允许站点服务账号读写，避免在源码、提示文案和测试中填写实际交易对象。文件缺失时仍可按有权查看的记录匹配供应商和物料，并识别“加急”和“备货”。站点的私有 JSON 配置已纳入配置备份范围。

## 框架升级

[锁文件](../frameworks/versions.json)记录两个上游快照。Git 保留版本锁、自研代码、补丁和示例配置。上游快照无需手工编辑，源码检验会拒绝本地差异。Frappe 在版本对应的基础镜像上复制框架源码，复用版本相符的依赖并在本机重新编译前端资源。跨版本更新需同步基础镜像、资源和依赖。WeKnora 的接口、数据库视图和嵌入页需联合回归，详见[升级手册](UPGRADE.md)。
