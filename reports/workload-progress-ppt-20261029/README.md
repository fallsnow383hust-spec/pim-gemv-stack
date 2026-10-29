# PIM 地址翻译：工作负载选择与实验进展

2026-10-29 组会汇报，13页中文可编辑PowerPoint，适合约10–12分钟讲解。

成品：[PPTX](output/PIM地址翻译_工作负载选择与实验进展_20261029.pptx)。

内容包括六个Xeon模型的选择依据、PIM真实时序输入与功能地址验证的区别、128输出局部试跑、五层统一采样及连续预热、代表性判据、LATPC科学内核、ATAX首个完整配对、工具与代码仓库。

## 时间与结论边界

- 科学任务采用2026-10-29 19:49（北京时间）快照：4个短gate通过，16项正式回放中ATAX四项完成，BiCG baseline在执行。
- Stage541采用20:00快照：2个入口gate通过，120项正式校准中3项完成；尚未证明五层采样可代表完整模型。
- 32B/72B/405B已完成的是功能地址序列，PPT未填入其未经测量的真实时序收益。
- Xeon页策略效果、PIM Oracle效果及不同分母的MPKI分别解释；旧布局baseline不用于本轮加速比。
- LATPC仅提供负载依据；本轮预取器为现有pc_role_stride，没有实现LATPC的预取和MSHR压缩硬件。

## 可复算数据

`build/source-data.json`保存派生数据与来源SHA256；`build/source-snapshot/`固定本次ATAX四配置的metrics/result及两个任务的小型状态快照。后续更新实时检查点不会改变这份PPT的时间口径。

| ATAX配置 | 测量周期 | 周期减少 | 加速比 |
|---|---:|---:|---:|
| baseline | 21,006,353 | 0 | 1.000000 |
| PIM L1 Oracle | 20,800,157 | +0.9815888% | 1.009913 |
| PIM STLB Oracle | 20,953,533 | +0.2514477% | 1.002521 |
| pc_role_stride | 21,029,931 | −0.1122422% | 0.998879 |

各项退休指令7,433,187，测量PIM指令393,216。周期减少=1−C优化/C基线；加速比=C基线/C优化。图表的可编辑工作簿保留12位有效数字，原始整数及完整派生比率仍在JSON。负收益完整保留。

## 实现和检查

生成脚本：`build/build_deck.mjs`，使用本机已安装的`@oai/artifact-tool`；`build/render_final.mjs`读取成品逐页渲染。样式参考2026-10-08 PIM实验汇报，保留其16:9尺寸、深蓝/白底、微软雅黑及标题位置。成品含12个原生表格、1个带嵌入工作簿的原生图表和13页讲稿备注。

13页均逐页查看渲染图，修正负柱标签与横轴重叠、末行及仓库说明拥挤。最终结构、版面、字体、原生图表数据及重新导入检查通过。没有声称已在原生PowerPoint程序中打开验收。

成品大小79,940字节，SHA256：`14070baf8c94dbfe2f09948b41b4623977ede52641bd2a5b0e33539bb1e7dba7`。

生成器不会覆盖已有最终PPTX。若修改后重建，请选择新的最终文件名；冻结数据存在时重复构建仍使用同一快照。构建所需绝对路径在脚本顶部，适用于当前工作区环境。

## 主要来源

- [工作负载汇报](../latpc-science-full-pages-20261029/WORKLOAD_PROGRESS.md)
- [Stage541方案](../stage541-layer-sampling/PLAN.md)、[采样规则](../stage541-layer-sampling/POLICY.json)
- [LATPC论文](https://doi.org/10.1145/3725843.3756069)，第9页/印刷页426表3。
- [PIM仓库](https://github.com/fallsnow383hust-spec/pim-gemv-stack)、[Xeon真机仓库](https://github.com/fallsnow383hust-spec/xeon-llm-perf)。
