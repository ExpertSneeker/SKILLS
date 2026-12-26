# Antigravity 内置生图

适用于 Antigravity 默认工具和明确指定的 AGY、Nano Banana。用内置 `image-generator` 子 Agent 直接生成一个版本，不再嵌套 creator。实测合同基于 2026-12-09 的本机环境。若工具说明已改变，先核对实际参数。

1. 依[流程](generation-workflow.md)在 `start` 时取得当前包。父 Agent 将执行合同、买家要看清的证据与冻结正文分开。内置执行者无法读取包文件时，只展开本包正文和参数，不传其他版本。
2. 只调用一次 `generate_image`，一张图。`Prompt` 逐字使用包中 `prompt`，不得把内部记录和合同混入正文。`ImagePaths` 按 Image N 显式传本地路径，零输入分支省略。`ImageName` 用本次独有的 `ec_<attempt>`，`AspectRatio` 逐字使用固定值。
3. 实际输入先用 `read_file` 查看。硬上限 3 张，保留登记实拍 edit target 和适用的乐天固定头像。选择必要补充实拍，同角色的非实拍展示素材可按区域映射合并为已核实拼版。仍超限时调整冻结包，不静默丢失或替换。不得传反推参考、只取色的来源或其他成图。
4. 比例不支持时报告确切失败，不自行换比例。没有输出绝对路径或像素尺寸参数。工具在父会话 Artifact 目录保存原生图。回执含 `attempt/state/source/inputs` 及实际 `ImageName/AspectRatio`。主 Agent 核对显式来源位于 `~/.gemini/antigravity/brain/` 当前任务下，文件名为本次 ImageName 或带下划线后缀。绝不猜来源。
5. `receipt` 或 `save` 按原字节保存 JPEG 或 PNG 到 [交付目录](delivery.md)，不更改实际格式。宽高比原生偏差本身不是技术失败。未明确结果、恢复保存、驳回与技术替补均按生成流程处理。每次真正的新调用用新的唯一 ImageName。
