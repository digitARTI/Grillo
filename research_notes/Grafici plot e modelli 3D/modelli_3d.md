# How blind and visually impaired people access, inspect and create 3D models (STL, OBJ, 3MF), late 2026

Scope note: about 15 web lookups plus a local benchmark (trimesh 5.2.4 and numpy-stl 4.1.4 on an Apple M1, Python 3.14, synthetic binary STL with 1,966,092 triangles). Where a claim comes from memory rather than a fetched source, it is listed under Gaps, not under Cited Findings.

## 1. Structural descriptions of meshes and which Python libraries compute them

### Takeaway
No published tool was found that does this job: a screen-reader-oriented "STL describer" giving dimensions, volume, watertightness, parts, base and overhangs. All the metrics are cheap to compute with permissively licensed Python libraries (trimesh MIT, numpy-stl BSD-3, Open3D MIT, manifold3d Apache-2.0). Avoid PyMeshLab, which is GPL-3. With trimesh, loading and analysing a 2-million-triangle STL takes seconds. Some functions (stable poses, numpy-stl mass properties) take more than a minute and should be avoided or replaced.

### Cited Findings
- Library licenses (PyPI metadata, checked 2026-12-10):
  - trimesh 5.2.4: MIT
  - numpy-stl 4.1.4: BSD-3-Clause
  - pymeshlab 2025.7.post1: GPL3
  - open3d 0.20.0: MIT
  - manifold3d 4.0.0: Apache
  - meshio 5.3.5: MIT
  - pyvista 0.49.3: MIT

  Sources: [trimesh](https://pypi.org/pypi/trimesh/json), [numpy-stl](https://pypi.org/pypi/numpy-stl/json), [pymeshlab](https://pypi.org/pypi/pymeshlab/json), [open3d](https://pypi.org/pypi/open3d/json), [manifold3d](https://pypi.org/pypi/manifold3d/json)
- trimesh claims fast STL loading: on a 234,230-face mesh it was 24.5x faster than assimp. — [trimesh on PyPI](https://pypi.org/project/trimesh/)
- trimesh merges duplicate vertices on load by default. Raw STL is a "soup" of disconnected triangles, so a mesh will not register as watertight without merging. `process=False` skips the merge. — [trimesh on PyPI](https://pypi.org/project/trimesh/)
- `split()` (connected components, i.e. "parts") returns only watertight bodies by default. It uses networkx or scipy.sparse, and graph-tool if installed (a historical benchmark shows 4.96 s with networkx against 0.584 s with graph-tool; old, may not reflect current versions). — [trimesh old PyPI page](https://pypi.org/project/trimesh/2.30.1)
- Own benchmark (Apple M1, single run, synthetic model: 6 icospheres plus 1 box, 1,966,092 triangles, binary STL about 98 MB). All figures are from [local run, no URL]:

  | Operation | Time |
  |---|---|
  | `trimesh.load_mesh` with default vertex merge | 5.0 s (9.3 s merging separately after `process=False`) |
  | `trimesh.load_mesh(process=False)` | 1.3 s |
  | extents, area, volume, `is_watertight`, `is_winding_consistent` | 1.1 s together |
  | `split(only_watertight=False)` | 1.3 s, correctly found 7 parts |
  | convex hull | 1.4 s |
  | overhang count (face normal threshold at 45°) | 0.01 s |
  | flat-base area (downward faces at min Z) | instantaneous |
  | `compute_stable_poses` | 84 s (too slow for interactive use) |
  | numpy-stl `Mesh.from_file` | 0.18 s |
  | numpy-stl `get_mass_properties()` | 87 s, likely due to its built-in closedness check; same volume as trimesh |
  | `trimesh.section()` (cross-section) | needs the optional `shapely` and `rtree` packages to build 2D polygons; failed without them |

  `Path3D.to_planar` is deprecated in favour of `to_2D`.

### Inferences
- An analyser can compute the following for STL, OBJ and 3MF (trimesh loads all three), with trimesh plus numpy/scipy and no GPL code:
  - Bounding box: width, depth and height in mm. STL has no units; mm is the slicer convention.
  - Volume and surface area.
  - Triangle count.
  - Watertight yes/no and winding consistency.
  - Number of separate parts, each with its size and position.
  - Whether a flat face sits on the bed, and its area.
  - Percentage of overhang area beyond 45°.
  - Cross-sections at a chosen height, read as text or a tactile image: number of islands and holes, and their sizes.
- For big files, use `process=False`, then do a vectorized `merge_vertices` only when topology is needed. Run the analysis in a worker thread with progress speech. Skip `compute_stable_poses`: "lies flat on largest face" can be computed from the convex hull's facets.
- Do not use numpy-stl's `get_mass_properties` on large meshes. A vectorized signed-tetrahedron volume sum in numpy is trivial.
- manifold3d (Apache-2.0) is an option for robust boolean and manifold checks. PyMeshLab is GPL-3: only acceptable if Grillo's own license is GPL-compatible and the team accepts GPL linkage.

### Gaps
- Open3D and PyMeshLab were not benchmarked. Open3D's wheels are large (hundreds of MB), which matters for a desktop app installer (from memory, not verified).
- Not measured on Windows or with Python 3.11/3.12. Not tested on real-world broken STLs (non-manifold, self-intersecting), where watertight checks and `split` behave differently.
- 3MF loading in trimesh needs extra dependencies (lxml/networkx, from memory). Not verified in this run.

## 2. OpenSCAD and code-based CAD used by blind makers: communities, workflows, tools

### Takeaway
Code-based modelling, mostly OpenSCAD, is the established route for blind makers: write the code with a screen reader or braille display, render, slice, print, then check by touch. The weak link is checking the result before printing: there is no accessible preview. Prototypes fill this gap with AI descriptions (A11yShape), haptics (Marburg) and shape displays (shapeCAD).

### Cited Findings
- **Mrblindguardian.** Blind since age 2, he designs every model in OpenSCAD (for example a tactile emergency plan for his workplace) and prints independently. His story is published on Accessible3D.io and he posted his process on r/prusa3d. — [Hackaday, Jan 2025](https://hackaday.com/2025/01/10/life-without-limits-a-blind-makers-take-on-3d-printing)
- **Accessible3D on Cults3D.** The profile describes a completely blind designer and accessibility consultant from Denmark who designs mainly in OpenSCAD. That it is the same person as above is likely but not confirmed. — [Cults3D Accessible3d](https://cults3d.com/en/users/Accessible3d/badges)
- **Why text-based CAD works.** Text-based CAD is usable with existing braille lines and speech synthesizers. Without visual feedback, though, blind OpenSCAD users "often need a sighted person" to check the mesh for errors. — [Uni Marburg, Haptic mesh inspection](https://www.uni-marburg.de/en/fb12/research-groups/grafikmultimedia/research/haptic_mesh_inspection)
- **shapeCAD** (Siu, Kim, Miele, Follmer, ASSETS 2019). Renders OpenSCAD models at interactive rates on a 2.5D pin shape display (the shapeShift device, 12×24 pins). Co-designed with 3 blind users and evaluated with 5 BVI programmers; novices designed new objects quickly. The authors note that script tools like OpenSCAD have accessible input but "no accessible way to view the generated models". — [Stanford HCI](https://hci.stanford.edu/publications/paper.php?id=440); [ASSETS18 poster](https://shape.stanford.edu/research/shapeCAD/shapeCAD-Poster_ASSETS18.pdf); [Stanford News 2019](https://news.stanford.edu/stories/2019/10/touchable-display-helps-blind-people-create/)
- **Lieb et al., ASSETS 2020** (DOI 10.1145/3373625.3417007). Audio-haptic preview of OpenSCAD models with a low-cost single-point haptic device (Novint Falcon / Force Dimension SDK).
  - In "guided mode" the device moves the user's hand along the outline of the orthographic projection, with audio cues for position.
  - Guided mode improved identification by 34% over the free-exploration baseline.
  - Models built with the system had significantly fewer errors and were rated 28% better than with the baseline system and 84% better than with no preview.
  - Windows binary and source are released under MIT.

  [Uni Marburg](https://www.uni-marburg.de/en/fb12/research-groups/grafikmultimedia/research/haptic_mesh_inspection)
- **A11yShape** (ASSETS 2025, Univ. of Michigan and others). A Flask web app combining OpenSCAD and GPT-4o.
  - It has three synchronised panels (code, AI description, render) plus a semantic tree of modules and primitives. Selecting a code block or tree node highlights it everywhere and gives a focused description.
  - 4 BLV programmers with no prior 3D experience completed the tasks. Mean SUS score was 80.6.

  [arXiv 2508.03852](https://arxiv.org/html/2508.03852v2); [UMich news Oct 2025](https://michigannow.vpcomm.umich.edu/2025/10/new-ai-tool-opens-3d-modeling-to-blind-and-low-vision-programmers/); [IEEE Spectrum](https://spectrum.ieee.org/3d-modeling-blind-programmers)
- **Related work cited by A11yShape:** TouchPilot (Wang et al. 2023, step-by-step audio guidance for exploring 3D structures), Shi et al. 2017/2019 (interactive tactile 3D models), Chang et al. 2021. — [arXiv 2508.03852](https://arxiv.org/html/2508.03852v2)
- **Community resources.** The WSSB TADA! "Creating 2D and 3D Tactile Math" activities cover OpenSCAD and 3D printing and point to the 3d-Printing-Access groups.io list for non-visual tips. — [TADA overview](https://tada.wssb.wa.gov/activities/advanced/2D3DOverview.html) (via search snippet; page not fetched)
- **Smith-Kettlewell's "3D Printing for BVI Makers"** (featuring Chancey Fleet and Danielle Montour). It recommends Simplify3D as the accessible slicer and says Cura has "unlabeled menus and dialogs". It gives a printer checklist: standalone SD/USB printing, accessible on-device controls, accessible slicer support, accessible documentation. — [SKI](https://www.ski.org/technical-file/3d-printing-for-bvi-makers/) (undated; the Cura statement may predate current versions)

### Inferences
- The typical workflow is: code in a text editor → render or export STL with OpenSCAD (CLI works with a screen reader) → slice → print → touch.
- A Grillo STL analyser fits the "verify before printing" gap, which every source names as the main pain point. Examples of what it could say: "2 separate parts, not watertight, 30×20×15 mm, no flat base".
- A11yShape's per-part tree suggests that describing each connected component (size, position relative to the others) is more useful than whole-model numbers.

### Gaps
- Not verified this session:
  - Josh Miele's role beyond co-authoring shapeCAD.
  - Joshua Loo.
  - "A11yCAD", "AccessibleCAD", "3DescribeMe".
  - "Tactile graphics with OpenSCAD" (the GitHub repo [TVIResources/ScreenReaderTactileGraphics](https://github.com/TVIResources/ScreenReaderTactileGraphics) appeared in search results but was not fetched).
- CadQuery and build123d (both Python, both believed Apache-2.0 from memory) were not researched for blind users. No sources found.
- OpenSCAD's newer command-line summary output (believed to be a `--summary` option in development builds, giving bounding box and other data as JSON) was not verified.

## 3. Research on non-visual 3D exploration (sonification, slices, haptics, tactile displays, LLM descriptions)

### Takeaway
The research approaches are:
- 2.5D pin shape displays (shapeCAD)
- single-point haptics with guided contour tracing plus audio (Lieb 2020)
- LLM descriptions from multiple renders plus code (A11yShape 2025)

Commercial refreshable tactile displays (Dot Pad and others) show 2D graphics only, so a 3D model must first be reduced to a 2D projection or slice.

### Cited Findings
- Dot Pad converts on-screen graphics (graphs, maps, diagrams, photos) to tactile form. The Dot Pad X pairs a 300-cell tactile graphics area with a 20-cell braille line. — [RNIB shop blog](https://shop.rnib.org.uk/blogs/news/meet-the-dot-pad); [Dot Inc](https://www.dotincorp.com/en/product/dotpadx)
- shapeCAD's display is "2.5D" because the bottom surface cannot change shape (a height map, not full 3D). — [Stanford News](https://news.stanford.edu/stories/2019/10/touchable-display-helps-blind-people-create/)
- Lieb's guided mode follows the contour of the orthographic projection, which works as a sequence of silhouettes or views. — [Uni Marburg](https://www.uni-marburg.de/en/fb12/research-groups/grafikmultimedia/research/haptic_mesh_inspection)
- A11yShape participants wanted multiple perspective renders, more tactile feedback, and shorter output. Some found the descriptions redundant and "hard to locate key details". Real-world metaphors helped only when they matched objects the user had touched. — [arXiv 2508.03852](https://arxiv.org/html/2508.03852v2)

### Inferences
- For Grillo, the cheap and proven route is to turn the model into 2D artefacts the user already knows how to read:
  - three orthographic silhouettes (top, front, side) as text, or sent to a tactile display or embosser;
  - horizontal cross-sections at chosen heights (trimesh `section`) described as "N islands, M holes, sizes".
- Height-map rendering of the top view would map naturally onto a pin display.

### Gaps
- No sources fetched on sonification of 3D meshes, APH Monarch or Graphiti for 3D content, "Tactile 3D" or "ShapeCAD" follow-ups after 2019, or Thingiverse accessibility. Searches did not surface them within budget.
- Holloway's and Shi's tactile-model studies were not read directly.

## 4. Accessibility of 3D viewers and slicers with screen readers

### Takeaway
All three major slicers (Cura, PrusaSlicer, Bambu Studio) are poorly accessible. Many controls are invisible to UI Automation, and blind users rely on memorised shortcuts, NVDA object navigation, or INI config files. None offers an accessible model-info panel. Requests to slicer makers include AI description of views and keyboard view presets. As of Feb 2026 none had shipped.

### Cited Findings
- **Ballarin, Stangl, Oswal, Whiting, DIS 2025 Companion** ("A Framework-Informed Analysis of Accessibility Barriers in Desktop 3D Printing Software", DOI 10.1145/3715668.3736342).
  - Tested on Windows with NVDA 4.4.2 (sic, as reported): Cura 5.6.0, PrusaSlicer 2.8.1, Bambu Studio 1.10.1.50.
  - Many GUI elements are undetectable via UI Automation. Tab navigation is very limited, so the authors relied on shortcuts and object navigation.
  - They link the barriers to the GUI frameworks: Cura uses Uranium/Qt with custom GUI; PrusaSlicer uses wxWidgets.

  [PDF](https://cs-people.bu.edu/whiting/resources/pubs/dis25companion_63.pdf) (text not fully extracted; details from search summaries), [BU publications](https://shape.bu.edu/3d-printing-accessibility)
- **PrusaSlicer.**
  - A blind MK4 owner called it barely usable. Controls must be memorised or set through INI files, and support painting is effectively unusable.
  - A developer said 2.7.0 added controls without accessibility in mind and 2.8.x made it worse.

  [Prusa forum](https://forum.prusa3d.com/forum/english-forum-general-discussion-announcements-and-releases/discrimination-of-blind-individuals-by-prusa-research)
- **PrusaSlicer accessibility thread, Feb 2026.**
  - A community programmer added keyboard view presets (keys 7/8/9) in a local build. He proposed rotating through views and exporting images for AI description.
  - Blind maker Ashley Cox proposed an AI "describe this view" feature using the user's own API key, plus an auto-orient feature that describes the chosen orientation.
  - No PR was mentioned. PrusaSlicer 3.0 is in a private repository, and no Prusa developer had joined the thread.

  [Prusa community thread](https://community.prusa3d.com/forum/prusaslicer/prusaslicer-accessibility-development/)
- **Bambu Studio.** Blind users call it not screen-reader accessible. One AppleVis user says it is usable with VoiceOver and "a lot of patience". — [Bambu forum](https://forum.bambulab.com/t/a-blind-makers-love-letter-and-plea-for-greater-accessibility/42435); [AppleVis](https://applevis.com/comment/222361)
- **Cura.** Judged poor but less bad than PrusaSlicer. Supports and layer height are hard to reach. — [Prusa forum](https://forum.prusa3d.com/forum/general-software-discussion/blind-guy-looking-for-slicing-solutions-for-prusa-mini)
- **Simplify3D** is recommended as the accessible slicer by Smith-Kettlewell (undated page). — [SKI](https://www.ski.org/technical-file/3d-printing-for-bvi-makers/)

### Inferences
- A Grillo feature that reads model info outside the slicer avoids depending on slicer accessibility entirely. The slicer's own CLI could be another route: PrusaSlicer and others have command-line modes (from memory, not verified here) that can report print time and filament use from G-code.
- "Describe the current orientation" and "is there a flat base" are explicitly requested by blind users.

### Gaps
- Not verified this session (from memory, unconfirmed):
  - Windows 3D Viewer and 3D Builder status in 2026. Believed deprecated or removed from the Microsoft Store around 2024-2025.
  - Blender's screen-reader accessibility: believed essentially none for the viewport.
  - Accessibility of OrcaSlicer.
- Per-application detailed results of the DIS 2025 paper could not be extracted: the PDF text was not readable in this environment.

## 5. Multimodal LLM description of rendered 3D views: reliability

### Takeaway
LLM descriptions from multiple rendered views are useful but not reliable for geometry. In A11yShape, sighted raters scored completeness and geometric accuracy lowest, and a blind user saw different part counts for the same model, which undermined trust. Combine computed facts (counts, dimensions) with LLM prose, and never let the LLM state numbers that can be measured.

### Cited Findings
- **A11yShape method.** Each request sends the code (or the selected part's code), 6 orthographic renders (top, bottom, front, rear, left, right) plus a three-quarter view, and the user query to gpt-4o-2024-08-06. The output has three sections: change summary, per-component description, code change list. — [arXiv 2508.03852](https://arxiv.org/html/2508.03852v2)
- **Validation.** 15 sighted raters scored 8 descriptions on a 5-point scale:

  | Metric | Mean score |
  |---|---|
  | Hallucination avoidance | 4.52 |
  | Clarity | 4.28 |
  | Spatial relationships | 4.25 |
  | Geometric accuracy | 4.12 |
  | Completeness | 4.11 |

  The authors flag completeness and geometric accuracy as weak points. A BLV participant saw the AI give different object counts for the same model. — [arXiv 2508.03852](https://arxiv.org/html/2508.03852v2)
- **Benchmarks.**
  - Applying image MLLMs to three-view renders can be brittle, because the model may rely on a single view. — [arXiv 2605.21059](https://arxiv.org/pdf/2605.21059) (search snippet)
  - Choosing the best view per question raised one model's 3D benchmark score from 43.2 to 58.1. — [Revisiting 3D LLM Benchmarks, arXiv 2502.08503](https://arxiv.org/pdf/2502.08503) (search snippet)
  - GLUE3D: an image-conditioned Qwen-2.5-VL reached 79% on binary probes and 74% on multiple-choice questions, ahead of point-cloud models. — [Mariani et al. 2026, Information Fusion](https://boa.unimib.it/retrieve/bd545441-7a12-4246-a58a-b5495ef76a22/Mariani-2026-Information%20Fusion-VoR.pdf) (search snippet)

### Inferences
- Recommended hybrid for Grillo:
  1. Compute exact facts locally with trimesh: dimensions, parts, watertightness, base, overhang.
  2. Render a few views (6 orthographic plus 1 isometric, as in A11yShape) off-screen.
  3. Ask the multimodal model only for a qualitative "what does it look like", with the computed facts in the prompt as ground truth, and tell the user which parts are measured and which are AI-generated.
- Accuracy of roughly 74-79% on simple questions means an LLM view description should be presented as a hint, not as verification.

### Gaps
- No study was found that measures LLM description accuracy on arbitrary STL files (without source code) for blind users specifically. A11yShape always also had the OpenSCAD code.
- Off-screen rendering cost on Windows (pyrender, Open3D, VTK) was not evaluated.
