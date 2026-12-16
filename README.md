# Miku Playlist

Vue 3、TypeScript 和 PixiJS 8 制作的音乐播放器，有两种模式：MV 模式按原视频的 39 个场景（每秒一个）播放完整的 39 秒 MV；歌单模式为每个场景播放对应的整首歌。使用 Node.js 22.12 或更高版本，仓库中的 `public/` 已包含 MV 模式所需素材；歌单模式的音频在 `public/music/`，来源见“场景歌曲”。

在线演示：https://miku.oqwqo.com　·　仓库：https://github.com/mengchunm/miku-miku-playlist　·　[投稿规范](docs/SUBMIT.md)　·　[投稿接口](docs/API.md)　·　[部署](deploy/README.md)

> **版权说明**：代码以 MIT 许可证开源（见 `LICENSE`）。`public/scenes`、`public/controls`、`public/playlist.m4a` 截取自 YouTube 视频 *mikumikuplaylist v3.9*（yOs73nkU_mM），各歌曲、PV、歌词与翻译的版权归原作者所有，不在 MIT 许可范围内，仅供学习交流；如有侵权请提 issue，会尽快删除。仓库包含歌曲音频（`public/music`）和歌词（`public/lyrics`），可以用 `scripts/fetch_songs.py`、`scripts/fetch_lyrics.py` 重新获取。

## 本地运行

```sh
npm ci
npm run dev
```

`npm run build` 执行类型检查并生成 `dist/`。`npm run preview` 在本地预览生产包。`npm test` 会重新构建，并通过本机安装的 Google Chrome 测试桌面 WebGL 和小屏 Canvas 2D 两条渲染路径：MV 时间轴（`currentTime = 14.5` 时 `main[data-scene]` 为 14）、锁定场景、侧栏收起和展开、导入本地音乐、管理页（布局、歌名显示、导入导出、跨页面同步）、歌词列表点击跳转、主页面不再有音量 / 布局按钮（全屏在设置面板里），以及歌单模式（选歌后的 `data-scene`、切歌动画约 1 秒后 `main[data-frame]` 停在 hold 帧且暂停/跳转/布局变化不重播、上一首/下一首/自动连播跳过没有音频的歌曲、Media Session、模式持久化），并要求全程没有 4xx 响应和页面错误。测试用 `page.route` 把 `/music/*.mp3` 换成 `public/playlist.m4a`（支持 Range 请求），不依赖 `public/music/` 里的个人音频。

**缓存**：打包时 `vite.config.ts` 给 `public/` 里每个文件算内容哈希，页面请求 `文件?v=哈希`（`src/assets.ts`），服务器对带 `v` 的地址缓存一年，不带的每次确认；文件内容一变地址就变，不会用到旧缓存。CSS 里不要用 `[src$=".webp"]` 这类结尾匹配，改用 `*=`。

**歌曲数据由 `scripts/fetch_songs.py` 生成。`npm run build` 会把 `public/music/` 整个复制进 `dist/`（约 350 MB 个人音频，以及 `public/lyrics/` 歌词），不要公开部署 `dist/`。**

## 操作

播放器顶部的“MV / 歌单”切换两种模式，选择保存在 localStorage（`miku-mode`）。第一次打开默认是歌单模式（歌词和点赞都在这个模式里）。

### 界面

- **桌面端**：窗口宽度不小于 1000px，或者用鼠标、触控板操作且宽度不小于 640px（高度不低于 420px）时使用。左侧是播放列表，中间是播放器，右侧是歌词列。播放器工具行里的播放列表按钮可以收起或展开左侧列表。宽度不小于 1100px 时，列表占一列，状态保存在 `miku-sidebar`；更窄的桌面窗口保留歌词列，列表默认收起，展开时浮在播放器上方。
- **手机端**（触屏且宽度小于 1000px，或窗口高度低于 420px）：播放列表是从左侧滑出的抽屉，点遮罩或选歌后关闭。歌词在播放控件下方显示当前一行，点一下打开全屏歌词页。
- **歌词顶部**：第一句歌词上方显示歌名、中文名、作曲和演唱（取自 `songs.json` 的 `artist`，作曲者在前、歌手在后），不显示翻译者。
- 歌名、歌词和侧栏文字使用场景的控件色。如果控件色和背景色的对比度低于 4.5:1（WCAG 可读标准），这些文字改用黑色或白色中对比度更高的一个；播放按钮等原视频元素保持原配色。
- 顶部没有音量和全屏按钮，也没有布局编辑入口；布局只能在管理页修改，见下文。

### MV 模式

- MV 模式播放 `playlist.m4a`，场景 = `floor(currentTime)`（限制在 0–38），帧 = `floor(currentTime × 30) % 30`，背景色和控件色随场景切换。暂停、拖动进度和循环都直接由音频时间决定。
- 左侧 MV 列表显示 39 首歌的歌名和时间点，不显示场景编号或内部名称。点击跳到对应时间。
- 只有内置音轨时，前后按钮跳到上一个/下一个场景。点击加号导入本地音频后会自动锁定场景，前后按钮切换曲目。音频文件留在本机，刷新后需重新选择。
- 从歌单模式切回 MV 模式时，从当前场景对应的秒数继续。

### 歌单模式

- 一首歌对应一个场景（`public/songs.json`）。开始播放、上一首/下一首、从列表选歌和自动连播都算切歌：该场景的 30 帧按 30fps 播放一遍（约 1 秒），帝国少女、ヒビカセ持续循环，其余场景停在 manifest 中该场景的 `hold` 帧（29），直到下一次切歌。暂停、拖动进度和布局变化不会重播。
- 播放列表显示缩略图、日文歌名、歌手和时长。歌名只占一行，放不下时用省略号，鼠标悬停时这行会来回滚动显示完整歌名；`file` 为 null 的歌曲置灰，上一首/下一首/自动连播都会跳过。列表里没有“添加本地音乐”，需要导入时用播放器工具行的加号。
- **红心和已点赞的歌曲**：播放器上的红心给当前歌曲点赞（MV 模式下是当前画面对应的歌曲），保存在 localStorage（`miku-liked`，记录场景号）。列表最上方的“已点赞的歌曲”（线条爱心图标，无边框，鼠标悬停时变成线条播放图标）不会展开，点一下就从第一首点赞的歌开始播放，之后上一首、下一首和自动连播都只在点赞的歌曲之间按列表顺序循环。在列表里直接点任意一首歌，或切换到 MV 模式，就回到完整歌单。播放中取消当前歌曲的点赞，下一首会从它在列表中的位置往后找。
- **刷新恢复**：当前模式、歌曲和进度保存在 `miku-resume`（播放中每 2 秒、暂停、切歌、关闭页面时更新）。刷新后回到同一首同一位置，处于暂停（浏览器不允许刷新后自动出声），按播放从原位置继续。导入的本地音乐刷新后无法恢复，会回到第一首。
- 右上角 ⋮ 打开设置面板，颜色跟随当前歌曲主题色：
  - **播放模式**：歌单模式可选列表循环（默认，最后一首后回到第一首）、单曲循环、随机播放（上一首按随机历史返回），保存在 `miku-order`；MV 模式可选循环播放（默认）或播放一次。
  - **歌词**：双语、仅原文、仅翻译（没有翻译的行显示原文）、关闭，保存在 `miku-lyrics`。
  - **隐藏界面**：隐藏左侧列表、歌词和上方 MV / 歌单切换，只留卡片（含它自带的图标）和 ⋮，保存在 `miku-clean`。在设置里点“显示界面”恢复；点卡片上的列表按钮或左上角图标也会恢复界面。
  - **全屏**：浏览器支持时显示（iPhone Safari 不支持网页全屏，不显示），Esc 或再点一次退出。
- 歌词：桌面端右侧整列显示，当前行高亮并自动滚动到中间，手动滚动后约 3 秒内不自动居中；手机端见上文。点任意一行跳到该行时间（自动加上 `lyric_offset`），暂停时跳转后仍保持暂停。也可以滑动跳转：用滚轮、触控板或手指滚动歌词时，位于中间的那一行会被高亮，右侧出现它的时间和播放按钮，点按钮跳过去；停止滚动 3 秒后自动回到当前行。更多菜单的“歌词”在“原文 + 翻译 / 仅原文 / 关闭”之间切换。
- 导入的本地音乐追加到歌单末尾，绑定到导入时的场景。

### 系统媒体控制

通过浏览器的 Media Session 接口，Chrome、Edge、Safari 会把播放信息交给系统：macOS 的“正在播放”、Windows 的媒体控制浮窗和键盘媒体键都可以控制。

- 元数据：歌名、歌手、专辑名 “Miku Miku Playlist”，封面为当前场景缩略图。MV 模式下歌手一栏显示当前场景对应的歌名，最多每 5 秒更新一次。
- 支持的操作：播放、暂停、上一首、下一首、拖动进度、快退 / 快进 10 秒；进度信息随播放、暂停、跳转同步。

### 管理页 `admin.html`

主页面上没有指向它的链接，需要直接打开 `http://…/admin.html`。

- **布局**：人物大小、按钮大小、进度条宽度、水平位置、垂直位置、卡片大小（占窗口高度的百分比，默认 44%，相对尺寸，高分辨率小屏和大屏上比例一致；绝对上限 650px），所有场景共用一份，保存在 localStorage（`miku-layout-v2`）。可以恢复默认、导出 JSON（下载或复制）和导入 JSON（粘贴或选择文件，超出范围的值会被限制）。
- **歌名显示**：“日文”或“日文 + 中文”（默认），保存在 `miku-title-lang`。选“日文 + 中文”时，播放列表里歌名下方单独一行、手机全屏歌词页标题和系统媒体控制里会附上中文名。进度条下方不显示歌名。
- 右侧是嵌入的实时预览（`./?embed=1`：不显示侧栏、不自动播放、不接管系统媒体控制），可以选择预览场景。
- 修改立即保存，已经打开的播放器通过 `storage` 事件同步，不需要刷新。

### 键盘

键盘焦点在页面空白处时，空格控制播放，左右方向键切换场景或曲目，Esc 关闭面板、歌词页、抽屉和专注歌词。播放器左上角的下箭头是“专注歌词”（MV 模式下点它会先切到歌单模式、播放当前画面对应的歌）：电脑端把卡片缩小靠左、歌词列放大成为主区域，再点一次或按 Esc 恢复；手机端直接打开全屏歌词页。页面本身不显示 logo 和标题。

## 架构

```
mkv ──ffmpeg──▶ .work/%03d.png（1170 帧缓存，帧 n = 场景 n÷30 的第 n%30 帧）
                    │
scripts/scenes/*.py  cut(rgb, s, t) → 整帧 RGBA（每个场景的抠图规则）
                    │
scripts/build_atlases.py ──▶ public/scenes/NN.webp        30 帧图集，6 列 × 5 行
                         ──▶ public/scenes/NN-thumb.webp  192px 封面缩略图
                         ──▶ public/scenes/manifest.json  场景清单
                         ──▶ public/playlist.m4a          音轨（仅全量构建时）
                    │
src/stage.ts  读取 manifest，按 box 定位图集帧，预加载缓存，PixiJS / Canvas 2D 渲染
src/App.vue        界面、MV / 歌单两种模式、音频时间轴、切歌动画、播放列表侧栏、歌词、锁定、本地音乐、Media Session
src/LyricsList.vue 可点击跳转的歌词列表（桌面侧栏和手机全屏歌词页共用）
src/layout.ts      全局布局和歌名显示设置的读取、保存、范围限制和跨页面同步
src/admin/         管理页 admin.html
```

- 抠图模块：`scripts/scenes/base.py`（场景 0、1、28；场景 28 的模糊背景人物直接合成在人物后面）、`a.py`（2–10）、`b.py`（11–19）、`c.py`（20–27、29）、`d.py`（30–38）。每个模块导出 `META = {s: (中文名, '#背景', '#控件色', 代表帧t)}` 和纯函数 `cut(rgb, s, t)`：输入 1920×1080×3 的 RGB 帧，返回同尺寸、直通 alpha 的 RGBA，原视频的播放器 UI 要被抠掉（由页面重画）。
- `build_atlases.py`：取 30 帧 alpha 并集的包围盒（外扩 4px）裁切，等比缩放后排成 6×5 图集（宽高 ≤ 4096）。缩放比例从 0.75 起，先把 WebP 质量从 86 降到 75，再把比例逐步降到 0.62，直到单张 ≤ 720KB；到下限仍超出的场景保留较大体积（目前 6 张在 1.0–1.3MB）。alpha 使用有损量化（`alpha_quality=60`）。全部图集约 29MB。
- manifest 每项：`id`、`title`、`bg`、`ink`、`still`（代表帧）、`box = [x, y, w, h]`（1080×1920 设计坐标）、`cols`、`rows`，以及可选的 `hold`（歌单模式切歌动画结束后停留的帧，缺省为 29）。`hold` 需手工修改，`build_atlases.py` 重建场景时会保留原值。
- `stage.ts`：画布 2020×2240，画布坐标 = 设计坐标 x + 470（y 相同）。人物以设计坐标 (540, 830) 为中心按“人物大小”缩放，再加布局平移，并限制在画布内。缓存当前场景及后两个场景的图集，最多约 4 张，其余释放纹理。当前场景尚未加载时隐藏画布、显示该场景缩略图。WebGL 2 不可用或纹理上限低于 4096 时使用 Canvas 2D。

## 进度条和播放按钮（每首歌一套样式）

原视频里每首歌的播放器样式都不同，包括进度条线型、圆点、按钮形状、描边、发光、模糊和手绘风格。这些样式不是手写 CSS 模仿出来的，而是从原视频里直接抠出来的：

- `scripts/build_controls.py [场景号…]`：对每个场景的 30 帧取中位数，用场景抠图脚本排除角色遮挡，生成 `public/controls/`。
  - `NN-done.webp` / `NN-rest.webp`：已播放段和未播放段，宽度覆盖整条进度条，虚线、波形等图案会按周期补齐。
  - `NN-knob.webp`：圆点。
  - `NN-prev/play/next.webp`：三个按钮。
  - `NN-pause.webp`：原视频里没有暂停键，按播放键左侧竖边的颜色剖面（描边层次、空心、发光、模糊、扫描线）合成。
  - `manifest.json`：以上素材的位置和尺寸，单位是设计像素（封面宽 728，左上角为原点）。
- 播放器按清单摆放这些图片，1cqw = 7.28 设计像素。进度条在当前进度处裁开已播放段和未播放段，圆点跟着移动；原生滑块透明地叠在上面，负责拖动和键盘操作。
- 时间文字是实时的，颜色、粗细、斜体在 `src/controls.ts` 的 `TIMES` 里按场景配置。
- 被角色永久挡住的部分有专门的兜底：2、26 号的播放键用 7 号的形状换色，14 号的圆点用墨色实心圆，30 号的暂停键画成手绘笔触。这些配置在脚本顶部。

补充说明：

- 抠图前先按每帧的横向滑动量（脚本里的 `SLIDE`）把 30 帧对齐，线条和按钮不会被中位数糊掉。
- 圆点两侧原视频留空的（13 号），圆点自带一圈底色；37 号圆点后面的白色缓冲段单独存成 `NN-buffer.webp`，长度写在清单的 `buffer` 里。
- 波形和手绘线（22、30 号，`WAVY`）取最清晰的一帧，按原样重复；30 号已播放段和未播放段是同一条线（`SAME_LINE`）。
- 中间一行的列表、心、加号也是抠图：`NN-list/heart/plus.webp`。有动画的（8 号手绘抖动、22 号故障）另存 30 帧横排的 `-anim.webp`，循环播放。被人物挡住的图标用通用图标代替。
- 点赞后：镂空的心填成实心（`NN-heart-on.webp`，清单 `liked: "fill"`）；本来就是实心的图形染成粉色（`liked: "tint"`）。

## ヒビカセ的分层循环

仅歌单模式。切歌先播 30 帧，随后 `src/Hibikase.vue` 按 30 fps 合成固定角色、上行错位波、逆时针方环和遮挡控件的蓝色发束。调节 `sweep`（扫描周期）、`rotation`（每圈秒数）、`pair`（两次摆动一组的间隔）；`hair()` 控制发丝形状及遮挡，画布不接收指针事件。运行 `scripts/build_atlases.py 21` 时，`scripts/hibikase.py` 从原片生成 `21-body.webp`、`21-ring.webp`。分层素材加载失败则保留原图。

## 帝国少女的原片循环

歌单模式下，帝国少女先播完整的 30 帧，再以 30 fps 正向循环第 5–27 帧（从 0 计）。`scripts/build_atlases.py 25` 调用 `scripts/imperial_loop.py`，用第 15 帧固定背影，对齐发根，保留原片的发梢和背景变化，输出 `public/scenes/25-loop.webp`。MV 保留原时间轴。

运行 `scripts/build_controls.py 25` 可从原帧重建下方控件的 `25-*-loop.webp`。各图集纵向排列，与封面共用帧号。脚本逐帧移除原片圆点，播放器按实际进度放回。原片没有暂停键，暂停图形借用同帧播放键的颜色。点赞填充沿用对应帧的心形。

## 场景歌曲

`public/songs.json` 列出场景 0–38 对应的歌曲：`scene`、`title`（罗马音，帖子里的原写法）、`title_ja`（界面显示的日文名）、`title_zh`（中文名）、`artist`、`ncm_id`（网易云歌曲 ID）、`duration`（秒）、`video_duration`（原视频进度条右侧显示的总时长，被人物遮挡时为 null）、`file`（`music/NN.mp3` 或 null）、`status`（`ok` / `trial_only`：只有试听或 VIP 音源 / `not_found`）。音频在 `public/music/`，不纳入版本库。

`scripts/fetch_songs.py` 只用标准库。Cookie 可选：不传时免费歌曲照常下载完整音源，VIP 歌曲需要会员账号。Cookie 只能从 stdin 管道传入，并且只发给取播放地址的接口：

```sh
cat ncm_cookies.txt \
  | python3 -I scripts/fetch_songs.py          # 全部场景；也可以写编号：… fetch_songs.py 5 12
```

`scripts/song_hints.json` 为每个场景记录 `{query, ncm_id, title_ja, title_zh}`，以及可选的 `pv`。`title_ja` 和 `title_zh` 是手工整理的显示名，`fetch_songs.py` 生成 `songs.json` 时优先使用它们，改歌名只需要改这里再重跑。`ncm_id` 非空时直接使用这首歌。为空时按 `query` 搜索：歌名需包含 query 的第一个词，时长与视频相差不超过 3 秒，并优先选有完整音源的结果。音源按 exhigh → higher → standard 的顺序取第一个完整 mp3。`public/music/NN.mp3` 已存在时跳过下载，所以改了钉选后要先删除对应文件。

### 视频音源（原版 PV：YouTube / B 站）

网易云找不到与原视频时长一致的版本时，可以改用 YouTube 或 B 站上的原版 PV：在 `song_hints.json` 对应条目加上 `"pv": {"site": "youtube", "id": "视频 ID"}` 或 `"pv": {"site": "bilibili", "bvid": "BV…", "page": 1}`，然后运行

```sh
.work/env/bin/python -I scripts/fetch_pv.py \
  --bili-cookies bilibili_credential.json \
  --yt-cookies 你的youtube-cookies.txt  [场景编号…]     # 不写编号则处理全部带 pv 的场景
```

脚本用 yt-dlp 下载 AAC 纯音频到 `public/music/NN.m4a`（YouTube 用 140 格式，B 站选最高码率），然后和网易云版 `NN.mp3` 做起音包络互相关，求出 `lyric_offset`：网易云歌词的时间加上 offset，就是新音频中的时间。网易云版保留作参照。最后更新 `songs.json` 的 `file`、`duration`、`source`、`lyric_offset`。

两个站点基本都要登录：B 站不登录时音频最高 67 kbps，YouTube 会要求匿名访问者登录验证。`--bili-cookies` 接受 JSON 格式的 `bilibili_credential.json` 或 Netscape cookies.txt，`--yt-cookies` 接受 Netscape cookies.txt 或 `k=v; …` 请求头格式。两者都会复制到私有临时文件交给 yt-dlp，用完即删，原文件不会被修改。`fetch_songs.py` 重写 `songs.json` 时会保留这些条目。

### 歌词

`scripts/fetch_lyrics.py` 调用网易云官方歌词接口，按 `songs.json` 的 `ncm_id` 写出 `public/lyrics/NN.json`（`{id, lines: [{t, text, tr?, ro?}]}`，`tr` 为中文翻译，`ro` 为罗马音），并把 `songs.json` 的 `lyrics` 字段设为该路径，没有歌词时为 null。`public/lyrics/` 同样不纳入版本库。多数歌曲不需要 Cookie；Cookie 可选，同样只从 stdin 传入：

```sh
python3 -I scripts/fetch_lyrics.py            # 全部；也可以写编号：… fetch_lyrics.py 15
```

`fetch_songs.py` 会重写 `songs.json`，重新下载歌曲后要再跑一次 `fetch_lyrics.py` 恢复 `lyrics` 字段。歌词只在歌单模式显示，位于播放控件下方，最后一句开始 10 秒后自动隐藏（有些 PV 在歌词结束后还有很长一段）；更多菜单的“歌词”在“原文 + 翻译 / 仅原文 / 关闭”之间切换，保存在 localStorage。测试用 `page.route` 提供固定的歌词样例。

待确认的歌曲匹配和其他遗留问题记录在 `docs/OPEN_ISSUES.md`。

## 修改某个场景的抠图后只重建该场景

需要 FFmpeg、Python、NumPy、Pillow 和 OpenCV，以及项目根目录下带 `yOs73nkU_mM` 的原始 MKV。

```sh
python3 -m venv .work/env
.work/env/bin/python -m pip install numpy Pillow opencv-python-headless
```

1. 找到场景所在模块（见上文的编号范围），修改 `cut` 中对应 `s` 的分支；改中文名、背景色、控件色或代表帧则修改该模块的 `META`。
2. 只重建该场景（可以同时给多个编号）：

   ```sh
   .work/env/bin/python scripts/build_atlases.py 14
   .work/env/bin/python scripts/build_atlases.py 14 15 28
   ```

   只会覆盖 `public/scenes/14.webp`、`14-thumb.webp`，并更新 manifest 中场景 14 的条目，其余条目保持不变。脚本会打印包围盒、缩放比例、质量和体积，以及全部图集总体积。
3. 检查：`npm run dev` 打开页面，在管理页选择预览场景；或在 MV 模式下拖动到该秒。最后运行 `npm test`。

不带参数运行 `build_atlases.py` 会重建全部 39 个场景和音轨。缺少 `.work/` 中的编号 PNG 时会先用 FFmpeg 抽出全部帧；如果更换了原视频，请先删除这些编号 PNG。已有遮挡、运动模糊和原控件重叠的部分可能有残边。
