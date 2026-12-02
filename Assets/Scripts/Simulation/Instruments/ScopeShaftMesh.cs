using UnityEngine;
using UnityEngine.UI;

namespace SurgiTwin.Simulation.Instruments
{
    /// <summary>
    /// Draws the scope shaft as a thin tube that follows the centerline,
    /// from (depth - visibleLength) up to the tip. Rebuilt by ScopeController when depth changes.
    /// </summary>
    [RequireComponent(typeof(MeshFilter), typeof(MeshRenderer))]
    public class ScopeShaftMesh : MonoBehaviour
    {
        public float radius = 0.0014f;          // 2.8 mm diameter
        [Range(6, 48)] public int sides = 16;
        public float visibleLength = 0.30f;     // 30 cm of shaft is drawn
        [Range(8, 200)] public int rings = 64;

        Mesh mesh;
        Vector3[] verts;
        int[] tris;
        int builtSides = -1, builtRings = -1;

        void Awake()
        {
            var mr = GetComponent<MeshRenderer>();
            if (mr.sharedMaterial == null)
            {
                var m = new Material(Shader.Find("Universal Render Pipeline/Lit"));
                m.SetColor("_BaseColor", new Color(0.12f, 0.12f, 0.14f));
                mr.sharedMaterial = m;
            }
        }

        void OnDestroy()
        {
            if (mesh != null) Destroy(mesh);
        }

        public void Rebuild(Navigation.CenterlinePath path, float depth)
        {
            if (mesh == null)
            {
                mesh = new Mesh { name = "ScopeShaft" };
                mesh.MarkDynamic();
                GetComponent<MeshFilter>().sharedMesh = mesh;
            }

            int S = Mathf.Max(6, sides);
            int R = Mathf.Max(2, rings);
            int ringVerts = (R + 1) * S;
            int capStart = ringVerts;          // S cap-ring vertices, then 1 centre vertex
            int total = ringVerts + S + 1;

            bool topologyChanged = verts == null || builtSides != S || builtRings != R;
            if (topologyChanged)
            {
                verts = new Vector3[total];
                tris = BuildTriangles(S, R, capStart);
                builtSides = S;
                builtRings = R;
                mesh.Clear();
            }

            float d1 = depth;
            float d0 = depth - Mathf.Max(0.01f, visibleLength);

            for (int i = 0; i <= R; i++)
            {
                float d = Mathf.Lerp(d0, d1, (float)i / R);
                Vector3 p;
                Quaternion q;
                path.Sample(d, out p, out q);
                Vector3 right = q * Vector3.right;
                Vector3 up = q * Vector3.up;

                for (int j = 0; j < S; j++)
                {
                    float a = (float)j / S * Mathf.PI * 2f;
                    Vector3 w = p + (Mathf.Cos(a) * right + Mathf.Sin(a) * up) * radius;
                    Vector3 local = transform.InverseTransformPoint(w);
                    verts[i * S + j] = local;
                    if (i == R) verts[capStart + j] = local;
                }
                if (i == R) verts[capStart + S] = transform.InverseTransformPoint(p);
            }

            mesh.SetVertices(verts);
            if (topologyChanged) mesh.SetTriangles(tris, 0);
            mesh.RecalculateNormals();
            mesh.RecalculateBounds();
        }

        static int[] BuildTriangles(int S, int R, int capStart)
        {
            var t = new System.Collections.Generic.List<int>();
            for (int i = 0; i < R; i++)
            {
                for (int j = 0; j < S; j++)
                {
                    int a = i * S + j;
                    int b = i * S + (j + 1) % S;
                    int c = (i + 1) * S + j;
                    int d = (i + 1) * S + (j + 1) % S;
                    // outward-facing winding (we look at the scope from outside)
                    t.Add(a); t.Add(b); t.Add(c);
                    t.Add(b); t.Add(d); t.Add(c);
                }
            }
            int centre = capStart + S;
            for (int j = 0; j < S; j++)
            {
                t.Add(centre);
                t.Add(capStart + j);
                t.Add(capStart + (j + 1) % S);
            }
            return t.ToArray();
        }
    }
}