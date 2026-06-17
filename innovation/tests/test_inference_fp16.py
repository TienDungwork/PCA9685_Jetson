"""Tests for FP16 autocast fallback helpers."""

from src.pose.inference import _is_dtype_mismatch_error


def test_is_dtype_mismatch_error():
    assert _is_dtype_mismatch_error(RuntimeError("expected scalar type Float but found Half"))
    assert not _is_dtype_mismatch_error(RuntimeError("CUDA out of memory"))
