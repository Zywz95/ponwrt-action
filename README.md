# PonWrt Actions Assembly

本仓库是一个**超精简 GitHub Actions 组装仓库**（仅 13 个受控文件，不包含 OpenWrt / ImmortalWrt 源码树，也不再维护多余的 `package/` 打包目录）。构建时动态浅克隆上游 [`pbs05/ponwrt`](https://github.com/pbs05/ponwrt) 并锁定 [`pbs05/openwrt-pon-drivers`](https://github.com/pbs05/openwrt-pon-drivers) 提交，叠加本仓库的配置片段、根文件系统覆盖层（并动态拉取上游 `apk` 公钥）与幂等驱动/LuCI 修补脚本，自动编译 `airoha/an7581` 与 `airoha/an7583` 固件。

## 仓库结构

- `.github/workflows/release-fork.yml`：核心编译与发布工作流（支持手动指定 `ponwrt_ref` / `pon_drivers_ref` 试编上游分支或 PR，以及通过可选输入 `honk_tag` 回滚/锁定指定 `honk` Release 版本；在进入构建矩阵前自动做 Tag/Release 冲突快速失败校验）。
- `.github/workflows/sync.yml`：统一轮询工作流（每 6 小时 `:30` 运行，并支持手动触发），检查 `pbs05/ponwrt` 与 `pbs05/openwrt-pon-drivers` 更新，有变化时更新 `configs/state.json` 并触发 `release-fork.yml`（编译发布成功后由 `release-fork.yml` 自动打 Tag；构建时自动拉取最新 `honk` Release，`honk` 单独更新不会触发编译）。
- `.github/workflows/ci.yml`：快速静态校验工作流（~15 秒，监听 `push` 与 `pull_request`），执行单元测试、UCI 脚本权限与 `sh -n` 检查、JSON/YAML/`github-script` JS 语法校验及 LF 换行符检查。
- `configs/ponwrt-fork.config`：同时叠加到 `an7581` 与 `an7583` 的配置片段（启用内核 BTF、`honk` + LuCI 中文包、`Vantage` 主题、禁用 `argon`、屏蔽未发布运行时 feeds）。
- `configs/state.json`：统一追踪 `ponwrt` 与 `pon_drivers` 当前锁定版本的状态文件。
- `files/`：根文件系统覆盖层：
  - `files/etc/apk/repositories.d/customfeeds.list`：预置 `daeuniverse` 与 `vantage` 用户态 `apk` 软件源（对应签名公钥在构建期分别从 `openwrt.daeuniverse.org` 与 `anothadev.github.io/luci-theme-vantage` 动态拉取并验签）。
  - `files/etc/honk/config.dae`：预置 `honk` 全局/DNS/分流规则与分组模板（不含节点，构建期设权 `0600`）。
  - `files/etc/uci-defaults/99-network-defaults`：首次启动保守网络默认配置脚本（`0755`）。
- `scripts/patch-airoha-xpon.py`、`scripts/patch-luci-upnp.py`：构建期幂等修补脚本。
- `tests/test_patch_airoha_xpon.py`：补丁脚本单元测试（本地运行 `python3 -m unittest discover -s tests -v`）。

## 固件特性

- **双目标构建**：同时产出 `an7581` 与 `an7583` 固件归档，内附完整版本元数据 `source-versions.json`。
- **honk + BTF**：从官方 `daeuniverse/openwrt-packages` 与 `daeuniverse/honk` 源码构建 `honk`、嵌入式 doona UI、`luci-app-honk` 与中文语言包，启用 `CONFIG_KERNEL_DEBUG_INFO_BTF=y` 及 `vmlinux-btf-builtin`。手动触发 `release-fork.yml` 时可填写 `honk_tag`（如 `v0.1.0-beta.6`）以指定或回滚 `honk` 版本。
- **Vantage 主题**：构建时拉取最新 `anothaDev/luci-theme-vantage` Release 并移除 `luci-theme-argon`。
- **保守网络默认项**：首次启动关闭流卸载与 dnsmasq DNS 重定向；通过 `files/etc/apk/` 预置 `daeuniverse` 与 `vantage` 用户态 `apk` 源，并在构建期动态拉取并校验对应签名公钥。
- **构建加速**：合并 `apt-get` 依赖安装、`ponwrt/dl` 下载缓存按目标精确键命中（位于 `pon_drivers` 锁定之前避免驱动更新击穿缓存），并增加轻量 `~/.cargo/registry/cache` 缓存。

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
