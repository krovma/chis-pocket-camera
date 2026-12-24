using System;
using System.Collections.Generic;
using System.IO;
using System.Drawing;
using System.Globalization;
using System.Linq;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using System.Security.Cryptography;
using System.Text.RegularExpressions;

[assembly: System.Reflection.AssemblyTitle(Lang.AppName)]
[assembly: System.Reflection.AssemblyProduct(Lang.AppName)]

static class Lang {
    public const string AppName = "ChisCameraMerge";
    public static bool Chinese {
        get { return CultureInfo.CurrentUICulture.TwoLetterISOLanguageName=="zh"; }
        set {
            CultureInfo culture=CultureInfo.GetCultureInfo(value?"zh-CN":"en-US");
            Thread.CurrentThread.CurrentUICulture=culture;
            Thread.CurrentThread.CurrentCulture=culture;
        }
    }
    public static string Text(string zh, string en, params object[] args) {
        string format=Chinese ? zh : en;
        return args.Length==0 ? format : String.Format(format,args);
    }
    public static string CreateRom { get { return Text("生成合卡ROM","Create 6-in-1 ROM"); } }
    public static string ExtractSaves { get { return Text("从合卡提取存档","Extract saves from ROM"); } }
    public static string SaveHint {
        get { return Text("每存档128KiB，PHOTO!需使用FlashGBX导出的1MiB存档",
            "128 KiB per save. PHOTO! needs a 1 MiB FlashGBX export."); }
    }
    public static string Error(Exception ex) {
        if(ex is DirectoryNotFoundException)
            return Text("找不到指定的文件夹。","The specified folder does not exist.");
        if(ex is FileNotFoundException)
            return Text("找不到所选文件。","The selected file was not found.");
        if(ex is UnauthorizedAccessException || ex is System.Security.SecurityException)
            return Text("没有权限访问所选文件或文件夹。","Access to the selected file or folder was denied.");
        if(ex is PathTooLongException)
            return Text("文件路径过长。","The file path is too long.");
        if(ex is ArgumentException || ex is NotSupportedException)
            return Text("文件路径无效。","The selected path is invalid.");
        return ex.Message;
    }
}

sealed class InputError : IOException {
    public readonly string Status;
    public InputError(string status, string message) : base(message) { Status=status; }
}

static class ImageFile {
    const int MiB=CameraImage.MiB, SaveSize=CameraImage.SaveSize;
    public static readonly string[] Titles = {
        "CHIS MENU", "PHOTO!", "POCKET CAMERA", "GAME BOY CAMERA",
        "GBCAM GOLD", "HELLO KITTY", "DEBAGAME PROTO"
    };
    public static readonly string[] Names = {
        "menu.gb", "photo.gbc", "PocketCamera_JP_rev1_SGB.gb",
        "Game Boy Camera (USA, Europe) (SGB Enhanced).gb",
        "Game Boy Camera Gold (USA) (SGB Enhanced).gb",
        "Hello Kitty - Pocket Camera (Japan) (Proto) (SGB Enhanced).gb",
        "Pocket Camera - Debug Game Tester - Second Impact (Japan) (Test Program) (v10.24) (SGB Enhanced).gb"
    };
    // Filename keywords identify the ROM assigned to each multicart partition.
    static readonly string[] NameKeywords = {
        "menu",    // Partition 00: menu ROM.
        "photo",   // Partition 02: PHOTO! ROM.
        "pocket",  // Partition 03: Japanese Pocket Camera ROM.
        "europe",  // Partition 04: European Game Boy Camera ROM.
        "gold",    // Partition 05: Game Boy Camera Gold ROM.
        "kitty",   // Partition 06: Hello Kitty Pocket Camera prototype.
        "impact"   // Partition 07: Debug Game Tester / Second Impact prototype.
    };
    static readonly string[] Known = {
        "",
        "",
        "B179A1DB02E540547F0AC78B09EBC4085A84F806A97857BC863D5AC41F07A9A2",
        "D4D4338BED6938A7AA3C1788BD8A870A954C3676FDC4829B8FB410F4E39AC900",
        "B772951ADF58DFF025E05722C2AA179E0C874B7CB0B844C5CDA44F6194DF6299",
        "FA4253A45037BCF5D09FB9F99C432FD70DEE6DB9F9CB024DCD5BD36FCF3D1DF3",
        "E65D758628F46109CAFB579295C4BAEFC5C8377EE138879FE7A7D73A17F7AA68"
    };
    public static string Menu {
        get { return Path.Combine(Path.GetDirectoryName(typeof(ImageFile).Assembly.Location),Names[0]); }
    }
    public static string Partition(int i) {
        return (i==0 ? 0 : i+1).ToString("D2");
    }
    static string ReadPhotoHash() {
        string path=Path.Combine(Path.GetDirectoryName(typeof(ImageFile).Assembly.Location),"config.ini");
        if(!File.Exists(path))
            throw new InputError(Lang.Text("配置缺失","Missing config"),
                Lang.Text("请将 config.ini 放在 {0}.exe 旁边，并设置 [SHA256] 下的 photo.gbc。",
                    "Place config.ini next to {0}.exe and set photo.gbc under [SHA256].",Lang.AppName));
        bool section=false;
        string value=null;
        foreach(string raw in File.ReadAllLines(path,Encoding.UTF8)) {
            string line=raw.Trim();
            if(line.Length==0 || line[0]==';' || line[0]=='#') continue;
            if(line[0]=='[' && line[line.Length-1]==']') {
                section=String.Equals(line.Substring(1,line.Length-2).Trim(),"SHA256",StringComparison.OrdinalIgnoreCase);
                continue;
            }
            if(!section) continue;
            int equals=line.IndexOf('=');
            if(equals<0) continue;
            if(String.Equals(line.Substring(0,equals).Trim(),"photo.gbc",StringComparison.OrdinalIgnoreCase))
                value=line.Substring(equals+1).Trim();
        }
        if(value==null)
            throw new InputError(Lang.Text("配置缺失","Missing setting"),
                Lang.Text("config.ini 的 [SHA256] 节缺少 photo.gbc 项。","Add photo.gbc to the [SHA256] section of config.ini."));
        if(!Regex.IsMatch(value,"\\A[0-9a-fA-F]{64}\\z"))
            throw new InputError(Lang.Text("配置无效","Invalid setting"),
                Lang.Text("config.ini 中 photo.gbc 的 SHA-256 必须是 64 位十六进制数。",
                    "The SHA-256 value for photo.gbc in config.ini must contain 64 hexadecimal digits."));
        return value.ToUpperInvariant();
    }
    static string[] CurrentHashes() {
        string[] hashes=(string[])Known.Clone();
        hashes[1]=ReadPhotoHash();
        return hashes;
    }
    public static string Hash(byte[] data) {
        using(var sha=SHA256.Create()) return BitConverter.ToString(sha.ComputeHash(data)).Replace("-","");
    }
    static bool MatchesName(int i, string path) {
        string name=Path.GetFileName(path);
        // Kitty and Second Impact filenames also contain "Pocket Camera".
        if(i==2 && new[] {"europe","gold","kitty","impact"}.Any(keyword=>
            name.IndexOf(keyword,StringComparison.OrdinalIgnoreCase)>=0)) return false;
        return name.IndexOf(NameKeywords[i],StringComparison.OrdinalIgnoreCase)>=0;
    }
    public static string[] FindSaves(string folder,string[] paths) {
        string[] files=Directory.GetFiles(folder);
        string[] saves=new string[CameraImage.Slots.Length];
        for(int i=1;i<saves.Length;i++) {
            saves[i]=FindSave(files,i,i<paths.Length ? paths[i] : null);
        }
        return saves;
    }
    public static string FindSave(string[] files,int i,string rom) {
        string name=rom==null ? null : Path.ChangeExtension(Path.GetFileName(rom),".sav");
        return MatchSave(files,name) ?? MatchSave(files,CameraImage.SaveName(i)) ??
            (i==1 ? MatchSave(files,CameraImage.NorOnlyName) : null);
    }
    static string MatchSave(string[] files,string name) {
        return files.FirstOrDefault(path=>String.Equals(Path.GetFileName(path),name,StringComparison.OrdinalIgnoreCase));
    }
    public static string[] Find(string folder, string menu) {
        var paths=new string[7];
        paths[0]=menu;
        string[] extensions={".gb",".gbc",".sgb"};
        string[] files=Directory.GetFiles(folder)
            .Where(path=>extensions.Contains(Path.GetExtension(path),StringComparer.OrdinalIgnoreCase))
            .Where(path=>new FileInfo(path).Length!=8*MiB)
            .OrderBy(path=>Path.GetFileName(path),StringComparer.OrdinalIgnoreCase).ToArray();
        for(int i=0;i<7;i++) {
            string path=files.FirstOrDefault(candidate=>MatchesName(i,candidate));
            if(path!=null) paths[i]=path;
        }
        // Renamed, byte-identical dumps can also be placed automatically.
        if(paths.Skip(1).Any(String.IsNullOrEmpty)) {
            string[] hashes=CurrentHashes();
            foreach(var path in files) {
                long size=new FileInfo(path).Length;
                if(size!=MiB && size!=0x20000) continue;
                int i=Array.IndexOf(hashes,Hash(File.ReadAllBytes(path)));
                if(i>0 && paths[i]==null) paths[i]=path;
            }
        }
        return paths;
    }
    public static byte[] ReadSized(string path, int size, string title) {
        if(!File.Exists(path))
            throw new InputError(Lang.Text("文件缺失","File missing"),Lang.Text("找不到 {0}","Could not find {0}.",Path.GetFileName(path)));
        long actual=new FileInfo(path).Length;
        if(actual!=size)
            throw new InputError(Lang.Text("大小不符","Wrong size"),
                Lang.Text("{0} 需要 {1} KiB，所选文件为 {2:N0} 字节。",
                    "{0} requires {1} KiB. The selected file is {2:N0} bytes.",title,size/1024,actual));
        byte[] data=File.ReadAllBytes(path);
        if(data.Length!=size)
            throw new InputError(Lang.Text("大小已变","Size changed"),
                Lang.Text("读取期间文件大小发生变化，请重新选择 {0}。","The file size changed while reading. Select {0} again.",title));
        return data;
    }
    public static byte[] ReadSave(int i, string path) {
        if(i==1 && File.Exists(path)) {
            long size=new FileInfo(path).Length;
            if(size!=SaveSize && size!=MiB)
                throw new InputError(Lang.Text("大小不符","Wrong size"),Lang.Text(
                    "PHOTO! 存档需要 128 KiB 或 1 MiB（含七卷 NOR 备份），所选文件为 {0:N0} 字节。",
                    "PHOTO! requires a 128 KiB or 1 MiB save (including seven NOR rolls). The file is {0:N0} bytes.",size));
            return ReadSized(path,(int)size,"PHOTO! SAV");
        }
        return ReadSized(path,SaveSize,CameraImage.Slots[i]+" SAV");
    }
    public static byte[] Read(int i, string path, bool allowVariant, out bool variant) {
        variant=false;
        if(String.IsNullOrEmpty(path))
            throw new InputError(Lang.Text("未选择","Not selected"),Lang.Text("缺少 {0}","No file selected for {0}.",Names[i]));
        int size=i==1 ? 0x20000 : MiB;
        byte[] data=ReadSized(path,size,Titles[i]);
        bool isMenu=Encoding.ASCII.GetString(data,0x134,14)=="CHIS MULTI CAM";
        if(i==0) {
            int checksum=0, sum=0;
            for(int j=0x134;j<=0x14c;j++) checksum=(checksum-data[j]-1)&255;
            for(int j=0;j<size;j++) if(j!=0x14e && j!=0x14f) sum+=data[j];
            if(!isMenu)
                throw new InputError(Lang.Text("菜单不符","Wrong menu"),
                    Lang.Text("分区 00 需要 CHIS 菜单文件 menu.gb。","Partition 00 requires the CHIS menu ROM (menu.gb)."));
            if(data[0x148]!=5)
                throw new InputError(Lang.Text("容量码错误","Wrong size code"),
                    Lang.Text("菜单文件头的 ROM 容量码应为 05（1 MiB），实际为 {0:X2}。",
                        "The menu header uses ROM size code {0:X2}. It should be 05 (1 MiB).",data[0x148]));
            if(checksum!=data[0x14d])
                throw new InputError(Lang.Text("头部校验失败","Header error"),
                    Lang.Text("菜单文件头的校验和不匹配。","The menu ROM header checksum is incorrect."));
            if((sum&65535)!=256*data[0x14e]+data[0x14f])
                throw new InputError(Lang.Text("全局校验失败","Checksum error"),
                    Lang.Text("菜单 ROM 的全局校验和不匹配。","The menu ROM global checksum is incorrect."));
            if(data.Skip(0xe0000).Any(v=>v!=255))
                throw new InputError(Lang.Text("目录区非空","Save data found"),
                    Lang.Text("菜单末尾的存档目录区已有数据，请选择原始 menu.gb。",
                        "The save directory at the end of the menu ROM contains data. Select the original menu.gb."));
        } else {
            int id=Array.IndexOf(CurrentHashes(),Hash(data));
            if(id>0 && id!=i)
                throw new InputError(Lang.Text("分区不符","Wrong partition"),
                    Lang.Text("{0} 应放在分区 {1}，当前为分区 {2}。",
                        "{0} belongs in partition {1}. You selected partition {2}.",Titles[id],Partition(id),Partition(i)));
            if(isMenu)
                throw new InputError(Lang.Text("分区不符","Wrong partition"),
                    Lang.Text("CHIS 菜单应放在分区 00。","The CHIS menu belongs in partition 00."));
            variant=id<0;
            if(variant && !allowVariant)
                throw new InputError(Lang.Text("未识别","Unrecognized"),
                    Lang.Text("{0} 的 SHA-256 与已知版本不匹配。","The SHA-256 hash for {0} does not match the known version.",Titles[i]));
        }
        return data;
    }
    static void CheckOutput(string input, string output, string title) {
        if(String.Equals(Path.GetFullPath(input),output,StringComparison.OrdinalIgnoreCase))
            throw new IOException(Lang.Text("输出路径与 {0} 的输入路径相同，请另选文件名。",
                "The output path matches the input file for {0}. Choose a different file name.",title));
    }
    public static CameraImage Prepare(string[] paths,string[] saves,string output,bool allowVariant,
                                      CameraImage dump,bool[] clear) {
        output=Path.GetFullPath(output);
        CameraImage result;
        if(dump!=null) {
            CheckOutput(dump.DumpPath,output,"ROM");
            result=new CameraImage(dump);
        } else {
            result=new CameraImage();
            for(int i=0;i<paths.Length;i++) {
                bool variant;
                byte[] data=Read(i,paths[i],allowVariant,out variant);
                CheckOutput(paths[i],output,Titles[i]);
                Buffer.BlockCopy(data,0,result.Bytes,(i==0?0:i+1)*MiB,data.Length);
            }
        }
        for(int i=1;i<saves.Length;i++) {
            if(clear!=null && clear[i]) result.Clear(i);
            if(String.IsNullOrEmpty(saves[i])) continue;
            CheckOutput(saves[i],output,CameraImage.Slots[i]+" SAV");
            result.Import(i,saves[i]);
        }
        result.WriteIndex();
        return result;
    }
    public static string Write(byte[] image,string output,bool replace) {
        // Normalize only the outer header, including images built with the old MBC5 menu.
        image[0x147]=0xfc; // MAC-GBD + SRAM + battery
        image[0x148]=8;
        int header=0;
        for(int j=0x134;j<=0x14c;j++) header=(header-image[j]-1)&255;
        image[0x14d]=(byte)header;
        image[0x14e]=image[0x14f]=0;
        uint sum=0;
        foreach(byte value in image) sum+=value;
        image[0x14e]=(byte)(sum>>8);
        image[0x14f]=(byte)sum;
        return WriteVerified(image,output,replace);
    }
    public static string WriteVerified(byte[] data,string output,bool replace) {
        output=Path.GetFullPath(output);
        if(!replace && File.Exists(output))
            throw new IOException(Lang.Text("输出文件 {0} 已存在，请另选文件名。","The file {0} already exists. Choose a new output name.",output));
        string tmp=Path.Combine(Path.GetDirectoryName(output),Path.GetRandomFileName());
        string digest=Hash(data);
        using(var stream=new FileStream(tmp,FileMode.CreateNew,FileAccess.Write)) {
            try { stream.Write(data,0,data.Length); stream.Flush(true); }
            catch { stream.Close(); File.Delete(tmp); throw; }
        }
        try {
            if(Hash(File.ReadAllBytes(tmp))!=digest)
                throw new IOException(Lang.Text("写入后读回的文件与原始数据的 SHA-256 不匹配。",
                    "The SHA-256 hash of the saved file differs from the data in memory."));
            if(replace && File.Exists(output)) File.Replace(tmp,output,null);
            else File.Move(tmp,output);
        } finally {
            if(File.Exists(tmp)) File.Delete(tmp);
        }
        return digest;
    }
}

public class Merger : Form {
    readonly Color ink=Color.FromArgb(20,38,62), teal=Color.FromArgb(0,107,90),
        muted=Color.FromArgb(76,96,116), warn=Color.FromArgb(169,66,24);
    readonly Label[] file=new Label[7], state=new Label[7];
    readonly ToolTip tips=new ToolTip();
    readonly CheckBox variants=new CheckBox();
    readonly Label partitionHeading, programHeading, fileHeading, statusHeading, saveHeading, saveHint, cameraHeading, freeHeading, dumpHint, status;
    readonly Button language, chooseFolder, openDump, extract, chooseSaves, merge;
    readonly Button[] browse=new Button[7], saveFile=new Button[CameraImage.Slots.Length], clearSave=new Button[CameraImage.Slots.Length];
    readonly bool[] clear=new bool[CameraImage.Slots.Length];
    string[] paths=new string[7], saves=new string[CameraImage.Slots.Length], folderSaves;
    CameraImage dump;
    string folder;

    Label AddText(Control parent,string text,int x,int y,int w,int h,Color color,bool bold=false) {
        var l=new Label {Text=text,AutoEllipsis=true,ForeColor=color,UseMnemonic=false,
            TextAlign=ContentAlignment.MiddleLeft,Bounds=new Rectangle(x,y,w,h)};
        if(bold) l.Font=new Font(Font,FontStyle.Bold);
        parent.Controls.Add(l);
        return l;
    }
    Button ActionButton(Control parent,int x,int y,int width,EventHandler handler,bool primary=false) {
        var b=new Button {Bounds=new Rectangle(x,y,width,34),FlatStyle=FlatStyle.Flat,
            ForeColor=primary?Color.White:ink,BackColor=primary?teal:Color.FromArgb(237,243,246),
            Cursor=Cursors.Hand};
        b.FlatAppearance.BorderSize=0;
        b.Click+=handler;
        parent.Controls.Add(b);
        return b;
    }
    Panel Section(int x,int width,int height,Color headerColor,out Panel header) {
        var panel=new Panel {Bounds=new Rectangle(x,72,width,height),BackColor=Color.White};
        Controls.Add(panel);
        header=new Panel {Bounds=new Rectangle(0,0,width,56),BackColor=headerColor};
        panel.Controls.Add(header);
        return panel;
    }
    void Rule(Control parent,int x,int y,int width) {
        parent.Controls.Add(new Panel {Bounds=new Rectangle(x,y,width,1),BackColor=Color.FromArgb(212,224,230)});
    }
    public Merger() {
        Text=Lang.AppName;
        this.Icon=System.Drawing.Icon.ExtractAssociatedIcon(typeof(Merger).Assembly.Location);
        Font=new Font("Segoe UI",10f);
        AutoScaleDimensions=new SizeF(96,96);
        AutoScaleMode=AutoScaleMode.Dpi;
        StartPosition=FormStartPosition.CenterScreen;
        FormBorderStyle=FormBorderStyle.FixedSingle;
        MaximizeBox=false;
        BackColor=Color.FromArgb(239,244,247);
        ClientSize=new Size(1116,590);
        Controls.Add(new PictureBox {Image=Icon.ToBitmap(),Bounds=new Rectangle(20,20,32,32),SizeMode=PictureBoxSizeMode.Zoom});
        AddText(this,Lang.AppName,62,14,340,42,ink).Font=new Font(Font.FontFamily,18,FontStyle.Bold);
        language=ActionButton(this,586,19,106,delegate {
            Lang.Chinese=!Lang.Chinese;
            ApplyLanguage();
        });
        openDump=ActionButton(this,704,19,190,OpenDump);
        extract=ActionButton(this,906,19,190,Extract);
        language.BackColor=openDump.BackColor=extract.BackColor=Color.White;

        // Row zero is the menu. The camera and save controls share the same row pitch.
        const int firstRow=86, pitch=42, freeHeadingHeight=32;
        int afterCameras=firstRow+paths.Length*pitch;
        Panel romHeader, saveHeader;
        var roms=Section(20,720,afterCameras+46,Color.FromArgb(222,233,242),out romHeader);
        AddText(romHeader,"ROM",14,0,260,56,ink).Font=new Font(Font.FontFamily,12,FontStyle.Bold);
        chooseFolder=ActionButton(romHeader,536,11,168,ChooseFolder,true);
        partitionHeading=AddText(roms,"",14,56,66,30,muted);
        programHeading=AddText(roms,"",82,56,158,30,muted);
        fileHeading=AddText(roms,"",242,56,252,30,muted);
        statusHeading=AddText(roms,"",500,56,116,30,muted);
        for(int i=0;i<paths.Length;i++) {
            int n=i, y=firstRow+pitch*i;
            AddText(roms,ImageFile.Partition(i),14,y,66,pitch,teal,true);
            AddText(roms,ImageFile.Titles[i],82,y,158,pitch,ink,true);
            file[i]=AddText(roms,"",242,y,252,pitch,muted);
            state[i]=AddText(roms,"",500,y,116,pitch,teal);
            browse[i]=ActionButton(roms,622,y+4,82,delegate { Choose(n); });
        }
        Rule(roms,16,afterCameras+2,688);
        variants.SetBounds(16,afterCameras+5,688,36);
        variants.CheckedChanged+=delegate { ValidateRows(); };
        roms.Controls.Add(variants);
        dumpHint=AddText(roms,"",14,afterCameras+5,690,36,muted);

        int slotsHeight=firstRow+saveFile.Length*pitch+freeHeadingHeight+4;
        var slots=Section(756,340,slotsHeight,Color.FromArgb(215,237,232),out saveHeader);
        saveHeading=AddText(saveHeader,"",14,0,140,56,teal);
        saveHeading.Font=new Font(Font.FontFamily,12,FontStyle.Bold);
        chooseSaves=ActionButton(saveHeader,156,11,168,ChooseSaves,true);
        saveHint=AddText(slots,"",10,56,320,36,muted);
        saveHint.Font=new Font(Font.FontFamily,9);
        cameraHeading=AddText(slots,"",14,firstRow+6,100,30,ink,true);
        freeHeading=AddText(slots,"",14,afterCameras,100,freeHeadingHeight,ink,true);
        Rule(slots,114,firstRow+21,210);
        Rule(slots,114,afterCameras+freeHeadingHeight/2,210);
        for(int i=1;i<saveFile.Length;i++) {
            int n=i, y=firstRow+pitch*i+(i>=paths.Length ? freeHeadingHeight : 0);
            AddText(slots,CameraImage.Slots[i],14,y,34,pitch,teal,true);
            saveFile[i]=ActionButton(slots,50,y+4,202,delegate { ChooseSave(n); });
            saveFile[i].AutoEllipsis=true;
            saveFile[i].UseMnemonic=false;
            clearSave[i]=ActionButton(slots,260,y+4,64,delegate { SetSave(n,null); });
        }
        status=AddText(this,"",20,512,510,60,ink,true);
        merge=ActionButton(this,545,525,195,Save,true);
        paths[0]=ImageFile.Menu;
        ApplyLanguage();
    }
    void ApplyLanguage() {
        language.Text=Lang.Text("English","简体中文");
        chooseFolder.Text=Lang.Text("选择 ROM 文件夹…","Choose ROM folder…");
        openDump.Text=dump==null ? Lang.Text("打开合卡ROM…","Open 6-in-1 ROM…") : Lang.Text("关闭合卡ROM","Close 6-in-1 ROM");
        extract.Text=Lang.ExtractSaves+"…";
        tips.SetToolTip(extract,dump==null ? null : Lang.Text("提取合卡ROM中的原始存档，不含当前改动。",
            "Extract the original saves from the open ROM, excluding current edits."));
        chooseSaves.Text=Lang.Text("选择存档文件夹…","Choose save folder…");
        cameraHeading.Text=Lang.Text("相机槽","Camera slots");
        freeHeading.Text=Lang.Text("自由槽","Free slots");
        partitionHeading.Text=Lang.Text("分区","Partition");
        programHeading.Text=Lang.Text("程序","Program");
        fileHeading.Text=Lang.Text("ROM 文件","ROM file");
        statusHeading.Text=Lang.Text("状态","Status");
        saveHeading.Text=Lang.Text("存档（可选）","Saves (optional)");
        tips.SetToolTip(saveHint,Lang.Text("PHOTO! 的 1 MiB 存档包含 128 KiB 普通存档和七卷 NOR 备份。",
            "A 1 MiB PHOTO! file contains a 128 KiB save and seven NOR rolls."));
        variants.Visible=dump==null;
        dumpHint.Visible=dump!=null;
        dumpHint.Text=Lang.Text("保留原合卡ROM中的菜单和相机程序。","The original menu and camera ROMs will be kept.");
        foreach(var button in browse) button.Text=Lang.Text("选择…","Browse…");
        for(int i=1;i<clearSave.Length;i++) {
            clearSave[i].Text=Lang.Text("清除","Clear");
            clearSave[i].AccessibleName=Lang.Text("清除 {0} 存档选择","Clear {0} save selection",CameraImage.Slots[i]);
            saveFile[i].AccessibleName=Lang.Text("选择 {0} 存档","Choose {0} save",CameraImage.Slots[i]);
        }
        variants.Text=Lang.Text("允许合并大小符合要求的未识别 ROM","Allow unrecognized ROMs of the correct size");
        tips.SetToolTip(variants,Lang.Text("PHOTO! 需 128 KiB，其他相机程序需 1 MiB。已识别的 ROM 须放入对应分区。",
            "PHOTO! requires 128 KiB. Each other camera ROM requires 1 MiB. Place known ROMs in their assigned partitions."));
        merge.Text=Lang.CreateRom+"…";
        ValidateRows();
    }
    public void LoadFolder(string dir) {
        var input=ImageFile.Find(dir,paths[0]);
        saves=ImageFile.FindSaves(dir,input);
        paths=input;
        folder=dir;
        dump=null;
        folderSaves=null;
        Array.Clear(clear,0,clear.Length);
        ApplyLanguage();
    }
    void ChooseSaves(object sender,EventArgs e) {
        try {
            string dir=FolderPicker.Show(this,Lang.Text("选择存档文件夹","Choose save folder"));
            if(dir==null) return;
            saves=ImageFile.FindSaves(dir,dump==null ? paths : ImageFile.Names);
            Array.Clear(clear,0,clear.Length);
            ValidateRows();
        } catch(Exception ex) { Error(Lang.Text("读取存档失败","Could not read saves"),ex); }
    }
    CameraImage SelectDump() {
        using(var d=new OpenFileDialog {Title=Lang.Text("选择合卡ROM","Select a 6-in-1 ROM"),
            Filter="Game Boy ROM|*.gb;*.gbc;*.bin;*.rom|"+Lang.Text("所有文件","All files")+"|*.*"}) {
            if(folder!=null) d.InitialDirectory=folder;
            return d.ShowDialog(this)==DialogResult.OK ? new CameraImage(d.FileName) : null;
        }
    }
    void OpenDump(object sender,EventArgs e) {
        try {
            if(dump==null) {
                dump=SelectDump();
                if(dump==null) return;
                folderSaves=saves;
                saves=new string[CameraImage.Slots.Length];
            } else {
                dump=null;
                saves=folderSaves;
                folderSaves=null;
            }
            Array.Clear(clear,0,clear.Length);
            ApplyLanguage();
        } catch(Exception ex) { Error(Lang.Text("打开合卡ROM失败","Could not open 6-in-1 ROM"),ex); }
    }
    void Extract(object sender,EventArgs e) {
        try {
            var original=dump??SelectDump();
            if(original==null) return;
            if(!Enumerable.Range(1,CameraImage.Slots.Length-1).Any(original.HasSave)) {
                MessageBox.Show(this,Lang.Text("八个存档槽和七卷 NOR 备份均为空。","All eight save slots and seven NOR rolls are empty."),Lang.AppName);
                return;
            }
            string dir=FolderPicker.Show(this,Lang.Text("选择提取存档的目标文件夹","Choose a folder for the extracted saves"));
            if(dir==null) return;
            using(var preview=new SavePreview(original,true,dir))
                if(preview.ShowDialog(this)!=DialogResult.OK) return;
            int count=original.Extract(dir);
            MessageBox.Show(this,Lang.Text("已提取 {0} 个文件。\n{1}",count==1?"Extracted one file.\n{1}":"Extracted {0} files.\n{1}",count,dir),Lang.AppName);
        } catch(Exception ex) { Error(Lang.Text("提取存档失败","Could not extract saves"),ex); }
    }
    void ChooseFolder(object sender,EventArgs e) {
        try {
            string dir=FolderPicker.Show(this,Lang.Text("选择相机 ROM 所在的文件夹","Choose the folder containing the camera ROMs"));
            if(dir!=null) LoadFolder(dir);
        } catch(Exception ex) { Error(Lang.Text("读取 ROM 文件夹失败","Could not read ROM folder"),ex); }
    }
    void Choose(int index) {
        using(var d=new OpenFileDialog {Title=Lang.Text("选择 {0} 文件","Select a file for {0}",ImageFile.Titles[index]),
            Filter="Game Boy ROM|*.gb;*.gbc;*.sgb|"+Lang.Text("所有文件","All files")+"|*.*"}) {
            if(folder!=null) d.InitialDirectory=folder;
            if(d.ShowDialog()!=DialogResult.OK) return;
            if(index!=0 && !String.Equals(paths[index],d.FileName,StringComparison.OrdinalIgnoreCase)) {
                saves[index]=null;
                try {
                    saves[index]=ImageFile.FindSave(Directory.GetFiles(Path.GetDirectoryName(d.FileName)),index,d.FileName);
                }
                catch(Exception ex) { Error(Lang.Text("查找存档失败","Could not find matching save"),ex); }
            }
            paths[index]=d.FileName;
            ValidateRows();
        }
    }
    void ChooseSave(int i) {
        using(var d=new OpenFileDialog {Title=Lang.Text("选择 {0} 的存档","Choose a save for {0}",CameraImage.Slots[i]),
            Filter=Lang.Text("存档文件","Save files")+" (*.sav)|*.sav"}) {
            string source=saves[i]??(dump!=null ? dump.DumpPath : (i<paths.Length ? paths[i] : null));
            if(source!=null) d.InitialDirectory=Path.GetDirectoryName(source);
            if(d.ShowDialog()==DialogResult.OK) SetSave(i,d.FileName);
        }
    }
    void SetSave(int i,string path) {
        clear[i]=dump!=null && path==null;
        saves[i]=path;
        ValidateRows();
    }
    void ValidateSave(int i) {
        var button=saveFile[i];
        string path=saves[i];
        bool embedded=dump!=null && !clear[i] && dump.HasSave(i);
        button.Enabled=true;
        clearSave[i].Enabled=path!=null || embedded;
        button.Text=path!=null ? Path.GetFileName(path) : embedded ?
            (dump.BadCrc(i) ? Lang.Text("CRC 错误","CRC error") : i==1 && !dump.HasSlot(i) ?
                Lang.Text("仅 NOR 备份","NOR only") : Lang.Text("保留原存档","Keep original")) : Lang.Text("选择 SAV…","Choose SAV…");
        button.ForeColor=path==null && !embedded ? muted : teal;
        string hint=path??(embedded ? dump.DumpPath : button.AccessibleName);
        if(i==1) hint+="\n"+Lang.Text("128 KiB：仅替换 P! 存档，保留 NOR 备份。\n1 MiB：同时替换 P! 存档和七卷 NOR 备份。",
            "128 KiB: replace P! only, keeping the NOR rolls.\n1 MiB: replace P! and all seven NOR rolls.");
        tips.SetToolTip(button,hint);
        tips.SetToolTip(clearSave[i],i==1 && dump!=null ? Lang.Text("清除 P! 存档和七卷 NOR 备份。","Clear P! and all seven NOR rolls.") : clearSave[i].AccessibleName);
        if(embedded && path==null && dump.BadCrc(i))
            throw new InvalidDataException(Lang.Text("{0} 槽 CRC 错误，请更换或清除该存档。","Slot {0} failed its CRC check. Replace or clear its save.",CameraImage.Slots[i]));
        if(path!=null) ImageFile.ReadSave(i,path);
    }
    void ValidateRows() {
        int ready=0, unrecognized=0, saveCount=0;
        string issue=dump!=null && dump.Pending ? Lang.Text("合卡ROM有未完成的恢复操作。可提取存档后重新合并。",
            "A restore is pending. Extract the saves to build a new 6-in-1 ROM.") : null;
        for(int i=0;i<paths.Length;i++) {
            browse[i].Enabled=dump==null;
            if(dump!=null) {
                file[i].Text=Path.GetFileName(dump.DumpPath);
                tips.SetToolTip(file[i],dump.DumpPath);
                state[i].Text=Lang.Text("原合卡ROM","In 6-in-1 ROM");
                state[i].ForeColor=teal;
                tips.SetToolTip(state[i],dump.DumpPath);
                ready++;
                continue;
            }
            bool variant;
            file[i].Text=String.IsNullOrEmpty(paths[i])?"—":Path.GetFileName(paths[i]);
            tips.SetToolTip(file[i],paths[i]??ImageFile.Names[i]);
            try {
                ImageFile.Read(i,paths[i],variants.Checked,out variant);
                if(variant) unrecognized++;
                state[i].Text=variant?Lang.Text("仅大小匹配","Size only"):i==0?Lang.Text("校验通过","Verified"):Lang.Text("SHA-256 匹配","SHA-256 match");
                state[i].ForeColor=variant?warn:teal;
                tips.SetToolTip(state[i],variant?Lang.Text("文件大小符合要求，SHA-256 与已知版本不匹配。",
                        "The file size is correct, but the SHA-256 hash differs from the known version."):
                    i==0?Lang.Text("菜单头部和全局校验和匹配，存档目录区为空。",
                        "The header and global checksums match. The save directory is empty."):
                    i==1?Lang.Text("PHOTO! 的 SHA-256 从 config.ini 读取。","The PHOTO! hash comes from config.ini."):ImageFile.Names[i]);
                ready++;
            } catch(Exception ex) {
                string message=Lang.Error(ex);
                if(issue==null && paths[i]!=null) issue=message;
                var error=ex as InputError;
                state[i].Text=error!=null?error.Status:Lang.Text("读取失败","Read error");
                state[i].ForeColor=paths[i]==null?muted:warn;
                tips.SetToolTip(state[i],paths[i]==null?ImageFile.Names[i]:message);
            }
        }
        for(int i=1;i<saves.Length;i++) {
            try {
                ValidateSave(i);
                if(saves[i]!=null || (dump!=null && !clear[i] && dump.HasSave(i))) saveCount++;
            } catch(Exception ex) {
                string message=Lang.Error(ex);
                if(issue==null) issue=message;
                saveFile[i].ForeColor=warn;
                tips.SetToolTip(saveFile[i],saves[i]+"\n"+message);
            }
        }
        saveHint.Text=clear[1] ? Lang.Text("将清除 P! 存档和七卷 NOR 备份","P! and all seven NOR rolls will be cleared") : Lang.SaveHint;
        saveHint.ForeColor=clear[1] ? warn : muted;
        merge.Enabled=ready==7 && issue==null;
        merge.BackColor=merge.Enabled?teal:Color.FromArgb(224,233,238);
        status.ForeColor=issue!=null || unrecognized>0 ? warn : ink;
        if(issue!=null) status.Text=issue;
        else if(ready<7) status.Text=Lang.Text("还需选择 {0} 个 ROM",ready==6?"Select one more ROM.":"Select {0} more ROMs.",7-ready);
        else if(unrecognized>0) status.Text=Lang.Text("将合并 {0} 个未识别的 ROM。",
            unrecognized==1?"The 6-in-1 ROM will include one unrecognized ROM.":"The 6-in-1 ROM will include {0} unrecognized ROMs.",unrecognized);
        else if(saveCount==0) status.Text=Lang.Text("所有存档槽均为空。","All save slots will be empty.");
        else status.Text=Lang.Text("将写入 {0} 份存档。",saveCount==1?"The 6-in-1 ROM will include one save.":"The 6-in-1 ROM will include {0} saves.",saveCount);
        tips.SetToolTip(status,status.Text);
    }
    void Error(string title,Exception ex) { MessageBox.Show(this,Lang.Error(ex),title,MessageBoxButtons.OK,MessageBoxIcon.Warning); }
    void Save(object sender,EventArgs e) {
        using(var d=new SaveFileDialog {Title=Lang.Text("保存合卡ROM","Save 6-in-1 ROM"),FileName="CHIS-Multi-Camera.gbc",
            Filter="Game Boy ROM|*.gbc|"+Lang.Text("二进制文件","Binary file")+"|*.bin",OverwritePrompt=true}) {
            if(d.ShowDialog()!=DialogResult.OK) return;
            try {
                var image=ImageFile.Prepare(paths,saves,d.FileName,variants.Checked,dump,clear);
                using(var preview=new SavePreview(image,false,d.FileName))
                    if(preview.ShowDialog(this)!=DialogResult.OK) return;
                string hash=ImageFile.Write(image.Bytes,d.FileName,true);
                MessageBox.Show(this,d.FileName+"\n\nSHA-256\n"+hash,Lang.Text("合卡ROM已保存","6-in-1 ROM saved"));
            } catch(Exception ex) { Error(Lang.Text("生成合卡ROM失败","Could not create 6-in-1 ROM"),ex); ValidateRows(); }
        }
    }
    static void PrintSummary(CameraImage image,bool exporting) {
        Console.Error.WriteLine(Lang.Text("槽位\tROM 地址\t状态\t照片数\tCRC-16\t文件","Slot\tOffset\tStatus\tPhotos\tCRC-16\tFile"));
        foreach(var row in image.Summary(exporting)) Console.Error.WriteLine(String.Join("\t",row));
        Console.Error.WriteLine(image.Occupancy());
    }
    static int Usage(bool help) {
        var stream=help?Console.Out:Console.Error;
        stream.WriteLine(Lang.Text("用法\n{0}.exe [--lang zh|en] --merge <ROM 目录或合卡ROM> <新合卡ROM> [--saves <存档目录>]\n{0}.exe [--lang zh|en] --extract <合卡ROM> <输出目录>",
            "Usage\n{0}.exe [--lang zh|en] --merge <ROM folder or 6-in-1 ROM> <new 6-in-1 ROM> [--saves <save folder>]\n{0}.exe [--lang zh|en] --extract <6-in-1 ROM> <output folder>",Lang.AppName));
        if(help) stream.WriteLine(Lang.Text("存档按 ROM 同名或 photo、JP、US、GL、HK、DB、F1、F2 匹配。\n{0}",
            "Use matching ROM names or photo, JP, US, GL, HK, DB, F1, F2 with .sav.\n{0}",Lang.SaveHint));
        return help?0:2;
    }
    [STAThread]
    public static int Main(string[] args) {
        if(args.Length>=2 && args[0]=="--lang") {
            if(args[1]!="zh" && args[1]!="en") return Usage(false);
            Lang.Chinese=args[1]=="zh";
            args=args.Skip(2).ToArray();
        }
        if(args.Length==1 && (args[0]=="--help" || args[0]=="-h")) return Usage(true);
        if(args.Length>0) {
            try {
                if(args.Length==3 && args[0]=="--extract") {
                    var original=new CameraImage(args[1]);
                    PrintSummary(original,true);
                    int count=original.Extract(args[2]);
                    Console.WriteLine(Lang.Text("已提取 {0} 个文件。",count==1?"Extracted one file.":"Extracted {0} files.",count));
                    return 0;
                }
                if(args[0]!="--merge" || !(args.Length==3 || (args.Length==5 && args[3]=="--saves"))) return Usage(false);
                var dump=File.Exists(args[1]) ? new CameraImage(args[1]) : null;
                var input=dump==null ? ImageFile.Find(args[1],ImageFile.Menu) : ImageFile.Names;
                var saves=args.Length==5 ? ImageFile.FindSaves(args[4],input) : dump==null ?
                    ImageFile.FindSaves(args[1],input) : new string[CameraImage.Slots.Length];
                var image=ImageFile.Prepare(input,saves,args[2],false,dump,null);
                PrintSummary(image,false);
                Console.WriteLine(ImageFile.Write(image.Bytes,args[2],false));
                return 0;
            } catch(Exception ex) { Console.Error.WriteLine(Lang.Error(ex)); return 1; }
        }
        Application.EnableVisualStyles();
        Application.Run(new Merger());
        return 0;
    }
}
