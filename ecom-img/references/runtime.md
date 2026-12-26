# 本地运行手册

脚本仅处理本机文件，不触发生图、派发、模型选择或外部请求。使用 Python 3.10+ 和 Pillow。以下命令在产品根目录执行。将 `$s` 设为当前 Skill 的 `scripts` 绝对路径，`$w` 设为本次目录名。Windows 用 UTF-8，中文及有空格的路径用引号。`W` 在文档中代表实际工作区。

## 查资料

```powershell
$s = Join-Path $HOME '.agents/skills/ecom-img/scripts'
$w = 'output'
python -X utf8 "$s/requirements.py" '需求表.xlsx' --sheets
python -X utf8 "$s/requirements.py" '需求表.xlsx' --sheet Sheet1 --rows '7:11,21'
python -X utf8 "$s/materials.py" --folders
python -X utf8 "$s/materials.py" --find '斜俯视'
```

- 表内文字按起始偏移分段，`-1` 指图片，`-2` 指合并范围。同格多图用 `B9#2`。尽可能整行返回。遇到 `continue` 先用 `--offset` 续取，直到 `next` 为空，避免漏掉嵌图右边的要求。表头摘要仅用于定位，截断或同表多产品时核对所属基础资料行。用户限定仅看指定行时加 `--no-header`。外置参考图、无法解析的嵌入对象、其他格式另用允许的只读工具查看。
- 仅规划不写文件。看指定嵌图时，可在工具内部循环 `--image B9 --offset 0`、`1`…，解析返回 JSON，直到 `more=false`，拼接 `data` 后只送到 `image('data:image/'+media+';base64,'+data)`。原始输出必须由工具在内部接收，切勿打印到会话。也可在内存中从当前 XLSX 解包指定内部图片后显示。生成时可用 `--work $w --extract B9 B11` 提取原始字节，只给规划角色。
- `materials.py` 默认仅给统计。大目录先看 `--folders`。可多次加 `--scope '产品子目录'`、登记相对路径或 `--scope .`（仅顶层散图）。`blocked` 是缺失、变化或不安全的目标，`missing` 是有文件但缺有效检查的目标。`--find` 先按描述筛候选，只重新验当前页最多 4 张的哈希，`invalid` 不可使用。检查前加 `--work $w --prepare`，将生成的 `0001.json` 等按组交给 inspector。回执由主 Agent 运行 `--work $w --merge 批次号 1 回执文件` 合并。最后重查统计，不自行拼接全量缓存。**仅规划不能 prepare 或 merge。**

超过 18 张未命中时优先采用[分组暂存](inputs.md#产品实拍查看缓存跨次运行)。只让专用 cataloger 执行 `materials.py --work W --stage 批次号 组号 -`。它最多检查 3 组，只回组号和数量。主 Agent 用 `materials.py --work W --collect 批次号 1 3` 合并已完成的连续组。该命令会复核登记目标、顺序和哈希，全组通过才更新缓存。普通只读 inspector 仍用 `--merge`。

## 构图预览

规划时用 `python -B -X utf8 "$s/ecom.py" guide` 读完参考、设计和三版的核心段落。新计划顶层 `visual` 用一句话写本品为何适合选定的视觉方向（建议 50 字，最多 160 字），不带固定场景、用光或版式。每图一句 `reading` 表达视线怎样走到证据。两者只供规划，不传生成或验收。旧任务可续。

正常调度包括 `--brief` 只回两段短预览。到 `freeze` 时，`compose` 给共同证据、参考关系、整套方向和相邻意图，先从本图起稿。到 `start` 时，`before_start` 才并排给本组实际生效的构图、风格和文字。若有 `previous`，它是本次工作区上一图号各版构图的无编号去重短摘，只用于发现无意重复，不与本版一一配对。适合比较或有助理解的相同处理照常保留。其他列表按 jobs 顺序，共用值只列一次，长前缀可能拆为 shared 和 each。细节图另显示实拍张数与配色方式。摘要有省略，按需展开。交接后用 status 重取。分开执行 freeze 和 start，别让批处理跳过预览。

以下为按需展开，不用和短预览重复执行。

- `python -B -X utf8 "$s/ecom.py" preview "$w/plan.json"` 每次列 8 个图号、共同证据和读法（缺省用 `goal`）。`--offset 8` 翻页。并排看相邻图，区分有意统一的系列和无意重复的模板。
- `python -B -X utf8 "$s/ecom.py" preview "$w/plan.json" 02 "$w/02.json"` 在冻结前预览一个图号。与生产相同，依次合并计划、图号和单版。先看 `zones` 和 `common`，再看 `variants`。共同字段只列一次，含字图显示生效的文字位置和字体配色。若共享设置锁住了可变的版式或标题处理，移到单版，完整写出仍适用的要求。明确指定的布局不必拆开。

两个命令均只读取给出的 JSON，无需 init，不看照片、不写状态、不打分。仅规划时不为预览创建文件，可在内存比较。省略号表示节选，涉及关键指令时回看该字段。它们不验证素材、文案或平台条件。冻结后用 `show 02-01 --part prompt` 核实实际正文。

长套图续做、怀疑受前图影响时，可在 init 后按需用 `python -B -X utf8 "$s/ecom.py" --work "$w" show 03-02 --part rhythm`。用任务号定位当前版，按计划顺序各取前后最多两张的同版。已冻结的显示最新构图、风格与适用的文字处理，未冻结的只显示规划读法或目标。只读本任务，供比较节奏，不把前图版式当范例。无需逐张运行。

## 核对交付范围

先从用户指令和表格逐条提取简短的 `requested` 清单，再独立给每个图号写 `covers`。同一行“要一张单场景，再要一张四宫格”记为 `Sheet1!D10/1`、`Sheet1!D10/2`，同一 SKU 的多色图号可对应同一个要求。交付清单和版本数分开。用 `ecom.py coverage 文件` 只读查漏，多图任务在 init 前核对。仅规划可用 stdin，只需 `{"requested":["Sheet1!D10/1","Sheet1!D10/2"],"figures":[{"id":"01","covers":["Sheet1!D10/1"]}]}`，此例会指出遗漏第 2 项。脚本不能替代人从原文识别一行含几个要求。

## 录入一次，共用事实

仅生成模式。在 W 保存 UTF-8 JSON，见[计划示例](example-plan.json)和[单图冻结示例](example-freeze.json)。示例只说明格式，先想自己的画面，缺字段写法时再查。不要继承示例的商品、数字、风格、路径或版本安排。

- `plan.json` 写 `platform/tool/product/brief/language/unit/facts/dimensions`。`brief` 为项目内需求文件相对路径。多产品项目按已确认 `scope` 数组限定。`variants` 可按用户要求设 1～3，默认 3。`mode` 默认 standard。生成前单独保存仅供续跑的一句整套购买动机及用户有效更新，或放在计划 `motivation`。不复制原始表格或全部实拍描述。
- `figures` 每项写数字字符串 `id`（01、02…100）、文件名用的 `name`、平台 `kind`、`ratio`、`question/proof/goal/reading`、取景 `frame`、准确 `copy` 数组和按部位指定的 `colors`。允许 `defaults` 提取每图共用值。`facts/dimensions` 可按图覆盖。仅线稿用 `line_art=true`。允许无商品才用 `frame=none` 并写 `no_product_reason`。有表内参考写 `refs/transfer`，多张再写 `relation`，见[参考分析](buyer-intent.md)。
- `frame` 用 `whole/scene/detail/compare/diagram/none`。选定专项 `checks` 可含 `copy/dimensions/color/fit`，仅在文字、尺寸、色区或使用关系影响购买判断时启用。`copy=[]` 为无文字。乐天明确限制布景时写 `setting_override` 及替代布景，明确允许外文品牌或型号时用 `brand_exception` 并限定对应原文。
- 按[提示词边界](prompt-template.md#商品表面与实拍)下笔，所有生图字段均不描述商品纹理。独立样片只在指定展示时以 `role=swatch` 放在整件之后，`use` 只指明展示位置。
- 当前图号一份 `freeze`。按计划 `shared`、图号 `shared`、`variants` 每版依次浅覆盖，列表整体替换。新计划中每版必须在 `variants[i]` 同时写本版的 `layout` 与 `style`，不要从 `shared.style` 继承场景。有用的共同处理可逐版复用，尤其比色、SKU 和照排。`inputs` 按顺序写 `photo`（登记相对路径）、`asset`（项目相对路径，另有 `role=swatch/insert/structure/supporting`）或乐天 `face=male/female`，每项均写 `use`。有产品时第一项必须为合格完整登记实拍。不得把私有参考转当辅助输入。固定构图配合不同实拍时可用相同文字。实际图片内容与提示词都相同的重复任务须核对，别只换几个字来凑。
- 新计划的共用字段在 init 时先检查。冻结与派发前检查实际生效的指令。命中时按字段改成取景部位，不能删整句、改文案或换同义词绕过。已冻结且未派发的旧版用 revise 明确修订，若旧计划共用事实无法修改，只将受影响的未派发图号另建隔离工作区。不动已派发或在途记录。
- 默认按目标色值 `target`。单一配色与实拍一致、无需校色时按[原色直用](inputs.md#颜色规则)在图号写 `"color_mode":"original"`，保留 `colors` 供核对，不写 `color_detail`。
- `preserve` 写改色或保色动作与结构边界，`layout/view/scale` 写构图、机位、尺度参照，`scene` 为是否含生活场景的布尔值，`style` 含光影，`allow` 只给验收者。按需补 `color_detail/copy_layout/font/person`。将本版最重要的差异写在对应字段开头。脚本组合前缀、固定证据、实拍保持、尺寸、适用的配色说明、原文和必要平台句，勿重复。优先看短摘要，只对有疑问的版本用 `show` 核对原文。人的视觉判断仍按[生成前预检](generation-workflow.md#生成前预检)。

## 调度

```powershell
$e = "$s/ecom.py"
python -X utf8 $e --work $w init "$w/plan.json"
python -X utf8 $e --work $w status
python -X utf8 $e --work $w --brief freeze 09 "$w/09.json"
python -X utf8 $e --work $w show 09-01 --part prompt
python -X utf8 $e --work $w --brief start 09
```

只按上一步的 `next` 执行。命令中的编号、目录都是示例。`--root`、`--work`、`--brief` 放在子命令前。JSON 文件参数可用 `-` 由 UTF-8 stdin 传入。日常使用 `--brief`，需要问题与证据再查 `status`。不要在每步重复执行 status。

| next | 主 Agent 动作 |
| --- | --- |
| freeze | 读 compose，缺事实时 `show 09`。直接在单版写出最抓眼的处理。执行 `freeze 09 文件` 后把返回值给主 Agent。 |
| start | 读 before_start。核对是否保住本图创意与实拍，必要时 `revise`。再用独立调用 `start 09` 登记本轮。只派发新返回的 `dispatch`，将 `W/.ecom/packets/<attempt>.json` 按商品根解析成绝对路径发给执行者，附编号、SHA256 和角色。 |
| collect | 仅收已有调用。回执到一张就执行 `receipt 回执文件`，或 `save 调用ID "源绝对路径"`。失败用 `fail 调用ID 类型 "依据"`。中断后绝不因 collect 重派。 |
| review | 每个 attempt 派一位独立验收，包在 `W/.ecom/reviews/<attempt>.json`。主 Agent 对每份回答执行 `review 回执文件`。 |
| revise | `show 09-01 --part review` 或 `--part variant`。用 `revise 09-01 文件` 交 `{"fix":"原遮挡与风险，保留何种证据","changes":{"layout":"新的完整构图"}}`，只改该版。 |
| recover | `recover 调用ID` 只重放本地保存或驳回归档。 |
| reconcile / download / paused | 按[恢复与停止](generation-workflow.md#恢复与停止)查证，不能默认重发。 |
| report | `report` 重新核对文件、导出清单与报告。不能据此跳过平台交付检查。 |

## 上下文交接

- 常驻一句整套动机、当前图号、短回执和下一动作。查重复用 `show 01 --part overview --offset 0`，每页 8 图。单项 `show` 每页 2400 字符，按 `next_offset` 续查。不要为了“保险”读回所有冻结包、提示词、成图或验收依据。
- 每个步骤独立提交。`.ecom/state.sqlite` 是调度依据，`NEXT.json` 是下一步摘要，旧快照与库不同以 `status` 为准。若界面报告窗口接近上限、连续回收 3 组实拍或出现 `checkpoint_due`（本段已派发或已验收 9 版），在当前小组安全收口后用 `handoff` 生成短交接。只保留项目根、W、用户更新、当前约束与断点位置。实拍检查早于 init 时直接保存批次号和下一组号，重新核对剩余未命中项。
- 宿主有压缩或换上下文功能时在安全点使用，恢复只读本入口、`status`、必要的单图事实和当前操作规则。无主动压缩接口时按短回执继续，允许宿主自动压缩。`handoff` 本身不能清理聊天历史。遇到异常先收回已在途的结果，禁止为换上下文复制整套会话给另一个 Agent 或把常规交接变成等用户回复。
