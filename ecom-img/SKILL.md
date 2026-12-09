---
name: ecom-img
description: 依据需求表和产品实拍，为 Amazon、TEMU 或乐天（Rakuten）规划、生成成套商品图片，或恢复已有生成任务。
---

# 电商商品图片

## 任务路由

先确认任务根目录与本次交付目标。任务类型按用户要求判定为仅规划、生成或恢复，不由是否处于 Plan mode 决定。

- **仅规划／编写提示词**：用已有且获准读取的信息交付方案或提示词草案，标明待补事实和受影响图号。不调用生图、不自动初始化，不创建或修改 DESIGN、manifest、缓存、调用记录等生产状态文件。缺少 manifest 时只依据需求文字作有限规划，不读取原图，也不以未登记图片替代产品实拍。草案不得作为可执行的冻结任务包。
- **生成**：在任务根目录工作，记录进入生成模式时 `./DESIGN.md` 是否存在。满足生成门禁并完成设计与冻结后，按生成模块连续执行所有计划图号，不在第一版或某个图号结束时停下等待确认。
- **恢复**：先读已有调用记录和当前工具适配器，只执行记录允许的保存、下载或技术替补；文件缺失不等于可以重新生成。仅恢复保存时不重做设计、不重建 DESIGN、不重跑素材检查；执行技术替补时仍须满足生成门禁并使用原冻结任务包。

## 全局边界

- 产品实拍只使用 `2560px拍摄图/_manifest.json` 登记的目标文件；原图及 `source_*` 不进入任何 Agent、输出或生图输入，拒绝路径越界及链接逃逸。缺 manifest 时不自动调用初始化 Skill，须由用户明确调用 `$init-2560px-images`。
- 本任务由 Agent 管理的工具产物与过程文件，包括临时脚本、提示词、任务包、取色记录、日志及中间素材，统一保存到任务根目录的 `./output/` 下，不直接写入项目根目录；`DESIGN.md` 与 `2560px拍摄图` 内的既定元数据、缓存沿用原有固定位置。
- 反推专用参考图及其内部记录只供主 Agent 规划，不传给任何 Subagent 或生图工具。
- 用户明确更新平台或视觉字段时，只更新该字段的有效任务基准，其他字段沿用；不覆盖平台强制要求、原图边界或未解决的品牌硬约束，不改写既有 DESIGN。
- 每个图号生成 direct01、direct02、direct03 三版：主 Agent 规划并冻结任务包，每版由一个全新 `product_image_creator`（或当前工具适配器指定的独立生图 Subagent）执行。
- 生成后由独立验收 Subagent `product_image_reviewer` 按透视、形状与完整、尺寸、结构四项看图；未通过的移到 `驳回/` 并调整提示词重生，每个 direct 最多重生 2 次。主 Agent 和生成 Subagent 不看图，不挑选 FINAL，不做生成后修图；结果未知时不重新 POST，下载恢复不重新生成。

## 按需读取

已读且未变化的规则复用；不为简单任务读取全部 supporting files。事实确认先于冻结，冻结与预检先于调用，来源确认先于保存终态。

| 当前需要 | 权威模块 |
| --- | --- |
| 判断平台、交付类型或处理平台字段更新 | [平台注册与判定](references/platforms/index.md)，再只读唯一命中平台 |
| 读取图片、manifest、缓存、分类、底图或颜色依据 | [输入与产品基准](references/inputs.md) |
| 规划画面、文案、件数与 SKU 交付范围 | [设计原则](references/design-and-prompt.md) |
| 使用或建立整套风格（DESIGN） | [视觉基准与 DESIGN](references/visual-language.md) |
| 编写完整提示词 | [提示词模板](references/prompt-template.md) |
| 人物、真实尺寸、场景摄影、载体、坐垫或海绵 | [产品与场景规则](references/product-rules.md)，只读适用章节 |
| 用户／需求表支持定制，或尺寸为连续区间 | [定制规则](references/custom-product.md) |
| 预检、派发、验收与驳回重生、技术恢复、文件确认及终态 | [生成流程](references/generation-workflow.md)及当前工具适配器 |
| 保存路径、命名与交付报告 | [交付](references/delivery.md) |

## 生成门禁与工具

生成前须具备：明确且受支持的唯一平台、需求表、真实产品尺寸（定制产品可为已确认的尺寸区间）、非空有效 manifest；各图号的交付类型、内容图型、构图比例、语言和单位已按需求与平台冻结；产品基准、实际素材分类、适用定制规则和视觉基准已完成。只检查当前任务实际使用的素材。反推参考图可缺省，产品最终颜色依据不得缺省。SKU 交付范围按设计模块确定；范围有歧义或必要颜色依据缺失时，只暂停受影响项。

每个图号首次派发前，预写完整的 direct01、direct02、direct03 任务包并按生成模块预检；未通过的 direct 不得派发。

用户指定工具时使用该工具：有对应适配器时读取适配器，否则读取该工具自身 Skill；未指定时在 Codex 中使用 `$imagegen` 与 [ImageGen 适配器](references/imagegen.md)，在 Antigravity 中使用内置 `image-generator` 与 [AGY 生图适配器](references/agy-imagegen.md)。`AGY`、`AGY生图`、`Antigravity`、`Nano Banana` 使用 [AGY 生图适配器](references/agy-imagegen.md)；`豆包`、`豆包生图`、`Seedream`、`Seedream 5.0 Pro`、`seedream5.0pro` 均使用 [Seedream 适配器](references/seedream.md)及 `scripts/seedream5_pro.py`，不得转交其他生图工具。任务内不更换工具。

仅规划时交付方案与待补项；生成／恢复按生成模块区分完整交付、部分交付、验收未通过、最终技术失败与结果待核实，不将“处理完”说成“全部成功”。
