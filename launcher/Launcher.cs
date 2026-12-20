using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;

internal static class Launcher
{
    internal const string Title = "离线战棋 · M26";
    internal const string CatalogHash = "7a02d10794cf80c56fa77b1dd235d49b892c8d3e31c2cf56887f696e2cf922a6";
    internal const string Revision = "1c2086a997afde46d68c6c5992cab194ddcfce88";
    internal const string TableName = @"crates\taverngym\data\cards.json";
    private const string ScriptHash = "__RUN_SCRIPT_SHA256__";

    [DllImport("user32.dll")]
    private static extern bool SetProcessDPIAware();
    [DllImport("kernel32.dll")]
    private static extern bool AttachConsole(uint processId);

    [STAThread]
    private static int Main(string[] args)
    {
        if (args.Length != 0)
        {
            AttachConsole(uint.MaxValue);
            if (args.Length != 2 || args[0] != "--check")
            {
                WriteConsole(Console.OpenStandardError(), "用法：离线战棋.exe --check <cards.json>\r\n");
                return 2;
            }
            try
            {
                Result result = Run("--check", args[1]).GetAwaiter().GetResult();
                WriteConsole(Console.OpenStandardOutput(), result.Output);
                WriteConsole(Console.OpenStandardError(), result.Error);
                return result.ExitCode;
            }
            catch (Exception error)
            {
                WriteConsole(Console.OpenStandardError(), error.Message + Environment.NewLine);
                return 1;
            }
        }

        SetProcessDPIAware();
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new LauncherWindow());
        return 0;
    }

    private static void WriteConsole(Stream stream, string text)
    {
        try
        {
            byte[] bytes = Encoding.UTF8.GetBytes(text);
            stream.Write(bytes, 0, bytes.Length);
            stream.Flush();
        }
        catch (IOException)
        {
            // A closed diagnostic pipe must not change the child's exit code.
        }
    }

    internal static string FromLauncher(string path)
    {
        return Path.GetFullPath(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, path));
    }

    internal static string UpstreamCatalog()
    {
        return FromLauncher(@"AutoTavern\" + TableName);
    }

    private static FileStream OpenVerified(string path, string expected, string description)
    {
        FileStream stream = File.Open(path, FileMode.Open, FileAccess.Read, FileShare.Read);
        try
        {
            using (SHA256 hash = SHA256.Create())
            {
                string actual = BitConverter.ToString(hash.ComputeHash(stream)).Replace("-", "");
                if (!String.Equals(actual, expected, StringComparison.OrdinalIgnoreCase))
                    throw new InvalidDataException(description + "的 SHA-256 与本版本要求不符。");
            }
            stream.Position = 0;
            return stream;
        }
        catch
        {
            stream.Dispose();
            throw;
        }
    }

    internal static string LocalCatalog(string path)
    {
        path = Path.GetFullPath(path.Trim());
        string root = Path.GetPathRoot(path);
        if (root.Length != 3 || root[1] != ':' || new DriveInfo(root).DriveType == DriveType.Network)
            throw new ArgumentException("请使用已保存在本机的文件。");
        if (!String.Equals(Path.GetFileName(path), "cards.json", StringComparison.OrdinalIgnoreCase))
            throw new ArgumentException("请选择已有的 cards.json。");
        if (File.Exists(path) && (File.GetAttributes(path) & FileAttributes.Offline) != 0)
            throw new ArgumentException("请先将文件保存在本机。");
        return path;
    }

    internal static string VerifyCatalog(string path)
    {
        path = LocalCatalog(path);
        using (OpenVerified(path, CatalogHash, "上游卡表"))
            return path;
    }

    private static string FindPython()
    {
        string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        string preferred = Path.Combine(local, @"Programs\Python\Python311\python.exe");
        if (File.Exists(preferred))
            return preferred;
        foreach (string entry in (Environment.GetEnvironmentVariable("PATH") ?? "").Split(Path.PathSeparator))
        {
            string folder = entry.Trim().Trim('"');
            if (folder.Length < 3 || folder[1] != ':' || (folder[2] != '\\' && folder[2] != '/')
                || folder.IndexOf("WindowsApps", StringComparison.OrdinalIgnoreCase) >= 0)
                continue;
            string candidate = Path.Combine(folder, "python.exe");
            if (File.Exists(candidate))
                return candidate;
        }
        throw new FileNotFoundException("找不到本机 Python。请使用已安装的 Python 3.11，或将其加入 PATH。");
    }

    private static string Quote(string value)
    {
        StringBuilder result = new StringBuilder("\"");
        int slashes = 0;
        foreach (char character in value)
        {
            if (character == '\\')
            {
                slashes++;
                continue;
            }
            result.Append('\\', character == '"' ? 2 * slashes + 1 : slashes);
            result.Append(character);
            slashes = 0;
        }
        result.Append('\\', 2 * slashes).Append('"');
        return result.ToString();
    }

    internal static async Task<Result> Run(string mode, string catalog)
    {
        if (mode != "--play" && mode != "--check")
            throw new ArgumentException("不支持的运行模式。");
        catalog = LocalCatalog(catalog);
        string script = FromLauncher(@"__SCRIPT_RELATIVE_PATH__");
        using (OpenVerified(catalog, CatalogHash, "上游卡表"))
        using (OpenVerified(script, ScriptHash, "本地运行脚本"))
        using (Process process = new Process())
        {
            process.StartInfo = new ProcessStartInfo
            {
                FileName = FindPython(),
                Arguments = "-I -B -X utf8 " + Quote(script) + " " + mode + " " + Quote(catalog),
                WorkingDirectory = Path.GetDirectoryName(script),
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                StandardOutputEncoding = Encoding.UTF8,
                StandardErrorEncoding = Encoding.UTF8
            };
            process.Start();
            Task<string> output = process.StandardOutput.ReadToEndAsync();
            Task<string> error = process.StandardError.ReadToEndAsync();
            await Task.WhenAll(output, error).ConfigureAwait(false);
            process.WaitForExit();
            return new Result(process.ExitCode, output.Result, error.Result);
        }
    }

    internal sealed class Result
    {
        internal readonly int ExitCode;
        internal readonly string Output;
        internal readonly string Error;

        internal Result(int exitCode, string output, string error)
        {
            ExitCode = exitCode;
            Output = output;
            Error = error;
        }
    }
}

internal sealed class LauncherWindow : Form
{
    private const string TableName = Launcher.TableName;
    internal const string SourceNotice =
        "M26 使用 MCG-NJU/AutoTavern（1c2086a）仓库中的预生成卡表。\r\n" +
        "请自行准备有权使用的本地文件。启动器不附带、不下载、也不生成卡表。";
    internal const string SourceDetails =
        SourceNotice + "\r\n\r\n" +
        "上游版本    " + Launcher.Revision + "\r\n" +
        "文件位置    " + TableName + "\r\n\r\n" +
        "已有该版本项目时，选择包含 crates 的 AutoTavern 根文件夹。也可以直接选择原始 cards.json。\r\n" +
        "仅有炉石或 SoloStone 安装目录时，仍需自行准备上述文件。\r\n\r\n" +
        "启动器在本地校验文件。规则热修复仅在内存中生效，原文件保持不变。\r\n" +
        "卡牌文本及其他游戏内容的权利归原权利人所有。来源说明不授予再分发许可。\r\n\r\n" +
        "SHA-256\r\n" + Launcher.CatalogHash;
    private static readonly Color Ink = Color.FromArgb(29,57,58);
    private static readonly Color Teal = Color.FromArgb(11,102,90);
    private static readonly Color Muted = Color.FromArgb(76,96,99);
    private readonly Label state = new Label(), help = new Label(), status = new Label();
    private readonly TextBox pathBox = new TextBox();
    private readonly Button folder = new Button(), file = new Button(), start = new Button();
    private readonly LinkLabel docs = new LinkLabel();
    private readonly ToolTip tip = new ToolTip();
    private bool running;
    private string selected;
    internal LauncherWindow() : this(Launcher.UpstreamCatalog()) {}
    internal LauncherWindow(string known)
    {
        Text = Launcher.Title+" · 选择卡表";
        Font = new Font("Microsoft YaHei UI", 10F);
        AutoScaleDimensions = new SizeF(96,96);
        AutoScaleMode = AutoScaleMode.Dpi;
        BackColor = Color.FromArgb(247,249,248);
        StartPosition = FormStartPosition.CenterScreen;
        ClientSize = new Size(716, 508);
        MinimumSize = new Size(610, 490);
        MaximizeBox = false;
        AutoScroll = true;
        TableLayoutPanel pane = new TableLayoutPanel {
            Dock=DockStyle.Top, AutoSize=true, ColumnCount=1, Padding=new Padding(24,18,24,18)
        };
        pane.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));
        Controls.Add(pane);
        Label title = new Label();
        Line(pane,title,Launcher.Title,18,Ink,true,0);
        Line(pane,new Label(),"使用本机 SoloStone 离线副本。测试期间会临时替换战棋插件，正常退出后自动还原。",9,Muted,false,4);
        Line(pane,state,"",12,Teal,true,17);
        pathBox.ReadOnly=true; pathBox.Dock=DockStyle.Fill; pathBox.BorderStyle=BorderStyle.FixedSingle;
        pathBox.BackColor=Color.White; pathBox.ForeColor=Ink; pathBox.Margin=new Padding(3,6,3,6);
        pathBox.AccessibleName="本次使用的卡表文件"; pane.Controls.Add(pathBox);
        var choices = new FlowLayoutPanel { AutoSize=true,Dock=DockStyle.Fill,Margin=Padding.Empty };
        Style(start,"使用此卡表并开始",true); Style(folder,"选择 AutoTavern 文件夹",false); Style(file,"选择 cards.json",false);
        choices.Controls.AddRange(new Control[]{start,folder,file}); pane.Controls.Add(choices);
        Line(pane,status,"",10,Teal,false,7);
        Line(pane,new Label(),"卡表来源",11,Ink,true,16);
        Line(pane,help,SourceNotice+"\r\n项目内位置    "+TableName,9.5F,Muted,false,3);
        Line(pane,docs,"查看来源声明和本地选择说明",9.5F,Teal,false,6);
        docs.LinkColor=Teal; docs.VisitedLinkColor=Teal;
        Line(pane,new Label(),"热修复在内存中生效，原文件保持不变。",9,Muted,false,13);
        docs.LinkClicked+=delegate{
            MessageBox.Show(this,SourceDetails,"卡表来源与使用说明",MessageBoxButtons.OK,MessageBoxIcon.Information);
        };
        folder.Click+=delegate{
            using(var dialog=new FolderBrowserDialog{ Description="请选择 AutoTavern 项目根目录，里面应有 crates 文件夹。",ShowNewFolderButton=false }) {
                if(dialog.ShowDialog(this)==DialogResult.OK) Pick(Path.Combine(dialog.SelectedPath,TableName),true);
            }
        };
        file.Click+=delegate{
            using(var dialog=new OpenFileDialog {Title="选择已有的 AutoTavern 卡表",Filter="战棋卡表 (cards.json)|cards.json",CheckFileExists=true, Multiselect=false, RestoreDirectory=true }) {
                if(dialog.ShowDialog(this)==DialogResult.OK) Pick(dialog.FileName,true);
            }
        };
        start.Click+=async delegate{ await Play(); };
        FormClosing+=delegate(object sender,FormClosingEventArgs e){
            if(running){e.Cancel=true; status.Text="请先退出游戏和离线启动器，等待插件还原。";}
        };
        Pick(known,false);
    }
    private void Line(TableLayoutPanel p, Label l, string text, float size, Color color, bool bold,int top) {
        l.Text=text; l.ForeColor=color; l.UseMnemonic=false; l.AutoSize=true; l.Dock=DockStyle.Fill;
        l.Font=new Font(Font.FontFamily,size,bold?FontStyle.Bold:FontStyle.Regular);
        l.Margin=new Padding(3,top,3,2); p.Controls.Add(l);
    }
    private void Style(Button b,string text,bool primary) {
        b.Text=text; b.AutoSize=true; b.FlatStyle=FlatStyle.Flat; b.Cursor=Cursors.Hand;
        b.BackColor=primary?Teal:Color.White; b.ForeColor=primary?Color.White:Ink;
        b.FlatAppearance.BorderColor=primary?Teal:Color.FromArgb(185,201,199);
        b.Padding=new Padding(7,5,7,5); b.Margin=new Padding(3,3,6,3);
    }
    internal void Pick(string path,bool manual) {
        selected=null; start.Enabled=false; pathBox.Clear(); tip.SetToolTip(pathBox,null);
        try { path=Launcher.LocalCatalog(path); }
        catch (Exception) {
            state.Text="请先选择本机文件"; state.ForeColor=Ink;
            status.ForeColor=Muted; status.Text="请使用保存在本机的 cards.json，网络路径和仅联机文件不可用。";
            return;
        }
        if(!File.Exists(path)) {
            state.Text="先选择一份已有的战棋卡表"; state.ForeColor=Ink;
            pathBox.Text="尚未选择 cards.json";
            status.ForeColor=Muted;
            status.Text=manual?"该目录没有对应文件。请选择包含 crates 的项目根目录，或直接选文件。":"请选择已有的 AutoTavern 根文件夹或 cards.json。";
            return;
        }
        try{
            if(manual) Launcher.VerifyCatalog(path);
            selected=path;
            state.Text=manual?"已验证卡表，可以开始":"找到本机卡表，点击「使用此卡表并开始」";
            state.ForeColor=Teal;
            pathBox.Text=path; pathBox.SelectionStart=path.Length; pathBox.ScrollToCaret();
            tip.SetToolTip(pathBox,path);
            status.Text=manual?"此卡表与 M26 匹配。":"开始前将核对文件版本。也可以选择其他位置的原表。";
            status.ForeColor=Teal; start.Enabled=true;
        } catch(Exception) {
            state.Text="这份卡表与 M26 不匹配"; state.ForeColor=Color.SaddleBrown;
            status.ForeColor=Color.SaddleBrown; status.Text="请使用 AutoTavern 1c2086a 版本未经修改的 cards.json。";
        }
    }
    internal bool Ready {get{return start.Enabled;}}
    internal string Hint {get{return state.Text;}}
    private async Task Play() {
        if(running||selected==null)return;
        try{ Launcher.VerifyCatalog(selected); }
        catch(Exception){Pick(selected,true);return;}
        running=true; start.Enabled=folder.Enabled=file.Enabled=false;
        state.Text="正在启动离线测试"; status.ForeColor=Teal;
        status.Text="请在 SoloStone 窗口点击开始游戏。退出时关闭游戏和离线启动器，等待还原。";
        try{
            var result=await Launcher.Run("--play",selected);
            if(result.ExitCode!=0)throw new InvalidOperationException(result.Error.Length>0?result.Error:"请检查离线副本并关闭已运行的游戏。");
            state.Text="测试结束，原插件已还原"; status.Text="可以再次开始，或直接关闭窗口。";
        }catch(Exception ex){
            state.Text="未完成启动或还原"; status.ForeColor=Color.SaddleBrown;
            status.Text="请先退出游戏与 SoloStone，再重试。原插件恢复失败时请保留当前文件。";
            MessageBox.Show(this,ex.Message,"离线测试提示",MessageBoxButtons.OK,MessageBoxIcon.Warning);
        }finally{
            running=false; folder.Enabled=file.Enabled=true; start.Enabled=selected!=null;
        }
    }
}
