# PonWrt Actions Assembly

本仓库是一个**精简 GitHub Actions 组装仓库**（不包含 OpenWrt / ImmortalWrt 源码树）。构建时动态浅克隆上游 [`pbs05/ponwrt`](https://github.com/pbs05/ponwrt) 并锁定 [`pbs05/openwrt-pon-drivers`](https://github.com/pbs05/openwrt-pon-drivers) 提交，叠加本仓库的配置片段、根文件系统覆盖层、签名公钥包和幂等驱动/LuCI 修补脚本，自动编译 `airoha/an7581` 与 `airoha/an7583` 固件。

## 仓库结构

- `.github/workflows/release-fork.yml`：核心编译与发布工作流（支持手动指定 `ponwrt_ref` / `pon_drivers_ref` 试编上游分支或 PR）。
- `.github/workflows/sync-upstream.yml`：每小时整点轮询 `pbs05/ponwrt` 与 `pbs05/openwrt-pon-drivers`，更新 `configs/upstream-state.json` 并自动触发编译发布。
- `.github/workflows/honk-release.yml`：每小时 `:10` 轮询 `daeuniverse/honk` 最新版本 Release，更新 `configs/honk-release.json`（并同步上游 pin）后触发编译发布。
- `configs/ponwrt-fork.config`：同时叠加到 `an7581` 与 `an7583` 的配置片段（启用内核 BTF、`honk` + LuCI 中文包、`Vantage` 主题、禁用 `dae`/`argon`、屏蔽未发布运行时 feeds）。
- `configs/upstream-state.json` / `configs/honk-release.json`：上游提交与 `honk` Release 追踪状态文件。
- `files/`：根文件系统覆盖层（`/etc/apk/repositories.d/customfeeds.list` 与 `/etc/uci-defaults/99-network-defaults`）。
- `package/daeuniverse-repo/`、`package/vantage-repo/`：安装用户态软件源签名公钥到 `/etc/apk/keys/`。
- `scripts/patch-airoha-xpon.py`、`scripts/patch-luci-upnp.py`：构建期幂等修补脚本。
- `tests/`：补丁脚本单元测试（本地运行 `python3 -m unittest discover -s tests -v`）。

## 固件特性

- **双目标构建**：同时产出 `an7581` 与 `an7583` 固件归档，内附完整版本元数据 `source-versions.json`。
- **honk + BTF**：从官方 `daeuniverse/openwrt-packages` 与 `daeuniverse/honk` 源码构建 `honk`、嵌入式 doona UI、`luci-app-honk` 与中文语言包，启用 `CONFIG_KERNEL_DEBUG_INFO_BTF=y` 及 `vmlinux-btf-builtin`，且显式排除 `dae` / `daed`。
- **Vantage 主题**：构建时拉取最新 `anothaDev/luci-theme-vantage` Release 并移除 `luci-theme-argon`。
- **保守网络默认项**：首次启动关闭流卸载、FullCone NAT 与 dnsmasq DNS 重定向；预置 `daeuniverse` 与 `vantage` 用户态 `apk` 源和签名公钥。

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
# 1. 在 GitHub 新建空仓库（例如 Zywz95/ponwrt-actions，不要初始化 README）
# 2. 在本地将本分支推送为新仓库的 main 分支
git remote add assembly git@github.com:<你的用户名>/<新仓库名>.git
git push assembly actions-assembly:main
```

**迁移后必须完成的 GitHub 仓库配置**：
1. 进入新仓库 **Settings → Environments**，创建名为 **`release`** 的 Environment。
2. 在 **`release`** Environment 下添加 Secret **`PONWRT_APK_PRIVATE_KEY`**，填入与原仓库完全一致的 EC 私钥 PEM 内容（保证已刷机设备 `apk upgrade` / sysupgrade 的签名链连续性）。
3. 确认 **Settings → Actions → General → Workflow permissions** 允许 Actions 读写（工作流内已声明 `contents: write` 和 `actions: write`）。
4. 首次构建的 `dl/` 缓存为冷启动，之后每次构建会自动命中缓存。

### 方式二：替换现有仓库的默认分支（覆盖历史）

> ⚠️ 此操作会重写默认分支历史，请先确认不再需要从该仓库直接向上游 `pbs05/ponwrt` 提 PR，并做好旧分支备份（例如保留 `legacy-fork` 分支）。

```sh
# 可选：先备份当前 master
git push origin master:refs/heads/legacy-fork

# 将 actions-assembly 强制推送到 master
git push --force-with-lease origin actions-assembly:master
```
