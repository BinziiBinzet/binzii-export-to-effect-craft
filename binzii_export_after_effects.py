# SPDX-FileCopyrightText: 2011-2024 Bartek Skorupa, Les Fées Spéciales
#
# SPDX-License-Identifier: GPL-2.0-or-later

bl_info = {
    "name": "Export: Adobe After Effects (.jsx)",
    "description": ("Export cameras, objects & camera tracking "
                    "3D markers to Adobe After Effects CS3 and above"),
    "author": "Bartek Skorupa, Les Fées Spéciales",
    "version": (0, 2, 3),
    "blender": (4, 2, 0),
    "location": "File > Export > Adobe After Effects (.jsx)",
    "warning": "",
    "doc_url": "https://archive.blender.org/wiki/2015/index.php/"
               "Extensions:2.6/Py/Scripts/Import-Export/Adobe_After_Effects",
    "category": "Import-Export",
}


import bpy
import os
import datetime
from math import degrees
from mathutils import Matrix, Vector, Color


def get_camera_frame_ranges(scene, start, end):
    """Get frame ranges for each marker in the timeline"""
    markers = sorted((m for m in scene.timeline_markers if m.camera is not None),
                     key=lambda m: m.frame, reverse=True)

    if len(markers) <= 1:
        return [[[start, end], scene.camera],]

    camera_frame_ranges = []
    current_frame = end
    for m in markers:
        if m.frame < current_frame:
            camera_frame_ranges.append([[m.frame, current_frame + 1], m.camera])
            current_frame = m.frame - 1
    camera_frame_ranges.reverse()
    camera_frame_ranges[0][0][0] = start
    return camera_frame_ranges


class ObjectExport():
    """Base exporter class"""

    def __init__(self, obj):
        self.obj = obj
        self.name_ae = convert_name(self.obj.name)
        self.keyframes = {}

    def get_prop_keyframe(self, prop_name, value, time):
        """Get keyframe for given property, only if different from previous value"""
        prop_keys = self.keyframes.setdefault(prop_name, [])
        if len(prop_keys) == 0:
            prop_keys.append([time, value, False])
            return

        if value != prop_keys[-1][1]:
            prop_keys.append([time, value, False])
        else:
            prop_keys[-1][2] = True

    def get_keyframe(self, context, width, height, aspect, time, ae_size):
        """Store animation for the current frame"""
        ae_transform = convert_transform_matrix(self.obj.matrix_world,
                                                width, height, aspect, ae_size)

        self.get_prop_keyframe('position', ae_transform[0:3], time)
        self.get_prop_keyframe('orientation', ae_transform[3:6], time)
        self.get_prop_keyframe('scale', ae_transform[6:9], time)

    def get_obj_script(self, include_animation):
        """Get the JSX script for the object"""
        return self.get_type_script() + self.get_anim_script(include_animation) + self.get_post_script()

    def get_type_script(self):
        """Get the basic part of the JSX script"""
        type_script = f'var {self.name_ae} = newComp.layers.addNull();\n'
        type_script += f'{self.name_ae}.name = "{self.name_ae}";\n'
        type_script += f'{self.name_ae}.threeDLayer = true;\n'
        return type_script

    def get_anim_script(self, include_animation):
        """Get the part of the JSX script encoding animation"""
        anim_script = ""

        for prop, keys in self.keyframes.items():
            if include_animation and len(keys) > 1:
                times = ",".join(str(k[0]) for k in keys)
                values = ",".join(str(k[1]) for k in keys).replace(" ", "")
                anim_script += (
                    f'{self.name_ae}.property("{prop}").setValuesAtTimes([{times}],[{values}]);\n')

                if any(k[2] for k in keys):
                    anim_script += (
                        f'var hold_frames = {[i + 1 for i, k in enumerate(keys) if k[2]]};\n'
                        'for (var i = 0; i < hold_frames.length; i++) {\n'
                        f'  {self.name_ae}.property("{prop}").setInterpolationTypeAtKey(hold_frames[i], KeyframeInterpolationType.HOLD);\n'
                        '}\n')
            else:
                value = str(keys[0][1]).replace(" ", "")
                anim_script += (
                    f'{self.name_ae}.property("{prop}").setValue({value});\n')

        anim_script += '\n'
        return anim_script

    def get_post_script(self):
        return ""


class CameraExport(ObjectExport):
    def __init__(self, obj, start_time=None, end_time=None):
        super().__init__(obj)
        self.start_time = start_time
        self.end_time = end_time

    def get_keyframe(self, context, width, height, aspect, time, ae_size):
        ae_transform = convert_transform_matrix(self.obj.matrix_world,
                                                width, height, aspect, ae_size)
        zoom = convert_lens(self.obj, width, height, aspect)

        self.get_prop_keyframe('position', ae_transform[0:3], time)
        self.get_prop_keyframe('orientation', ae_transform[3:6], time)
        self.get_prop_keyframe('zoom', zoom, time)

    def get_type_script(self):
        type_script = f'var {self.name_ae} = newComp.layers.addCamera("{self.name_ae}",[0,0]);\n'
        if self.start_time is not None:
            type_script += f'{self.name_ae}.inPoint = {self.start_time};\n'
            type_script += f'{self.name_ae}.outPoint = {self.end_time};\n'
        type_script += f'{self.name_ae}.autoOrient = AutoOrientType.NO_AUTO_ORIENT;\n'
        return type_script


class LightExport(ObjectExport):
    def get_keyframe(self, context, width, height, aspect, time, ae_size):
        ae_transform = convert_transform_matrix(self.obj.matrix_world,
                                                width, height, aspect, ae_size)
        self.type = self.obj.data.type
        color = list(self.obj.data.color)
        intensity = self.obj.data.energy * 10.0

        self.get_prop_keyframe('position', ae_transform[0:3], time)
        if self.type in {'SPOT', 'SUN'}:
            self.get_prop_keyframe('orientation', ae_transform[3:6], time)
        self.get_prop_keyframe('intensity', intensity, time)
        self.get_prop_keyframe('Color', color, time)
        if self.type == 'SPOT':
            cone_angle = degrees(self.obj.data.spot_size)
            self.get_prop_keyframe('Cone Angle', cone_angle, time)
            cone_feather = self.obj.data.spot_blend * 100.0
            self.get_prop_keyframe('Cone Feather', cone_feather, time)

    def get_type_script(self):
        type_script = f'var {self.name_ae} = newComp.layers.addLight("{self.name_ae}", [0.0, 0.0]);\n'
        type_script += f'{self.name_ae}.autoOrient = AutoOrientType.NO_AUTO_ORIENT;\n'
        type_script += f'{self.name_ae}.lightType = LightType.SPOT;\n'
        return type_script

    def get_post_script(self):
        if self.obj.data.type == 'SUN':
            post_script = f'{self.name_ae}.lightType = LightType.PARALLEL;\n'
        elif self.obj.data.type == 'SPOT':
            post_script = f'{self.name_ae}.lightType = LightType.SPOT;\n'
        else:
            post_script = f'{self.name_ae}.lightType = LightType.POINT;\n'
        return post_script


class ImageExport(ObjectExport):
    def get_keyframe(self, context, width, height, aspect, time, ae_size):
        plane_matrix = get_image_plane_matrix(self.obj)
        plane_matrix = plane_matrix @ Matrix.Scale(100.0 / width, 4)

        ae_transform = convert_transform_matrix(plane_matrix,
                                                width, height, aspect, ae_size)
        opacity = 0.0 if self.obj.hide_render else 100.0

        if not hasattr(self, 'filepath'):
            self.filepath = get_image_filepath(self.obj)

        image_width, image_height = get_image_size(self.obj)
        ratio_to_comp = image_width / width
        scale = ae_transform[6:9]
        if image_height != 0.0:
            scale[1] *= image_width / image_height
        if ratio_to_comp != 0.0:
            scale[0] /= ratio_to_comp
            scale[1] /= ratio_to_comp

        self.get_prop_keyframe('position', ae_transform[0:3], time)
        self.get_prop_keyframe('orientation', ae_transform[3:6], time)
        self.get_prop_keyframe('scale', scale, time)
        self.get_prop_keyframe('opacity', opacity, time)

    def get_type_script(self):
        type_script = f'var newFootage = app.project.importFile(new ImportOptions(File("{self.filepath}")));\n'
        type_script += 'newFootage.parentFolder = footageFolder;\n'
        type_script += f'var {self.name_ae} = newComp.layers.add(newFootage);\n'
        type_script += f'{self.name_ae}.threeDLayer = true;\n'
        type_script += f'{self.name_ae}.name = "{self.name_ae}";\n'
        return type_script


class SolidExport(ObjectExport):
    def get_keyframe(self, context, width, height, aspect, time, ae_size):
        plane_matrix = get_plane_matrix(self.obj)
        plane_matrix = plane_matrix @ Matrix.Scale(100.0 / width, 4)

        ae_transform = convert_transform_matrix(plane_matrix,
                                                width, height, aspect, ae_size)
        opacity = 0.0 if self.obj.hide_render else 100.0

        if not hasattr(self, 'color'):
            self.color = get_plane_color(self.obj)
        if not hasattr(self, 'width'):
            self.width = width
        if not hasattr(self, 'height'):
            self.height = height

        scale = ae_transform[6:9]
        scale[1] *= width / height

        self.get_prop_keyframe('position', ae_transform[0:3], time)
        self.get_prop_keyframe('orientation', ae_transform[3:6], time)
        self.get_prop_keyframe('scale', scale, time)
        self.get_prop_keyframe('opacity', opacity, time)

    def get_type_script(self):
        type_script = f'var {self.name_ae} = newComp.layers.addSolid({self.color},"{self.name_ae}",{self.width},{self.height},1.0);\n'
        type_script += f'{self.name_ae}.source.parentFolder = footageFolder;\n'
        type_script += f'{self.name_ae}.threeDLayer = true;\n'
        return type_script


class CamBundleExport(ObjectExport):
    def __init__(self, obj, track):
        self.obj = obj
        self.track = track
        self.name_ae = convert_name(f'{obj.name}__{track.name}')
        self.keyframes = {}

    def get_keyframe(self, context, width, height, aspect, time, ae_size):
        matrix = self.obj.matrix_basis @ Matrix.Translation(self.track.bundle)
        ae_transform = convert_transform_matrix(matrix,
                                                width, height, aspect, ae_size)

        self.get_prop_keyframe('position', ae_transform[0:3], time)
        self.get_prop_keyframe('orientation', ae_transform[3:6], time)

    def get_type_script(self):
        type_script = f'var {self.name_ae} = newComp.layers.addNull();\n'
        type_script += f'{self.name_ae}.name = "{self.name_ae}";\n'
        type_script += f'{self.name_ae}.threeDLayer = true;\n'
        return type_script


def get_camera_bundles(scene, camera):
    cam_bundles = []

    for constraint in camera.constraints:
        if constraint.type == 'CAMERA_SOLVER':
            if constraint.use_active_clip:
                clip = scene.active_clip
            else:
                clip = constraint.clip

            for track in clip.tracking.tracks:
                if track.has_bundle:
                    cam_bundles.append(CamBundleExport(camera, track))

    return cam_bundles


def get_selection(op, context):
    """Create manageable list of selected objects"""
    cameras = []
    solids = []
    images = []
    lights = []
    cam_bundles = []
    nulls = []

    scene = context.scene
    fps = scene.render.fps / scene.render.fps_base

    if op.collection:
        if op.collection not in bpy.data.collections:
            op.report({'ERROR'}, "Collection '%s' was not found" % op.collection)
            return {'CANCELLED'}
        objects = bpy.data.collections[op.collection].all_objects
    elif op.use_selected:
        objects = bpy.context.selected_objects
    else:
        objects = bpy.data.objects

    if op.include_active_cam and context.scene.camera is not None:
        for frame_range, camera in get_camera_frame_ranges(
                context.scene,
                context.scene.frame_start, context.scene.frame_end):

            if (op.include_cam_bundles
                    and camera not in (cam.obj for cam in cameras)):
                cam_bundles.extend(
                    get_camera_bundles(context.scene, camera))

            cameras.append(
                CameraExport(camera,
                             (frame_range[0] - scene.frame_start) / fps,
                             (frame_range[1] - scene.frame_start) / fps))

    for obj in objects:
        if op.use_visible and not obj.visible_get():
            continue

        if obj.type == 'CAMERA':
            if obj in (cam.obj for cam in cameras):
                continue
            cameras.append(CameraExport(obj))
            if op.include_cam_bundles:
                cam_bundles.extend(get_camera_bundles(context.scene, obj))

        elif op.include_image_planes and is_image_plane(obj):
            images.append(ImageExport(obj))

        elif op.include_solids and is_plane(obj):
            solids.append(SolidExport(obj))

        else:
            if obj.type == 'LIGHT':
                lights.append(LightExport(obj))
            else:
                nulls.append(ObjectExport(obj))

    return {'cameras': cameras,
            'images': images,
            'solids': solids,
            'lights': lights,
            'nulls': nulls,
            'cam_bundles': cam_bundles}


def get_first_material(obj):
    for slot in obj.material_slots:
        if slot.material is not None:
            return slot.material


def get_image_node(mat):
    for node in mat.node_tree.nodes:
        if node.type == "TEX_IMAGE":
            return node.image


def get_plane_color(obj):
    if obj.active_material is None:
        color = (0.5,) * 3
    elif obj.active_material:
        from bpy_extras import node_shader_utils
        wrapper = node_shader_utils.PrincipledBSDFWrapper(obj.active_material)
        color = Color(wrapper.base_color[:3]) + wrapper.emission_color

    return str(list(color))


def is_plane(obj):
    if obj.type != 'MESH':
        return False

    if len(obj.data.polygons) != 1:
        return False

    if len(obj.data.polygons[0].vertices) != 4:
        return False

    v1, v2, v3, v4 = (obj.data.vertices[v].co for v in obj.data.polygons[0].vertices)

    if -v1 + v2 + v4 != v3:
        return False

    if (v2 - v1).dot(v4 - v1) != 0.0:
        return False

    return True


def is_image_plane(obj):
    if not is_plane(obj):
        return False

    if len(obj.material_slots) == 0:
        return False

    mat = get_first_material(obj)
    if mat is None:
        return False

    img = get_image_node(mat)
    if img is None:
        return False

    if len(obj.data.vertices) != 4:
        return False

    if not get_image_plane_matrix(obj):
        return False

    return True


def get_image_filepath(obj):
    mat = get_first_material(obj)
    img = get_image_node(mat)
    filepath = img.filepath
    filepath = bpy.path.abspath(filepath)
    filepath = os.path.abspath(filepath)
    filepath = filepath.replace('\\', '\\\\')
    return filepath


def get_image_size(obj):
    mat = get_first_material(obj)
    img = get_image_node(mat)
    return img.size


def get_plane_matrix(obj):
    v1, v2, v3, v4 = (obj.data.vertices[v].co for v in obj.data.polygons[0].vertices)

    p0 = obj.matrix_world @ v1
    px = obj.matrix_world @ v2 - p0
    py = obj.matrix_world @ v4 - p0

    rot_mat = Matrix((px, py, px.cross(py))).transposed().to_4x4()
    trans_mat = Matrix.Translation(p0 + (px + py) / 2.0)
    mat = trans_mat @ rot_mat

    return mat


def get_image_plane_matrix(obj):
    p0, px, py = None, None, None
    for p_i, p in enumerate(obj.data.uv_layers.active.data):
        if p.uv == Vector((0, 0)):
            p0 = p_i
        elif p.uv == Vector((1, 0)):
            px = p_i
        elif p.uv == Vector((0, 1)):
            py = p_i

    if None in (p0, px, py):
        return False

    verts = obj.data.vertices
    loops = obj.data.loops

    p0 = obj.matrix_world @ verts[loops[p0].vertex_index].co
    px = obj.matrix_world @ verts[loops[px].vertex_index].co - p0
    py = obj.matrix_world @ verts[loops[py].vertex_index].co - p0

    rot_mat = Matrix((px, py, px.cross(py))).transposed().to_4x4()
    trans_mat = Matrix.Translation(p0 + (px + py) / 2.0)
    mat = trans_mat @ rot_mat

    return mat


def convert_name(name):
    """Convert names of objects to avoid errors in AE"""
    if not name or not name[0].isalpha():
        name = "_" + (name or "Obj")
    name = bpy.path.clean_name(name)
    name = name.replace("-", "_")

    return name


def get_default_comp_name():
    if bpy.data.filepath:
        return convert_name(os.path.splitext(os.path.basename(bpy.data.filepath))[0])
    return "BlendCam"


def escape_js_string(value):
    return value.replace("\\", "\\\\").replace('"', '\\"')


def convert_transform_matrix(matrix, width, height, aspect, ae_size=100.0):
    b_loc = matrix.to_translation()
    b_rot = matrix.to_euler('ZYX')
    b_scale = matrix.to_scale()

    x = (b_loc.x * 100.0 / aspect + width / 2.0) * ae_size / 100.0
    y = (-b_loc.z * 100.0 + height / 2.0) * ae_size / 100.0
    z = (b_loc.y * 100.0) * ae_size / 100.0

    rx = degrees(b_rot.x) - 90.0
    ry = -degrees(b_rot.y)
    rz = -degrees(b_rot.z)

    sx = b_scale.x * ae_size
    sy = b_scale.y * ae_size
    sz = b_scale.z * ae_size

    return [x, y, z, rx, ry, rz, sx, sy, sz]


def convert_lens(camera, width, height, aspect):
    if camera.data.sensor_fit == 'VERTICAL':
        sensor = camera.data.sensor_height
    else:
        sensor = camera.data.sensor_width

    if (camera.data.sensor_fit == 'VERTICAL'
            or camera.data.sensor_fit == 'AUTO'
            and (width / height) * aspect < 1.0):
        dimension = height
    else:
        dimension = width

    zoom = camera.data.lens * dimension / sensor * aspect

    return zoom


def write_jsx_file(context, file, selection, include_animation, ae_size, comp_name_input, folder_name_input):
    """jsx script for AE / EffectCraft creation"""

    print("\n---------------------------\n"
          "- Export to After Effects -\n"
          "---------------------------")

    scene = context.scene
    width = scene.render.resolution_x
    height = scene.render.resolution_y
    aspect_x = scene.render.pixel_aspect_x
    aspect_y = scene.render.pixel_aspect_y
    aspect = aspect_x / aspect_y
    if include_animation:
        frame_end = scene.frame_end + 1
    else:
        frame_end = scene.frame_start + 1
    fps = scene.render.fps / scene.render.fps_base
    duration = (frame_end - scene.frame_start) / fps

    frame_current = scene.frame_current
    context.window_manager.progress_begin(scene.frame_start, frame_end)

    for frame in range(scene.frame_start, frame_end):
        context.window_manager.progress_update(frame)
        print("Working on frame: " + str(frame))
        scene.frame_set(frame)

        time = (frame - scene.frame_start) / fps

        for obj_type in selection.values():
            for obj in obj_type:
                obj.get_keyframe(context, width, height, aspect, time, ae_size)

    context.window_manager.progress_end()

    clean_comp_name = comp_name_input.strip() if comp_name_input.strip() else get_default_comp_name()
    clean_folder_name = folder_name_input.strip()

    comp_name_js = escape_js_string(clean_comp_name)
    folder_name_js = escape_js_string(clean_folder_name)

    with open(file, 'w') as jsx_file:
        jsx_file.write('#target AfterEffects\n\n')
        jsx_file.write('/**************************************\n')
        jsx_file.write(f'Scene : {scene.name}\n')
        jsx_file.write(f'Resolution : {width} x {height}\n')
        jsx_file.write(f'Duration : {duration}\n')
        jsx_file.write(f'FPS : {fps}\n')
        jsx_file.write(f'Date : {datetime.datetime.now()}\n')
        jsx_file.write('Exported with io_export_after_effects.py\n')
        jsx_file.write('**************************************/\n\n\n\n')

        jsx_file.write("function compFromBlender(){\n")
        jsx_file.write(f'var compName = "{comp_name_js}";\n')
        jsx_file.write(f'var rootFolderName = "{folder_name_js}";\n')
        jsx_file.write('var rootFolder = null;\n')
        jsx_file.write('if (rootFolderName !== "") {\n')
        jsx_file.write('    rootFolder = app.project.items.addFolder(rootFolderName);\n')
        jsx_file.write('}\n\n')

        jsx_file.write(
            f'var newComp = app.project.items.addComp(compName, {width}, '
            f'{height}, {aspect}, {duration}, {fps});\n'
        )
        jsx_file.write(f'newComp.displayStartTime = {scene.frame_start / fps};\n')
        jsx_file.write('if (rootFolder !== null) { newComp.parentFolder = rootFolder; }\n\n')

        jsx_file.write('var footageFolder = app.project.items.addFolder(compName + "_layers");\n')
        jsx_file.write('if (rootFolder !== null) { footageFolder.parentFolder = rootFolder; }\n\n\n')

        for obj_type in ('cam_bundles', 'nulls', 'solids', 'images', 'lights', 'cameras'):
            if len(selection[obj_type]):
                type_name = 'CAMERA 3D MARKERS' if obj_type == 'cam_bundles' else obj_type.upper()
                jsx_file.write(f'// **************  {type_name}  **************\n\n')
                for obj in selection[obj_type]:
                    jsx_file.write(obj.get_obj_script(include_animation))
                jsx_file.write('\n')

        jsx_file.write('if (typeof newComp.openInViewer === "function") {\n')
        jsx_file.write('    newComp.openInViewer();\n')
        jsx_file.write('}\n')
        jsx_file.write("}\n\n\n")
        jsx_file.write('app.beginUndoGroup("Import Blender animation data");\n')
        jsx_file.write('compFromBlender();\n')
        jsx_file.write('app.endUndoGroup();\n\n\n')

    scene.frame_set(frame_current)


##########################################
# ExportJsx class register/unregister
##########################################


from bpy_extras.io_utils import ExportHelper
from bpy.props import StringProperty, BoolProperty, FloatProperty


class IO_OT_export_after_effects(bpy.types.Operator, ExportHelper):
    """Export selected cameras and objects animation to After Effects"""
    bl_idname = "export.jsx"
    bl_label = "Export to Adobe After Effects"
    bl_options = {'PRESET', 'UNDO'}
    filename_ext = ".jsx"

    filter_glob: StringProperty(default="*.jsx", options={'HIDDEN'})

    comp_name: StringProperty(
        name="Comp Name",
        description="Name of the created composition (defaults to .blend file name or BlendCam if unsaved)",
        default="BlendCam",
    )
    folder_name: StringProperty(
        name="Folder Name",
        description="Parent folder in Project panel containing the comp and layers folder (leave empty for root)",
        default="CAM",
    )
    collection: StringProperty(
        name="Source Collection",
        description="Export only objects from this collection (and its children)",
        default="",
    )

    include_animation: BoolProperty(
        name="Animation",
        description="Export camera and object animations",
        default=True,
    )
    include_active_cam: BoolProperty(
        name="Scene Cameras",
        description="Export the scene cameras (including cameras switching through timeline markers)",
        default=True,
    )
    use_selected: BoolProperty(
        name="Selected Only",
        description="Export only selected objects instead of all supported objects",
        default=False,
    )
    use_visible: BoolProperty(
        name="Visible Only",
        description="Export only visible objects instead of all supported objects",
        default=False,
    )
    include_cam_bundles: BoolProperty(
        name="Camera 3D Markers",
        description="Export 3D markers of the camera motion solution for the exported cameras",
        default=True,
    )
    include_image_planes: BoolProperty(
        name="Image Planes",
        description="Export image mesh objects as AE footage",
        default=True,
    )
    include_solids: BoolProperty(
        name="Solids",
        description="Export rectangular mesh objects as AE solids",
        default=True,
    )
    ae_size: FloatProperty(
        name="Scale",
        description="Scale of the AE composition in pixels per Blender unit",
        default=100.0,
        min=0.0,
        soft_max=10000.0,
    )

    def invoke(self, context, event):
        # Isi otomatis Comp Name sesuai nama file .blend saat dialog export dibuka
        self.comp_name = get_default_comp_name()
        return super().invoke(context, event)

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False

        header, body = layout.panel("import_after_effects_output", default_closed=False)
        header.label(text="Output")
        if body:
            body.prop(self, "comp_name")
            body.prop(self, "folder_name")

        header, body = layout.panel("import_after_effects_selection", default_closed=False)
        header.label(text="Selection")
        if body:
            body.prop(self, "include_active_cam")
            if context.space_data.type == "FILE_BROWSER":
                body.prop(self, "use_selected")
                body.prop(self, "use_visible")

        header, body = layout.panel("import_after_effects_include", default_closed=False)
        header.label(text="Include")
        if body:
            body.prop(self, "include_animation")
            body.prop(self, "include_image_planes")
            body.prop(self, "include_solids")
            body.prop(self, "include_cam_bundles")

        header, body = layout.panel("import_after_effects_transform", default_closed=False)
        header.label(text="Transform")
        if body:
            body.prop(self, "ae_size")

    def execute(self, context):
        selection = get_selection(self, context)
        if not any(obs for obs in selection.values()):
            self.report({'ERROR'}, "No object found to export")
            return {'CANCELLED'}
        write_jsx_file(
            context,
            self.filepath,
            selection,
            self.include_animation,
            self.ae_size,
            self.comp_name,
            self.folder_name,
        )
        print("\nExport to After Effects completed")
        return {'FINISHED'}


class IO_FH_export_after_effects(bpy.types.FileHandler):
    bl_idname = "IO_FH_export_after_effects"
    bl_label = "Adobe After Effects"
    bl_export_operator = "export.jsx"
    bl_file_extensions = ".jsx"


def menu_func(self, context):
    self.layout.operator(
        IO_OT_export_after_effects.bl_idname, text="Adobe After Effects (.jsx)")


def register():
    bpy.utils.register_class(IO_OT_export_after_effects)
    bpy.utils.register_class(IO_FH_export_after_effects)
    bpy.types.TOPBAR_MT_file_export.append(menu_func)


def unregister():
    bpy.utils.unregister_class(IO_OT_export_after_effects)
    bpy.utils.unregister_class(IO_FH_export_after_effects)
    bpy.types.TOPBAR_MT_file_export.remove(menu_func)


if __name__ == "__main__":
    register()
