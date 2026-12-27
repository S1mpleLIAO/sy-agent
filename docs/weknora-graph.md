# 在现有 WeKnora 实例上验证历史投标检索

使用 WeKnora 原生文档库、自动标签、Wiki、知识图谱及智能推理。文档库的索引开关相互独立。启用全局图谱不会重建已有知识库。确认资料处理范围后再入库，外部问答模型和向量模型都会处理传入的内容。

## 服务管理

图谱服务为可选项。已启用的实例使用项目原有的 `./manage up`、`./manage stop` 和 `./manage restart weknora` 管理。配置组装在 `scripts/wk_graph.py` 和 `scripts/wk_stack.py`。没有改动上游框架。Neo4j 仅接入 WeKnora 的 Docker 网络，使用镜像随附的 APOC，未发布宿主机端口。数据卷由 Compose 项目名和 `neo4j-data` 组成。服务随 WeKnora 启动，在 app 之前通过健康检查。

`runtime/weknora/admin/graph.env` 和 `neo4j.env` 是同一个实例的两份服务凭据，连同图谱卷保留。不能只删除凭据再重新生成。新实例默认不开启图谱。此次未将新卷纳入自动备份。原始文件、索引配置、模型配置、知识库权限与 Neo4j 数据是不同的恢复对象。

## Word 边界验证

脚本使用 Python 3 和 lxml，只处理受信任的 .docx。Docling 是可选的独立校验。使用内网 Docling Serve 的 `/v1/convert/file` 获取 JSON 时关闭 OCR 和图片描述。Docling JSON 仍可能含原始图像，应按原件保管。

```bash
umask 077
python3 scripts/bid_sections.py input.docx private-output --docling docling.json
```

输出必须为新目录。按正文段落的大纲级别及继承样式切分到下一同级或上级标题，保留下级正文和表格。Docling 的表格内标题不能用作边界。两套结果不一致时停止并复核。仅有字体加粗、手工编号的文档和复杂嵌套大纲需另行验证。脚本校验正文和资源引用，不保证 Word 的跨章域、页码、分页或版式完全相同。内部拆分件仍含原文、图片和文档属性，不可直接当作脱敏文件上传。

## 入库与检索

1. 章节库每节一份经审核的 Markdown 文本。文件名保留二级章号、章名和标书名。用 metadata 存原件摘要、章号和正文节点区间。在原件版本内定位，替换文件要重新检查边界。验证流程未接管普通上传。
2. 预建文档标签、开启自动打标，再导入正文。模型可能漏标长章节。知识库列表按标签过滤，问答优先走 `POST /api/v1/knowledge-search`。在本次版本中直接给底层 hybrid-search 传文档级 tag_ids 未命中。
3. 本实例 ParadeDB 在关闭问题生成时，关键词检索的过滤条件会触发 Unsupported query shape。验证库单独开启问题生成，每块 1 问。用仅关键词和仅向量两个独立查询核实。此设置影响后续解析，旧分块没有重跑问题生成。
4. 智能推理允许 query_knowledge_graph、wiki_search、wiki_read_page、read_document 和 list_documents，只选择投标验证库。图谱工具同时查找实体邻居与混合检索片段。独立 search_knowledge 工具要求重排模型，本次未启用。若要引入重排，先在独立配置中验证。
5. 图谱通过 `POST /api/v1/knowledge-bases/{id}/graph-search` 复查实体关系及来源。Wiki 页面统计、图谱统计、原文证据分别核对。相似度和标签只帮助查找，不代表章节满足条件。核验无关问题时确认回复不会拼凑不存在的标书。

## 验证范围

验证助手和库在该实例原生后台管理，不在采购或考勤助手的配置同步范围内。切换服务器需保留相应工作区数据。当前未实现跨标书效果评估、对话下载原版 Word 或文件自动脱敏发布。保留单独的内网验证目录，不跟踪投标资料及会话内容。
