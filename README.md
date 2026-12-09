# Stadia 刷机助手

<p align="center">
  <img src="docs/cover.png" width="100%" alt="Stadia 刷机助手封面">
</p>

一个给 **Google Stadia 手柄** 用的 Windows 桌面刷机工具。双击 exe 就能用：识别手柄、引导进入 SDP、选固件、刷写、备份原厂镜像、刷入自定义镜像，全部在图形界面里完成。

> 本项目是独立桌面应用；底层刷机逻辑来自 [Stadia-Xbox-Firmware](https://github.com/Lodolala/Stadia-Xbox-Firmware)，其中 Stadia 模式 1000Hz 固件采用 [rinkehorb/stadia-rate-firmware](https://github.com/rinkehorb/stadia-rate-firmware)（MIT）的实现。

---

## 它能做什么

| 功能 | 说明 |
|---|---|
| **一键图形刷机** | 自动识别设备状态，按图文引导进 SDP，刷写后自动等待重新枚举并验收 |
| **4 个 Xbox 变体** | 先选死区形状（圆形/方形），再选按键（原厂 / 助理截图→L3R3），共 4 种组合 |
| **其他固件** | Stadia 模式 + 去死区 + 1000Hz、官方原厂镜像（回滚） |
| **有线 1000Hz** | Stadia 变体支持 250 / 500 / 1000Hz 三档，`Stadia 键 + 方向上/下` 切换，震动提示，掉电保留 |
| **双链路去死区** | 有线和蓝牙都去掉约 11.8% 的中心跳变 |
| **蓝牙震动修复** | 修复原厂蓝牙下震动报告被退回的问题 |
| **备份 App A / App B** | 把 flash 分区读回 `.bin`，带进度、速度和剩余时间，可随时取消 |
| **刷入本地镜像** | 选任意 `.bin`，先解析 build info 和目标分区，确认后再写 |
| **安全检查** | 固件 SHA-256 校验；写入前检查另一个分区非空，避免把手柄刷成无有效固件 |
| **驱动引导** | 检测 WinUSB 缺失；一键 UAC 拉起内置 Zadig，并给出精确操作步骤 |
| **HAB 绕过 / 熔丝引导** | `SP Blank` 自动先做临时 HAB 绕过；刷补丁固件前要求输入 `REOPEN` 永久烧熔丝 |
| **刷写后自检** | 刷完自动检查设备 ID 是否匹配、XInput 手柄数量、耳机/麦克风端点，给出「通过 / 有异常」结论 |
| **序列号批次拦截** | 连接手柄时读取序列号，前缀 `91`–`94` 的机器直接拒绝刷写（这类机器刷入后无法启动） |
| **救砖：切回 App B** | 刷入的镜像无法启动时，把引导槽切回原厂固件所在分区，恢复出厂状态 |
| **自动检查更新** | 启动时查询 GitHub Releases，有新版本时在左侧提示；网络不通静默跳过 |

---

## 快速开始

1. 到 [Releases](https://github.com/Lodolala/Stadia-Flasher/releases) 下载 `StadiaFlasher.exe`。
2. 用**能传数据的 USB-C 线**把手柄连到电脑本体，不要经过只供电的 Hub。
3. 双击 exe。首次运行若 SmartScreen 提示「未知发布者」，点 **更多信息 → 仍要运行**。
4. 点「开始检测」，按界面上的官方插画三步进入 SDP：

   1. **拔掉 USB 线**，让手柄关机（灯全灭）。
   2. 按住 **菜单键（···）** 不放，同时插上 USB。状态灯应保持熄灭。
   3. 松开菜单键，立刻同时按一下 **菜单 + 助理 + A + Y**。

5. 识别到 `1FC9:0135` 后会自动进入固件选择页。选一个固件，点「开始刷写」。
6. 刷完后设备会重新枚举；按几次键、推一下摇杆确认有反应。

### 兼容性说明

| 使用场景 | 状态 |
|---|---|
| Windows 有线 / 蓝牙 | ✅ 稳定 |
| Android 有线 | ✅ 稳定 |
| Android 蓝牙 | ⚠️ 偶发不稳定：配对后可能断连，或重连时一直停在「正在连接」 |
| 鸿蒙有线 / 蓝牙 | ✅ 可用 |
| iOS 蓝牙 | ✅（iOS 不支持 Xbox 360 有线协议） |

> **Android 蓝牙不稳定的处理**：手机蓝牙里删除该设备的配对 → 手柄断电重启（拔线 → 长按 Stadia 5 秒）→ 重新配对。
> 这是手柄 BLE 协议栈在 Android 上的固有行为，官方固件同样存在，与刷写无关。

### 系统要求

- Windows 10 / 11 x64
- WebView2 Runtime（Win11 通常自带；Win10 若缺失需安装 [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/)）
- 主程序**不需要管理员权限**；仅安装 WinUSB 驱动时 Zadig 会弹 UAC

---

## 固件说明

Xbox 固件用**两段选择**，先定死区形状，再定助理/截图键的行为：

| 死区形状 | 助理 / 截图键 | 设备变成 | 适合谁 |
|---|---|---|---|
| **圆形**（推荐） | 助理键无功能，**截图键 = Share**（Xbox 分享键，仅蓝牙下生效） | `045E:02F0` Xbox 手柄 | 绝大多数人；分享给别人不会让人困惑 |
| 圆形 | 助理键 = **左摇杆按下（L3）**，截图键 = **右摇杆按下（R3）** | `045E:02F0` Xbox 手柄 | 想把手柄上两个闲置键利用起来 |
| 方形 | 助理键无功能，**截图键 = Share**（仅蓝牙下生效） | `045E:02F0` Xbox 手柄 | 喜欢原厂方形包络，对角可到 1.41 |
| 方形 | 助理键 = **左摇杆按下（L3）**，截图键 = **右摇杆按下（R3）** | `045E:02F0` Xbox 手柄 | 方形手感 + 两个闲置键都用上 |

> 有线模式下没有 Share 键的位置，所以「原厂」两款的助理/截图键在有线时**都没有输出**；`L3/R3` 两款则是有线、蓝牙都生效。

「其他」里还有两个固件：

- **Stadia 模式 + 1000Hz**：`18D1:9400`，不变 Xbox，但要修死区、蓝牙震动和回报率
- **官方原厂镜像**：完全恢复出厂 Stadia，用于回滚

> 备份与镜像刷写页里也有「刷入官方原厂镜像（回滚）」和「救砖：切回 App B 启动」两个直达按钮。

四个 Xbox 变体都带：**有线耳机孔 + 麦克风**（复合 USB 描述符）、**Windows 免驱**（MS OS 描述符）、**设备名 `Xbox Wireless Controller`**、1000Hz 三档、蓝牙震动修复、双链路去死区。

> 刷完设备 ID 是 `045E:02F0`（不是上游原版的 `045E:028E`），**不要拿 `028E` 判断刷机失败**。
> 这个 ID 不与任何 Xbox 驱动 INF 匹配，因此无论换哪台电脑、怎么拔插，系统都只识别一个手柄。
> Stadia 模式那项保持 `18D1:9400` 原厂身份。

### 设备名称

刷写前可以分别指定**蓝牙名**和**有线（USB）名**，两者互不影响，都支持「自动」和「全自定义」：

| 位置 | 选项 | 说明 |
|---|---|---|
| 蓝牙 | **原厂自动**（默认） | 由手柄生成：`Stadia` + 序列号后 4 位 + `-` + 蓝牙 MAC 后 2 字节，例如 `StadiaSYDK-d278` |
| 蓝牙 | **自定义** | 自己填，最多 24 个字符；留空等同于「原厂自动」 |
| 有线 | **原厂 Stadia** | `Stadia Controller rev. A` |
| 有线 | **自定义** | 自己填，最多 24 个字符；留空回退到原厂名 |

**字符集**：大小写字母、数字、空格、符号（可见 ASCII）。中文、全角字符、emoji 不支持（固件字段是单字节）。

**注意事项**

- 蓝牙广播受 BLE 31 字节限制，搜索列表里约显示 **15 个字符**，配对后显示完整名。建议控制在 15 字符内。
- **自动命名需要断电重启一次**：固件在 USB 初始化阶段才擦除旧的 `BleName`，晚于蓝牙栈读取名字。
- 有线名是直接写进固件产品字符串，刷完立刻生效；但 Windows 会缓存显示名，设备管理器/音频端点若仍显示旧名字，拔插一次或等几分钟即可刷新。
- 名称选项只对 Xbox 固件生效；选 Stadia 模式或官方原厂镜像时，名称选项会隐藏。

**自动名称可恢复**

早期版本把自定义名写死进手柄的设置存储，之后刷任何固件都会显示旧名。现在：

1. 选择「蓝牙 · 原厂自动」刷一次 → 固件会擦除旧的 `BleName`
2. 之后刷**任何非自定义镜像**（含官方原厂镜像、Stadia 模式镜像、本工具默认镜像）都会保持自动名称

### 1000Hz 怎么用

选任意 Xbox 变体刷完后：

- 默认 250Hz
- 按 `Stadia 键 + 方向上` 依次切到 500Hz、1000Hz，每按一次震动提示
- 按 `Stadia 键 + 方向下` 往回切
- 档位掉电保留

实测中位间隔 **1.000 ms**，96.5% 的中断落在 0.5–1.5 ms。1000Hz 只作用于**有线**；蓝牙维持原厂约 125Hz。

### 蓝牙配对

长按 `Stadia + Y` 约 2 秒，状态灯闪橙色，然后在系统蓝牙设置里配对 **`Xbox Wireless Controller`**（搜索列表里可能显示为截断的 `Xbox Wireless C`，那是 BLE 广播包 31 字节的限制，配对后即为完整名）。

---

## 高级功能

### 备份镜像

在「选择固件」页底部的高级区：

- **备份 App B（原厂）**：读 `0x840000`，也就是你出厂固件所在分区
- **备份 App A**：读 `0x040000`，当前补丁固件所在分区

备份文件直接存到「下载」文件夹，文件名类似 `stadia_appb_20261204_181500.bin`。

> 受限 flashloader 拒绝批量读，只能逐 4 字节读，**1 MB 约 20 分钟**。界面有实时进度、速度和剩余时间，点「取消备份」会立刻停止并删除不完整的文件。

### 刷入本地镜像

点「刷入本地镜像」选一个 `.bin`，工具会先解析：

- 文件大小与 SHA-256
- build info 魔数和 footer
- reset handler 地址，判定目标分区
- 是否带 IVT

确认页无误后才写入。写入前会读 flash 布局，**目标 App A 时确认 App B 有固件，目标 App B 时确认 App A 有固件**，防止把手柄刷成无有效固件。

### WinUSB 驱动

手柄进 SDP 后是 `1FC9:0135`。如果 Windows 用 HID 驱动占着，libusb 打不开，界面会出现「一键装驱动」：

1. 点「一键装驱动（自动）」，弹 UAC 时点「是」
2. 程序在后台导入内置驱动包与自签证书，装完自动重新检测并进入下一步

exe 内置了 SP / FR 两套 Zadig 生成的 WinUSB 驱动包（INF + CAT + 证书），通过 Windows 自带的 `certutil` + `pnputil` 静默安装，无需手动操作 Zadig。烧熔丝后产品名从 SP Blank 变为 FR Blank，需再装一次。

若自动安装失败，驱动页底部「自动安装失败？展开 Zadig 手动步骤」里保留内置 Zadig 2.9 作为兜底。驱动安装需要一次 UAC 授权（Windows 驱动签名的硬性要求），但主程序本身不需要管理员权限。

---

## 技术架构

```text
React 19 + Vite + Tailwind + framer-motion
        │  ReactBits: Magnet / SpotlightCard / DotField / BlurText / GradientText
        ▼
FastAPI + WebSocket（本地回环，仅 127.0.0.1）
        │  sdp_watch / stadiatool 进程内执行
        ▼
pywebview（系统 WebView2）→ PyInstaller onefile exe
```

- 单文件 exe 内置：Web 前端、Python 运行时、5 个固件、flashloader、payload、Zadig 2.9。
- 任务进行中暂停状态轮询，避免 libusb 并发访问导致 `USBError [Errno 5]`。
- 所有耗时操作通过 WebSocket 推日志，UI 实时显示。

## 从源码构建

```bash
git clone https://github.com/Lodolala/Stadia-Flasher.git
cd Stadia-Flasher

# 1. Python 依赖
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt

# 2. 前端
cd web
npm install
npm run build
cd ..

# 3. 图标（可选，仓库已带生成结果）
cd build
python make_icon.py        # 需要 Pillow

# 4. 收集资源并打包
python prepare.py
python -m PyInstaller --noconfirm --clean flasher.spec
```

产物：`build/dist/StadiaFlasher.exe`。

> `prepare.py` 需要从同级目录读取 `Stadia-Xbox-Firmware/` 和 `Stadia手柄刷写离线包/工具/`。如果单独 clone 本仓库，请先把这两个目录放在同级，或直接下载 Release 里已打好的 exe。

### 开发模式

```bash
cd server
python run.py --dev --port 8765
# 浏览器打开 http://127.0.0.1:8765
```

---

## 安全边界

- 刷写前校验固件 SHA-256，哈希不符直接中止
- 写入前读 flash 布局，确认另一分区有有效固件
- 备份中途出错或取消会删除半截文件，不会留下「假备份」
- 只操作应用分区，不擦熔丝、不改序列号
- SDP 使用 NXP 芯片的 ROM 漏洞，**杀毒软件可能误报**，这不是病毒行为

## 常见问题

**Q：Defender 报毒怎么办？**
A：刷机工具依赖 SDP 缓冲区溢出，特征与恶意软件重合。可添加白名单；发布页的 exe 未做代码签名，SmartScreen 会提示未知发布者。

**Q：刷完还是原厂 250Hz？**
A：1000Hz 只在第 3 项 Stadia 模式固件里有，且需要按 `Stadia + 方向上` 切档。

**Q：蓝牙能到 1000Hz 吗？**
A：不能。1000Hz 只作用于有线；蓝牙维持原厂约 125Hz。

**Q：备份为什么这么慢？**
A：flashloader 拒绝批量读，只能逐字读，1 MB 约 20 分钟。这是硬件限制，不是程序卡死。

**Q：提示 `SP Blank RT Family` / 载入 flashloader 失败怎么办？**
A：这是熔丝未烧。刷机助手会先做一次**临时 HAB 绕过**（不烧熔丝、仅本次启动有效）来载入 flashloader。
要刷补丁固件并让它启动，还必须在界面输入 `REOPEN` 永久烧掉 `FIELD_RETURN` eFuse；这一步不可逆。

**Q：刷写时刷新窗口会怎样？**
A：不要这么做。刷写期间请保持窗口和 USB 连接稳定。

---

## 致谢

- [Lodolala/Stadia-Xbox-Firmware](https://github.com/Lodolala/Stadia-Xbox-Firmware) — 本工具内置的固件来源：3.5mm 耳机孔与麦克风修复、耳机免驱（MS OS 复合描述符）、助理/截图 → L3/R3 映射、双链路去死区、蓝牙震动修复、Xbox 设备名
- [rinkehorb/stadia-rate-firmware](https://github.com/rinkehorb/stadia-rate-firmware) — Stadia 原厂身份 + 1000Hz 实现，MIT
- [reactbits.dev](https://reactbits.dev) — 动画组件源码
- [pbatard/libwdi / Zadig](https://github.com/pbatard/libwdi) — WinUSB 驱动安装
- Google Stadia Controller 社区工具链

详细归属见 [NOTICE.md](NOTICE.md)。

## 许可

本项目自有代码采用 [MIT License](LICENSE)。第三方组件按其各自许可使用。
