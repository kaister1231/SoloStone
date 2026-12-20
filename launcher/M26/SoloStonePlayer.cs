using System;
using System.IO;
using System.Diagnostics;
using System.Linq;
using System.Collections.Generic;
using System.Text;
using System.Globalization;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Windows.Forms;
using System.Web.Script.Serialization;
using System.Security.Cryptography;

// The legacy Windows launcher owns registration, idle checks and plugin recovery.
internal static partial class Player {
    internal static string Local {
        get {
#if PACKAGE_TEST
            return Path.GetFullPath(Environment.GetEnvironmentVariable("TAVERN_TEST_HOME"));
#else
            return Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
#endif
        }
    }
    static string Plugin {get{return Path.Combine(Here,"LocalLobby.dll");}}
    internal static string State {get{return Path.Combine(Local,"TavernPractice","State");}}
    internal static string Ticket {get{return Path.Combine(State,"pending.txt");}}
    internal static bool Pending {get{return File.Exists(Ticket);}}
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    internal sealed class Host {
        internal string Root,Launcher,Target,Id;
        internal string Key {get {return Hash(Encoding.UTF8.GetBytes(Root.ToUpperInvariant()+"|"+Id));}}
    }
    // A registered offline copy is the only permitted destination.
    internal static Host ReadHost(bool verifyVersion) {
        var home=LocalPath(Path.Combine(Local,"SoloStone"));
        var cfg=LocalPath(Path.Combine(home,"install.json"));
        Require(File.Exists(cfg)&&new FileInfo(cfg).Length<4194304,
            "未找到已登记的 SoloStone 离线副本。请先完成 SoloStone 0.7.0 安装。","Install and register a SoloStone 0.7.0 offline copy first.");
        var obj=new JavaScriptSerializer {MaxJsonLength=4194304}.Deserialize<Dictionary<string,object>>(File.ReadAllText(cfg));
        Func<string,string> field=key=>obj!=null&&obj.ContainsKey(key)?Convert.ToString(obj[key],CultureInfo.InvariantCulture):"";
        Require(String.Equals(home,LocalPath(field("root")).TrimEnd('\\'),StringComparison.OrdinalIgnoreCase),
            "离线宿主登记目录不匹配。","Offline host registration does not match.");
        string root=LocalPath(field("clientPath")).TrimEnd('\\'),id=field("installId");
        Require(id.Length==32&&root.Length>3&&Directory.Exists(root),"离线副本登记信息不完整。","Offline registration is incomplete.");
        foreach(string p in new[]{Path.Combine(root,".solostone-client"),Path.Combine(home,"app",".solostone-app")})
            Require(File.Exists(LocalPath(p))&&new FileInfo(p).Length<256&&File.ReadAllText(p).Trim()==id,
              "无法确认离线副本，操作已停止。","Offline installation identity could not be confirmed.");
        var h=new Host{Root=root,Launcher=LocalPath(Path.Combine(home,"app","SoloStone.exe")),
            Target=LocalPath(Path.Combine(root,"BepInEx","plugins","LocalLobby.dll")),Id=id};
        Require(Directory.Exists(Path.GetDirectoryName(h.Target)),"离线插件目录不存在。","Missing offline plugin folder.");
        if(verifyVersion){
            Require(field("releaseVersion")=="0.7.0"&&field("clientVersion")=="37.2.0",
                 "此包支持 SoloStone 0.7.0 和 37.2.0 离线副本。","This package requires SoloStone 0.7.0 and offline client 37.2.0.");
            CheckFile(h.Launcher,Pins.Host,"SoloStone 0.7.0");
            CheckFile(Path.Combine(root,"BepInEx","plugins","SoloStone.Plugin.dll"),Pins.Fork,"SoloStone.Plugin.dll");
            CheckFile(Path.Combine(root,"Hearthstone.exe"),Pins.Client,"Hearthstone 37.2.0");
            CheckFile(Path.Combine(root,"Hearthstone_Data","Managed","Assembly-CSharp.dll"),Pins.Managed,"37.2.0 API");
            CheckFile(Path.Combine(root,"BepInEx","core","BepInEx.dll"),Pins.Framework,"BepInEx 5.4.23.5");
        }
        return h;
    }
    static void CheckPayload(){
        CheckFile(Engine,Pins.Engine,"TavernSession.exe");
        CheckFile(Plugin,Pins.Plugin,"LocalLobby.dll");
    }
    internal static string Inspect() {
        var h=ReadHost(true); CheckPayload();
        if(!Pending&&File.Exists(h.Target))CheckFile(h.Target,Pins.Previous,T("未知旧插件，已保留原文件。LocalLobby.dll","Unrecognized existing plugin, left intact. LocalLobby.dll"));
        return T("已验证 SoloStone 0.7.0 和 37.2.0 离线副本","Verified SoloStone 0.7.0 and offline client 37.2.0");
    }
    static FileStream Lock(){
        LocalPath(State); Directory.CreateDirectory(State);
        try{return new FileStream(LocalPath(Path.Combine(State,"session.lock")),FileMode.OpenOrCreate,FileAccess.ReadWrite,FileShare.None);}
        catch(IOException){throw new InvalidOperationException(T("已有启动器正在处理会话。","Another session is in progress."));}
    }
    static bool Busy() {
        foreach(string name in new[]{"Hearthstone","SoloStone"}){
            var p=Process.GetProcessesByName(name);
            foreach(var v in p)v.Dispose();
            if(p.Length>0)return true;
        }
        return false;
    }
    static void Idle(){Require(!Busy(),"请先退出炉石和 SoloStone，再重试。","Close Hearthstone and SoloStone before continuing.");}
    internal static void Recover() {
        using(Lock()){
            Idle();
            if(Pending)new Slot(ReadHost(false)).Restore();
        }
    }
    internal static void Play(string path,Action<string> progress,uint? seed) {
        using(Lock()){
            Idle();if(Pending)new Slot(ReadHost(false)).Restore();
            var host=ReadHost(true);
            CheckPayload();
            path=LocalPath(path);
            using(var table=File.Open(path,FileMode.Open,FileAccess.Read,FileShare.Read)){
                VerifyCatalog(path); Probe(table);
                var slot=new Slot(host);
                var start=new ProcessStartInfo(host.Launcher){UseShellExecute=false,WorkingDirectory=Path.GetDirectoryName(host.Launcher)};
                foreach(var key in start.EnvironmentVariables.Keys.Cast<string>().ToList())
                    if(key.StartsWith("SOLOSTONE_",StringComparison.OrdinalIgnoreCase)||key.StartsWith("TAVERN_",StringComparison.OrdinalIgnoreCase))
                        start.EnvironmentVariables.Remove(key);
                start.EnvironmentVariables["TAVERN_LOBBY_PREVIEW_ONCE"]="1";
                start.EnvironmentVariables["TAVERN_SESSION_EXE"]=Engine;
                start.EnvironmentVariables["TAVERN_SESSION_INPUT"]=path;
                start.EnvironmentVariables["TAVERN_SESSION_ROOT"]=host.Root;
                if(seed.HasValue) start.EnvironmentVariables["TAVERN_LOBBY_SEED"]=seed.Value.ToString(System.Globalization.CultureInfo.InvariantCulture);
                Idle();
                try{
                    slot.Install(Plugin);
                    progress(T("请在 SoloStone 点「开始游戏」。结束后请退出游戏和 SoloStone。","Select Play in SoloStone. Close both the game and SoloStone when done."));
                    using(var p=Process.Start(start)){
                        p.WaitForExit();
                        if(p.ExitCode!=0)throw new InvalidOperationException(T("离线启动器异常退出。","The offline launcher exited with an error."));
                    }
                }finally{
                    if(Pending){
                        while(Busy())System.Threading.Thread.Sleep(1500);
                        slot.Restore();
                    }
                }
            }
        }
    }
    internal static void Notices(){
        var doc=File.ReadAllText(LocalPath(Path.Combine(Here,"Notices.txt")));
        using(var view=new Form{Text=T("许可与声明","Licenses and notices"),Width=780,Height=560,StartPosition=FormStartPosition.CenterParent}){
            view.Controls.Add(new TextBox{ReadOnly=true,Multiline=true,ScrollBars=ScrollBars.Vertical,Dock=DockStyle.Fill,Text=doc.Replace("\r\n","\n").Replace("\n","\r\n")});
            view.ShowDialog();
        }
    }
    [STAThread] static int Main(string[] args){
        try {
            if(args.Length>0&&args[0]=="--check-engine")return EngineCheckMain(args);
            if(args.Length==2&&args[0]=="--check"){
                Inspect();
                CheckSession(args[1]);
                Console.WriteLine("Host, catalog, adapter and four hero offers verified. No game started.");
                return 0;
            }
            if(args.Length!=0)return 2;
            SetProcessDPIAware(); Application.EnableVisualStyles(); Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new PlayerForm());return 0;
        } catch(Exception e){
            if(args.Length==0)MessageBox.Show(e.Message,"Tavern Practice",MessageBoxButtons.OK,MessageBoxIcon.Error);
            else Console.Error.WriteLine(e.Message);
            return 1;
        }
    }
}
