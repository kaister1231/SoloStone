// Private local regression only. Input contains numeric commands and digests.
// This process loads the candidate with no client, UI or external lobby host.
using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Globalization;

internal static class ChannelCheck {
    static readonly SHA256 hash=SHA256.Create();
    static int games,requests,replies,replays;

    static void Match(string value,string expected,string field) {
        var raw=Encoding.UTF8.GetBytes(value ?? "");
        var size=Encoding.ASCII.GetBytes(raw.Length.ToString(CultureInfo.InvariantCulture)+"\0");
        hash.TransformBlock(size,0,size.Length,size,0);
        hash.TransformFinalBlock(raw,0,raw.Length);
        string digest=BitConverter.ToString(hash.Hash).Replace("-","").ToLowerInvariant();
        hash.Initialize();
        if(digest!=expected)throw new InvalidDataException(field);
        replies++;
    }

    static int Main(string[] args) {
        try{
            EngineBinding.LibraryPath=args[0];
            bool finished=true;
            string line;
            while((line=Console.ReadLine())!=null){
                var row=line.Split(' ');
                requests++;
                int move=int.Parse(row[2],CultureInfo.InvariantCulture);
                if(row[0]=="lobby_step"){
                    if(move==-1 || move==-4){
                        if(!finished)throw new InvalidDataException("unfinished");
                        finished=false;
                    }
                    if(finished)throw new InvalidDataException("unexpected step");
                    long before,after;
                    int n;
                    var state=SessionChannel.Step(ulong.Parse(row[1],CultureInfo.InvariantCulture),
                                                  move,0,0,out before,out after,out n);
                    if(state==null)throw new InvalidDataException("step");
                    Match(state,row[3],"state");
                    string header=state.Substring(0,state.IndexOf('\n'));
                    var parts=header.Split('|');
                    if(parts[0]!="M")throw new InvalidDataException("header");
                    if(parts[parts.Length-1]=="1"){
                        int place=int.Parse(parts[9],CultureInfo.InvariantCulture);
                        if(place<1 || place>8)throw new InvalidDataException("placement");
                        games++;
                        finished=true;
                    }
                }else if(row[0]=="lobby_targets"){
                    Match(SessionChannel.Targets(move),row[3],"targets");
                }else throw new InvalidDataException("operation");
                Match(SessionChannel.History(),row[4],"history");
                Match(SessionChannel.EndSteps(),row[5],"end_steps");
                string replay=SessionChannel.Replay();
                Match(replay,row[6],"replay");
                if(!String.IsNullOrEmpty(replay))replays++;
            }
            if(!finished || games==0 || replays==0)throw new InvalidDataException("coverage");
            Console.WriteLine("{0} {1} {2} {3}",games,requests,replies,replays);
            return 0;
        }catch(InvalidDataException e){
            Console.Error.WriteLine("Mismatch at managed request {0} ({1})",requests,e.Message);
        }catch(Exception e){
            Console.Error.WriteLine("Managed request {0} failed ({1})",requests,e.GetBaseException().GetType().Name);
        }
        return 1;
    }
}
