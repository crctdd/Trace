# Trace 巨魔版 GitHub Actions 编译说明

目标：iPhone 14 Pro Max / iOS 17.0 / 已安装 TrollStore。

## 交付内容

这是叠加到原项目的编译补丁包，不是已编译 IPA。保留原工程、VPN 和 Widget 扩展，不改包名、不加入 Root/去沙盒权限。无须上传 Apple 开发者证书、描述文件或 Apple ID。

- `.github/workflows/trollstore-ipa.yml`：手动触发 GitHub macOS 云编译。
- `Tools/TrollStore/build.sh`：构建 QUIC 依赖和 arm64 真机 Release，再打包。
- `Tools/TrollStore/package_ipa.py`：校验嵌入扩展、展开权限变量、逐层 ad-hoc 签名并读回检查，生成 IPA 与 SHA-256。
- `Tools/TrollStore/test_*.py`：本地打包逻辑和构建入口测试。

基于 `crctdd/Trace` 提交 `3e8658b4c050f09d2778328846fb28227e07444d` 制作。后续上游代码变化可能需要调整。

## 一、Fork 原仓库

打开 https://github.com/crctdd/Trace ，点击右上角 **Fork**，创建到你自己的账号。

建议使用 Fork，而不是新建仓库后上传整个源码 ZIP。Fork 可以保留两个 Git 子模块及其锁定提交；直接上传源码压缩包可能丢失子模块信息。

## 二、加入补丁文件

解压本交付 ZIP，将 `.github` 与 `Tools` 目录中的新增文件合并到 Fork 的相同位置，**不要删除或覆盖整个原目录**。

### 方法 A：网页逐个上传（不用本地 Xcode）

1. 在 Fork 中打开 `.github/workflows`，选择 **Add file → Upload files**，上传 `trollstore-ipa.yml` 并提交。
2. 在仓库主页选择 **Add file → Upload files**，拖入补丁包中的 `Tools` 文件夹并提交。检查脚本最终位于 `Tools/TrollStore/`，不能是 `Tools/Tools/TrollStore/`。
3. 网页看不到 `.github` 时，在 macOS Finder 按 `Command + Shift + .` 显示隐藏文件。
4. `README-TrollStore-zh.md` 是说明文档，可选择上传到仓库根目录。

### 方法 B：Git 提交（推荐）

把下面的 `YOUR_ACCOUNT` 替换为你的 GitHub 用户名，把补丁包路径替换为实际解压目录：

```bash
git clone https://github.com/YOUR_ACCOUNT/Trace.git
cd Trace
# 假设补丁解压到 /Users/tsmac/Hermes/Trace-TrollStore-CI
cp /Users/tsmac/Hermes/Trace-TrollStore-CI/.github/workflows/trollstore-ipa.yml .github/workflows/
mkdir -p Tools/TrollStore
cp /Users/tsmac/Hermes/Trace-TrollStore-CI/Tools/TrollStore/* Tools/TrollStore/
cp /Users/tsmac/Hermes/Trace-TrollStore-CI/README-TrollStore-zh.md .
git add .github/workflows/trollstore-ipa.yml Tools/TrollStore README-TrollStore-zh.md
git commit -m "build: add TrollStore IPA cloud packaging"
git push
```

本地不必初始化子模块：云端 checkout 会递归下载。GitHub 上传 workflow 需要账号对 workflow 的写入权限。不要把 Token 写进仓库。

## 三、启动云编译

1. 打开 Fork 的 **Actions**。
2. 如果提示 Fork 的工作流被禁用，点击启用。
3. 左侧选择 **Build TrollStore IPA**。
4. 点击 **Run workflow**，选择已包含补丁的分支，再点击运行。
5. 等待完成。第一次会下载递归子模块，并编译 Rust/BoringSSL/Swift 依赖，耗时可能较长。工作流上限为 180 分钟，实际还受 GitHub 账号额度约束。

工作流选择 `macos-26` + Xcode `26.2`。制作时已核对 GitHub runner-images 的 macOS 26 镜像清单包含此 Xcode；若将来镜像移除该版本，调整 workflow 的 Xcode 版本及缓存 key，并保留 >=26.2 检查。

原仓库的 Build and Test / Lint / Format Check 是另外几条工作流；下载巨魔 IPA 时看 **Build TrollStore IPA** 的结果，不要混淆。

## 四、下载并安装

1. 成功运行页面最下方 **Artifacts** 下载 `Trace-TrollStore-iOS17-运行编号`。
2. 解压 Artifact ZIP，取出 `Trace-TrollStore.ipa`。不要把 Artifact ZIP 当成 IPA 安装。
3. 传到 iPhone，通过“共享 → TrollStore”安装；也可在 TrollStore 中选择 IPA。
4. 初次运行允许添加 VPN 配置。
5. 按应用指引安装 Trace 根证书，再到“设置 → 通用 → 关于本机 → 证书信任设置”开启完全信任，才可测试 HTTPS 解密。

## 五、真机验收

- App 能打开，不闪退。
- VPN 配置能保存并启动。
- 从 Safari 发起普通 HTTP 和 HTTPS 请求，Trace 能显示请求。
- App 与 VPN 扩展间记录能共享。
- 全隧道模式能捕获其他应用流量。
- 停止抓包后网络恢复正常。

证书绑定的 App 仍可能无法解密；这不是 TrollStore 安装能自动解决的。Widget/Live Activity 在巨魔环境下的系统注册效果也需要单独验证。

## 六、排错与验证边界

失败时下载 `Trace-build-logs-运行编号`，保留第一条真实编译错误附近上下文。仅有 `xcodebuild exit 65` 无法确定原因。

- 找不到子模块或头文件：确认使用 Fork 并保留 `.gitmodules` 和 Git 子模块，checkout 配置为 `submodules: recursive`。
- 缺 quiche：查看 QUIC Rust 编译步骤，不能跳过依赖构建。
- Xcode 版本找不到：调整 `Select Xcode` 步骤，不要降低到 26.2 以下。
- 签名检查失败：不要删掉校验强行产出 IPA，提供失败日志。
- 能安装但 VPN 失败：提供 iOS 版本、TrollStore 版本和 App 内 VPN 日志，重点检查扩展注册、权限和 App Group。

签名采用 macOS `codesign` ad-hoc，嵌入具体的 Network Extension / App Group / Keychain 权限；不是 App Store 或普通侧载签名。TrollStore 安装时会处理 CoreTrust 签名。权限中的 `5M6X766FSQ` 仅沿用原工程命名空间，以保持主程序与扩展一致，不代表拥有该开发者证书，也不需要该证书。

本地已通过 8 项测试、bash 语法检查及 actionlint 工作流检查。其中包含使用 clang 生成的 macOS 测试夹具，实际执行 codesign 签名、权限读回、嵌套框架/扩展验证和 ditto 归档；测试夹具不是 iOS 产品，也不作为 IPA 交付。完整 iOS 构建预检在本机因缺少 cargo 停止，未编译实际 Trace App；云端工作流负责安装 Rust 和检查 CMake。

**这些结果不代表 GitHub 云端已编译成功，更不代表 iOS 17 真机 VPN 已验证。当前环境 GitHub CLI 未登录，未代你推送仓库或触发远程工作流。**
