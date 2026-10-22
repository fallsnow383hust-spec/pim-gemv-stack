# 地址翻译实验结果与代码导读

交付文件：[地址翻译实验结果与代码导读.docx](地址翻译实验结果与代码导读.docx)。

28页、27章，按计算机本科生知识水平解释已保存的实验结果、工作负载、代码、工具和测量逻辑，并提供工业界及申博面试提炼。

- 第2—7章：地址翻译、GEMV、模型输入、ATAX/BiCG/GESUMMV/BEM、GUPS/XSBench。
- 第8—15章：ROI、工具与代码、perf启停、算子差值计数、局部页策略、指标手算。
- 第16—21章：页对照、六模型GEMV、科学计算、随机访问、ASAP条件估计与未完成项。
- 第22—24章：工业界讲述、常见追问、申博研究问题。
- 第25—27章：结果文件索引、PIM代码执行逻辑、实验批次关系。

本次仅整理和复算既有小文件；未启动新实验、未变更实验配置、未搬移原始报告、未重新读取或hash大模型/trace。

## 证据与版本

- 真机结果仓库：[xeon-llm-perf](https://github.com/fallsnow383hust-spec/xeon-llm-perf)，快照 `485a276752c1594863bb68d3ca9f1a77802155c7`。
- 主项目整理前快照：`d1bd9e8`；本次提交与后续GitHub同步见主项目变更日志。
- `evidence-index.json`：31个小型来源文件、相对路径、SHA256和8个计算示例。
- `build_guide.py`：读取既有CSV/JSON生成表格和文档；不启动workload。
- `verify_guide.py`：来源哈希、DOCX结构、关键数字、页数与渲染证据检查。
- `QA.json`：校验结果及28页PNG哈希；`SHA256.json`：交付和生成文件清单。

## 版式验收

先尝试Word技能的 `render_docx.py`；本机缺少LibreOffice，标准转换失败，sandbox临时目录清理也产生权限错误。随后使用 `render_word.ps1` 创建隐藏Word实例，仅打开本次文档只读导出QA PDF，再用运行时Poppler生成PNG。

全部28页已逐页查看；修正过继承的标题装饰线、分页空白与孤立来源行。最后三处文字修订后重渲染，9/16/27页重新检查，其余25页PNG哈希不变。PDF和PNG只保留在本地 `.tmp/experiment-guide-20261022/`，不作为用户交付或提交大型中间件。

## 结论边界

约99%的GEMV时间占比不是翻译占比；THP时间效果不是理想TLB Oracle；科学计算读写独立组不强行相加；14B页策略矩阵及完整LLM Virtuoso Oracle未完成；旧PIM长窗口trace已按用户要求删除，不能声称有完整本地备份。
