# AI Ink Dashboard

把 Kindle 变成 Codex／ZCode 的桌面任务与额度显示器。项目分为 **Mac 服务端** 和 **Kindle 本机客户端**，所有部署环境参数由用户配置，支持通过 AI 工具部署。

**状态：0.1.0 测试版，MIT 开源。** 已验证的硬件路径为已越狱的 Kindle Paperwhite 3、Mesquite 和 KMC Scriptlets。其他设备可使用自定义配置，但需要核实系统能力，不能仅因能复制文件就视为兼容。

## 功能

- Codex／ZCode 任务状态、运行时长、周额度和重置卡；未获取的数据明确标为不可用。
- 全屏本机界面、左右横屏与竖屏、字号、配置页、退出。
- Mac 任务变化通知 Kindle，先显示变化内容，再按设置局部闪动和前光提醒。
- 账户凭据留在 Mac；Kindle 仅获得本地显示服务的配对凭证。
- 默认隐藏任务标题，可由用户开启。ZCode 账号额度查询单独选择启用。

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
