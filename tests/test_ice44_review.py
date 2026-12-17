import unittest
from ice44.review import path_length


class Splice(unittest.TestCase):
    def test_xy_not_replaced_by_declared_wire_length(self):
        anchors = ((0.0, 0.0), (3.0, 4.0))
        path = [([(0.0, 0.0), (3.0, 0.0)], 0.11938), ([(3.0, 0.0), (3.0, 4.0)], 0.14986)]
        self.assertEqual(path_length(path, anchors), 7.0)
        for pts, width in [
            ([(3.0, 0.0), (3.0, 4.0)], 0.3),
            ([(3.0, 1.0), (3.0, 4.0)], 0.14986),
            ([(3.0, 0.0), (3.0, 5.0)], 0.14986),
            ([(3.0, 0.0), (3.0, 0.0), (3.0, 4.0)], 0.14986),
            ([(3.0, 0.0), (3.0, 4.0)], 0.11938),
        ]:
            with self.assertRaises(ValueError):
                path_length([path[0], (pts, width)], anchors)
        with self.assertRaises(ValueError):
            path_length(path, anchors[::-1])
