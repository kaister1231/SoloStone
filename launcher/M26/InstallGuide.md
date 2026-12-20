# 酒馆离线练习 M26.2 · Windows x64 测试候选包

本项目为非官方、本地离线练习工具。暴雪及 AutoTavern 作者未为本项目背书。游戏内容归原权利人所有。安装前请确保你有权使用所需软件与数据，详见 Notices.txt。这个候选包用于兼容性测试，尚未完成公开发行审核。

## 从零开始

1. 保留自己安装的炉石。此次适配 Windows 版 37.2.0（构建 258741）。无需安装旧版练习插件。换版本前请先核对兼容性、备份个人存档，并确认之前的插件会话已恢复。

2. 已完成 SoloStone 0.7.0 安装的玩家可以跳过这一步。初次使用请退出战网，按照上游说明使用 SoloStone-Setup-0.7.0.exe 完成离线副本设置，然后退出 SoloStone。AppContainer 测试模式与本工具的兼容性尚未验证。
https://github.com/KeyStarr/SoloStone/releases/tag/v0.7.0

3. 如需准备卡表，可手动复制下方文件页地址到浏览器，确认版本后点击 Raw 旁边的 Download raw file 并保存原文件。不要保存网页。安装器不会打开网页或联网。
https://github.com/MCG-NJU/AutoTavern/blob/1c2086a997afde46d68c6c5992cab194ddcfce88/crates/taverngym/data/cards.json

## 环境与文件

- Windows 10 或 11，64 位，.NET Framework 4.8 或更高版本。
- 需要另行安装并登记的 SoloStone 0.7.0 和版本 37.2.0 的离线客户端。本工具只识别已验证的对应 Windows 构建。仅有战网安装目录无法启动。宿主版本有变化时请等适配更新。
- 需要你有权使用的 MCG-NJU/AutoTavern 上游原表。对应版本为 1c2086a997afde46d68c6c5992cab194ddcfce88，项目内路径为 crates/taverngym/data/cards.json，原文件大小为 1,754,150 字节。请保留文件名和内容。安装包不提供、下载或生成卡表，规则文本修正在内存中完成。
- 安装包不提供炉石、SoloStone、账号、存档或美术资源。它包含本项目的适配器、引擎、界面、声明和源代码快照。无需 Python、Git 或 Rust。

## 使用

1. 运行安装程序，点击「安装 / 修复」。安装在当前用户的 %LOCALAPPDATA%\TavernPractice\M26.2。保留安装程序，可再次打开、修复或卸载。也可以直接运行安装目录中的 TavernPractice.exe。
2. 点「打开启动器」，确认离线副本通过校验。选择本机 cards.json 或包含 crates 的 AutoTavern 项目根目录。若提示版本不匹配，确认没有选择网页、压缩包或经过编辑的文件。
3. 退出已运行的炉石和 SoloStone。点击「打开离线版」，在 SoloStone 窗口点击开始游戏。首次使用无需先装旧版战棋插件。程序仅在已登记的离线副本中临时加入自己的插件，或备份并替换已识别的旧版。遇到未知同名插件会停止。
4. 关闭游戏和 SoloStone 后等待还原完成，再关闭启动器。如遇异常退出，先关游戏和 SoloStone，重新打开本程序后点击「恢复插件」。如果文件已被外部修改，请保留现状与 State 目录中的恢复记录。
5. 卸载前先结束会话并关闭启动器。卸载只移除匹配的程序文件。程序不会清除档案、其他文件或单独安装的宿主。

## 导出对局反馈

对局中点齿轮里的「导出本局记录」。回到大厅后可点「导出上局记录」，退出游戏后也可以在启动器里点同名按钮。每次在桌面新建一个 Tavern-*.json，不会覆盖之前的导出。反馈时请写明遇到问题的回合和现象，自行检查并决定是否附上文件。是否允许用于人机训练请另外说明。

文件包含离线种子、规则开关、引擎与卡表版本标识、英雄编号、操作顺序、每步操作前的回合、金币和酒馆等级，以及对局状态和结算名次。只记录引擎接受的操作，不含账号、昵称、路径、聊天或原始日志。程序不会自动上传。

本地只保留最近一局缓存，位置为 %LOCALAPPDATA%\TavernStandalone\Seeds\last-match.json。选好英雄、切换回合、结算及正常退出时更新。异常退出可能缺少本回合的最后几步。旧版只保存种子的对局无法补出操作记录。

# Tavern Offline Practice M26.2 · Windows x64 test candidate

Unofficial local practice tool. No endorsement by Blizzard or the AutoTavern authors. Use only software and data you have permission to use. See Notices.txt. Public release review is pending.

1. Keep your existing Windows Hearthstone installation, version 37.2.0 (build 258741). Check compatibility, back up personal saves and restore any pending plugin session before changing installations. No old practice plugin is needed.

2. If you do not have SoloStone 0.7.0, close Battle.net and follow the upstream Windows setup instructions for SoloStone-Setup-0.7.0.exe. Close SoloStone once its offline copy is ready. We have not tested compatibility with the AppContainer beta.
https://github.com/KeyStarr/SoloStone/releases/tag/v0.7.0

3. If you need the catalog, copy the following file page into your browser. Choose Download raw file next to Raw. Save the original file as cards.json. Saving the web page will not work. The installer never opens a browser or downloads files.
https://github.com/MCG-NJU/AutoTavern/blob/1c2086a997afde46d68c6c5992cab194ddcfce88/crates/taverngym/data/cards.json

Requirements include Windows 10 or 11 x64, .NET Framework 4.8 or later, a separately registered SoloStone 0.7.0 installation with the supported offline client build 37.2.0, and an existing unmodified MCG-NJU/AutoTavern catalog at the revision above. The installer includes no game client, assets, SoloStone installation or catalog. It does not download or generate a catalog.

Select Install / Repair, then Open launcher. Choose your local cards.json or the AutoTavern folder containing crates. Close any running Hearthstone and SoloStone instances. Select Open offline practice and then Play in SoloStone. The adapter is added temporarily to the verified offline copy. No previous adapter is required. Unknown plugins with a conflicting filename are left untouched.

Close both the game and SoloStone before exiting the launcher. After an interruption, use Recover plugin before uninstalling. Keep the setup file for later launches and removal. The per-user install folder is %LOCALAPPDATA%\TavernPractice\M26.2. Uninstall preserves personal data, changed files and unrelated files.

## Match feedback

Use the gear menu during a game or in the lobby, or choose Export last match in the launcher after closing the game. Each click saves a separate Tavern-*.json on your desktop. Review it before sharing and include the turn and symptom. Indicate separately if you consent to use for bot training.

The export contains the seed, rules, build identifiers, hero ID, accepted actions with turn, gold and tier, and match outcome. The app sends nothing automatically. One local checkpoint is kept beside the last seed in %LOCALAPPDATA%\TavernStandalone\Seeds\last-match.json. A crash may lose recent steps. Games from earlier seed-only versions lack actions.

## Development snapshot

Source.zip includes the project source snapshot from the reviewed Git commit and the Windows package build scripts. See engine/host/README.md for the separately prepared historical provider and launcher/README.md for the older development front end. The packaged front end is in launcher/M26/. Building the engine requires separate reviewed source inputs. The packaging script takes the already verified M26.2 session binary, local references and the project source, using Python 3.11 on the build machine.

python packaging/build.py --source <project-checkout> --session <verified-TavernSession.exe> --output <empty-build-directory>

The version marker M26.2 describes engine compatibility. No diagnostic fixture, saved game, machine-specific verification receipt or player catalog belongs in a package.
