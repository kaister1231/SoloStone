"""Host boundaries and offline UI lifecycles, without launching a game."""
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from check_boundary import HERE, check_data_root, host_inventory, source_check


class HostBoundary(unittest.TestCase):
    def setUp(self):
        self.build = (HERE / "build.ps1").read_text(encoding="utf-8-sig")
        self.player = (HERE / "play_local.py").read_text(encoding="utf-8")
        self.sources = {p.name: p.read_text(encoding="utf-8-sig") for p in HERE.glob("*.cs.in")}

    def check(self):
        return host_inventory(self.sources, self.build, self.player)

    def test_remaining_edges(self):
        report = source_check()
        self.assertEqual(len(report["types"]), 2)
        self.assertEqual(len(report["plugins"]), 2)
        self.assertEqual(report["engine_symbols"], 11)

    def test_preview_cannot_share_stable_profile(self):
        for name, old, new in [
            ("MatchRecord.cs.in", "TavernStandalone-S15-Preview", "TavernStandalone"),
            ("MatchRecord.cs.in", '"TavernStandalone"', '"Changed"'),
            ("Players.cs.in", "MatchRecord.DataRoot", '"TavernStandalone"'),
        ]:
            sources = self.sources.copy()
            sources[name] = sources[name].replace(old, new)
            with self.subTest(name=name, old=old), self.assertRaises(ValueError):
                check_data_root(sources)

    def test_reflection_regressions(self):
        for text in ('TypeByName("NativeHelpUI")', 'TypeByName("NativeFuture")', 'NativeCollectionStatus.BarVisible()',
                     'NativeHomeUI.DisableMode()', 'TypeByName(name)', "LegacyHost.Measure(go)"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.sources["GalleryControl.cs.in"] = text
                self.check()

    def test_lobby_includes_no_adapter(self):
        source = self.sources["LocalLobby.cs.in"]
        for token in ("LegacyHost.Active", "SOLOSTONE_LOBBY_SEED", '[BepInPlugin("other")]'):
            with self.subTest(token=token), self.assertRaises(ValueError):
                self.sources["LocalLobby.cs.in"] = source + token
                self.check()

    @unittest.skipUnless(os.name == "nt", "uses desktop C# compiler")
    def test_missing_or_inactive_host_cannot_open_a_table(self):
        source = self.sources["LocalLobby.cs.in"]
        body = source[source.index("    static Func<bool> isOffline"):source.index("    static partial void ReadLegacySetting")]
        self.run_cases("""using System;
class Gate {
    static bool enabledHere;
    // lifecycle
    static int Main(){
        enabledHere=true;
        if(Offline() || !ProfileBusy())return 1;
        bool live=false;
        isOffline=delegate{return live;};
        profileBusy=delegate{return false;};
        if(Offline())return 2;
        live=true;
        if(!Offline() || ProfileBusy())return 3;
        enabledHere=false;
        return Offline()?4:0;
    }
}
""", body)

    @unittest.skipUnless(os.name == "nt", "uses desktop C# compiler")
    def test_export_row(self):
        rules = self.sources["CustomRules.cs.in"]
        body = rules[rules.index("    GameMenu exportOwner;"):rules.index("    static void LobbyGear(")]
        self.run_cases("""using System;
using System.Collections.Generic;
class UIBButton {
    public Action<object> click;
    public string text;
    public void SetText(string s){text=s;}
}
class GameMenu {
    public UIBButton CreateMenuButton(string id,string text,Action<object> click){
        return new UIBButton{click=click,text=text};
    }
}
class Test {
    static Test host;
    static bool offline=true;
    bool sent,sessionOpen,leaving,ruleMenu;
    int chosenRules=0,turn=1,count;
    Test matchRecord;
    GameMenu ownerMenu;
    UIBButton rulesEntry;
    List<UIBButton> ruleButtons=new List<UIBButton>{new UIBButton()};
    void ToDesktop(){if(++count==1)throw new Exception();}
    void Warn(string message){}
    static bool Offline(){return offline;}
    bool CanOpenRules(){return offline && !sessionOpen;}
    void BindRules(GameMenu menu){ownerMenu=menu;rulesEntry=new UIBButton();}
    // lifecycle
    static int Main(){
        host=new Test{sessionOpen=true,sent=true};
        var menu=new GameMenu();
        var rows=new List<UIBButton>();
        SettingsRows(menu,rows);
        if(rows.Count!=0)return 1;
        host.matchRecord=host;
        SettingsRows(menu,rows);SettingsRows(menu,rows);
        if(rows.Count!=1 || rows[0].text!="导出本局记录")return 2;
        rows[0].click(null);
        if(!rows[0].text.Contains("重试"))return 3;
        rows[0].click(null);
        if(host.count!=2 || rows[0].text!="已导出到桌面")return 4;
        offline=false;rows[0].click(null);rows.Clear();SettingsRows(menu,rows);
        if(host.count!=2 || rows.Count!=0)return 5;
        offline=true;host.leaving=true;SettingsRows(menu,rows);
        if(rows.Count!=0)return 6;
        host.sessionOpen=false;host.leaving=false;SettingsRows(new GameMenu(),rows);
        if(rows.Count!=2 || rows[1].text!="导出上局记录")return 7;
        host.ruleMenu=true;SettingsRows(host.ownerMenu,rows);
        return rows.Count==1 && rows[0]==host.ruleButtons[0]?0:8;
    }
}
""", body)

    def test_compile_does_not_require_the_host(self):
        self.build = self.build.replace("$LocalSession -and ", "")
        with self.assertRaises(ValueError):
            self.check()

    @unittest.skipUnless(os.name == "nt", "uses desktop C# compiler")
    def test_lobby_bar(self):
        rules = self.sources["CustomRules.cs.in"]
        body = rules[rules.index("    static void LobbyGear("):rules.index("    static bool WalletAmount(")]
        session = self.sources["LobbySession.cs.in"]
        self.assertRegex(session, r"void LateUpdate\(\)\s*\{\s*UpdateLobbyBar\(\);")
        self.assertRegex(session, r"void OnDestroy\(\)\s*\{\s*ReleaseLobbyBar\(false\);")
        self.run_cases(BAR_CASES, body)

    @unittest.skipUnless(os.name == "nt", "uses desktop C# compiler")
    def test_local_home(self):
        source = self.sources["LocalLobby.cs.in"]
        handlers = source
        for hook in ('BindPointer(h,"OnButtonMouseOver","HomeOver")',
                     'BindPointer(h,"OnButtonMouseOut","HomeOut")',
                     'Hook(h,typeof(BoxScrollButton),"TriggerOver","ScrollOver")',
                     'Hook(h,typeof(BoxScrollButton),"TriggerOut","ScrollOut")',
                     'Hook(h,typeof(Box),"Start","CaptureHome")',
                     'Need(typeof(Box),"UpdateUIEvents")', 'Need(typeof(LocalLobby),"HomeEventsReady")'):
            self.assertIn(hook, handlers)
        self.assertIn("HomeFrame();", self.sources["LobbySession.cs.in"])
        self.assertIn("ClearHome();", self.sources["LobbySession.cs.in"])
        body = source[source.index("    static bool LeaveNativeLabel("):source.index("    static bool NoBadges(")]
        body += source[source.index("    static void LeftButton("):source.index("    void OnGUI()")]
        body += source[source.index("    static void Released("):source.index("    static bool Open(")]
        self.run_cases(HOME_CASES, body)

    def run_cases(self, template, body):
        csc = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
        with TemporaryDirectory() as temp:
            src, exe = Path(temp) / "Ui.cs", Path(temp) / "Ui.exe"
            src.write_text(template.replace("// lifecycle", body), encoding="utf-8-sig")
            subprocess.run([csc, "/nologo", f"/out:{exe}", src], cwd=temp, check=True)
            subprocess.run([exe], cwd=temp, check=True, timeout=10)

    def test_local_session_still_needs_the_host(self):
        self.build = self.build.replace("--validate-build", "")
        with self.assertRaises(ValueError):
            self.check()

    def test_missing_offline_marker(self):
        self.player = self.player.replace(".solostone-client", "")
        with self.assertRaises(ValueError):
            self.check()


HOME_CASES = r"""
using System;
using System.Collections.Generic;
class SceneMgr {
    public enum Mode { HUB, GAMEPLAY }
    public Mode mode;
    public bool moving;
    public static SceneMgr current=new SceneMgr();
    public static bool IsInitialized(){return current!=null;}
    public static SceneMgr Get(){return current;}
    public Mode GetMode(){return mode;}
    public bool IsTransitionNowOrPending(){return moving;}
}
struct Vector3 { public float y; }
class Transform { public Vector3 localPosition; }
class Mesh {public Transform transform=new Transform(); public float Width=5;}
class GameObject {public bool activeSelf;public void SetActive(bool value){activeSelf=value;}}
class TooltipZone {
    internal string title,content;
    public void ShowBoxTooltip(string t,string c){title=t;content=c;}
    public void HideTooltip(){title=content=null;}
}
class PegUIElement {
    public TooltipZone zone=new TooltipZone();
    public T GetComponent<T>(){return (T)(object)zone;}
}
enum UIEventType {PRESS, RELEASE, ROLLOVER, ROLLOUT}
class UIEvent {
    PegUIElement item;
    public UIEvent(PegUIElement o){item=o;}
    public PegUIElement GetElement(){return item;}
}
class BoxMenuButton : PegUIElement {
    public GameObject gameObject=new GameObject();
    public Mesh m_TextMesh=new Mesh();
    public string title="original";
    public HashSet<UIEventType> events=new HashSet<UIEventType>();
    public List<Action<UIEvent>> actions=new List<Action<UIEvent>>();
    public void RemoveEventListener(UIEventType t,Action<UIEvent> cb){actions.Remove(cb);}
    public bool AddEventListener(UIEventType t,Action<UIEvent> cb){actions.Add(cb);return true;}
    public void SetText(string t){title=t;}
    public string GetText(){return title;}
    public void SetEnabled(UIEventType t,bool active){if(active)events.Add(t);else events.Remove(t);}
    public bool IsEnabled(UIEventType t){return events.Contains(t);}
}
class BoxScrollButton : BoxMenuButton {}
class Box {
    public BoxMenuButton m_BattleGroundsButton=new BoxScrollButton();
    public bool ready=true;
    public int updates;
    public static Box current=new Box();
    public static Box Get(){return current;}
    public bool IsInStateWithButtons(){return ready;}
    public void SetBoxButtonInteractions(bool value,BoxMenuButton target,bool fx){
        if(!value || target!=m_BattleGroundsButton)throw new Exception("unrelated button");
        updates++;
    }
}
class Lobby {
    class Log {public void LogInfo(string s){}}
    Log Logger=new Log();
    static Lobby host=new Lobby();
    static BoxMenuButton bound;
    static bool enabledHere=true,requested,hover,clicked,down,offline;
    static bool Offline(){return enabledHere && offline;}
    // lifecycle
    static void Require(bool value,string test){if(!value)throw new Exception(test);}
    static void Main(){
        var scene=SceneMgr.current;
        var box=Box.Get();
        var first=(BoxScrollButton)box.m_BattleGroundsButton;
        var hit=new UIEvent(first);
        var other=new BoxScrollButton();
        first.m_TextMesh.transform.localPosition=new Vector3{y=7};
        HomeFrame();
        Require(first.title=="original" && HomeOver(box,hit) && Press() && !clicked,"inactive");
        offline=true;scene.moving=true;HomeFrame();
        scene.moving=false;scene.mode=SceneMgr.Mode.GAMEPLAY;HomeFrame();
        scene.mode=SceneMgr.Mode.HUB;requested=true;HomeFrame();
        Require(first.actions.Count==0 && box.updates==0 && ScrollOver(first),"nonlocal scene");
        requested=false;CaptureHome(box);
        first.m_TextMesh.transform.localPosition=new Vector3{y=9};
        first.m_TextMesh.Width=2;
        first.title="long alternate caption";
        HomeEventsReady(box);HomeFrame();HomeFrame();
        Require(first.title=="酒馆战棋" && first.m_TextMesh.Width==5 &&
                first.m_TextMesh.transform.localPosition.y==7 && box.updates==1,"caption and idle");
        Require(first.gameObject.activeSelf && first.events.Count==4 && first.actions.Count==1,"input");
        Require(HomeOver(box,null) && ScrollOver(other) && HomeOut(box,new UIEvent(other)) &&
                HomeOver(new Box(),hit) && other.zone.title==null && !hover,"nonlocal route");
        Require(!HomeOver(box,hit) && hover && first.zone.content=="本地模拟对局","desktop over");
        down=true;
        Require(!HomeOut(box,hit) && !hover && !down && first.zone.title==null,"desktop out");
        Require(!ScrollOver(first) && first.zone.title==first.title && !ScrollOut(first) && !hover,"scroll");
        first.events.Clear();first.actions.Clear();first.title="changed";HomeFrame();
        Require(first.events.Count==4 && first.actions.Count==1 && first.title==HomeTitle,"re-enable");
        first.actions.Clear();HomeEventsReady(box);HomeFrame();HomeEventsReady(box);HomeFrame();
        Require(first.actions.Count==1,"listener recovery");
        var retired=first.actions[0];
        retired(hit);Require(clicked && !Press(),"local release");
        clicked=false;
        ScrollOver(first);
        var next=(BoxScrollButton)(box.m_BattleGroundsButton=new BoxScrollButton());
        HomeFrame();retired(hit);
        Require(!clicked && !hover && first.actions.Count==0 && first.zone.title==null &&
                next.actions.Count==1 && next.title==HomeTitle && ScrollOver(first),"rebind");
        box.ready=false;HomeFrame();
        Require(next.actions.Count==0 && ScrollOver(next),"hidden drawer");
        box.ready=true;HomeFrame();offline=false;HomeFrame();
        Require(next.actions.Count==0 && bound==null && ScrollOver(next),"deactivation");
    }
}
"""

BAR_CASES = r"""
using System;
using System.Reflection;
class SceneMgr {
    public enum Mode { INVALID, BACON, GAMEPLAY, HUB, COLLECTIONMANAGER }
    public static SceneMgr current;
    public static bool IsInitialized(){ return current!=null; }
    public static SceneMgr Get(){ return current; }
    public Mode mode=Mode.BACON;
    public bool moving;
    public Mode GetMode(){ return mode; }
    public bool IsTransitioning(){ return moving; }
}
class BnetBar {
    public static BnetBar current;
    public static BnetBar Get(){ return current; }
    public bool m_isLoggedIn=false, active, fail;
    public int toggles, refreshes;
    public void ToggleActive(bool value){
        if(m_isLoggedIn!=value)throw new Exception("layout state out of order");
        active=value;toggles++;
    }
    public void RefreshCurrency(){
        refreshes++;
        if(fail)throw new Exception("bad widget");
    }
}
class Lobby {
    static bool requested,enabledHere,offline;
    static bool Offline(){return enabledHere && offline;}
    static class Logger {public static int warnings; public static void LogWarning(string text){ warnings++; }}
    // lifecycle
    static void Require(bool ok,string message){if(!ok)throw new Exception(message);}
    static void Main(){
        layoutFlag=typeof(BnetBar).GetField("m_isLoggedIn");
        var lobby=new Lobby();
        var scene=SceneMgr.current=new SceneMgr();
        var first=BnetBar.current=new BnetBar();
        enabledHere=true;
        offline=true;lobby.UpdateLobbyBar();
        requested=true;offline=false;lobby.UpdateLobbyBar();
        offline=true;scene.moving=true;lobby.UpdateLobbyBar();
        Require(first.toggles==0,"wrong scene, offline state or transition");
        scene.moving=false;BnetBar.current=null;lobby.UpdateLobbyBar();
        BnetBar.current=first;lobby.UpdateLobbyBar();lobby.UpdateLobbyBar();
        Require(first.active && first.toggles==1 && first.refreshes==1,"late bar or repeated activation");
        var next=BnetBar.current=new BnetBar();
        lobby.UpdateLobbyBar();
        Require(!first.active && !first.m_isLoggedIn && next.active,"replaced bar");
        scene.moving=true;lobby.UpdateLobbyBar();
        Require(!next.active && !next.m_isLoggedIn,"transition cleanup");
        scene.moving=false;next.fail=true;lobby.UpdateLobbyBar();lobby.UpdateLobbyBar();
        Require(!next.active && !next.m_isLoggedIn && Logger.warnings==1 && next.refreshes==2,"failure rollback or retry");
        requested=false;lobby.UpdateLobbyBar();
        requested=true;next.fail=false;lobby.UpdateLobbyBar();
        scene.mode=SceneMgr.Mode.GAMEPLAY;lobby.UpdateLobbyBar();
        Require(next.active && next.m_isLoggedIn && lobby.lobbyBar==null,"direct handoff");
        scene.mode=SceneMgr.Mode.BACON;lobby.UpdateLobbyBar();lobby.ReleaseLobbyBar(false);
        Require(next.active && next.toggles==5,"bar owned by another scene");
        BnetBar.current=first;lobby.UpdateLobbyBar();offline=false;lobby.UpdateLobbyBar();
        Require(!first.active && !first.m_isLoggedIn,"offline disabled");
        offline=true;lobby.UpdateLobbyBar();lobby.ReleaseLobbyBar(false);
        Require(!first.active && !first.m_isLoggedIn,"destroy cleanup");
    }
}
"""

if __name__ == "__main__":
    unittest.main()
