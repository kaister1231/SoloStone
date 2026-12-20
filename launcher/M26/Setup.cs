using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Security.Cryptography;
using System.Threading;
using System.Windows.Forms;

internal static class Setup
{
    private const string Launcher = "TavernPractice.exe";
    // Publish the launcher last. Remove it first, before touching its dependencies.
    private static readonly string[] Names = {
        "TavernSession.exe", "LocalLobby.dll", "Notices.txt", "README.txt", "Source.zip", Launcher
    };
    private static readonly bool Chinese = CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "zh";
    private static readonly string Title = T("酒馆离线练习 · 安装管理", "Tavern Offline Practice · Setup");
    private static string root;
    private static string product;

    private static string T(string zh, string en) { return Chinese ? zh : en; }

    private static string ErrorText(Exception e)
    {
        if (e is InvalidOperationException) return e.Message;
        if (e is UnauthorizedAccessException || e is IOException)
            return T("无法访问安装文件。请关闭练习程序和游戏，检查目录权限及磁盘空间后重试。",
                     "Cannot access the installation. Close the launcher and game, then check permissions and disk space.");
        return T("操作失败。请检查安装包和本地目录。", "Operation failed. Check the package and local folder.");
    }

    [STAThread]
    public static int Main(string[] args)
    {
        bool gui = args.Length == 0;
        if (!gui && (args.Length != 1 || (args[0] != "--install" &&
            args[0] != "--verify" && args[0] != "--uninstall"))) return 2;
        try
        {
#if PACKAGE_TEST
            string home = Environment.GetEnvironmentVariable("TAVERN_TEST_HOME");
#else
            string home = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
#endif
            if (String.IsNullOrWhiteSpace(home) || !Path.IsPathRooted(home) ||
                Path.GetPathRoot(home).Length != 3 || home[1] != ':')
                throw new InvalidOperationException(T("找不到当前用户的本地目录。", "A local user folder is required."));
            product = Path.Combine(Path.GetFullPath(home), "TavernPractice");
            root = Path.Combine(product, "M26.2");
            if (!gui)
            {
                Console.WriteLine(Run(args[0]));
                return 0;
            }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            using (var window = new SetupForm()) Application.Run(window);
            return 0;
        }
        catch (Exception e)
        {
            if (gui) MessageBox.Show(ErrorText(e), Title, MessageBoxButtons.OK, MessageBoxIcon.Error);
            else Console.Error.WriteLine(ErrorText(e));
            return 1;
        }
    }

    private static FileAttributes? Attributes(string path)
    {
        try { return File.GetAttributes(path); }
        catch (FileNotFoundException) { return null; }
        catch (DirectoryNotFoundException) { return null; }
    }

    private static void CheckDirectories(string path)
    {
        for (var d = new DirectoryInfo(path); d != null; d = d.Parent)
        {
            FileAttributes? a = Attributes(d.FullName);
            if (a.HasValue && (a.Value & (FileAttributes.Directory | FileAttributes.ReparsePoint)) != FileAttributes.Directory)
                throw new InvalidOperationException(T("安装位置含链接或同名文件，已停止操作。",
                                                      "A link or file conflicts with the installation folder."));
        }
    }

    private static void CheckRecovery()
    {
        string state = Path.Combine(product, "State");
        CheckDirectories(state);
        if (Attributes(Path.Combine(state, "pending.txt")).HasValue)
            throw new InvalidOperationException(T("请先退出游戏和 SoloStone，打开练习启动器完成恢复，再卸载。",
                "Close the game and SoloStone. Open the practice launcher and finish recovery before uninstalling."));
    }

    private static Stream Resource(string name)
    {
        Stream stream = typeof(Setup).Assembly.GetManifestResourceStream(name);
        if (stream != null && stream.Length > 0) return stream;
        if (stream != null) stream.Dispose();
        throw new InvalidOperationException(T("安装包缺少文件 ", "Missing package resource ") + name);
    }

    private static string Digest(Stream data)
    {
        using (var sha = SHA256.Create()) return Convert.ToBase64String(sha.ComputeHash(data));
    }

    private sealed class Part
    {
        internal readonly string Name, Destination, Hash;
        internal readonly long Size;
        internal string Temp;

        internal Part(string name)
        {
            Name = name;
            Destination = Path.Combine(root, name);
            using (var stream = Resource(name))
            {
                Size = stream.Length;
                Hash = Digest(stream);
            }
        }

        // Only an exact match may be removed. Links and unrelated files are never followed.
        internal bool Matches(string path, bool remove)
        {
            FileAttributes? a = Attributes(path);
            if (!a.HasValue || (a.Value & (FileAttributes.Directory | FileAttributes.ReparsePoint)) != 0)
                return false;
            using (var file = File.Open(path, FileMode.Open, FileAccess.Read, FileShare.Read | FileShare.Delete))
            {
                if (file.Length != Size || Digest(file) != Hash) return false;
                if (remove) File.Delete(path);
                return true;
            }
        }

        internal void Stage()
        {
            string tmp = Path.Combine(root, ".setup-" + Guid.NewGuid().ToString("N") + ".tmp");
            using (Stream input = Resource(Name))
            using (var output = new FileStream(tmp, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            {
                Temp = tmp;
                input.CopyTo(output);
                output.Flush(true);
            }
            if (!Matches(Temp, false)) throw BadFile();
        }

        internal Exception BadFile()
        {
            return new InvalidOperationException(Name + T(" 校验失败。请另行备份并移走同名文件，再选择修复。",
                " failed verification. Back up and move the conflicting file, then choose Repair."));
        }
    }

    private static void Verify(List<Part> files)
    {
        CheckDirectories(root);
        foreach (var item in files)
        {
            if (!Attributes(item.Destination).HasValue)
                throw new InvalidOperationException(T("缺少文件，请安装或修复。", "Missing file. Install or repair first.") + " " + item.Name);
            if (!item.Matches(item.Destination, false)) throw item.BadFile();
        }
    }

    private static void Install(List<Part> files)
    {
        var missing = new List<Part>();
        foreach (var item in files)
        {
            if (!Attributes(item.Destination).HasValue) missing.Add(item);
            else if (!item.Matches(item.Destination, false)) throw item.BadFile();
        }
        Directory.CreateDirectory(root);
        CheckDirectories(root);
        try
        {
            foreach (var item in missing) item.Stage();
            foreach (var item in missing)
            {
                CheckDirectories(root);
                File.Move(item.Temp, item.Destination); // Same volume, no replacement.
                item.Temp = null;
            }
            Verify(files);
        }
        finally
        {
            // A retry can reuse any files already published. Never sweep a previous run's files.
            foreach (var item in missing)
            {
                if (item.Temp == null) continue;
                try { CheckDirectories(root); item.Matches(item.Temp, true); }
                catch (Exception) { /* Preserve uncertain files. */ }
            }
        }
    }

    private static string Uninstall(List<Part> files)
    {
        CheckRecovery();
        if (Attributes(root).HasValue)
        {
            for (int i = files.Count - 1; i >= 0; --i)
            {
                CheckDirectories(root);
                CheckRecovery();
                files[i].Matches(files[i].Destination, true);
            }
            CheckDirectories(root);
            if (Directory.GetFileSystemEntries(root).Length != 0)
                return T("已移除匹配的安装文件。其他文件和修改过的文件已保留。",
                         "Removed matching files. Modified and unrelated files were preserved.");
            Directory.Delete(root, false);
        }
        return T("已卸载。个人数据已保留。", "Uninstalled. Personal data was preserved.");
    }

    private static string Run(string command)
    {
        using (var gate = new Mutex(false, @"Local\TavernPractice.M26.2.Setup"))
        {
            bool acquired;
            try { acquired = gate.WaitOne(0); }
            catch (AbandonedMutexException) { acquired = true; }
            if (!acquired) throw new InvalidOperationException(T("另一个安装操作正在进行。", "Another setup operation is running."));
            try
            {
                CheckDirectories(root);
                var files = new List<Part>();
                foreach (var name in Names) files.Add(new Part(name));
                if (command == "--uninstall") return Uninstall(files);
                if (command == "--install")
                {
                    Install(files);
                    return T("安装文件已验证。点击「打开启动器」继续。", "Installation verified. Choose Open launcher to continue.");
                }
                Verify(files);
                if (command == "open")
                {
                    using (var child = Process.Start(new ProcessStartInfo {
                        FileName = Path.Combine(root, Launcher), WorkingDirectory = root, UseShellExecute = false
                    }))
                    {
                        if (child == null) throw new InvalidOperationException(T("未能打开启动器。", "Could not open the launcher."));
                    }
                    return T("已打开启动器。", "Launcher opened.");
                }
                return T("安装文件校验通过。", "Installation verified.");
            }
            finally { gate.ReleaseMutex(); }
        }
    }

    private sealed class SetupForm : Form
    {
        private readonly Label status = new Label();
        private readonly Button install = new Button(), open = new Button(), uninstall = new Button();
        private readonly Color accent = Color.FromArgb(11, 101, 91);
        private readonly Color muted = Color.FromArgb(71, 92, 98);

        private static Label Copy(string text, int top)
        {
            return new Label { Text = text, AutoSize = true, Dock = DockStyle.Fill,
                UseMnemonic = false, Margin = new Padding(0, top, 0, 4) };
        }

        private void ButtonFor(Button button, string title, string command)
        {
            button.AutoSize = true;
            button.Text = title;
            button.Padding = new Padding(10, 6, 10, 6);
            button.Margin = new Padding(0, 0, 10, 0);
            button.BackColor = button == install ? accent : Color.White;
            button.ForeColor = button == install ? Color.White : ForeColor;
            button.FlatStyle = FlatStyle.Flat;
            button.FlatAppearance.BorderColor = button == install ? accent : Color.FromArgb(186, 201, 199);
            button.Cursor = Cursors.Hand;
            button.Click += delegate {
                if (command == "guide") ShowGuide();
                else Execute(command);
            };
        }

        // Keep first-run instructions readable before any file is installed.
        private void ShowGuide()
        {
            try
            {
                using (var reader = new StreamReader(Resource("README.txt")))
                using (var view = new Form {
                    Text = T("首次安装指南", "First installation"),
                    StartPosition = FormStartPosition.CenterParent, Font = Font,
                    BackColor = Color.White, ForeColor = ForeColor, Padding = new Padding(18),
                    ClientSize = new Size(710, 495), MinimumSize = new Size(460, 340)
                })
                {
                    string doc = reader.ReadToEnd().Replace("\r\n", "\n");
                    int en = doc.IndexOf("\n# Tavern Offline Practice", StringComparison.Ordinal);
                    if (en >= 0) doc = Chinese ? doc.Substring(0, en) : doc.Substring(en + 1);
                    int dev = doc.IndexOf("\n## Development snapshot", StringComparison.Ordinal);
                    if (dev >= 0) doc = doc.Substring(0, dev);
                    var body = new TextBox {
                        Dock = DockStyle.Fill, Multiline = true, ReadOnly = true, WordWrap = true,
                        ScrollBars = ScrollBars.Vertical, BackColor = Color.White,
                        BorderStyle = BorderStyle.None, Text = doc.Trim().Replace("\n", "\r\n")
                    };
                    view.Controls.Add(body);
                    view.Shown += delegate { body.Select(0, 0); body.ScrollToCaret(); };
                    view.ShowDialog(this);
                }
            }
            catch (Exception e) { status.Text = ErrorText(e); status.ForeColor = Color.Firebrick; }
        }

        internal SetupForm()
        {
            Text = Title;
            StartPosition = FormStartPosition.CenterScreen;
            AutoScaleMode = AutoScaleMode.Dpi;
            Font = new Font(SystemFonts.MessageBoxFont.FontFamily, 10F);
            BackColor = Color.FromArgb(247, 249, 248);
            ForeColor = Color.FromArgb(30, 54, 59);
            ClientSize = new Size(620, 382);
            MinimumSize = new Size(525, 390);

            var page = new TableLayoutPanel { Dock = DockStyle.Fill, AutoScroll = true,
                ColumnCount = 1, RowCount = 8, Padding = new Padding(26, 18, 26, 18) };
            page.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
            for (int i = 0; i < page.RowCount; i++) page.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            Controls.Add(page);
            var heading = Copy(T("酒馆离线练习 · M26.2", "Tavern Offline Practice · M26.2"), 0);
            heading.Font = new Font(Font.FontFamily, 17F, FontStyle.Bold);
            page.Controls.Add(heading, 0, 0);
            var explain = Copy(T("仅为当前用户安装。不会联网下载文件或自动打开游戏。",
                                 "Installs for your account only. No downloads or automatic game launch."), 4);
            explain.ForeColor = muted;
            page.Controls.Add(explain, 0, 1);
            var needs = Copy(T("请另备 SoloStone 0.7.0、离线客户端 37.2.0 和与 M26.2 匹配的 AutoTavern 卡表 cards.json。",
                               "You need SoloStone 0.7.0, offline client 37.2.0 and the matching AutoTavern cards.json for M26.2."), 15);
            page.Controls.Add(needs, 0, 2);
            page.Controls.Add(Copy(T("安装位置", "Install location"), 16), 0, 3);
            var path = new TextBox { Text = root, ReadOnly = true, Dock = DockStyle.Fill, BackColor = Color.White,
                BorderStyle = BorderStyle.FixedSingle, Margin = new Padding(0, 1, 0, 6), TabStop = false };
            page.Controls.Add(path, 0, 4);
            var actions = new FlowLayoutPanel { Dock = DockStyle.Fill, AutoSize = true, Margin = new Padding(0, 12, 0, 6) };
            ButtonFor(install, T("安装 / 修复", "Install / Repair"), "--install");
            ButtonFor(open, T("打开启动器", "Open launcher"), "open");
            ButtonFor(uninstall, T("卸载", "Uninstall"), "--uninstall");
            var guide = new Button();
            ButtonFor(guide, T("首次安装指南", "Setup guide"), "guide");
            actions.Controls.AddRange(new Control[] { install, open, guide, uninstall });
            page.Controls.Add(actions, 0, 5);
            status.Dock = DockStyle.Fill;
            status.AutoSize = true;
            status.UseMnemonic = false;
            status.Margin = new Padding(0, 8, 0, 4);
            page.Controls.Add(status, 0, 6);
            var note = Copy(T("修复只补齐缺少的文件。卸载时保留个人数据和修改过的文件。",
                              "Repair adds missing files only. Uninstall keeps personal data and modified files."), 6);
            note.ForeColor = muted;
            page.Controls.Add(note, 0, 7);
            Shown += delegate { UpdateButtons(); };
        }

        private void UpdateButtons()
        {
            try
            {
                CheckDirectories(root);
                open.Enabled = Attributes(Path.Combine(root, Launcher)).HasValue;
                uninstall.Enabled = Attributes(root).HasValue;
            }
            catch (Exception e)
            {
                install.Enabled = open.Enabled = uninstall.Enabled = false;
                status.ForeColor = Color.Firebrick;
                status.Text = ErrorText(e);
            }
        }

        private void Execute(string command)
        {
            if (command == "--uninstall" && MessageBox.Show(this,
                T("确定卸载当前版本？个人数据和修改过的文件会保留。",
                  "Uninstall this version? Personal data and modified files will be kept."),
                Title, MessageBoxButtons.YesNo, MessageBoxIcon.Question, MessageBoxDefaultButton.Button2) != DialogResult.Yes)
                return;
            UseWaitCursor = true;
            install.Enabled = open.Enabled = uninstall.Enabled = false;
            try { status.Text = Run(command); status.ForeColor = accent; }
            catch (Exception e) { status.Text = ErrorText(e); status.ForeColor = Color.Firebrick; }
            finally { UseWaitCursor = false; install.Enabled = true; UpdateButtons(); }
        }
    }
}
