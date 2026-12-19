"""Small original MSTS meshes, RGB ACE textures, signal definitions and logic."""
import struct
from itertools import product


def simisa(path, signature, data):
    path.write_bytes(('SIMISA@@@@@@@@@@JINX0'+signature+'______\r\n\r\n'+data+'\r\n').encode('utf-16'))


def ace(path, rgb):
    n = 32
    header = struct.pack('<6I',1,0,n,n,14,3)+bytes(128)
    header += b''.join(struct.pack('<QQ',8,ch) for ch in (3,4,5))
    offsets = [len(header)+n*4+i*n*3 for i in range(n)]
    path.write_bytes(b'SIMISA@@@@@@@@@@'+header+struct.pack('<32I',*offsets)
                     +b''.join(bytes([v])*n for v in rgb)*n)


def mesh(path, texture, boxes):
    """Boxes are (left,bottom,back,right,top,front) in local metres."""
    points, indices = [], []
    for a,b,c,d,e,f in boxes:
        base = len(points)
        points.extend(product((a,d),(b,e),(c,f)))
        for face in [(0,1,3,2),(4,6,7,5),(0,4,5,1),(2,3,7,6),(0,2,6,4),(1,5,7,3)]:
            i,j,k,l = [base+v for v in face]
            indices.extend([i,j,k,i,k,l])
    n, m = len(points),len(indices)//3
    radius = max(sum(v*v for v in p) for p in points)**.5+1
    coords = ' '.join('point ( %.4f %.4f %.4f )'%p for p in points)
    vertices = ' '.join(f'vertex ( 00000000 {i} 0 ffffffff ff000000 vertex_uvs ( 1 0 ) )' for i in range(n))
    body = f"""shape (
 shape_header ( 00000000 00000000 )
 volumes ( 1 vol_sphere ( vector ( 0 0 0 ) {radius:.3f} ) )
 shader_names ( 1 named_shader ( TexDiff ) )
 texture_filter_names ( 1 named_filter_mode ( Linear ) )
 points ( {n} {coords} )
 uv_points ( 1 uv_point ( 0 0 ) )
 normals ( 1 vector ( 0 1 0 ) )
 sort_vectors ( 1 vector ( 0 0 0 ) )
 colors ( 0 )
 matrices ( 1 matrix HEAD1 ( 1 0 0 0 1 0 0 0 1 0 0 0 ) )
 images ( 1 image ( {texture}.ace ) )
 textures ( 1 texture ( 0 0 0 ff000000 ) )
 light_materials ( 0 )
 light_model_cfgs ( 1 light_model_cfg ( 00000000 uv_ops ( 1 uv_op_copy ( 1 0 ) ) ) )
 vtx_states ( 1 vtx_state ( 00000000 0 -5 0 00000002 ) )
 prim_states ( 1 prim_state ( 00000000 0 tex_idxs ( 1 0 ) 0 0 0 0 1 ) )
 lod_controls ( 1 lod_control ( distance_levels_header ( 0 )
 distance_levels ( 1 distance_level (
 distance_level_header ( dlevel_selection ( 3000 ) hierarchy ( 1 -1 ) )
 sub_objects ( 1 sub_object (
 sub_object_header ( 00000400 -1 0 000001d2 000001c4
 geometry_info ( {m} 1 0 {3*m} 0 0 1 0 0 0
 geometry_nodes ( 1 geometry_node ( 1 0 1 0 0 cullable_prims ( 1 1 {m} ) ) )
 geometry_node_map ( 1 0 ) ) )
 vertices ( {n} {vertices} )
 vertex_sets ( 1 vertex_set ( 0 0 {n} ) )
 primitives ( 2 prim_state_idx ( 0 )
 indexed_trilist ( vertex_idxs ( {3*m} {' '.join(map(str,indices))} )
 normal_idxs ( {m} {'0 3 '*m} ) flags ( {m} {'00000000 '*m} ) ) )
 ) ) ) ) ) ) )"""
    simisa(path,'s1t',body)


def signals(route):
    mesh(route/'SHAPES/RBsignal.s','RBdark',[(-.09,-.4,-.09,.09,5,.09),(-.28,3.4,-.14,.28,5.2,.14)])
    lamps = [('red','STOP','255 40 30'),('amber','APPROACH_1','255 200 20'),('green','CLEAR_2','35 255 85')]
    colors, lights, states, aspects = [],[],[],[]
    for i,(name,aspect,rgb) in enumerate(lamps):
        colors.append(f'LightsTabEntry ( {name} Colour ( 255 {rgb} ) )')
        lights.append(f'SignalLight ( {i} {name} Position ( 0 {3.8+i*.5} 0.18 ) Radius ( 0.19 ) )')
        states.append(f'SignalDrawState ( {i} {name} DrawLights ( 1 DrawLight ( {i} ) ) )')
        aspects.append(f'SignalAspect ( {aspect} {name} )')
    simisa(route/'sigcfg.dat','g0t',f"""
LightTextures ( 1 LightTex ( RB RBwhite.ace 0 0 1 1 ) )
LightsTab ( 3 {' '.join(colors)} )
SignalTypes ( 1 SignalType ( RB3
 SignalFnType ( NORMAL ) SignalLightTex ( RB )
 SignalLights ( 3 {' '.join(lights)} )
 SignalDrawStates ( 3 {' '.join(states)} )
 SignalAspects ( 3 {' '.join(aspects)} )
 SignalNumClearAhead ( 3 ) ) )
SignalShapes ( 1 SignalShape ( RBsignal.s "RailBuilder"
 SignalSubObjs ( 1 SignalSubObj ( 0 HEAD1 "Head" SigSubType ( SIGNAL_HEAD ) SigSubSType ( RB3 ) SignalFlags ( DEFAULT ) ) ) ) )
ScriptFiles ( ScriptFile ( sigscr.dat ) )""")
    simisa(route/'sigscr.dat','g0t',"""
SCRIPT RB3
    state = SIGASP_STOP;
    if (enabled && block_state() == BLOCK_CLEAR)
    {
        if (next_sig_lr(SIGFN_NORMAL) == SIGASP_STOP)
            state = SIGASP_APPROACH_1;
        else
            state = SIGASP_CLEAR_2;
    }
    draw_state = def_draw_state(state);
""")


def materials(root,route):
    for name, color in dict(RBdark=(45,51,59),RBwhite=(255,255,255),RBstone=(167,153,135),
                            RBgreen=(38,95,51),RBmetal=(150,155,164)).items():
        ace(route/'TEXTURES'/f'{name}.ace',color)
    ace(root/'GLOBAL/TEXTURES/RBmetal.ace',(160,163,168))
    ace(route/'TERRTEX/terrain.ace',(87,126,69))
    ace(route/'TERRTEX/microtex.ace',(128,128,128))
    signals(route)
