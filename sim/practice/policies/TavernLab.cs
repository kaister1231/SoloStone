using System;
using System.Collections.Generic;
using System.Drawing;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Windows.Forms;
using System.Threading.Tasks;
using System.Globalization;
using System.Text;

class TavernLab : Form {
    static string Root=AppDomain.CurrentDomain.BaseDirectory;
    static string[] presets={"separate","base","warp","offset","time","trinkets","gifts","wild","plain"};
    static string[] titles={"时空扭曲酒馆 ＋ 黑暗之赐","饰品 ＋ 黑暗之赐","饰品 ＋ 时空扭曲酒馆 ＋ 黑暗之赐","错峰组合 · 饰品 5/8，时空 6/9，黑暗之赐","时空扭曲酒馆","饰品","黑暗之赐","实验组合 · 任务、伙伴、时空、饰品、黑暗之赐","关闭常规赛季事件"};
    static string[] groups={"七个基础对手","七个强化对手"};
    static int[][] modes={new int[]{0,15,31,47},new int[]{175,201,205,111}};
    static string[][] labels={new string[]{"基础策略","优化招募","优化招募 ＋ 第 7 回合起优先用赐福","优化招募 ＋ 尽早用赐福"},new string[]{"基础策略","优化招募 ＋ 第 7 回合起优先用赐福","优化招募 ＋ 第 5 回合起优先用赐福","优化招募 ＋ 尽早用赐福"}};
    static string outdir=Path.Combine(Root,"results");
    ComboBox season=new ComboBox(),group=new ComboBox(),count=new ComboBox();
    NumericUpDown seed=new NumericUpDown();
    Label status=new Label(),note=new Label(),actual=new Label();
    Button run=new Button();
    ListView scores=new ListView();
    bool busy;
    public TavernLab(){
        Text="战棋 AI 实验室   |   本地研究版";
        AutoScaleMode=AutoScaleMode.None;
        ClientSize=new Size(926,610);StartPosition=FormStartPosition.CenterScreen;MaximizeBox=false;
        FormBorderStyle=FormBorderStyle.FixedSingle;
        Font=new Font("Microsoft YaHei UI",10,FontStyle.Regular,GraphicsUnit.Point);
        BackColor=Color.FromArgb(242,246,248);ForeColor=Color.FromArgb(29,48,62);
        Add(new Label(),"战棋 AI 实验室",28,18,500,42).Font=new Font(Font.FontFamily,19,FontStyle.Bold);
        Add(new Label(),"TavernGym 37.0.2    /    离线模拟",626,27,280,30);
        Add(new Label(),"比较同一组随机种子下四种策略的名次。每局八个座位均由电脑控制，每次测试轮换受测座位。",30,68,874,30);
        Add(new Label(),"全场玩法",30,114,350,27);
        Add(new Label(),"对手强度",483,114,155,27);
        Add(new Label(),"每种策略局数",663,114,130,27);
        Add(new Label(),"起始种子",796,114,110,27);
        SelectBox(season,titles,30,435,0);SelectBox(group,groups,483,165,0);
        SelectBox(count,new string[]{"32","128","512","1024"},663,117,1);
        Add(seed,"",796,142,100,32);seed.Maximum=100000000;seed.Value=10000;
        Add(note,"",30,184,870,51);
        Add(run,"运行对照实验",30,235,184,40);run.BackColor=Color.FromArgb(16,104,95);run.ForeColor=Color.White;run.FlatStyle=FlatStyle.Flat;
        var folder=Add(new Button(),"打开数据目录",228,235,160,40);
        folder.Click+=(s,e)=>Process.Start("explorer.exe","\""+outdir+"\"");
        Add(status,"选择玩法后点击运行。",408,245,500,31);
        Add(scores,"",30,295,866,175);scores.View=View.Details;scores.FullRowSelect=true;scores.GridLines=true;
        scores.HeaderStyle=ColumnHeaderStyle.Nonclickable;
        foreach(var c in new[]{"受测座位的策略","平均名次 ↓","前四率","第一率","场均使用赐福","场均回合"})
            scores.Columns.Add(c,c.StartsWith("受测")?325:c.StartsWith("场均使用")?128:98);
        Add(actual,"",30,480,870,51);
        Add(new Label(),"名次越小越好。每次运行会保存 CSV。赐福指黑暗之赐按钮，关闭全场事件仍可能遇到英雄专属效果。\n这里使用旧版模拟规则，未连接游戏客户端。结果用于比较机器人策略，无法代表正式服胜率。",30,539,880,62);
        season.SelectedIndexChanged+=Clear;group.SelectedIndexChanged+=Clear;count.SelectedIndexChanged+=Clear;seed.ValueChanged+=Clear;Clear(null,null);
        run.Click+=(s,e)=>Start();
        FormClosing+=(s,e)=>{if(busy){e.Cancel=true;status.Text="正在计算，请在完成后关闭。";}};
    }
    T Add<T>(T c,string text,int x,int y,int w,int h) where T:Control {
        c.SetBounds(x,y,w,h);c.Text=text;Controls.Add(c);return c;
    }
    void SelectBox(ComboBox c,string[] values,int x,int w,int index){
        Add(c,"",x,142,w,34);c.DropDownStyle=ComboBoxStyle.DropDownList;c.Items.AddRange(values);c.SelectedIndex=index;
    }
    void Clear(object s,EventArgs ev){
        scores.Items.Clear();status.Text="选择玩法后点击运行。";actual.Text="";
        note.Text=new[]{"第 6、9 回合进时空扭曲酒馆，保留黑暗之赐。关闭常规饰品。","原模拟器默认。第 6、9 回合选饰品，第 3 回合起可用黑暗之赐。","第 6、9 回合同时开放饰品与时空扭曲酒馆。","提前一轮选饰品，分开处理两类选择。","第 6、9 回合进时空扭曲酒馆。黑暗之赐按钮关闭。","第 6、9 回合选饰品。黑暗之赐按钮关闭。","第 3 回合起可用黑暗之赐，每局每人最多三次。","附带伙伴与第 4 回合任务。英雄池也会变化，仅用于实验。","关闭常规饰品、时空扭曲酒馆与黑暗之赐按钮。"}[season.SelectedIndex];
        if(new[]{4,5,8}.Contains(season.SelectedIndex))note.Text+="\n赐福关闭时，只改变使用时机的策略将得到相同结果。";
    }
    static List<string[]> Batch(int si,int gi,int n,int start){
        var file=Path.Combine(Root,"presets",presets[si]+".json");
        var cmd=new ProcessStartInfo(Path.Combine(Root,"policy_probe.exe"),"\""+file+"\" "+start+" "+n+" "+string.Join(",",modes[gi])){
            WorkingDirectory=Root,CreateNoWindow=true,UseShellExecute=false,RedirectStandardOutput=true,RedirectStandardError=true
        };
        using(var p=Process.Start(cmd)){
            var err=p.StandardError.ReadToEndAsync();string csv=p.StandardOutput.ReadToEnd();p.WaitForExit();
            if(p.ExitCode!=0)throw new Exception("模拟异常 "+err.Result.Substring(0,Math.Min(180,err.Result.Length)));
            var data=csv.Split(new char[]{'\n','\r'},StringSplitOptions.RemoveEmptyEntries).Skip(1).Select(s=>s.Split(',')).ToList();
            if(data.Count!=n*4 || data.Any(r=>r.Length!=26))throw new Exception("结果条数或字段异常");
            foreach(int id in modes[gi])if(data.Count(r=>r[2]==id.ToString())!=n)throw new Exception("分组不完整");
            string name=DateTime.Now.ToString("yyyyMMdd-HHmmss-fff")+"-"+presets[si]+"-"+gi+"-"+start+".csv";
            File.WriteAllText(Path.Combine(outdir,name),csv,new UTF8Encoding(true));
            return data;
        }
    }
    async void Start(){
        busy=true;foreach(Control c in new Control[]{season,group,count,seed,run})c.Enabled=false;
        int si=season.SelectedIndex,gi=group.SelectedIndex,n=int.Parse(count.Text),start=(int)seed.Value;
        scores.Items.Clear();actual.Text="";status.Text="正在计算 "+n*4+" 局…";
        try{
            var rows=await Task.Run(()=>Batch(si,gi,n,start));
            for(int i=0;i<4;i++){
                var r=rows.Where(x=>x[2]==modes[gi][i].ToString()).ToArray();
                scores.Items.Add(new ListViewItem(new[]{labels[gi][i],r.Average(x=>int.Parse(x[3])).ToString("F2"),
                    (r.Count(x=>int.Parse(x[3])<=4)*100.0/n).ToString("F1")+"%",(r.Count(x=>x[3]=="1")*100.0/n).ToString("F1")+"%",
                    r.Average(x=>int.Parse(x[18])).ToString("F2"),r.Average(x=>int.Parse(x[4])).ToString("F1")}));
            }
            status.Text="完成 "+rows.Count+" 局，原始数据已保存。";
            actual.Text=String.Format("触发局数（含英雄效果）　饰品 {0}　时空 {1}　黑暗之赐 {2}　任务（第 4 回合） {3}　伙伴 {4}\n达到回合上限 {5} 局　战斗截断 {6} 次　基础动作回退 {7} 次",rows.Count(x=>x[22]!="0"),rows.Count(x=>x[23]!="0"),rows.Count(x=>x[19]!="0"),rows.Count(x=>x[9]!="0"),rows.Count(x=>x[13]=="true"),rows.Count(x=>x[17]=="true"),rows.Sum(x=>int.Parse(x[16])),rows.Sum(x=>int.Parse(x[6])));
        }catch(Exception ex){status.Text="测试未完成";actual.Text=ex.Message;}
        finally{busy=false;foreach(Control c in new Control[]{season,group,count,seed,run})c.Enabled=true;}
    }
    [STAThread] static int Main(string[] args){
        Application.EnableVisualStyles();Directory.CreateDirectory(outdir);
        if(args.Length==1&&args[0]=="--verify"){
            using(var form=new TavernLab()){
                for(int i=0;i<presets.Length;i++){
                    form.season.SelectedIndex=i;form.group.SelectedIndex=i%2;form.count.SelectedIndex=0;
                    form.ShowInTaskbar=false;form.Opacity=0;form.Show();form.Start();
                    while(form.busy){Application.DoEvents();System.Threading.Thread.Sleep(15);}
                    if(form.scores.Items.Count!=4)return 2;
                }
            }
            return 0;
        }
        Application.Run(new TavernLab());return 0;
    }
}
