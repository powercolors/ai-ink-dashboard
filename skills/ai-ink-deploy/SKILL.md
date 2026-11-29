---
name: ai-ink-deploy
description: Deploy, configure, update or uninstall AI Ink Dashboard's macOS service and paired Kindle client from its release bundle. Use for this product's local deployment, not generic AI application deployment or Kindle jailbreaking.
---

# AI Ink Dashboard 部署

使用发布包根目录的 `ai_ink.py`。说明和模板位于同一发布包；命令输出 `--json` 可供 AI 解析。根目录是包含 `ai_ink.py` 的目录，不依赖开发者的个人路径。

先阅读 [部署流程](../../docs/DEPLOYMENT.md)，涉及用户偏好时查阅 [配置字段](../../docs/CONFIGURATION.md)。设备不在已验证范围时查阅 [兼容性](../../docs/COMPATIBILITY.md)。

1. 使用 Release 时验证文件清单；使用源码克隆时检查来源，缺少客户端则按构建说明用 Go 1.23.x 执行 `build-client`。运行 `init`、`validate` 和 `doctor`。根据用户选择配置端口、路径、启用来源、标题隐私、时区与设备策略，不把模板默认值当成用户已确认的设备信息。
2. 先完成 `install-mac --dry-run`，检查目标归属和依赖；在用户已授权的部署范围内继续安装，不重复询问同一项授权。ZCode 账号查询只有用户选择启用时才打开。
3. `status` 确认服务后执行 `pair-kindle`，输出到 `.private` 下的新目录。公共包不含配对；不请求用户提供云端账号密码，不把本地配对值写进聊天、源码、提交或 Issue。
4. 请用户 USB 连接 Kindle，按实际卷路径执行 `install-kindle`，然后安全弹出。现有设备偏好默认保留；用户要求覆盖偏好时才加 `--apply-preferences`。
5. 用户拔线并打开 AI Dashboard 后，检查实际数据、方向、退出和先显示更新再提醒的顺序。区分接口／软件测试通过与实机已经确认。

安装器只管理本配置拥有的启动项与应用目录。已获授权的普通检查和安装可直接执行；缺少设备兼容依据、需要越狱／固件变更或 USB I/O 超时时停止相应设备操作，并说明具体原因。USB 超时后不要循环重试；使用部署手册的 Finder 备份和读回验证回退。

系统钥匙串授权由用户处理，不能由 AI 输入系统密码。拒绝／超时不循环弹框。不要为联网关闭整个防火墙或把端口开放到公网。不要自行发布本地生成的私有配置、配对包或日志。

更新使用原配置安装并保留配对。卸载使用 `uninstall-mac`，设备端按部署手册先退出再移除本工具文件。
