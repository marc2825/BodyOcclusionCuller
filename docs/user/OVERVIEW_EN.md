# UnderWhere

UnderWhere is the Blender extension; BodyOcclusionCuller is its source repository.

A Blender Extension that finds body faces hidden under clothing and produces a mask, or a copy with those faces removed. The original Body is never modified. Results are finite-sample candidates for the poses you inspect, not a guarantee for every pose or view.

The 1.8.1 prerelease was tested on Blender 5.2.3 LTS (Linux / WSL) and 5.3.1 (Windows). The interface follows Blender's language setting (English or Japanese).

## Checks in 1.8.1

Keep and Hide reuse the current face mapping. Creating a copy checks every listed frame. You can cancel between frames.

Use a separate mesh datablock for each Body part. If you made linked duplicates with Alt+D, make their mesh data single-user on a working copy before analysis.

Clothing with openings triggers extra world-space rays. A candidate touching unconfirmed faces at every vertex gets a finer check. Inspect narrow gaps in actual poses and recheck the latest copy. The check rejects copies hidden from the render. Repeat the check after editing a copy and recreate it if the geometry no longer matches.

Esc or Cancel stops the mesh health check. The self-occlusion experiment accepts mildly curved quads after checking the evaluated triangle normals. It stops at the opening limit. Full diagnostics contain mesh data and cannot be combined with the optional review summary.

## Install

Download the Extension ZIP from [GitHub Releases](https://github.com/marc2825/BodyOcclusionCuller/releases) and use **Preferences → Get Extensions → Install from Disk**. Open the **UnderWhere** tab in the 3D View sidebar (N).

## Layout

The top of the sidebar says what is going on and what to do next: progress and **Cancel** while analyzing, or what went wrong and how to fix it. Below it, three steps: **Set up**, **Review** and **Export**. After an analysis the sidebar moves to Review on its own.

## Set up

1. Select the clothing, then the Body last, and press **Use selection**. If the Body is split into several objects (for example a separate head), turn on **Body has several objects** and add the other parts with **+**; each part gets its own output copy. Body objects never hide each other; only the clothing does.
2. Choose the **Detail** (Fast / Standard / Fine). It is the sampling density, not a safety level.
3. Press **Analyze**. Esc over the view, or **Cancel**, stops it. **Check inputs only** checks geometry, modifiers, materials and an existing mask without analyzing, and shows the Body size.

Collapsed sections hold the rest. **Poses and purpose**: inspect the current pose, or add up to 32 listed frames (a face is hideable only if every frame hides it); find hideable faces, or check an existing vertex-group Mask modifier at the bottom of the stack (Smooth off). **Clothing materials**: the automatic verdict and the **Opaque** switch for each material. **Sampling values**: the raw numbers.

## Review

**Result** shows how many faces can be removed, as a count and a share, and the verdicts: **Hideable** (green), **Visible** (blue) and **Unsure** (yellow). When checking an existing mask, red marks visible faces it hides and purple unsure faces it hides. Your own choices show as pink (**Marked to hide**) and white (**Kept by you**).

**Next steps** lists what still needs a person, most important first: points to check before export, clothing materials that leave faces unsure (with an **Opaque** switch and **Analyze again** right there), and the unsure faces left (with buttons to start picking them). When nothing is left, it offers **Go to Export**.

The verdict colours appear as soon as the analysis finishes, **Beside the Body** (default: a coloured copy; if the colours do not show, press **Show colours in this view**) or **On the Body** (drawn on the Body itself; nothing is added to the scene). On the Body, **Show through clothing** keeps the colours visible under the clothing, **Opacity** sets their strength, faces are picked on the Body, and the colours fade while you edit the Body so the selection stays visible. **Show** switches between **Verdicts** (click a legend colour to show or hide it), **Before / After** (existing mask versus output), **After output**, **Without mask** and **Poses** (the share of inspected frames that hide each face; the verdict still keeps any face seen in one frame).

To decide unsure faces: under **Choose faces**, pick where to select (**Comparison** or **Body**), press **Box**, **Lasso** or **Brush** (mouse wheel resizes) and drag. Shift adds, Ctrl removes, and switching tools keeps the selection. Under **Decide**, press **Keep**, **Hide** or **Clear choice**; the comparison is redrawn and you can go on selecting. Press **Done** to return to Object Mode. With **Only change unsure faces** (default) Keep and Hide only affect unsure faces and existing mask issues. Clear choice can reset all selected faces. **Select by reason** and **One face at a time** (collapsed) select by cause or step through single faces with **Select**, **Next** and **View ray**. Everything is undoable and the original verdicts stay recorded. The comparison is only a view: after deleting or adding faces on it, Keep and Hide are refused until you press **Update**.

When checking an existing mask, the automatic policy restores visible faces. Manual choices take precedence afterwards. **Show visible and unsure faces again** (default) also restores unsure faces; **Show visible faces again** tries to retain the existing mask there and reports how many unsure faces stay hidden.

### A face marked to hide is still there

The Mask and standard deletion outputs remove a vertex only when all its incident faces are requested. Removing even one vertex hides its face. On a 4×4 grid a single interior face marked to hide stays because every vertex also belongs to a face that must remain. Use **Select remaining Hide faces** to inspect it. Keep the result or use **Clear choice** or **Keep**. Check the nearby skin before adding any Hide choices.

**View ray** aligns the view and frame with one recorded sample. It may cross the Body or hit an uncertain material. Moving clothing, outfit changes and untested expressions can expose more skin. Remove moving parts from the clothing list and analyze again if you do not want to rely on them. If none remain, check by hand.

### Data on copies

On a deleted copy, UnderWhere checks retained points, edges, faces and corners against the original. It restores custom normals and checks shape keys, weights, UVs, colours, materials and sharp boundaries. UnderWhere reports undefined source normals separately. Deviations over 0.1° through 1° produce a count and maximum angle. Larger changes and loss of a valid direction cancel creation. Inspect automatic shading and loose edges after FBX export.

### Inspect geometry and regions

Use **Review → Mesh health** to check the current pose. Select affected faces or go to a generated Solidify face. Open loops can be intentional. Check duplicate or collapsed surfaces, winding, non-manifold edges, possible self-intersections between nonadjacent faces and Body/clothing intersections. An overlap alone cannot establish visible poke-through. Verdicts stay unchanged.

Open **Problem regions** to inspect existing mask issues, review faces, intersections and missed manual hides in priority and area order. Visit the representative frame or ray, then return to the starting frame to select faces. Check affected faces and changes before confirming a batch edit. Intersections alone cannot establish visible poke-through.

### Compare and recheck output

In **Review → Independent recheck**, check the plan or the latest copy against the whole unmasked Body. Inspect lost faces, manual hides and newly revealed faces, then follow an example ray. For identical requests, the two methods use matching viewpoints. The standard check uses up to 32,768 rays per frame and 32 rim targets. **More rays** splits a budget of about one million rays across the sampled frames and can increase the target limit to 1,024. Exact reversed seam pairs are joined only for opening queries. Use Esc or **Cancel** to stop. The comparison uses two-sided geometry. When you mark a material Opaque, it reports losses with and without that assumption using the same rays. Select faces that depend on the assumption and check their materials. Other unverified materials are ignored. False alarms and missed openings are possible even with no reported change. Repeat after editing the copy.

When creating a new plan, compare **By vertex** (default) and **By face** under **Removal by method**. By face cuts every requested face on a copy, including those sharing vertices. Inspect **After output** and recheck for holes. Masked copies and existing mask repairs use the vertex method. Analyze resets the method.

### Optional experiments

Open **Self-occlusion experiment** under **Review** to locate recorded rays crossing the Body in the current pose. A new plan with one pose, one closed Body, opaque two-sided materials, no shape keys and no manual choices can also preview faces screened by fixed keepers. Limits are 8,192 Body faces and 250,000 extra classification rays. Any detected loss or budget overrun suppresses the preview. Trial faces never change output.

Use **Review → Fixed pose checks** to test the faces the output hides on disposable copies of a skinned Body and clothing. Check the nine bone names, then choose one or all ten poses at moderate or stress level. This leaves the original pose and output unchanged. Physics and VRChat runtime behavior are outside this test. See [rig requirements and controls](POSES.md).

### Sharing the results

The default summary keeps the previous format. **Add review counts** opts into summary 1.8, with counts for requested faces, regions, shared-vertex residuals and the last recheck. This adds no face IDs, rays, object names or coordinates. Keep full diagnostics private because they contain geometry.

## Export

Old copies do not update. If the output changes, create a new copy. Check shading and custom normals along the boundary.

- **Create masked copy** hides the faces with a Mask modifier; easy to undo.
- **Create copy with faces removed** deletes them and keeps shape keys, UVs, weights and the Armature.

A Mask modifier cannot be applied to a mesh with shape keys, so use the copy with faces removed for FBX/VRChat. Press **Select the copy**, add its Armature (and any clothing you export) and export with **Selected Objects on** and **Apply Modifiers off**.

Copies receive an `UnderWhere_Export_` or `UnderWhere_Result_` prefix and sometimes a suffix such as `.001`. If animations refer to the original names, finish rechecking first and save a separate export scene. Rename the originals temporarily, restore each original name and parent path on the corresponding copy, then export only the desired objects. Check expressions and animations in the destination.

## Materials and supported setups

- Only a directly connected Principled BSDF with constant Alpha 1, Transmission 0, no backface culling and no volume/displacement is trusted automatically. MToon and alpha-textured materials end up Unsure.
- **Opaque** declares a material fully opaque on both sides. It is recorded as your statement, is unavailable for backface-culled materials, and must not be used for textures with cut-out holes. Materials that really animate (an action, driver or NLA with content) are not trusted automatically. Opaque can override this and unsupported shaders. Check every pose before using it. An empty animation container is fine.
- Armature deformation, shape keys and Solidify on clothing are supported. Clothing whose openings cannot be resolved is named under Next steps and never used to hide faces automatically.
- The built-in Smooth by Angle setup is checked for shading-only operations and face correspondence. Topology-changing modifiers remain unsupported. If shape keys prevent applying one, remove it on a working copy and inspect the result.
- A Body larger than 10 m in world space (for example a 100x FBX import) is sampled at human scale. Tiny object scales (such as 0.0001 from FBX) are fine when the world size is correct.

The Body itself never hides other faces, so a garment with an open back may keep front faces as well. Narrow gaps, poses between or outside the inspected frames, shadows, reflections and physics are not covered.

## Saving and reports

Results are not saved in the .blend file. Analyze again after reopening a file, re-enabling the Extension or changing inputs; the top of the sidebar explains why and offers **Analyze again**. Your Keep and Hide choices are saved in the file and restored automatically while the Body's faces are unchanged; **Clear** removes them all.

**Export shareable report** contains counts, inspected frames, reasons, timings and versions. It omits geometry, names and personal paths. Use it for bug reports. **Include full diagnostics** adds mesh data; do not share it.

License: Original License (free to use, and what you make with it is yours; redistributing or selling the add-on itself is not permitted), Copyright (c) 2026 marc2825. No network access or telemetry.
