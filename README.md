# SurgiTwin - Member 2 workspace (AI Segmentation & 3D Reconstruction)

## Status
- [x] Step 1: contracts (docs/01-03, schemas/)
- [x] Step 2: synthetic test case + CT input validator
- [ ] Step 3: reconstruction package (load -> kidneys -> stones -> mesh -> optimise -> GLB -> evaluate)
- [ ] Step 4: tests
- [ ] Step 5: patient_model_TEST/ hand-off to Member 3

## Quick start
    pip install nibabel numpy scipy scikit-image
    python tools/make_synthetic_case.py --out test_data/synthetic_case_001
    python tools/validate_ct_input.py test_data/synthetic_case_001

Synthetic data is NOT patient data. Replace with Member 1's output when available;
run validate_ct_input.py on it first.
