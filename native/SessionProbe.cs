// Standalone Windows diagnostic. The probe has its own numeric row format.
// Only EngineBinding and SessionChannel are shared with the installed adapter.
using System;
using System.IO;
using System.Runtime.InteropServices;

internal static class SessionProbe {
    const string Open="S|Open|2|0|6|0|0\n";
    const string Selecting="S|Selecting|2|0|6|0|0\n";
    const string Events="E|Play\nE|Bot|1\nE|Settled|1\nE|ReplayReady\n";

    static void Require(bool ok,string message) {
        if(!ok)throw new InvalidDataException(message);
    }
    static string Send(int move,bool reject=false,uint rules=0,int grant=0) {
        long entered,returned;
        int size;
        string text=SessionChannel.Step(6,move,rules,grant,out entered,out returned,out size);
        if(reject)Require(text==null && size==-1,"expected command rejection");
        else Require(text!=null && size>0,"missing state");
        return text;
    }
    static void NoRecords() {
        Require(SessionChannel.History()==null && SessionChannel.Replay()==null
            && SessionChannel.EndSteps()==null,"stale records");
    }
    static void Begin(int start) {
        Require(Send(start)==Open,"opening");
        NoRecords();
        Require(SessionChannel.Pool()=="P|0|1|3\nP|1|5|12\nP|2|2|9\n","pool");
        Require(SessionChannel.Targets(1)=="T|2|0\nT|4|2\n","target slots");
        Require(Send(-2)==Open,"preview changed state");
        Require(Send(1)==Selecting,"enter selection");
    }
    static void Unaffordable() {
        Send(3,true);
        Require(Send(-2)==Selecting,"rejected input changed state");
        NoRecords();
    }
    static void Finish(int game,int slot) {
        Require(slot==0 || slot==2,"unknown slot");
        string strength=slot==0 ? "3|6" : "9|6";
        string places=slot==0 ? "2|1" : "1|2";
        string stats=(slot==0 ? "1|" : "0|")+strength;
        Require(Send(slot+2)=="S|Recruited|"+stats+"|0|0\n","choice cost or strength");
        NoRecords();
        string result=Send(0);
        Require(result=="S|Finished|"+stats+"|"+places+"\n","placement");
        for(int i=0;i<2;i++){
            if(i==1){
                Send(0,true);
                Require(Send(-2)==result,"result changed on read");
            }
            Require(SessionChannel.History()=="H|"+places+"\n","history");
            Require(SessionChannel.EndSteps()==Events,"event order");
            Require(SessionChannel.Replay()=="R|"+strength+"\n","replay");
        }
        var values=result.TrimEnd('\n').Split('|');
        Console.WriteLine("game={0} slot={1} strength={2}/{3} placement={4} replay=ok",
            game,slot,values[3],values[4],values[5]);
    }

    // Check failure paths in the managed consumer independently of the Rust tests.
    static void CheckReader() {
        int reads=0;
        EngineBinding.Record truncated=delegate(IntPtr ptr,UIntPtr cap){
            reads++;
            return ptr==IntPtr.Zero ? 16 : 12;
        };
        Require(SessionChannel.ReadRecord(truncated,false)==null && reads==2,"partial record");
        EngineBinding.Record oversized=delegate(IntPtr ptr,UIntPtr cap){
            Require(ptr==IntPtr.Zero,"unexpected allocation");
            return 16*1024*1024+1;
        };
        Require(SessionChannel.ReadRecord(oversized,true)==null,"oversized record");
    }
    static void Verify() {
        CheckReader();
        Begin(-1);
        Unaffordable();
        Send(-4,true,1);
        Send(0,true,0,1);
        Require(Send(-2)==Selecting,"unsupported command changed state");
        Finish(1,0);
        Begin(-4);
        Unaffordable();
        Finish(2,2);
        Console.WriteLine("verified");
    }
    static void Prompt() {
        Console.WriteLine("M13  独立会话验收  |  两席数字样例");
        int game=0;
        for(;;){
            Console.WriteLine("\n回车开始下一局，Q 退出");
            string input=Console.ReadLine();
            if(input==null || input.Trim().ToUpperInvariant()=="Q")return;
            Begin(-1);
            Console.WriteLine("可用点数 2   对手强度 6");
            foreach(var row in SessionChannel.Pool().Split(new[]{'\n'},StringSplitOptions.RemoveEmptyEntries)){
                var offer=row.Split('|');
                Console.WriteLine("  [{0}]  消耗 {1}   强度 {2}",offer[1],offer[2],offer[3]);
            }
            for(;;){
                Console.Write("选择编号，Q 退出 > ");
                input=Console.ReadLine();
                if(input==null || input.Trim().ToUpperInvariant()=="Q")return;
                int slot;
                if(!int.TryParse(input,out slot) || slot<0 || slot>2)continue;
                if(slot==1){
                    Unaffordable();
                    Console.WriteLine("点数不足。状态保持不变。");
                    continue;
                }
                Finish(++game,slot);
                Console.WriteLine("已核对名次、结算顺序和回放。返回会话菜单。");
                break;
            }
        }
    }
    static int Main(string[] args) {
        try{
            EngineBinding.LibraryPath=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"tavern_session_probe.dll");
            if(args.Length==1 && args[0]=="--verify")Verify();
            else if(args.Length==0)Prompt();
            else return 2;
            return 0;
        }catch(Exception ex){
            Console.Error.WriteLine("Session check failed: "+ex.GetBaseException().GetType().Name);
            return 1;
        }
    }
}
