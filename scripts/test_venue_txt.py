"""Regression checks for the Windows SU4SV by-layer TXT profile."""
from pathlib import Path
import tempfile
import unittest
import venue


def triangles(n):
    return [[[i, 0, 0], [i+0.5, 0, 0], [i, 1, 0]] for i in range(n)]


class ExportTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'Venue.txt'

    def test_metric_sample(self):
        venue.txtwrite(self.path, {'Deck': triangles(1)}, 'su4sv')
        expected = [
            '"; Exported by SU4SV v7.0"', '"; Venue"',
            '";   using Outside is front (white)"', '";   using Name By Layer"',
            '";   using Visible Entities"', '";"', '";"', '";"', '"; LengthUnit","m"', '";"',
            '"Label","Deck 1"', '0.0,1.0,0.0', '0.5,0.0,0.0', '0.0,0.0,0.0', '";"'
        ]
        self.assertEqual(self.path.read_bytes(), ('\r\n'.join(expected)+'\r\n').encode())
        with self.assertRaises(FileExistsError):
            venue.txtwrite(self.path, {'Deck': triangles(2)}, 'su4sv')

    def test_numbering_and_groups(self):
        src = {'Z': triangles(107), 'Deck': triangles(8), 'Apron': triangles(9)}
        report = venue.txtwrite(self.path, src, 'su4sv')
        self.assertEqual((report['group_count'],report['face_count']), (3,124))
        labels = [s for s in self.path.read_text().splitlines() if s.startswith('"Label"')]
        self.assertEqual(labels[0], '"Label","Apron 01"')
        self.assertEqual(labels[8:10], ['"Label","Apron 09"', '"Label","Deck 1"'])
        self.assertEqual(labels[17], '"Label","Z 001"')
        self.assertEqual(labels[-1], '"Label","Z 107"')
        venue.equal(src, venue.txtread(self.path))

    def test_ccw(self):
        src = {'Floor': triangles(1)}
        venue.txtwrite(self.path, src, 'ccw')
        self.assertEqual(src, venue.txtread(self.path, 'ccw'))
        self.assertEqual(src['Floor'][0][::-1], venue.txtread(self.path)['Floor'][0])

    def test_malformed(self):
        venue.txtwrite(self.path, {'Deck': triangles(2)}, 'su4sv')
        good = self.path.read_bytes()
        for bad in [good.replace(b'v7.0', b'v0.0'), good.replace(b'"m"',b'"mm"'),
                    good.replace(b'\r\n',b'\n'), good.replace(b'Deck 2',b'Deck 1'),
                    good.replace(b'Deck ',b'Deck 000'), good.replace(b'0.5',b'nan'),
                    good.replace(b'0.5,0.0,0.0',b'0.5,0.0'), good[:-5],
                    good.replace(b'0.5,0.0,0.0\r\n',b'')]:
            with self.subTest(data=bad):
                self.path.write_bytes(bad)
                with self.assertRaises(ValueError):
                    venue.check_txt_format(self.path)

    def test_legacy_geometry(self):
        old = ['"; Venue geometry"', '"; su4sv winding"', '";   using Name By Layer"',
               '";"', '"; LengthUnit","m"', '";"', '"Label","Deck 0001"',
               '0,1,0','0.5,0,0','0,0,0','";"']
        self.path.write_bytes(('\r\n'.join(old)+'\r\n').encode())
        self.assertEqual(venue.txtread(self.path), {'Deck': triangles(1)})
        with self.assertRaises(ValueError):
            venue.check_txt_format(self.path)


if __name__ == '__main__':
    unittest.main()
