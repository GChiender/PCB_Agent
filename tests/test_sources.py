import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from cloud import sources


class SourceTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name) / 'out'
        self.payload = b'%PDF-1.7\n1 0 obj\nendobj\n%%EOF\n'

    def entry(self, data, path='datasheets/test.pdf', commit=None):
        return dict(
            path=path,
            url='https://example.invalid/' + path,
            commit=commit,
            bytes=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
        )

    def test_collect_resume_and_verify(self):
        entry = self.entry(self.payload)
        with (
            patch.object(sources, 'FILES', [entry], create=True),
            patch('urllib.request.urlopen', return_value=io.BytesIO(self.payload)) as get,
        ):
            manifest = sources.collect(self.root)
            self.assertIn('files', manifest)
            self.assertEqual(manifest['files'], [entry])
            self.assertEqual(json.loads((self.root / 'source-manifest.json').read_text()), manifest)
            self.assertEqual(sources.collect(self.root), manifest)
            self.assertEqual(sources.collect(self.root, verify_only=True), manifest)
            self.assertEqual(get.call_count, 1)
            (self.root / entry['path']).write_bytes(self.payload.replace(b'1.7', b'1.5'))
            with self.assertRaises(ValueError):
                sources.collect(self.root, verify_only=True)
            with self.assertRaises(ValueError):
                sources.collect(self.root)
            self.assertEqual(get.call_count, 1)

    def test_bad_download_is_not_published(self):
        for data in (b'<html>forbidden</html>', b'%PDF-1.7\ntruncated'):
            with self.subTest(data=data):
                entry = self.entry(data)
                with (
                    patch.object(sources, 'FILES', [entry], create=True),
                    patch('urllib.request.urlopen', return_value=io.BytesIO(data)),
                ):
                    with self.assertRaises(ValueError):
                        sources.collect(self.root)
                    self.assertFalse((self.root / entry['path']).exists())
                    self.assertFalse((self.root / 'source-manifest.json').exists())

    def test_wrong_commit_is_not_published(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as zf:
            zf.comment = b'c' * 40
            zf.writestr('p-000/README.md', 'example')
        entry = self.entry(buf.getvalue(), 'archives/p.zip', 'a' * 40)
        with (
            patch.object(sources, 'FILES', [entry], create=True),
            patch('urllib.request.urlopen', return_value=io.BytesIO(buf.getvalue())),
        ):
            with self.assertRaises(ValueError):
                sources.collect(self.root)
            self.assertFalse((self.root / entry['path']).exists())

    def test_reject_symlink_target(self):
        self.root.mkdir()
        (self.root / 'datasheets').symlink_to(self.root.parent)
        with patch.object(sources, 'FILES', [self.entry(self.payload)], create=True):
            with self.assertRaises(ValueError):
                sources.collect(self.root)

    def test_retry_short_read_and_timeout(self):
        entry = self.entry(self.payload)
        responses = [io.BytesIO(self.payload[:4]), TimeoutError(), io.BytesIO(self.payload)]
        with (
            patch.object(sources, 'FILES', [entry]),
            patch('time.sleep'),
            patch('urllib.request.urlopen', side_effect=responses) as get,
        ):
            sources.collect(self.root)
            self.assertEqual(get.call_count, 3)
            self.assertEqual((self.root / entry['path']).read_bytes(), self.payload)

    def test_orphan_file_is_not_accepted(self):
        self.root.mkdir()
        (self.root / 'user-file.txt').write_text('private example')
        with (
            patch.object(sources, 'FILES', [self.entry(self.payload)]),
            patch('urllib.request.urlopen') as get,
        ):
            with self.assertRaises(ValueError):
                sources.collect(self.root)
            get.assert_not_called()
            self.assertFalse((self.root / 'source-manifest.json').exists())
