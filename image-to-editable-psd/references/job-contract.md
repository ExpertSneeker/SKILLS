# job.json v1

路径全部使用绝对路径；输入文件不可变。`schemaVersion=1`，`jobId` 由初始化生成。`source` 包含复制后的路径、原路径、SHA-256。`canvas` 包含原宽高、模式、颜色策略。`outputDirectory` 是任务根，`runDirectory` 是新版本目录，`psdOutput` 是本次 PSD，`resumePsd` 可选。

`elements` 按从下到上顺序构建，子元素同样从下到上。每项必须有唯一 `id`、`kind`，可选 `name`、`visible`、`opacity`、`export`（相对本次 runDirectory）。

| kind/来源 | 必填或常用字段 | 结果 |
|---|---|---|
| group | children | 原生组 |
| text | text,font,fontSize,color,bbox；可选 leading,outline | 原生文字；bbox 为目标可见字形边界 |
| solidColor | geometry=ellipse/rectangle,bbox,fill,stroke,strokeWidth | 原生形状；fill=null 不填充 |
| solidColor path | geometry=path,paths | 各子路径 points、closed；点为 [x,y] 或 {anchor,left,right} |
| smartObject + asset | asset,transform | 完整原素材嵌入后配准 |
| smartObject + crop | crop=[l,t,r,b] | 原图区域复制并独立嵌入 |
| smartObject 无来源字段 | mask | 复制隐藏原图、保留 RGB，蒙版限定可见区 |
| smartObject + children | children | 组装后封装为嵌入式 PSB |

`clipTo` 引用已经建好的同父组原生形状底层，仅用于普通图层，不能用于组。场景组使用 `vectorMask: {bbox:[l,t,r,b]}` 或闭合 `points`，形成可直接编辑的原生矢量蒙版。不要使新对象从当前活动层意外继承裁切或父组。

复合智能对象可设置 `outerMask`，语法同 `mask`，在封装 PSB 后加到外部 SO 上。替换内容仍受商品轮廓限制；只在 PSB 内部加蒙版不能保证整层替换时的边界。

蒙版 `mask`：`subject` 先载入辅助层透明度；`all` 选全图；`regions` 按顺序使用 `type=polygon/rect/ellipse`（points/box），mode 为 add/subtract/intersect。随后可用 `intersectSubject`、`colorRange`（Photoshop 原生描述符，只允许登记区域中的颜色过滤）、`colorExpand`、`invert`、`expand`、`contract`、`feather`。初始区域不能用 subtract 表示从空选区做差。

`autoSubject=true` 调用 Photoshop 主体选择并将蒙版封入 SO；可用 `subjectBox` 限制范围。必须视觉检查选中的是目标商品。

`assets` 是 ID 到素材记录的映射：`status=ready`、path、sha256、width、height、mode、alpha、provenance、attempts。生成记录应含每次 prompt、工具输出路径、检查结果；最多两次。`job.py start_attempt()` 可由调度 Python 调用，不会自行生成图片。

`qa.editSmartObject` 指定实际编辑的 SO。`qa.views` 是 `{name,hide:[稳定ID...]}` 列表。遮挡关系另记 `occlusion`，限制记 `limitations`，人工视觉结论记 `acceptance`。

`qa.replaceSmartObjects` 列出需要整块替换测试的商品 SO，必须有外部蒙版。测试在 PSB 中隐藏原内容并加入不透明蓝色填充，检查可见颜色后保存、导出父文档，再删除测试填充并恢复原可见性。可用 `qa.replacementProbePoints` 指定画布中的无遮挡商品内部坐标；这些点必须实际变蓝。原前景辅助素材核心像素与替换预览比较应不变。

阶段输出包含 schemaVersion、jobId、sourceHash、stage、status、completed、checks、outputs、layers、error。`layers` 记录 Photoshop 真实类型、父组、边界、文字、SO 源尺寸和链接属性。运行器在最终保存之后对每个输出计算 SHA-256；Python 合并时独立复算，缺少执行时哈希的现代阶段不得封存。输出文件缺失、源图变更、类型冲突都不能验收为完成。

最小声明片段（其他字段由 init 生成）：

```json
{
  "elements": [
    {"id":"background","kind":"smartObject","asset":"clean"},
    {"id":"copy.title","kind":"text","text":"Editable title","font":"Arial-BoldMT","fontSize":40,"bbox":[50,40,450,90],"color":[255,255,255]}
  ],
  "qa":{"editSmartObject":"background","views":[{"name":"no-copy","hide":["copy.title"]}]}
}
```

`prepare` 选择新版本目录并为恢复文件登记哈希；`emit` 将任务复制为 `stages/job-frozen*.json`，运行器只读取这个快照。结果记录快照哈希和元素/素材规格哈希，旧规格结果不能把新规格标记完成。合并保留旧阶段历史。二者分开，便于先检查冻结任务再操作 Photoshop。单个任务写入串行执行，不允许两个脚本同时修改同一个 job/PSD。

`merge` 验证完整阶段的快照证据、输出文件哈希，并为每个 PSD/恢复 PSD 写 `.psd.job.json` 收据（jobId、sourceHash、specHash、sha256）。恢复前必须先合并产生检查点的失败/完成阶段；缺收据、规格不同或文件改变则拒绝恢复。旧原型结果若没有冻结证据，只能保留为历史观察，不能标为当前完整阶段。

收据同时列出已完成的智能对象及其导出素材。只有自身及全部祖先均具备稳定名的 SO 才列为可复用；pending 祖先中的 SO 会随整个未完成子树重建。恢复时，`prepare` 校验并复制已封装 PSB 内部的保护区导出，登记 `resumeArtifacts`；执行器再次校验这些副本。尚未完成封装的对象正常重建。未指定 `--resume` 时先清除旧恢复字段，再验证新的全量规格。

UXP 运行器包含无外部依赖的 SHA-256 字节实现。源图、素材和恢复文件在执行前再次核对；Python 测试将该实现与 hashlib 的 UTF-8、二进制及填充边界样本逐个比较。
