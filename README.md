# SKILLS

## 首次安装 ecom-img

把下面这句话发给 Codex。

```text
请按 https://github.com/ExpertSneeker/SKILLS 的 README 首次安装并验证 ecom-img。
```

### 给 Codex 的安装说明

收到首次安装请求后，直接完成以下步骤。只安装电商商品图工作流及其依赖，保留用户已有的配置和文件。已有安装只检查，不执行更新。

1. **获取仓库。** 检查 Git 和 GitHub 访问权限，缺少 Git 时先安装。将 `https://github.com/ExpertSneeker/SKILLS.git` 的默认分支克隆到用户可写的固定目录，例如 `~/SKILLS`。已有同源仓库时直接复用。若目标目录另有用途，另选空目录。安装后保留仓库，目录链接依赖它。
2. **准备环境。** 检查 Python 和 pip，缺少时按系统环境补齐。推荐 Python 3.10+，用同一解释器检查 Pillow 及当前脚本的其他依赖。缺包时优先在用户级或独立环境安装，例如 `python -m pip install Pillow`。记录解释器路径。默认生图需要 Codex 的自定义子代理和内置 ImageGen 能力。第三方生图服务按需配置。
3. **安装 Skill。** 读取当前版本的 [ecom-img](ecom-img/SKILL.md) 和 [init-2560px-images](init-2560px-images/SKILL.md)。在 `~/.agents/skills/` 下分别建立指向仓库同名目录的链接。Windows 使用目录联接（Junction），macOS 和 Linux 使用符号链接。无需把整个仓库放进 Skill 目录。
4. **安装子代理。** 从 [agents/codex/](agents/codex/) 选取商品图工作流使用的角色（当前为 `product_image_*.toml`），逐个链接到 `$CODEX_HOME/agents/`，未设置 `CODEX_HOME` 时使用 `~/.codex/agents/`。文件链接不可用时仅复制所需文件。角色、模型与推理强度以本次安装版本的 TOML 为准，保留其他角色和全局设置。
5. **验证并报告。** 核对两个入口的 `SKILL.md`、角色文件及其来源。在仓库根目录执行下方离线检查，`python` 替换为实际解释器。汇报安装目录、提交号、已安装组件和检查结果。若当前会话看不到新组件，标注待验证，提示用户开启新会话检查，必要时重启 Codex。

```sh
python -B -X utf8 -c "from PIL import Image, ImageOps; print(Image.Resampling.LANCZOS)"
python -B -X utf8 init-2560px-images/scripts/prepare_product_photos.py --help
```

遇到同名入口，指向正确或内容一致就复用。若指向其他目录或内容不同，保留原文件并报告冲突。安装验证期间不读取商品素材、不初始化图片、不调用生图服务。

### 安装后开始使用

在商品目录打开新会话。首次处理原始实拍时，先发送 `使用 $init-2560px-images 初始化当前商品的实拍图。` 已有有效清单可跳过。随后可发送 `使用 $ecom-img，按当前目录的需求表规划 TEMU 主副图，暂不生图。` 平台按实际需求替换。

配置说明见 Codex 官方文档中的 [Skills](https://developers.openai.com/codex/skills/) 和 [Subagents](https://developers.openai.com/codex/subagents/)。

## Skill 路由

- [ecom-img](ecom-img/SKILL.md)：用需求表与登记的产品实拍，规划／编写提示词、生成 Amazon、TEMU 或乐天（Rakuten）成套商品图片，或恢复已有调用。仅规划不调用生图、不初始化、不创建或修改生产状态；事实不完整的提示词是草案。
- [init-2560px-images](init-2560px-images/SKILL.md)：用户明确调用时，使用预处理脚本从 JPG/JPEG/PNG 原图建立 2560px 副本与清单。它保持显式调用；ecom-img 缺清单时不得自动补建或读取原图。
- [codex-imagegen](codex-imagegen/SKILL.md)：任何非 Codex 的 Harness/Model 在需要生成或编辑位图且用户未指定其他工具时，默认调用本机 Codex CLI 的内置 `image_gen`。Codex 自身禁止使用本 Skill。
- [human-realism-repair](human-realism-repair/SKILL.md)：仅用 Codex 内置 `image_gen` 处理 AI 人物图：按具体的长相描述重新生成头部（脸与发型），修复清楚可见的肢体结构错误，其余画面保持不变。每张图冻结三版不同的提示词，由三个全新 `human_image_repairer` 各生成一版；主 Agent 保存到原图同目录下的 `人物修复` 并逐版验图。

ecom-img 的生成模式需具备需求表、真实尺寸、有效清单及适用的颜色、平台、视觉与工具合同。三版分别直出交付，不验图、不选 FINAL；来源与文件完整性仍须确认。TODO 仅作历史决策与未决事项记录，不作为运行指令。

## 其他 Skill 与手动安装

下面的示例面向需要手动配置多个 Skill 的用户。单独安装 `ecom-img` 时，完成上面的首次安装步骤即可。

### Skill 安装位置

四个 Skill 分别链接到 `~/.agents/skills/ecom-img`、`~/.agents/skills/init-2560px-images`、`~/.agents/skills/codex-imagegen` 和 `~/.agents/skills/human-realism-repair`，目标是本仓库对应目录；不再在 `~/.codex/skills` 中建立这些入口。`codex-imagegen` 还需要暴露给 Claude Code 与 Gemini/Antigravity，按 [codex-imagegen/references/installation.md](codex-imagegen/references/installation.md) 建立额外链接。

Windows PowerShell 在仓库根目录执行，使用目录联接（Junction）。若目标已存在，先核对内容与链接指向，不覆盖真实目录：

```powershell
$skillRoot = Join-Path $env:USERPROFILE '.agents\skills'
New-Item -ItemType Directory -Path $skillRoot -Force | Out-Null
New-Item -ItemType Junction -Path (Join-Path $skillRoot 'ecom-img') -Target (Resolve-Path .\ecom-img).Path
New-Item -ItemType Junction -Path (Join-Path $skillRoot 'init-2560px-images') -Target (Resolve-Path .\init-2560px-images).Path
New-Item -ItemType Junction -Path (Join-Path $skillRoot 'human-realism-repair') -Target (Resolve-Path .\human-realism-repair).Path
```

macOS / Linux 对应建立 `~/.agents/skills/<Skill 名称>` 到仓库同名目录的软链接。迁移旧安装时，将 `.codex/skills` 中这些旧链接移出加载目录；不要删除其指向的 Skill 源文件。

### 自定义 SubAgent

角色定义及默认模型见 [agents/codex/](agents/codex/) 下的 TOML 文件。只安装商品图工作流时，按上文逐个安装所需角色。

如需加载仓库的**全部角色**，且个人 `agents` 目录尚不存在，可在仓库根目录执行下方对应命令。已有目录时保留其内容，逐个添加需要的角色。

Windows PowerShell 使用目录联接（Junction），无需管理员权限：

```powershell
$agentSource = (Resolve-Path .\agents\codex).Path
$codexRoot = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $env:USERPROFILE '.codex' }
New-Item -ItemType Directory -Path $codexRoot -Force | Out-Null
New-Item -ItemType Junction -Path (Join-Path $codexRoot 'agents') -Target $agentSource
```

macOS / Linux 使用目录软链接：

```sh
codex_root="${CODEX_HOME:-$HOME/.codex}"
mkdir -p "$codex_root"
if [ ! -e "$codex_root/agents" ] && [ ! -L "$codex_root/agents" ]; then
  ln -s "$PWD/agents/codex" "$codex_root/agents"
else
  printf '%s\n' 'agents 已存在，请保留原目录，按需逐个安装角色。' >&2
fi
```

链接整个 `agents` 目录后，通过个人目录创建或编辑角色也会改变本地仓库。移动仓库后需重建链接。

## 维护

- 待办：[TODO.md](TODO.md)
- 归档Skill：[Archive/](Archive/)
