import hashlib
import io
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "system"))
import orbital


class Download(unittest.TestCase):
    def test_install(self):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, 'w') as z:
            z.writestr('index.html', b'game')
        data = stream.getvalue()
        with tempfile.TemporaryDirectory() as tmp, patch.multiple(
                orbital, SIZE=len(data), SHA=hashlib.sha256(data).hexdigest(), archive=None
        ), patch.object(orbital, 'fetch') as fetch:
            folder = Path(tmp)
            for bad in [data[:-1], data+b'!', b'!'+data[1:]]:
                fetch.return_value = bad
                with self.assertRaises(ValueError):
                    orbital.install(folder)
                self.assertFalse(list(folder.iterdir()))
            fetch.return_value = data
            with patch.object(Path, 'replace', side_effect=OSError):
                with self.assertRaises(OSError):
                    orbital.install(folder)
            self.assertIsNone(orbital.archive)
            self.assertFalse(list(folder.iterdir()))
            orbital.install(folder)
            orbital.archive = None
            orbital.restore(folder)
            self.assertEqual(orbital.archive.read('index.html'), b'game')
            (folder / orbital.NAME).write_bytes(b'broken')
            orbital.restore(folder)
            self.assertIsNone(orbital.archive)


if __name__ == '__main__':
    unittest.main()
