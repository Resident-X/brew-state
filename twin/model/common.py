"""Shared conventions and helpers for the machine twin's Blender model.

Conventions (every part module follows them):
  * Units are metres. Blender Z is up.
  * The machine stands on the bench plane Z = 0, centred on X = 0, Y = 0.
  * The operator faces the machine looking along +Y: the front panel is at
    Y = -DEPTH / 2, the water tank is at the back (+Y), +X is the operator's right.
  * Every object a module creates is linked into the collection it is given.
  * A part the viewer moves or lights has its origin at its pivot and is listed
    in the manifest the module's build() returns (see MANIFEST below).

MANIFEST entries are dicts:
  {"name": <object name>, "kind": "needle",    "input": "gauge.<id>", "axis": "y",
   "min_deg": 0, "max_deg": -270}            needle rotates about its glTF-local axis
  {"name": ..., "kind": "button",    "control": "<id>", "axis": "z", "travel_m": 0.002}
  {"name": ..., "kind": "knob",      "control": "<id>", "input": "switch.<id>", "axis": "y",
   "min_deg": 0, "max_deg": 90}     shown at max_deg while its switch is on, min_deg while off:
                                    the machine senses a knob only through its microswitch
  {"name": ..., "kind": "indicator", "input": "indicator.<id>", "color": [r, g, b]}
  {"name": ..., "kind": "shell"}               hidden or ghosted to look inside
  {"name": ..., "kind": "internal", "label": "<what it is>"}
  {"name": ..., "kind": "board",    "label": "<which board>"}
"axis" names the glTF-local axis (Blender local Z becomes glTF local Y on export).

Operation mirrored from published state. One object may carry several entries
(a tube is both "internal" and "flow"). "when" lists state inputs that must all
be on (non-zero / true) for the entry to be active; inputs are named
actuator.<id>, switch.<id>, temperature.<id>, pressure.<id>, flow.<id>, weight.<id>,
current.<id>, confirm.<id>, delivery.<id>, machine.<id>, ready.<id>, gauge.<id>,
indicator.<id>.
An entry with "when" may also carry "unless": inputs that must all be off, for a path
a de-energised valve leaves open (a missing input counts as off).
  {"name": ..., "kind": "flow",    "when": ["actuator.pump_coffee", ...],
   "fluid": "water" | "steam" | "coffee"}   a tube that is carrying fluid while active
  {"name": ..., "kind": "stream",  "when": [...], "fluid": ...}
                                    a visible jet (coffee from the spouts, steam from the
                                    wand tip, water from the spout); hidden unless active;
                                    modelled at full size, origin at its source
  {"name": ..., "kind": "heat",    "input": "temperature.<id>", "min_c": 20, "max_c": 150}
                                    glows with temperature
  {"name": ..., "kind": "vibrate", "when": ["actuator.<id>"], "amplitude_m": 0.0004}
  {"name": ..., "kind": "level",   "input": "switch.tank_low", "axis": "y", "low_scale": 0.12}
                                    water, origin at its bottom, scaled along its glTF-local
                                    axis (see the note on what the twin shows, below)

The twin shows only what the machine publishes: what it measures, what it commands
and what its own models estimate. Nothing is bound to a quantity the machine cannot
know (the true water level, where the steam wand points, whether the portafilter is
fitted), and such parts stay at their modelled rest. The inputs follow the sensing the
controller being built has (the controller I/O enumeration in the machine's folder),
not the machine as found. CONTRACT, below, is the contract written once: every kind,
every input a manifest entry may name with its class, and every panel control. The
build checks every entry against it and writes it into the manifest beside the nodes.

The view may exaggerate how a published quantity looks (faster and brighter flow,
stronger heat colour, a pressure glow, a readout beside the part) so that pressure,
temperature and flow rate read at a glance; it never shows a quantity that is not
published. Entries that support this:
  a "flow" entry may carry "rate": "<input>" (the pulse speed and strength follow it,
  full at "rate_max") and "path": [[x, y, z], ...] (the tube's centre line in glTF
  world coordinates, in the direction the fluid moves)
  a "stream" entry may carry "rate" and "rate_max" the same way
  {"name": ..., "kind": "pressure", "input": "pressure.<id>", "max_bar": 12}
                                    a part that glows with a published pressure
  {"name": ..., "kind": "readout", "inputs": ["temperature.coffee", ...], "label": "..."}
                                    an anchor (an empty) where the view may show the
                                    current values of those inputs beside the part
A "level" entry is bound to switch.tank_low and carries "low_scale": the water is
shown at its modelled size while the switch is off, at low_scale while it is on, and
not at all while the machine publishes no tank state.
"""

import math

import bpy

# The manifest contract: the kinds of entry, the classes of state input, every input an
# entry may name with its class, and every panel control. A pure literal, so that a reader
# without Blender (the viewer's tests) can take it from this file as it stands.
CONTRACT = {
    "kinds": ["needle", "button", "knob", "indicator", "shell", "internal", "board",
              "flow", "stream", "heat", "vibrate", "level", "pressure", "readout"],
    "classes": {
        "measured": "what the machine's sensors report",
        "delivery": "what the machine reports of a delivery and of itself; what an operator watches",
        "anticipated": "from sensing not yet fitted; shown only when it is published",
        "commanded": "what the controller drives its outputs to",
        "estimated": "worked out by the machine's own model, published marked as an estimate",
        "driven": "the firmware's own outputs to the panel",
    },
    "inputs": {
        # in the line: the delivered brew water and the steam, degrees C
        "temperature.brew_outlet": "measured",
        "temperature.steam_outlet": "measured",
        # in the line, bar
        "pressure.brew": "measured",
        "pressure.steam": "measured",
        # each thermoblock's casing, degrees C
        "temperature.coffee": "measured",
        "temperature.steam": "measured",
        # the steam wand's sensor, degrees C
        "temperature.milk": "measured",
        # millilitres per second from the flow meter; above zero is "on"
        "flow.coffee": "measured",
        # the knob microswitches and the tank's reed
        "switch.steam": "measured",
        "switch.hot_water": "measured",
        "switch.tank_low": "measured",
        # mains present at each element
        "confirm.heater_coffee": "measured",
        "confirm.heater_steam": "measured",
        # amperes drawn from the supply
        "current.mains": "measured",
        # millilitres dispensed and seconds run in the shot under way or just finished
        "delivery.volume": "delivery",
        "delivery.time": "delivery",
        # "off", "heating", "ready", "brewing", "steaming", "hot_water", "needs_you", "fault"
        "machine.state": "delivery",
        # warm-up progress of each side, 0..1
        "ready.coffee": "delivery",
        "ready.steam": "delivery",
        # grams, from a load cell under the drip tray once one is fitted
        "weight.drip_tray": "anticipated",
        # drive level 0..1, above zero is "on"; the valves on or off
        "actuator.pump_coffee": "commanded",
        "actuator.pump_steam": "commanded",
        "actuator.heater_coffee": "commanded",
        "actuator.heater_steam": "commanded",
        "actuator.valve_three_way": "commanded",
        "actuator.valve_two_way": "commanded",
        # steam flow worked out from the steam pump's drive
        "flow.steam": "estimated",
        # the panel gauges' sweep 0..1 and the panel lamps
        "gauge.brew": "driven",
        "gauge.milk": "driven",
        "indicator.power": "driven",
        "indicator.one_cup": "driven",
        "indicator.two_cup": "driven",
        "indicator.manual": "driven",
        "indicator.program": "driven",
        "indicator.water": "driven",
    },
    "controls": ["power", "one_cup", "two_cup", "manual", "program", "steam", "hot_water"],
}

# The fields of an entry that name state inputs, and the one that names a control.
INPUT_FIELDS = ("input", "rate")
INPUT_LIST_FIELDS = ("when", "unless", "inputs")


def contract_problems(entry):
    """What is wrong with one manifest entry against CONTRACT, as a list of sentences (empty when nothing is)."""
    found = []
    if entry.get("kind") not in CONTRACT["kinds"]:
        found.append(f"kind {entry.get('kind')!r} is not one of the contract's kinds")
    named = [entry[f] for f in INPUT_FIELDS if f in entry]
    for f in INPUT_LIST_FIELDS:
        value = entry.get(f, [])
        named.extend(value if isinstance(value, list) else [value])
    for name in named:
        if name not in CONTRACT["inputs"]:
            found.append(f"input {name!r} is not an input the contract lists")
    if "control" in entry and entry["control"] not in CONTRACT["controls"]:
        found.append(f"control {entry['control']!r} is not a control the contract lists")
    return found

# Overall outside envelope of the machine body, metres: the retailer's published
# 283 x 360 x 347 mm. Published figures disagree between sources and the machine
# record holds no measured outside dimensions yet; refine in one place only.
WIDTH = 0.283
DEPTH = 0.360
HEIGHT = 0.347

_MATERIALS = {
    # name: (base colour rgba, metallic, roughness, alpha)
    "steel_brushed": ((0.72, 0.72, 0.74, 1.0), 1.0, 0.32, 1.0),
    "steel_polished": ((0.86, 0.86, 0.88, 1.0), 1.0, 0.10, 1.0),
    "chrome": ((0.92, 0.92, 0.94, 1.0), 1.0, 0.04, 1.0),
    "cast_alloy": ((0.55, 0.55, 0.56, 1.0), 1.0, 0.55, 1.0),
    "plastic_black": ((0.025, 0.025, 0.028, 1.0), 0.0, 0.45, 1.0),
    "plastic_grey": ((0.22, 0.22, 0.23, 1.0), 0.0, 0.55, 1.0),
    "rubber_black": ((0.015, 0.015, 0.015, 1.0), 0.0, 0.9, 1.0),
    "tank_clear": ((0.75, 0.85, 0.92, 1.0), 0.0, 0.08, 0.28),
    "water": ((0.35, 0.6, 0.85, 1.0), 0.0, 0.05, 0.45),
    "glass": ((0.9, 0.95, 1.0, 1.0), 0.0, 0.03, 0.18),
    "gauge_face": ((0.95, 0.95, 0.93, 1.0), 0.0, 0.6, 1.0),
    "gauge_face_dark": ((0.03, 0.03, 0.035, 1.0), 0.0, 0.6, 1.0),
    "needle_red": ((0.8, 0.05, 0.03, 1.0), 0.0, 0.5, 1.0),
    "print_white": ((0.95, 0.95, 0.95, 1.0), 0.0, 0.6, 1.0),
    "print_black": ((0.02, 0.02, 0.02, 1.0), 0.0, 0.6, 1.0),
    "brass": ((0.78, 0.57, 0.22, 1.0), 1.0, 0.35, 1.0),
    "copper": ((0.85, 0.45, 0.28, 1.0), 1.0, 0.3, 1.0),
    "silicone_tube": ((0.85, 0.85, 0.8, 1.0), 0.0, 0.5, 0.7),
    "wire_red": ((0.7, 0.05, 0.05, 1.0), 0.0, 0.6, 1.0),
    "wire_blue": ((0.05, 0.15, 0.7, 1.0), 0.0, 0.6, 1.0),
    "wire_black": ((0.03, 0.03, 0.03, 1.0), 0.0, 0.6, 1.0),
    "led_off": ((0.25, 0.25, 0.25, 1.0), 0.0, 0.4, 1.0),
}


def mat(name, rgba=None, metallic=0.0, roughness=0.5, alpha=1.0):
    """Return the named shared material, creating it on first use.

    A name outside the shared table is created from the given values, so a
    module can add its own material without editing this file.
    """
    existing = bpy.data.materials.get(name)
    if existing:
        return existing
    if name in _MATERIALS:
        rgba, metallic, roughness, alpha = _MATERIALS[name]
    elif rgba is None:
        raise KeyError(f"unknown material {name!r} and no colour given")
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Alpha"].default_value = alpha
    if alpha < 1.0:
        m.blend_method = "BLEND"
    m.diffuse_color = (rgba[0], rgba[1], rgba[2], alpha)
    return m


def emissive(name, rgb, strength=0.0):
    """A material for an indicator: the viewer raises its emission when lit."""
    existing = bpy.data.materials.get(name)
    if existing:
        return existing
    m = mat(name, (rgb[0] * 0.25, rgb[1] * 0.25, rgb[2] * 0.25, 1.0), 0.0, 0.4)
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Emission Color"].default_value = (rgb[0], rgb[1], rgb[2], 1.0)
    bsdf.inputs["Emission Strength"].default_value = strength
    return m


def link(obj, collection, material=None, parent=None):
    """Move obj into collection only, assign a material and a parent."""
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    collection.objects.link(obj)
    if material is not None and hasattr(obj.data, "materials"):
        obj.data.materials.clear()
        obj.data.materials.append(mat(material) if isinstance(material, str) else material)
    if parent is not None:
        obj.parent = parent
        obj.matrix_parent_inverse = parent.matrix_world.inverted()
    return obj


def box(name, size, location, collection, material=None, bevel=0.0, parent=None, rotation=(0, 0, 0)):
    """An axis-aligned box of full size (x, y, z) centred at location, optionally bevelled."""
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=location, rotation=rotation)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel > 0.0:
        mod = obj.modifiers.new("bevel", "BEVEL")
        mod.width = bevel
        mod.segments = 4
        mod.limit_method = "ANGLE"
        bpy.ops.object.shade_smooth()
        obj.modifiers.new("normals", "WEIGHTED_NORMAL")
    return link(obj, collection, material, parent)


def cylinder(name, radius, depth, location, collection, material=None, rotation=(0, 0, 0),
             vertices=48, bevel=0.0, parent=None):
    """A cylinder along its local Z, centred at location."""
    bpy.ops.mesh.primitive_cylinder_add(radius=radius, depth=depth, location=location,
                                        rotation=rotation, vertices=vertices)
    obj = bpy.context.active_object
    obj.name = name
    bpy.ops.object.shade_smooth()
    if bevel > 0.0:
        mod = obj.modifiers.new("bevel", "BEVEL")
        mod.width = bevel
        mod.segments = 3
        mod.limit_method = "ANGLE"
    obj.modifiers.new("normals", "WEIGHTED_NORMAL")
    return link(obj, collection, material, parent)


def tube(name, points, radius, collection, material=None, parent=None, resolution=8):
    """A round tube through the given points (a smooth bevelled curve), for pipes and wires."""
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth = radius
    curve.bevel_resolution = 4
    curve.resolution_u = resolution
    spline = curve.splines.new("NURBS")
    spline.points.add(len(points) - 1)
    for p, co in zip(spline.points, points):
        p.co = (co[0], co[1], co[2], 1.0)
    spline.use_endpoint_u = True
    spline.order_u = min(4, len(points))
    obj = bpy.data.objects.new(name, curve)
    collection.objects.link(obj)
    if material is not None:
        obj.data.materials.append(mat(material) if isinstance(material, str) else material)
    if parent is not None:
        obj.parent = parent
    return obj


def empty(name, location, collection, parent=None, rotation=(0, 0, 0)):
    """An empty used as a pivot or a group node."""
    obj = bpy.data.objects.new(name, None)
    obj.location = location
    obj.rotation_euler = rotation
    obj.empty_display_size = 0.01
    collection.objects.link(obj)
    if parent is not None:
        obj.parent = parent
    return obj


def boolean_cut(target, cutter, remove_cutter=True):
    """Subtract cutter from target (applied immediately)."""
    mod = target.modifiers.new("cut", "BOOLEAN")
    mod.operation = "DIFFERENCE"
    mod.object = cutter
    mod.solver = "EXACT"
    bpy.context.view_layer.objects.active = target
    # apply the cut ahead of any bevel so the bevel rounds the new edges too
    while target.modifiers[0].name != mod.name:
        bpy.ops.object.modifier_move_up(modifier=mod.name)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    if remove_cutter:
        bpy.data.objects.remove(cutter, do_unlink=True)
    return target


DEG = math.pi / 180.0
