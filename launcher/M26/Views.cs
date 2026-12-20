using System;
using System.IO;
using System.Windows.Forms;
using System.Drawing;
using System.Globalization;
using System.Threading;
using System.Reflection;
class Views {
    static void Save(Form w,string path) {
        using(w) {
            w.TopLevel=false;
            w.Visible=true;
            w.CreateControl();
            w.PerformLayout();
            using(var img=new Bitmap(w.Width,w.Height)){
                w.DrawToBitmap(img,new Rectangle(Point.Empty,img.Size));img.Save(path);
            }
        }
    }
    [STAThread] static void Main(string[] args) {
        Thread.CurrentThread.CurrentUICulture=new CultureInfo(args[0]);
        Application.EnableVisualStyles();Application.SetCompatibleTextRenderingDefault(false);
        var form=typeof(Setup).GetNestedType("SetupForm",BindingFlags.NonPublic);
        typeof(Setup).GetField("root",BindingFlags.Static|BindingFlags.NonPublic).SetValue(null,@"%LOCALAPPDATA%\TavernPractice\M26.2");
        Save((Form)Activator.CreateInstance(form,true),Path.Combine(args[1],"setup-"+args[0]+".png"));
        Save(new PlayerForm(),Path.Combine(args[1],"player-"+args[0]+".png"));
    }
}
