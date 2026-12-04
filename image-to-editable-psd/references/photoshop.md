# 本地 Photoshop 实测注意事项

2026-11-17 在 Windows Photoshop Beta 28.2 实测。未来版本先跑能力闭环，不能按版本号推断功能一定可用。

- 原生「文字 → 转换为文本图层」能将部分烧录文字变成文字层；描边主标题可能漏检。当前执行器仅重建明确转录的原生字，不伪造自动转换调用。
- UXP 独立脚本通过 File > Scripts > Browse 运行。读取文件使用 UXP storage，Photoshop 写操作逐项 await。不要并发 batchPlay。
- Background 先复制解锁，再删除任务副本中的 Background，才能重命名隐藏参考。不可直接改原 Background 名。
- 从锁定参考复制区域时，创建临时解锁工作副本；不能对锁定原图直接 copyToLayer。
- `isClippingMask=false` 先检查当前值；本机已为 false 时再次设 false 会报错。
- 组不能裁切到下方图层；拼图场景用组上的矩形矢量蒙版。不要用空组/填充后的组反复试 `isClippingMask=true`。
- 本机采样颜色范围使用 `colorModel:0`；`colorModel:1` 返回空选区。不要加未验证的 `colors=sampledColors`，它会打开交互对话框。扩张颜色选区后再次与登记区相交。
- 新图层可能继承当前父组，必须显式 move 到目标组/根。恢复时也核对父组。
- 实测直接删除 pending 组会留下子层，导致旧智能对象被错误复用且缺少其内部导出。恢复时先递归删除该任务子树中的子层，再删父组，并检查所有旧 ID 消失。原检查点恢复测试须与正常运行的合成像素比较，不能只检查无重复 ID。
- 变换前显式 select 目标层；智能对象内部 PSB 打开时，select/get 同时指定 document ID 和 layer ID。
- createTextLayer 的 name 可能被内容覆盖，创建后再设置稳定名。改 contents 后复核文字几何，不只核对字符串。
- 路径使用 `new app.SubPathInfo()`、`new app.PathPointInfo()`；添加后用 pathItems.getByName 再 select。复杂曲线须检查实际渲染；可用细分轮廓点保持可编辑性。
- placeEvent 默认可能自动适合画布；读取 smartObjectMore.transform，将**完整素材尺寸**映射到目标变换，不能按可见 alpha bounds 计算。
- 奇数尺寸 SO 缩小 50% 再直接放大 200% 会因取整偏差改变尺寸。记录原始四角变换，以缩小后的真实变换计算还原比例，再恢复原始坐标；源内容尺寸必须保持不变。
- 缩放验收用临时 SO 副本，完成后删除；外部栅格蒙版随缩放会重采样，不能拿交付层反复缩放后只检查 SO 源尺寸。原图层保留原始蒙版。
- PSB 里新建层可能进入原有组。替换测试隐藏原图层后，要显式显示新内容及其全部祖先；用像素采样确认可见，再导出，不能把一张空白替换预览记为通过。
- 原图文字/线条清除可用 Photoshop 原生内容识别填充；先限制选区、登记接缝范围，并保留填充前后文件。生成补图的色调/纹理差异有时会留下字形轮廓，不能仅靠增加羽化验收。
- 导出孤立素材时保存并还原所有可见性；祖先裁切组需要暂时解除裁切，避免无底层时导出空图。
- 原像素 SO 的隐藏 RGB 可以保留完整图，但实际 alpha 必须有效。用棋盘格/深浅背景验证，不能只看不支持 alpha 的预览器。
- 文件对话框可能在快捷键之后延迟出现；重新观察。Windows 路径使用单个反斜杠分隔，不要使用正斜杠或双重转义后的字面双反斜杠。

官方资料：

- [Convert text to layers](https://helpx.adobe.com/photoshop/desktop/text-typography/get-started-with-text/convert-text-to-layers.html)
- [UXP scripting](https://developer.adobe.com/photoshop/uxp/ps_reference/media/uxpscripting/)
- [batchPlay](https://developer.adobe.com/photoshop/uxp/ps_reference/media/batchplay/)
- [Selection](https://developer.adobe.com/photoshop/uxp/ps_reference/classes/selection/)
- [CharacterStyle](https://developer.adobe.com/photoshop/uxp/2022/ps-reference/classes/characterstyle)
- [Layer](https://developer.adobe.com/photoshop/uxp/ps_reference/classes/layer/)
