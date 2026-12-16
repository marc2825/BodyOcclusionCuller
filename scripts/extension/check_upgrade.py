"""Run twice in factory background processes. Supply -- write ROOT FILE then -- read ROOT FILE."""
from pathlib import Path
import sys

import bpy

if not bpy.app.background or bpy.data.filepath or '--factory-startup' not in sys.argv:
    raise RuntimeError("Use a disposable factory session")
mode, root, destination = sys.argv[sys.argv.index("--")+1:]
path = Path(destination).resolve()
if mode not in ("write", "read") or path.suffix != ".blend":
    raise ValueError("Expected write or read and a .blend path")
sys.path[:0] = [str(Path(root).resolve() / p) for p in ("addon", "tests/extension")]
import fixtures as fx
import underwhere
from underwhere import workflow, blender_adapter as adapter

underwhere.register()
try:
    if mode == "write":
        if path.exists():
            raise FileExistsError(path)
        _, _, s = fx.setup(alpha=.5)
        s.scope, s.frames = 'EXPLICIT_FRAMES', '9'
        workflow.run_sync(bpy.context, s)
        s.face_index = 2
        bpy.ops.underwhere.override(action='HIDE', selected=False)
        assert workflow.read_report(s)["overrides"] == {"2": "HIDE"}
        assert bpy.ops.wm.save_as_mainfile(filepath=str(path)) == {'FINISHED'}
    else:
        assert bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False) == {'FINISHED'}
        s = bpy.context.scene.underwhere
        assert s.scope == 'EXPLICIT_FRAMES' and s.frames == '9'
        assert s.body.name == "FixtureBody" and s.occluders[0].object.name == "FixtureShell"
        try:
            workflow.fresh_report(bpy.context, s)
        except adapter.InputError:
            pass
        else:
            raise AssertionError("Reused a stale report")
        report = workflow.run_sync(bpy.context, s)
        assert report["overrides"] == {"2": "HIDE"} and len(report["sampled_states"]) == 2
        assert report["output_plan"]["hidden_faces"] == []
        assert "output_mode" not in report["output_plan"]
        assert not s.poses.spine and not s.extended_recheck
    print("UPGRADE", mode, underwhere.VERSION, "OK")
finally:
    underwhere.unregister()
