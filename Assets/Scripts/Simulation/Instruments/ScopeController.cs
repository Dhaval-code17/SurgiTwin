using UnityEngine;
using UnityEngine.InputSystem;
using SurgiTwin.Simulation.Core;
using SurgiTwin.Simulation.Navigation;
#if UNITY_EDITOR
using UnityEditor;
using UnityEditor.SceneManagement;
#endif

namespace SurgiTwin.Simulation.Instruments
{
    /// <summary>
    /// Flexible ureteroscope, version 1: the tip moves along the centerline.
    ///   W / S = advance / withdraw      A / D = roll      Shift = fine      Space = stop
    /// Child "Tip" always sits exactly at the scope tip (Member 3 attaches the camera to it).
    /// </summary>
    public class ScopeController : MonoBehaviour, IInstrumentStateProvider
    {
        [Header("References (filled by 'Setup Scope')")]
        public CenterlinePath path;
        public Transform tip;
        public ScopeShaftMesh shaft;

        [Header("Motion")]
        public float advanceSpeed = 0.05f;      // metres per second (5 cm/s)
        public float rollSpeed = 90f;           // degrees per second
        public float acceleration = 0.4f;       // metres per second squared
        [Range(0.05f, 1f)] public float fineMultiplier = 0.2f;
        public float startDepth = 0f;           // 0 = at the ureter opening
        public float minDepth = -0.05f;         // how far it can be pulled back outside the body
        public float extraDepthBeyondEnd = 0f;

        [Header("Keys (configurable)")]
        public Key advanceKey = Key.W;
        public Key retractKey = Key.S;
        public Key rollLeftKey = Key.A;
        public Key rollRightKey = Key.D;
        public Key stopKey = Key.Space;
        public Key fineKey = Key.LeftShift;

        [Header("Misc")]
        public bool inputEnabled = true;
        public bool isActive = true;
        public bool showDebugHud = true;

        public InstrumentState State { get; private set; }
        public float Depth { get { return depth; } }
        public float MaxDepth { get { return path != null ? path.Length + extraDepthBeyondEnd : 0f; } }

        float depth, speed, rollDeg;
        float lastShaftDepth = float.NaN;

        void Awake()
        {
            if (path == null || tip == null || shaft == null) Setup();
            depth = startDepth;
        }

        void Start()
        {
            if (path != null && path.IsValid)
            {
                depth = Mathf.Clamp(depth, minDepth, MaxDepth);
                ApplyPose();
            }
        }

        void Update()
        {
            if (path == null || !path.IsValid || tip == null || shaft == null) return;

            float dt = Time.deltaTime;
            float move = 0f, roll = 0f;
            bool stop = false, fine = false;

            Keyboard kb = Keyboard.current;
            if (inputEnabled && kb != null)
            {
                if (kb[advanceKey].isPressed) move += 1f;
                if (kb[retractKey].isPressed) move -= 1f;
                if (kb[rollRightKey].isPressed) roll += 1f;
                if (kb[rollLeftKey].isPressed) roll -= 1f;
                stop = kb[stopKey].isPressed;
                fine = kb[fineKey].isPressed;
            }

            float mult = fine ? fineMultiplier : 1f;
            float target = stop ? 0f : move * advanceSpeed * mult;
            speed = stop ? 0f : Mathf.MoveTowards(speed, target, acceleration * dt);

            float newDepth = depth + speed * dt;
            float max = MaxDepth;
            if (newDepth > max) { newDepth = max; speed = 0f; }
            if (newDepth < minDepth) { newDepth = minDepth; speed = 0f; }
            depth = newDepth;

            rollDeg = Mathf.Repeat(rollDeg + roll * rollSpeed * mult * dt, 360f);

            ApplyPose();
        }

        void ApplyPose()
        {
            Vector3 p;
            Quaternion r;
            path.Sample(depth, out p, out r);
            Quaternion tipRot = r * Quaternion.AngleAxis(rollDeg, Vector3.forward);
            tip.SetPositionAndRotation(p, tipRot);

            if (!Mathf.Approximately(depth, lastShaftDepth))
            {
                shaft.Rebuild(path, depth);
                lastShaftDepth = depth;
            }

            Vector3 entryPos;
            Quaternion entryRot;
            path.Sample(0f, out entryPos, out entryRot);

            State = new InstrumentState
            {
                position = entryPos,
                rotation = entryRot,
                tipPosition = p,
                tipRotation = tipRot,
                insertionDepth = depth,
                articulation = 0f,          // tip bending arrives in Step 4
                isActive = isActive
            };
        }

        /// <summary>Creates the Tip and Shaft children and finds the path. Safe to run many times.</summary>
        [ContextMenu("Setup Scope")]
        public void Setup()
        {
            int layer = Mathf.Max(0, LayerMask.NameToLayer("Scope"));

            if (path == null) path = FindFirstObjectByType<CenterlinePath>();
            if (path == null)
                Debug.LogWarning("ScopeController: no CenterlinePath found. Select TestAnatomy and use Build Anatomy first.");

            if (tip == null)
            {
                Transform t = transform.Find("Tip");
                if (t == null)
                {
                    t = new GameObject("Tip").transform;
                    t.SetParent(transform, false);
                }
                tip = t;
            }
            tip.gameObject.layer = layer;

            if (shaft == null)
            {
                Transform s = transform.Find("Shaft");
                GameObject sg = s != null ? s.gameObject : new GameObject("Shaft");
                sg.transform.SetParent(transform, false);
                sg.layer = layer;
                shaft = sg.GetComponent<ScopeShaftMesh>();
                if (shaft == null) shaft = sg.AddComponent<ScopeShaftMesh>();
            }

#if UNITY_EDITOR
            var mr = shaft.GetComponent<MeshRenderer>();
            if (mr.sharedMaterial == null) mr.sharedMaterial = GetScopeMaterial();
            EditorUtility.SetDirty(this);
            if (!Application.isPlaying) EditorSceneManager.MarkSceneDirty(gameObject.scene);
#endif
        }

#if UNITY_EDITOR
        static Material GetScopeMaterial()
        {
            const string p = "Assets/Materials/Scope_Mat.mat";
            Material m = AssetDatabase.LoadAssetAtPath<Material>(p);
            if (m == null)
            {
                m = new Material(Shader.Find("Universal Render Pipeline/Lit"));
                AssetDatabase.CreateAsset(m, p);
            }
            m.SetColor("_BaseColor", new Color(0.12f, 0.12f, 0.14f));
            m.SetFloat("_Smoothness", 0.7f);
            EditorUtility.SetDirty(m);
            return m;
        }
#endif

        void OnGUI()
        {
            if (!showDebugHud || !Application.isPlaying) return;
            GUI.Label(new Rect(10, 10, 700, 60),
                string.Format("Scope   depth {0:F1} / {1:F1} cm    roll {2:F0} deg    speed {3:F1} cm/s\n" +
                              "W/S advance-withdraw    A/D roll    Shift fine    Space stop",
                              depth * 100f, MaxDepth * 100f, rollDeg, speed * 100f));
        }
    }
}