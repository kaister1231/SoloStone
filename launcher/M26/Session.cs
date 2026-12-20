// Shared by the production launcher and a host-free Windows check.
using System;
using System.IO;
using System.Text;
using System.Linq;
using System.Globalization;
using System.Runtime.InteropServices;
using System.Security.Cryptography;

internal static partial class Player {
    static string T(string zh,string en) { return CultureInfo.CurrentUICulture.TwoLetterISOLanguageName=="zh"?zh:en; }
    internal static void Require(bool value,string zh,string en) {
        if(!value)throw new InvalidOperationException(T(zh,en));
    }
    static string Here { get { return AppDomain.CurrentDomain.BaseDirectory; } }
    static string Engine {get{return Path.Combine(Here,"TavernSession.exe");}}
    internal static string Hash(byte[] data) {
        using(var h=SHA256.Create())return BitConverter.ToString(h.ComputeHash(data)).Replace("-","");
    }
    internal static string HashFile(string path) {
        LocalPath(path);
        using(var input=File.Open(path,FileMode.Open,FileAccess.Read,FileShare.Read))
        using(var h=SHA256.Create())return BitConverter.ToString(h.ComputeHash(input)).Replace("-","");
    }
    internal static string LocalPath(string name) {
        Require(!String.IsNullOrWhiteSpace(name)&&Path.IsPathRooted(name),"需要本机完整路径。","Choose a full local path.");
        string path=Path.GetFullPath(name);
        string root=Path.GetPathRoot(path);
        Require(root.Length==3&&root[1]==':'&&new DriveInfo(root).DriveType!=DriveType.Network&&path.IndexOf(':',2)<0,
            "只接受本机磁盘上的文件。","Use a local file.");
        for(string p=path; !String.IsNullOrEmpty(p);p=Path.GetDirectoryName(p)) {
            FileAttributes attr;
            try {attr=File.GetAttributes(p);}
            catch(FileNotFoundException){continue;}
            catch(DirectoryNotFoundException){continue;}
            Require((attr&(FileAttributes.ReparsePoint|FileAttributes.Offline))==0,
                "请选择已保存在本机的普通文件和目录。","Use local files and folders without links or cloud placeholders.");
        }
        return path;
    }
    internal static void CheckFile(string path,string digest,string label) {
        Require(File.Exists(LocalPath(path))&&HashFile(path)==digest,
            label+" 缺失或版本不匹配。",label+" is missing or incompatible.");
    }
    internal static void VerifyCatalog(string path) {
        path=LocalPath(path);
        Require(String.Equals(Path.GetFileName(path),"cards.json",StringComparison.OrdinalIgnoreCase)
            &&File.Exists(path)&&new FileInfo(path).Length==1754150&&HashFile(path)==Pins.Catalog,
            "请选择 AutoTavern 1c2086a 的原始 cards.json。","Choose the unmodified cards.json from AutoTavern 1c2086a.");
    }
    // Perform the same protocol and validate the four offers without starting any client.
    static void Probe(FileStream table) {
        try{
            table.Position=0;
            EngineBinding.Start(Engine,table,checked((int)table.Length));
            int cap=1<<20;
            IntPtr data=Marshal.AllocHGlobal(cap);
            try {
                int n=EngineBinding.Api.lobby_step(722,-4,data,(UIntPtr)cap);
                if(n<=0||n>cap)throw new InvalidDataException("Invalid session response");
                var bytes=new byte[n];Marshal.Copy(data,bytes,0,n);
                var rows=Encoding.UTF8.GetString(bytes).Split('\n');
                Require(rows[0].StartsWith("M|0|0|1|")&&rows.Count(r=>r.StartsWith("C|"))==4,
                    "选将验证失败。","The hero selection check failed.");
            } finally {Marshal.FreeHGlobal(data);}
        } finally {EngineBinding.Close();}
    }
    internal static void CheckSession(string path) {
        path=LocalPath(path);
        CheckFile(Engine,Pins.Engine,"TavernSession.exe");
        using(var table=File.Open(path,FileMode.Open,FileAccess.Read,FileShare.Read)){
            VerifyCatalog(path);
            Probe(table);
        }
    }
    internal static int EngineCheckMain(string[] args){
        if(args.Length!=2 || args[0]!="--check-engine")return 2;
        try{
            CheckSession(args[1]);
            Console.WriteLine("Verified local catalog, session and four hero offers. No native host required.");
            return 0;
        }catch(Exception ex){
            Console.Error.WriteLine(ex.Message);
            return 1;
        }
    }
#if TAVERN_SESSION_CHECK
    static int Main(string[] args){return EngineCheckMain(args);}
#endif
}
