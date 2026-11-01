# 结果、工具和材料导航

以下路径均以本地现有文件为准；归档中的repository快照只包含清单列出的精选小文件。活动检查点会更新，归档不会随之变化。

## 当前实验

- [主项目日志](C:/pim_gemv/CHANGELOG.md)：判断最新工作；不要仅看根README的旧阶段状态。
- [Stage541报告](C:/pim_gemv/reports/stage541-layer-sampling/REPORT.md)：LLM完整参考、采样与分批结果。
- [Stage541监测说明](C:/pim_gemv/reports/stage541-layer-sampling/MONITOR.md)：唯一控制器/collector、现场核验、恢复纪律。
- [Stage541当前检查点](C:/pim_gemv/reports/stage541-layer-sampling/CHECKPOINT.json)；[派生指标](C:/pim_gemv/reports/stage541-layer-sampling/validation.json)；[冻结政策](C:/pim_gemv/reports/stage541-layer-sampling/POLICY.json)。
- [源码入口](C:/pim_gemv/experiments/stage541-layer-sampling/README.md)；小型原始output/result/config等在同阶段reports/evidence/runs，每个case独立目录。
- [科学最终报告](C:/pim_gemv/reports/stage542-science-sampling/REPORT.md)：176正式＋4gate，含校准失败。
- [科学政策](C:/pim_gemv/reports/stage542-science-sampling/POLICY.json)；[科学指标](C:/pim_gemv/reports/stage542-science-sampling/validation.json)。

## 采样路线与模型边界

- [Stage539全模型地址序列](C:/pim_gemv/reports/stage539-full-model/REPORT.md)：32B/72B/405B功能实验及1.7B真实时序。
- [超大模型已有/缺失指标](C:/pim_gemv/reports/stage539-full-model/MICROARCH_METRICS.md)：不能把功能MPKI称为Oracle/PTW结果。
- [Stage540窗口试跑](C:/pim_gemv/reports/stage540-sampled-traces/REPORT.md)：每窗100万指令预热＋25万测量；不是整体代表性证明。
- [Stage540实现与Virtuoso核查](C:/pim_gemv/experiments/stage540-sampled-traces/README.md)。
- Stage522～Stage534旧结果按各自地址模式、布局、计算假设和ROI解释，不能和full_pages新baseline混算；旧报告位置通过CHANGELOG检索。

## 真机perf与本科生学习文档

- [真机主仓库](https://github.com/fallsnow383hust-spec/xeon-llm-perf)。
- [六模型GEMV及14B完整decode页配对总报告](C:/pim_gemv/standalone/xeon-llm-perf/reports/paired-completion-2026-10-22/REPORT.md)。
- [阶段A footprint与输入对照](C:/pim_gemv/standalone/xeon-llm-perf/reports/phase-a-2026-10-21/REPORT.md)。
- [原GEMV-only实验](C:/pim_gemv/standalone/xeon-llm-perf/reports/gemv-only-2026-10-20/REPORT.md)。
- [7B/14B GEMV扩展](C:/pim_gemv/standalone/xeon-llm-perf/reports/gemv-large-2026-10-22/REPORT.md)。
- [科学perf](C:/pim_gemv/standalone/xeon-llm-perf/reports/scientific-2026-10-20/REPORT.md)。
- [ASAP形式估计和Utopia工作负载](C:/pim_gemv/standalone/xeon-llm-perf/reports/asap-utopia-2026-10-22/REPORT.md)。
- [37页学习手册说明](C:/pim_gemv/reports/experiment-guide-paired-20261022/README.md)。
- [Word：地址翻译实验结果与代码导读 配对补充版](<C:/pim_gemv/reports/experiment-guide-paired-20261022/地址翻译实验结果与代码导读 配对补充版.docx>)：工作负载、工具、代码结构、实验逻辑和面试提炼；内容截至10月23日，不代表最新Stage541进度。

## 本次新增与冻结快照

- [最新4项独立审计](C:/pim_gemv/reports/stage541-layer-sampling/milestones/qwen7b-layer005-w1-handoff-20261101.json)。
- [迁移现场快照](C:/pim_gemv/reports/stage541-layer-sampling/milestones/resume-live-20261101T061356Z.json)。
- [迁移日志](C:/pim_gemv/docs/change-log/2026-11-01-stage541-handoff.md)。
- 本目录FROZEN_CHECKPOINT.json与FROZEN_VALIDATION.json：84正式＋2gate的一致快照；STATUS.json记录活动进程、资源及自动监测状态。
- MANIFEST.json：每个归档成员的相对路径、来源、大小、SHA256。SHA256SUMS.txt可校验所有数据成员；ARCHIVE.sha256校验ZIP；VERIFY.json记录实际校验。
- PUBLICATION.json：本次提交与远端核验结果，归档包本身只保存在本地。
