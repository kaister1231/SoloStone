# 本地战棋源码的版权、许可与使用说明

本派生分支在 SoloStone 上增加离线战棋的模拟桥接、练习规则、原生交互、回放与验收工具。本次源码预览将完整卡表改为运行时本地输入，按插件位置加载配套库。上游的 [LICENSE](../../../LICENSE)、[NOTICE](../../../NOTICE) 和[附加许可](../../../LICENSE-ADDITIONAL-PERMISSION.md)保留原文。各文件自带的声明继续有效。

## 代码和依赖

- [SoloStone](https://github.com/KeyStarr/SoloStone) 自有代码 © 2026 SoloStone contributors，采用 GNU AGPL v3 或更高版本。本分支在此基础上提供的战棋代码沿用该许可。上游 NOTICE 列出的文档和自有数据采用 CC BY 4.0。上游将其游戏库链接附加许可明确限定在 `plugin/` 和 `installer/`，本目录不声称适用该例外。关于本目录插件二进制的链接与分发许可仍需确认。
- 继承的 `engine/` 基于 [SabberStone](https://github.com/HearthSim/SabberStone)，© 2017–2019 SabberStone Team、darkfriend77、rnilva。AGPL 版本差异和上游修改说明见根目录 NOTICE 第 2 节。该引擎与本地战棋 Rust 模拟器分开。
- 本地构建使用 [AutoTavern 1.1.0 的 TavernGym](https://github.com/MCG-NJU/AutoTavern/tree/1c2086a997afde46d68c6c5992cab194ddcfce88)，© 2026 The AutoTavern Authors。其[代码许可为 MIT](https://github.com/MCG-NJU/AutoTavern/blob/1c2086a997afde46d68c6c5992cab194ddcfce88/LICENSE)，[NOTICE](https://github.com/MCG-NJU/AutoTavern/blob/1c2086a997afde46d68c6c5992cab194ddcfce88/NOTICE) 排除游戏内容。本分支的脚本仅在用户的独立构建目录复制、修改模拟器，保留其 LICENSE 和 NOTICE。改动涉及规则修正、状态观测、战斗回放和卡表加载。使用者需自备有权使用的输入。
- 当前锁定依赖中，serde、serde_core、serde_derive、serde_json、itoa、proc-macro2、quote、syn 可选 MIT 或 Apache-2.0，memchr 可选 Unlicense 或 MIT，zmij 为 MIT，unicode-ident 在 MIT 或 Apache-2.0 之外还需遵守 Unicode-3.0。具体版权和条款以各版本源码的许可文本为准。
- 插件引用本地 BepInEx（LGPL-2.1）、HarmonyX（MIT）、Unity 和游戏程序集。上游加载器组件的版本和归属见根目录 NOTICE。此源码预览不附带这些库，不授予对第三方软件或游戏内容的权利。

## 免责声明

本项目是非商业爱好者制作的单机离线研究和练习分支，与暴雪娱乐（Blizzard Entertainment）无关联，未获其认可、批准或赞助。《炉石传说》及相关商标、美术、卡牌文本等内容归暴雪娱乐及相应权利人所有。

本次源码发布不提供官方客户端、游戏程序集、美术、音频、登录凭据、战棋完整卡表或预编译插件。代码和测试使用部分卡牌标识、名称和规则片段。仓库历史及上游另有卡牌事实文件，详见根目录 NOTICE 第 5 节，开源许可不扩展到第三方游戏内容。请自备合法本地客户端，遵守适用法律、许可与用户协议。不要用于绕过官方在线服务、反作弊或付费内容。上述用途说明不改变现有开源许可。

在适用法律允许的范围内，本项目按原样（AS IS）提供，不作任何明示或默示担保。使用风险由使用者承担。请备份自己的离线环境。修改路径或附上声明均不构成第三方分发授权。
