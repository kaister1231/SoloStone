# SoloStone 本地战棋开发版 0.6.26

商店拖动已通过本轮实测。**芬利开局选技能仍可能与选将界面重叠并卡住**，建议暂选其他英雄。未映射的「正在孵化」、普通增益横幅及其他实机缺口见[待核实事项](OPEN_QUESTIONS.md)。本次[源码预览](RELEASE_NOTES.md)使用本地独立卡表，见[构建与回归](#源码预览的本地构建)及[版权与免责声明](NOTICE.md)。

实测范围见 [CHECKPOINT.md](CHECKPOINT.md)。[经典案例](CASES.md) 和 [待核实事项](OPEN_QUESTIONS.md) 记录已复现问题与待验证的原版规则。限定已有 SoloStone 的本地副本，源码包不含客户端依赖和账户信息。

[独立 QA 与复跑流程](QA.md) 提供证据分层、专项检查和交接判据。[路线图与团队规范](ROADMAP.md) 记录已验证范围、未完成项和后续计划。

## 手牌指向和黑暗之赐

英雄技能以模拟器的 `TargetSpec::Hand` 标记手牌指向。先核购买包的控制者和区域变化，再查任务落地后的同一实体。选项日志中的名称和区域可能仍在描述购买前的对象。

赠礼在 `bridge.rs` 的 `GIFT_LAYOUTS` 统一登记来源、已核实附魔和四个数字槽，依次为附魔 NUM_1、NUM_2 和来源法术 NUM_2、NUM_3。无动态覆盖的槽沿用本地定义。战斗按帧保留双方的战吼、亡语、酒馆法术和弃牌累计次数。修改表后须重建模拟库和插件。新增映射要有定义类型、脚本含义和对应的消息回归。未映射来源每局首次出现时记录 `Unmapped dark gift`，不推断附魔编号。

在插件日志查 `Gift readback`。本地每场另存到 `%LOCALAPPDATA%\SoloStone\GiftReadback` 下的独立日志，文件名使用 UTC 时间与随机编号，重开保留。只记录诊断摘要与未映射告警，可在退出后手动清理。

三选一先查 `choice sent`，再查 `choice source` 的实际法术、资源路径与揭示对象。原生 `ChoiceCardMgr` 的激活和结束回调分别记为 `choice reveal started`、`choice reveal callback`。横幅动作完成时逐格记录 `choice banner`，包括宿主、赠礼、激活状态、标题和正文长度。槽位从 0 起算，长度 -1 表示未找到文本组件，0 表示内容为空。回调可能交错，按来源编号配对。文字长度不能证明画面可见或语义正确。

按同一宿主和附魔编号核对。attach 是原生挂接时点，动态槽和标记可能尚未落地。pending 仍在处理任务，state 是商店读回，focus 是大卡悬停。hidden 和 filtered 分别标识隐藏和其余未入列项。手牌走 keyword，场上查 bones、banner 的挂点、数量与激活状态，再查 panel 的定义回调、资源设置与激活。每局最多 96 条去重摘要，每次最多列 12 项。手牌提示可独立于场上横幅。检查 `Gift probe unavailable`，无回调记录不能判定某次悬停结果。实机须分别核对发现、手牌、场上、三连和回店。

## 离线选将与一次性手动复测

在自有离线桌，四位英雄都能单选。每槽至多重掷一次，成功扣一个本地代币，确认英雄免费。前两槽的重掷顺序不变。旧的双选项回归仍走 -1。

新版插件和模拟库必须配套。退出游戏和旧启动器后，仅在新启动器进程的环境中指定 SOLOSTONE_LOBBY_SEED 为十进制种子，不设 TEST、TEST_MOVES 或 PREVIEW_ONCE。通过原启动器手动进入战棋，设置相同规则并点开始，按原先的槽位顺序重掷、选将、操作。第一局使用指定种子且不计普通战绩，重掷仍会消费本地代币。返回大厅后下一局恢复随机。退出该启动器后用普通快捷方式重开可恢复默认环境。

## 大厅设置

在主界面或酒馆战棋大厅，点右下角齿轮 → 战棋自定义。点击每一行切换，选「应用规则」后再开局。开始按钮直接进选将。取消会丢弃本次修改。「恢复默认」再应用会关闭全部开关。选择保留到本次进程结束，进行中的一局始终按开局配置运行。启用任一规则的对局不计入普通战绩。

|开关|范围|行为|
|---|---|---|
|七星酒馆|全桌|解锁六升七和对应卡池，不改变初始护甲|
|无限生命|本地玩家|保留受伤触发，结算后回溯英雄受伤和护甲损失|
|自由取牌|本地玩家|招募时打开右下角图鉴，点本局随从或酒馆法术，再点详情下方「获取」。满手、待选择和战斗中禁止取牌|
|无限金币|本地玩家|每次按正常费用结算，再补至 99 金。消费累计继续增长，不改战棋代币和时币|

图鉴浏览不依赖自由取牌。按钮与代币的实机验证状态见 [验收记录](CHECKPOINT.md)。历史畸变、电脑决策与固定阵容练习见 [设计草案](PRACTICE_DESIGN.md)。

## 只读验收

### 后台对局与检测能力试验

在独立输出目录使用已有的本机模拟库、客户端程序集和同版定义快照。只读测试进程独立于正在游玩的客户端。先复制 numeric.tsv 和 previews.tsv 至临时目录，避免覆盖以前的 coverage.tsv。

```powershell
./check_table.ps1 -OfflineRoot $client -OutputDirectory $out -BoardLibrary $lib -Admission -Definitions $audit -ProbeSeed 61000 -ProbeGames 64
python -B -X utf8 probe_match.py "$out/probe-61000" "$out/probe-62000" --out "$out/batch.json"
python -B -X utf8 challenge_lint.py $sample1 $sample2 --out "$out/challenge.json"
```

第一行从四张英雄中随机选一位开放英雄，按固定种子执行加权随机操作。逐包序列化、反序列化和验收，保留动作序列与逻辑快照。每个种子各跑一次，异常会继续收集后续种子，汇总后返回非零状态。原始轨迹保留在本机。用相同 SDK、库、定义和单个种子复现。单独再跑以 62000 开始的批次后，可用第二行合并分析。未加 ProbeGames 时仍运行原有固定回归。

检查 summary.json 的 STOP、STATE、SKIPPED_ATTACK 和 INCOMPLETE。VITALS 与 DAMAGE 或 ARMOR_EVENT 会交叉，SNAP_BUFF 也可能与 STAT 重叠。用种子、动作序号和目标归并。快照比对仅覆盖招募前后留在相同区域的同实体随从，磁力、光环和原生触发可能有其他表现。后台只能检查消息，无法观测客户端执行和最终画面。

第三行只接受每份含一局、同时记录 GameState 和 PowerTaskList、有配对的普通攻击和多目标增益的本地 Power.log。基于副本逐一注入故障，按新增的预期告警判定。对照不能改变原告警。资源编号试验单列，两个阶段同时持有错误编号时需要独立资产核验或实机。详细对局数据、截图、程序集和定义快照不得提交。


在本目录运行，使用 Python 3.10 或更高版本。将变量设为本次测试的离线 Power.log、同进程 LogOutput.log、原版战棋 Power.log、受信任的本地模拟库、对应 cards.json 及独立报告目录。

~~~powershell
python -B -X utf8 test_qa.py
python -B -X utf8 accept_match.py $power --adapter $log --reference $original --library $lib --cards $cards --out $report --handoff --strict
python -B -X utf8 replay_consume.py $lib
~~~

单局排查可去掉 --handoff。缺少原版参照时去掉 --reference 和它的值。缺模拟库和卡库时一并去掉 --library 与 --cards。只查启动变量用 check_handoff.py --preflight。专项测试进程只消费首个回放，退出后按普通选将处理。正常启动不设置 SOLOSTONE_LOBBY_TEST、SOLOSTONE_LOBBY_TEST_MOVES 和 SOLOSTONE_LOBBY_SEED。使用 --watch 3 时调用 lint_match.py。

## 新用户入口

见[Windows 本地安装预览](../../../TAVERN_INSTALL.md)。本次新增的双击入口与下方手动开发流程共用模拟库、模板和引用清单。入口只在用户输入 INSTALL 后调用安装步骤，预检模式不会启动游戏或写入离线副本。源码预览 2 新增 Install-Tavern.cmd 和 Start-Tavern.cmd。后者在客户端启动前取得配置文件的只读共享句柄，传给启动器并等待其退出，检测到 HDT 等记牌器时提示。用 `python -B -X utf8 sim/practice/native/test_setup.py` 在 Windows 上检查写入冲突、异常配置、备份和退出释放。

## 源码预览的本地构建

本版只发布源码。请先阅读[版权、许可和免责声明](NOTICE.md)。老版本编译记录中的固定路径不适用于本版。使用 Windows x64、PowerShell 7、Python 3.10+、仓库 `global.json` 指定的 .NET SDK、Rust 1.98 或更新的 GNU Windows 工具链。在本目录执行。将 `$auto` 指向自己合法取得的干净 AutoTavern 检出（提交 `1c2086a997afde46d68c6c5992cab194ddcfce88`，含所需本地数据），`$client` 指向独立的 SoloStone 离线副本。不要选择正式客户端。

```powershell
$work = Join-Path ([IO.Path]::GetTempPath()) ("tavern-" + [guid]::NewGuid().ToString("N"))
$pair = Join-Path $work "pair"
python -B -X utf8 build_engine.py $auto $pair
if ($LASTEXITCODE) { throw "Engine build failed" }
$lib = Join-Path $pair "practice_shop.dll"
python -B -X utf8 check_portable.py $pair
if ($LASTEXITCODE) { throw "Table verification failed" }
./build.ps1 -OfflineRoot $client -OutputDirectory "$work/plugin" -BoardLibrary $lib
./check_table.ps1 -OfflineRoot $client -OutputDirectory "$work/checks" -BoardLibrary $lib -Admission
```

- 脚本在新的仓外目录生成模拟库和经过规则修正的私有 `cards.json`，随后编译插件。输入表与生成表不可混用。`--try-older-rust` 仅用于主动尝试低于上游声明版本的兼容性测试。缺少工具链或编译失败时不要继续。
- 构建脚本不安装文件。`-ReferencesOnly` 允许仅用独立引用树编译，运行时仍检查离线插件目录、SoloStone 依赖和原生会话。可选的 `-Definitions` 用于本地卡牌定义核验。
- 仅在具备所需权限的本地离线环境中使用。先退出游戏和启动器，将旧插件、绑定库、卡表及个人档案分别备份到插件目录外。将 `plugin/LocalLobby.dll`、`pair/practice_shop.dll`、`pair/cards.json` 放在同一个离线 `BepInEx/plugins` 目录或其同一子目录。保留一份插件，勿同时加载新旧版。F9 练习插件可选，不影响原生入口。
- 插件从自身位置解析库路径，先核对 SHA-256，再加载模块。模拟库从自身位置读取卡表，校验大小与 SHA-256，按进程缓存。整组移动无需重编。更新卡表需重新生成配套模拟库及插件，单独更换库需重编插件。缺失或不匹配时停止使用并恢复配套文件。
- 本地玩家记录 `local_players.v1.txt` 仍按模拟库所在目录查找。换目录不会自动搬移旧档，切勿覆盖现有记录。回滚时先退出两进程，再移出本版三件套，恢复原插件和原绑定文件，核对备份哈希。不要上传本地输出、卡表、账户数据或日志。

## 神明印记与分段诊断

本次源码版将插件、模拟库和本地卡表配套使用。新接口 `lobby_time_ns` 只读取当前线程最近一次成功提交的计时。重建时需要本版 `prepare_replay.py` 和 `bridge.rs`。

- 普通开局看 GameEntity 的神明编号与召唤门槛。选将和额外选择完成后，首次招募才创建本地玩家的 `BG_OldGod`。在有神明的局里真实拖买、打出欢悦，检查原生印记闪动一次、悬停攻血、继续购物和战斗回店。再开无神明局检查残留。
- 对照同进程的 `BepInEx/LogOutput.log` 和 `Logs` 下对应场次的 `Power.log`。用 `Sigil readback` 对照预期、玩家、印记脚本和预览覆盖值。普通开局首次强化前可以没有覆盖值。用 `Task begin`、`Task end` 的 id 对照 PowerTaskList。慢调用或异常查 `Task call`，再看 `Session failure`、`Session exception`、`Session Unity exception`、`phase=quit` 或 `phase=processExit`。原生崩溃、强制结束和日志未刷盘都可能没有末条记录。
- `Timing session` 的 `openingReady` 包含用户选将，`afterPick` 从提交选将算起，`combatVisible` 是可见战斗阶段跨度。任务 `spanUs` 含等待，`syncUs` 仅统计准备、执行与结束方法的同步区间，差额也可能包含资源加载和调度。`maxFrameUs` 是本局主线程 Update 的最大间隔。
- `Timing step` 的 `engineUs` 包含建局或克隆、自动行动、战斗、快照和视图生成。自动行动 `advanceUs` 可能包含战斗，`combatUs` 包含全桌战斗和帧复制 `framesUs`，这些值有重叠。`closingUs`、`replayUs`、`viewUs` 分别为收尾快照、战斗回放文本和当前视图生成。`bytes` 只计桥接返回的字节。`Timing packets` 分开记录组包、同步下发和历史条数。客户端接收对象，不为计数额外序列化。后台验收的下发包含测试反序列化与校验，不能推断实机帧率。

### 单次退出取证（Windows x64）

普通对局在现有 TableMouse、持牌和目标变化、提交及重掷入口记录 Input phase。只记游戏内阶段和相对时间，不记录键值、文本或坐标。按日志顺序核对，原生提交可能早于同一帧的鼠标释放回调。Timing segment 按单调时钟在首次任务准备、重掷、选将提交、招募及战斗切段。segment 是结束的区段，next 是新区段。segmentPeakUs 将跨界 Update 间隔裁至本段，包含未到下一次 Update 的部分。beforeTask 从开始建局计，重掷另记 callUs。maxFrameUs 仍统计本局完整 Update 间隔。同步耗时、帧间隔和等待玩家的时间需分别看待。

用现有的离线安装和用户私有的新输出目录。先在隔离目录运行自检，正常样例返回 37，crash 样例只让测试副本异常退出，会产生系统错误事件。检查两个目录里的 exit.txt、日志摘要和 events 文件。只有故障样例应有 crash.dmp。每个样例退出后还需约 45 秒核对迟到事件。

~~~powershell
$csc = "$env:windir\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
& $csc /nologo /platform:x64 /main:ExitWatchChecks "/out:$out/Checks.exe" ExitWatch.cs ExitWatchChecks.cs
if ($LASTEXITCODE) { throw 'test build failed' }
foreach ($case in 'normal','crash') {
    & "$out/Checks.exe" $case
    if ($LASTEXITCODE) { throw 'inspect self-test folder' }
}
& $csc /nologo /platform:x64 /target:winexe "/out:$out/ExitWatch.exe" ExitWatch.cs
if ($LASTEXITCODE) { throw 'observer build failed' }
~~~

核对离线安装记录、清单、插件及绑定库，确认没有游戏进程和自动回放后，仅执行一次以下命令。观察器写好 ready.txt 后自行调用已安装的 SoloStone 启动器，清除子进程环境中的 SOLOSTONE_ 变量，游戏正常显示。不要再手工启动。

~~~powershell
Start-Process "$out/ExitWatch.exe" -ArgumentList '--launch', ('"'+$client+'"') -WorkingDirectory $out -WindowStyle Hidden -PassThru
~~~

在输出目录的 run-* 下核对 bound.txt。只接受本次启动器创建的指定路径、创建时间和 PID，持有同一进程句柄。两分钟未绑定或已有游戏时停止，极短命进程可能未被看到。退出时先写 exit.txt，再从本轮 LogOutput、Unity、Power 的尾部提取有限标记，保留轮换前的近期采样。按进程及报告编号关联 Application Error、Hang 和 WER。查看 errors.txt、缺失标记及 complete.txt。快速轮换、未刷盘、超出观察窗口或缺少标识的事件可能遗漏。

仅在观察到该进程创建的系统 WerFault 时尝试一次系统 MiniDumpNormal。未修改 WER 配置，未附加调试器。正常退出、强杀、自行处理的崩溃、报告进程过短或没有读取权限都可能没有转储。armed 表示已开始观察，只有写完才发布 crash.dmp。转储可能含私有栈数据和路径，仅留本机。此方案不提供故障时精确的异常上下文。

## 卡面字段验收

模拟器、客户端语言、适配器和卡库版本需对应。使用按上节准备的编译工程和安装了 UnityPy 的 Python 环境。将 $engine 指向该工程，$audit 指向新的独立目录。先执行构建，回到本目录后运行以下命令。

~~~powershell
New-Item -ItemType Directory -Path $audit -ErrorAction Stop
Push-Location $engine
try {
    cargo test --lib --release --offline --locked preview_catalog -- --nocapture > "$audit/probe.txt"
    if ($LASTEXITCODE) { throw "preview_catalog failed" }
} finally { Pop-Location }
$unity = (Get-Item "$client/UnityPlayer.dll").VersionInfo.ProductVersion.Split(' ')[0]
python -B -X utf8 scan_parity.py --cards $cards --dbf "$client/Data/Win/dbf.unity3d" --unity $unity --probe "$audit/probe.txt" --out $audit
if ($LASTEXITCODE) { throw "scan_parity failed" }
./check_table.ps1 -OfflineRoot $client -OutputDirectory $out -BoardLibrary $lib -Admission -Definitions $audit
~~~

扫描默认使用简体中文。客户端导出的数字模板、标签、模拟器探测记录和覆盖明细只放在本机。消息验收成功后，给 accept_match.py 追加 `--definitions $audit`。它会比对探测编号和覆盖结果，列出两组输入中真正变化的脚本和待核对的模板。未指定 -Definitions 的消息测试只覆盖基础行为，无法证明实机字段匹配。旧日志中没有对应诊断记录的项目在报告里标为未观测。

## 测试操作

原生大厅由主菜单酒馆战棋按钮或 F10 进入。开始后在对局内显示四位候选，默认开放两位。选定一位后确认。开放位的重掷每次花费一枚战棋代币，代币初始 100 并跨局保存，与招募阶段金币分开。招募不限时。玩家资料、外观偏好和已结算战绩存入本地档案。F10 请求离开。商店随从和法术由客户端按购买资格显示原生高亮。按住商品向我方英雄拖动，松开确认购买。放回商店不购买。手牌可拖出上场，右侧「结束回合」进入战斗，战斗中收起酒馆按钮。存活时回到下一轮招募。指向性战吼先选落点，再点高亮随从，确认前可按右键收回。

「重伤的强盗」发动费用为 0，但需要有牌可弃。点击场上的强盗，再选一张高亮的手牌。结算后获得 3 张鲜血宝石。空手时仍可调位。磁力随从放在合适目标的左侧进行融合，放在最右侧独立上场。抉择法术点选分支后才结算。宝石和酒馆法术的加成可在卡面查看，外部记牌器可能保留旧局读数。

以下为辅助按键，部分仅做过模拟测试。

|按键|动作|
|---|---|
|数字 1 至 9、0|依次买入商店第 1 至 10 格，有待选项时改为选择|
|左 Shift 加数字|打出手牌|
|左 Ctrl 加数字|出售场上随从|
|R、F、U、P|刷新、冻结、升级、技能|
|C|取消可取消的选择，或离开特殊酒馆|
|空格|结束回合|

自动试验可在单次启动进程中设置 SOLOSTONE_LOBBY_PREVIEW_ONCE=1，自动尝试进入大厅。额外设置 SOLOSTONE_LOBBY_TEST=1 会在大厅加载后调用一次开始处理函数。它不模拟真实鼠标，也不会自动完成购买。常规启动无需这些变量。自动测试可附加 SOLOSTONE_LOBBY_SEED=999，默认值为 722。

check_lobby.py 只检查大厅加载记录。Table readback 来自游戏运行时，包含棋盘对象、英雄、金币、实体和可见渲染器。日志无法排除遮挡、黑屏或输入被拦截，需继续检查实际画面。最终名次目前仅记录在本地日志。

## 重建故障局面

仅在自动测试进程中，将 SOLOSTONE_LOBBY_TEST_MOVES 设为选将以后的逗号分隔动作编号。先指定种子和选将，每一步按当前合法操作验证。结尾需要处于可操作的招募阶段。这个入口通过模拟器重演动作，不写存档，无法复原鼠标按住的状态和动画播放进度。

- 种子 722、第一位英雄、动作 11 能重建手里有「招募新人」的局面。验证从商店购买到手牌的类型切换时，应先空手开局再从商店实买。
- 种子 722、第一位英雄、动作 11,4,31,32,0,11,9,62,54,30,0,16,10,8,54,55,9,16,54,30 能重建第 3 回合的法术问题。再追加 ,46,16,0 可重建第 4 回合的入手动画问题。
- 种子 722、第一位英雄、动作 11,4,31,32,0,11,9,62,54,30,0,16,10,8,54,55,9,16,54,30,46,16,0,8,10,54,16,46,55,46,8,47,0,3,18,3,0,34,46,32,3,4,32,30,0,46,32,30,8,46,10,47 能重建第 7 回合手牌为空、剩余 3 金币的局面。第二个随从是「重伤的强盗」。再追加 ,9 买入「好斗的斥候」。鼠标点击发动并选择手牌，核对选牌遮罩消失、手中有 3 张宝石以及结束回合按钮可用。
- 种子 780、第一位英雄、动作 10,46,0,3,0,0,3,0,1,9,1,0,30,30,1,8,86,11,1,0,1,1,1,62。出售场上最左的浅鳍秘法师，核对金币增加 1，英雄与手牌的强化事件各一次，商店与手里的香蕉果盘从 +2/+2 变成 +3/+3。拖出宝石特训，确认只出现手臂、腿部两种选项，选定后核对已有宝石的说明。
- 种子 720、第一位英雄、动作 9,46,0,1,9,46,0,8,46。点击结束回合，检查破盾、复生、亡语召唤和风怒连击，回到第 4 回合时有三个原随从和四个商品，金币为 6/6。
- 种子 722、第一位英雄、动作 8,2,0,9,0,1,1,0,1,1。购买第一格检查三连合成与金色卡入手。
- 常规运行不用设置这些变量。测试日志中的 Shop native 记录持有与悬停状态，Arrival 采样卡面位置，Native quick drag 表示快速手牌补偿参与。
