# PonWrt Actions Assembly

本仓库是一个**超精简 GitHub Actions 组装仓库**（仅 14 个受控文件，不包含 OpenWrt / ImmortalWrt 源码树，也不再维护多余的 `package/` 打包目录）。构建时动态浅克隆上游 [`pbs05/ponwrt`](https://github.com/pbs05/ponwrt) 并锁定 [`pbs05/openwrt-pon-drivers`](https://github.com/pbs05/openwrt-pon-drivers) 提交，叠加本仓库的配置片段、根文件系统覆盖层（含 `apk` 公钥）与幂等驱动/LuCI 修补脚本，自动编译 `airoha/an7581` 与 `airoha/an7583` 固件。

## 仓库结构

- `.github/workflows/release-fork.yml`：核心编译与发布工作流（支持手动指定 `ponwrt_ref` / `pon_drivers_ref` 试编上游分支或 PR，以及通过可选输入 `honk_tag` 回滚/锁定指定 `honk` Release 版本；在进入构建矩阵前自动做 Tag/Release 冲突快速失败校验）。
- `.github/workflows/sync.yml`：统一轮询工作流（每小时 `:17` 避峰运行，并支持手动触发），单次同时检查 `pbs05/ponwrt`、`pbs05/openwrt-pon-drivers` 与 `daeuniverse/honk` 最新版本 Release，以单次提交更新 `configs/state.json` 后自动打 Tag 并触发 `release-fork.yml`。
- `.github/workflows/ci.yml`：快速静态校验工作流（~15 秒，监听 `push` 与 `pull_request`），执行单元测试、UCI 脚本权限与 `sh -n` 检查、JSON/YAML/`github-script` JS 语法校验、PEM 公钥验证及 LF 换行符检查。
- `configs/ponwrt-fork.config`：同时叠加到 `an7581` 与 `an7583` 的配置片段（启用内核 BTF、`honk` + LuCI 中文包、`Vantage` 主题、禁用 `dae`/`argon`、屏蔽未发布运行时 feeds）。
- `configs/state.json`：统一追踪 `ponwrt`、`pon_drivers` 与 `honk` 当前锁定版本的状态文件。
- `files/`：根文件系统覆盖层：
  - `files/etc/apk/keys/daeuniverse.pem`、`files/etc/apk/keys/vantage-signing.pem`：直接预置到根文件系统的用户态软件源签名公钥（免去独立 OpenWrt 打包目录）。
  - `files/etc/apk/repositories.d/customfeeds.list`：预置 `daeuniverse` 与 `vantage` 用户态 `apk` 软件源。
  - `files/etc/uci-defaults/99-network-defaults`：首次启动保守网络默认配置脚本（`0755`）。
- `scripts/patch-airoha-xpon.py`、`scripts/patch-luci-upnp.py`：构建期幂等修补脚本。
- `tests/test_patch_airoha_xpon.py`：补丁脚本单元测试（本地运行 `python3 -m unittest discover -s tests -v`）。

## 固件特性

- **双目标构建**：同时产出 `an7581` 与 `an7583` 固件归档，内附完整版本元数据 `source-versions.json`。
- **honk + BTF**：从官方 `daeuniverse/openwrt-packages` 与 `daeuniverse/honk` 源码构建 `honk`、嵌入式 doona UI、`luci-app-honk` 与中文语言包，启用 `CONFIG_KERNEL_DEBUG_INFO_BTF=y` 及 `vmlinux-btf-builtin`，且显式排除 `dae` / `daed`。手动触发 `release-fork.yml` 时可填写 `honk_tag`（如 `v0.1.0-beta.6`）以指定或回滚 `honk` 版本。
- **Vantage 主题**：构建时拉取最新 `anothaDev/luci-theme-vantage` Release 并移除 `luci-theme-argon`。
- **保守网络默认项**：首次启动关闭流卸载、FullCone NAT 与 dnsmasq DNS 重定向；通过 `files/etc/apk/` 预置 `daeuniverse` 与 `vantage` 用户态 `apk` 源和签名公钥。
- **构建加速与诊断**：合并 `apt-get` 依赖安装、`ponwrt/dl` 下载缓存按目标精确键命中（位于 `pon_drivers` 锁定之前避免驱动更新击穿缓存）、增加轻量 `~/.cargo/registry/cache` 缓存，并在并行编译失败时自动回退 `make -j1 V=s` 输出精确错误日志。

## AN7583 `xgpon_stock_bwmap` 补丁说明（Option A）

构建期由 `scripts/patch-airoha-xpon.py` 以幂等方式为 `airoha-xpon` 添加 `xgpon_stock_bwmap` 布尔模块参数和 debugfs 观测字段，并仅在 **`an7583`** 目标下通过 OpenWrt `MODPARAMS` 设为默认开启（`xgpon_stock_bwmap=1`）：

- **默认行为**：
  - `an7583`：开机自动加载 `airoha-xpon xgpon_stock_bwmap=1`，在 XG-PON / XGS-PON 控制面启动时写入原厂基准值 `AIROHA_XGPON_DBG_BWM_CHK_CTRL = 0x00820000`（解决部分华为 OLT 下 O5 后 BWmap 过滤导致的掉线重注册问题）。
  - `an7581`：参数默认关闭（`0`），保持上游默认行为；10G-EPON 模式不受影响。
  - **OMCC 说明**：本补丁保持上游默认 OMCC 端口值 **`0xb0`** 不改动；如特定华为 OLT 局端需要 `0x86`，请在设备运行期按需配置。
  - **上游兼容**：若上游 `pbs05/openwrt-pon-drivers` 未来合入官方修复，补丁脚本会自动跳过重复注入；若上游采用无模块参数的无条件修复，脚本也会自动跳过 `MODPARAMS` 注入以避免写入未知内核模块参数。

- **刷机后核验**：
  ```sh
  # 查看生效的模块参数（AN7583 应输出 Y，AN7581 应输出 N）
  cat /sys/module/airoha_xpon/parameters/xgpon_stock_bwmap

  # 查看开机模块加载配置
  cat /etc/modules.d/*airoha-xpon*

  # 查看 debugfs 中的 BWmap 寄存器状态（AN7583 XG-PON/XGS-PON 下应见 bwmap_check_control: 0x00820000）
  cat /sys/kernel/debug/airoha-xpon/pon_mac
  ```

- **免刷机回退到上游默认行为（关闭）**：
  编辑 `/etc/modules.d/*airoha-xpon*`，将 `xgpon_stock_bwmap=1` 改为 `xgpon_stock_bwmap=0`（或移除该参数），保存后执行 `reboot` 即可。

## 迁移与推送指引

本仓库工作流会自动读取 GitHub 仓库的默认分支（兼容 `main` 或 `master`）。

### 方式一：推送到全新独立仓库（推荐）

可彻底脱离 ~500 MB 的全量 OpenWrt 历史包体，同时保留原 Fork 用于向上游 `pbs05/ponwrt` 提交 PR：

```sh
# 1. 在 GitHub 新建空仓库（例如 Zywz95/ponwrt-action，不要初始化 README）
# 2. 在本地将本分支推送为新仓库的 main 分支
git remote add assembly git@github.com:<你的用户名>/<新仓库名>.git
git push assembly actions-assembly:main
```

**迁移后必须完成的 GitHub 仓库配置**：
1. 进入新仓库 **Settings → Environments**，创建名为 **`release`** 的 Environment。
2. 在 **`release`** Environment 下添加 Secret **`PONWRT_APK_PRIVATE_KEY`**，填入与原仓库完全一致的 EC 私钥 PEM 内容（保证已刷机设备 `apk upgrade` / sysupgrade 的签名链连续性；若未配置，工作流会发出告警并由 OpenWrt 生成临时密钥）。
3. 确认 **Settings → Actions → General → Workflow permissions** 允许 Actions 读写（工作流内已声明 `contents: write` 和 `actions: write`）。
4. 首次构建的 `dl/` 与 Cargo 缓存为冷启动，之后每次构建会自动命中缓存。

### 方式二：替换现有仓库的默认分支（覆盖历史）

> ⚠️ 此操作会重写默认分支历史，请先确认不再需要从该仓库直接向上游 `pbs05/ponwrt` 提 PR，并做好旧分支备份（例如保留 `legacy-fork` 分支）。

```sh
# 可选：先备份当前 master
git push origin master:refs/heads/legacy-fork

# 将 actions-assembly 强制推送到 master
git push --force-with-lease origin actions-assembly:master
```
