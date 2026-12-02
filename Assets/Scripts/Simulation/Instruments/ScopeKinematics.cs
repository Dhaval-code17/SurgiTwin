using UnityEngine;

namespace SurgiTwin.Simulation.Instruments
{
    /// <summary>
    /// Shape of the bending section: a circular arc in the local Y-Z plane of the base frame.
    /// Positive articulation bends the tip toward the base frame's local +Y (up).
    /// Used by both ScopeController (tip pose) and ScopeShaftMesh (drawing), so they always agree.
    /// </summary>
    public static class ScopeKinematics
    {
        /// <param name="basePos">World position where the bending section starts.</param>
        /// <param name="baseRot">World rotation there (forward = shaft direction, up = bend direction).</param>
        /// <param name="bendLength">Length of the bending section in metres.</param>
        /// <param name="articulationDeg">Total bend angle at the tip, in degrees.</param>
        /// <param name="s">Distance along the bending section (0 .. bendLength).</param>
        public static void BendPose(Vector3 basePos, Quaternion baseRot, float bendLength,
                                    float articulationDeg, float s,
                                    out Vector3 pos, out Quaternion rot)
        {
            float theta = articulationDeg * Mathf.Deg2Rad;
            float kappa = theta / bendLength;       // curvature, 1/metre
            float a = kappa * s;                    // bend angle reached at distance s

            Vector3 local;
            if (Mathf.Abs(theta) < 1e-4f)
                local = new Vector3(0f, 0f, s);
            else
                local = new Vector3(0f, (1f - Mathf.Cos(a)) / kappa, Mathf.Sin(a) / kappa);

            pos = basePos + baseRot * local;
            // In Unity a positive rotation about X tilts forward DOWN, so we negate to bend UP.
            rot = baseRot * Quaternion.AngleAxis(-a * Mathf.Rad2Deg, Vector3.right);
        }
    }
}