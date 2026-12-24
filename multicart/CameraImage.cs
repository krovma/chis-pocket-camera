using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;

// Slots use the same one-based numbers as the camera rows in the merger.
sealed class CameraImage {
    public const int MiB=1<<20, SaveSize=0x20000, RollCount=7;
    public static readonly string[] Slots={ "", "P!", "JP", "US", "GL", "HK", "DB", "F1", "F2" };
    const int PhotoBase=2*MiB, RecordSize=25, Index0=0xf0000-RecordSize, Index1=MiB-RecordSize;
    const byte Version=0xc1, Commit=0x5a;
    public readonly byte[] Bytes;
    public readonly string DumpPath;
    readonly int record;
    readonly string[] sources=new string[Slots.Length];
    readonly bool[] badCrc=new bool[Slots.Length];
    int mask, changed;
    public const string NorOnlyName="photo.nor.sav";
    string rollSource;

    public static string SaveName(int i) { return (i==1 ? "photo" : Slots[i])+".sav"; }
    static int SlotOffset(int i) { return MiB+(i-1)*SaveSize; }
    static int RollOffset(int n) { return PhotoBase+n*SaveSize; }
    public bool HasSlot(int i) { return (mask & (1<<(i-1)))!=0; }
    public bool BadCrc(int i) { return badCrc[i]; }
    public bool HasSave(int i) { return HasSlot(i) || (i==1 && !Erased(RollOffset(1),RollCount*SaveSize)); }
    public bool Pending { get { return record!=0 && Bytes[record+3]!=0xff; } }
    string ExportName(int i) {
        if(i==1 && !HasSlot(i)) return NorOnlyName;
        return badCrc[i] ? Path.ChangeExtension(SaveName(i),"bad-crc.sav") : SaveName(i);
    }
    public CameraImage() {
        Bytes=new byte[8*MiB];
        Erase(0,Bytes.Length);
    }
    public CameraImage(CameraImage original) {
        Bytes=(byte[])original.Bytes.Clone();
        DumpPath=original.DumpPath;
        mask=original.mask;
        record=original.record;
        rollSource=original.rollSource;
        original.sources.CopyTo(sources,0);
        original.badCrc.CopyTo(badCrc,0);
    }
    public CameraImage(string path) {
        DumpPath=Path.GetFullPath(path);
        Bytes=ImageFile.ReadSized(path,8*MiB,"CHIS MULTI CAM");
        // A cartridge backup changes both save areas without updating the global checksum.
        if(Encoding.ASCII.GetString(Bytes,0x134,14)!="CHIS MULTI CAM" || Bytes[0x148]!=8)
            throw new InvalidDataException(Lang.Text("请选择完整的 CHIS MULTI CAM 合卡ROM（8 MiB）。",
                "Select a complete CHIS MULTI CAM 6-in-1 ROM (8 MiB)."));
        if(Encoding.ASCII.GetString(Bytes,PhotoBase+0x134,14)=="CHIS MULTI CAM")
            throw new InvalidDataException(Lang.Text("分区 02 重复了菜单，缺少 PHOTO! 数据。请重新读取完整的 8 MiB NOR。",
                "Partition 02 contains a copy of the menu instead of PHOTO! data. Read the full 8 MiB NOR again."));
        // Match storage.asm TryIndex: the other bank wins only for the next serial, including FF -> 00.
        if(ValidRecord(Index0)) record=Index0;
        if(ValidRecord(Index1) && (record==0 || ((Bytes[Index1+1]-Bytes[Index0+1])&255)==1)) record=Index1;
        if(record==0 && (Bytes[Index0+24]!=0xff || Bytes[Index1+24]!=0xff))
            throw new InvalidDataException(Lang.Text("两个存档目录均无有效记录。","Neither save directory has a valid record."));
        mask=record==0 ? 0 : Bytes[record+2];
        rollSource=Path.GetFileName(path);
        for(int i=1;i<Slots.Length;i++) {
            if(!HasSlot(i)) continue;
            sources[i]=rollSource;
            badCrc[i]=Read16(record+5+2*(i-1))!=Crc(SlotOffset(i),SaveSize);
        }
    }
    void Erase(int start,int length) {
        for(int k=start;k<start+length;k++) Bytes[k]=0xff;
    }
    bool Erased(int start,int length) {
        for(int k=start;k<start+length;k++) if(Bytes[k]!=0xff) return false;
        return true;
    }
    // CRC-16/CCITT-FALSE, stored low byte first by storage.asm.
    int Crc(int start,int length) {
        int crc=0xffff;
        for(int j=start;j<start+length;j++) {
            crc^=Bytes[j]<<8;
            for(int bit=0;bit<8;bit++) crc=((crc<<1)^((crc&0x8000)!=0?0x1021:0))&0xffff;
        }
        return crc;
    }
    int Read16(int pos) { return Bytes[pos] | (Bytes[pos+1]<<8); }
    void Write16(int pos,int value) {
        Bytes[pos]=(byte)value;
        Bytes[pos+1]=(byte)(value>>8);
    }
    bool ValidRecord(int pos) {
        return Bytes[pos+24]==Commit && Bytes[pos]==Version && Read16(pos+22)==Crc(pos,22);
    }
    public void Clear(int i) {
        Erase(SlotOffset(i),SaveSize);
        changed|=1<<(i-1);
        mask&=~(1<<(i-1));
        badCrc[i]=false;
        sources[i]=null;
        if(i==1) {
            Erase(RollOffset(1),RollCount*SaveSize);
            rollSource=null;
        }
    }
    public void Import(int i,string path) {
        byte[] data=ImageFile.ReadSave(i,path);
        Buffer.BlockCopy(data,0,Bytes,SlotOffset(i),SaveSize);
        changed|=1<<(i-1);
        mask|=1<<(i-1);
        badCrc[i]=false;
        sources[i]=Path.GetFileName(path);
        // FlashGBX LK_Device.py, save type 0x204: 16 RAM banks followed by ROM banks 8..63.
        // A short restore only replaces the RAM copy. Partition 02 starts with the program.
        if(i==1 && data.Length==MiB) {
            Buffer.BlockCopy(data,SaveSize,Bytes,RollOffset(1),RollCount*SaveSize);
            rollSource=sources[i];
            // A valid slot may itself contain all FF. Reserve a distinct name for a missing P! slot.
            if(String.Equals(sources[i],NorOnlyName,StringComparison.OrdinalIgnoreCase) && Erased(SlotOffset(i),SaveSize)) mask&=~1;
            sources[i]+=" (1 MiB)";
        }
    }
    public void WriteIndex() {
        if(Pending) throw new InvalidDataException(Lang.Text("合卡ROM中有未完成的恢复操作。请先在菜单完成恢复，或提取存档后重新合并。",
            "A restore is pending. Finish it in the menu or extract the saves and build a new 6-in-1 ROM."));
        for(int i=1;i<Slots.Length;i++) if(badCrc[i])
            throw new InvalidDataException(Lang.Text("{0} 槽 CRC 错误，请更换或清除该存档。",
                "Slot {0} failed its CRC check. Replace or clear its save.",Slots[i]));
        if(changed==0 || (record==0 && mask==0)) return;
        // Alternate directory sectors when editing a dump. A new image starts with serial 1 in bank 3B.
        int dest=record==Index0 ? Index1 : Index0;
        Erase(dest,RecordSize);
        Bytes[dest]=Version;
        Bytes[dest+1]=(byte)(record==0 ? 1 : (Bytes[record+1]+1)&255);
        Bytes[dest+2]=(byte)mask;
        if(record!=0) {
            int last=Bytes[record+21];
            if(last<8 && HasSlot(last+1) && (changed&(1<<last))==0) Bytes[dest+21]=(byte)last;
        }
        for(int i=1;i<Slots.Length;i++) if(HasSlot(i))
            Write16(dest+5+2*(i-1),Crc(SlotOffset(i),SaveSize));
        Write16(dest+22,Crc(dest,22));
        Bytes[dest+24]=Commit;
    }
    public int Extract(string folder) {
        var slots=Enumerable.Range(1,Slots.Length-1).Where(HasSave).ToArray();
        if(slots.Length==0) return 0;
        Directory.CreateDirectory(folder);
        foreach(int i in slots) {
            string target=Path.Combine(folder,ExportName(i));
            if(File.Exists(target) || Directory.Exists(target))
                throw new IOException(Lang.Text("{0} 已存在，请另选文件夹。","{0} already exists. Choose another folder.",target));
        }
        foreach(int i in slots) {
            byte[] data=new byte[i==1 ? MiB : SaveSize];
            if(HasSlot(i)) Buffer.BlockCopy(Bytes,SlotOffset(i),data,0,SaveSize);
            else for(int j=0;j<SaveSize;j++) data[j]=0xff;
            if(i==1) Buffer.BlockCopy(Bytes,RollOffset(1),data,SaveSize,RollCount*SaveSize);
            ImageFile.WriteVerified(data,Path.Combine(folder,ExportName(i)),false);
        }
        return slots.Length;
    }

    // FlashGBX PocketCamera.LoadFile uses 30 ordering bytes; deleted pictures have no unique position.
    string Pictures(int pos) {
        if(Encoding.ASCII.GetString(Bytes,pos+0x11d0,5)!="Magic") return "—";
        var order=new HashSet<byte>();
        for(int k=0;k<30;k++) {
            byte n=Bytes[pos+0x11d7+k];
            if(n==0xff) continue;
            if(n>=30) return "—";
            order.Add(n);
        }
        return order.Count.ToString();
    }
    public string Occupancy() {
        int slots=Enumerable.Range(1,Slots.Length-1).Count(HasSlot);
        int rolls=Enumerable.Range(1,RollCount).Count(n=>!Erased(RollOffset(n),SaveSize));
        return Lang.Text("已用存档槽：{0}/8    PHOTO! NOR：{1}/7 卷","Save slots: {0}/8    PHOTO! NOR rolls: {1}/7",slots,rolls);
    }
    public IEnumerable<string[]> Summary(bool exporting) {
        for(int i=1;i<Slots.Length;i++) {
            int pos=SlotOffset(i);
            string name=exporting ? ExportName(i) : sources[i];
            if(i==1 && HasSave(i)) {
                if(exporting) name+=" (1 MiB)";
                else if(!HasSlot(i)) name=Lang.Text("仅 NOR 备份","NOR only");
            }
            yield return Row(Slots[i],pos,HasSlot(i),badCrc[i],HasSave(i)?name:null);
        }
        for(int n=1;n<=RollCount;n++) {
            int pos=RollOffset(n);
            bool used=!Erased(pos,SaveSize);
            yield return Row("NOR "+n,pos,used,false,used ? (exporting?ExportName(1):rollSource) : null);
        }
    }
    string[] Row(string id,int pos,bool used,bool bad,string name) {
        return new[] {id, pos.ToString("X6"), bad ? Lang.Text("CRC 错误","CRC error") :
            used ? Lang.Text("有数据","Used") : Lang.Text("空","Empty"),
            used ? Pictures(pos) : "—", used ? Crc(pos,SaveSize).ToString("X4") : "—", name??""};
    }
}
