<h1 align="center"><img src="docs/images/banner.jpg" alt="SoloStone" width="100%"></h1>

<p align="center">
  <a href="https://github.com/KeyStarr/SoloStone/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/KeyStarr/SoloStone?include_prereleases&amp;color=187f7b&amp;label=release"></a>
  <a href="https://github.com/KeyStarr/SoloStone/actions/workflows/tests.yml"><img alt="Tests on main" src="https://img.shields.io/github/actions/workflow/status/KeyStarr/SoloStone/tests.yml?branch=main&amp;label=tests"></a>
  <a href="https://github.com/KeyStarr/SoloStone/actions/workflows/scan.yml"><img alt="Release scan on main" src="https://img.shields.io/github/actions/workflow/status/KeyStarr/SoloStone/scan.yml?branch=main&amp;label=release%20scan"></a>
  <a href="https://discord.gg/e45QgKHmC2"><img alt="Join Discord" src="https://img.shields.io/badge/Discord-Join-5865F2?logo=discord&amp;logoColor=white"></a>
  <a href="https://github.com/KeyStarr/SoloStone/releases"><img alt="Total release asset downloads" src="https://img.shields.io/github/downloads/KeyStarr/SoloStone/total?color=cb6b2d"></a>
</p>

<p align="center">
  <strong>Play Hearthstone offline against computer opponents.</strong><br>
  Build decks, open packs, climb the ladder or take on Dungeon Run. Your progress stays on your PC.
</p>

## 离线酒馆战棋 · Windows 本地安装预览

**首次安装请先看[战棋安装说明](TAVERN_INSTALL.md)**，再从完整解压目录双击 \`Install-Tavern.cmd\`。以后请双击 `Start-Tavern.cmd`，防止记牌器在启动后改写离线配置。安装脚本调用上游离线安装程序，在本机编译战棋插件，不会自动开局。仅做准备可使用 \`--prepare-only\`。

下方为上游 SoloStone 的基础玩法和说明。**上游安装包不含本分支的战棋组件。** 请勿将上游发布页当作战棋插件的下载入口。

> [!WARNING]
> **Alpha 0.6.0.** Bugs can block progress. Report problems on [Discord](https://discord.gg/e45QgKHmC2) or
> [open an issue](https://github.com/KeyStarr/SoloStone/issues).

SoloStone is an unofficial offline single-player mod for Hearthstone®. It requires your own legally obtained Hearthstone client. Not affiliated with, endorsed by, or sponsored by Blizzard Entertainment. Hearthstone is a trademark or registered trademark of Blizzard Entertainment, Inc.

## Just want to play?

You need Windows 10 or 11 (64-bit), Hearthstone installed through Battle.net, and about 12.5 GB free.

1. **Quit Battle.net**: right-click its icon in the tray, choose **Quit**. Do this every time before you play.
2. Download **`SoloStone-Setup-0.6.0.exe`** from the [latest release](https://github.com/KeyStarr/SoloStone/releases/latest).
3. Run it. Windows shows a blue **"Windows protected your PC"** page, because the installer has no paid code-signing
   certificate. Click **More info**, then **Run anyway**.
4. Follow the five setup steps. When Windows asks for permission (for the firewall rules), click **Yes**.
5. Start **SoloStone** from the desktop or Start menu shortcut and press **Play**.

Something went wrong? Tell us on [Discord](https://discord.gg/e45QgKHmC2). The full guide is in [INSTALL.md](docs/INSTALL.md).

**On Linux?** The game runs under Wine, started by a native Linux launcher that cuts the copy off from the network.
Download **`SoloStone-linux-<version>.tar.gz`** and follow [LINUX.md](docs/LINUX.md).

## What it is

- **A mod for a separate copy of your game.** SoloStone copies the Hearthstone you already have, adds its own files
  to the copy and blocks the copy from the internet. Your normal Hearthstone folder is only read.
- **A local game with computer opponents.** Opponents have their own decks, skill levels and personalities. You climb
  a local ladder, build decks, open packs and earn rewards by playing.
- **Dungeon Run.** The Kobolds & Catacombs roguelike, under **Modes**: pick a class, beat eight bosses, take loot and
  treasures between fights, one loss ends the run. Bosses, loot and treasures follow the
  [Hearthstone Wiki](https://hearthstone.wiki.gg/wiki/Dungeon_Run). Zephrys the Great can appear in the Mage, Priest and
  Warlock "Unique" loot bundles. A win crowns the class, and wins with all nine classes earn the Candle King card
  back. End-of-run rewards depend on bosses defeated. Runs that defeat at least one boss earn gold and dust, with
  card packs starting at four bosses. Boss fights earn Hero XP and XP for your equipped pet, with more XP in later rounds.
  Dungeon Run grants no ladder progress.
- **One fixed card set.** The first release plays the Standard format as it stood just before the *Reign of the Black
  Empire* expansion (the "Violet Hold meta" in the files). It does not follow later balance changes.

## What it is not

- **Not online.** No server, no matchmaking, no multiplayer. SoloStone never logs in anywhere.
- **Not a way to get Hearthstone.** You need the game installed through Battle.net first. SoloStone ships no
  Hearthstone program files, art or sound.
- **Not for sale.** SoloStone takes no money of any kind, from anyone.

The card data file does contain card names and English card text taken from the game, which belong to Blizzard.
[NOTICE](NOTICE) says what is where.

**Rights holders:** if you represent Blizzard Entertainment or another rights holder and are not OK with this project,
or with any part of it, please write to KirillLoves@proton.me. I'll reply promptly and we can talk it through.

## How it works

```mermaid
flowchart LR
    HS["Your Hearthstone<br/>(only read)"]
    GH["GitHub releases"]
    subgraph PC["Your PC"]
        L["SoloStone launcher<br/>checks version and firewall"]
        subgraph COPY["Separate game copy, blocked from the internet"]
            UI["Game screens"]
            P["SoloStone plugin"]
            E["Rules engine<br/>(based on SabberStone)"]
            AI["Computer opponents"]
        end
        S["Your saves"]
    end
    HS -->|copied once| COPY
    GH -.->|signed updates,<br/>launcher only| L
    L -->|starts| COPY
    UI <-->|game messages| P
    P --> E
    P --> AI
    P --> S
```

1. **Install.** The setup copies your Hearthstone into `%LOCALAPPDATA%\SoloStone\client`, adds the mod files and asks
   Windows to block every program in the copy from the internet.
2. **Launch.** The launcher checks your client version and the firewall rules, then starts the copy.
3. **Load.** A standard Unity mod loader ([BepInEx](https://github.com/BepInEx/BepInEx)) loads the SoloStone plugin
   inside the game. The plugin changes the game's code in memory only, each time the game starts. On disk, the copy
   gets the mod files and its own company name, so its settings stay apart from your Hearthstone.
4. **Play.** Where the game would talk to Blizzard's servers, the plugin answers instead:
   - your moves go to a local **rules engine**, based on the open-source
     [SabberStone](https://github.com/HearthSim/SabberStone) simulator;
   - the engine's results come back as the same messages a server would send, so the game's own screens show them;
   - **computer opponents** choose their moves from what a real player could see: no peeking at your hand, no rigged
     draws.
5. **Save.** Your collection, decks, rank and rewards live in saves on your PC (`%LOCALAPPDATA%\SoloStone\saves`).
   Rewards are saved before they are shown, and the saves are backed up, so a crash does not lose or repeat them.

**Safety checks.** SoloStone refuses to start if the firewall rules are missing, if it finds a network connection,
or if your game version is one it can't handle. Your own Hearthstone, your Battle.net
app and your account are never touched.

## What to expect

- **This is an alpha.** It has rough edges and has been tested on few machines.
- **Windows first**, tested with Hearthstone clients 37.2.0.258741 and 37.0.0.254477. Linux works through Wine. It is new, and we tested
  it on one machine: see [LINUX.md](docs/LINUX.md). Steam Deck is not supported yet.
- **Windows asks for permission** to add the firewall rules: once for a typical install. A copy with unusually
  many programs needs one prompt per batch, each adding its share of the rules.
- **Hearthstone updates:**

  | Your client changes by | SoloStone |
  |---|---|
  | a small patch | keeps working, no message |
  | a medium update | shows a warning you can click through |
  | a new major version | waits for a matching SoloStone release; copies already installed keep working |

- **Windows updates to SoloStone** come only through the launcher, before the game starts, and are checked against a
  signature. You can turn them off. [INSTALL.md](docs/INSTALL.md) lists exactly what connects.
- **Card text** comes from SoloStone's own file, in English, so it can differ from your updated client or the live game.

## Contributing

> [!NOTE]
> **From the author.** SoloStone is a one-person hobby project, and the code and docs are in rough shape: so far it
> was built to work, not to be pretty. If people really want to play it, I'll invest more effort in cleaning it up.
> I also have a full-time job and a family, so I'm often exhausted and may reply with delays for now. Thanks for your
> patience.

**Issues and pull requests are welcome** ([CONTRIBUTING.md](.github/CONTRIBUTING.md): commits are signed off, and CI
runs the public tests). The most useful help is:

| You can | How |
|---|---|
| Report a bug | Open an [issue](https://github.com/KeyStarr/SoloStone/issues): your SoloStone and Hearthstone versions, what you did, what you expected, what happened |
| Report a wrong card or rule | Name the card (or its ID), say what it did and what it should do. A link to a source helps |
| Tell us an opponent played badly | Say what it did and what a good player would have done |
| Build it yourself | [BUILDING.md](docs/BUILDING.md). You need your own Hearthstone client as reference libraries |
| Send a fix | A pull request, with every commit signed off: [CONTRIBUTING.md](.github/CONTRIBUTING.md), [GIT.md](docs/GIT.md) |
| Report a security problem | [SECURITY.md](.github/SECURITY.md). Not as a public issue |

Please don't post account details, passwords or tokens, and don't attach game files or card art. Logs can include
your Windows user name: check them first.

Chat: [Discord](https://discord.gg/e45QgKHmC2)

### Not there yet

- **Only part of the test suite is published.** The card, rules, opponent AI, pack, ladder and launcher tests are here
  and run on GitHub ([TESTING.md](docs/TESTING.md)). The tests that need your own Hearthstone client are here too, as
  a `client` tier you run yourself, but some of them need card data exported with tools that are not published yet.
  The live tests on a real test machine stay private, so a change you make here is not checked by them.
- **There is no mod API or developer mode yet.** If there is demand, it gets designed properly. Until then, a mod is
  a set of patches on top of ours in your own fork.

### Repository layout

[Architecture decisions](docs/adr/README.md) · [Build from source](docs/BUILDING.md) · [Run the tests](docs/TESTING.md) · [How testing works](docs/TESTING-GUIDE.md)

| Folder | What is in it |
|---|---|
| `engine/` | The rules engine: a modified SabberStone (AGPL) with the newer card mechanics |
| `plugin/` | The plugin that runs inside the game: game messages, screens, opponents, saves |
| `installer/` | The setup and the launcher (`SoloStone.exe`), the Linux launcher (`SoloStone.Linux`), with their tests |
| `tests/` | The public test suites and the one command that runs them ([TESTING.md](docs/TESTING.md)) |
| `sim/HsSim/` | The headless simulator behind the golden-game and random-game tests |
| `research/` | Two small files of proof decks that the tests and the simulator use |
| `facts/` | The card data for the fixed card set, one file per meta |
| `data/` | Opponent decks and personalities, card pools, shop, packs and progression data |

Branch and commit naming: [GIT.md](docs/GIT.md).

## Source and licence

The source for every download is in this repository, at that release's tag. [BUILDING.md](docs/BUILDING.md) says how to
build it.

SoloStone's own code is licensed under the GNU AGPL version 3 or later ([LICENSE](LICENSE)), with an additional
permission for its own files ([LICENSE-ADDITIONAL-PERMISSION.md](LICENSE-ADDITIONAL-PERMISSION.md)). The rules engine
is based on SabberStone, which is also AGPL. Other people's work and its licences are listed in [NOTICE](NOTICE).
