"""End-to-end: DICOM folder -> studies/<STUDY_ID>/{original,processed}/ per Contract 1."""
from __future__ import annotations

import json
import os
import traceback
from typing import Callable

import numpy as np

from . import __version__
from . import dicom_io as dio
from . import export as exp
from . import geometry as geo
from . import hu as hu_mod
from . import preprocess as pre

TILT_CORRECT_ABOVE_DEG = 0.5
OBLIQUE_RESAMPLE_ABOVE_DEG = 1.0


def assemble_volume(stored_sorted: np.ndarray, rep: dio.SeriesReport, isotropic_mm: float | None = None):
    """PURE function (no pydicom/nibabel): sorted stored pixels [i,j,k] + validated report -> HU volume in RAS+.
    Returns (hu_ras, affine_ras, notes)."""
    notes = {"gantry_tilt_deg": round(rep.gantry_tilt_deg, 3), "gantry_tilt_corrected": False,
             "oblique_resampled": False, "isotropic_resampled": False}
    hu, info = hu_mod.to_hu(stored_sorted, np.array(rep.slope), np.array(rep.intercept), rep.pad_value)
    notes.update(hu_info=info)
    n = hu.shape[2]
    A = geo.build_affine_ras(rep.iop, rep.sorted_ipps[0], rep.sorted_ipps[-1], rep.pixel_spacing, n)
    resampled = False
    if rep.gantry_tilt_deg > TILT_CORRECT_ABOVE_DEG or geo.obliquity_deg(A) > OBLIQUE_RESAMPLE_ABOVE_DEG:
        notes["gantry_tilt_corrected"] = rep.gantry_tilt_deg > TILT_CORRECT_ABOVE_DEG
        notes["oblique_resampled"] = geo.obliquity_deg(A) > OBLIQUE_RESAMPLE_ABOVE_DEG
        f, A = geo.resample_to_axis_aligned(hu, A, spacing=None, order=1, cval=hu_mod.HU_MIN)
        hu, resampled = _back_to_dtype(f, info["dtype"]), True
    hu, A = geo.reorient_to_ras(hu, A, max_oblique_deg=OBLIQUE_RESAMPLE_ABOVE_DEG + 0.5)
    if isotropic_mm:  # explicit request only; default keeps native voxels
        f, A = pre.make_isotropic(hu, A, None if isotropic_mm < 0 else isotropic_mm)
        hu, resampled = _back_to_dtype(f, info["dtype"]), True
        notes["isotropic_resampled"] = True
    notes["resampled"] = resampled
    return hu, A, notes


def _back_to_dtype(f, dtype):
    f = np.clip(f, hu_mod.HU_MIN, hu_mod.HU_MAX)
    return np.rint(f).astype(np.int16) if dtype == "int16" else f.astype(np.float32)


def process_study(dicom_dir: str, study_root: str, patient_id: str, study_id: str, *, series_uid: str | None = None,
                  scan_date: str | None = None, isotropic_mm: float | None = None, make_denoised: bool = False,
                  make_windowed: bool = True, is_synthetic: bool = False,
                  on_status: Callable[[str, str], None] | None = None) -> dict:
    """Run the full pipeline. Never raises for data problems: returns {'status','error_code','message',...}.
    Statuses: processed | validation_failed | failed."""
    say = on_status or (lambda s, m: None)
    out = {"status": "failed", "study_id": study_id, "warnings": [], "files": {}}
    try:
        say("validating", "scanning DICOM files")
        series, invalid = dio.scan_folder(dicom_dir)
        out["invalid_files"] = [{"path": os.path.relpath(p, dicom_dir), "reason": r} for p, r in invalid]
        uid, items = dio.select_series(series, series_uid=series_uid)
        headers = [h for _, h in items]
        rep = dio.validate_series(headers)
        out["series_uid"], out["warnings"] = uid, list(rep.warnings)
        if not rep.ok:
            out.update(status="validation_failed", error_code="invalid_series", message="; ".join(rep.problems))
            return out
        orig_dir = os.path.join(study_root, "original")
        processed_dir = os.path.join(study_root, "processed")
        os.makedirs(processed_dir, exist_ok=True)
        dio.preserve_originals([p for p, _ in items], orig_dir)

        say("processing", "reading pixels")
        paths_sorted = [items[i][0] for i in rep.order]
        stored = dio.load_stored_pixels(paths_sorted, rep.rows, rep.cols)
        hu, A, notes = assemble_volume(stored, rep, isotropic_mm)
        problems, warns = hu_mod.verify_hu(hu)
        out["warnings"] += warns
        if problems:
            out.update(status="validation_failed", error_code="hu_implausible", message="; ".join(problems))
            return out

        h0 = headers[0]
        date = scan_date or _fmt_date(getattr(h0, "StudyDate", None) or getattr(h0, "AcquisitionDate", None))
        slope_meta = {"slope": rep.slope[0] if len(set(rep.slope)) == 1 else "per_slice",
                      "intercept": rep.intercept[0] if len(set(rep.intercept)) == 1 else "per_slice"}
        return finalize_delivery(processed_dir, out, hu, A, notes, patient_id=patient_id, study_id=study_id,
                                 series_uid=uid, hu_rescale=slope_meta, scan_date=date,
                                 contrast_phase=rep.contrast_phase, slice_thickness_mm=rep.slice_thickness_mm,
                                 is_synthetic=is_synthetic, make_windowed=make_windowed, make_denoised=make_denoised,
                                 report_extra={"series": {"uid": uid, "slices": rep.n_files, "slice_stats": rep.slice_stats}})
    except dio.DicomValidationError as e:
        out.update(status="validation_failed", error_code=e.code, message=e.message)
        return out
    except Exception as e:  # keep the API alive; the traceback goes to the log file next to the study
        os.makedirs(study_root, exist_ok=True)
        with open(os.path.join(study_root, "error.log"), "w") as f:
            f.write(traceback.format_exc())
        out.update(status="failed", error_code="unexpected_error", message=f"{type(e).__name__}: {e}")
        return out


def _fmt_date(s) -> str | None:
    s = str(s or "")
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if len(s) == 8 and s.isdigit() else None


def finalize_delivery(processed_dir, out, hu, A, notes, *, patient_id, study_id, series_uid, hu_rescale, scan_date,
                      contrast_phase, slice_thickness_mm, is_synthetic=False, make_windowed=True,
                      make_denoised=False, report_extra=None) -> dict:
    """Shared by DICOM and NIfTI input: write ct_volume.nii.gz + ct_metadata.json (+ derived copies),
    then re-read the delivery and check it against Contract 1. Mutates and returns `out`."""
    prepro = {"denoised": False, "resampled": bool(notes.get("resampled")), "windowed": False,
              "clipped_range_hu": [hu_mod.HU_MIN, hu_mod.HU_MAX]}
    meta = exp.build_metadata(
        patient_id=patient_id, study_id=study_id, series_uid=series_uid, data=hu, affine=A,
        hu_slope_intercept=hu_rescale, scan_date=scan_date, contrast_phase=contrast_phase,
        slice_thickness_mm=slice_thickness_mm, preprocessing=prepro, is_synthetic=is_synthetic,
        extras=notes, version=__version__)
    exp.write_nifti(os.path.join(processed_dir, "ct_volume.nii.gz"), hu, A, hu.dtype)
    exp.write_metadata(processed_dir, meta)
    out["files"]["ct_volume"] = "processed/ct_volume.nii.gz"
    out["files"]["ct_metadata"] = "processed/ct_metadata.json"
    derived = {}
    if make_windowed:  # separate file, never the primary
        exp.write_nifti(os.path.join(processed_dir, "ct_volume_windowed.nii.gz"), pre.window(hu), A, np.float32)
        out["files"]["ct_volume_windowed"] = "processed/ct_volume_windowed.nii.gz"
    if make_denoised:
        d = pre.denoise(hu, sigma_mm=0.7, spacing=geo.voxel_spacing(A))
        cmp = pre.compare_volumes(hu, A, d, A, stone_hu=300.0)
        ok, why = pre.acceptable(cmp)
        derived["denoise_comparison"], derived["denoise_acceptable"], derived["denoise_reasons"] = cmp, ok, why
        exp.write_nifti(os.path.join(processed_dir, "ct_volume_denoised.nii.gz"), d, A, np.float32)
        out["files"]["ct_volume_denoised"] = "processed/ct_volume_denoised.nii.gz"
    problems, warns = exp.validate_delivery(processed_dir)
    out["warnings"] += warns
    with open(os.path.join(processed_dir, "processing_report.json"), "w") as f:
        json.dump({**(report_extra or {}), "notes": notes, "derived": derived, "warnings": out["warnings"],
                   "delivery_problems": problems}, f, indent=2, default=str)
    if problems:
        out.update(status="failed", error_code="delivery_invalid", message="; ".join(problems))
        return out
    out.update(status="processed", shape=list(hu.shape), spacing_mm=meta["voxel_spacing_mm"])
    return out


def process_nifti(nifti_path: str, study_root: str, patient_id: str, study_id: str, *, slope: float = 1.0,
                  intercept: float = 0.0, scan_date: str | None = None, contrast_phase: str = "unknown",
                  isotropic_mm: float | None = None, make_windowed: bool = True, make_denoised: bool = False,
                  is_synthetic: bool = False) -> dict:
    """Import an existing 3D CT NIfTI (e.g. a public dataset) into the same delivery format as DICOM input.
    NIfTI world space is already RAS+, so there is no LPS flip. Values must be (or be rescaled to) HU:
    pass slope/intercept if the dataset documents them. Returns the same result dict as process_study."""
    import shutil
    out = {"status": "failed", "study_id": study_id, "warnings": [], "files": {}}
    try:
        nib = exp._nib()
        img = nib.load(nifti_path)
        data = np.asanyarray(img.dataobj)
        if data.ndim == 4 and data.shape[3] == 1:
            data = data[..., 0]
        if data.ndim != 3:
            out.update(status="validation_failed", error_code="not_3d", message=f"expected a 3D volume, got shape {data.shape}")
            return out
        if int(img.header["sform_code"]) == 0 and int(img.header["qform_code"]) == 0:
            out.update(status="validation_failed", error_code="no_spatial_transform",
                       message="NIfTI has no sform/qform (blank header): physical size/orientation unknown")
            return out
        A = np.array(img.get_sform() if int(img.header["sform_code"]) > 0 else img.get_qform(), dtype=float)
        sp = geo.voxel_spacing(A)
        if np.any(sp <= 0) or np.any(sp >= 10):
            out.update(status="validation_failed", error_code="bad_spacing", message=f"implausible voxel spacing {sp.tolist()}")
            return out
        orig_dir, processed_dir = os.path.join(study_root, "original"), os.path.join(study_root, "processed")
        os.makedirs(processed_dir, exist_ok=True)
        os.makedirs(orig_dir, exist_ok=True)
        dest = os.path.join(orig_dir, os.path.basename(nifti_path))
        if os.path.abspath(dest) != os.path.abspath(nifti_path):
            shutil.copy2(nifti_path, dest)
        dio.preserve_originals([dest], orig_dir)
        hu, info = hu_mod.to_hu(data, slope, intercept)
        notes = {"source_format": "nifti", "hu_info": info, "input_dtype": str(data.dtype), "oblique_resampled": False,
                 "gantry_tilt_deg": 0.0, "gantry_tilt_corrected": False, "isotropic_resampled": False}
        if str(data.dtype).startswith("float") and info["dtype"] == "int16":
            notes["rounded_to_int16"] = True
        resampled = False
        if geo.obliquity_deg(A) > OBLIQUE_RESAMPLE_ABOVE_DEG:
            f, A = geo.resample_to_axis_aligned(hu, A, order=1, cval=hu_mod.HU_MIN)
            hu, resampled, notes["oblique_resampled"] = _back_to_dtype(f, info["dtype"]), True, True
        hu, A = geo.reorient_to_ras(hu, A, max_oblique_deg=OBLIQUE_RESAMPLE_ABOVE_DEG + 0.5)
        if isotropic_mm:
            f, A = pre.make_isotropic(hu, A, None if isotropic_mm < 0 else isotropic_mm)
            hu, resampled, notes["isotropic_resampled"] = _back_to_dtype(f, info["dtype"]), True, True
        notes["resampled"] = resampled
        problems, warns = hu_mod.verify_hu(hu)
        out["warnings"] += warns
        if problems:
            out.update(status="validation_failed", error_code="hu_implausible",
                       message="; ".join(problems) + " (if the dataset stores scaled values, pass slope/intercept)")
            return out
        out["warnings"].append("contrast phase and scan date are not in NIfTI files: set them explicitly if known")
        return finalize_delivery(processed_dir, out, hu, A, notes, patient_id=patient_id, study_id=study_id,
                                 series_uid="NIFTI-IMPORT", hu_rescale={"slope": slope, "intercept": intercept},
                                 scan_date=scan_date, contrast_phase=contrast_phase,
                                 slice_thickness_mm=float(geo.voxel_spacing(A)[2]), is_synthetic=is_synthetic,
                                 make_windowed=make_windowed, make_denoised=make_denoised)
    except Exception as e:
        os.makedirs(study_root, exist_ok=True)
        with open(os.path.join(study_root, "error.log"), "w") as f:
            f.write(traceback.format_exc())
        out.update(status="failed", error_code="unexpected_error", message=f"{type(e).__name__}: {e}")
        return out
