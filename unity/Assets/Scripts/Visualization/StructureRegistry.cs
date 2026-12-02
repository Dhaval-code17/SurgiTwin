using System;
using System.Collections.Generic;
using SurgiTwin.Integration;
using UnityEngine;

namespace SurgiTwin.Visualization
{
    /// <summary>
    /// Tracks runtime-loaded anatomical structures, registers selection metadata and
    /// selection-only colliders, and exposes a visibility API.
    /// </summary>
    public class StructureRegistry : MonoBehaviour
    {
        private const string LoadedPrefix = "LOADED_";

        [Tooltip("Runtime GLB loader whose instantiated models are registered automatically.")]
        [SerializeField] private ModelLoader modelLoader;

        private readonly List<SelectableStructure> structures = new List<SelectableStructure>();
        private readonly List<Renderer> reusableRenderers = new List<Renderer>();

        /// <summary>
        /// Currently active structures tracked by this registry.
        /// </summary>
        public IReadOnlyList<SelectableStructure> Structures
        {
            get
            {
                PruneInvalidEntries();
                return structures;
            }
        }

        /// <summary>
        /// Invoked when structures are registered, cleared, or destroyed.
        /// </summary>
        public event Action StructuresChanged;

        private void OnEnable()
        {
            if (modelLoader != null)
            {
                modelLoader.OnModelInstantiated += HandleModelInstantiated;
            }
        }

        private void OnDisable()
        {
            if (modelLoader != null)
            {
                modelLoader.OnModelInstantiated -= HandleModelInstantiated;
            }
        }

        private void Update()
        {
            PruneInvalidEntries();
        }

        /// <summary>
        /// Toggles all Renderers belonging to the given structure.
        /// </summary>
        public void SetVisible(SelectableStructure structure, bool visible)
        {
            if (structure == null)
            {
                return;
            }

            reusableRenderers.Clear();
            structure.GetComponentsInChildren(true, reusableRenderers);
            for (int i = 0; i < reusableRenderers.Count; i++)
            {
                Renderer targetRenderer = reusableRenderers[i];
                if (targetRenderer != null)
                {
                    targetRenderer.enabled = visible;
                }
            }
            reusableRenderers.Clear();
        }

        /// <summary>
        /// Makes all registered structures visible by enabling their Renderers.
        /// </summary>
        public void ShowAll()
        {
            PruneInvalidEntries();
            for (int i = 0; i < structures.Count; i++)
            {
                SetVisible(structures[i], true);
            }
        }

        private void HandleModelInstantiated(GameObject root)
        {
            if (root == null)
            {
                return;
            }

            PruneInvalidEntries();

            string displayName = StripLoadedPrefix(root.name);
            string structureType = DeriveStructureType(displayName);

            if (!root.TryGetComponent(out SelectableStructure structure))
            {
                structure = root.AddComponent<SelectableStructure>();
            }
            structure.Configure(displayName, structureType);

            EnsureSelectionColliders(root);

            if (!structures.Contains(structure))
            {
                structures.Add(structure);
                StructuresChanged?.Invoke();
            }
        }

        private void EnsureSelectionColliders(GameObject root)
        {
            // Member 4 owns simulation collision geometry; these colliders are for selection only.
            reusableRenderers.Clear();
            root.GetComponentsInChildren(true, reusableRenderers);

            for (int i = 0; i < reusableRenderers.Count; i++)
            {
                Renderer targetRenderer = reusableRenderers[i];
                if (targetRenderer == null || targetRenderer.GetComponent<Collider>() != null)
                {
                    continue;
                }

                Mesh mesh = null;
                if (targetRenderer.TryGetComponent(out MeshFilter meshFilter))
                {
                    mesh = meshFilter.sharedMesh;
                }
                else if (targetRenderer is SkinnedMeshRenderer skinnedMeshRenderer)
                {
                    mesh = skinnedMeshRenderer.sharedMesh;
                }

                if (mesh != null)
                {
                    if (mesh.isReadable)
                    {
                        MeshCollider meshCollider = targetRenderer.gameObject.AddComponent<MeshCollider>();
                        meshCollider.sharedMesh = mesh;
                    }
                    else
                    {
                        Debug.LogWarning(
                            $"StructureRegistry: Mesh '{mesh.name}' on '{targetRenderer.name}' is not readable; adding a selection-only BoxCollider fitted to renderer bounds instead.",
                            targetRenderer);
                        AddFittedBoxCollider(targetRenderer);
                    }
                }
                else
                {
                    AddFittedBoxCollider(targetRenderer);
                }
            }

            reusableRenderers.Clear();
        }

        private void AddFittedBoxCollider(Renderer targetRenderer)
        {
            // Member 4 owns simulation collision geometry; these colliders are for selection only.
            BoxCollider boxCollider = targetRenderer.gameObject.AddComponent<BoxCollider>();
            Bounds localBounds = targetRenderer.localBounds;
            boxCollider.center = localBounds.center;
            boxCollider.size = localBounds.size;
        }

        private void PruneInvalidEntries()
        {
            bool changed = false;

            for (int i = structures.Count - 1; i >= 0; i--)
            {
                SelectableStructure entry = structures[i];
                if (entry == null || !IsInLoadedRoots(entry.gameObject))
                {
                    structures.RemoveAt(i);
                    changed = true;
                }
            }

            if (changed)
            {
                StructuresChanged?.Invoke();
            }
        }

        private bool IsInLoadedRoots(GameObject target)
        {
            if (modelLoader == null)
            {
                return true;
            }

            IReadOnlyList<GameObject> roots = modelLoader.LoadedRoots;
            for (int i = 0; i < roots.Count; i++)
            {
                if (roots[i] == target)
                {
                    return true;
                }
            }

            return false;
        }

        private string StripLoadedPrefix(string rootName)
        {
            if (string.IsNullOrEmpty(rootName))
            {
                return string.Empty;
            }

            return rootName.StartsWith(LoadedPrefix, StringComparison.Ordinal)
                ? rootName.Substring(LoadedPrefix.Length)
                : rootName;
        }

        private string DeriveStructureType(string fileName)
        {
            if (string.IsNullOrEmpty(fileName))
            {
                return "unknown";
            }

            if (fileName.StartsWith("kidney", StringComparison.OrdinalIgnoreCase))
            {
                return "kidney";
            }

            if (fileName.StartsWith("stone", StringComparison.OrdinalIgnoreCase))
            {
                return "stone";
            }

            if (fileName.StartsWith("ureter", StringComparison.OrdinalIgnoreCase))
            {
                return "ureter";
            }

            if (fileName.StartsWith("renal_pelvis", StringComparison.OrdinalIgnoreCase))
            {
                return "renal_pelvis";
            }

            return "unknown";
        }
    }
}
