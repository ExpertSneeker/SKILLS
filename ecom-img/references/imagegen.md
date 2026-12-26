# ImageGen

- Codex 使用 `$imagegen` 的内置 `image_gen`，先读该 Skill。只采用内置工具及其参数约定，冻结包已提供完整 prompt。禁止 CLI/API 回退、静默换工具或索取密钥。按[流程](generation-workflow.md)一版一个新 `product_image_creator`，只传本版包路径、编号与 SHA256。
- 在执行者自己的上下文逐一 `view_image` 查看所有实际输入。`prompt` 逐字传入，`referenced_image_paths` 按 Image N 顺序显式传本地绝对路径。零输入分支省略路径。禁止 `num_last_images_to_include`。每次一张，执行者不评图、不写共享清单。
- 本项目上限 5 张输入。实拍必须来自登记目标，不传反推专用参考、色值提取图或其他生成结果。超限先保留完整 edit target 和必要结构依据，非实拍且同角色的展示素材可按明确区域映射合并为已核实的拼版。仍超限就调整任务包，不能静默丢图或用失败调用探测。
- `start` 在调用前记录唯一 attempt、开始时间、目标、版本、输入和提示词哈希。正常回执 `{"attempt":"…","state":"generated","source":"明确源绝对路径","inputs":1}`。内置结果位于 `$CODEX_HOME/generated_images`，未设置时用 `~/.codex/generated_images`。目录可混有其他会话，绝不按时间、文件大小、排除其他调用或多调用的目录差集认领。
- 源必须是本次工具明确返回的 PNG。主 Agent 执行 `receipt` 或 `save`，只做可读性、来源、时间、哈希、尺寸与原字节核对。已返回但复制中断只用 `recover`。路径不明确先 `unknown`，根据同一调用的返回记录核对。技术替补只在已证实技术失败且仍有预算时独立执行一次。不得为取路径重发结果未明的请求。
