# job.json v1

路径全部使用绝对路径；输入文件不可变。`schemaVersion=1`，`jobId` 由初始化生成。`source` 包含复制后的路径、原路径、SHA-256。`canvas` 包含原宽高、模式、颜色策略。`outputDirectory` 是任务根，`runDirectory` 是新版本目录，`psdOutput` 是本次 PSD，`resumePsd` 可选。

`elements` 按从下到上顺序构建，子元素同样从下到上。每项必须有唯一 `id`、`kind`，可选 `name`、`visible`、`opacity`、`export`（相对本次 runDirectory）。

| kind/来源 | 必填或常用字段 | 结果 |
|---|---|---|
| group | children | 原生组 |
| text | text,font,fontSize,color,bbox；可选 align/justification,fitMode,leading,tracking,outline,dropShadow | 原生文字；默认 `fitMode="proportional"` 等比缩放并按 `align` 对齐到 `bbox`（`fitMode="stretch"` 保留双轴拉伸） |
| solidColor | geometry=ellipse/rectangle,bbox,fill,stroke,strokeWidth | 原生形状；fill=null 不填充 |
| solidColor path | geometry=path,paths | 各子路径 points、closed；点为 [x,y] 或 {anchor,left,right} |
| smartObject + asset | asset,transform | 完整原素材嵌入后配准（`pixel` 不可配 `asset`） |
| smartObject + crop | crop=[l,t,r,b] | 原图区域复制并独立嵌入 |
| smartObject 无来源字段 | mask | 复制隐藏原图、保留 RGB，蒙版限定可见区 |
| smartObject/pixel + `nativeOp:"contentAwareFill"` | fillMask；可选 sourceElement,colorAdaptation,mask | 复制源层并在 `fillMask` 内执行 Photoshop 原生内容识别填充 |
| smartObject/pixel + `nativeOp:"sourcePatch"` | crop,offset=[dx,dy]；可选 sourceElement,mask | 从源层复制 `crop` 区域、平移 `offset` 并用 `mask` 融合 |
| smartObject + children | children | 组装后封装为嵌入式 PSB；`opacity`/`visible` 在封装后应用 |

`clipTo` 引用已经建好的同父组原生形状底层，仅用于普通图层，不能用于组。场景组使用 `vectorMask: {bbox:[l,t,r,b]}` 或闭合 `points`，形成可直接编辑的原生矢量蒙版。依赖检查按作用域校验：主 PSD 图层不能引用已封装进其他复合 SO 内部 PSB 的子图层。

复合智能对象可设置 `outerMask`，语法同 `mask`，在封装 PSB 后加到外部 SO 上。替换内容仍受商品轮廓限制；只在 PSB 内部加蒙版不能保证整层替换时的边界。

蒙版 `mask`（以及 `outerMask`、`fillMask`）：`subject` 先载入辅助层透明度；`all` 选全图；`regions` 按顺序使用 `type=polygon/rect/ellipse`（points/box），mode 为 add/subtract/intersect。随后可用 `intersectSubject`、`colorRange`（Photoshop 原生描述符，只允许登记区域中的颜色过滤）、`colorExpand`、`invert`、`expand`、`contract`、`feather`。初始区域不能用 subtract/intersect 表示从空选区做差。

`autoSubject=true` 调用 Photoshop 主体选择并将蒙版应用到图层；`kind="smartObject"` 时只封装一次嵌入式 SO（不双重套娃），`kind="pixel"` 时保持像素层。可用 `subjectBox` 限制范围，必须视觉检查选中的是目标商品。

`assets` 是 ID 到素材记录的映射：`status=ready`、path、sha256、width、height、mode、alpha、provenance、attempts。生成记录含每次 prompt、工具输出路径、检查结果；最多两次。通过 `job.py start-attempt` 登记并强制上限。

`qa` 字段：
- `qa.editSmartObject`：指定实际缩放还原与进入 PSB 编辑测试的 SO。
- `qa.views`：`{name,hide:[稳定ID...]}` 列表，用于隐藏图层后的补全核查。
- `qa.replaceSmartObjects`：需要整块替换测试的商品 SO 列表（必须有外部蒙版），默认导出至 `qa/replaced-targets.png`（可用 `qa.replacementOutput` 自定义相对 `.png` 路径）。测试在 PSB 中隐藏原内容并加入不透明蓝色填充，检查内部与 `qa.replacementProbePoints` 采样点均变蓝后导出预览再还原。
- `qa.alphaProofs`：`"auto"`（对本次导出的全部透明资产）或相对路径列表，自动在深底 `[32,40,50]` 和浅底 `[244,244,244]` 下生成 `qa/alpha-<stem>-dark/light.png`。
- `qa.isolateEditChecks`：`[{target, changedBox?, unchangedBoxes?, color?}]` 列表，编辑 `target` 前后自动导出 `qa/isolate-<target>-before/after.png`，供 `job.py compare-diff` 验证修改隔离性。

遮挡关系另记 `occlusion`，限制记 `limitations`，人工视觉结论记 `acceptance`。

阶段输出包含 schemaVersion、jobId、sourceHash、stage、status、completed、checks、outputs、layers、error。`layers` 记录 Photoshop 真实类型、父组、边界、文字、SO 源尺寸和链接属性。运行器在最终保存之后对每个输出计算 SHA-256；Python 合并时独立复算，缺少执行时哈希的现代阶段不得封存。

## CLI 命令一览

```powershell
python <skill>/scripts/job.py init <img1> [img2...] --output <dir>
python <skill>/scripts/job.py inspect <image.png>
python <skill>/scripts/job.py validate <case>/job.json
python <skill>/scripts/job.py start-attempt <case>/job.json <asset_id> --prompt "<prompt>"
python <skill>/scripts/job.py fit-transform <w> <h> <l> <t> <r> <b>
python <skill>/scripts/job.py prepare <case>/job.json [--resume <recovery.psd>]
python <skill>/scripts/job.py emit <case>/job.json [--output <run.psjs>]
python <skill>/scripts/job.py emit-batch <case1>/job.json <case2>/job.json [--output <batch.psjs>]
python <skill>/scripts/job.py emit-probe --mode capability --output-dir <dir> [--source <img.png>]
python <skill>/scripts/job.py emit-probe --mode subjects --source <img.png> --boxes <boxes.json> --output-dir <dir>
python <skill>/scripts/job.py merge <case>/job.json <result.json>
python <skill>/scripts/job.py compare <original.png> <composite.png> <protected-original.png>
python <skill>/scripts/job.py compare-diff <before.png> <after.png> --changed-box l,t,r,b --unchanged-box l,t,r,b
python <skill>/scripts/job.py set-status <case>/job.json accepted|partial|failed [--note "..."]
```

最小声明片段（其他字段由 init 生成）：

```json
{
  "elements": [
    {"id":"background","kind":"smartObject","asset":"clean"},
    {"id":"copy.title","kind":"text","text":"Editable title","font":"Arial-BoldMT","fontSize":40,"align":"left","fitMode":"proportional","bbox":[50,40,450,90],"color":[255,255,255]}
  ],
  "qa":{"editSmartObject":"background","alphaProofs":"auto","views":[{"name":"no-copy","hide":["copy.title"]}]}
}
```

`prepare` 选择新版本目录并为恢复文件登记哈希；`emit` / `emit-batch` 将任务复制为 `stages/job-frozen*.json`，运行器只读取冻结快照。`merge` 验证快照证据与输出哈希，并为每个 PSD/恢复 PSD 写 `.psd.job.json` 收据（含可复用已完成 SO 及其导出素材）。

UXP 运行器内置零拷贝分块 SHA-256 实现（不复制整文件缓冲，避免大体积 PSD 内存翻倍）与 UXP 文件 URL 编码（兼容中文、空格及特殊字符路径）。
