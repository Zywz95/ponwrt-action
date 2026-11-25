# PonWrt Actions Assembly

精简的 GitHub Actions 固件组装仓库（不含 OpenWrt 源码树）。构建时按锁定提交拉取上游 [`pbs05/ponwrt`](https://github.com/pbs05/ponwrt) 与 [`pbs05/openwrt-pon-drivers`](https://github.com/pbs05/openwrt-pon-drivers)，叠加自定义配置、覆盖层文件与幂等补丁，自动编译并发布 `airoha/an7581` 与 `airoha/an7583` 固件。

## 特性

- **自动同步与发版**：每 6 小时（`:30`）轮询 `ponwrt` 与 `openwrt-pon-drivers`，有更新时自动触发双目标编译并在成功后打 Tag 发布 Release；支持手动指定 `ponwrt_ref`、`pon_drivers_ref`、`honk_tag`。
- **honk + 内核 BTF**：源码构建最新 `daeuniverse/honk`（含嵌入式 doona UI）及 `luci-app-honk` 中文包，开启 `CONFIG_KERNEL_DEBUG_INFO_BTF=y` 与 `vmlinux-btf-builtin`，预置不含节点的 `/etc/honk/config.dae` 规则模板。
- **Vantage 主题**：集成最新 `anothaDev/luci-theme-vantage` 并移除 `luci-theme-argon`。
- **网络默认项与软件源**：首次启动关闭流卸载与 dnsmasq DNS 重定向；预置 `daeuniverse` / `vantage` 用户态 `apk` 源，构建期动态拉取并校验签名公钥。
- **驱动与 LuCI 补丁**：幂等修复 `luci-app-upnp` nftables 计数正则，并为 `airoha-xpon` 添加 AN7583 XG-PON BWmap 兼容参数。

## AN7583 `xgpon_stock_bwmap` 补丁

构建期由 `scripts/patch-airoha-xpon.py` 幂等注入 `xgpon_stock_bwmap` 模块参数与 debugfs 字段（若上游合入官方修复会自动跳过）：

- `an7583` 默认开启 `xgpon_stock_bwmap=1`（控制面启动时写入 `AIROHA_XGPON_DBG_BWM_CHK_CTRL = 0x00820000`，解决部分华为 OLT 下 O5 后掉线重注册）。
- `an7581` 默认关闭（`0`），OMCC 默认端口保持 `0xb0` 不变。
- **刷机后核验**：
  ```sh
  cat /sys/module/airoha_xpon/parameters/xgpon_stock_bwmap  # AN7583=Y, AN7581=N
  cat /etc/modules.d/*airoha-xpon*
  cat /sys/kernel/debug/airoha-xpon/pon_mac                 # 查看 bwmap_check_control
  ```
- **免刷机关闭**：将 `/etc/modules.d/*airoha-xpon*` 中的 `xgpon_stock_bwmap=1` 改为 `0`（或删除）后重启。

## 仓库结构

| 路径 | 说明 |
| --- | --- |
| `.github/workflows/release-fork.yml` | 双目标编译、校验与发布 Release 工作流 |
| `.github/workflows/sync.yml` | 每 6 小时检查上游更新并触发编译 |
| `.github/workflows/ci.yml` | 推送/PR 静态检查（单测、语法、LF 换行） |
| `configs/ponwrt-fork.config` | 双目标通用配置片段 |
| `configs/state.json` | 追踪 `ponwrt` 与 `pon_drivers` 当前锁定提交 |
| `files/etc/honk/config.dae` | 预置 `honk` 全局/DNS/分流规则模板（不含节点，权限 `0600`） |
| `files/etc/apk/repositories.d/customfeeds.list` | `daeuniverse` 与 `vantage` 用户态 `apk` 软件源 |
| `files/etc/uci-defaults/99-network-defaults` | 首次启动网络默认配置脚本（`0755`） |
| `scripts/patch-airoha-xpon.py`、`scripts/patch-luci-upnp.py` | 构建期幂等修补脚本 |
| `tests/test_patch_airoha_xpon.py` | 补丁单元测试（`python3 -m unittest discover -s tests -v`） |
