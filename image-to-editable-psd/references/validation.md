# 实施验证记录（2026-11-17）

已完成 Windows Photoshop Beta 28.2 实机闭环及四图测试。交付范围是原位版式编辑、独立商品/色卡替换和遮挡补全；隐藏结构、接缝与字体近似必须随任务披露。

## 基线与独立复测

无技能基线代理的语义判断通过；没有观察到的失败不作编造。其缺少可重复执行器与实机证据，随后补齐文件协议、Photoshop 执行器和验收。

独立上下文 layering_skill_retest 复测共享色卡、假文字、透明画布配准、错误父组、旧 ID、重试上限、拼图遮挡、隐藏字色块、同 ID 规格变化等场景。三轮代码复查修正了冻结配置、执行时哈希、恢复收据、内部导出复用、pending 祖先、任务子树删除等问题。最后一轮 33 项专项测试通过，未发现新的关键代码缺陷。独立代理不替代 Photoshop 实机和视觉验证。

## 实机证据

- Beta 的界面文字转换实际识别图1副标题；描边标题漏检，改用已安装字体重建原生文字。没有录制并重放两次，因此未启用自动文字转换脚本调用。
- 四图分别保持 1254×1254、1448×1086、1448×1086、1254×1254；原图隐藏锁定，所有智能对象为嵌入式。
- 四图主 PSD 的真实图层数分别为 43、36、34、34；原生文字数 2、6、8、0。图1有 8 个独立纹理 SO，图4有 4 个原生组矢量裁切及 5 个可替换白垫 SO。
- 实际改字、移动形状、进入 PSB 改内容并保存/关闭/重开/还原，随后保存 PSD、关闭、重开检查类型、几何与参考层。
- 图1实际修改首个色卡影响 400 像素，其余七个色卡差异为 0；8 个内容 documentID 不同。
- 图4五个垫子实际换成蓝色并还原；5 个无遮挡采样点均为 RGB(22,139,181)，前景辅助层不透明核心与原图差异为 0。
- 全部登记原像素保护区与最终合成 RGB 差异为 0。最终主垫核心：图1 342,635、图2 184,288；图3照片核心 1,318,799；图4五垫核心合计 173,609。边缘、阴影清除带、生成区不纳入此数字。
- 图2受控中断后，从同一检查点恢复，无重复 ID 或 pending 层；与该规格正常运行的复合图逐像素相同。图4重复执行不增层，复合图逐像素相同。
- SO 缩小后按记录的原始变换恢复，源内容尺寸保持；用临时副本避免交付层外部蒙版重采样。
- 透明单体均输出真实 alpha，并在 Photoshop 深浅底复查。原生内容识别填充、原布料取样和路径清理修正了引线轮廓、扶手接缝、旧绑带/坐垫边线及毯子接触阴影。

## 修复中发现的实际问题

不能剪贴组到下方图层，改为组矢量蒙版；必须显式选中变换层；复杂路径需观察真实渲染；新建 PSB 填充可能进入隐藏组；直接删除 pending 组会留下子层；封装的 PSB 内部导出需要通过收据复制复用。对应处理已写入 Photoshop 参考说明。

## 已知范围与限制

- Gotham-Bold、ArialMT 为替代字体，矢量图标是重描；不保证与原扁平图每个字形/路径完全相同。
- 椅背、支撑面、被扶手/抱枕/毯子遮挡的布面属于推测。绑带仅有源图可见段可作原像素证明，不保证遮挡连接代表真实产品结构。
- 独立坐垫在原位替换通过；完全移走椅架或重新摆放流苏时，推测接缝和细边仍需设计人员检查。核心零差异不代表整张商品或所有边缘均为原像素。
- 图1生成椅架和坐垫各使用了初次加一次重试，未超过上限；后续接缝修整在 Photoshop 中完成并登记来源。

## 自动检查与证据位置

专项测试 33 passed；整仓 103 passed、36 subtests passed（12.65秒）。skill-creator 格式校验、独立 SHA-256 对照和 Node 模块语法检查通过。

输入、PSD、透明素材与逐图报告保存在工作区 output/image-to-editable-psd/，不提交至技能仓库。最终索引为 delivery-index.json；技术证据为 evidence/final-technical-audit.json，可靠性为 evidence/reliability-final.json，独立复测为 evidence/layering-skill-retest-20261117-v03.*。

## 2026-12-09 优化与回归记录

- **执行器与哈希优化**：`sha256.js` 改写为零拷贝分块实现；`executor.psjs` 补齐 `toFileUrl()` 路径段 URL 编码、修复 `autoSubject` 双重 SO 包装及复合 SO `opacity`/`visible` 时序、消除 `Arial-BoldMT` 与 `replaced-cushions.png` 硬编码。
- **排版与原生原语升级**：文字默认切为 `fitMode: "proportional"` 等比拟合（支持 `align`、`tracking`、`dropShadow`，保留显式 `stretch`），改字还原不再二次缩放；新增声明式 `nativeOp: "contentAwareFill"` / `"sourcePatch"`、`qa.alphaProofs`、`qa.isolateEditChecks` 与多任务批处理执行。
- **探测与 CLI 补全**：新增 `photoshop/probe.psjs` 与 `job.py` 子命令 `emit-probe`（能力验证 + `fonts.json` + 粗框 `autoCutout`）、`emit-batch`、`start-attempt`、`fit-transform`、`compare-diff`、`set-status`；`validate()` 补齐跨 PSB 作用域依赖与 `pixel+asset` 拦截。
- **触发机制实测（Windows Photoshop 2027）**：直接向 `Photoshop.exe` 传 `.psjs` 命令行参数不会静默执行，COM `Photoshop.Application` 易挂起；仍通过 File > Scripts > Browse 运行，并用 `emit-batch` 减少界面交互次数。
- **自动检查结果**：`image-to-editable-psd` 专项测试 40 passed（含 Node JS 语法与行为合约测试）；整仓 125 passed、54 subtests passed。新增 Photoshop 原语（`contentAwareFill`、`sourcePatch`、`probe.psjs`、`alphaProofs`、`isolateEditChecks`、`emit-batch`）尚待在 Photoshop UI 中执行实机端到端回归。
