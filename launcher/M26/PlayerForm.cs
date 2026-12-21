using System;
using System.Collections.Generic;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Threading.Tasks;
using System.Windows.Forms;

internal sealed class PlayerForm : Form
{
    private readonly bool chinese = CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "zh";
    private readonly Label host = new Label();
    private readonly Label status = new Label();
    private readonly TextBox catalog = new TextBox();
    private readonly Button inspect = new Button();
    private readonly Button chooseRoot = new Button();
    private readonly Button chooseFile = new Button();
    private readonly Button exportLast = new Button();
    private readonly Button importSeed = new Button();
    private List<LogSeed> importedSeeds = new List<LogSeed>();
    private readonly ComboBox seeds = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, Width = 260 };
    private readonly Button play = new Button();
    private readonly Button recover = new Button();
    private readonly Button notices = new Button();
    private bool busy;
    private bool hostReady;
    private bool catalogReady;
    private bool pending;

    private string T(string zh, string en)
    {
        return chinese ? zh : en;
    }

    public PlayerForm()
    {
#if SEASON15_PREVIEW
        Text = T("酒馆离线练习 · 第 15 赛季预览", "Tavern Practice · Season 15 preview");
#else
        Text = T("酒馆离线练习 · M26.2", "Tavern Offline Practice · M26.2");
#endif
        StartPosition = FormStartPosition.CenterScreen;
        AutoScaleMode = AutoScaleMode.Dpi;
        AutoScaleDimensions = new SizeF(96, 96);
        Font = new Font(chinese ? "Microsoft YaHei UI" : "Segoe UI", 10f);
        BackColor = Color.FromArgb(247, 249, 248);
        ForeColor = Color.FromArgb(29,57,58);
        MinimumSize = new Size(520, 510);
        ClientSize = new Size(696, 600);

        var page = new TableLayoutPanel
        {
            Dock = DockStyle.Fill, AutoScroll = true, Padding = new Padding(24,18,24,18),
            ColumnCount = 1, RowCount = 12
        };
        page.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        for (int i = 0; i < page.RowCount; i++)
            page.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        Controls.Add(page);

        var title = Copy(Text);
        title.Font = new Font(Font.FontFamily, 17, FontStyle.Bold);
        page.Controls.Add(title, 0, 0);
        page.Controls.Add(Copy(T(
#if SEASON15_PREVIEW
            "部分 37.2.2 规则，使用 37.2.0 离线副本。测试局记录单独保存。",
            "Partial 37.2.2 rules on the 37.2.0 offline client. Preview records are separate."
#else
            "需另备 SoloStone 0.7.0 和离线客户端 37.2.0。",
            "Requires a separate SoloStone 0.7.0 installation and offline client 37.2.0."
#endif
            )), 0, 1);

        FormatLabel(host);
        host.Text = T("宿主尚未验证。", "Host verification pending.");
        page.Controls.Add(host, 0, 2);
        Configure(inspect, T("检查离线副本", "Verify offline copy"), CheckHost);
        page.Controls.Add(Buttons(inspect), 0, 3);

        page.Controls.Add(Copy(T(
            "请选择你有权使用的预生成卡表。来源为 MCG-NJU/AutoTavern（1c2086a）中的 crates/taverngym/data/cards.json。卡表热修复在内存中应用。",
            "Select a pre-generated card catalog you have permission to use. The source is crates/taverngym/data/cards.json in MCG-NJU/AutoTavern (1c2086a). Catalog corrections are applied in memory.")), 0, 4);
        // Keep the validated path immutable while a launch or verification is running.
        catalog.ReadOnly = true;
        AllowDrop = catalog.AllowDrop = true;
        DragEnter += CatalogEnter;
        catalog.DragEnter += CatalogEnter;
        DragDrop += CatalogDrop;
        catalog.DragDrop += CatalogDrop;
        catalog.KeyDown += async delegate(object sender, KeyEventArgs e) {
            if (!(e.Control && e.KeyCode == Keys.V) && !(e.Shift && e.KeyCode == Keys.Insert)) return;
            e.SuppressKeyPress = true;
            await PasteCatalog();
        };
        var menu = new ContextMenuStrip();
        menu.Items.Add(T("粘贴卡表路径", "Paste catalog path"), null, async delegate { await PasteCatalog(); });
        menu.Items.Add(T("复制路径", "Copy path"), null, delegate { catalog.Copy(); });
        catalog.ContextMenuStrip = menu;
        catalog.Dock = DockStyle.Top;
        catalog.AccessibleDescription = T("可粘贴路径或拖入卡表及项目文件夹。", "Paste a path or drop a catalog or project folder.");
        catalog.AccessibleName = T("所选卡表路径", "Selected catalog path");
        catalog.Margin = new Padding(0, 2, 0, 5);
        page.Controls.Add(catalog, 0, 5);
        Configure(chooseRoot, T("选择 AutoTavern 文件夹", "Choose AutoTavern folder"), ChooseRoot);
        Configure(chooseFile, T("选择 cards.json", "Choose cards.json"), ChooseFile);
        page.Controls.Add(Buttons(chooseRoot, chooseFile), 0, 6);

        page.Controls.Add(Copy(T(
            "程序使用你选择的本地文件，无下载或生成步骤。启动时会临时添加或替换离线插件。退出游戏和 SoloStone 后会还原，异常退出后可手动恢复。",
            "The app uses your local file without a download or generation step. It temporarily adds or replaces the offline plugin for the session. Close both the game and SoloStone to restore it. Use recovery after an interrupted session.")), 0, 9);
        Configure(importSeed, T("导入战棋种子", "Import BG seeds"), ImportSeeds);
        seeds.AccessibleName = T("开局时间和种子", "Match time and seed");
        RefreshSeeds(false);
        Configure(exportLast, T("导出上局记录", "Export last match"), ExportLast);
        var seedRow = Buttons(importSeed);
        seedRow.Controls.Add(seeds);
        seedRow.Controls.Add(exportLast);
        page.Controls.Add(seedRow, 0, 7);
        page.Controls.Add(Copy(T("选完英雄后在本机保存上局种子。选中后仅首局使用，从选英雄开始。",
            "Saved locally after picking a hero. Selected seeds restart at hero selection, first game only.")), 0, 8);
        Configure(play, T("打开离线版", "Open offline practice"), StartPlay);
        play.FlatAppearance.BorderColor = Color.FromArgb(11,101,91);
        Configure(recover, T("恢复插件", "Recover plugin"), Restore);
        Configure(notices, T("许可与声明", "Licenses and notices"), ShowNotices);
        page.Controls.Add(Buttons(play, recover, notices), 0, 10);
        FormatLabel(status);
        status.ForeColor = Color.FromArgb(11,101,91);
        status.AccessibleName = T("操作状态", "Operation status");
        page.Controls.Add(status, 0, 11);

        page.SizeChanged += delegate
        {
            int width = Math.Max(100, page.ClientSize.Width - page.Padding.Horizontal -
                SystemInformation.VerticalScrollBarWidth - 8);
            foreach (Control child in page.Controls)
                if (child is Label) child.MaximumSize = new Size(width, 0);
        };
        FormClosing += ProtectClose;
        Shown += delegate { CheckHost(this, EventArgs.Empty); };
        UpdateControls();
    }

    private static void FormatLabel(Label label)
    {
        label.AutoSize = true;
        label.UseMnemonic = false;
        label.Margin = new Padding(0, 3, 0, 6);
    }

    private static Label Copy(string text)
    {
        var label = new Label { Text = text };
        FormatLabel(label);
        return label;
    }

    private static void Configure(Button button, string text, EventHandler handler)
    {
        button.Text = text;
        button.AutoSize = true;
        button.AutoSizeMode = AutoSizeMode.GrowAndShrink;
        button.Padding = new Padding(8, 3, 8, 3);
        button.FlatStyle = FlatStyle.Flat;
        button.FlatAppearance.BorderColor = Color.FromArgb(177,193,191);
        button.BackColor=Color.White;
        button.Cursor=Cursors.Hand;
        button.Margin = new Padding(0, 0, 8, 5);
        button.Click += handler;
    }

    private static FlowLayoutPanel Buttons(params Button[] buttons)
    {
        var row = new FlowLayoutPanel
        {
            Dock = DockStyle.Top, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink,
            WrapContents = true, Margin = new Padding(0, 1, 0, 6)
        };
        row.Controls.AddRange(buttons);
        return row;
    }

    private void UpdateControls()
    {
        exportLast.Enabled = importSeed.Enabled = seeds.Enabled = !busy;
        inspect.Enabled = chooseRoot.Enabled = chooseFile.Enabled = notices.Enabled = !busy;
        play.Enabled = !busy && hostReady && catalogReady && !pending;
        play.BackColor = play.Enabled ? Color.FromArgb(11,101,91) : Color.FromArgb(230,237,236);
        play.ForeColor = play.Enabled ? Color.White : ForeColor;
        recover.Enabled = !busy && pending;
        UseWaitCursor = busy;
    }

    private async Task Run(string message, Func<Task> operation)
    {
        if (busy) return;
        busy = true;
        status.Text = message;
        UpdateControls();
        try
        {
            await operation();
        }
        catch (Exception error)
        {
            status.Text = error.GetBaseException().Message;
        }
        try
        {
            pending = await Task.Run(delegate { return Player.Pending; });
        }
        catch (Exception error)
        {
            status.Text = error.GetBaseException().Message;
            pending = true;
        }
        busy = false;
        UpdateControls();
    }

    private async void CheckHost(object sender, EventArgs args)
    {
        await Run(T("正在验证宿主…", "Verifying host…"), async delegate
        {
            hostReady = false;
            host.Text = T("宿主验证未通过。", "Host verification incomplete.");
            string version = await Task.Run(delegate { return Player.Inspect(); });
            host.Text = version;
            hostReady = true;
            status.Text = T("宿主验证通过。", "Host verified.");
        });
    }

    private async void ChooseRoot(object sender, EventArgs args)
    {
        using (var dialog = new FolderBrowserDialog())
        {
            dialog.Description = T("选择本地 AutoTavern 根目录。", "Select your local AutoTavern root folder.");
            dialog.ShowNewFolderButton = false;
            if (dialog.ShowDialog(this) == DialogResult.OK)
                await SelectCatalog(Path.Combine(dialog.SelectedPath, "crates", "taverngym", "data", "cards.json"));
        }
    }

    private async void ChooseFile(object sender, EventArgs args)
    {
        using (var dialog = new OpenFileDialog())
        {
            dialog.Title = T("选择本地卡表", "Select the local card catalog");
            dialog.Filter = "cards.json|cards.json";
            dialog.CheckFileExists = true;
            dialog.RestoreDirectory = true;
            if (dialog.ShowDialog(this) == DialogResult.OK)
                await SelectCatalog(dialog.FileName);
        }
    }

    private void CatalogEnter(object sender, DragEventArgs e)
    {
        var files = e.Data.GetData(DataFormats.FileDrop) as string[];
        e.Effect = !busy && files != null && files.Length == 1
            ? (e.AllowedEffect & DragDropEffects.Copy) : DragDropEffects.None;
    }

    private async void CatalogDrop(object sender, DragEventArgs e)
    {
        if (busy) return;
        var files = e.Data.GetData(DataFormats.FileDrop) as string[];
        if (files != null && files.Length == 1) await SelectCatalog(files[0]);
    }

    private async Task PasteCatalog()
    {
        if (busy) return;
        try {
            var files = Clipboard.GetFileDropList();
            if (files.Count > 1) throw new InvalidDataException(T("请选择一个文件。", "Select a single file."));
            await SelectCatalog(files.Count == 1 ? files[0] : Clipboard.GetText());
        } catch (Exception ex) {
            catalogReady = false;
            status.Text = ex.GetBaseException().Message;
            UpdateControls();
        }
    }

    internal static string ResolveCatalog(string value)
    {
        var path = (value ?? "").Trim();
        if (path.Length >= 2 && path[0] == '"' && path[path.Length - 1] == '"')
            path = path.Substring(1, path.Length - 2);
        if (path.IndexOfAny(new[]{'\r','\n'}) >= 0 || path.Length < 3 || path[1] != ':' ||
            (path[2] != '\\' && path[2] != '/')) throw new InvalidDataException("Select one local file or folder.");
        path = Player.LocalPath(path);
        if (!Directory.Exists(path)) return path;
        var direct = Path.Combine(path, "cards.json");
        return Player.LocalPath(File.Exists(direct) ? direct :
            Path.Combine(path, "crates", "taverngym", "data", "cards.json"));
    }

    private Task SelectCatalog(string path)
    {
        return Run(T("正在验证卡表和本地引擎…", "Verifying catalog and local engine…"), async delegate
        {
            catalogReady = false;
            catalog.Clear();
            path = ResolveCatalog(path);
            catalog.Text = path;
            await Task.Run(delegate { Player.CheckSession(path); });
            catalogReady = true;
            status.Text = T("卡表和本地选将验证通过。", "Catalog and local hero offers verified.");
        });
    }

    internal sealed class LogSeed
    {
        internal readonly uint Value;
        private readonly string time;
        internal LogSeed(string time, uint value) { this.time = time; Value = value; }
        public override string ToString() { return time + "   ·   " + Value.ToString(CultureInfo.InvariantCulture); }
    }

    // The second PowerTaskList rendering duplicates GameState. Keep only the
    // initial GameEntity tag and never carry a mode or seed across CREATE_GAME.
    internal static List<LogSeed> ReadSeeds(TextReader reader)
    {
        var matches = new List<LogSeed>();
        string time = null, line;
        uint? seed = null;
        bool gameEntity = false;
        const string power = " GameState.DebugPrintPower() - ";
        const string game = " GameState.DebugPrintGame() - ";
        const string field = "tag=GAME_SEED value=";
        while ((line = reader.ReadLine()) != null)
        {
            int p = line.IndexOf(power, StringComparison.Ordinal);
            if (p >= 0)
            {
                string data = line.Substring(p + power.Length).Trim();
                if (data == "CREATE_GAME")
                {
                    time = p >= 10 ? line.Substring(2, 8) : "";
                    TimeSpan clock;
                    if (!TimeSpan.TryParseExact(time, @"hh\:mm\:ss", CultureInfo.InvariantCulture, out clock)) time = "--:--:--";
                    seed = null;
                    gameEntity = false;
                }
                else if (time != null && data.StartsWith("GameEntity EntityID=", StringComparison.Ordinal))
                    gameEntity = true;
                else if (gameEntity && data.StartsWith(field, StringComparison.Ordinal))
                {
                    uint value;
                    if (seed.HasValue || !uint.TryParse(data.Substring(field.Length), NumberStyles.None,
                        CultureInfo.InvariantCulture, out value)) time = null;
                    else seed = value;
                }
                else if (!data.StartsWith("tag=", StringComparison.Ordinal)) gameEntity = false;
            }
            else if (time != null && (p = line.IndexOf(game, StringComparison.Ordinal)) >= 0)
            {
                string data = line.Substring(p + game.Length).Trim();
                if (!data.StartsWith("GameType=", StringComparison.Ordinal)) continue;
                if (data == "GameType=GT_BATTLEGROUNDS" && seed.HasValue)
                    matches.Add(new LogSeed(time, seed.Value));
                time = null;
                gameEntity = false;
            }
        }
        matches.Reverse();
        return matches;
    }

    internal static List<LogSeed> LoadSeeds(string path)
    {
        using (var file = File.Open(Player.LocalPath(path), FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
        using (var reader = new StreamReader(file))
            return ReadSeeds(reader);
    }

    internal static MatchRecord LastMatch()
    {
        string path = Player.LocalPath(Path.Combine(Player.Local, MatchRecord.DataRoot, "Seeds", MatchRecord.FileName));
        if (!File.Exists(path)) return null;
        const int limit = 16 * 1024 * 1024;
        string json;
        using (var file = File.Open(path, FileMode.Open, FileAccess.Read, FileShare.Read | FileShare.Delete))
        using (var reader = new StreamReader(file))
        {
            if (file.Length > limit) throw new InvalidDataException();
            json = reader.ReadToEnd();
        }
        var serializer = new System.Web.Script.Serialization.JavaScriptSerializer { MaxJsonLength = limit, RecursionLimit = 8 };
        var record = serializer.Deserialize<MatchRecord>(json);
        // Do not forward arbitrary files or extra fields from local storage.
        if (record == null || record.Json() != json) throw new InvalidDataException();
        return record;
    }

    private void ExportLast(object sender, EventArgs e)
    {
        try
        {
            var record = LastMatch();
            if (record == null)
            {
                status.Text = T("暂无操作记录。请使用此版本选定英雄后再试。", "No record yet. Choose a hero in this build first.");
                return;
            }
            string name = record.ToDesktop();
            status.Text = T("已保存到桌面，未上传。", "Saved to desktop locally. ") + name;
        }
        catch (Exception)
        {
            status.Text = T("导出失败，请检查上局记录和桌面写入权限。", "Export failed. Check the record and desktop write access.");
        }
    }

    internal static uint? LastSeed()
    {
        try
        {
            string path = Player.LocalPath(Path.Combine(Player.Local, MatchRecord.DataRoot, "Seeds", "last.txt"));
            var file = new FileInfo(path);
            uint seed;
            if (file.Exists && file.Length > 0 && file.Length <= 10 &&
                uint.TryParse(File.ReadAllText(path), NumberStyles.None, CultureInfo.InvariantCulture, out seed))
                return seed;
        }
        catch (Exception) { /* A missing or unreadable local record must not block startup. */ }
        return null;
    }

    private void RefreshSeeds(bool selectImported)
    {
        uint? last = LastSeed();
        seeds.BeginUpdate();
        try
        {
            seeds.Items.Clear();
            seeds.Items.Add(T("随机种子（默认）", "Random seed (default)"));
#if SEASON15_PREVIEW
            seeds.Items.Add(new LogSeed(T("首店两费海盗 · 选首位", "2-cost Pirate · pick first"), 73001));
#endif
            if (last.HasValue) seeds.Items.Add(new LogSeed(T("上局种子", "Last local game"), last.Value));
            int firstImported = seeds.Items.Count;
            seeds.Items.AddRange(importedSeeds.ToArray());
            seeds.SelectedIndex = selectImported && importedSeeds.Count > 0 ? firstImported : 0;
        }
        finally { seeds.EndUpdate(); }
    }

    private async void ImportSeeds(object sender, EventArgs args)
    {
        string path;
        using (var picker = new OpenFileDialog {
            Title = T("选择炉石 Logs 下的 Power.log 或 Power_old.log", "Choose a Power log from Hearthstone's Logs folder"),
            Filter = "Power.log / Power_old.log|Power*.log|*.log|*.log", RestoreDirectory = true })
        {
            if (picker.ShowDialog(this) != DialogResult.OK) return;
            path = picker.FileName;
        }
        seeds.SelectedIndex = 0;
        await Run(T("正在本机读取战棋种子…", "Reading Battlegrounds seeds locally…"), async delegate
        {
            var entries = await Task.Run(delegate { return LoadSeeds(path); });
            importedSeeds = entries;
            RefreshSeeds(true);
            status.Text = entries.Count == 0
                ? T("没有找到带 GAME_SEED 的单人战棋记录，仍使用随机种子。", "No solo Battlegrounds GAME_SEED found. Using a random seed.")
                : T("已选最近一局，可在列表切换。", "Latest match selected. Choose another in the list.");
        });
    }

    private async void StartPlay(object sender, EventArgs args)
    {
        if (!play.Enabled) return;
        string path = catalog.Text;
        var selected = seeds.SelectedItem as LogSeed;
        await Run(T("正在准备离线对局…", "Preparing the offline session…"), async delegate
        {
            var progress = new Progress<string>(delegate(string line) { status.Text = line; });
            await Task.Run(delegate { Player.Play(path, ((IProgress<string>)progress).Report,
                selected == null ? (uint?)null : selected.Value); });
            RefreshSeeds(false);
            status.Text = T("离线对局已结束。", "Offline session finished.");
        });
    }

    private async void Restore(object sender, EventArgs args)
    {
        await Run(T("正在恢复插件…", "Recovering the plugin…"), async delegate
        {
            await Task.Run(delegate { Player.Recover(); });
            status.Text = T("恢复完成。", "Recovery finished.");
        });
    }

    private async void ShowNotices(object sender, EventArgs args)
    {
        await Run(T("正在打开本地文档…", "Opening local notices…"), async delegate
        {
            await Task.Yield();
            Player.Notices();
            status.Text = T("已打开许可与声明。", "Licenses and notices opened.");
        });
    }

    private void ProtectClose(object sender, FormClosingEventArgs args)
    {
        if (!busy || args.CloseReason != CloseReason.UserClosing) return;
        args.Cancel = true;
        status.Text = T("当前操作尚未完成。如正在游玩，请先关闭游戏和 SoloStone。",
            "An operation is still running. If you are playing, close both the game and SoloStone first.");
    }
}
