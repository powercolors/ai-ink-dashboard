# AI Ink Dashboard

**AI 墨水屏任务看板** · [中文使用说明](docs/QUICKSTART.zh-CN.md) · [配置参考](docs/CONFIGURATION.md) · [欢迎捐赠](SUPPORT.md)

作者与维护者：**C.LeMay**。

把 Kindle 变成 Codex／ZCode 的桌面任务与额度显示器。项目分为 **Mac 服务端** 和 **Kindle 本机客户端**，所有部署环境参数由用户配置，支持通过 AI 工具部署。

![Mac 与 Kindle 联动：任务在 Mac 上执行，状态、额度与重置卡余额在 Kindle 上显示，变化时闪光与反白提醒](diagram/ai-ink-dashboard/mac-kindle-link.png)

*推广示意图，设备界面、任务和数字均为虚构示例。可下载 [PNG](diagram/ai-ink-dashboard/mac-kindle-link.png) 或编辑 [SVG](diagram/ai-ink-dashboard/mac-kindle-link.svg)。*

**状态：0.1.0 测试版，MIT 开源。** 已验证的硬件路径为已越狱的 Kindle Paperwhite 3、Mesquite 和 KMC Scriptlets。其他设备可使用自定义配置，但需要核实系统能力，不能仅因能复制文件就视为兼容。

## 为什么做这个工具

让 agent 执行任务后，我们仍然需要知道：它是否还在运行、有没有等待操作、哪些任务完成了、已经运行多久，以及周额度和重置卡余额还剩多少。多个应用同时工作时，这些信息分散在窗口、终端和账号页面里，需要反复切换查看。

而桌面上恰好可能有一台闲置 Kindle。把这些关键信息集中到墨水屏上，就能让它成为独立的桌面状态屏：**Mac 继续执行任务，Kindle 持续显示进展；状态变化后，通过灯光闪烁和变化区域反白闪动提醒。**

| 想知道什么 | Kindle 显示什么 |
| --- | --- |
| Agent 是否还在工作 | 运行中、等待操作、排队、本轮完成、失败或中断等可识别状态 |
| 任务已经运行多久 | 当前回合的运行时长；起点不明确时保留未知或估计标记 |
| 可用额度还剩多少 | Codex／ZCode 周剩余额度比例与恢复倒计时，以实际接口提供的数据为准 |
| 重置卡余额还有多少 | 可用卡片张数、卡片类型与到期信息 |
| 任务或额度有没有变化 | 先刷新具体变化，再通过局部反白闪动和前光闪烁提醒 |

它适合手边有闲置、已越狱 Kindle，希望查看多项 agent 任务与账户用量的用户。状态来自应用元数据，表示可识别的任务状态，不代表精确的项目完成百分比；未获取的信息不会冒充零。

## Kindle 界面示意

![Kindle 横屏界面示意：双栏任务、运行时长、每周额度和重置卡余额，包含反白变化提醒](diagram/ai-ink-dashboard/kindle-interface.png)

*这是一张按本机界面信息结构绘制的 SVG 示意图，不是实机照片。所有任务、时间、额度和卡片余额均为虚构数据；不含真实账号、任务标题、IP、凭据或配对信息。[PNG](diagram/ai-ink-dashboard/kindle-interface.png) · [可编辑 SVG](diagram/ai-ink-dashboard/kindle-interface.svg)*

## 状态变化如何提醒

1. **先更新内容**：界面先显示任务或额度发生了什么变化。
2. **变化区域反白闪动**：只突出发生变化的区域，默认持续 5 秒；运行中任务的常态反白与这次短时变化提醒是两种不同的显示行为。
3. **灯光闪烁**：Kindle 前光默认亮灭 5 轮、间隔 1 秒，再常亮 60 秒后关闭，帮助用户注意到变化。

两种提醒可分别配置或关闭，次数、间隔和时长可调整。首次同步、时钟、倒计时和运行时长推进不触发变化提醒。提醒依赖 Kindle 应用处于前台、设备清醒且连接正常，不能靠通知唤醒深度休眠的 Kindle。

## 功能

- Codex／ZCode 任务状态、运行时长、周额度和重置卡；未获取的数据明确标为不可用。
- 全屏本机界面、左右横屏与竖屏、字号、配置页、退出。
- Mac 任务变化通知 Kindle，先显示变化内容，再按设置局部闪动和前光提醒。
- 账户凭据留在 Mac；Kindle 仅获得本地显示服务的配对凭证。
- 默认隐藏任务标题，可由用户开启。ZCode 账号额度查询单独选择启用。

两端联动流程：**Mac 只读汇总 → 同一可信局域网 → Kindle 刷新 → 闪光／反白提醒**。账户凭据保留在 Mac；局域网 HTTP 仍为明文，适用边界见下方安全说明。

## 两端结构

发布包解压后包含：

```text
ai_ink.py                  # 人和 AI 共用的部署入口
config.example.json        # 可配置模板，无凭据
mac-server/                # Python 服务端、只读数据适配器
kindle-client/             # 未配对 ARM 客户端与启动项
skills/ai-ink-deploy/       # AI 部署技能
MANIFEST.json              # 发布文件 SHA-256 清单
```

源码仓库中的 Kindle Go 源码位于 `kindle/native/`。终端用户使用 Release 中的预编译客户端，不需要安装 Go。源码构建需要 Go 1.23.x，以兼容已验证设备的旧 Linux 内核。

## 让 AI 部署

从本仓库 Releases 下载并解压发布包，把以下内容交给可使用终端的 AI 工具：

> 阅读本目录的 `skills/ai-ink-deploy/SKILL.md`，检查环境并通过 `ai_ink.py` 为我部署 Mac 服务端和 Kindle 端。先根据我的设备和偏好生成配置，不沿用开发者的路径或网络地址。只操作本工具的安装目录和启动项，不上传本地生成的配对、账号信息或日志。

支持 Codex、Claude Code 或其他具备本地终端能力的 AI。技能未自动安装到用户的全局配置；也可以直接让 AI 阅读文件。USB 连接、设备端启动与系统钥匙串授权等步骤需要用户配合。

## 自行部署

```sh
python3 ai_ink.py --json verify-release
python3 ai_ink.py init --output config.json
# 编辑 config.json，选择自己的目录、端口、数据源、时区与设备策略
python3 ai_ink.py --config config.json --json validate
python3 ai_ink.py --config config.json --json doctor
python3 ai_ink.py --config config.json --json install-mac --dry-run
python3 ai_ink.py --config config.json --json install-mac
python3 ai_ink.py --config config.json --json status
python3 ai_ink.py --config config.json --json pair-kindle --output .private/my-kindle
python3 ai_ink.py --config config.json --json install-kindle --package .private/my-kindle --volume /Volumes/Kindle
python3 ai_ink.py --config config.json --json eject --volume /Volumes/Kindle
```

`/Volumes/Kindle` 只是示例，使用实际 USB 卷路径。拔线后在 Kindle 图书馆运行 **AI Dashboard**。操作详情见 [部署手册](docs/DEPLOYMENT.md)，配置见 [配置参考](docs/CONFIGURATION.md)。

Mac 服务端使用 Python 3.9+ 和标准库。可选的 ZCode 账号查询还需要所选 Python 环境中的 `cryptography`，并可能弹出系统钥匙串授权。默认不启动该账号查询采集器。两个任务来源可独立启用；没有 Codex CLI 时仍可显示可用的任务元数据，Codex 额度不可用。

## 可配置项

Mac：监听地址、HTTP／发现端口、两个查询周期、Codex 可执行文件、Codex／ZCode 数据目录、启用来源、标题隐私、时区、运行／日志目录和启动项前缀。

Kindle：设备配置、手动地址或自动发现、活动／空闲查询周期、方向、字号、保持清醒、前光是否可用及最高档位、闪动次数／间隔／时长。

这些值写入用户的配置与私有配对包，公共 Release 不包含具体用户的配置。

## 开发与发布

```sh
# 仓库中的 Python 模块位于 mac-server
PYTHONPATH=mac-server:. python3 -m unittest discover -s tests -v
python3 tools/build_release.py --go /path/to/go1.23/bin/go
python3 tools/export_public.py --output /path/to/new-public-directory
python3 tools/scan_public.py /path/to/new-public-directory
```

构建器只从明确允许的源码、测试和文档生成发布目录；不打包工作目录中的账号文件、配对信息、数据库、缓存、日志、设备备份或生成的个人 LaunchAgent。发布包包含未配对的 Kindle 二进制和文件校验清单。配对在每位用户的 Mac 本地生成。

## 边界与安全

- 仅用于可信局域网。发现签名验证配对关系；HTTP 显示数据仍是明文，不提供 TLS，不应映射到公网。
- 不负责越狱、降级或修改 Kindle 固件。自定义设备配置不等于已验证该设备兼容。
- 任务识别依赖本机应用的数据结构，应用升级可能需要更新适配器；无法确认的状态保持未知。
- 完成一轮不代表整个项目完成。ZCode 官方接口不支持的账号类型不会被当成个人计划猜测查询。
- 发布校验清单用于完整性检查，不是发布者签名。隐私报告与源码规则不能保证识别所有形式的秘密，发布前仍需审查差异。

见 [安全说明](SECURITY.md)、[维护与发布](docs/RELEASING.md)、[兼容性](docs/COMPATIBILITY.md)。Go 标准库许可证见 `LICENSES/Go.txt`；项目自身采用 [MIT](LICENSE)。

## 欢迎捐赠

如果这个工具让你的闲置 Kindle 派上了用场，也帮你少切换了几个窗口，欢迎请 **C.LeMay** 喝杯咖啡，支持后续维护和设备适配。

**[查看捐赠说明与收款渠道 →](SUPPORT.md)**

目前收款渠道尚未开通，开通后会在捐赠页面更新。捐赠完全自愿，项目继续以 MIT 许可证开源；也欢迎通过 Star、问题反馈、文档改进和设备测试支持项目。
