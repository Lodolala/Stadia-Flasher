# 第三方组件与归属声明

本项目的自有代码以 `LICENSE`（MIT）发布。以下组件/资源来自第三方，按其各自授权使用。

| 内容 | 来源 | 许可 / 说明 |
|---|---|---|
| Stadia 刷机核心脚本、flashloader、payload、固件镜像 | Google Stadia Controller 社区工具链；其中 1000Hz Stadia 变体来自 [rinkehorb/stadia-rate-firmware](https://github.com/rinkehorb/stadia-rate-firmware) | rinkehorb 项目为 MIT，Copyright (c) 2026 rinkehorb |
| ReactBits 组件 `Magnet` / `SpotlightCard` / `DotField` / `BlurText` / `GradientText` | [reactbits.dev](https://reactbits.dev) / [DavidHDev/react-bits](https://github.com/DavidHDev/react-bits) | 组件源码复制进 `web/src/components/reactbits/`，按其项目说明使用 |
| Zadig 2.9 | [pbatard/libwdi](https://github.com/pbatard/libwdi) | GPL-3.0；仅作为独立工具随包提供，用于安装 WinUSB 驱动 |
| FastAPI / Uvicorn / PyInstaller / pywebview | 各自 PyPI 项目 | 开源许可，见各项目仓库 |
| React / Vite / Tailwind CSS / framer-motion | 各自 npm 项目 | 开源许可，见各项目仓库 |

`build/icon-source.png` 由用户提供，图标生成脚本为 `build/make_icon.py`。

本项目不包含对第三方源码的修改声明之外的其他授权主张。若你是上述组件的权利人并需要调整署名方式，请通过 GitHub Issue 联系。
