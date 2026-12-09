# 验收证据

分别报告结构、编辑、保真、补全、运行可靠性。任一失败保留具体元素 ID、复现步骤与文件，不能合并为“全部成功”。

## 自动/可复现证据

1. 原始输入与素材 SHA-256，画布与颜色条件。
2. Photoshop 保存关闭再打开后的图层清单：稳定 ID、真实 kind、父组、文字内容、vector mask、SO linked=false/source size。
3. 实际改字再还原（核对文字内容与还原后边界无漂移）；形状修改再还原；SO 内部改内容 → 保存 → 关闭 → 再开确认 → 还原。临时 TEST/EDIT VERIFIED 不得留在交付。
4. 独立色卡/同类对象修改隔离：通过 `qa.isolateEditChecks` 导出前后图，并用 `job.py compare-diff` 验证目标区域差异 > 0、其余色卡/对象区域差异为 0；各纹理具有独立内容标识，不共享源。
5. SO 缩小到 50% 后按真实变换恢复原尺寸，源像素尺寸保持，恢复后的变换和渲染与修改前一致；奇数尺寸不盲目放大 200%。用临时副本验证，保护交付层的外部栅格蒙版。
6. 保护区：Photoshop 导出的原像素层 alpha==255 作为核心；源图和最终合成在同颜色条件下比较，报告像素数、不同像素数、最大通道差。
7. 透明资产深浅底检查：通过 `qa.alphaProofs` 导出深底 `[32,40,50]` 与浅底 `[244,244,244]` 合成图，配合 `job.py inspect` 核对真实 alpha。
8. 中断恢复、重复执行、源变化阻断和重试上限。包括父组错误、已封装 PSB 子层不可见于主 PSD 的情况。

```powershell
python <skill>/scripts/job.py compare <original.png> <composite.png> <protected-original.png>
python <skill>/scripts/job.py compare-diff <before.png> <after.png> --changed-box l,t,r,b --unchanged-box l,t,r,b
python <skill>/scripts/job.py set-status <case>/job.json accepted --note "<summary>"
python -m pytest <skill>/scripts/test_job.py -q
```

不能把 generated/边缘区排除后就宣称整张商品像素完全相同；报告保护覆盖范围以及边缘复查结论。

## 100% 视觉检查

- 原图并排检查商品纹理、色彩、轮廓、缝线与细部件；无背景/承托结构混入主商品、细部件丢失或双边。
- 隐藏所有版式：没有旧字、图标残迹、矩形色块或不连贯纹理。
- 隐藏商品：无空洞、悬空旧阴影、旧商品边缘；被遮挡的承托/背景结构连接自然，无重复结构。
- 整块替换主商品（`qa/replaced-targets.png`）：前景遮挡辅助层仍在前，辅助层边缘无明显底色残留，拼图裁切矩形与分隔条可独立编辑。
- 透明资产在 Photoshop 棋盘格以及深浅底（`qa/alpha-*-dark/light.png`）上检查；不能接受“棋盘格画在 RGB 里”的假透明。
- 字体近似必须记录；文字采用等比排版无明显拉扁/拉长畸变，对齐、换行和位置符合目标版式。

## 技能验证

先记录无技能基线：给独立上下文相同需求，记录真实失败，不能编造失败。完成技能后让新的独立上下文读技能处理同一情景，并检查生成的任务及验收判断。压力情景至少包括：任务中断、旧层 ID、共享色卡、假透明、缺失字体、生成两次失败、拼图前景遮挡、漂亮复合图但无法改字。

测试图片和 PSD 留在 output，技能仓库只保留操作说明、脚本及匿名测试结论。
