# TagForge Agent Guide

> 当前版本 `1.1.0`。本文件只记录现行事实，以源码和可运行测试为准。`docs/architecture.md`、`docs/gui-spec.md`、`docs/research-and-plan.md`、`docs/review-2026-11-03.md` 含有旧行数、旧测试数、未采用的设计提案、已修复缺陷及历史版本记录，不是现状清单。

## 运行与依赖

- Windows 10/11 64 位桌面应用：Python 3.10+、Tkinter、mutagen；不建库、不索引，音频文件是唯一数据源。
- 运行只依赖 `mutagen`。Pillow 仅在开发时生成测试封面/图标，以及运行时显示非 PNG 封面缩略图；未装时 PNG 仍由 Tk 直接显示，其余封面显示占位色块。打包命令排除了 `PIL`。
- 源码入口 `python -m tagforge.gui [目录] [--scale 1.25]`；`-s`、`--scale=` 等价，环境变量 `TAGFORGE_SCALE` 也可指定倍率。源码启动且未给目录时，若存在 `samples/DemoLibrary` 就默认打开；打包版不携带样例，启动后由用户扫描目录。
- `run.bat [目录] [--scale 1.25]` 依次找 `.venv`、本机 WorkBuddy 的 gui 环境、`PATH` 中的 Python，再检查 tkinter + mutagen。保持批处理为 ASCII。
- GitHub 最新 Release 为 `v1.1.0`，附件 `TagForge.exe` 单文件约 14 MB；构建产物不入库。

## 模块边界

| 文件 | 职责 |
|---|---|
| `tagforge/fields.py` | 13 个 canonical 字段、多值/数值/年份约定、`clean_patch`；只依赖标准库 |
| `tagforge/adapters.py` | ID3/Vorbis/MP4/APEv2 读写、封面、原始多值、技术探测；唯一直接依赖 mutagen 的业务模块 |
| `tagforge/naming.py` | 模板解析、正向渲染、反向正则、虚拟字段、初始模板猜测；只依赖 fields |
| `tagforge/library.py` | 扫描、详情、写入事务、快照/回滚/撤销、文件名生成预览、标题计划、重命名计划/执行 |
| `tagforge/gui.py` | Canvas 自绘窗口、事件/状态、原生 Entry 叠层、三个模态框、DPI/字体/图标 |
| `tests/` | 独立可执行测试与样例生成脚本，不要求 pytest |
| `tools/` | `entry.py` PyInstaller 入口、`make_icon.py` 图标生成、`publish_release.py` GitHub Release 上传 |

- 实际依赖：`gui → {library, naming, adapters}`，`library → {adapters, naming, fields}`，`adapters → {fields, mutagen}`，`naming → fields`。下层不得导入 GUI；GUI/业务层不得自行解析标签帧或复制格式分支。
- 统一字段为 `title artist album albumartist year track tracktotal disc disctotal genre composer comment cover`。`artist genre composer` 是仅有的多值字段；`track tracktotal disc disctotal` 是数值字段；UI 多值分隔符为 `"; "`（写入字符串时按 `;` 拆）。
- `year` 始终按字符串处理；`2013-05-17`、`2013/05`、`2013.05` 归一成 `2013`，其它无法识别值原样保留。纯数字编号归一为不含前导零的十进制。
- `record`：`path`（正斜杠）、`name`、`rel`（相对 root、正斜杠）、`dir`、`ext`（小写）、`size`、`mtime`、`engine`、`fields`（仅非空 canonical 文本值，不含 cover）、`has_cover`、`error`。封面字节不进 record。

## Patch 与格式适配

- `clean_patch` 后的高层 patch 语义：键缺失 = 不改；普通字段值 `None` 或空串 = 删除；有值 = 写入/补空。`cover` 的 `None`/空值 = 不改，删除必须显式使用 `"remove"`。
- `mode` 只接受 `overwrite`（覆盖并允许删除）或 `fill`（目标字段已有值就跳过，只补空），其它值抛 `TagError`。GUI 批量默认 `fill`。
- `library.apply_changes` 先 `clean_patch`：丢弃未知键；文本去首尾空白；多值列表/分号字符串归一；空值转 `None`；年份、数字归一。写入封面可用 `{"op":"set","mime":"image/png","data_b64":"..."}` 或 `{"op":"remove"}`，也接受 `Cover`。直接调 `adapters.write_tags` 时须传 `Cover` 或 `"remove"`；它也会拒绝 track/disc 内含 `/`。
- `adapters.read_record(path) -> (fields, has_cover)`；另有 `read_tags`、`read_cover`、`read_multi`、`write_tags`、`probe`、`engine_for`。`probe` 返回时长、码率、采样率、声道、大小、engine，ID3 另含真实 `id3_version`。
- 所有引擎支持 12 个文本字段的读写，并统一音轨/碟号 `n/m` 语义；只有总数时写 `"/total"`，不伪造 0 号。未出现在 patch 里的字段、歌词、ReplayGain、自定义帧等不改动。

| 引擎 | 扩展名 | 存储与差异 |
|---|---|---|
| `id3` | `.mp3 .wav .aiff .aif .aifc .dsf` | `TIT2/TPE1/TALB/TPE2/TDRC/TRCK/TPOS/TCON/TCOM/COMM/APIC`。新建标签写 v2.4；已有 v2.3 保留 v2_version=3，否则写 v2.4，不做版本转换。v2.3 的多值合并为单个 `"A; B"`；v2.4 写成多个 text 值。备注写入/删除英文且无描述槽；读取首个 `desc` 为空/None/`"Comment"` 的 COMM（不限语言）。保留其它 COMM。封面只替换/移除 `type=3` 的 APIC，保留封底、艺人照等；读取优先首张 type=3，否则首张图片。 |
| `vorbis` | `.flac .ogg .oga .opus` | 写 `TITLE/ARTIST/ALBUM/ALBUMARTIST/DATE/GENRE/COMPOSER/COMMENT/TRACKNUMBER/TRACKTOTAL/DISCNUMBER/DISCTOTAL`，多值写重复键。读兼容 `TOTALTRACKS`、`TOTALDISCS`、`ALBUM ARTIST`。FLAC 用独立 Picture，替换/移除只动 type=3；Ogg/Opus 用 base64 的 `metadata_block_picture`，只有一个图片槽。 |
| `mp4` | `.m4a .m4b .m4v .mp4` | atom：`©nam ©ART ©alb aART ©day ©gen ©wrt ©cmt`；`trkn`/`disk` 为 `(num,total)`，多值为数组。`covr` 是单一封面数组，写入/移除整体替换/删除；写时只按 MIME 区分 PNG/JPEG。 |
| `apev2` | `.ape .wv .mpc` | 键：`Title Artist Album "Album Artist" Year Genre Composer Comment Track Disc`；`Track`/`Disc` 存 `n/m`；多值用 NUL 连接，读取还原；封面键 `Cover Art (Front)` 为单槽，值前缀含 `cover.png`/`cover.jpg` 与 NUL，随后是图片字节。 |

- 换封面“保留其它图片”只适用于 ID3 的其它 APIC 和 FLAC 的其它 Picture；Ogg/Opus、MP4、APEv2 没有对应的多图保留逻辑。备注多槽保留同样只针对 ID3 COMM。
- 当前需要真多值用 ID3v2.4、Vorbis、MP4 或 APEv2；ID3v2.3 保持单值语义。测试中 `.wv` 可用 FLAC 内容副本走 APEv2 代码路径，真实 WavPack 需另验。

## 写入事务与撤销

- 高层写入统一走 `library.apply_changes(changes, mode="overwrite", label="编辑标签", backup=True)`。步骤：拆分有效/缺失文件 → 清洗 patch/解码封面 → 对有效目标先快照 → 串行逐文件 `adapters.write_tags` → 单文件失败记录 `failed` 并尝试用同快照回滚该文件 → 继续其余文件。
- 返回 `{applied, failed, missing, backup, mode, skipped}`；`missing` 是操作时已不存在的文件，不算成功。没有有效 patch 时不写盘、不建备份、`backup=None`。`normalize_changes` 只返回有效项，会丢掉 missing，需要报告缺失时用 `apply_changes`。
- 快照在 `Path.home()/".tagforge"/"backups"/<时间戳>.json`。每文件含 `path`、`fields`（canonical 字符串）、`lists`（多值原始列表，供无损撤销）、`cover`（mime + base64）或 `error`。只保留最近 `library.MAX_BACKUPS = 50` 条 JSON，旧的连同 `.used` 一起裁剪。
- `snapshot` 读取失败的文件记 `error`，撤销时进入 `skipped`，绝不把缺失字段当空值清空。文件已不存在进入 `failed`。已消费备份旁写 `<id>.used`，`list_backups` 跳过，所以连续撤销会继续回溯更早批次。
- `undo(backup_id, snapshot_before=True)` 默认先给撤销前的现有文件新建快照（标签 `撤销前 · 原label`），再按全量 canonical patch 覆盖还原；因此撤销本身可再次撤销。若快照原文包含多值，按 `lists` 还原，否则按 `fields`；封面按快照恢复或显式删除。
- GUI「撤销」=`ConfirmUndo` 确认 → `library.undo` 最新未消费备份 → `scan(preserve=True)`；不保存也不清空尚未落盘的 staged 修改。

## 功能行为与边界

### 扫描、筛选、编辑、保存

- `library.scan(root, recursive=True, limit=20000)`：递归用 `os.walk`，跳过以 `.` 开头的目录和 `System Volume Information`，目录/文件排序；非递归只收 root 直属文件；按扩展名分派；多收 1 个判断截断，返回 `{root,count,truncated,records}`。`_record` 在 stat 失败时降级 `size=mtime=0`，读标签异常写入 `record["error"]`，不使整次扫描失败。GUI 顶栏在截断时显示「已达扫描上限，更多文件未列出」。
- 列表主表可编辑列固定为 `title artist album albumartist year track disc genre`；详情面板可编辑全部 12 个文本字段（含 `tracktotal disctotal composer comment`）。详情显示缩略图、引擎徽标和时长/大小/码率/采样率/声道。
- 表格和详情共用 `staged: dict[path, patch]`，只存与磁盘值不同的字段；空串表示“待删除”。表格/面板输入、过滤、排序读取 `value()` 时优先取 staged；脏值用琥珀色（空脏值显示琥珀 `—`），与未填过的弱色区分。
- 单击单元格或详情字段进入编辑；`Enter` 提交；`Tab`/`Shift+Tab` 提交并按 `EDIT_COLUMNS` 顺序跳上一/下一可编辑列，越界换行并滚动；`Esc` 取消当前编辑；失焦/点别处提交。路径框 `Enter` 扫目录；`Ctrl+S` 保存；对话框 `Esc` 关闭；主表/预览表用滚轮滚动/翻页。
- `save()` 只提交 staged，按 `overwrite` 写盘。成功项从 staged 移除；失败或 missing 项保留。未保存时不会逐键写盘。
- `scan(preserve=True)` 保留仍存在的 active、checks、staged；保存、批量、撤销、标题对齐成功后使用它。重新选目录、切递归、生成/改名完成后走默认 `scan()`，清空 staged/checks 并重置 active。
- 过滤 `query` 不区分大小写，匹配 `rel` 及 `title artist album albumartist year genre composer track disc comment`（含 staged）。默认 `sort_key="rel"`、`sort_dir=1`；数值排序列为 `year track disc`，非数字按 0（升序时空缺行置顶）。表头三态由 checks 与当前可见行计算；`toggle_all` 对可见行补齐/取消，全部可见已选时 `checks.clear()` 会连同隐藏行的勾选一起清空。

### 批量编辑

- 常驻批量条字段：`album albumartist year genre` + 封面；只把非空字段放入 patch。模式 `覆盖 overwrite` / `仅补空 fill`，初始为 `fill`。有勾选时 `selected_paths()` 取所有勾选（批量写入本身不先与可见集求交），无勾选时只取当前 `active`；范围始终显示在批量条上。
- 存在 staged 时批量写入先询问确认；批量是立即写盘，不入 staged。仅当 `applied > 0` 才清空批量输入/已选封面，部分成功也清空；全部失败（`applied == 0`）才保留输入。结果按成功数/失败清单报告，失败项不中止整批。
- 批量移除封面先确认，写 `{"cover":{"op":"remove"}}`，仍走统一快照/失败回滚链路。批量写入/移除不替用户保存已暂存的单元格修改。

### 标题=文件名（1.1.0）

- 主界面「标题=文件名」调用 `library.plan_title_from_filenames(items)`，只生成 `{"title": <文件名主体>}`：`naming.relative_stem` 只去最后一段后缀（`01 - Hello.World.mp3` → `01 - Hello.World`），保留中文、空格等。已有标题相同不产生补丁；`item["error"]`、空路径/空主体进入 `skipped`。
- GUI 作用域由 `target_paths()` 决定：有勾选时 = 勾选的可见文件；无勾选 = 当前过滤后的全部可见文件。不是 `selected_paths()` 的单文件兜底。
- 有改动或标题暂存冲突时，先弹确认，写明范围、覆盖、自动备份。确认后 `library.apply_changes(changes, mode="overwrite", label="标题设为文件名")`；只写 title，其它标签不动；自动备份、单文件失败尝试回滚、可整批撤销。
- 有未保存标题暂存时以文件名为准；成功写入或磁盘已一致的路径只清 staged 的 `title`，其它字段暂存保留。磁盘标题已一致但暂存了不同标题时不写盘、不建备份，但会经确认后丢弃该 title 暂存。失败或丢失的写入不清除该路径的 title 暂存。全部已一致且无冲突时不确认、不写盘、不建备份。
- GUI 写后 `scan(preserve=True)` 并报告成功、原本一致、跳过及失败/丢失明细。

### 模板：文件名 ⇒ 标签 与 标签 ⇒ 文件名

- 语法 `%field%`、`%field:N%`（正向渲染时 `zfill(N)`）、`[...]` 可选段。占位符仅允许 canonical 字段与虚拟字段 `%_filename% %_ext% %_dirname% %_filepath%`；未知字段、未配对 `[]`、无字段占位符、空模板抛 `naming.TemplateError`。
- 正向 `render(template, values)` 用于重命名；虚拟字段由 `render_values(path)` 提供，仅渲染方向可用。可选段内任一字段非空才输出整段，否则整段省略（支持嵌套，实质为连续可选 token 合并）。
- 反向 `parse(template, text)`：锚定 `^...$`、IGNORECASE、字段非贪婪捕获，字面量转义；未命中的可选组/空捕获不输出；数值字段 `normalize_number`。`parse` 每次调用 `compile_pattern(template)`，没有跨文件正则缓存。`guess_template` 根据首文件名前缀猜测 `%track:2% - %title%`、`%track% - %title%`、`%artist% - %title%` 等；`use_path=True` 且首文件相对路径层数 ≥2 时加 `%albumartist%/%album%`。
- `library.preview_from_names(items, template, root, use_path, overwrite)` 是只读 dry-run：`use_path` 用相对 root、去最后扩展名、正斜杠的路径文本，否则只用文件名主体；过滤虚拟字段（只含虚拟字段则失败）；模板无 `/` 或 `\` 却勾选匹配相对路径且目标含 `/` 时判失败；track/disc 解析值含 `/` 判失败；输出每行 `{path,target,parsed,changes,matched,reason}` 与 `matched/total`。`changes` 仅含非空且与现有值不同、并尊重“覆盖已有值”的字段。写入时仅提交这些 changes，不会重写未变化字段。
- `FromNamesDialog` 默认 `use_path=任何目标 rel 含 "/"`、`overwrite=False`。必须预览后「写入标签」才可用；模板或两个选项变化立即作废旧预览并禁用写入；apply 再校验预览参数未变。没有可写 changes 时仍禁用。写入使用 `mode="overwrite"` 提交差异 patch，成功后 `scan()` 重扫并清空暂存/勾选。

### 按标签重命名

- 入口「改名」→ `RenameDialog`，作用域同 `target_paths()`；把当前显示值（含 staged，GUI 只传 `title artist album albumartist year track disc genre`）和虚拟字段交给 `plan_rename(items, template, root, keep_dir=True, skip_exist=True)`。重命名直接操作磁盘，不写标签、不建快照、不能撤销，也不会自动保存 staged；它可以用 staged 值生成目标名，但执行后的 `scan()` 会清空 staged，未保存的标签修改不会落盘。
- `keep_dir=True` 只替换原目录内文件名；`False` 时模板 `/` 产生相对 root 的子目录。目标必须位于 root 下；自动保留原扩展名（写为小写后缀），模板渲染结果只决定新文件名主体/子目录。模板渲染为空、目标非法/越界均标 `error`。
- 先算全批目标再查冲突：规范化正斜杠后不区分大小写比较；同批两个文件产生同一目标都报错；目标被同批另一个“即将改名”的文件占用时标记 `via_temp`，不报冲突。目标已存在且非本批腾挪：`skip_exist=True` 报「目标已存在」；为 `False` 时标记 `overwrite=True` + `via_temp=True` 允许覆盖。
- `apply_rename(rows)` 只执行无 error、非 unchanged 且有 target 的行。任一行 `via_temp` 时，整批 todo 先改为同目录临时名 `.tagforge-tmp-<pid>-<index><suffix>`，再落到目标；终步失败会尽量退回原名。否则直接 `os.replace`。
- 对话框同样要求预览与当前 `(模板, keep_dir, skip_exist)` 一致；改动任一参数即禁用执行并清旧计划。完成后重扫并清空暂存/勾选。

## GUI 约束

- 只支持 Windows；深色单窗，不引入 Web/前端构建工具，无主题切换。主窗口可见控件都画在 `tk.Canvas` 上，仅输入位置叠放真实 `tk.Entry`/`PhEntry`；模态框是独立自绘 `tk.Toplevel`，反馈用原生 messagebox。`Painter` 负责图形/文本/命中区 `hits`，点击路由到回调。
- 设计基准 `W,H = 1440,900`，坐标、尺寸、字号一律写设计单位：坐标过 `S(value)=round(value*SCALE)`，字号用 `F(size,bold,mono)` 转负设备像素。实际布局常量在 `gui.py` 顶部：`A_H=92 B_H=82 HDR_H=34 ROW_H=29 MAIN_Y=175 TABLE_W=1119 PANEL_X=1120`；行容量随设计高度推导。改布局时同步命中区和绘制，不照抄历史规格里的旧像素/字号。
- 主题常量在 `gui.py`：`BG #14161A`、`PANEL #1A1D23`、`CTRL #21252C`、`LINE #2F3540`、`LINE_SOFT #262B33`、`TEXT #DFE4EC`、`DIM #8B94A3`、`FAINT #5F6875`、`ACCENT #4C9AFF`、`DIRTY #E2B341`、`OK #3FB96B`、`DANGER #E2564C`。`ROW_CURRENT` / `ROW_ERROR` 由 `blend` 生成；`ROW_HOVER` 已定义但当前没有表格悬停绘制。
- 字体：启动时 `resolve_ui_font` 用 Tk `TkDefaultFont` 的实际字族覆盖 `FONT_UI`（Windows 通常 Segoe UI），中文交给系统字体回退；`FONT_MONO="Consolas"`；不随包字体。`FONT_UI`/`SCALE` 是运行时全局。
- DPI：`enable_dpi` 优先 `SetProcessDpiAwareness(1)`，退回 `SetProcessDPIAware`；`detect_scale` 用 `GetDpiForSystem`/设备 DPI 算 `dpi/96`（≥1，保留两位）。main 以显式参数 > `TAGFORGE_SCALE` > 自动检测，若窗口超出屏幕则每次减 0.05 回退（最低 1.0）；显式参数可低于 1.0，但随后被 clamp 到 1.0。验证缩放覆盖 100%–200%。
- `Painter.current` 是绘制上下文全局：主窗初始化设置它，模态 `Dialog.__init__` 会覆盖它。`Dialog.close()` 必须先 `Painter.current = self.app.p` 再 destroy；`redraw()` 开头也复位。新增模态/重绘路径不得漏掉此约定，否则关闭对话框后主窗会空白或报 TclError。
- 图标：`asset_path` 依次找 PyInstaller `_MEIPASS/assets`、`tagforge/assets`、仓库 `assets/`；`load_icon` 取预渲染 PNG，缺失退回手绘标记。`apply_window_icon` 设 `AppUserModelID="TagForge.Desktop"`、`iconphoto` 与 Win32 `WM_SETICON`（Tk 的 `iconbitmap` 仅兜底）。`python tools/make_icon.py [源图]` 从白底源图泛洪去背并生成多尺寸 PNG/ICO，需要 Pillow。

```python
# TagForgeApp 关键状态（gui.py）
records: list[dict]; staged: dict[str, dict]; checks: set[str]; active: str | None
sort_key = "rel"; sort_dir = 1; query = ""; scroll = 0
batch_mode = "fill"; batch_cover: tuple[bytes, str] | None
recursive = True; truncated = False
```

- 行为不变量：写盘必须是显式动作；批量作用域常驻可见；模板动作先预览再执行且输入变化使预览失效；失败按文件报告并保留未写入的意图；表格与详情是同一 staged 的两个投影。历史 GUI 规格中的 Toast、210px 大封面、可折叠响应式窄屏、默认覆盖、按钮随脏值灰化等不是现行实现。

## 测试、构建与发布

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install mutagen pillow
.venv\Scripts\python tests\test_flow.py         # 40 项：扫描/文件名生成/批量/封面/撤销/模板/APEv2
.venv\Scripts\python tests\test_gui.py          # 35 项：真实 Tk GUI→写盘、状态、失败/确认/预览失效
.venv\Scripts\python tests\review_probe.py      # 37 项：帧保留、跨引擎对称、快照安全、状态一致性
.venv\Scripts\python tests\test_title_feature.py # 76 项：标题=文件名计划/五后缀写盘/撤销/GUI
```

- 四个脚本在 1.1.0 基线实测共 188 项通过、退出码 0；改代码后至少跑相关脚本，跨层改动跑全套。`test_flow.py` 需要 Pillow；GUI 脚本需要可用桌面/Tk 显示。
- `test_flow.py` 直接在仓库 `samples/Music` 上执行（含写入）；`test_gui.py` 复制 `samples/DemoLibrary` 到临时目录；`review_probe.py`、`test_title_feature.py` 使用 `samples` 的临时副本。`test_title_feature.py` 把备份重定向到自己的临时目录；其余三个脚本仍使用默认 `library.BACKUP_DIR`，会在真实 `~/.tagforge/backups` 建/撤销/消费备份。跑测试时可在启动前覆盖 `library.BACKUP_DIR`，或在子进程中把 `USERPROFILE` 指向临时目录。
- `tests/make_samples.py` 用 ffmpeg 重写 8 首 `samples/Music` 测试音频；`tests/make_demo.py` 用 ffmpeg + Pillow 重写 23 首 `samples/DemoLibrary` 并写封面。两脚本都会删除重建各自样例，通常无需运行。

```powershell
.venv\Scripts\python -m pip install pyinstaller pillow
.venv\Scripts\python tools\make_icon.py            # 可选：重建 assets 图标
.venv\Scripts\pyinstaller.exe --noconfirm --clean --onefile --windowed --name TagForge `
  --icon assets/app_icon.ico --add-data "assets;assets" --paths . `
  --exclude-module PIL --exclude-module numpy tools/entry.py
# 产物 dist/TagForge.exe（.gitignore 已忽略 build/dist/*.spec）
```

- `tools/publish_release.py` 只负责上传已有 `dist/TagForge.exe`：从 `git credential fill` 取 GitHub 凭据；对硬编码 `REPO="Utpop/tagforge"`、`TAG="v1.1.0"` 找/建 Release，存在同名附件先删再传。新建时用 exe 实际 SHA256/大小填 BODY；复用已有 Release 时不会更新正文。发版时同步改 `tagforge.__version__`、README、脚本里的 TAG/标题/BODY 版本。
- 不要把 `.venv/`、`__pycache__/`、测试日志、备份、`build/`、`dist/`、`*.spec` 纳入提交。`tools/entry.py` 文档字符串提到的 `tools/build_exe.py` 并不存在，打包用上面的 README 命令。

## 已知限制与不做

- 不做转码、音频编辑/播放、在线元数据匹配、歌词/ReplayGain 编辑、CUE 分轨、数据库索引、CSV 导出、正则批量替换、可组合动作组、动作历史、只读模式、进度条/取消、多窗口协调。
- 扫描线性读标签，上限 20000 文件；写入串行，无逐文件进度回调。撤销仅按最近 50 条备份整批回退，无逐条命令历史；重命名无备份不可撤销。单用户、无索引，万级目录首次扫描较慢。
- 不转换 ID3 版本；需要真多值应使用 ID3v2.4 等支持格式，ID3v2.3 合并为单值；多值完整原貌依赖快照 `lists`，不能从拼接字符串反推出分号是否原本属于单值。Ogg/MP4/APEv2 没有多图保留；非 ID3 引擎备注只有一个映射槽。JPEG 等封面缩略图依赖可选 Pillow。
