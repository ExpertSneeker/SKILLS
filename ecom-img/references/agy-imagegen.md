# Antigravity 内置生图适配器（agy-imagegen）

在 Antigravity Harness 中未指定其他生图工具，或用户显式指定 `AGY`、`AGY生图`、`Antigravity`、`Nano Banana` 时使用。本适配器使用 Antigravity 内置 `image-generator` Subagent（底层调用 `generate_image`）；冻结提示词与生成结果边界按 [生成模块](generation-workflow.md) 执行。

核验日期：2026-12-09（实测确认 `generate_image` 参数 `Prompt`、`ImagePaths`、`ImageName`、`AspectRatio`，`ImagePaths` Schema 硬上限 `maxItems = 3`，Windows 中文绝对路径可读，原生落盘于父会话 Artifact 目录且 `1:1` 实测输出 `1024×1024` JPEG）。

## 调用与来源

- 按生成模块为每个 direct 派发一个全新内置 `image-generator` Subagent（`invoke_subagent(TypeName="image-generator", Role=..., Prompt=...)`），直接承担该 direct 的单版生图，不再套一层 `product_image_creator`。
- 派发消息须将“硬性执行合同”与“冻结提示词正文”明确分段，并要求 `image-generator` 严格遵守：
  1. 只调用一次 `generate_image`，只生成 1 张图片；不做多轮重绘、自我修图、验图或选片。
  2. `Prompt` 逐字沿用“冻结提示词正文”，不扩写、不总结、不改写，不将内部记录、路径清单或合同文本拼入 `Prompt`。
  3. `ImagePaths` 按 `Image 1..N` 顺序显式传入全部实际输入本地绝对路径，**硬上限不超过 3 条（`maxItems = 3`）**；实际输入为 0 条时（仅限无产品画面允许分支）不传 `ImagePaths`。
  4. `ImageName` 使用主 Agent 为本次调用冻结的唯一英文标识（如 `fig02_direct01`，验收重生用 `fig02_direct01_r1`，技术替补用 `fig02_direct01_s1`），用于归属核验。
  5. `AspectRatio` 传入已冻结的目标构图比例（如 `"1:1"`、`"4:3"`、`"16:9"`、`"3:4"`、`"9:16"`）；工具不支持直接指定输出绝对路径或具体像素尺寸。若遇到非常规平台比例（如 `22:9`、`8:5`）被参数枚举拒绝，按技术失败记录，不得擅自改写提示词。
  6. 返回本次调用明确落盘的源绝对路径、实际传入 `ImagePaths` 数量、使用的 `ImageName` 与 `AspectRatio`；不自行复制文件到 `./output/`，不写入共享清单。
- 输入超过 3 条时，由主 Agent 在派发前调整：保持 `Image 1 = edit target`（产品实拍不参与拼版）与平台规定的固定模特头像（不参与拼版）；将同一角色的非实拍展示素材（如多个待展示色块）整理为已查看的单张拼版并在 `【颜色/面料】` 写明拼版内位置映射，同时仅保留最关键的补充实拍。整理后仍超过 3 条时阻塞当前 direct，不得静默丢弃输入，也不得用失败调用探测上限。
- `ImagePaths` 中的产品实拍只允许使用 `2560px拍摄图/_manifest.json` 登记的目标路径；禁止使用原始拍摄图。当前任务中已用 `read_file` 查看并记录角色的色块/面料展示素材、结构细节、插入素材及平台固定模特头像可作为其他实际生成输入；仅用于取色的来源图和反推专用参考图禁止加入 `ImagePaths`。
- 禁止把其他 direct 的输出作为输入或参考图。
- `generate_image` 原生落盘在父会话的 Artifact 目录（文件名形态 `<ImageName>_<timestamp>.<ext>`），可能同时包含同会话的其他图号或历史测试图；禁止按“最新时间”“最新文件”猜测认领。并行调用只接受 `image-generator` 明确返回的源绝对路径，且文件名须匹配本次调用冻结的唯一 `ImageName` 前缀。
- 结果不唯一、源路径缺失、文件名与 `ImageName` 不匹配、文件不可读或像素尺寸不合法，或来源记录与当前任务、图号、direct 不一致时，判定为 `TECHNICAL_REJECT`，不得作为有效 direct 保存；原生宽高比偏离目标构图比例不属于技术失败，不因此重生。

## 保存与清单

- 所有 `image-generator` 实例（含技术替补与验收重生）只向主 Agent 返回明确源路径和完整调用记录，不得自行复制文件或写入共享清单。
- 主 Agent 按返回结果逐张串行执行固定顺序：`源文件检查 -> 主 Agent 串行复制 -> 目标文件检查与记录 -> 标记 direct 终态 -> 按需清理 Subagent`。
  - 源文件检查：核对明确路径存在、文件名含当前 direct 唯一 `ImageName` 前缀、可读取、取得合法像素尺寸、计算源 SHA256，并确认来源记录唯一归属。
  - 串行复制：复制到 `./output/agy-imagegen-direct/<目标文件名>.<实际扩展名>`。**保留源文件的真实格式与扩展名**（原生为 `.jpg` 则保存为 `.jpg`，为 `.png` 则保存为 `.png`），不强改后缀、不做二次转码或修图。
  - 目标文件检查与记录：核对目标文件可读取性、像素尺寸、目标 SHA256 与源 SHA256 完全一致，记录复制时间、提示词编号、源路径、`ImageName`、`AspectRatio` 和保存确认结果。全部通过才标记 `SAVED`。
- 主 Agent 是 `./output/agy-imagegen-direct/_agy_imagegen_manifest.jsonl` 共享清单的唯一写入者；每张有效 direct 的目标检查通过后逐行串行写入。
- 技术失败文件如已复制，移入 `./output/temp/rejected-agy-imagegen` 并在清单中标记 `TECHNICAL_REJECT`，不得作为有效 direct 保存；技术替补按生成模块每个 direct 最多 1 次，使用新的唯一 `ImageName`（如 `_s1`）。
- 验收驳回的图按生成模块移入 `./output/agy-imagegen-direct/驳回/`，命名为 `原文件名-驳回-r{n}.<实际扩展名>` 并保存同名 `.json` 验收记录；主 Agent 在共享清单中追加一行，标记该 direct 为 `QA_REJECTED` 并记录驳回文件路径。重生结果使用新的唯一 `ImageName`（如 `_r1`、`_r2`），通过文件检查后覆盖保存到原目标基名（保留实际扩展名）并照常追加有效行。

## 中断恢复

- 每生成一张就立即串行核验并保存到 `./output/agy-imagegen-direct`，不等三版全部完成。
- 调用或会话中断后恢复时，先核对 `./output/agy-imagegen-direct` 已有文件、`_agy_imagegen_manifest.jsonl` 及已返回但未保存的明确源路径；仅缺复制的直接补做校验与复制，不重新生成。
- 明确技术失败项仅在未耗尽单次替补机会时由全新 `image-generator` 重做；未补齐且未记录最终 `TECHNICAL_REJECT` 前不得标记完成。
