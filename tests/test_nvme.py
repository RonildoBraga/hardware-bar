import struct
import unittest
from unittest.mock import patch

from _common import IS_WINDOWS

if IS_WINDOWS:
    from bar import nvme


def descriptor(model):
    return struct.pack("<16xI16x", 36) + model.encode("ascii") + b"  \0"


def sensors(*rows):
    return struct.pack("<12xH10x", len(rows)) + b"".join(
        struct.pack("<Hh12x", index, value) for index, value in rows
    )


@unittest.skipUnless(IS_WINDOWS, "Requires Windows native APIs")
class NvmeTests(unittest.TestCase):
    def test_letters_use_disk_numbers_and_ignore_nonfixed_or_unreadable_volumes(self):
        with (patch.object(nvme, "_kernel") as kernel,
              patch.object(nvme, "_query") as query):
            kernel.GetLogicalDrives.return_value = sum(1 << i for i in range(2, 8))
            kernel.GetDriveTypeW.side_effect = [3, 3, 2, 3, 3, 3]
            kernel.CreateFileW.return_value = 42
            query.side_effect = [struct.pack("<III", 7, n, 1) for n in [0, 2, 1, 0]] + [b""]
            self.assertEqual(nvme.drive_letters(), {0:"C:", 2:"D:", 1:"F:"})
            self.assertEqual(kernel.CloseHandle.call_count, 5)

    def test_only_valid_composite_temperature_is_used(self):
        self.assertEqual(nvme._temperature(sensors((1, 78), (0, 44))), 44)
        for data in (b"", sensors(), sensors((1, 55)), sensors((0, -32768)),
                     sensors((0, 655)), sensors((0, 42))[:-1]):
            self.assertIsNone(nvme._temperature(data))

    def test_missing_product_id(self):
        for data in (b"", bytes(40), struct.pack("<16xI16x", 4096)):
            self.assertEqual(nvme._product_id(data), "")

    def test_activity_needs_two_valid_samples_and_resets_with_counters(self):
        reader = nvme.NvmeSensors({})
        def sample(idle, timestamp):
            return reader._activity("P2", struct.pack("<32xq16xq", idle, timestamp))
        self.assertIsNone(sample(10, 100))
        self.assertEqual(sample(85, 200), 25)
        self.assertIsNone(sample(0, 300))
        self.assertIsNone(sample(0, 300))
        self.assertEqual(sample(0, 400), 100)
        self.assertIsNone(reader._activity("P2", b""))
        self.assertIsNone(sample(10, 500))

    def test_model_matching_survives_renumbering_and_drops_missing_sensors(self):
        reader = nvme.NvmeSensors({"MODEL1": "P2", "MODEL2": "T500"})
        names = ["PhysicalDrive0", "PhysicalDrive3"]
        products = dict(zip(names, ["MODEL2", "MODEL1"]))
        temperatures = {"MODEL1": 49, "MODEL2": 44}

        def query(path, code, request=None):
            if code == nvme._PERFORMANCE:
                return b""
            if request == nvme._DEVICE:
                return descriptor(products[path])
            return sensors((0, temperatures[products[path]]))

        with (patch.object(nvme, "_kernel") as kernel,
              patch.object(nvme, "_drives", return_value=names),
              patch.object(nvme, "_query", side_effect=query),
              patch.object(nvme.time, "monotonic", side_effect=[100, 101, 105, 106])):
            kernel.CreateFileW.side_effect = lambda path, *_: path.split("\\")[-1]
            self.assertEqual(reader.sample(), {"P2": (49, None), "T500": (44, None)})
            self.assertEqual(reader.numbers, {"P2": 3, "T500": 0})
            products.update(dict(zip(names, ["MODEL1", "MODEL2"])))
            temperatures.update(MODEL1=51, MODEL2=-32768)
            self.assertEqual(reader.sample(), {"P2": (49, None), "T500": (44, None)})
            self.assertEqual(reader.sample(), {"P2": (51, None), "T500": (None, None)})
            products[names[0]] = "OTHER"
            self.assertNotIn("P2", reader.sample())
            self.assertNotIn("P2", reader.numbers)
            self.assertEqual(kernel.CloseHandle.call_count, 8)


if __name__ == "__main__":
    unittest.main()
