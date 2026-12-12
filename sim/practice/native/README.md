# 离线大厅和卡牌详情

此分支在 SoloStone 0.6.0 的独立 Windows 副本里加载两个可分别停用的 BepInEx 插件。仅在编译时指定的副本目录生效。无需替换 SoloStone 主插件。

- LocalLobby 连接主菜单第三个按钮和客户端的原生大厅。可用 F10 请求打开或返回。大厅仅作预览，不提供组队、联网匹配、购买或原生对局。20 秒未完成过渡时尝试返回主菜单。
- PracticeBoard 通过 F9 打开现有模拟器的独立操作面板。先悬停或选中查看规则，右键或按「卡牌详情」请求客户端预览。英雄对应技能。模拟文字以 37.0.2 规则为准，客户端预览按实际安装版本显示，数值可能不同。收起后按 F9 继续，关闭进程会丢失这局。
- 原有 F8 练习保留。停止使用时退出离线副本，移走相应插件即可。不要把这些文件放进官方客户端。

## 本地构建

1. 仅需大厅时，在 PowerShell 7 中运行 build.ps1，传入 OfflineRoot（已安装 SoloStone 的 client 目录）和 OutputDirectory（独立临时构建目录）。输出的 LocalLobby.dll 属于本地构建产物。
2. 如需 F9 的模拟器桥接库，按相邻 decision 目录的 Rust 构建说明操作，使用本目录的 bridge.rs，库名改成 practice_board。仍使用相同的 policy.inc 和 preset.json。运行 python -X utf8 check.py 并传入该库的路径。校验包括英雄技能、首轮商店说明、非法操作状态保持、买入、打出、首次结算和 30 局模拟。
3. 将库放在本地固定位置，在构建时额外指定 BoardLibrary 的绝对路径以生成 PracticeBoard.dll。路径和 SHA-256 均在编译时绑定。退出离线客户端后，只把需要的托管插件放入副本的 BepInEx/plugins。
4. 只提交源代码和说明。不要提交依赖、客户端文件、日志、编译时替换后的路径或二进制。
