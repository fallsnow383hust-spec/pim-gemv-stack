# Stage536 多模型驱动

延续 Stage535 的完整 native CPU/PIM trace 方法与 Stage534 二进制；模型参数、层数、token 输入和形状合同分别固定，拒绝复用另一个模型的布局或 baseline。

- `audit.py`：只读 GGUF 元数据/张量目录与实时资源；权重载荷不扫描、不 hash。
- `preflight.py`：在旧 12GiB/115GiB/16GiB 限额内执行 1.7B 全层 1＋1 参考接口验收。
- `campaign.py prepare ROOT`：仅准备旧限额内的 1.7B 短窗口，新增4GiB、最多4项回放并行。
- `campaign.py prepare ROOT --models ... --budget APPROVED.json`：准备明确批准预算内的大模型扩展。可用 `--wait-for` 等待当前1.7B子队列结束，以使两个控制器的内存预算不叠加。
- `campaign.py run ROOT`：采集→原生计数/形状验收→转换→gzip与新trace校验→同布局7项回放。不同模型可进入不同阶段；每个baseline布局就绪后才放行该模型Oracle，最多6项并行由预算确定。
- `convert.py`：冻结Stage513转换器的gzip-6输出适配；不合成/替换CPU计算流。
- `check_driver.py`：真实参考输出通过，错误ROI/精度/token/层数/形状/原生覆盖/授权范围必须拒绝。

只读复用Stage535的`check_summary`和`metrics`；依赖和所有小驱动文件在启动前记录并检查SHA256。资源超过边界或任一子进程非零退出即停止本控制器拥有的进程组，保留失败；不自动恢复、重试或改窗口。FIFO是本轮临时管道，只在其采集进程完成后移除。原始和转换trace均保留。

当前1＋1是全层短窗口容量/兼容性试验，不替代8＋8；并行仅加快主机实验队列，不改模拟CPU核数。完整计划见`reports/stage536-multimodel/PLAN.md`。
