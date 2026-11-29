# 维护与公开发布

## 发布输入

维护源码可与私有调试文件共存，但只能从显式允许清单导出公开目录。不要对开发者工作目录执行 `git add .` 或直接压缩上传。

```sh
python3 tools/export_public.py --output /path/to/new-clean-source
python3 tools/scan_public.py /path/to/new-clean-source
python3 tools/build_release.py --go /path/to/go1.23/bin/go
```

导出目录必须是新的。导出器只复制产品 CLI、Mac 服务端、Kindle 源码、公开配置示例、技能、测试、许可证与维护脚本；不复制旧 Git 历史、实验屏保／墙纸、私人说明、生成的启动项和本机部署文件。

在新的公开目录初始化 Git。本项目对外作者与维护者统一署名 **C.LeMay**，提交作者名使用 `C.LeMay`，邮箱使用 GitHub noreply 地址；不要意外把本机私人邮箱加入提交。GitHub 账号名和仓库 URL 使用实际托管地址，不将展示署名当作账号名替换链接。创建 MIT 仓库前核实目标账号和名称，检查导出差异、文件列表与隐私扫描结果后再推送。已有远程仓库应使用普通快进或分支，不覆盖不属于本次发布的历史。

## 验证

- Python 单元与隔离部署测试；测试自己的临时目录和随机端口，不使用维护者的真实账号。
- Go 原生桥接测试和 race 检查，Node 页面提醒／通知测试。
- 从干净导出目录再次构建 Release，解压后 `verify-release`。
- 用虚拟用户目录测试配对隔离、更新保留凭证、设备偏好保留、包校验和符号链接拒绝。
- 扫描最终压缩包解压内容，并以本机实际配对秘密作为额外匹配参考进行维护者本地检查；参考值不得进入报告、提交或日志。

仓库提供 `docs/ci.example.yml` 作为可选 CI 模板。首次发布未启用工作流：发布凭据没有 GitHub `workflow` 权限。具有对应权限的维护者可审查后将模板复制到 `.github/workflows/ci.yml`。模板只用合成数据，权限为 `contents: read`，不会读取个人账号、自动部署到维护者机器或自动发布未经检查的构建。

## Release 内容

`ai-ink-dashboard-VERSION-macos.zip` 包含 Mac 服务源码和未配对的 Kindle ARM 客户端；旁边的 `.sha256` 校验压缩包，包内 `MANIFEST.json` 校验各文件。配对只在最终用户的 Mac 本地进行。勿上传 `.private` 下的设备包。

记录本次验证的平台、仍未验证的设备和已知限制。只有在实际验证后才扩大设备兼容声明。当前旧内核客户端依赖 Go 1.23.x；升级工具链之前，需要验证目标 Kindle 内核能否运行新二进制。

## 维护捐赠入口

README 的“欢迎捐赠”与 `.github/FUNDING.yml` 的 Sponsor 入口统一指向 `SUPPORT.md`，目前该页明确标为收款渠道未开通，不使用虚构的收款账号或占位付款链接。

维护者开通渠道后，在 `SUPPORT.md` 填入自己确认可公开的赞助主页链接，并同步更新 README 中的渠道状态。需要让 GitHub 直接展示平台时，可按[官方说明](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/displaying-a-sponsor-button-in-your-repository)设置 `github`、`ko_fi` 或 `custom`；仅填写已开通、已核对的账号。

公开收款码前检查图片和收款页面展示的个人信息，不上传身份证、银行卡资料、支付后台截图或登录凭据。Fork 本项目时，应将捐赠页和 FUNDING 中的仓库地址、收款链接改为维护者自己的信息。
