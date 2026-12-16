# 投稿接口

服务端：`server/server.ts`。用 `npm run build:server` 构建为 `server/dist/miku-submit.mjs`，由 Node 22+ 运行，放在 nginx 后面。部署配置见 `deploy/`。资源包规范见 [SUBMIT.md](SUBMIT.md)，校验规则在 `src/submit/spec.ts`，浏览器和服务器共用这一份。

## 公开接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | `{ok: true}` |
| GET | `/api/limits` | 当前大小限制 |
| POST | `/api/submissions` | 投稿，见下文 |
| GET | `/api/submissions/:code` | 查询状态：`{id, status, title, created, updated, reason?}` |
| POST | `/api/submissions/:code/withdraw` | 撤回，只能撤回待审核的投稿，文件随之删除 |
| GET | `/u/catalog.json` | 已上线的歌曲，由 nginx 直接提供；播放器启动时读取 |

**POST /api/submissions** 用 `multipart/form-data` 上传：

- 字段 `rights=yes`：必填，表示确认有权分享。
- 字段 `contact`：可选，联系方式，最多 100 字。
- 每个文件一个表单项，表单项名就是它在资源包里的路径，例如 `song.json`、`audio.flac`、`controls/play.webp`。
- 服务端只接受 `lyrics.json`，不接受 LRC。投稿页会先把 LRC 转成 `lyrics.json`。
- 必须有 `thumb`，投稿页会自动生成。

成功时返回 `201 {id, code, status: "pending"}`。`code` 是查询码。

失败时返回 `{error, errors?}`，状态码含义：

| 状态码 | 含义 |
|---|---|
| 400 | 格式不对，`error` 里有原因 |
| 413 | 太大 |
| 429 | 投稿太频繁：每个来源每小时 6 次、每天 20 次 |
| 507 | 服务器空间不足 |

服务端还会检查：

- 文件名在白名单内，内容和扩展名一致。
- 图片尺寸、大小。
- `song.json` 的各个字段。
- 用 ffprobe 确认音频可以解码，时长在 5 秒到 60 分钟之间。
- 音频原样保存，不转码。

不保存投稿人的 IP，只保存加盐哈希，用于限制投稿频率。

## 管理接口

管理接口都需要登录 Cookie `miku_admin`（HttpOnly、Secure、SameSite=Strict、Path=/api/，有效期 30 天）。写操作还会检查 Origin。

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/admin/setup` | `{token, password}`：用一次性链接设置密码，见下文 |
| POST | `/api/admin/login` | `{password}`；同一来源 15 分钟内最多尝试 8 次 |
| POST | `/api/admin/logout` | 退出登录 |
| GET | `/api/admin/me` | `{admin, configured}` |
| POST | `/api/admin/password` | `{old, password}`；修改后其他会话全部失效 |
| GET | `/api/admin/submissions?status=` | 投稿列表，`status` 可选 pending / approved / rejected / withdrawn / removed |
| GET | `/api/admin/submissions/:id` | 投稿详情，`entry` 字段可以直接发给播放器预览 |
| PATCH | `/api/admin/submissions/:id` | 修改待审核投稿的 `title`、`title_zh`、`composer`、`singer`、`colors`、`lyric_offset`、`time` |
| POST | `/api/admin/submissions/:id/approve` | 通过：文件复制到 `/u/<id>-<随机>/`，并更新 catalog.json |
| POST | `/api/admin/submissions/:id/reject` | `{reason}` 必填：退回并删除文件 |
| POST | `/api/admin/submissions/:id/unpublish` | `{reason}`：下架，从 catalog 移除并删除文件 |
| GET | `/api/admin/files/:id/<路径>` | 待审核投稿的文件，用于预览，支持 Range |

审核页面是 `review.html`，从 `admin.html` 进入。

**设置或重置管理员密码**：在服务器上运行

```sh
sudo -u miku MIKU_DATA=/var/lib/miku-submit node /opt/miku-submit/miku-submit.mjs setup-token
```

命令会输出一个 24 小时内有效、只能用一次的令牌。打开 `https://站点/review.html#setup=令牌`，就可以设置密码。

## 数据目录

数据目录 `MIKU_DATA`（默认 `/var/lib/miku-submit`）的结构：

```
submissions/<id>/meta.json   状态、歌曲信息、文件列表
submissions/<id>/files/      待审核的文件（退回、撤回、下架时删除）
public/catalog.json          已上线歌曲列表 → /u/catalog.json
public/<id>-<随机>/          已上线歌曲的文件 → /u/…（缓存一年）
admin.json  sessions.json    密码哈希（scrypt）和登录会话（只存哈希）
```

## 环境变量

| 变量 | 默认值 | 说明 |
|---|---|---|
| `MIKU_DATA` | `/var/lib/miku-submit` | 数据目录 |
| `MIKU_PORT` | `8787` | 监听端口 |
| `MIKU_HOST` | `127.0.0.1` | 监听地址 |
| `MIKU_ORIGIN` | | 站点地址，检查 Origin 时使用 |
| `MIKU_MAX_PACKAGE_MB` | 500 | 资源包总大小上限 |
| `MIKU_MAX_AUDIO_MB` | 300 | 音频大小上限 |
| `MIKU_MIN_FREE_GB` | 2 | 磁盘剩余空间少于这个值时拒绝投稿 |
| `MIKU_PER_HOUR` | 6 | 每个来源每小时最多投稿次数 |
| `MIKU_PER_DAY` | 20 | 每个来源每天最多投稿次数 |
| `MIKU_DEV` | | 设为 `1` 时同时提供 `/u/`，并接受本机 Origin；仅用于本地开发和测试 |

## 本地开发

```sh
npm run build:server
MIKU_DEV=1 MIKU_DATA=.work/submit-data node server/dist/miku-submit.mjs &
npm run dev        # vite 把 /api 和 /u 代理到 127.0.0.1:8787
```

`scripts/submit_test.mjs` 测试完整流程：投稿 → 拒绝错误的包 → 设置密码 → 预览 → 修改 → 通过 → 播放器播放和点赞 → 下架 → 登录限流。`npm test` 会自动运行它。
