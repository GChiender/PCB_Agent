"""Portable evidence must be usable without the private database or original drawings."""
import sys, io, tempfile, unittest
from pathlib import Path
from zipfile import ZipFile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import hub, package

class Portable(unittest.TestCase):
    def test_lookups_do_not_return_irrelevant_cards(self):
        self.assertEqual([c['id'] for c in hub.find('usb28')], ['USB28'])
        self.assertEqual(hub.find('USB99'), [])
        self.assertEqual(hub.find('   '), [])
        self.assertEqual(hub.find('还没有收录的药品'), [])
        self.assertIn('USB44',[c['id'] for c in hub.find('2805 5805')])
    def test_allowlist(self):
        self.assertEqual(len(package.KICAD),37)
        self.assertEqual(len(package.FILES),len(set(package.FILES)))
        self.assertNotIn(package.FULL, package.FILES)
        self.assertFalse(any(p.endswith(('.sqlite','.vtt','.mp4','.webm','.prl')) for p in package.FILES))
        self.assertEqual(sum(p.endswith('.pdf') for p in package.FILES),2)
    def test_extra_member_rejected(self):
        with tempfile.TemporaryDirectory() as work:
            p=Path(work)/'test.zip'
            package.writezip(p,{'demo.txt':b'1'})
            with ZipFile(p,'a') as z:
                z.writestr('unexpected.txt',b'1')
            with self.assertRaises(ValueError):
                package.checkzip(p,{'demo.txt':b'1'})
    def test_link_rejected(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)
            (root/'other').write_bytes(b'X')
            (root/'linked').symlink_to('other')
            with self.assertRaises(ValueError):
                package.content(root,'linked')
