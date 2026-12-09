# 本地 Photoshop 实测注意事项

2026-11-17 在 Windows Photoshop Beta 28.2 完成首轮实测；2026-12-09 在 Windows Photoshop 2027 补充触发机制实测。未来版本先运行 `job.py emit-probe --mode capability` 跑通能力闭环，不能按版本号推断功能一定可用。

- 原生「文字 → 转换为文本图层」仅作可选参考（描边主标题易漏检）；默认主路径先由 `emit-probe --mode capability` 导出 `fonts.json`，再按本机已安装字体重建原生文字，不伪造自动转换调用。
- UXP 独立 `.psjs` 脚本需通过 File > Scripts > Browse 运行；2026-12-09 实测 Windows 上直接向 `Photoshop.exe` 传入 `.psjs` 命令行参数不会静默执行，且 COM `Photoshop.Application` 易受前台/多实例影响挂起。多图任务请用 `job.py emit-batch` 合并为单次 `.psjs` 串行执行以减少界面交互。读取文件使用 UXP storage（通过 `toFileUrl()` 编码中文、空格及 `#`/`%` 路径段），Photoshop 写操作逐项 await，不要并发 batchPlay。
- Background 先复制解锁，再删除任务副本中的 Background，才能重命名隐藏参考。不可直接改原 Background 名。
- 从锁定参考复制区域时，创建临时解锁工作副本；不能对锁定原图直接 copyToLayer。
- `isClippingMask=false` 先检查当前值；本机已为 false 时再次设 false 会报错。
- 组不能裁切到下方图层；拼图场景用组上的矩形矢量蒙版。不要用空组/填充后的组反复试 `isClippingMask=true`。
- 本机采样颜色范围使用 `colorModel:0`；`colorModel:1` 返回空选区。不要加未验证的 `colors=sampledColors`，它会打开交互对话框。扩张颜色选区后再次与登记区相交。
- 新图层可能继承当前父组，必须显式 move 到目标组/根。恢复时也核对父组。
- 实测直接删除 pending 组会留下子层，导致旧智能对象被错误复用且缺少其内部导出。恢复时先递归删除该任务子树中的子层，再删父组，并检查所有旧 ID 消失。原检查点恢复测试须与正常运行的合成像素比较，不能只检查无重复 ID。
- 变换前显式 select 目标层；智能对象内部 PSB 打开时，select/get 同时指定 document ID 和 layer ID。
- createTextLayer 的 name 可能被内容覆盖，创建后再设置稳定名。文字拟合默认采用等比缩放（`fitMode: "proportional"`）+ 对齐（`align: left|center|right`），不默认非等比压扁字形；改 contents 验收还原时不再二次调用缩放，避免整数 bounds 取整漂移。
- QA 测试标记（如 PSB 编辑验证）通过 `resolveSafeFont()` 从 `app.fonts` 动态选取可用字体，不硬编码 `Arial-BoldMT`。
- `autoSubject: true` 在 `kind: "smartObject"` 时只执行一次 `newPlacedLayer`（避免双层 SO 套娃），在 `kind: "pixel"` 时保持像素层不强转 SO。复合 SO 的 `opacity`/`visible` 在封装 `newPlacedLayer` 后再设置。
- 路径使用 `new app.SubPathInfo()`、`new app.PathPointInfo()`；添加后用 pathItems.getByName 再 select。复杂曲线须检查实际渲染；可用细分轮廓点保持可编辑性。
- placeEvent 默认可能自动适合画布；读取 smartObjectMore.transform，将**完整素材尺寸**映射到目标变换，不能按可见 alpha bounds 计算。
- 奇数尺寸 SO 缩小 50% 再直接放大 200% 会因取整偏差改变尺寸。记录原始四角变换，以缩小后的真实变换计算还原比例，再恢复原始坐标；源内容尺寸必须保持不变。
- 缩放验收用临时 SO 副本，完成后删除；外部栅格蒙版随缩放会重采样，不能拿交付层反复缩放后只检查 SO 源尺寸。原图层保留原始蒙版。
- PSB 里新建层可能进入原有组。替换测试隐藏原图层后，要显式显示新内容及其全部祖先；用像素采样确认可见，再导出，不能把一张空白替换预览记为通过。
- 原图文字/线条清除与布料接缝修补已收编为 `nativeOp: "contentAwareFill"`（原生内容识别填充，默认开启 `colorAdaptation`）与 `nativeOp: "sourcePatch"`（原图采样偏移补片），直接声明在 `job.json` 中以保留快照与哈希追溯。
- 导出孤立素材时保存并还原所有可见性；祖先裁切组需要暂时解除裁切，避免无底层时导出空图。透明资产深浅底核查可直接配置 `qa.alphaProofs: "auto"` 自动导出。
- 原像素 SO 的隐藏 RGB 可以保留完整图，但实际 alpha 必须有效。用棋盘格/深浅背景验证，不能只看不支持 alpha 的预览器。
- 文件对话框可能在快捷键之后延迟出现；重新观察。Windows 路径使用单个反斜杠分隔，不要使用正斜杠或双重转义后的字面双反斜杠。

官方资料：

- [Convert text to layers](https://helpx.adobe.com/photoshop/desktop/text-typography/get-started-with-text/convert-text-to-layers.html)
- [UXP scripting](https://developer.adobe.com/photoshop/uxp/ps_reference/media/uxpscripting/)
- [batchPlay](https://developer.adobe.com/photoshop/uxp/ps_reference/media/batchplay/)
- [Selection](https://developer.adobe.com/photoshop/uxp/ps_reference/classes/selection/)
- [CharacterStyle](https://developer.adobe.com/photoshop/uxp/2022/ps-reference/classes/characterstyle)
- [Layer](https://developer.adobe.com/photoshop/uxp/ps_reference/classes/layer/)
