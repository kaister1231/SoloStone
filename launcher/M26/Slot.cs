using System;
using System.IO;
using System.Text;

// Recovery records contain fixed hashes, never executable paths or player data.
internal sealed class Slot {
    readonly Player.Host host;
    readonly string target,backup;
    internal Slot(Player.Host h){
        host=h;target=Player.LocalPath(h.Target);
        backup=Player.LocalPath(Path.Combine(Player.State,"previous-"+Pins.Previous+".bak"));
    }
    static void SaveNew(string path,byte[] data) {
        string dir=Path.GetDirectoryName(path);
        string temp=Path.Combine(dir,".pending-"+Guid.NewGuid().ToString("N")+".tmp");
        using(var s=new FileStream(temp,FileMode.CreateNew,FileAccess.Write,FileShare.None)){
            s.Write(data,0,data.Length);s.Flush(true);
        }
        try{File.Move(temp,path);}
        finally{if(File.Exists(temp))File.Delete(temp);}
    }
    static void ReplaceOwned(string dest,byte[] data,string existing) {
        string dir=Path.GetDirectoryName(dest);
        string temp=Path.Combine(dir,".tavern-"+Guid.NewGuid().ToString("N")+".tmp");
        using(var s=new FileStream(temp,FileMode.CreateNew,FileAccess.Write,FileShare.None)){
            s.Write(data,0,data.Length);s.Flush(true);
        }
        try{
            if(existing==null)File.Move(temp,dest);
            else {
                Player.CheckFile(dest,existing,"LocalLobby.dll");
                File.Replace(temp,dest,null);
            }
        }finally{if(File.Exists(temp))File.Delete(temp);}
    }
    internal void Install(string plugin) {
        Player.Require(!Player.Pending,"还有未恢复的会话。","Recover the pending session first.");
        Player.LocalPath(target);
        var payload=File.ReadAllBytes(Player.LocalPath(plugin));
        Player.Require(Player.Hash(payload)==Pins.Plugin,"插件版本不符。","Plugin version mismatch.");
        bool previous=File.Exists(target);
        if(previous){
            var old=File.ReadAllBytes(target);
            Player.Require(Player.Hash(old)==Pins.Previous,"发现其他版本的 LocalLobby.dll，原文件已保留。","Existing LocalLobby.dll is unrecognized. It was left alone.");
            if(!File.Exists(backup))SaveNew(backup,old);
            Player.CheckFile(backup,Pins.Previous,"Backup");
        }
        string record=String.Join("|",new[]{"M26",host.Key,Pins.Plugin,previous?Pins.Previous:"new"});
        SaveNew(Player.LocalPath(Player.Ticket),Encoding.ASCII.GetBytes(record));
        ReplaceOwned(target,payload,previous?Pins.Previous:null);
        Player.CheckFile(target,Pins.Plugin,"LocalLobby.dll");
    }
    internal void Restore() {
        if(!Player.Pending)return;
        Player.LocalPath(target);
        string[] mark=File.ReadAllText(Player.LocalPath(Player.Ticket)).Split('|');
        Player.Require(mark.Length==4&&mark[0]=="M26"&&mark[1]==host.Key&&mark[2]==Pins.Plugin
            &&(mark[3]=="new"||mark[3]==Pins.Previous),"会话记录或离线副本已变化，请保留文件。","Session record or offline installation changed. Files preserved.");
        string current=File.Exists(target)?Player.HashFile(target):null;
        if(mark[3]=="new"){
            if(current!=null){
                Player.CheckFile(target,Pins.Plugin,"LocalLobby.dll");
                File.Delete(target);
            }
            Player.Require(!File.Exists(target),"未能清理临时插件。","Could not remove the temporary plugin.");
        } else {
            if(current!=Pins.Previous){
                Player.CheckFile(backup,Pins.Previous,"Backup");
                var old=File.ReadAllBytes(backup);
                Player.Require(Player.Hash(old)==Pins.Previous,"备份已变化。","Backup changed.");
                if(current!=null)Player.CheckFile(target,Pins.Plugin,"LocalLobby.dll");
                ReplaceOwned(target,old,current);
            }
            Player.CheckFile(target,Pins.Previous,"LocalLobby.dll");
            if(File.Exists(backup)&&Player.HashFile(backup)==Pins.Previous)File.Delete(backup);
        }
        File.Delete(Player.Ticket);
    }
}
