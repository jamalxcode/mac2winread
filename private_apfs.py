"""Mac2WinRead v0.2. Offline, permanently read-only APFS prototype."""
import ctypes, hashlib, io, json, os, re, shutil, stat, struct, subprocess, time, uuid, zlib
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog

CHUNK=1024*1024
APFS_GUID=uuid.UUID('7c3457ef-0000-11aa-aa11-00306543ecac').bytes_le

def require_readonly(record):
    if record.get('IsReadOnly') is not True:
        raise PermissionError('Windows does not report read-only media. No override.')

def require_write_protected(ok,error):
    if ok or error!=19:
        raise PermissionError('Device write protection not confirmed. No override.')

def ps_json(script):
    if os.name!='nt': raise RuntimeError('Windows 11 required')
    exe=Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
    p=subprocess.run([str(exe),'-NoProfile','-NonInteractive','-Command',
        "$ErrorActionPreference='Stop'; "+script],capture_output=True,check=True,timeout=20,creationflags=0x08000000)
    return json.loads(p.stdout.decode('utf-8-sig',errors='strict'))

def offline():
    # Conservative guard, not a firewall; refuses all active reported adapters.
    n=ps_json('@(Get-NetAdapter -IncludeHidden | Where-Object {$_.Status -eq "Up"}).Count | ConvertTo-Json -Compress')
    if type(n)!=int or n!=0:
        raise PermissionError('Disable all network adapters (including VPN and virtual adapters). Offline access only.')

def inventory():
    r=ps_json('$d=@(Get-Disk | Where-Object {$_.BusType -eq "USB" -and -not $_.IsBoot -and -not $_.IsSystem} | Select-Object Number,FriendlyName,Size,LogicalSectorSize,UniqueId,IsReadOnly); ConvertTo-Json -InputObject $d -Compress')
    if not isinstance(r,list):raise ValueError('Unexpected disk inventory')
    return r

def unchanged(record):
    if not record.get('UniqueId') or not any(d==record for d in inventory()):
        raise PermissionError('Source removed, changed, or cannot be identified')

class Disk:
    def __init__(self,record):
        offline();require_readonly(record);unchanged(record)
        import msvcrt
        self.record=record; self.size=int(record['Size']);self.sector=int(record['LogicalSectorSize'])
        if self.sector not in (512,4096) or self.size<=0 or self.size%self.sector:raise ValueError('Unsupported geometry')
        k=ctypes.WinDLL('kernel32',use_last_error=True)
        k.CreateFileW.argtypes=[ctypes.c_wchar_p,ctypes.c_uint32,ctypes.c_uint32,ctypes.c_void_p,ctypes.c_uint32,ctypes.c_uint32,ctypes.c_void_p]
        k.CreateFileW.restype=ctypes.c_void_p
        k.CloseHandle.argtypes=[ctypes.c_void_p]
        k.DeviceIoControl.argtypes=[ctypes.c_void_p,ctypes.c_uint32,ctypes.c_void_p,ctypes.c_uint32,ctypes.c_void_p,ctypes.c_uint32,ctypes.POINTER(ctypes.c_uint32),ctypes.c_void_p]
        k.DeviceIoControl.restype=ctypes.c_int
        h=k.CreateFileW(r'\\.\PhysicalDrive'+str(int(record['Number'])),0x80000000,3,None,3,0,None)
        if h==ctypes.c_void_p(-1).value:raise ctypes.WinError(ctypes.get_last_error())
        try:
            returned=ctypes.c_uint32();ctypes.set_last_error(0)
            ok=k.DeviceIoControl(h,0x00070024,None,0,None,0,ctypes.byref(returned),None)
            require_write_protected(ok,ctypes.get_last_error());unchanged(record)
            fd=msvcrt.open_osfhandle(h,os.O_RDONLY|os.O_BINARY)
        except BaseException:
            k.CloseHandle(h);raise
        try:self.f=os.fdopen(fd,'rb',buffering=0)
        except BaseException:os.close(fd);raise
    def read_at(self,offset,size):
        if offset<0 or size<0 or offset+size>self.size:raise ValueError('Read outside disk')
        if not size:return b''
        start=offset//self.sector*self.sector;end=(offset+size+self.sector-1)//self.sector*self.sector
        self.f.seek(start);data=self.f.read(end-start)
        if len(data)!=end-start:raise OSError('Short disk read')
        return data[offset-start:offset-start+size]
    def close(self):self.f.close()

class Slice(io.RawIOBase):
    def __init__(self,source,start,size):
        super().__init__();self.source=source;self.start=start;self.size=size;self.pos=0
        if start<0 or size<0 or start+size>source.size:raise ValueError('Invalid partition bounds')
    def readable(self):return True
    def seekable(self):return True
    def writable(self):return False
    def write(self,data):raise io.UnsupportedOperation('Read-only source')
    def truncate(self,size=None):raise io.UnsupportedOperation('Read-only source')
    def tell(self):return self.pos
    def get_size(self):return self.size
    def seek(self,offset,whence=0):
        p=offset if whence==0 else self.pos+offset if whence==1 else self.size+offset if whence==2 else -1
        if p<0:raise ValueError('Invalid seek')
        self.pos=p;return p
    def read(self,size=-1):
        if self.closed:raise ValueError('Source closed')
        left=max(0,self.size-self.pos);size=left if size is None or size<0 else min(left,size)
        if size>64*CHUNK:raise ValueError('Read exceeds safety limit')
        if not size:return b''
        data=self.source.read_at(self.start+self.pos,size);self.pos+=len(data);return data
    def readinto(self,b):
        data=self.read(len(b));b[:len(data)]=data;return len(data)

def partitions(source,sector):
    if source.size>=4096 and source.read_at(32,4)==b'NXSB':return [(0,source.size)]
    if source.size<2*sector:return []
    h=source.read_at(sector,sector)
    if h[:8]!=b'EFI PART':return []
    hs,checksum=struct.unpack_from('<II',h,12)
    if not 92<=hs<=sector:raise ValueError('Invalid GPT header')
    check=bytearray(h[:hs]);check[16:20]=b'\0'*4
    if zlib.crc32(check)!=checksum:raise ValueError('GPT header CRC mismatch')
    first,last=struct.unpack_from('<QQ',h,40)
    lba,count,es,crc=struct.unpack_from('<QIII',h,72)
    if not (0<count<=16384 and 128<=es<=4096 and count*es<=16*CHUNK):raise ValueError('Invalid GPT dimensions')
    raw=source.read_at(lba*sector,count*es)
    if zlib.crc32(raw)!=crc:raise ValueError('GPT entry CRC mismatch')
    found=[]
    for i in range(count):
        e=raw[i*es:(i+1)*es]
        if e[:16]!=APFS_GUID:continue
        a,b=struct.unpack_from('<QQ',e,32)
        if not first<=a<=b<=last or (b+1)*sector>source.size:raise ValueError('Invalid partition bounds')
        if source.read_at(a*sector+32,4)!=b'NXSB':raise ValueError('Missing APFS signature')
        found.append((a*sector,(b-a+1)*sector))
    return found

def safe_name(name):
    if not name or name in ('.','..') or name[-1] in ' .' or re.search(r'[<>:"/\\|?*\x00-\x1f]',name):raise ValueError('Unsafe Windows filename')
    if name.split('.')[0].rstrip(' ').upper() in {'CON','PRN','AUX','NUL','CONIN$','CONOUT$'}|{f'{p}{n}' for p in ('COM','LPT') for n in '123456789¹²³'}:raise ValueError('Reserved Windows filename')
    return name

def no_link(p):
    s=p.lstat()
    if stat.S_ISLNK(s.st_mode) or getattr(s,'st_file_attributes',0)&0x400:raise PermissionError('Reparse point or link refused')

def checked_base():
    p=Path(os.path.abspath(os.environ['LOCALAPPDATA']))
    if p.drive.upper()!=os.environ['SystemDrive'].upper() or ctypes.windll.kernel32.GetDriveTypeW(str(p.anchor))!=3:raise PermissionError('Local fixed system disk required')
    for a in [p,*p.parents]:no_link(a)
    if not p.is_dir():raise PermissionError('Local application directory missing')
    return p

def clear_workspace(p):
    if not p.exists() and not p.is_symlink():return
    no_link(p)
    if not p.is_dir():raise PermissionError('Workspace is not a directory')
    for base,dirs,files in os.walk(p,followlinks=False):
        for name in dirs+files:
            child=Path(base)/name;no_link(child)
            if not child.is_dir() and child.stat().st_nlink!=1:raise PermissionError('Hard-linked file refused')
    shutil.rmtree(p)
    if p.exists():raise OSError('Workspace cleanup incomplete')

class Workspace:
    def __init__(self,base):
        self.path=base/'Mac2WinRead.session'
        clear_workspace(self.path)
    def start(self):
        self.path.mkdir(exist_ok=False);no_link(self.path)
    def copy(self,entry,name,check=lambda:None):
        if not stat.S_ISREG(entry.get_file_mode()):raise ValueError('Regular files only')
        no_link(self.path);dest=self.path/safe_name(name)
        digest=hashlib.sha256();size=entry.get_size();written=0;created=False
        if size<0:raise ValueError('Invalid file size')
        try:
            with dest.open('xb') as f:
                created=True
                while written<size:
                    check();data=entry.read_buffer_at_offset(min(CHUNK,size-written),written)
                    if not data or len(data)>size-written:raise OSError('Invalid APFS read')
                    f.write(data);digest.update(data);written+=len(data)
                f.flush();os.fsync(f.fileno())
            with dest.open('rb') as f:
                actual=hashlib.sha256()
                while True:
                    check();data=f.read(CHUNK)
                    if not data:break
                    actual.update(data)
            if actual.digest()!=digest.digest():raise OSError('Copy verification failed')
            return dest
        except BaseException:
            if created:dest.unlink(missing_ok=True)
            raise
    def close(self):clear_workspace(self.path)

def mutex():
    k=ctypes.WinDLL('kernel32',use_last_error=True)
    k.CreateMutexW.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_wchar_p];k.CreateMutexW.restype=ctypes.c_void_p
    k.CloseHandle.argtypes=[ctypes.c_void_p]
    h=k.CreateMutexW(None,False,'Local\\Mac2WinRead-v02')
    if not h:raise ctypes.WinError(ctypes.get_last_error())
    if ctypes.get_last_error()==183:k.CloseHandle(h);raise RuntimeError('Another reader instance is running')
    return k,h

class App:
    def __init__(self,root,workspace):
        self.root=root;self.ws=workspace;self.disk=None;self.container=None;self.view=None;self.volume=None;self.stack=[];self.rows={};self.records=[];self.parts=[];self.last_check=0
        root.title('Mac2WinRead 0.2 | OFFLINE / READ ONLY');root.geometry('960x620')
        self.status=tk.StringVar(value='Use a verified hardware write blocker and disposable test SSD.')
        bar=ttk.Frame(root,padding=12);bar.pack(fill='x')
        ttk.Button(bar,text='Scan USB',command=lambda:self.guard(self.scan)).pack(side='left')
        self.pick=ttk.Combobox(bar,state='readonly',width=55);self.pick.pack(side='left',fill='x',expand=True)
        ttk.Button(bar,text='Open protected disk',command=lambda:self.guard(self.open_disk)).pack(side='left')
        ttk.Button(bar,text='Close / clean before eject',command=lambda:self.guard(self.close)).pack(side='left')
        bar=ttk.Frame(root,padding=12);bar.pack(fill='x')
        self.part=ttk.Combobox(bar,state='readonly',width=20);self.part.pack(side='left');self.part.bind('<<ComboboxSelected>>',lambda e:self.guard(self.open_partition))
        self.vol=ttk.Combobox(bar,state='readonly',width=35);self.vol.pack(side='left',fill='x',expand=True)
        ttk.Button(bar,text='Browse / unlock',command=lambda:self.guard(self.open_volume)).pack(side='left')
        ttk.Button(bar,text='Up',command=lambda:self.guard(self.up)).pack(side='left')
        self.tree=ttk.Treeview(root,columns=('kind','size'),show='tree headings',selectmode='browse')
        self.tree.heading('#0',text='Name');self.tree.heading('kind',text='Type');self.tree.heading('size',text='Bytes');self.tree.pack(fill='both',expand=True,padx=12)
        self.tree.bind('<Double-1>',lambda e:self.guard(self.enter))
        ttk.Button(root,text='Copy selected file to temporary local workspace',command=lambda:self.guard(self.copy)).pack(pady=8)
        ttk.Label(root,textvariable=self.status,wraplength=900).pack(fill='x',padx=12,pady=8)
        root.protocol('WM_DELETE_WINDOW',self.quit);root.after(2000,self.poll)
    def guard(self,action):
        try:action()
        except Exception:
            try:self.close()
            except Exception:messagebox.showerror('Cleanup failed','Local copies may remain. Keep the PC offline and close applications using the workspace. Retry cleanup.');return
            messagebox.showerror('Stopped','Operation refused or failed; source closed and session cleaned. Verify protection and compatibility.')
    def verify(self,force=False):
        if force or time.monotonic()-self.last_check>=2:
            offline()
            if self.disk:unchanged(self.disk.record)
            self.last_check=time.monotonic()
    def poll(self):
        if self.disk:self.guard(lambda:self.verify(True))
        self.root.after(2000,self.poll)
    def scan(self):
        offline();self.records=inventory()
        self.pick['values']=[f"Disk {d['Number']} | {d['FriendlyName']} | {d['Size']/1e9:.1f} GB | {'Protected' if d['IsReadOnly'] else 'REFUSED'}" for d in self.records]
        if self.records:self.pick.current(0)
        self.status.set('Select a hardware-write-blocked USB disk.')
    def open_disk(self):
        i=self.pick.current()
        if i<0:raise ValueError('Select disk')
        self.close()
        if not messagebox.askyesno('Hardware protection required','Confirm a verified hardware write blocker is attached. Test media only. Continue?'):return
        self.disk=Disk(self.records[i]);self.ws.start();self.parts=partitions(self.disk,self.disk.sector)
        if not self.parts:raise ValueError('No APFS')
        self.part['values']=[f'APFS {i+1}: {n/1e9:.2f} GB' for i,(o,n) in enumerate(self.parts)];self.part.current(0);self.open_partition()
    def clear_volume(self):
        self.rows.clear();self.stack.clear();self.volume=None;self.tree.delete(*self.tree.get_children())
    def close_container(self):
        self.clear_volume()
        try:
            if self.container:self.container.close()
        finally:
            self.container=None
            if self.view:self.view.close()
            self.view=None
    def open_partition(self):
        self.verify(True);i=self.part.current()
        if i<0:raise ValueError('Select APFS container')
        import pyfsapfs
        self.close_container();self.view=Slice(self.disk,*self.parts[i]);self.container=pyfsapfs.container();self.container.open_file_object(self.view,'r')
        names=[]
        for j in range(self.container.get_number_of_volumes()):
            v=self.container.get_volume(j);names.append(f'{j+1}: {v.get_name() or "Unnamed"}'+(' (locked)' if v.is_locked() else ''))
        self.vol['values']=names
        if names:self.vol.current(0)
        self.status.set('Choose a volume and browse.')
    def open_volume(self):
        self.verify(True);i=self.vol.current()
        if i<0:raise ValueError('Select volume')
        self.clear_volume();v=self.container.get_volume(i)
        if v.is_locked():
            pw=simpledialog.askstring('Unlock','Password (not persisted):',show='*')
            if pw is None:return
            try:v.set_password(pw);ok=v.unlock()
            finally:del pw
            if not ok:raise PermissionError('Unlock failed')
        e=v.get_root_directory()
        if e is None:raise ValueError('No root')
        self.volume=v;self.stack=[e];self.list_folder()
    def list_folder(self):
        self.verify(True);self.rows.clear();self.tree.delete(*self.tree.get_children())
        e=self.stack[-1];n=e.get_number_of_sub_file_entries()
        if n>100000:raise ValueError('Directory limit')
        for i in range(n):
            self.verify();f=e.get_sub_file_entry(i);m=f.get_file_mode()
            kind='Folder' if stat.S_ISDIR(m) else 'File' if stat.S_ISREG(m) else 'Other'
            name=f.get_name() or '(unnamed)';key=str(i);self.rows[key]=(name,kind,f)
            self.tree.insert('','end',iid=key,text=name,values=(kind,f.get_size() if kind=='File' else ''))
        self.status.set(f'{n} entries. Local session copies are deleted on close.')
    def selected(self):
        s=self.tree.selection()
        if not s:raise ValueError('Select a file')
        return self.rows[s[0]]
    def enter(self):
        n,k,f=self.selected()
        if k=='Folder':self.stack.append(f);self.list_folder()
    def up(self):
        if len(self.stack)>1:self.stack.pop();self.list_folder()
    def copy(self):
        self.verify(True);n,k,f=self.selected()
        if k!='File':raise ValueError('Regular files only')
        dest=self.ws.copy(f,n,self.verify)
        self.status.set('Verified temporary copy: '+str(dest))
        messagebox.showinfo('Local copy','Copied to the app-managed local workspace. Do not move it or open it with cloud-connected applications. It will be deleted on close or detected disconnect.')
    def close(self):
        errors=[]
        try:self.close_container()
        except Exception:errors.append('container')
        try:
            if self.disk:self.disk.close()
        except Exception:errors.append('disk')
        finally:self.disk=None
        try:self.ws.close()
        except Exception:errors.append('workspace')
        self.part.set('');self.part['values']=[];self.vol.set('');self.vol['values']=[];self.parts=[]
        if errors:
            self.status.set('Cleanup incomplete. Keep PC offline; retry close.');raise OSError('Cleanup incomplete')
        self.status.set('Source closed; local workspace removed. Eject using Windows.')
    def quit(self):
        try:self.close()
        except Exception:messagebox.showerror('Cleanup failed','Keep the PC offline, release local files and retry.');return
        self.root.destroy()

def main():
    if os.name!='nt':raise RuntimeError('Windows only')
    k,h=mutex()
    try:
        ws=Workspace(checked_base());offline();root=tk.Tk();App(root,ws)
        try:root.mainloop()
        finally:ws.close()
    finally:k.CloseHandle(h)

if __name__=='__main__':main()
