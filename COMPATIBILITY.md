# Windows compatibility · Windows 兼容清单

Match the build label on your installer to the heading below. Each catalog link points to a specific AutoTavern commit. Keep using that link even if the default branch changes.

请按安装包文件名中的版本标识查找对应条目。卡表链接固定到上游的指定提交。即使默认分支更新或目录调整，也请使用对应条目中的链接。

## M26

Demo 2 installs into its own `%LOCALAPPDATA%\TavernPractice\M26.2` folder. Close both launchers and recover any pending plugin swap with the original version first. The [previous installer](https://github.com/kaister1231/SoloStone/releases/tag/m26-demo.1) and its M26 folder remain usable. Only run one version at a time.

第 2 版使用独立目录 `%LOCALAPPDATA%\TavernPractice\M26.2`。如有待还原的插件，先用原启动器恢复。关闭旧版后直接安装新版。旧版目录保留，请勿同时运行两版。

| Component · 组件 | Required build or file · 兼容版本或文件 |
| --- | --- |
| Practice installer · 练习工具 | `TavernPractice-M26.2-Setup-x64.exe` · [Pre-release / 公开测试](https://github.com/kaister1231/SoloStone/releases/tag/m26-demo.2) |
| Windows | Windows 10 or 11 x64 · .NET Framework 4.8+ |
| Hearthstone · 炉石传说 | 37.2.0 (258741) |
| Offline host · 离线宿主 | [SoloStone 0.7.0](https://github.com/KeyStarr/SoloStone/releases/tag/v0.7.0) · `SoloStone-Setup-0.7.0.exe` |
| Card catalog · 卡表 | [cards.json](https://github.com/MCG-NJU/AutoTavern/blob/1c2086a997afde46d68c6c5992cab194ddcfce88/crates/taverngym/data/cards.json) · [AutoTavern 1c2086a](https://github.com/MCG-NJU/AutoTavern/tree/1c2086a997afde46d68c6c5992cab194ddcfce88) |
| Catalog size · 卡表大小 | 1,754,150 bytes |
| Catalog SHA-256 · 卡表校验值 | `7a02d10794cf80c56fa77b1dd235d49b892c8d3e31c2cf56887f696e2cf922a6` |

Click **Download raw file** on the linked file page. To select the entire AutoTavern checkout, use the folder containing `crates/taverngym/data/cards.json`. The launcher looks for that exact relative path in folder mode.

在上方 **cards.json** 文件页点 **Download raw file**。如果选择整个 AutoTavern 项目，启动器会从你选择的根目录查找 `crates/taverngym/data/cards.json`。

[Setup and troubleshooting · 使用与排查](README.md) · [Catalog provenance · 卡表来源](NOTICE#L211) · [AutoTavern notice · 上游声明](https://github.com/MCG-NJU/AutoTavern/blob/1c2086a997afde46d68c6c5992cab194ddcfce88/NOTICE)
