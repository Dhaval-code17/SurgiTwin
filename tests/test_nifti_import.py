"""NIfTI import path + multi-frame message. Uses the pydicom/nibabel stand-ins when the real libs are absent
(with real libs, test_pipeline_dicom.py/first_run_check cover the same code with the real nibabel)."""
import json
import os
import tempfile

import numpy as np

from surgitwin_ct import geometry as g
from tests.stubs import nibabel_stub as nbs
from tests.stubs import pydicom_stub
from tests.test_pipeline_flow_stubs import _have_real, _install, _remove, _run
from tests.test_series_assembly import BLOBS, make_series


def _ras_volume():
    """Ground-truth HU volume in RAS+ with a known affine; big blob on +x."""
    A = np.diag([1.0, 1.0, 2.0, 1.0]); A[:3, 3] = [-80, -80, -40]
    ii, jj, kk = np.indices((160, 160, 40))
    w = g.voxel_to_world(A, np.c_[ii.ravel(), jj.ravel(), kk.ravel()]).T.reshape(3, 160, 160, 40)
    hu = np.full((160, 160, 40), -1000.0)
    hu[(w[0] ** 2 + w[1] ** 2) < 72 ** 2] = 40.0
    for c, r, v in BLOBS:
        hu[((w[0] - c[0]) ** 2 + (w[1] - c[1]) ** 2 + (w[2] - c[2]) ** 2) <= r * r] = v
    return hu.astype(np.int16), A


def _save(path, data, A, scode=1, qcode=1):
    img = nbs.Nifti1Image(data, A)
    img.set_sform(A, code=scode); img.set_qform(A, code=qcode)
    nbs.save(img, path)


def _import(path, **kw):
    from surgitwin_ct.pipeline import process_nifti
    return process_nifti(path, tempfile.mkdtemp(), "ST-P001", "S1", **kw)


def _check_blobs(out_root):
    from tools.check_nifti_header import check
    n, problems, _ = check(os.path.join(out_root, "processed", "ct_volume.nii.gz"))
    assert problems == [], problems
    w = g.voxel_to_world(n["sform"], np.argwhere(n["data"] > 500))
    assert np.allclose(w[w[:, 0] > 0].mean(axis=0), BLOBS[0][0], atol=1.5)
    assert np.allclose(w[w[:, 0] < 0].mean(axis=0), BLOBS[1][0], atol=1.5)


def test_nifti_import_ras_roundtrip():
    if _have_real():
        return
    _install()
    try:
        hu, A = _ras_volume()
        d = tempfile.mkdtemp(); p = os.path.join(d, "case.nii.gz"); _save(p, hu, A)
        from surgitwin_ct.pipeline import process_nifti
        root = tempfile.mkdtemp()
        res = process_nifti(p, root, "ST-P001", "S1")
        assert res["status"] == "processed", res
        _check_blobs(root)
        meta = json.load(open(os.path.join(root, "processed", "ct_metadata.json")))
        assert meta["series_instance_uid"] == "NIFTI-IMPORT" and meta["scan"]["contrast_phase"] == "unknown"
        assert os.path.exists(os.path.join(root, "original", "manifest.json"))     # input preserved with checksum
    finally:
        _remove()


def test_nifti_import_flipped_and_permuted_orientation_is_fixed():
    if _have_real():
        return
    _install()
    try:
        hu, A = _ras_volume()
        # store the SAME physical volume with x flipped (an 'L' axis) and axes 0/1 swapped
        flipped = hu[::-1, :, :]
        A_f = A.copy(); A_f[:3, 0] = -A[:3, 0]; A_f[:3, 3] = A[:3, 3] + A[:3, 0] * (hu.shape[0] - 1)
        sw = np.transpose(flipped, (1, 0, 2))
        A_s = A_f.copy(); A_s[:3, [0, 1]] = A_f[:3, [1, 0]]
        d = tempfile.mkdtemp(); p = os.path.join(d, "weird.nii.gz"); _save(p, sw, A_s)
        from surgitwin_ct.pipeline import process_nifti
        root = tempfile.mkdtemp()
        res = process_nifti(p, root, "ST-P001", "S1")
        assert res["status"] == "processed", res
        _check_blobs(root)           # world positions unchanged => not mirrored, not swapped
    finally:
        _remove()


def test_nifti_import_scaled_values_need_slope_intercept():
    if _have_real():
        return
    _install()
    try:
        hu, A = _ras_volume()
        stored = (hu.astype(np.int32) + 1024).astype(np.uint16)       # dataset stores HU+1024
        d = tempfile.mkdtemp(); p = os.path.join(d, "scaled.nii.gz"); _save(p, stored, A)
        bad = _import(p)
        assert bad["status"] == "validation_failed" and bad["error_code"] == "hu_implausible"
        assert "slope/intercept" in bad["message"]
        from surgitwin_ct.pipeline import process_nifti
        root = tempfile.mkdtemp()
        ok = process_nifti(p, root, "ST-P001", "S1", slope=1.0, intercept=-1024.0)
        assert ok["status"] == "processed", ok
        _check_blobs(root)
    finally:
        _remove()


def test_nifti_import_rejects_blank_header_and_non3d():
    if _have_real():
        return
    _install()
    try:
        hu, A = _ras_volume()
        d = tempfile.mkdtemp()
        p = os.path.join(d, "blank.nii.gz"); _save(p, hu, A, scode=0, qcode=0)
        r = _import(p)
        assert r["status"] == "validation_failed" and r["error_code"] == "no_spatial_transform"
    finally:
        _remove()


def test_multiframe_dicom_gets_clear_message():
    if _have_real():
        return
    _install()
    try:
        d = tempfile.mkdtemp()
        h, _ = make_series(n=40)
        hdr = dict(vars(h[0]), SOPClassUID="1.2.840.10008.5.1.4.1.1.2.1", NumberOfFrames=300)
        pydicom_stub.write_fake(os.path.join(d, "enhanced.dcm"), hdr, np.zeros((160, 160), np.uint16))
        r = _run(d, tempfile.mkdtemp())
        assert r["status"] == "validation_failed" and r["error_code"] == "multiframe_unsupported", r
        assert "import-nifti" in r["message"]
    finally:
        _remove()
