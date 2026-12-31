# SPDX-License-Identifier: GPL-3.0-or-later
"""Trusted internal driver only. The Rust adapter supplies validated JSON."""
import bpy
import json
import math
import sys
from pathlib import Path

def linear(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

def color(s):
    return tuple(linear(int(s[i:i+2],16)) for i in [1,3,5]) + (1.0,)

def easing(k,t):
    t = max(0.0,min(1.0,t))
    if k == 'linear': return t
    if k == 'cubic_in': return t*t*t
    if k == 'cubic_out': return 1-(1-t)**3
    if k == 'cubic_in_out': return 4*t*t*t if t<0.5 else 1-4*(1-t)**3
    if k == 'quint_out': return 1-(1-t)**5
    raise ValueError('unsupported easing')

def vertices(layer):
    w,h = layer['width']/200,layer['height']/200
    if layer['kind']=='circle':
        return [(w*math.cos(2*math.pi*i/128), h*math.sin(2*math.pi*i/128),0) for i in range(128)]
    radius=layer['radius']/100
    if radius==0:
        return [(-w,-h,0),(w,-h,0),(w,h,0),(-w,h,0)]
    coords=[]
    for cx,cy,a in [(w-radius,h-radius,0),(-w+radius,h-radius,90),(-w+radius,-h+radius,180),(w-radius,-h+radius,270)]:
        for i in range(12):
            theta=math.radians(a+i*90/11)
            coords.append((cx+radius*math.cos(theta),cy+radius*math.sin(theta),0))
    return coords

def make_layer(layer,index,scene):
    pts=vertices(layer)
    mesh=bpy.data.meshes.new(f'Shape{index}')
    mesh.from_pydata(pts,[],[list(range(len(pts)))])
    mesh.update()
    obj=bpy.data.objects.new(f'Layer{index}',mesh)
    scene.collection.objects.link(obj)
    obj.location.z=index*.02
    mat=bpy.data.materials.new(f'Paint{index}')
    mat.use_nodes=True
    nt=mat.node_tree
    nt.nodes.clear()
    emission=nt.nodes.new('ShaderNodeEmission')
    emission.inputs['Color'].default_value=color(layer['color'])
    emission.inputs['Strength'].default_value=1
    out=nt.nodes.new('ShaderNodeOutputMaterial')
    nt.links.new(emission.outputs['Emission'],out.inputs['Surface'])
    mesh.materials.append(mat)
    return obj

def set_pose(obj,layer,p,ms):
    u=easing(layer['easing'],(ms-layer['start_ms'])/(layer['end_ms']-layer['start_ms']))
    mix=lambda a,b:a+(b-a)*u
    x=mix(layer['x0'],layer['x1'])
    y=mix(layer['y0'],layer['y1'])
    obj.location.x=(x+layer['width']/2-p['width']/2)/100
    obj.location.y=(p['height']/2-y-layer['height']/2)/100
    s=mix(layer['scale_from'],layer['scale_to'])
    obj.scale=(s,s,1)
    obj.rotation_euler.z=-math.radians(mix(layer['rotation_from_deg'],layer['rotation_to_deg']))

def main():
    args=sys.argv[sys.argv.index('--')+1:]
    if len(args)!=2: raise ValueError('internal driver arguments')
    plan=Path(args[0]);frames_path=Path(args[1])
    p=json.loads(plan.read_text(encoding='utf-8'))
    # All user-controlled schema/paths validated by Rust; no imports, files,
    # expressions, scripts, blend files, asset paths or evaluated code accepted.
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete(use_global=False)
    scene=bpy.context.scene
    scene.render.engine='CYCLES'
    scene.cycles.device='CPU'
    scene.cycles.samples=p['samples']
    scene.cycles.use_adaptive_sampling=False
    scene.cycles.use_denoising=False
    scene.cycles.max_bounces=0
    scene.cycles.seed=0
    scene.cycles.use_animated_seed=False
    # On these tiny generated flat scenes, the measured persistent-data
    # mode did not improve median wall time. Leave it off to avoid retaining
    # unnecessary render data; revisit for genuinely complex future scenes.
    scene.render.use_persistent_data=False
    scene.render.threads_mode='FIXED'
    scene.render.threads=2
    scene.render.resolution_x=p['width']
    scene.render.resolution_y=p['height']
    scene.render.resolution_percentage=100
    scene.render.fps=p['fps']
    scene.render.fps_base=1.0
    scene.render.film_transparent=False
    scene.render.image_settings.file_format='PNG'
    scene.render.image_settings.color_mode='RGB'
    scene.render.image_settings.color_depth='8'
    scene.render.image_settings.compression=15
    scene.render.dither_intensity=0
    scene.view_settings.view_transform='Standard'
    scene.view_settings.look='None'
    scene.view_settings.exposure=0
    scene.view_settings.gamma=1
    scene.world=bpy.data.worlds.new('Background')
    scene.world.use_nodes=True
    scene.world.node_tree.nodes.get('Background').inputs['Color'].default_value=color(p['background'])
    scene.world.node_tree.nodes.get('Background').inputs['Strength'].default_value=1.0
    camera=bpy.data.cameras.new('Ortho')
    camera.type='ORTHO'
    camera.sensor_fit='HORIZONTAL'
    camera.ortho_scale=p['width']/100
    camera.clip_start=0.01;camera.clip_end=100
    obj=bpy.data.objects.new('Camera',camera)
    scene.collection.objects.link(obj)
    obj.location=(0,0,20)
    scene.camera=obj
    objects=[make_layer(l,i,scene) for i,l in enumerate(p['layers'])]
    n=p['duration_ms']*p['fps']//1000
    for i in range(n):
        scene.frame_set(i+1)
        for obj,l in zip(objects,p['layers']):set_pose(obj,l,p,i*1000/p['fps'])
        scene.render.filepath=str(frames_path/f'frame{i:04d}.png')
        bpy.ops.render.render(write_still=True)

if __name__=='__main__':main()
