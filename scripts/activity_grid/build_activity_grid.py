# Builds the 3D activity grid network. Run with:  SCIRun -s build_activity_grid.py
# Straight-line on purpose: SCIRun's script runner doesn't share top-level defs.
import os

here = os.environ.get("ACTIVITY_GRID_DIR") or (
    os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd())
code = open(os.path.join(here, "activity_voxels.py")).read()

# Bake config from the environment into the module so the saved network stands alone.
for key, env, default in [("REPO", "ACTIVITY_REPO", "."), ("AUTHOR", "ACTIVITY_AUTHOR", ""),
                          ("GITHUB_USER", "GITHUB_USER", ""), ("CALENDAR_FILE", "ACTIVITY_CALENDAR", "")]:
    value = os.environ.get(env, default)
    if key in ("REPO", "CALENDAR_FILE") and value:
        value = os.path.abspath(value)
    code = code.replace(key + ' = "' + default + '"', key + " = " + repr(value), 1)
levels = int(os.environ.get("ACTIVITY_LEVELS", "8"))
code = code.replace("LEVELS = 8", "LEVELS = " + str(levels), 1)

# 53 weeks x 7 days x levels unit cubes, data at cells.
lat = scirun_add_module("CreateLatVol")
scirun_set_module_state(lat, "XSize", 54)
scirun_set_module_state(lat, "YSize", 8)
scirun_set_module_state(lat, "ZSize", levels + 1)
scirun_set_module_state(lat, "ElementSizeNormalized", 1)
scirun_set_module_state(lat, "DataAtLocation", 1)

py = scirun_add_module("InterfaceWithPython")
scirun_set_module_state(py, "PythonCode", code)

setdata = scirun_add_module("SetFieldData")
scirun_connect_modules(lat, 0, setdata, 0)
scirun_connect_modules(py, 0, setdata, 1)

clip = scirun_add_module("ClipFieldByFunction")
scirun_set_module_state(clip, "FunctionString", "DATA1 > -0.5;")
scirun_set_module_state(clip, "ClipMethod", "Element Center")
scirun_connect_modules(setdata, 0, clip, 0)

# GitHub's dark-theme palette: empty-day grey up to bright green.
cmap = scirun_add_module("CreateStandardColorMap")
scirun_set_module_state(cmap, "ColorMapOption", 1)
scirun_set_module_state(cmap, "CustomColor0", "Color(0.09,0.11,0.13)")
scirun_set_module_state(cmap, "CustomColor1", "Color(0.22,0.83,0.33)")
rescale = scirun_add_module("RescaleColorMap")
scirun_set_module_state(rescale, "AutoScale", 1)
scirun_set_module_state(rescale, "FixedMin", 0.0)
scirun_set_module_state(rescale, "FixedMax", float(levels))
scirun_connect_modules(cmap, 0, rescale, 0)
scirun_connect_modules(clip, 0, rescale, 1)

show = scirun_add_module("ShowField")
scirun_set_module_state(show, "ShowEdges", True)
scirun_set_module_state(show, "EdgesColoring", 0)
scirun_set_module_state(show, "DefaultMeshColor", "Color(0.05,0.07,0.09)")
scirun_connect_modules(clip, 0, show, 0)
scirun_connect_modules(rescale, 0, show, 1)

view = scirun_add_module("ViewScene")
# ViewScene auto-views only when first shown, before any geometry: frame the grid here,
# tilted back so the bars stand out of the calendar.
scirun_set_module_state(view, "CameraLookAt", [26.5, 3.5, levels / 2.0])
scirun_set_module_state(view, "CameraDistance", 100.0)
scirun_set_module_state(view, "CameraRotation", [0.99, -0.14, 0.0, 0.0])
scirun_connect_modules(show, 0, view, 0)

# Save first: execute_all holds the network lock until the run ends, so a later API call
# blocks while holding the GIL that InterfaceWithPython needs, a deadlock.
scirun_save_network(os.path.join(here, "activity_grid.srn5"))
scirun_execute_all()
