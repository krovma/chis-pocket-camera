using System;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Windows.Forms;

// The preview and writer share the same in-memory image, including the exact NOR roll bytes.
sealed class SavePreview : Form {
    readonly Color ink=Color.FromArgb(20,38,62), teal=Color.FromArgb(0,107,90), muted=Color.FromArgb(76,96,116);
    readonly ToolTip tips=new ToolTip();
    readonly Font bold;
    readonly int[] columns={20,103,203,305,388,472,824};

    void LabelAt(string text,int x,int y,int width,int height,Color color,bool strong,Color background) {
        var label=new Label {Text=text,Bounds=new Rectangle(x,y,width,height),Font=strong?bold:Font,
            TextAlign=ContentAlignment.MiddleLeft,UseMnemonic=false,AutoEllipsis=true,ForeColor=color,BackColor=background};
        Controls.Add(label);
        if(text.Length>0) tips.SetToolTip(label,text);
    }
    void Row(int y,string[] values,bool heading,bool shaded,bool bad) {
        Color bg=heading ? Color.FromArgb(228,240,238) : shaded ? Color.FromArgb(245,248,250) : Color.White;
        for(int j=0;j<values.Length;j++) {
            Color fg=bad ? Color.FromArgb(169,66,24) : j==0 ? teal : heading ? muted : ink;
            LabelAt(values[j],columns[j],y,columns[j+1]-columns[j],25,fg,heading || j==0,bg);
        }
    }
    public SavePreview(CameraImage image,bool exporting,string target) {
        Text=exporting ? Lang.ExtractSaves : Lang.Text("确认生成合卡ROM","Confirm 6-in-1 ROM");
        Font=new Font("Segoe UI",10f);
        bold=new Font(Font,FontStyle.Bold);
        AutoScaleDimensions=new SizeF(96,96);
        AutoScaleMode=AutoScaleMode.Dpi;
        StartPosition=FormStartPosition.CenterParent;
        FormBorderStyle=FormBorderStyle.FixedDialog;
        ShowInTaskbar=false;
        MinimizeBox=MaximizeBox=false;
        BackColor=Color.White;
        ClientSize=new Size(844,565);
        LabelAt(Lang.Text("存档槽","Save slots"),20,4,804,32,ink,true,Color.White);
        Row(36,new[] {Lang.Text("槽位","Slot"),Lang.Text("ROM 地址","Offset"),Lang.Text("状态","Status"),
            Lang.Text("照片数","Photos"),"CRC-16",exporting?Lang.Text("提取文件","Output file"):Lang.Text("来源文件","Source file")},true,false,false);
        int y=61,i=0;
        foreach(string[] row in image.Summary(exporting)) {
            if(++i==CameraImage.Slots.Length) {
                LabelAt(Lang.Text("PHOTO!  ·  NOR 备份","PHOTO!  ·  NOR backups"),
                    20,y,804,34,teal,true,Color.White);
                y+=34;
            }
            Row(y,row,false,i%2==0,i<CameraImage.Slots.Length && image.BadCrc(i));
            y+=25;
        }
        LabelAt((exporting?Lang.Text("提取到：","Extract to: "):Lang.Text("保存为：","Save as: "))+target,20,y+4,804,25,ink,false,Color.White);
        string detail=exporting ? Lang.Text("来源：{0}","Source: {0}",Path.GetFileName(image.DumpPath)) :
            image.Occupancy();
        if(exporting && Enumerable.Range(1,CameraImage.Slots.Length-1).Any(image.BadCrc))
            detail=Lang.Text("CRC 错误的槽位单独保存为 .bad-crc.sav。","Slots with CRC errors are saved as .bad-crc.sav files.");
        LabelAt(detail,20,508,530,46,muted,false,Color.White);
        var cancel=new Button {Text=Lang.Text("取消","Cancel"),DialogResult=DialogResult.Cancel,
            Bounds=new Rectangle(558,513,110,36),FlatStyle=FlatStyle.Flat,BackColor=Color.FromArgb(237,243,246),ForeColor=ink};
        var ok=new Button {Text=exporting?Lang.Text("提取存档","Extract saves"):Lang.CreateRom,
            DialogResult=DialogResult.OK,Bounds=new Rectangle(680,513,144,36),BackColor=teal,ForeColor=Color.White,FlatStyle=FlatStyle.Flat};
        cancel.FlatAppearance.BorderSize=ok.FlatAppearance.BorderSize=0;
        Controls.Add(cancel);
        Controls.Add(ok);
        CancelButton=cancel;
        AcceptButton=ok;
    }
    protected override void Dispose(bool disposing) {
        if(disposing) { tips.Dispose(); bold.Dispose(); }
        base.Dispose(disposing);
    }
}
