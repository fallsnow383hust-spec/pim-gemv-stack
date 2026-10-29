# LATPC-overlap science / full_pages

独立侧对话实验。`controller.py` 仅执行四项既有1+1科学trace gate和十六项既有8+32完整trace回放；旧输入、主Stage541代码与进程只读。范围、前置条件、硬边界见 `reports/latpc-science-full-pages-20261029/PLAN.md`。

`manage.py deploy` 只允许首次创建独立RAM目录并启动唯一控制器；已有目录即拒绝。`status`读取状态并现场核对控制器身份；`collect`下载小文件、核对SHA并重算每项计数。不要因旧PID或等待状态重复deploy。

`validate_case.py` 逐字节复用Stage541验收器，SHA256 `f18a7280d14f1476847412dc995c14c48c83f7793154decee336c0c55cb51eaa`；model字段使用科学负载名，整层采样特有的1.7B固定布局断言不适用。其余完整计数、计算/返回资源、翻译/预取守恒检查均复用。`baseline-template.json`来自已冻结Stage539 full_pages baseline；启动时替换scope和每负载新布局，不读取LLM布局。

硬件二进制不修改。`pc_role_stride`是现有预取器，不是新实现LATPC。不要把LATPC负载参考写成LATPC机制复现。
