"""Compile the gallery adapter and its real grant/cleanup methods against small UI doubles."""
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


DOUBLES = r"""
using System;
using UnityEngine;
namespace UnityEngine {
    class Object {
        public static UIBButton Instantiate(UIBButton source, Transform parent=null, bool world=false) {
            return source.Clone(parent);
        }
        public static void Destroy(GameObject go){ go.destroyed=true; }
    }
}
class GameObject {
    public bool activeSelf=true, destroyed;
    public int layer;
    public Collider[] hits=new Collider[0];
    public Renderer[] visuals=new Renderer[0];
    public void SetActive(bool active){ activeSelf=active; }
    public T[] GetComponentsInChildren<T>() {
        return (T[])(typeof(T)==typeof(Collider) ? (object)hits : visuals);
    }
}
class Transform {
    public GameObject gameObject=new GameObject();
    public Transform parent;
    public Vector3 position;
    public Quaternion rotation;
}
struct Quaternion {
    public static Quaternion Inverse(Quaternion a){return a;}
    public static Quaternion operator *(Quaternion a, Quaternion b){return a;}
}
struct Vector3 {
    public float x,y,z;
    public Vector3(float x,float y,float z){this.x=x;this.y=y;this.z=z;}
}
struct Rect {
    public float xMin,yMin,xMax,yMax;
    public static Rect zero {get{return new Rect();}}
    public Rect(float x,float y,float w,float h){xMin=x;yMin=y;xMax=x+w;yMax=y+h;}
}
struct Bounds {public Vector3 min,max;}
class Renderer {public bool enabled=true; public Bounds bounds;}
class Collider : Renderer {}
class Camera {
    public Vector3 WorldToScreenPoint(Vector3 p){return new Vector3(p.x-p.z,p.y+p.z,p.z);}
}
class Widget {
    public Transform transform=new Transform();
    public GameObject gameObject {get{return transform.gameObject;}}
}
class BnetBar {public Widget m_menuButton=new Widget(), m_currentTime=new Widget();}
enum UIEventType {RELEASE}
class UIBButton : Widget {
    public Widget m_ButtonText=new Widget();
    public string name, label;
    Action<int> listeners;
    public bool HasListeners {get{return listeners!=null;}}
    public UIBButton Clone(Transform owner) {
        // Inherit listeners deliberately so the test catches missing isolation.
        var copy=new UIBButton {listeners=listeners, name=name, label=label};
        copy.transform.parent=owner;
        copy.gameObject.activeSelf=gameObject.activeSelf;
        return copy;
    }
    public T[] GetComponentsInChildren<T>(bool inactive) {
        return (T[])(object)new[]{transform,m_ButtonText.transform};
    }
    public void SetText(string value){label=value;}
    public void ClearEventListeners(){listeners=null;}
    public bool AddEventListener(UIEventType type,Action<int> action){listeners+=action;return true;}
    public void Release(){if(gameObject.activeSelf && !gameObject.destroyed && listeners!=null)listeners(0);}
}
class Time {public static float unscaledTime=1;}
class Check : UnityEngine.Object {
    bool Table=true, galleryOpen=true, Pending, warpActive, opening, leaving, drafting, Done, fighting, applying, closing;
    int selectedDbid=42, matchRules=1, FreeCards=1, grants, clicks;
    float nextGrantAt;
    class Command {public string key; public int move,grant;}
    System.Collections.Generic.List<int> Rows(string key){return new System.Collections.Generic.List<int>();}
    bool CanAct(){return true;}
    void Fail(Exception e){throw e;}
    void Apply(Command command){Require(command.key=="grant" && command.grant==selectedDbid,"wrong command");grants++;}
"""

TEST = r"""
    static void Require(bool ok,string reason){if(!ok)throw new Exception(reason);}
    void Buttons() {
        var row=new UIBButton {label="settings"};
        var owner=new Transform();
        var bar=new BnetBar();
        bar.m_menuButton.gameObject.layer=7;
        int settings=0;
        row.AddEventListener(UIEventType.RELEASE,_=>settings++);
        grantTemplate=GalleryControl.Template(row,owner);
        Require(row!=grantTemplate && grantTemplate.transform.parent==owner && !grantTemplate.gameObject.activeSelf,"template");
        Require(!grantTemplate.HasListeners,"template retained settings listeners");
        grantTemplate.AddEventListener(UIEventType.RELEASE,_=>settings++); // Also exercise the live clone's own cleanup.
        for(int game=1;game<=2;game++){
            var button=grantButton=GalleryControl.Button(grantTemplate,bar,()=>{clicks++;TakeCard();});
            Require(button!=grantTemplate && button.transform.parent==null && button.label=="获取","detached button");
            Require(button.gameObject.layer==7 && button.m_ButtonText.gameObject.layer==7,"button layers");
            button.gameObject.SetActive(true);
            button.Release();
            Require(clicks==game && grants==game && settings==0,"one isolated release");
            TakeCard();
            Require(grants==game,"same-frame duplicate grant");
            selectedDbid++; Time.unscaledTime++;
            grantCamera=new Camera();grantReady=true;grantLabel="ready";
            ClearGrant();
            Require(grantButton==null && grantCamera==null && grantLabel==null && !grantReady,"stale session");
            Require(button.gameObject.destroyed && !button.gameObject.activeSelf && !grantTemplate.gameObject.destroyed,"cleanup");
            button.Release();
            Require(clicks==game && grants==game,"stale release");
        }
        var old=grantTemplate;
        DropGrantTemplate();
        row.Release();
        Require(old.gameObject.destroyed && grantTemplate==null && settings==1 && row.label=="settings" && clicks==2,"source row");
    }
    static Bounds Box(int x,int y,int z,int a,int b,int c){
        return new Bounds{min=new Vector3(x,y,z),max=new Vector3(a,b,c)};
    }
    static void Expect(Rect r,int left,int bottom,int right,int top){
        Require(r.xMin==left && r.yMin==bottom && r.xMax==right && r.yMax==top,"unexpected projected bounds");
    }
    static void Main(){
        new Check().Buttons();
        var camera=new Camera();
        var go=new GameObject();
        var huge=Box(-100,-100,-100,100,100,100);
        go.visuals=new[]{new Renderer{bounds=Box(10,30,1,15,35,3)},new Renderer{bounds=Box(22,12,2,24,45,6)},
                         new Renderer{bounds=huge,enabled=false}};
        go.hits=new[]{new Collider{bounds=Box(2,3,0,5,6,2)},new Collider{bounds=huge,enabled=false}};
        Expect(GalleryControl.Measure(null,go,true),0,0,0,0);
        Expect(GalleryControl.Measure(camera,go),7,14,22,51);
        Expect(GalleryControl.Measure(camera,go,true),0,3,5,8);
        go.hits[0].enabled=false;
        Expect(GalleryControl.Measure(camera,go,true),7,14,22,51);
        go.visuals=new Renderer[0];
        Expect(GalleryControl.Measure(camera,go,true),0,0,0,0);
    }
}
"""


def run(native):
    csc = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    control = (native / "GalleryControl.cs.in").read_text(encoding="utf-8-sig")
    rules = (native / "CustomRules.cs.in").read_text(encoding="utf-8-sig")
    grant = rules[rules.index("    UIBButton grantButton"):rules.index("    void GrantFrame()")]
    with TemporaryDirectory() as tmp:
        src, exe = Path(tmp) / "Check.cs", Path(tmp) / "Check.exe"
        src.write_text(DOUBLES + grant + TEST + control, encoding="utf-8-sig")
        subprocess.run([csc, "/nologo", "/nowarn:0649,0169", f"/out:{exe}", src], cwd=tmp, check=True)
        subprocess.run([exe], cwd=tmp, check=True, timeout=10)
    print("Gallery control OK: listener isolation, two sessions, screen bounds and disabled colliders.")


if __name__ == "__main__":
    run(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent)
