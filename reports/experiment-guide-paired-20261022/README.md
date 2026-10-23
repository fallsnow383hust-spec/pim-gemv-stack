# 地址翻译实验学习手册配对补充版

[打开 Word 文档](地址翻译实验结果与代码导读%20配对补充版.docx)。完成日期为2026年10月23日；目录名中的20261022是本轮任务开始日期。

37页、31章、28张表，保留原4幅流程图和4个可编辑公式。前27章保留面向计算机本科生的工作负载、代码目录、工具和实验逻辑讲解，以及工业界和申博面试提炼；更新12处过时状态，调整导航和旧14B状态行。第28—31章补充同版页对照、原始计数手算、条件收益投影及版本与失败记录。

本轮主表含六模型GEMV和14B完整decode输入A/B，共224次正式、80次对应预验收。14B decode A/B大页配对耗时减少5.027760%/1.564220%；14B GEMV为-2.413464%，五对均为负，原样保留。0.5B的显著计时波动也未剔除。页策略效果不是纯page-walk损失或理想TLB Oracle；A/B批次不同，也不能把两者差异单独归因于文本内容。

数据来自独立仓库[最终实验提交 b44bdce](https://github.com/fallsnow383hust-spec/xeon-llm-perf/tree/b44bdce020d8d7f0fce7b702bd36af7b9ac73207)，完整结果见[配对总报告](https://github.com/fallsnow383hust-spec/xeon-llm-perf/blob/b44bdce020d8d7f0fce7b702bd36af7b9ac73207/reports/paired-completion-2026-10-22/REPORT.md)。Word各新来源链接固定到该提交。原版及其31项历史来源清单仍在[原版目录](../experiment-guide-20261022/README.md)，未覆盖。

## 文件与校验

- `build_update.py`：读取五批已验收报告及原版，生成补充文档；要求八条件、224正式、80gate齐全。
- `evidence-update.json`：43项小文件来源SHA256、12处文字更新和最终文档SHA256。
- `artifact.md`、`template-package.json`、`template-style-evidence.json`：沿用原版的版式与可修改范围。
- `verify_update.py`、`QA.json`：验证264个原段落、23张原表的受控修改，19个包部件逐字节不变，4公式、4图、页面几何及所有来源一致；37页最终PNG已逐页检查。
- `render_word.ps1`：隐藏Word实例刷新页码并导出内部PDF，关闭时不保存修改；需要Windows和Microsoft Word。
- `verify_git_evidence.py`、`git-evidence-verification.json`：核对Git归档中10个清单、5134项小文件字节；不读取模型或大型trace。
- `SHA256.json`：本目录交付文件清单。PDF和PNG仅用于内部验收，不作为交付件。
- `.gitattributes`：仅对本交付目录禁用行尾转换，保证Git归档和工作区文件都可按清单逐字节校验；不修改仓库其它目录的规则。

打包的`render_docx.py`因缺少LibreOffice失败，日志已保存；之后用隐藏Word和随运行时提供的Poppler完成渲染。最初Word路径形式错误已在辅助脚本中修正。新增导航导致的孤页经过逐页检查发现，最终通过复用原导航说明单元格消除，没有缩小正文字体或改页边距。最终Word SHA256为`a76725977a72ebe5ad002267edac6f409c5cd7ffa53cbe33b0e1f0bb20a75435`。

## 离线重建

在主仓库根目录，使用包含python-docx的已配置Python运行时执行下面命令。独立仓库需包含上述提交和全部对应报告；本命令只整理已有结果，不启动实验。

```text
python reports/experiment-guide-paired-20261022/build_update.py --reports standalone/xeon-llm-perf/reports/paired-gemv-first-2026-10-22 standalone/xeon-llm-perf/reports/paired-gemv-rest-2026-10-22 standalone/xeon-llm-perf/reports/paired-gemv-14b-2026-10-23 standalone/xeon-llm-perf/reports/paired-decode-14b-a-2026-10-23 standalone/xeon-llm-perf/reports/paired-decode-14b-b-2026-10-23 --native-commit b44bdce020d8d7f0fce7b702bd36af7b9ac73207 --completed-date 2026年10月23日
```

DOCX的ZIP时间戳可能使重建文件SHA不同；需对重新生成的版本重新渲染、检查并更新QA，不能沿用本次文档的验证结论。
