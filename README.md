# DecoTV + STRM 管理容器

[English](README.en.md) | 简体中文 | [MIT 许可证](LICENSE)

本项目将 DecoTV、Jellyfin 与 STRM 管理工具整合为一套 Docker Compose 服务：生成供 Jellyfin 建库的 STRM 文件；播放请求到来时，由 STRM Manager 通过 DecoTV 搜索并验证播放源，源不可用时继续尝试其他候选源。

项目只在本地保存配置和媒体信息；生成的 `.strm` 文件包含 Manager 的动态解析地址，不预先保存视频源播放地址。项目不下载或保存视频文件本身，播放可用性取决于相应服务和来源。

**本项目不提供、托管或分发任何视频内容，也不包含视频源。** 用户需自行配置并确保其对所使用的视频源和内容具有合法访问权限。

本项目将现有 STRM Python 脚本、配置网页和定时任务封装在 `strm-manager` 容器中，并通过 Docker Compose 一次启动四个服务：

| 服务 | 用途 | 地址/端口 |
|---|---|---|
| DecoTV | 浏览视频源、提供源请求代理 | `http://服务器IP:3000` |
| Redis | DecoTV 数据持久化 | 仅 Compose 内部访问 |
| Jellyfin | 媒体库及客户端播放服务 | `http://服务器IP:8096` |
| STRM Manager | 配置网页、脚本和定时任务 | 默认监听 `0.0.0.0:8080`，可通过服务器 IP 访问 |

配置、Redis 数据和 Jellyfin 数据保存在部署目录的 `data/` 中，不打包进镜像。STRM 媒体文件不保存在项目目录 `data/media/` 中；容器脚本仍使用容器内路径 `/media/movies` 和 `/media/tv`，并分别映射到宿主机 `/media/movies` 和 `/media/shows`。这样可避免镜像更新时丢失媒体文件，并与原始 STRM 目录布局兼容。

## 1. 准备 Linux 主机

以下示例适用于 Debian 12 / Ubuntu 主机。建议至少 2 核 CPU、4 GB 内存，并为 Jellyfin 元数据和缓存预留足够磁盘空间。

### 系统基础软件

```bash
apt update && apt upgrade -y
apt install -y curl ca-certificates openssl

# Docker Engine、Buildx 和 Docker Compose plugin
curl -fsSL https://get.docker.com | sh
systemctl enable --now docker

docker version
docker compose version
```

本部署不需要在宿主机安装 Python、cron 或 Redis：脚本、Python 运行环境和定时任务在 STRM Manager 容器中，Redis 也由 Compose 启动。

> 如果 `apt` 提示 locale 警告，通常可忽略；需要配置时可安装 `locales` 后运行 `dpkg-reconfigure locales`。
>
> 国内网络拉取 GHCR、Docker Hub 或 DecoTV 镜像较慢时，请为 Docker 配置可用的网络代理或镜像加速。

## 2. 下载部署文件并设置密码

创建独立部署目录，之后的 Compose、配置和数据都放在此目录中：

```bash
mkdir -p /opt/strm-manager
cd /opt/strm-manager

curl -fsSLo compose.yaml \
  https://raw.githubusercontent.com/catmaple/strm-manager/main/compose.yaml
curl -fsSLo .env.example \
  https://raw.githubusercontent.com/catmaple/strm-manager/main/.env.example
cp .env.example .env
chmod 600 .env
```

编辑环境变量：

```bash
nano .env
```

可用 OpenSSL 生成随机密码和会话密钥：

```bash
printf 'STRM_ADMIN_PASSWORD=%s\n' "$(openssl rand -hex 16)"
printf 'STRM_SESSION_SECRET=%s\n' "$(openssl rand -hex 32)"
printf 'DECOTV_PASSWORD=%s\n' "$(openssl rand -hex 16)"
```

将生成的值分别填入 `.env` 对应变量。管理员密码和 DecoTV 密码不要共用。

必须替换所有 `CHANGE_ME` 示例值。变量说明：

| 变量 | 用途 |
|---|---|
| `STRM_ADMIN_USER` | 管理网页登录用户名 |
| `STRM_ADMIN_PASSWORD` | 管理网页登录密码，至少 12 个字符 |
| `STRM_SESSION_SECRET` | 网页会话签名密钥，至少 32 个字符 |
| `STRM_PORT` | 管理网页宿主机端口，默认 8080 |
| `STRM_HOST_BIND` | 管理网页监听地址；默认 `0.0.0.0`，可改为 `127.0.0.1` 只允许本机访问 |
| `TZ` | 容器时区，默认 `Asia/Shanghai` |
| `DECOTV_USERNAME` / `DECOTV_PASSWORD` | 初始化 DecoTV 服务管理员账号；STRM Manager 的来源同步凭证在管理界面的 DecoTV 管理员账号配置中设置 |
| `STRM_MANAGER_IMAGE` / `JELLYFIN_IMAGE` | 镜像名，默认使用 GHCR 的 `latest` 发布镜像 |

不要把 `.env` 上传到公开仓库或发送给他人。密码尽量避免使用未处理的 `$` 字符，因为 Compose 会对环境变量中的 `$` 做插值。

## 3. 创建持久化目录并检查权限

```bash
mkdir -p \
  data/manager \
  data/redis \
  data/jellyfin/config \
  data/jellyfin/cache \
  /media/movies \
  /media/shows

# 常见 Redis 和 Jellyfin 镜像的运行 UID
chown -R 999:999 data/redis
chown -R 1000:1000 data/jellyfin/config data/jellyfin/cache
```

说明：

- `data/` 仅存放应用配置、日志、Redis 数据和 Jellyfin 数据。
- `STRM` 生成的 `.strm` 文件不放在项目目录里，而放在宿主机 `/media/movies` 和 `/media/shows`。
- 容器内脚本仍按原始设计使用 `/media/movies` 和 `/media/tv`，Compose 会把它们映射到宿主机对应目录。

如果所用镜像版本的运行 UID 不同，请按镜像文档调整对应目录所有者。`/media/movies` 和 `/media/shows` 必须允许 STRM Manager 写入，并允许 Jellyfin 读取。当前管理容器以 root 身份运行，同时移除了 Linux capabilities，以兼容既有 STRM 写入目录权限。

目录用途：

```text
data/
  manager/
    config.json       网页管理的配置文件（首次启动自动生成）
    crawl_state.json  批量抓取进度
    health.json       线路复测状态
    logs/             定时任务和 Telegram 日志
    backups/          自动保存的配置备份
  redis/              Redis 持久化数据
  jellyfin/
    config/           Jellyfin 用户、媒体库及元数据
    cache/            Jellyfin 缓存

/media/
  movies/             电影 STRM（宿主机目录）
  shows/              剧集 STRM（宿主机目录）
```

## 4. 拉取镜像并启动四个容器

推荐使用发布镜像，**无需克隆源码或在服务器构建应用镜像**：

```bash
cd /opt/strm-manager
docker compose config -q
docker compose pull
docker compose up -d
docker compose ps
```

使用的镜像：

- `ghcr.io/decohererk/decotv:latest`
- `redis:7-alpine`
- `ghcr.io/catmaple/strm-manager-jellyfin:latest`
- `ghcr.io/catmaple/strm-manager:latest`

DecoTV 和 Redis 使用上游发布镜像。Jellyfin 包装镜像基于官方 Jellyfin 镜像，并加入本项目需要的 FFmpeg/FFprobe 包装脚本。GitHub Actions 在代码推送到 `main` 或创建 `v*` 版本 tag 后，构建并发布 STRM Manager 和 Jellyfin 包装镜像；首次发布成功后，需要在 GitHub 仓库的 **Packages** 页面将两个包设为 **Public**，用户才可以匿名拉取。

Compose service definitions and volume mappings are maintained in [`compose.yaml`](compose.yaml). Use that file as-is for normal deployment; avoid copying only part of its service definitions into another Compose file.

## 5. 查看服务状态和启动日志

```bash
cd /opt/strm-manager
docker compose ps

docker compose logs --tail 50 decotv
docker compose logs --tail 50 decotv-redis
docker compose logs --tail 50 jellyfin
docker compose logs --tail 100 strm-manager
```

确认四个容器均为 `Up`。Redis 健康检查通过时显示 `healthy`。管理应用的健康检查通过时显示 `healthy`。

检查 DecoTV、Jellyfin、Redis 端口和包装脚本：

```bash
curl -I --max-time 10 http://127.0.0.1:3000/
curl -i --max-time 10 http://127.0.0.1:8096/health
docker exec decotv-redis redis-cli ping
docker exec jellyfin ls -l \
  /usr/lib/jellyfin-ffmpeg/ffmpeg \
  /usr/lib/jellyfin-ffmpeg/ffmpeg.real \
  /usr/lib/jellyfin-ffmpeg/ffprobe \
  /usr/lib/jellyfin-ffmpeg/ffprobe.real
docker exec jellyfin /usr/lib/jellyfin-ffmpeg/ffmpeg -version
```

预期 Redis 返回 `PONG`，Jellyfin 健康检查返回 HTTP 成功状态。`ffmpeg` 和 `ffprobe` 是包装脚本，原版程序分别保留为 `.real` 文件；包装脚本应可执行，`ffmpeg -version` 应能正常输出版本。若 DecoTV 启动日志出现 Redis 连接错误，查看本 README 的“已知问题”部分，并核实当前 DecoTV 版本使用的 Redis 环境变量。

## 6. 完成 DecoTV 和 Jellyfin 初始化

### DecoTV

浏览器打开 `http://服务器IP:3000/login`，使用 `.env` 中的 `DECOTV_USERNAME` 和 `DECOTV_PASSWORD` 登录。

1. 在管理页面配置可用的视频源。
2. 确认 DecoTV 管理员账号可以访问管理配置和已配置的视频源；STRM Manager 的来源同步与抓取共用此管理员账号，无需额外创建脚本用户。
3. 在 DecoTV 管理页验证视频源、搜索和播放功能。
4. 如果使用 Redis 存储，检查 `/admin` 页面不再提示本地存储模式，并检查数据目录：

   ```bash
   ls -la data/redis
   ```

### Jellyfin

浏览器打开 `http://服务器IP:8096`，完成首次设置：

1. 创建 Jellyfin 管理员用户。
2. 创建“电影”库，目录设为 `/media/movies`。
3. 创建“节目/Shows”库，目录设为 `/media/tv`。该容器内路径映射到宿主机的 `/media/shows`。
4. 可关闭章节图片提取和 Trickplay/预览图生成，避免 Jellyfin 对远程 STRM 流进行大量探测。
5. 在 Dashboard → Advanced → API Keys 创建 API Key，稍后填入管理网页的 `jellyfin.api_key`。
6. Jellyfin 的 FFmpeg path 固定为 `/usr/lib/jellyfin-ffmpeg/ffmpeg`，无需也无法在网页中改成 `/wrapper/ffmpeg`。项目构建的 Jellyfin 镜像会将包装脚本安装到这个固定路径，并把原版 FFmpeg 保留为 `/usr/lib/jellyfin-ffmpeg/ffmpeg.real`。
7. 在电影库和节目库的媒体库设置中启用 **TheMovieDb/TMDb** 元数据及图片提供方，并将首选元数据语言设为简体中文。已有媒体库可执行一次“刷新元数据”；海报和简介由 Jellyfin 从 TMDb 获取，与 DecoTV 播放源数据无关。

新生成的 `.strm` 会请求 `http://strm-manager:8080`（Compose 网络内地址），因此 Jellyfin 容器必须能访问 STRM Manager。已有 `.strm` 仍保存旧的固定地址；如需转换，先预览再执行：

```bash
docker exec strm-manager python /opt/m3u/migrate_playback.py
docker exec strm-manager python /opt/m3u/migrate_playback.py --apply
```

转换前的 STRM 文件会备份到 `data/manager/backups/playback-migration/`；转换后请在 Jellyfin 中扫描媒体库。Jellyfin 每次访问动态解析地址时都会搜索和检查 HLS 清单/首个片段，媒体库扫描期间的媒体探测也可能触发解析；最多按 DecoTV 返回顺序尝试 20 条候选源。候选均不可用时，Jellyfin 会收到错误。此回退发生在播放开始前，不保证播放中断后无缝切换。

解析令牌保存在 Manager 配置中，并嵌入 `.strm` 地址用于 Jellyfin 与 Manager 之间的授权；请勿公开 `.strm` 文件内容或 Manager 配置。

如需网页端播放带特殊 HLS 切片后缀的流，可用真实 m3u8 地址测试已安装到 Jellyfin 固定路径的包装器：

```bash
docker exec jellyfin /usr/lib/jellyfin-ffmpeg/ffprobe -v error \
  -show_entries stream=codec_type,codec_name -of compact \
  -i "https://替换为可用播放地址/index.m3u8"
```

## 7. 打开 STRM Manager 网页并配置脚本

管理网页默认绑定到 `0.0.0.0:${STRM_PORT:-8080}`，可直接通过服务器 IP 访问；若只想本机访问，可在 `.env` 中设置：

```bash
STRM_HOST_BIND=127.0.0.1
```

在本机浏览器打开 <http://127.0.0.1:8080>，用 `.env` 中的 `STRM_ADMIN_USER`、`STRM_ADMIN_PASSWORD` 登录。

控制台配置分为五个标签：帐号与服务、视频源、定时任务、Telegram、高级过滤，每个标签单独保存。请先在“帐号与服务”中保存 DecoTV 管理员账号，之后“视频源”标签才能获取并选择视频源；抓取与复测参数也在“视频源”标签中。视频源标签支持“自动选择可用视频源”：启用后会自动使用可用视频源（某个源失效时自动切换）；关闭后必须手动选择 1 个视频源并保存。

管理控制台和登录页支持简体中文、English。页面顶部的语言选择会保存在当前浏览器中；切换语言不会更改 `config.json`。

若要通过 SSH 隧道访问，只需本机端口转发：

```bash
ssh -L 8080:127.0.0.1:8080 用户名@服务器IP
```

如需显式指定只监听某个网卡地址，也可以在 `.env` 中写成：

```bash
STRM_HOST_BIND=192.168.1.110
```

然后应用配置：

```bash
docker compose up -d strm-manager
```

不要把管理网页、DecoTV 或 Jellyfin 管理端口直接暴露到公网；远程使用请通过 VPN、SSH 隧道或配置妥当的 HTTPS 反向代理。

管理页面中的 `config.json` 按现有格式保存。Docker Compose 网络内要使用服务名，而不是 `127.0.0.1`：

```json
{
  "decotv": {
    "url": "http://decotv:3000",
    "admin_username": "admin",
    "admin_password": "在管理界面填写 DecoTV 管理员密码"
  },
  "jellyfin": {
    "url": "http://jellyfin:8096",
    "api_key": "填入 Jellyfin API Key"
  },
  "crawl": {
    "sources": []
  }
}
```

STRM Manager 使用管理界面中填写的一套 DecoTV 管理员用户名和密码完成来源同步及抓取登录。管理员用户名默认是 `admin`；保存后凭证写入 `data/manager/config.json` 的 `decotv.admin_username` 和 `decotv.admin_password`。无需另外创建脚本用户或维护第二套 DecoTV 凭证。请妥善保护 `config.json`。若认证失败，请确认管理员账号密码及 DecoTV URL。若登录成功但未读取到来源，请先在 DecoTV 管理界面设置来源，并确认 STRM Manager 的 DecoTV URL 可访问。读取完成前“校验并保存”按钮会暂时禁用。表单还支持配置定时任务、测试连接、Dry Run，以及手动运行 DecoTV 默认分类扫描、视频源扫描、线路复测和统计。点击“校验并保存”才会保存配置；测试连接、Dry Run 和立即运行操作不会保存本次表单修改。配置保存时会自动备份，最多保留最近 10 份。密码、Telegram Token 和 Jellyfin API Key 会脱敏；密钥输入框留空表示保留原值。完整 `config.json` 查看窗口也会隐藏敏感值。

网页表单隐藏了部分高级字段（例如 `list_urls`）；这些字段会从当前配置保留，不会因表单保存而被删除。若需修改隐藏字段或清除已保存的密钥，请先备份，再直接编辑 `data/manager/config.json`。

测试配置与源访问：

```bash
cd /opt/strm-manager
docker compose exec strm-manager python -m json.tool /data/config.json
docker compose exec strm-manager python /opt/m3u/crawl.py --types
```

`crawl.py --types` 应列出已配置源的分类。没有配置 `crawl.sources` 或源接口无法访问时，先回管理网页修正配置，不要开始大批量抓取。

`auto.py` 从 `list_urls` 获取片名，`crawl.py` 使用 `crawl.sources` 获取分类和条目/集数信息。动态解析模式下，这些任务不再为 `.strm` 预先选定或探测播放地址；真正播放时才通过 DecoTV 聚合搜索并验证来源。关闭动态解析时，任务仍使用原来的测速选线行为。请配置有效的 DecoTV 管理员凭证；凭证缺失时聚合搜索会回退到 `cms_apis`。

网页上的 Dry Run 运行 `crawl.py --dry`，同步执行并直接在页面显示结果（最长 300 秒，超时会终止并显示超时前的输出）；它使用配置的临时副本，不改动 `config.json`，也不保存抓取状态。定时任务在后台排队运行，不要求立即出结果；可在“定时任务”区域选择是否发送定时任务 Telegram 通知。未勾选时定时任务不发送通知，手动启动任务的通知行为不受影响。

重点：容器内脚本仍然使用 `/media/movies` 和 `/media/tv`，但它们分别映射到宿主机的 `/media/movies` 和 `/media/shows`。因此最终生成的 STRM 永远在宿主机 `/media/movies` 和 `/media/shows`，而不是项目目录 `data/media/`；Jellyfin 媒体库仍填写容器内路径 `/media/movies` 和 `/media/tv`。

## 8. 验证 STRM 入库与播放

先小批量测试，避免首次就触发大量远程探测：

```bash
docker compose exec strm-manager python /opt/m3u/crawl.py --dry --new 5 --pages 5
```

确认预览内容和电影/剧集分类符合预期后，可按实际源分类 ID 执行少量真实抓取，例如：

```bash
docker compose exec strm-manager python /opt/m3u/crawl.py --new 5 --pages 5 --type 6
```

检查 STRM 文件：

```bash
find /media/movies /media/shows -name '*.strm' -type f | head
```

然后在 Jellyfin 管理页扫描媒体库，确认条目出现，并分别用 Jellyfin 网页端和目标客户端（如VidHub、Infuse、SenPlayer及其它支持STRM的客户端）实际测试播放。必要时可执行：

```bash
docker compose exec strm-manager python /opt/m3u/add.py "片名"
docker compose exec strm-manager python /opt/m3u/recheck.py --dry --force
docker compose exec strm-manager python /opt/m3u/stats.py --no-send
```

`add.py` 使用 DecoTV 聚合搜索（`/api/search`）获取条目和集数信息；动态解析模式下不会预先探测或保存搜索到的播放地址。未配置 DecoTV 管理员凭证时回退到 `cms_apis`。

## 9. 定时任务、手动运行和日志

可在控制台的“定时任务”区域启用/禁用总开关和单项任务、设置运行时间，并选择批量扫描使用 `auto.py`（DecoTV 默认分类）或 `crawl.py`（已配置的视频源分类）。默认计划时间按 `.env` 中的 `TZ` 时区计算：

- 每日批量扫描：随机分配在 01:00–03:59（默认 `auto.py`；也可在控制台选择 `crawl.py`）
- 每日线路复测：随机分配在 05:00–06:59（`recheck.py`；动态解析模式下自动跳过）
- 每周统计：随机的星期几 08:00–11:59（`stats.py`）

为避免所有用户在同一时刻集中访问视频源，上述时间在首次启动时随机生成并写入 `config.json`，之后保持不变；已显式保存过时间的配置不会被改动。可在网页表单中修改。配置保存后会在下一次调度时使用。页面上的“DecoTV抓取”“视频源抓取”“线路复测”“统计数量”按钮可分别手动启动对应任务。定时批量扫描（`auto.py` 或 `crawl.py`）成功结束后，会自动执行电影分类整理；网页不提供单独的整理按钮。整理会扫描 TV 目录中只有一季一集的候选，并通过已配置 CMS 的分类名称、片名/年份和 STRM 链接精确匹配确认电影后，自动移动到 Movies 目录。无法唯一确认、包含多集或目标文件冲突的内容会保留并记录日志，不会自动猜测或删除。

动态解析模式下，`recheck.py` 不执行固定地址复测，因为每次播放都会重新搜索并验证候选源；关闭动态解析时，它仍可复测和更新固定播放地址。

电影误入 TV 目录的常见原因是 CMS 分类被标记为“剧集”，或同一电影的多个播放线路被当作多集。抓取逻辑现会优先参考 CMS 条目类型和明确的季号；若分类信息缺失或含糊，仍会使用配置中的类型作为回退。建议同时检查 `crawl.sources` 的类别映射。

任务互斥：同一时刻只运行一个任务。多个定时任务在同一分钟到点时会排队依次执行，不会丢弃；手动启动时若已有任务在运行，则提示跳过。定时任务和手动任务日志保存在 `data/manager/logs/`。

生成的剧集 STRM 文件名中的集号（如 `S01E04`）按来源提供的集名（`第4集`、`EP04`、`04`）编号，来源缺集或含番外时不会让后面的集错位；预告、花絮、特辑条目会被忽略；集名无法解析时按顺序编号。STRM 文件采用原子写入，Jellyfin 扫描时不会读到写了一半的文件。查看容器输出和持久化日志：

```bash
docker compose logs -f strm-manager
tail -n 100 data/manager/logs/scheduler.log
tail -n 100 data/manager/logs/crawl.log
tail -n 100 data/manager/logs/recheck.log
```

如需使用 Telegram 机器人，在网页配置 `telegram.token` 和非空的 `telegram.allowed_chat_ids`。机器人只响应授权的 Chat ID；更改 Token 或授权列表后，管理容器会自动重启机器人进程。

### Telegram 查看统计、搜索、删除与换源

1. 在 Telegram 中创建机器人并取得 Bot Token，将 Token 填入网页的 `telegram.token`。
2. 获取自己的数字 Chat ID，在 `telegram.allowed_chat_ids` 中填写；多个 ID 用逗号分隔。保存后，确认控制台服务状态显示 Telegram 机器人正在运行。
3. 打开与机器人的私聊，发送 `/start` 或 `/help` 查看命令。

常用操作：

| 操作 | 说明 |
|---|---|
| `/stats` 或 `/status` | 查看媒体库电影/剧集数量、抓取进度、线路状态、磁盘空间及 DecoTV/Jellyfin 服务状态；此命令只查询并回复，不更新每周统计快照 |
| 直接输入并发送片名（无需 `/` 命令），例如 `示例电影` | 复用 DecoTV 页面的聚合搜索、相关性排序和来源+ID 去重；同一版本（片名+季+年份）会合并不同来源线路，版本按钮显示分辨率与响应时间。若不同版本超过 12 个，仅展示前 12 个并提示细化关键词（如补充副标题）。选中版本后生成动态解析 STRM，并尝试通知 Jellyfin 扫描；播放时再搜索和验证播放源 |
| `/add 片名` | 搜索片名；只有唯一匹配时跳过版本选择，否则先选择版本；生成动态解析 STRM，播放时由 Manager 查找可用播放源 |
| `/delete 片名` | 查找本地电影/剧集，先选择目标并二次确认；删除选中的电影目录或剧集季目录（含 `.strm`、海报、NFO 等全部文件）。删除剧集最后一个季时，连同剧集目录及其海报一并删除；还有其他季时保留剧集级海报 |
| `/edit 片名` | 动态解析模式下无需手动换源：每次播放都会搜索和验证候选源；关闭动态解析时可继续手动选择线路 |
| `/migrate` | 预览旧剧集季目录迁移；发现待迁移项后需点击确认才会执行文件移动 |
| `/scan` | 请求 Jellyfin 扫描媒体库 |
| `/crawl` | 手动运行一次视频源分类抓取，最多新增 30 部 |
| `/auto` | 手动运行一次 DecoTV 榜单抓取 |
| `/recheck` | 动态解析模式下跳过固定线路复测；关闭动态解析时手动复测 |

播放时，Manager 会使用 DecoTV 管理员会话读取所有已启用的非成人视频源并通过 DecoTV 聚合搜索；按标题、年份及剧集/集数匹配候选地址，并在播放前探测 HLS。来源列表会在每次解析时读取；若未配置 DecoTV 管理员凭证，搜索会退回 `cms_apis` 中的来源。`crawl.sources` 仍用于抓取分类和视频 metadata；`auto.py` 的片名清单仍来自 `list_urls`。若未配置 Jellyfin API Key，生成 STRM 后需等待 Jellyfin 定时扫描，或在 Jellyfin 中手动扫描媒体库。请只搜索和添加自己有权访问的内容。

获取 Chat ID 时，可先向机器人发送一条消息，再通过 Telegram Bot API 的 `getUpdates` 响应读取 `message.chat.id`。Bot Token 是密码，不要把带 Token 的 API URL、终端输出或截图分享给他人；配置完授权 ID 后不要再公开 Token。

## 10. 更新、版本固定与源码构建

发布新代码后，更新 Compose 并拉取新镜像：

```bash
cd /opt/strm-manager
curl -fsSLo compose.yaml \
  https://raw.githubusercontent.com/catmaple/strm-manager/main/compose.yaml
docker compose pull
docker compose up -d
docker compose ps
```

要固定版本，在 `.env` 中指定相同版本的管理应用和 Jellyfin 包装镜像：

```dotenv
STRM_MANAGER_IMAGE=ghcr.io/catmaple/strm-manager:v1.0.0
JELLYFIN_IMAGE=ghcr.io/catmaple/strm-manager-jellyfin:v1.0.0
```

推送 `v*` Git tag 后，GitHub Actions 会发布相同名称的镜像 tag。升级前备份 `data/` 和 `.env`；`.env` 含有登录凭据，不要公开分享。

需要自行修改代码时才需要克隆仓库并本地构建：

```bash
git clone https://github.com/catmaple/strm-manager.git
cd strm-manager
cp .env.example .env
# 编辑 .env、创建 data 持久化目录
docker compose -f compose.yaml -f compose.build.yaml up -d --build
```

## 11. 故障排查与已知限制

| 现象 | 检查方式 |
|---|---|
| 管理页面打不开 | `docker compose ps`、`docker compose logs --tail 100 strm-manager`；确认 `.env` 管理密码不少于 12 位、Session Secret 不少于 32 位 |
| DecoTV 一直显示本地存储或日志 Redis 连接失败 | `docker compose logs --tail 100 decotv decotv-redis`；手册中使用的 `REDIS_URL` 需按当前 DecoTV 版本确认 |
| 源分类查询失败 | 检查 `config.json` 的 CMS 地址和 `crawl.sources`；确认 DecoTV 登录 API 路径和请求字段适用于当前版本 |
| STRM 已生成但 Jellyfin 无内容 | 检查宿主机 `/media/movies`、`/media/shows` 是否有文件；Jellyfin 容器内媒体库路径应为 `/media/movies`、`/media/tv`，再触发库扫描 |
| HLS 剧集无法播放 | 确认 Jellyfin FFmpeg path 是 `/usr/lib/jellyfin-ffmpeg/ffmpeg`，并用真实 m3u8 地址测试 `/usr/lib/jellyfin-ffmpeg/ffprobe`；查看 FFmpeg 转码日志确认具体失败原因 |
| GHCR 拉取失败 | 检查镜像是否已由 GitHub Actions 发布，以及 GitHub Packages 是否设为 Public；私有包需要先 `docker login ghcr.io` |
| `redis:7-alpine` 报 `dial tcp [IPv6地址]:443: connect: network is unreachable` | Docker Hub 解析到了 IPv6 地址，但服务器没有可用 IPv6 出口；按下方步骤检查 IPv4/IPv6 网络，并为 Docker daemon 配置网络代理或可用的 registry mirror |

### Docker Hub IPv6 网络错误

此错误发生在 Docker Hub 网络连接阶段，不是 Redis 配置或 Compose 文件错误。`docker compose pull` 失败时，后续 `docker compose up -d` 也无法创建完整服务；先修复镜像拉取并确认成功，再启动容器。

先在宿主机上检查 IPv4、IPv6 连通性：

```bash
# IPv4 正常时通常返回 HTTP/1.1 401 Unauthorized；这是 registry 的正常匿名响应
curl -4 -I --connect-timeout 10 https://registry-1.docker.io/v2/

# 若服务器没有 IPv6 出口，这条命令会失败；同时检查 IPv6 路由
curl -6 -I --connect-timeout 10 https://registry-1.docker.io/v2/
ip -6 route
```

- **IPv4 和 IPv6 都失败：**服务器当前无法连接 Docker Hub。为 Docker daemon 配置能访问 Docker Hub 的代理，或配置你所使用网络提供商的可信 Docker Hub registry mirror。只在当前 Shell 设置 `HTTP_PROXY`/`HTTPS_PROXY` 通常不会传递给后台 Docker daemon。
- **IPv4 成功、IPv6 失败：**优先修复服务器 IPv6 默认路由；若该网络不提供 IPv6，禁用无效的 IPv6 配置或让 Docker daemon 通过可用代理/镜像站访问 Docker Hub。不要把临时解析出的某个 CDN IP 固定写入 `/etc/hosts`。

Docker daemon 使用 systemd 代理的配置示例（把地址替换为自己的代理；不要原样照抄占位地址）：

```bash
mkdir -p /etc/systemd/system/docker.service.d
cat > /etc/systemd/system/docker.service.d/proxy.conf <<'EOF'
[Service]
Environment="HTTP_PROXY=http://代理地址:端口"
Environment="HTTPS_PROXY=http://代理地址:端口"
Environment="NO_PROXY=localhost,127.0.0.1,.local"
EOF

systemctl daemon-reload
systemctl restart docker
docker info | grep -i proxy
```

重启 Docker daemon 会影响当前运行的容器；请在维护窗口操作。配置好代理或 registry mirror 后重新拉取并确认四个服务镜像均成功：

```bash
cd /opt/strm-manager
docker compose pull
docker compose up -d
docker compose ps
```

- STRM 文件只是播放链接；播放记录和继续播放进度由 Jellyfin 与客户端管理，不写入 `.strm` 文件。
- 网页保存配置时会保留未显示的现有字段；查看完整配置时敏感值会脱敏。
- DecoTV Redis 配置变量、登录 API 路径和请求字段应按实际部署版本验证。
- 正式迁移前，先在测试环境验证 DecoTV 登录/代理、抓取、Jellyfin 扫描及目标客户端播放。
