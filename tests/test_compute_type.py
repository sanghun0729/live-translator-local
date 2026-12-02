import unittest

from engine import compute_type


class ComputeTypeTests(unittest.TestCase):
    def test_cuda_keeps_mixed_precision_when_available(self):
        self.assertEqual(compute_type("cuda", {"float16", "int8_float16"}), "int8_float16")

    def test_blackwell_uses_fp16_when_int8_is_disabled(self):
        self.assertEqual(compute_type("cuda", {"float16", "float32", "bfloat16"}), "float16")

    def test_cuda_without_fp16_reports_error(self):
        with self.assertRaisesRegex(RuntimeError, "NVIDIA"):
            compute_type("cuda", {"float32"})

    def test_cpu_translation_uses_int8(self):
        self.assertEqual(compute_type("cpu", {"float32", "int8"}), "int8")
