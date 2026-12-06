"""Original one-frame headless CPU render for validation."""
import sys

import bpy

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
bpy.ops.mesh.primitive_cube_add()
cube = bpy.context.object
cube.rotation_euler = (0.3, 0.4, 0.2)
material = bpy.data.materials.new("Ochre")
material.diffuse_color = (0.7, 0.34, 0.09, 1.0)
cube.data.materials.append(material)
bpy.ops.object.camera_add(location=(4, -5, 3), rotation=(1.13, 0, 0.68))
scene.camera = bpy.context.object
bpy.ops.object.light_add(type="SUN", rotation=(0.4, -0.6, -0.3))
bpy.context.object.data.energy = 3
scene.world = bpy.data.worlds.new("World")
scene.world.color = (0.12, 0.12, 0.12)
scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = 8
scene.cycles.use_denoising = False
scene.render.resolution_x = 320
scene.render.resolution_y = 180
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.filepath = sys.argv[sys.argv.index("--") + 1]
bpy.ops.render.render(write_still=True)
