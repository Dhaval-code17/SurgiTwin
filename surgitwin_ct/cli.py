"""python -m surgitwin_ct.cli process <dicom_dir> --patient-id ST-P001 --study-id STUDY-001 --out studies/"""
import argparse
import json
import os
import sys

from .pipeline import process_nifti, process_study


def main(argv=None):
    ap = argparse.ArgumentParser(prog="surgitwin_ct")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("process", help="DICOM folder -> processed/ct_volume.nii.gz + ct_metadata.json")
    p.add_argument("dicom_dir")
    p.add_argument("--patient-id", required=True)
    p.add_argument("--study-id", required=True)
    p.add_argument("--out", default="studies")
    p.add_argument("--series-uid")
    p.add_argument("--isotropic-mm", type=float, help="resample to isotropic voxels (negative = smallest spacing)")
    p.add_argument("--denoised", action="store_true", help="also write ct_volume_denoised.nii.gz")
    p.add_argument("--synthetic", action="store_true")
    n = sub.add_parser("import-nifti", help="import an existing 3D CT NIfTI (e.g. public dataset) into the same delivery format")
    n.add_argument("nifti"); n.add_argument("--patient-id", required=True); n.add_argument("--study-id", required=True)
    n.add_argument("--out", default="studies")
    n.add_argument("--slope", type=float, default=1.0, help="value * slope + intercept = HU (default 1)")
    n.add_argument("--intercept", type=float, default=0.0)
    n.add_argument("--scan-date"); n.add_argument("--contrast", default="unknown")
    n.add_argument("--isotropic-mm", type=float); n.add_argument("--synthetic", action="store_true")
    v = sub.add_parser("validate", help="check a processed/ folder against Contract 1")
    v.add_argument("folder")
    a = ap.parse_args(argv)
    if a.cmd == "validate":
        from .export import validate_delivery
        probs, warns = validate_delivery(a.folder)
        for w in warns: print("WARN :", w)
        for x in probs: print("FAIL :", x)
        print("RESULT:", "PASS" if not probs else "FAIL")
        return 1 if probs else 0
    if a.cmd == "import-nifti":
        res = process_nifti(a.nifti, os.path.join(a.out, a.study_id), a.patient_id, a.study_id, slope=a.slope,
                            intercept=a.intercept, scan_date=a.scan_date, contrast_phase=a.contrast,
                            isotropic_mm=a.isotropic_mm, is_synthetic=a.synthetic)
        print(json.dumps(res, indent=2, default=str))
        return 0 if res["status"] == "processed" else 1
    res = process_study(a.dicom_dir, os.path.join(a.out, a.study_id), a.patient_id, a.study_id,
                        series_uid=a.series_uid, isotropic_mm=a.isotropic_mm, make_denoised=a.denoised,
                        is_synthetic=a.synthetic, on_status=lambda s, m: print(f"[{s}] {m}"))
    print(json.dumps(res, indent=2, default=str))
    return 0 if res["status"] == "processed" else 1


if __name__ == "__main__":
    sys.exit(main())
