# Tavern Standalone

Offline Battlegrounds practice on Windows. Play against computer opponents on the native Hearthstone board and take as long as you need during recruitment.

[中文指南](#中文指南) · [Compatible builds and catalog links](COMPATIBILITY.md) · [Development and tests](DEVELOPMENT.md)

## Before you start

You need your own Hearthstone installation, a registered SoloStone offline copy and an unmodified AutoTavern catalog. The practice installer supplies none of these. Use only software and data you have permission to use.

Check the [compatibility list](COMPATIBILITY.md) for your installer. Download the unsigned Windows test installer from [Releases](https://github.com/kaister1231/SoloStone/releases), verify its SHA-256, then choose **Install / Repair**, then **Open launcher**. GitHub's automatic source archives cannot launch a game.

## Choose the right card catalog

The catalog lives at `crates/taverngym/data/cards.json` in **MCG-NJU/AutoTavern**. That path is relative to the AutoTavern repository. You can save the file anywhere on a local drive.

1. Open the **cards.json** link for your build in the [compatibility list](COMPATIBILITY.md). On GitHub, click **Download raw file** next to **Raw**. Keep the original name and contents.
2. In the practice launcher, select **Choose cards.json** and pick the file. If you already have the matching AutoTavern checkout, use **Choose AutoTavern folder** and select the folder containing `crates`.
3. If verification fails, check for a saved web page, a duplicate filename such as `cards (1).json`, or a different revision. The launcher checks the file name, size and SHA-256 locally. It never downloads, generates or edits the catalog.

**When updating**, follow the catalog link for the installer you use. Upstream can move the file or change its contents at the same path. The latest file on `main` may fail verification.

## Start and exit

With Hearthstone and SoloStone closed, select **Open offline practice**, then **Play** in SoloStone. Keep the practice launcher open. After you close both programs, wait for the launcher to restore the temporary plugin. If interrupted, reopen the launcher and select **Recover plugin**.

## 中文指南

这是 Windows 离线酒馆战棋练习工具。你可以在原生棋盘上和电脑对战，招募阶段不限时。请从 [Releases](https://github.com/kaister1231/SoloStone/releases) 下载未签名的 Windows 测试安装包，运行前核对 SHA-256。

1. 对照[兼容清单](COMPATIBILITY.md)准备自己的炉石客户端和已登记的 SoloStone 离线副本。请只使用你有权使用的软件和数据。在安装包中点「安装 / 修复」，再点「打开启动器」。
2. 卡表在 **MCG-NJU/AutoTavern** 仓库的 `crates/taverngym/data/cards.json`。从[兼容清单](COMPATIBILITY.md)打开与你的安装包匹配的 **cards.json**，点击 **Raw** 旁的 **Download raw file**。原文件可保存在本地任意普通文件夹，无需自己创建那几层目录。
3. 在启动器点「选择 cards.json」。如果已有匹配的 AutoTavern 源码，也可以点「选择 AutoTavern 文件夹」，选包含 `crates` 的根目录。
4. 关闭炉石和 SoloStone，点「打开离线版」，再在 SoloStone 点「开始游戏」。退出两者后，等练习启动器还原插件再关闭。异常中断时可用「恢复插件」。

**更新时请按安装包重新核对卡表链接。** 上游可能移动文件，也可能在原路径更新内容。启动器只在本地核对文件名、大小和 SHA-256，不会下载、生成或改写卡表。校验失败时，先排查是否保存了网页、文件被重命名为 `cards (1).json`，或选了上游最新版。

## Credits

This is an unofficial project. Hearthstone and its game content belong to their respective rights holders. See the [project notice](NOTICE), [license](LICENSE), [third-party notices](engine/THIRD_PARTY_NOTICES.txt) and [release scope](engine/RELEASE.md).
