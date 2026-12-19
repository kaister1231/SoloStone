// Standalone x64 .NET Framework observer. No debugger, hooks or registry changes.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Diagnostics.Eventing.Reader;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Xml.Linq;
using Microsoft.Win32.SafeHandles;

sealed class ExitWatch {
    readonly string folder,client,reports,image;
    readonly HashSet<string> warnings=new HashSet<string>();
    DateTime started,ended;
    int pid;

    internal ExitWatch(string output,string exe,string reportRoot){
        folder=output;image=Path.GetFullPath(exe);client=Path.GetDirectoryName(image);reports=reportRoot;
        Directory.CreateDirectory(folder);
        Save("observer.txt","pid="+Process.GetCurrentProcess().Id);
    }
    void Save(string file,string data){
        using(var stream=new FileStream(Path.Combine(folder,file),FileMode.CreateNew,FileAccess.Write,FileShare.Read)){
            byte[] bytes=Encoding.UTF8.GetBytes(data+Environment.NewLine);
            stream.Write(bytes,0,bytes.Length);stream.Flush(true);
        }
    }
    void Warn(string where,Exception e){
        string line=where+" "+e.GetType().Name+" "+e.HResult.ToString("X8");
        var system=e as System.ComponentModel.Win32Exception;
        if(system!=null)line+=" win32="+system.NativeErrorCode;
        if(warnings.Add(line))File.AppendAllText(Path.Combine(folder,"errors.txt"),line+Environment.NewLine);
    }

    [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
    static extern bool QueryFullProcessImageName(IntPtr process,int flags,StringBuilder path,ref int length);
    [DllImport("ntdll.dll")]
    static extern int NtQueryInformationProcess(IntPtr process,int kind,[Out] IntPtr[] info,int size,out int length);
    [DllImport("dbghelp.dll",SetLastError=true)]
    static extern bool MiniDumpWriteDump(IntPtr process,int id,SafeFileHandle file,int type,
        IntPtr exception,IntPtr streams,IntPtr callback);

    // Use the cached handle for identity, waiting, dumping and exit status.
    internal static bool Matches(Process p,string path,int parent,DateTime earliest){
        IntPtr handle=p.Handle;
        int length=32768;
        var name=new StringBuilder(length);
        if(!QueryFullProcessImageName(handle,0,name,ref length))throw new System.ComponentModel.Win32Exception();
        if(!String.Equals(name.ToString(),path,StringComparison.OrdinalIgnoreCase) || p.StartTime.ToUniversalTime()<earliest)return false;
        var basic=new IntPtr[6]; // PROCESS_BASIC_INFORMATION, x64
        if(NtQueryInformationProcess(handle,0,basic,48,out length)!=0)throw new InvalidOperationException("process identity");
        return basic[4].ToInt64()==p.Id && basic[5].ToInt64()==parent;
    }
    Process Child(Process parent,string path){
        foreach(var p in Process.GetProcessesByName(Path.GetFileNameWithoutExtension(path))){
            try{
                if(Matches(p,path,parent.Id,parent.StartTime.ToUniversalTime()))return p;
            }catch(Exception e){Warn("identity "+Path.GetFileName(path),e);}
            p.Dispose();
        }
        return null;
    }
    void Dump(Process target){
        string path=Path.Combine(folder,"crash.partial");
        using(var file=new FileStream(path,FileMode.CreateNew,FileAccess.Write,FileShare.None)){
            if(!MiniDumpWriteDump(target.Handle,pid,file.SafeFileHandle,0,IntPtr.Zero,IntPtr.Zero,IntPtr.Zero))
                throw new System.ComponentModel.Win32Exception();
            file.Flush(true);
        }
        File.Move(path,Path.Combine(folder,"crash.dmp"));
    }
    void Observe(Process target){
        pid=target.Id;started=target.StartTime.ToUniversalTime();
        string identity="pid="+pid+" startedUtc="+started.ToString("o")+" image="+image;
        Save("bound.txt",identity+"\ndump=armed MiniDumpNormal on system WerFault child");
        string reporter=Path.Combine(Environment.SystemDirectory,"WerFault.exe");
        string status="no matching reporter observed";
        // A reporter can disappear before a sample. Never attach a debugger,
        // suspend the game or retry a dump against a PID.
        bool attempted=false;
        var clock=Stopwatch.StartNew();
        long sample=0;
        while(!target.WaitForExit(250)){
            if(!attempted){
                try{
                    using(var fault=Child(target,reporter)){
                        if(fault!=null && !target.HasExited){
                            attempted=true;
                            Dump(target);
                            status="written crash.dmp";
                        }
                    }
                }catch(Exception e){if(attempted)status="dump failed";Warn("reporter or dump",e);}
            }
            if(clock.ElapsedMilliseconds>=sample){
                Collect(false);
                sample=clock.ElapsedMilliseconds+5000;
            }
        }
        ended=target.ExitTime.ToUniversalTime();
        uint code=unchecked((uint)target.ExitCode);
        Save("exit.txt",identity+"\nexitUtc="+ended.ToString("o")+" raw="+code+" hex=0x"+code.ToString("X8")+
             " signed="+target.ExitCode+"\ndump="+status);
        Collect(true);
        foreach(int delay in new[]{0,3,12,30}){
            Thread.Sleep(delay*1000);
            try{Events(delay);}catch(Exception e){Warn("Application events",e);}
        }
        Save("complete.txt",DateTime.UtcNow.ToString("o"));
    }
    internal int Run(ProcessStartInfo launch){
        try{
            if(!Environment.Is64BitProcess)throw new PlatformNotSupportedException();
            Save("ready.txt",DateTime.UtcNow.ToString("o"));
            if(Process.GetProcessesByName(Path.GetFileNameWithoutExtension(image)).Length!=0){
                Save("unbound.txt","already running");return 1;
            }
            using(var launcher=Process.Start(launch)){
                Save("launcher.txt","pid="+launcher.Id+" startedUtc="+launcher.StartTime.ToUniversalTime().ToString("o"));
                var wait=Stopwatch.StartNew();
                while(wait.ElapsedMilliseconds<120000){
                    using(var target=Child(launcher,image)){
                        if(target!=null){Observe(target);return 0;}
                    }
                    if(launcher.HasExited)break;
                    Thread.Sleep(30);
                }
                Save("unbound.txt",launcher.HasExited?"launcher exit="+launcher.ExitCode:"timeout");
            }
        }catch(Exception e){Warn("observer",e);}
        return 1;
    }
    static int Main(string[] args){
        if(args.Length!=2 || args[0]!="--launch")return 2;
        string root=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"SoloStone");
        string app=Path.Combine(root,"app");
        string client=Path.GetFullPath(args[1]);
        if(!File.Exists(Path.Combine(client,".solostone-client")) ||
           !File.Exists(Path.Combine(client,@"BepInEx\plugins\SoloStone.Plugin.dll")))return 2;
        var start=new ProcessStartInfo(Path.Combine(app,"SoloStone.exe"),"launch --quiet --root \""+root+"\""){
            WorkingDirectory=app,UseShellExecute=false,WindowStyle=ProcessWindowStyle.Normal
        };
        foreach(string name in start.EnvironmentVariables.Keys.Cast<string>().ToArray())
            if(name.StartsWith("SOLOSTONE_",StringComparison.OrdinalIgnoreCase))start.EnvironmentVariables.Remove(name);
        return new ExitWatch(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"run-"+Guid.NewGuid().ToString("N")),
            Path.Combine(client,"Hearthstone.exe"),Path.Combine(root,"reports")).Run(start);
    }

    // Keep only fixed categories and numeric timing fields. Retain the most
    // recent sample across truncation/deletion, plus the final tail on exit.
    static readonly Regex category=new Regex(@"\b(Input phase|Timing (?:session|segment|reroll|step|packets)|Task (?:begin|end|call)|Session (?:failure|exception|Unity exception)|Rerolled|CREATE_GAME|BLOCK_START|BLOCK_END|TAG_CHANGE|FULL_ENTITY|SHOW_ENTITY|CHANGE_ENTITY|Exception|Error|Fatal|Crash|Shutdown|Quit|Loading|Warning)\b",RegexOptions.IgnoreCase);
    static readonly Regex metric=new Regex(@"\b(?:phase|segment|next|lastInput|rev|id|task|action|turn|(?:at|inputAge|segmentPeak|maxFrame|span|sync|call|engine|advance|pack|dispatch|combat|frames|setup|decode|closing|view|replay|initOrClone)Us|elapsedMs)=(?:-?\d{1,18}|down|up|held|target|released|launch|beforeTask|draft|opening|reroll|afterPick|recruit|combat|rerollRequest|heroCommit|heroSubmit|choiceSubmit|optionSubmit|quit|processExit|closed|openingReady|tableRequested|staged|combatVisible)\b");
    static string Summary(string path){
        using(var stream=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete)){
            long size=stream.Length;
            stream.Position=Math.Max(0,size-65536);
            var lines=new Queue<string>();
            using(var reader=new StreamReader(stream)){
                string line;
                while((line=reader.ReadLine())!=null){
                    var m=category.Match(line);
                    if(!m.Success)continue;
                    string detail=m.Value;
                    if(detail.StartsWith("Timing ") || detail.StartsWith("Task ") || detail=="Input phase")
                        detail+=" "+String.Join(" ",metric.Matches(line).Cast<Match>().Take(18).Select(x=>x.Value));
                    lines.Enqueue(detail);
                    if(lines.Count>40)lines.Dequeue();
                }
            }
            return "bytes="+size+" recent markers="+lines.Count+"\n"+String.Join("\n",lines);
        }
    }
    readonly Dictionary<string,string> tails=new Dictionary<string,string>();
    readonly Dictionary<string,string> previous=new Dictionary<string,string>();
    void Tail(string kind,string dir,bool final){
        try{
            var candidates=new DirectoryInfo(dir).EnumerateFiles(kind+"*")
                .Where(f=>f.Name.IndexOf(".log",StringComparison.OrdinalIgnoreCase)>=0 &&
                      f.LastWriteTimeUtc>=started && (!final || f.LastWriteTimeUtc<=ended.AddSeconds(1)))
                .OrderByDescending(f=>f.LastWriteTimeUtc).Take(2).ToList();
            foreach(var f in candidates){
                string key=f.FullName+f.LastWriteTimeUtc.Ticks+":"+f.Length;
                string old;
                if(!final && previous.TryGetValue(kind,out old) && key==old)break;
                string result="lastWriteUtc="+f.LastWriteTimeUtc.ToString("o")+" "+Summary(f.FullName);
                if(!final){previous[kind]=key;tails[kind]=result;break;}
                Save(kind+"-"+candidates.IndexOf(f)+".txt",result);
            }
            if(final && candidates.Count==0)Save(kind+"-missing.txt","no log updated for this process");
        }catch(Exception e){Warn(kind,e);}
    }
    void Collect(bool final){
        Tail("LogOutput",Path.Combine(client,"BepInEx"),final);
        Tail("Unity",reports,final);
        try{
            var power=new DirectoryInfo(Path.Combine(client,"Logs")).EnumerateDirectories()
                .Where(d=>d.CreationTimeUtc>=started && (!final || d.CreationTimeUtc<=ended))
                .OrderByDescending(d=>d.CreationTimeUtc).FirstOrDefault();
            if(power!=null)Tail("Power",power.FullName,final);
            else if(final)Save("Power-missing.txt","no new session directory");
        }catch(Exception e){Warn("Power",e);}
        if(final)foreach(var item in tails)Save(item.Key+"-sample.txt",item.Value);
    }

    // Match Error/Hang by process identity. WER often omits the target PID,
    // so join its report ID instead of guessing from the executable name.
    void Events(int delay){
        var ids=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var wer=new Dictionary<string,string>();
        var lines=new List<string>();
        string query="*[System[(EventID=1000 or EventID=1001 or EventID=1002) and TimeCreated[@SystemTime>='"+
            started.ToString("o")+"' and @SystemTime<='"+DateTime.UtcNow.ToString("o")+"']]]";
        using(var reader=new EventLogReader(new EventLogQuery("Application",PathType.LogName,query))){
            for(;;)using(var ev=reader.ReadEvent()){
                if(ev==null)break;
                if(ev.ProviderName!="Application Error" && ev.ProviderName!="Application Hang" &&
                   ev.ProviderName!="Windows Error Reporting")continue;
                var fields=XElement.Parse(ev.ToXml()).Descendants().Where(x=>x.Name.LocalName=="Data");
                Func<string,string> get=name=>fields.Where(x=>(string)x.Attribute("Name")==name)
                    .Select(x=>x.Value).FirstOrDefault()??"";
                string line=ev.TimeCreated.Value.ToUniversalTime().ToString("o")+" "+ev.ProviderName+" "+ev.Id+" record="+ev.RecordId;
                if(ev.Id==1001){
                    if(get("ReportId")!="")wer[get("ReportId")]=line;
                    continue;
                }
                string process=get("ProcessId"),creation=get("ProcessCreationTime");
                if(!String.Equals(get("AppPath"),image,StringComparison.OrdinalIgnoreCase) ||
                   !(process==pid.ToString() || String.Equals(process,"0x"+pid.ToString("x"),StringComparison.OrdinalIgnoreCase)) ||
                   (creation!="" && !String.Equals(creation,"0x"+started.ToFileTimeUtc().ToString("x"),StringComparison.OrdinalIgnoreCase)))continue;
                foreach(var name in new[]{"ModuleName","ExceptionCode","FaultingOffset"})
                    if(Regex.IsMatch(get(name),@"^[a-zA-Z0-9_.-]{1,80}$"))line+=" "+name+"="+get(name);
                lines.Add(line);
                ids.Add(get("IntegratorReportId"));ids.Add(get("ReportId"));
            }
        }
        lines.AddRange(wer.Where(x=>ids.Contains(x.Key)).Select(x=>x.Value));
        Save("events-"+delay+".txt",lines.Count==0?"no matching Application Error, Hang or linked WER":String.Join("\n",lines));
    }
}
