using System;
using System.IO;
using System.Drawing;
using System.Windows.Forms;
class FormCheck {
    [STAThread]
    static int Main(string[] args) {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        string missing=Path.Combine(args[0],"missing","cards.json");
        using(var view=new LauncherWindow(missing)) {
            if(view.Ready||!view.Hint.Contains("先选择"))return 2;
            string notice=LauncherWindow.SourceDetails;
            if(!notice.Contains("MCG-NJU/AutoTavern")||!notice.Contains("不下载")||
                !notice.Contains(Launcher.TableName)||!notice.Contains(Launcher.CatalogHash)||
                !notice.Contains(Launcher.Revision)||notice.Contains("://"))return 6;
            view.Pick(args[2],true);
            if(view.Ready||!view.Hint.Contains("不匹配"))return 3;
            view.Pick(args[1],true);
            if(!view.Ready||!view.Hint.Contains("已验证"))return 4;
            view.Pick(@"\\invalid.invalid\share\cards.json",true);
            if(view.Ready||!view.Hint.Contains("本机"))return 7;
            view.Pick(missing,true);
            if(view.Ready||!view.Hint.Contains("已有"))return 8;
        }
        using(var view=new LauncherWindow(args[1])) {
            if(!view.Ready||!view.Hint.Contains("点击"))return 5;
            view.TopLevel=false;
            view.Visible=true;
            view.CreateControl();
            view.PerformLayout();
            using(var img=new Bitmap(view.Width,view.Height)) {
                view.DrawToBitmap(img,new Rectangle(Point.Empty,img.Size));
                img.Save(Path.Combine(args[0],"form-test.png"));
            }
            Console.WriteLine("Catalog notice, local-only input, selection and reset passed.");
        }
        return 0;
    }
}
