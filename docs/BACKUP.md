# 采购系统备份与恢复

当前的开发站保持定时开关关闭，未安装定时器。以下命令均从 `sy-agent` 执行。正式备份由运维在上线窗口明确启用。

## 开发期间可执行的检查

```sh
./manage backup-status
./manage backup-list
./manage backup --dry-run
./manage backup-run-due --dry-run
```

预演检查站点映射、必要目录、系统配置、KnowWork 脚本语法和 Compose 服务清单。它不会导出数据库、收集附件、暂停运行时或连接备份服务器。列表仅包括本工具发布的备份。Frappe 原生目录和此前留存的升级文件保持独立。

## 备份内容与周期

按北京时间计算。系统定时器每 15 分钟检查一次，进程锁与部署共用。重复触发只执行当前时间段尚未成功的任务。停机后补做当前时段，无法补回停机期间每个历史时点。

| 任务 | 计划执行时间 | 采集内容 | 管理周期 |
| --- | --- | --- | --- |
| `files` | 每 15 分钟 | 站点公开、私有附件目录。未改变的文件与上次快照共享硬链接 | 72 小时 |
| `db` | 每小时 | Frappe 站点数据库和站点配置 | 72 小时 |
| `frappe` | 每日 01 时 | 数据库、站点配置、公开与私有附件包、系统归档 | 30 天 |
| `knowwork` | 每日 02 时 | PostgreSQL、行数清单、对象文件、运行时数据和密钥、系统归档 | 30 天 |

- 星期日的每日备份留 12 周。每月 1 日的每日备份留 12 个月。重合时取更长周期。只有同类新定时快照发布并通过校验后才清理到期快照。手动与升级前留存需人工管理。
- 系统归档 `system.tar` 包含本项目 Git 已跟踪或未忽略的工作区文件、部署配置、SSO 材料、KnowWork 原始包、凭证与站点私有配置。它不包含 Git 历史和 Docker 镜像。请另外保留可取得相应版本镜像的渠道。
- Frappe 直接使用站点的 `BackupGenerator`，独立空目录采集，不调用带原生目录清理的入口。若站点切换为框架原生加密备份，需先适配密文校验和恢复。
- KnowWork 调用当前安装版本的 `runtime/knowwork/src/deploy/backup.sh`，在临时副本中将 Compose 目标切换为统一的 `sy-agent` 项目，只指向本次新建的私有目录。上游脚本在采集会话沙箱时会短暂暂停运行时。两个系统依次采集，时间点有差异。涉及跨系统一致性的升级或迁移请预留停写窗口。
- 本机存储位于 `runtime/backups/snapshots/<编号>/`，清单 `manifest.json` 记录格式、编号、时间、来源和逐文件大小与摘要，`payload` 存放数据。先在临时目录写入并复核，再在同一文件系统内改名发布。损坏、缺文件及未知目录不纳入过期删除。
- 目录限当前运维账号访问，备份文件权限为 `0600`。**当前备份是本机明文，内含凭证、密钥和业务原件**。仅在受控的加密存储上启用。不要提交仓库、提供公共下载、放入站点目录或随聊天发送。摘要用于检查损坏。主机、整盘或同一权限域受损时仍有数据丢失风险。
- 失败通过非零退出码、服务日志、`runtime/backups/failures.log` 记录。可将 `failure_hook` 指向 root 所有且其他用户不可写的绝对路径程序。参数只有时间、任务名和错误类型。没有配置收件人时不会主动通知外部人员。

## 正式上线窗口

1. 先核对存储容量、权限、加密卷、原始镜像版本、告警接收和运维责任人。每 15 分钟的快照仍要读取并校验附件内容，应按实际耗时评估该频率。确认是否已通过其他系统安排相同任务。
2. 核对 `runtime/config/backup.json`。首次部署可以从[配置样例](../docker/continuity/backup.example.json)建立，已有配置不要覆盖。只允许运维读取。`remote` 仅预留主机、端口、用户、目录、身份文件、主机校验文件和加密接收方。异机服务未实现，误设 `enabled=true` 会明确报错。请保留关闭并在确定服务器后再实现和验证传输。
3. 进入上线窗口后首次执行 `./manage backup all`，记下编号。先执行 `./manage backup-verify 编号` 和 `./manage restore-test 编号 --database`，再在独立环境完成业务恢复演练。单独留存可执行 `./manage backup frappe`、`./manage backup knowwork` 或 `./manage backup all --upgrade`。手动命令不受定时开关限制。
4. 前面通过后，运维将 `schedule_enabled` 设为 `true`，再安装以下服务。日常发布和开发模式切换不会安装它们。

```sh
for ext in service timer
do
  sed "s#@ROOT@#$PWD#g" "docker/continuity/sy-agent-backup.$ext.in" > "/etc/systemd/system/sy-agent-backup.$ext"
done
systemd-analyze verify /etc/systemd/system/sy-agent-backup.service /etc/systemd/system/sy-agent-backup.timer
systemctl daemon-reload
systemctl enable --now sy-agent-backup.timer
./manage backup-status
systemctl list-timers sy-agent-backup.timer
journalctl -u sy-agent-backup.service -n 30
```

5. 观察所有任务各成功一次。定期复验最新编号，每月做一次独立恢复演练并记录恢复时间。暂停时把开关改回 `false`，执行 `systemctl disable --now sy-agent-backup.timer`，单独核对正在运行的任务。不要中断正在采集运行时的任务。

## 恢复演练与故障处理

1. 先停止业务写入，保留故障现场和备份原件。通过 `backup-list` 按时间、类别选择恢复点，保留一个更早的备选。`./manage backup-verify 编号` 会检查清单、归档和官方校验文件。
2. `./manage restore-test 编号` 将备份包复制到独立临时目录、复验并清理。加 `--database` 后，使用当前主机缓存、与现有容器相同的数据库镜像启动临时空库，无网络、无主机目录挂载。MariaDB 导入并检查数据表，PostgreSQL 使用匹配的官方脚本恢复并比对逐表行数。测试需要现有数据库容器的镜像信息、充足的本机空间与内存。临时数据目录各限 2 GiB，库更大时先在容量足够的隔离机演练。附件快照不带数据库。
3. `./manage restore-to 编号 全新目录` 输出复验后的 `payload`。目标必须不存在，父目录须存在。该命令不覆盖在线系统。转移到干净的隔离服务器后，按原版本和 `system.tar` 重建部署，隔离测试配置、网络、消息发送和外部模型服务。仅在确认来源可信的情况下解包。
4. Frappe 从 `payload/frappe` 取数据库和对应的两个附件包。在独立站点配置好相同的应用版本、数据库和原站点加密密钥后，通过 `bench --site <隔离站点> restore <数据库> --with-public-files <公开附件包> --with-private-files <私有附件包>` 恢复。小时数据库若单独使用，按目标恢复时点选相应附件快照，对照文件引用逐项复核。勿把不同恢复点直接覆盖到在线目录。
5. KnowWork 使用同版本、同部署扩展配置和隔离的数据卷。在干净的部署目录运行该版本 `restore.sh`，传入 `payload/knowwork/knowwork-日期-时间` 实际目录，核对脚本提示与目标。恢复后核查角色、渠道、SSO、附件、会话、个人凭证和技能版本。
6. 对比计划与台账计数，抽查原始 Excel、合同、修改记录、会话和回执，验证权限与两次确认。完成验收并确认回退方案后才允许业务切换。记录恢复点与故障时刻间需要补录的变更。
