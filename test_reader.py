import io, stat, tempfile, unittest
from pathlib import Path
from private_apfs import Slice, Workspace, require_readonly, require_write_protected, safe_name
class Entry:
    def get_file_mode(self):return stat.S_IFREG|0o600
    def get_size(self):return 3
    def read_buffer_at_offset(self,n,o):return b'abc'[o:o+n]
class Source:
    size=5
    def read_at(self,o,n):return b'abcde'[o:o+n]
class SafetyTests(unittest.TestCase):
    def test_readonly(self):
        for r in ({},{'IsReadOnly':False},{'IsReadOnly':1}):
            with self.assertRaises(PermissionError):require_readonly(r)
        require_readonly({'IsReadOnly':True})
    def test_device_guard(self):
        for a,b in ((True,0),(False,5),(False,0),(True,19)):
            with self.assertRaises(PermissionError):require_write_protected(a,b)
        require_write_protected(False,19)
    def test_slice(self):
        s=Slice(Source(),1,3);self.assertEqual(s.read(),b'bcd');self.assertFalse(s.writable())
        with self.assertRaises(io.UnsupportedOperation):s.write(b'x')
        with self.assertRaises(io.UnsupportedOperation):s.truncate()
    def test_names(self):
        for n in ('..','a/b','CON.txt','a:ads','x.','x\\y'):
            with self.assertRaises(ValueError):safe_name(n)
    def test_cleanup(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);original=base/'keep.txt';original.write_bytes(b'keep')
            w=Workspace(base);w.start();p=w.copy(Entry(),'test.txt');self.assertEqual(p.read_bytes(),b'abc')
            with self.assertRaises(FileExistsError):w.copy(Entry(),'test.txt')
            w.close();self.assertFalse(w.path.exists());self.assertEqual(original.read_bytes(),b'keep')
    def test_recovery(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);w=Workspace(base);w.start();w.copy(Entry(),'test.txt');w2=Workspace(base);self.assertFalse(w2.path.exists())
    def test_failed_copy(self):
        class Broken(Entry):
            def get_size(self):return 10
        with tempfile.TemporaryDirectory() as d:
            w=Workspace(Path(d));w.start()
            with self.assertRaises(OSError):w.copy(Broken(),'broken.txt')
            self.assertFalse((w.path/'broken.txt').exists());w.close()
if __name__=='__main__':unittest.main()
