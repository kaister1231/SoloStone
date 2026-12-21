using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using System.Web.Script.Serialization;

internal static class SlotTests
{
    private static string home;
    private static string registration;
    private static string hostHome;
    private static string client;
    private static string plugin;
    private static string backup;
    private const string Id = "0123456789abcdef0123456789abcdef";

    private static void Check(bool condition, string description)
    {
        if (!condition) throw new Exception(description);
    }

    private static bool Inside(string path)
    {
        return Path.GetFullPath(path).StartsWith(home + "\\", StringComparison.OrdinalIgnoreCase);
    }

    private static void Put(string path, string text)
    {
        Check(Inside(path), "Fixture write escaped the test home.");
        Directory.CreateDirectory(Path.GetDirectoryName(path));
        File.WriteAllText(path, text, new UTF8Encoding(false));
    }

    private static void Remove(string path)
    {
        Check(Inside(path), "Fixture delete escaped the test home.");
        File.Delete(path);
    }

    private static void Register(string registeredHome, string id, string version)
    {
        Put(registration, new JavaScriptSerializer().Serialize(new Dictionary<string, string>
        {
            { "root", registeredHome }, { "clientPath", client }, { "installId", id },
            { "releaseVersion", version }, { "clientVersion", "37.2.0" }
        }));
    }

    private static void Reject(Action action, string description)
    {
        try { action(); }
        catch (InvalidOperationException) { return; }
        throw new Exception(description + " was accepted.");
    }

    private static void Same(string path, string expected, string description)
    {
        Check(File.Exists(path) && File.ReadAllText(path) == expected, description);
    }

    private static void Installed(Player.Host host)
    {
        Check(Player.Pending, "Install did not record recovery.");
        Check(Player.HashFile(host.Target) == Pins.Plugin, "Unexpected installed plugin.");
    }

    private static void Restored(Player.Host host)
    {
        Same(host.Target, "previous", "Original plugin was not restored.");
        Check(!Player.Pending && !File.Exists(backup), "Recovery artifacts remained.");
    }

    private static void Run()
    {
        string supplied = Environment.GetEnvironmentVariable("TAVERN_TEST_HOME");
        Check(!String.IsNullOrWhiteSpace(supplied) && Path.IsPathRooted(supplied),
            "Set TAVERN_TEST_HOME to a fresh absolute directory.");
        home = Player.LocalPath(supplied).TrimEnd('\\');
        Check(Directory.Exists(home) && home.Length > 3, "Test home must be an existing non-root directory.");
        Check(String.Equals(Player.Local, home, StringComparison.OrdinalIgnoreCase) ||
            String.Equals(Player.Local.TrimEnd('\\'), home, StringComparison.OrdinalIgnoreCase),
            "Compile with PACKAGE_TEST and use the isolated home.");

        string binaries = Path.GetFullPath(AppDomain.CurrentDomain.BaseDirectory).TrimEnd('\\');
        Check(String.Equals(binaries, home, StringComparison.OrdinalIgnoreCase) || Inside(binaries),
            "Place the test EXE and payload files inside TAVERN_TEST_HOME.");
        plugin = Player.LocalPath(Path.Combine(binaries, "LocalLobby.dll"));
        string engine = Player.LocalPath(Path.Combine(binaries, "TavernSession.exe"));
        Player.CheckFile(plugin, Pins.Plugin, "Test adapter");
        Player.CheckFile(engine, Pins.Engine, "Test engine");

        hostHome = Path.Combine(home, "SoloStone");
        client = Path.Combine(home, "SyntheticClient");
        registration = Path.Combine(hostHome, "install.json");
        Check(Inside(Player.State), "Player.State escaped the isolated home.");
        Check(!Directory.Exists(hostHome) && !Directory.Exists(client) &&
            !Directory.Exists(Path.GetDirectoryName(Player.State)), "Use a fresh test home.");
        try
        {
            Player.Inspect();
            throw new Exception("A fresh profile without an offline copy was accepted.");
        }
        catch (InvalidOperationException e)
        {
            Check(e.Message.Contains("SoloStone 0.7.0"), "Missing clean-install guidance.");
        }
        Check(!Directory.Exists(hostHome) && !Directory.Exists(client) &&
            !Directory.Exists(Path.GetDirectoryName(Player.State)), "Inspect wrote to a fresh profile.");
        const string power = "D 12:30:05.123 GameState.DebugPrintPower() - ";
        const string mode = "D 12:30:05.123 GameState.DebugPrintGame() - GameType=";
        const string start = power + "CREATE_GAME\n" + power + "    GameEntity EntityID=1\n";
        const string tag = power + "        tag=GAME_SEED value=";
        const string bg = mode + "GT_BATTLEGROUNDS\n";
        var games = PlayerForm.ReadSeeds(new StringReader(
            start + tag + "11\n" + mode + "GT_RANKED\n" +
            start + tag + "12\n" + bg + "D 12:30:05.123 PowerTaskList.DebugPrintPower() - CREATE_GAME\n" +
            start + tag + "13\n" + start + bg + start + tag + "4294967296\n" + bg +
            start + tag + "14\n" + tag + "15\n" + bg + start + tag + "16\n" + bg +
            start + power + "Player EntityID=2\n" + tag + "17\n" + bg + start + tag + "18\n"));
        Check(games.Count==2 && games[0].Value==16 && games[1].Value==12 && games[0].ToString().StartsWith("12:30:05"),"Power log seed selection");
        Check(!PlayerForm.LastSeed().HasValue,"No saved local match yet");
#if SEASON15_PREVIEW
        Check(MatchRecord.DataRoot == "TavernStandalone-S15-Preview", "Preview saves must be isolated.");
#else
        Check(MatchRecord.DataRoot == "TavernStandalone", "Existing local saves must stay available.");
#endif
        var seedRecord = Path.Combine(home, MatchRecord.DataRoot, "Seeds", "last.txt");
        Directory.CreateDirectory(Path.GetDirectoryName(seedRecord));
        foreach(string invalid in new[]{"","-1"," 1","1\n2","4294967296","12345678901"}){
            File.WriteAllText(seedRecord,invalid,System.Text.Encoding.ASCII);
            Check(!PlayerForm.LastSeed().HasValue,"Invalid seed record");
        }
        File.WriteAllText(seedRecord,"0",System.Text.Encoding.ASCII);
        Check(PlayerForm.LastSeed()==0,"Local seed zero");
        File.WriteAllText(seedRecord,"4294967295",System.Text.Encoding.ASCII);
        Check(PlayerForm.LastSeed()==uint.MaxValue,"Local seed upper bound");
        Check(PlayerForm.LastMatch()==null,"No fabricated actions for a seed-only game");
        var matchPath = Path.Combine(Path.GetDirectoryName(seedRecord), MatchRecord.FileName);
        var sampleMatch = MatchRecord.Begin(uint.MaxValue, 4, -4);
        sampleMatch.actions.Add(new MatchRecord.Decision { kind="pick", move=30, tier=1 });
        sampleMatch.turn=1;
        sampleMatch.actions.Add(new MatchRecord.Decision { kind="grant", grant=123, gold=3, turn=1, tier=1 });
        sampleMatch.Write(matchPath,true);
        sampleMatch.status="left";
        sampleMatch.Write(matchPath,true);
        var loaded=PlayerForm.LastMatch();
        Check(loaded.Json()==sampleMatch.Json() && loaded.engine==Pins.Engine && loaded.catalog==Pins.Catalog,"Match cache and version pins");
        string firstName=loaded.Export(home), secondName=loaded.Export(home);
        Check(firstName!=secondName && File.ReadAllText(Path.Combine(home,firstName))==sampleMatch.Json(),"Two independent local exports");
        File.WriteAllText(matchPath,sampleMatch.Json().Insert(1,"\"path\":\"private\","));
        bool rejected=false;
        try{PlayerForm.LastMatch();}catch(InvalidDataException){rejected=true;}
        Check(rejected,"Do not export modified caches with unrelated data");
        var local = Path.Combine(home,"cards.json");
        Check(PlayerForm.ResolveCatalog(" \"" + local + "\" ") == local,"Quoted paste");
        Check(PlayerForm.ResolveCatalog(home) == Path.Combine(home,"crates","taverngym","data","cards.json"),"Project drop");
        var direct=Path.Combine(home,"direct");
        Put(Path.Combine(direct,"cards.json"),"bad");
        Check(PlayerForm.ResolveCatalog(direct)==Path.Combine(direct,"cards.json"),"Data folder drop");
        Reject(delegate { Player.VerifyCatalog(PlayerForm.ResolveCatalog(direct)); },"Invalid dropped catalog");
        Reject(delegate { Player.VerifyCatalog(Path.Combine(home, "cards.json")); }, "Missing local catalog");
        Register(hostHome, Id, "0.7.0");
        Reject(delegate { Player.ReadHost(true); }, "Stale registration after offline copy removal");
        Check(!Directory.Exists(client), "Stale registration recreated the offline copy.");
        Directory.CreateDirectory(Player.State);
        backup = Path.Combine(Player.State, "previous-" + Pins.Previous + ".bak");

        Put(Path.Combine(hostHome, "app", "SoloStone.exe"), "host");
        Put(Path.Combine(hostHome, "app", ".solostone-app"), Id);
        Put(Path.Combine(client, ".solostone-client"), Id);
        Put(Path.Combine(client, "Hearthstone.exe"), "client");
        Put(Path.Combine(client, "Hearthstone_Data", "Managed", "Assembly-CSharp.dll"), "managed");
        Put(Path.Combine(client, "BepInEx", "core", "BepInEx.dll"), "framework");
        Put(Path.Combine(client, "BepInEx", "plugins", "SoloStone.Plugin.dll"), "fork");
        Register(hostHome, Id, "0.7.0");

        Player.Host host = Player.ReadHost(true);
        Check(host.Root == client && host.Id == Id &&
            host.Launcher == Path.Combine(hostHome, "app", "SoloStone.exe") &&
            host.Target == Path.Combine(client, "BepInEx", "plugins", "LocalLobby.dll"),
            "ReadHost resolved the wrong registered installation.");
        Check(!String.IsNullOrWhiteSpace(Player.Inspect()), "Inspect returned no status.");

        var slot = new Slot(host);
        slot.Restore();
        slot.Install(plugin);
        Installed(host);
        Check(!File.Exists(backup), "First installation unexpectedly backed up a file.");
        slot.Restore();
        Check(!File.Exists(host.Target) && !Player.Pending, "First installation was not removed.");

        Put(host.Target, "previous");
        slot.Install(plugin);
        Installed(host);
        Same(backup, "previous", "Replacement lost its backup.");
        slot.Restore();
        Restored(host);

        slot.Install(plugin);
        Installed(host);
        string record = File.ReadAllText(Player.Ticket);
        var reopened = new Slot(Player.ReadHost(false));
        Check(Player.Pending && File.ReadAllText(Player.Ticket) == record, "Recovery record did not survive reopening.");
        reopened.Restore();
        Restored(host);

        Put(host.Target, "unknown");
        Reject(delegate { Player.Inspect(); }, "Inspect with an unknown plugin");
        Reject(delegate { slot.Install(plugin); }, "Installation over an unknown plugin");
        Same(host.Target, "unknown", "Unknown plugin was overwritten.");
        Check(!Player.Pending && !File.Exists(backup), "Rejected installation created recovery artifacts.");

        Put(host.Target, "previous");
        slot.Install(plugin);
        Put(host.Target, "external target");
        Reject(delegate { reopened.Restore(); }, "Recovery over a changed target");
        Same(host.Target, "external target", "Recovery overwrote the externally changed target.");
        Same(backup, "previous", "Recovery damaged the valid backup after target rejection.");
        Check(Player.Pending, "Target rejection lost the recovery record.");
        File.Copy(plugin, host.Target, true);
        reopened.Restore();
        Restored(host);

        slot.Install(plugin);
        Put(backup, "external backup");
        Reject(delegate { reopened.Restore(); }, "Recovery from a changed backup");
        Same(backup, "external backup", "Externally changed backup was overwritten.");
        Installed(host);
        Put(backup, "previous");
        reopened.Restore();
        Restored(host);

        Remove(host.Target);
        slot.Install(plugin);
        Put(host.Target, "external first-install target");
        Reject(delegate { reopened.Restore(); }, "First-install recovery over a changed target");
        Same(host.Target, "external first-install target", "First-install recovery deleted or changed an external file.");
        Check(Player.Pending, "First-install rejection lost the recovery record.");
        File.Copy(plugin, host.Target, true);
        reopened.Restore();
        Check(!Player.Pending && !File.Exists(host.Target), "First-install recovery did not finish after correction.");

        Register(client, Id, "0.7.0");
        Reject(delegate { Player.ReadHost(false); }, "Mismatched registration root");
        Register(hostHome, "fedcba9876543210fedcba9876543210", "0.7.0");
        Reject(delegate { Player.ReadHost(false); }, "Mismatched registration identity");
        Register(hostHome, Id, "0.7.1");
        Reject(delegate { Player.ReadHost(true); }, "Unsupported release");
        Check(Player.ReadHost(false).Key == host.Key, "Recovery host verification improperly requires the old version.");
        Register(hostHome, Id, "0.7.0");
        Put(Path.Combine(hostHome, "app", "SoloStone.exe"), "changed host");
        Reject(delegate { Player.ReadHost(true); }, "Changed launcher");
        Put(Path.Combine(hostHome, "app", "SoloStone.exe"), "host");
        Check(Player.ReadHost(true).Key == host.Key && !Player.Pending, "Final fixture state was inconsistent.");
    }

    internal static int Main()
    {
        try
        {
            Run();
            Console.WriteLine("PASS: host registration and plugin slot recovery");
            return 0;
        }
        catch (Exception failure)
        {
            Console.Error.WriteLine("FAIL: " + failure);
            return 1;
        }
    }
}
