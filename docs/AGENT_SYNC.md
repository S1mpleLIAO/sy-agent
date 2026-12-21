# 采购助手配置的同步与恢复

## 日常改动

WeKnora 采购工作区管理已绑定的采购助手。管理员修改助手配置或系统提示词后保存，修改技能时要在技能目录更新版本并安装到对应沙箱，确认就绪并在助手中选择。只上传到目录、尚未完成安装的内容不会作为生效版导出。调整现有 MCP 时检查服务是否启用、助手是否选中、五个工具各自的开关和审批。用新会话和模拟计划验证效果。

配置保存后对后台的影响由 WeKnora 决定，同步服务不拦截后台操作。同步失败时会保留上次成功的快照，请同时检查后台实际设置。尤其要保留 `confirm_import` 和 `confirm_ledger` 的写入风险标识及审批。

| 项目中的位置 | 内容 |
| --- | --- |
| [agent.json](../agents/procurement/agent.json) | 名称、简介、对话模型名、模型参数、助手选项、已安装技能的开关及助手所选技能 |
| [prompt.md](../agents/procurement/prompt.md) | 完整系统提示词，包含多轮草稿处理说明 |
| [mcp.json](../agents/procurement/mcp.json) | 采购服务名、描述、使用说明、开关、超时与重试配置 |
| [approvals.json](../agents/procurement/approvals.json) | 采购工具的名称、风险等级、启用及审批要求 |
| `agents/procurement/skills/<技能名>/` | 采购沙箱安装的技能版本，包括 SKILL.md 和受支持的文本附件 |

只处理绑定的采购助手、采购连接器及其沙箱。其他助手、个人授权、登录信息、API 密钥、模型服务地址、头像、业务记录和会话文件不随快照迁移。新增 MCP 服务、工具实现、知识库、其他模型服务商或切换沙箱需先扩展映射和部署代码。当前首装使用 DeepSeek 对话模型，其他提供商即使同名也需另外适配。只导出明确支持的字段，新增配置要核对导出差异。

## 自动运行与发布

- [启动入口](../scripts/lifecycle.py) 在 `./manage up` 时维护 `<项目名>-sync.timer`，默认单元为 `sy-agent-sync.timer`。主机需启用 systemd，工作目录建议放在非家目录的本地 Linux 文件系统。定时器启动约 20 秒后首次执行，每次结束约 5 分钟后再检查。使用本站 WeKnora 工作区管理凭据访问原生接口。无需新容器或调用大模型。
- `./manage agent-status` 查看开关和最近的执行结果。默认站点可用 `systemctl list-timers sy-agent-sync.timer` 看下次执行时间，`journalctl -u sy-agent-sync.service -n 20` 看日志。一次性服务执行完成后显示 inactive 属正常，定时器应为 active。
- `./manage agent-disable` 暂停并记住开关，`./manage agent-enable` 恢复。部署和同步共用互斥锁，定时任务遇到已有操作会等下一轮。网络或后台暂不可用时也会在下一轮重试。
- 立即导出用 `./manage agent-sync` 或 `./manage agent-export`。读取两次核对配置，校验技能目录摘要与安装版本、文件路径和内容，再整目录原子替换。只保存检查时的完整版本，两次检查之间的每次编辑未必有历史版本。
- 运行 `./manage agent-check` 核对项目与后台、工具和已选技能的启用情况。发布前另跑 `./manage check`，查看 `git status --short -- agents/procurement`，逐个审阅新增、修改、删除的文件。敏感信息检测只能识别部分特征。避免在提示词和示例中使用真实姓名、报价、业务编号和凭据。自动同步不执行 Git 操作。
- 技能文件限受支持的 UTF-8 文本，路径和扩展名见 [agent_snapshot.py](../scripts/agent_snapshot.py)。单文件最多 512000 字节，整包最多 200 个文件、4000000 字节。版本不一致、敏感内容、未支持的绑定或审批降级会阻止本次导出。修正后台后重新同步。配置缺失或损坏时先另存并修复该目录，命令不会强行抹掉异常文件。

## 有差异时如何选择

先执行 `./manage agent-diff`，只显示两个版本摘要和不同的文件名。项目被独立修改或拉取了另一版本时，定时同步不会覆盖有效的本地改动。以下三项按目标选一项。

| 要达到的结果 | 操作 |
| --- | --- |
| 保留后台，覆盖项目里的改动 | 核对后执行 `./manage agent-export --accept-live`。原有有效版本留在本机历史中 |
| 让已有站点采用项目版本 | 执行 `./manage agent-import`。默认只预览。有差异且核对无误后，用同一命令追加输出的 `--apply --expect <校验码>` |
| 选择本机的一个历史版本 | 先运行 `./manage agent-history`，再运行 `./manage agent-import --from-history <版本号>`。确认后在相同命令末尾追加预览给出的参数 |

校验码同时绑定后台与目标版本，中途有改动需重新预览。恢复前备存当前版本。恢复使用 WeKnora 多个接口，无法跨接口整体回滚，操作期间请暂缓编辑。部分失败会留下 `runtime/agent-sync/restore-pending` 并暂停自动覆盖。核对后台实际状态，修复后重新预览并恢复，或确认后台正确后执行 `./manage agent-export --accept-live`。恢复不会卸载已有技能，模型须在本站有唯一同名项。

## 新服务器

先在原站导出、检查并把审阅后的 [agents/procurement/](../agents/procurement/) 随项目交付。新服务器按[安装说明](INSTALL.md) 填写自己的 `.env`，执行 `./manage up`。[首装脚本](../scripts/provision.py) 使用本机新建的模型、连接器、沙箱和授权标识组装助手，安装技能并回读核对。默认 `SY_MODEL=auto` 采用快照模型名，显式指定其他名称会使新站的本地快照也跟着变化。已就绪的站点启动时保留后台配置，拉取代码不会自动将仓库配置写入后台。

`runtime/agent-sync/history/` 只在本机保留最近 20 个不同配置版本，状态、历史和会话凭据均不进入 Git。需要搬迁历史对话、账号、采购记录、附件或凭证时，另行迁移持久化数据与私有配置。配置快照无法恢复这些内容。

## 维护代码

[agent_remote.py](../scripts/agent_remote.py) 负责读写原生接口和重新绑定实例标识。[agent_snapshot.py](../scripts/agent_snapshot.py) 校验可交付字段、审批、技能内容并保存历史。[agent_sync.py](../scripts/agent_sync.py) 管理命令、定时器、版本比对和恢复保护。改动接口或升级 WeKnora 后先用 `./manage agent-check` 核对，回归测试见 [test_agent_sync.py](../tests/test_agent_sync.py)。
