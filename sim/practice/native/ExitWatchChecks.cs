// Build separately with /main:ExitWatchChecks. Only copies of this test run.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;

static class ExitWatchChecks {
    [DllImport("kernel32.dll")]
    static extern void RaiseFailFastException(IntPtr record,IntPtr context,uint flags);
    static void Check(bool ok){if(!ok)throw new Exception("ExitWatch check failed");}
    static int Main(string[] args){
        string self=Assembly.GetExecutingAssembly().Location;
        if(args.Length==1 && args[0]=="idle"){Thread.Sleep(800);return 0;}
        if(args.Length==2 && args[0]=="fixture"){
            var dir=Path.GetDirectoryName(self);
            Directory.CreateDirectory(Path.Combine(dir,"BepInEx"));
            Directory.CreateDirectory(Path.Combine(dir,"Logs","session"));
            File.WriteAllText(Path.Combine(dir,"Logs","session","Power.log"),"BLOCK_END private");
            File.WriteAllText(Path.Combine(dir,"Unity.log"),"Warning private");
            File.WriteAllText(Path.Combine(dir,"BepInEx","LogOutput.log"),"Timing segment next=draft rev=1 private");
            Thread.Sleep(1100);
            File.Move(Path.Combine(dir,"Unity.log"),Path.Combine(dir,"Unity.log.1"));
            if(args[1]=="crash")RaiseFailFastException(IntPtr.Zero,IntPtr.Zero,0);
            return 37;
        }
        if(args.Length==2 && args[0]=="parent"){
            using(var child=Process.Start(Path.Combine(Environment.CurrentDirectory,"WatchFixture-"+args[1]+".exe"),"fixture "+args[1]))
                child.WaitForExit();
            return 0;
        }
        if(args.Length!=1 || (args[0]!="normal" && args[0]!="crash"))return 2;
        string root=Path.Combine(Path.GetDirectoryName(self),"check-"+Guid.NewGuid().ToString("N"));
        Console.WriteLine(root);
        Directory.CreateDirectory(root);
        string exe=Path.Combine(root,"WatchFixture-"+args[0]+".exe");
        File.Copy(self,exe);
        using(var other=Process.Start(self,"idle")){
            int parent=Process.GetCurrentProcess().Id;
            Check(ExitWatch.Matches(other,self,parent,DateTime.MinValue));
            Check(!ExitWatch.Matches(other,Path.Combine(root,Path.GetFileName(self)),parent,DateTime.MinValue));
            Check(!ExitWatch.Matches(other,self,0,DateTime.MinValue));
            Check(!ExitWatch.Matches(other,self,parent,DateTime.UtcNow.AddMinutes(1)));
            other.WaitForExit();
        }
        var info=new ProcessStartInfo(self,"parent "+args[0]){UseShellExecute=false,WorkingDirectory=root};
        Check(new ExitWatch(root,exe,root).Run(info)==0);
        Func<string,string> read=file=>File.ReadAllText(Path.Combine(root,file));
        Check(read("LogOutput-0.txt").Contains("next=draft") && !read("LogOutput-0.txt").Contains("private"));
        Check(read("Power-0.txt").Contains("BLOCK_END") && read("Unity-0.txt").Contains("Warning"));
        string dump=Path.Combine(root,"crash.dmp");
        if(args[0]=="normal")Check(read("exit.txt").Contains("raw=37 hex=0x00000025") && !File.Exists(dump));
        else{
            Check(read("exit.txt").Contains("hex=0xC0000602"));
            using(var reader=new BinaryReader(File.OpenRead(dump)))Check(reader.ReadUInt32()==0x504d444d);
        }
        Console.WriteLine("ExitWatch "+args[0]+" OK");
        return 0;
    }
}
