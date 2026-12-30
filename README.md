# PonWrt Actions Assembly

> [!IMPORTANT]
> **本项目已关闭，停止维护。**
>
> [PonWrt 上游 `master` 分支](https://github.com/pbs05/ponwrt/tree/master)已修复本项目所针对的绝大部分问题，因此本仓库不再同步上游、构建或发布新固件。后续更新请关注上游项目。以下文档和历史版本仅供参考。

精简的 GitHub Actions 固件组装仓库（不含 OpenWrt 源码树）。构建时按锁定提交拉取上游 [`pbs05/ponwrt`](https://github.com/pbs05/ponwrt) 与 [`pbs05/openwrt-pon-drivers`](https://github.com/pbs05/openwrt-pon-drivers)，叠加自定义配置、覆盖层文件与幂等补丁，自动编译并发布 `airoha/an7581` 与 `airoha/an7583` 固件。

## 可用机型

构建直接采用上游 [`pbs05/ponwrt`](https://github.com/pbs05/ponwrt) 的 `configs/an7581.config` 与 `configs/an7583.config`，Release 产物分别打包为 `ponwrt-an7581.tar.zst` 与 `ponwrt-an7583.tar.zst`，当前包含以下机型：

| SoC | 机型 | Profile（固件标识） | 原厂校准/身份数据分区 |
| --- | --- | --- | --- |
| AN7581 | FiberHome AN4475-G2 | `fiberhome_an4475-g2` | `factory`（2 MiB AN4-2MiB） |
| AN7581 | FiberHome HG5382A | `fiberhome_hg5382a` | `factory` |
| AN7581 | FiberHome HG5585F CT | `fiberhome_hg5585f-ct`、`fiberhome_hg5585f-ct-usb-sfp` | `factory` |
| AN7581 | FiberHome HG5585F CU | `fiberhome_hg5585f-cu`、`fiberhome_hg5585f-cu-usb-sfp` | `factory` |
| AN7581 | Gemtek XG2010G | `gemtek_xg2010g` | `dsd` |
| AN7581 | Nokia XG-040G-MD (UBI) | `nokia_xg-040g-md-ubi`、`nokia_xg-040g-md-ubi-usb-sfp` | `bosa`、`ri` |
| AN7581 | Nokia XG-040G-TF (UBI) | `nokia_xg-040g-tf-ubi` | `bosa`、`ri` |
| AN7581 | UnionMan UNG00A | `unionman_ung00a` | `reservearea` |
| AN7581 | ZNXT ZN504XG-D | `znxt_zn504xg-d` | `reservearea` |
| AN7581 | ZNXT ZN515XG-D | `znxt_zn515xg-d` | `reservearea` |
| AN7583 | Nokia XG-040G-MF | `nokia_xg-040g-mf`、`nokia_xg-040g-mf-ubi` | `bosa`、`ri` |

> [!NOTE]
> - 刷机前请先通过 [`AN758x-Stock2UBI`](https://github.com/pbs05/an758x-stock2ubi) 备份原厂闪存并安装 [`AN758x U-Boot`](https://github.com/pbs05/uboot-an758x) 的 UBI 布局；刷入后通过 U-Boot Web 或 LuCI（**网络 → PON → 配置 → PON board data**）恢复对应分区（烽火 `factory` 需先用 [`FiberHome Factory`](https://github.com/pbs05/fiberhome-factory) 转换）。
> - 支持列表随上游配置自动同步；上游源码已定义但未在默认配置启用的机型（如 `h3c_hm2004-du`）暂不包含在 Release 产物中，待上游启用后会自动纳入。

## 特性

- **自动同步与发版**：每 6 小时（`:30`）轮询 `ponwrt`、`openwrt-pon-drivers`、`honk` 与 `luci-theme-vantage`，有更新时自动触发双目标编译并在成功后打 Tag 发布 Release；支持手动指定 `ponwrt_ref`、`pon_drivers_ref`、`honk_tag`。
- **多层构建缓存**：共享 `dl` 下载缓存与 `honk-core` 预编译二进制缓存，配合 `CONFIG_DEVEL=y` + `CONFIG_CCACHE=y` 与工具链（`staging_dir/host` + `staging_dir/toolchain-*`）缓存加速重复 CI 构建。
- **honk + 内核 BTF**：源码构建最新 `daeuniverse/honk`（含嵌入式 doona UI）及 `luci-app-honk` 中文包，开启 `CONFIG_KERNEL_DEBUG_INFO_BTF=y` 与 `vmlinux-btf-builtin`。`/etc/honk/config.dae` 由 honk 软件包提供。全新安装时服务默认关闭，启用后默认直连。使用代理需自行配置节点、代理组和分流规则。保留配置升级时可能沿用旧规则。
- **Vantage 主题**：集成最新 `anothaDev/luci-theme-vantage` 并移除 `luci-theme-argon`。
- **网络默认项与安全基线**：首次启动关闭流卸载（兼容 `honk` eBPF）与全局 Full-Cone NAT，关闭 `dnsmasq` DNS 重定向并排除 `wan`/`wan_6` 监听、设置 `min_cache_ttl=60`，禁用 `upnpd` 允许私有 WAN IPv4；预置 `daeuniverse` / `vantage` 用户态 `apk` 源，构建期动态拉取并校验签名公钥。
- **Airoha QDMA 多核中断均衡与自适应网络栈调优**：内置 `/etc/init.d/airoha-irq-affinity`（`START=24`，早于 `packet_steering` 运行），与 OpenWrt `packet-steering.uc` 自动联动，兼容双核 `an7583` 与四核 `an7581` 且在上游原生支持多核均衡时自动退让；配套 `/etc/sysctl.d/99-ponwrt-perf.conf` 与 `/etc/init.d/ponwrt-net-tune`（`START=12`）按 `MemTotal` 自动分档（256M / 512M / 1G+）优化长连接代理与高速宽带 TCP/NAPI 参数。
- **驱动与 LuCI 补丁**：幂等修复 `luci-app-upnp` nftables 计数正则，并为 `airoha-xpon` 添加 AN7583 XG-PON BWmap 兼容参数。

## 构建时同步 ImmortalWrt 基础包

手动测试时勾选 `build_only`，并在 `tag` 中填写未使用的测试名称。工作流会编译、校验并上传两个目标的 Actions 产物，跳过创建 Git 标签和 Release。

每次 **Release PonWrt Fork** 开始时解析一次 `immortalwrt/immortalwrt` 的 `master` 提交，AN7581 和 AN7583 共用同一个 SHA。自动构建和手动构建都默认开启。ImmortalWrt 单独更新不会触发发版。

| 手动发版输入 `immortalwrt_ref` | 行为 |
| --- | --- |
| 留空或 `master` | 取本次构建开始时的最新主线 |
| 分支、标签或完整提交 SHA | 从指定提交同步，复现时建议填上次的 SHA |
| `ponwrt` | 关闭此次同步，沿用 PonWrt 的基础包 |

[`scripts/sync-base.py`](scripts/sync-base.py) 在安装 feeds 前按黑名单同步 `package/` 下的用户态软件包。脚本通过最外层 `Makefile` 识别包目录，按 Git 共同祖先比较两边的改动。新增的普通包和依赖自动纳入，补丁、配置和源码随包一起更新。上游删除且 PonWrt 未修改的包也会从构建目录移除。最终编入固件的包仍由目标配置和 `make defconfig` 决定。

保护规则集中在脚本的 `DENYLIST`、`HARDWARE`、`KERNEL_RULES` 和 `BRIDGE` 中。

- 保留 PonWrt 的内核、工具链、Airoha 和 PON 组件、硬件固件、引导、刷机及无线栈相关包。PON 驱动仍由 `pon_drivers_ref` 控制。脚本还会检查各版本的 Makefile 和 `.mk` 文件，排除在普通目录中构建内核模块的包，如 `fullconenat-nft`。
- `base-files` 仅同步新版 procd 所需的 `lib/functions.sh`。旧版登录脚本仍使用 `/etc/profile.d` 时，BusyBox 保留原安装路径。
- 若 PonWrt 定制了 `netifd` 或 `firewall4`，同时保留两者以保护桥接卸载补丁。其他可同步包若两边都有不同改动，构建会停止并列出冲突路径。

启用同步时，构建会核对最终 `.manifest` 中的关键包版本、ubus 和 libubox 的 ABI 及 PON 组件。`CHECKS` 仅指定核验项目。通过后，压缩包内的 `userspace.json` 记录共同祖先、更新、移除和保留的路径、BusyBox 兼容处理及校验版本。`source-versions.json` 记录本次上游提交。在线快照会继续滚动更新，受保护的软件包可能仍显示可升级。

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

## Airoha QDMA 中断多核均衡（`airoha-irq-affinity`）

默认情况下 `airoha_eth` 的 QDMA0（电口 `lan1` + `eth0` 交换芯片）与 QDMA1（`pon0`）硬中断全部集中在 CPU0，会触发 `packet-steering.uc` 将全部 RX 队列 RPS 强行导向其他核并产生大量跨核 IPI。本仓库内置 `files/etc/init.d/airoha-irq-affinity`（`START=24`，运行于 `START=25` 的 `packet_steering` 之前）：

- **动态识别与上游兼容**：按 `/proc/interrupts` 中的 `airoha_eth.<N>` 名称动态查找 IRQ（不写死 IRQ 编号）；若检测到上游内核/驱动/RSS 已将 `airoha_eth.*` 分散到 `>= 2` 个 CPU，脚本会自动静默跳过，不覆盖上游配置。
- **双目标自适应**：将 QDMA0（`airoha_eth.0..3`）绑至 CPU0、QDMA1（`airoha_eth.4..7`）绑至 CPU1：
  - **双核 `an7583`**：`packet-steering.uc` 自动识别双核均有硬中断，关闭多余跨核 RPS（消除跨核 IPI），CPU0/CPU1 分别直通处理电口与 PON 口流量。
  - **四核 `an7581`**：`packet-steering.uc` 自动将软件协议栈 RPS 分流至剩余的 CPU2 + CPU3，四核协同满载。
- **刷机后核验与关闭**：
  ```sh
  grep airoha_eth /proc/interrupts
  /etc/init.d/airoha-irq-affinity disable   # 如需停用并恢复默认
  ```

## 仓库结构

| 路径 | 说明 |
| --- | --- |
| `.github/workflows/release-fork.yml` | 双目标编译、校验与发布 Release 工作流 |
| `.github/workflows/sync.yml` | 每 6 小时检查上游更新并触发编译 |
| `.github/workflows/ci.yml` | 推送/PR 静态检查（单测、语法、LF 换行） |
| `configs/ponwrt-fork.config` | 双目标通用配置片段 |
| `configs/state.json` | 追踪 `ponwrt`、`pon_drivers`、`honk` 与 `vantage` 当前锁定版本 |
| `files/etc/apk/repositories.d/customfeeds.list` | `daeuniverse` 与 `vantage` 用户态 `apk` 软件源 |
| `files/etc/init.d/airoha-irq-affinity` | Airoha QDMA0/QDMA1 多核 IRQ 均衡服务（`0755`，`START=24`） |
| `files/etc/init.d/ponwrt-net-tune` | 按 `MemTotal` 自动分档设置 TCP/socket 缓冲区（`tcp_rmem`/`tcp_wmem`、`rmem_max`/`wmem_max`）与 backlog 上限（`0755`，`START=12`） |
| `files/etc/sysctl.d/99-ponwrt-perf.conf` | 内存无关的 TCP / NAPI 通用性能与代理长连接调优参数 |
| `files/etc/uci-defaults/99-network-defaults` | 首次启动网络与安全默认配置脚本（`0755`） |
| `scripts/patch-airoha-xpon.py`、`scripts/patch-luci-upnp.py` | 构建期幂等修补脚本 |
| `tests/test_patch_airoha_xpon.py`、`tests/test_overlay_files.py` | 补丁与覆盖层单元测试（`python3 -m unittest discover -s tests -v`） |

## 致谢

感谢以下开源项目与上游仓库为本仓库的构建、驱动、代理与界面提供支持：

- [`pbs05/ponwrt`](https://github.com/pbs05/ponwrt) — 上游 Airoha AN7581 / AN7583 PonWrt 固件源码与机型配置
- [`pbs05/openwrt-pon-drivers`](https://github.com/pbs05/openwrt-pon-drivers) — Airoha xPON 驱动软件包源（`airoha-xpon` 等）
- [`pbs05/an758x-stock2ubi`](https://github.com/pbs05/an758x-stock2ubi)、[`pbs05/uboot-an758x`](https://github.com/pbs05/uboot-an758x)、[`pbs05/fiberhome-factory`](https://github.com/pbs05/fiberhome-factory) — AN758x 刷机、U-Boot 引导与原厂校准数据转换工具
- [`daeuniverse/honk`](https://github.com/daeuniverse/honk) — 基于 eBPF 的透明代理核心与嵌入式 doona UI
- [`daeuniverse/openwrt-packages`](https://github.com/daeuniverse/openwrt-packages) — `honk`、`luci-app-honk`、`vmlinux-btf-builtin` 等 OpenWrt 软件包源与签名软件库
- [`anothaDev/luci-theme-vantage`](https://github.com/anothaDev/luci-theme-vantage) — LuCI Vantage 主题、配套配置插件与签名软件库
- [`aya-rs/bpf-linker`](https://github.com/aya-rs/bpf-linker) — 编译 `honk` eBPF 程序所需的 BPF 链接器
- [`immortalwrt/immortalwrt`](https://github.com/immortalwrt/immortalwrt) / [`openwrt/openwrt`](https://github.com/openwrt/openwrt) — 底层固件构建框架与软件包生态
