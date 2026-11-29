# 用户配置

使用 `ai_ink.py init` 生成本地 `config.json`，或复制 `config.example.json`。配置支持部分覆盖，省略项使用公开默认值；未知字段和非法类型会被拒绝。`config.json` 不提交到 Git，配置示例不含任何真实凭据。

## Mac 服务端

| 字段（`mac` 内） | 含义 |
| --- | --- |
| `listen_host` | IPv4 监听地址；`0.0.0.0` 允许局域网访问，`127.0.0.1` 只适合本机调试 |
| `http_port` / `discovery_port` | HTTP 与 UDP 发现端口，1024–65535；配对时自动同步到 Kindle |
| `quota_interval_seconds` | 额度查询间隔，60–3600 秒 |
| `task_interval_seconds` | 任务元数据查询间隔，2–3600 秒 |
| `codex_executable` | Codex CLI 路径；`null` 表示从安装时 PATH 查找 |
| `codex_home` / `zcode_home` | 应用本机数据根目录，支持 `~`；不是账号密钥内容 |
| `enabled_sources` | `codex`、`zcode` 的非空列表 |
| `zcode_account_queries` | 是否启用会使用系统钥匙串的 ZCode 额度／重置卡采集，默认关闭 |
| `show_task_titles` | 是否向显示客户端输出真实标题，默认关闭 |
| `timezone` | `local` 或 IANA 时区，如 `Europe/London`；界面使用服务端按当前时间计算的偏移，适应夏令时 |
| `runtime_dir` / `logs_dir` | 当前用户的运行和日志目录，安装时生成，不包含在公共发布中 |
| `launch_agent_prefix` | 启动项名称前缀，用于区分多套部署，不覆盖其他应用的启动项 |

安装时所选 Python 固定写入本机生成的 LaunchAgent；可用 `install-mac --python /path/to/python3` 选择虚拟环境。没有 GUI、管理员权限或全局 Python 包安装的硬依赖。修改配置后重新执行安装以同步运行配置，随后重新生成配对包来同步网络参数。

若要迁移 `runtime_dir`，先用旧配置卸载原启动项，再使用新配置安装；工具不会通过猜测路径迁移账号或覆盖已有的其他应用目录。修改端口或启动项前缀可在原运行目录中重新安装，原配对凭证保留。

## Kindle 客户端

| 字段（`kindle` 内） | 含义 |
| --- | --- |
| `profile` | `pw3` 或 `custom`；后者安装时需要显式允许未验证配置 |
| `server_host` | 空字符串使用带签名的自动发现；也可以指定自己的局域网 IPv4 地址 |
| `active_poll_seconds` / `idle_poll_seconds` | 完整快照兜底周期；活动至少 5 秒，空闲不得小于活动，最大 3600 秒；任务通知可提前唤醒请求 |
| `font_scale` | 80–160，10 为步长 |
| `orientation` | `U` 竖屏、`L` 左横屏、`R` 右横屏 |
| `prevent_sleep` | 应用在前台时是否保持清醒；关闭时系统休眠可能暂停网络通知 |
| `frontlight_enabled` | 设备前光接口不兼容或没有前光时关闭 |
| `frontlight_max_level` | 本机逻辑亮度最高档，1–255；应依据设备实际接口填写，不是百分比 |
| `attention.enabled` | 前光变化提醒开关 |
| `attention.blinkIntervalSeconds` | 闪动间隔，1–10 秒 |
| `attention.blinkCount` | 前光亮灭轮数，0–10；0 为仅常亮 |
| `attention.steadySeconds` | 提醒后常亮，1–600 秒 |
| `attention.regionFlashSeconds` | 变化区域反白，0–30 秒；0 关闭 |

首次安装使用这些偏好；再次安装默认保留 Kindle 上的字号、方向、地址和提醒设置。需要用新配置覆盖时，显式加 `install-kindle --apply-preferences`。设备齿轮中修改的偏好仍保存在 Kindle 本机。

配对密钥由 Mac 本地随机生成，不是配置项。已有配对凭证会保留；损坏时停止安装，不自动换密钥导致所有已配对设备失效。
