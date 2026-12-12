# SoloStone 游戏内决策练习 · 本地原型

在离线副本主菜单关闭其他弹窗，按 F8。选择「升本」或「黑暗之赐」，稍等片刻查看两条路线的剩余金币和终局名次。关闭结果后按 F8 换题。新进程从 722 号开始。按钮沿用客户端的确认和取消图标，图标不代表选择对错。

此原型把本地引擎的单步选择接入原生弹窗。它没有开启联网入口，也没有加载战棋棋盘、商店拖拽或战斗动画。模拟器使用旧版 37.0.2 规则、时空扭曲酒馆和黑暗之赐预设。题目、金币和排名均与账号及存档无关。样本使用相同初始种子，条件是两种操作都合法、当前金币不能同时支付两项。各自执行这一步后所有座位使用同一套强化策略继续；后续随机过程会随动作分叉。单局排名不代表期望胜率。

本地部署由两个新增文件组成。关闭离线游戏后，将副本 BepInEx/plugins 下的 DecisionLab.dll 移出插件目录即可停用。配套的 practice_decision.dll 位于单独的 TavernLab 目录。原版客户端及 SoloStone 自带插件均无需替换。插件只在构建时指定的副本目录运行，加载前检查本地模拟库 SHA-256。升级客户端、模拟库或 SoloStone 后应先重新验证兼容性。

## 复现实验

- 只使用本地 Windows 离线副本。依赖 SoloStone v0.6.0 和 AutoTavern 1c2086a，Rust 1.98.1，64 位 GNU Windows 工具链。工程不包含游戏文件。
- bridge.rs 作为独立 cdylib 根文件，依赖 taverngym 本地 crate，沿用 AutoTavern 仓库锁文件。把相邻 policies/policy_probe.rs 里从 fn intervene 开始到 fn trial 之前的策略写入 policy.inc。把 policies/presets/separate.json 复制为 preset.json。两者与 bridge.rs 放在同一构建目录。构建 release 版 practice_decision.dll。
- 用 python check.py 加模拟库绝对路径运行 100 个种子测试。输出 pairs 100 表示全部起点、两条路线及重复推演通过。
- 用离线副本绝对路径、本地模拟库绝对路径及其大写 SHA-256 替换 DecisionLab.cs.in 中的 __OFFLINE_ROOT__、__LAB_FILE__、__HASH__。使用 UTF-8 编译为 .NET Framework 类库，引用副本的 BepInEx 和游戏托管程序集。生成物仅在本地保留。
- 本机验证了加载、F8、题目显示和确认回调。722 号题两条路线为第 1、2 名，723 号为第 3、3 名。第二按钮的引擎路线已测，未单独验证该按钮的鼠标回调。
