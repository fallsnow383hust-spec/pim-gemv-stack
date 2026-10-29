# Stage541统一整层采样校准

方法、模型层号、统计权重、运行矩阵和资源约束见[PLAN](../../reports/stage541-layer-sampling/PLAN.md)。唯一选层规则见`policy.py`；冻结实例保存在报告目录的POLICY.json及两个模型plan中。

`reader_patch.py`对冻结runner做宿主机读取补丁，`build_remote.py`隔离编译并复用旧只读目标文件。`stream_native.py`保留原始字节地址和依赖，流式转换或生成有限样本，输出hash与计数；它不改变PIM指令语义。

`controller.py`在两个旧窗口的等价性gate通过后自动推进120项校准。`run_remote.py`管理每个生产者/模拟器的身份、资源和退出；`validate_case.py`检查整数守恒并派生指标。前1层预热的样本归档到Windows后才移除本轮RAM副本；前4层和完整参考直接流式回放。

不得重新启动已有控制器或覆盖已有case目录。失败保留原目录，由检查点判断修复/接续；不能按旧PID恢复。只上传白名单脚本和小型配置，模型与旧trace只读。
