# 部署与升级

## 前置条件

- macOS、Python 3.9+；需要额度时安装并登录对应官方应用／CLI。
- Kindle 已越狱，具备支持的 Mesquite、KMC Scriptlets、`sqlite3` 和 LIPC；本工具不处理越狱或固件变更。
- Mac 与 Kindle 在可互访的可信局域网。路由器客户端隔离、Mac 休眠、防火墙或 VPN 可能阻断通信。

## 标准流程

若从 GitHub 克隆源码而不是下载 Release，先确认源码来源并构建客户端：`python3 ai_ink.py build-client --go /path/to/go1.23/bin/go`。克隆目录没有 Release 的 `MANIFEST.json`，无需对源码目录调用 `verify-release`；仓库测试与发布扫描仍适用。发布包已经含有预编译客户端。

1. 解压官方发布包，运行 `python3 ai_ink.py --json verify-release` 检查文件完整性。
2. `init` 生成配置，按自己的设备、路径和偏好修改后运行 `validate`。
3. `doctor` 读取检查结果；缺少某应用时可以关闭该来源。Codex CLI 不在 PATH 时填实际路径。
4. 查看 `install-mac --dry-run`，确认运行目录、端口和启动项前缀属于本次部署，再执行 `install-mac`。
5. `status` 返回 `reachable: true` 后，执行 `pair-kindle --output .private/device-name`。该目录是私有的，不上传 GitHub、不作为他人的安装包。
6. USB 连接 Kindle，确认设备显示 USB 驱动器模式，使用实际卷路径执行 `install-kindle`。
7. 命令会校验包、备份被覆盖的本工具文件、复制并读回哈希。退出活动程序后再更新设备，其他书籍和设置不属于复制范围。
8. `eject` 安全弹出，拔线，在 Kindle 图书馆打开 **AI Dashboard**。确认真实数据、旋转、退出与提醒时序。

命令示例与完整参数见主 README 和 `python3 ai_ink.py --help`。`--config` 和 `--json` 置于子命令之前。

## 可选 ZCode 账号查询

`zcode_account_queries: true` 会启用独立采集器。需要所选 Python 中存在 `cryptography`；建议由部署 AI 在用户的虚拟环境中安装，再以 `--python` 指定。仅选择 `zcode` 任务元数据不需要读取系统钥匙串。

macOS 可能要求用户允许读取 ZCode 自身的专用钥匙串项。密码由用户自行输入。拒绝／超时后采集器停止重复弹框，不循环请求；再次授权使用明确的重试操作。工具不调用兑换、领取或刷新登录接口。

## 升级

先验证新 Release，再以同一份配置执行 `install-mac`。已有本地显示配对凭证保留，原运行文件保存在运行目录的备份子目录。不要将源码目录中的个人 LaunchAgent 或账号缓存复制到其他用户机器。

Kindle 更新同样生成自己的私有包并使用 `install-kindle`。默认保留设备偏好；改了 Mac 端口等网络参数时，配对文件会同步更新。正在运行的 Kindle 程序需要退出后重新启动，单纯覆盖文件不会替换其已加载的进程。

## 失败与恢复

- USB 读取／写入超时：安装器最多等待 45 秒，随后停止。重新连接，确认挂载正常；若命令行文件读取持续挂起，用 Finder 只复制本工具指定文件，并复制回 Mac 比对哈希。不要强制反复写入或直接拔线。
- 服务端端口已占用：选择新的端口并重建配对包，不停止不属于本工具的服务。
- `status` 不可达：检查启动项状态、所选 Python 路径、配置与日志。不要把原始日志或配对文件粘贴到公共 Issue。
- Kindle 不联网：先确认 Mac 服务运行、Wi-Fi 可互访，再用齿轮中的手动地址回退。不要关闭整个防火墙解决局部连接问题。
- 自定义设备：先确认 Mesquite、启动器、方向与前光接口；无兼容依据时暂停设备端安装。

## 卸载

Mac：执行 `uninstall-mac`，只卸载本配置登记、且确认属于本运行目录的启动项。私有运行目录与备份保留供恢复，不自动删除其他应用或账号信息。

Kindle：先运行 **Stop AI Dashboard** 或点击 × 退出，USB 连接后备份并删除本工具的 `ai-dashboard` 目录，以及 `documents` 下的两个 `codex-*-dashboard.sh` 启动项。应用注册行可能保留在 Kindle 应用数据库中；本版不提供未经实机确认的数据库清理。不要通过恢复出厂设置卸载本工具。
