"""Build an isolated Open Rails content root. No edits to installed simulators."""
import json
import math
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from assets import ace, materials, mesh, simisa
from terrain import Elevation, tile, write_tile, _world_filename
from scene import interpolate


def pos(point):
    x,y,z = point[:3]
    tx,tz = tile(x,z)
    return tx,tz,x-2048*tx,y,z-2048*tz


def location(point):
    return '%d %d %.5f %.5f %.5f'%pos(point)


def angles(a,b):
    dx,dy,dz = [v-u for u,v in zip(a[:3],b[:3])]
    return math.atan2(dx,dz), -math.atan2(dy,math.hypot(dx,dz))


def extent(points):
    xs,zs = zip(*points)
    return min(xs),min(zs),max(xs),max(zs)


def trees(poly):
    # Even/odd scanline fill. Bound the density for very large polygons.
    left,bottom,right,top = extent(poly)
    step = max(30,math.sqrt((right-left)*(top-bottom)/420))
    z = bottom+step/2
    while z<top:
        crossings = sorted(a+(c-a)*(z-b)/(d-b) for (a,b),(c,d) in zip(poly,poly[1:]+poly[:1])
                           if min(b,d)<=z<max(b,d))
        for a,b in zip(crossings[::2],crossings[1::2]):
            x = a+step/2
            while x<b:
                yield x,z
                x += step
        z += step


class Content:
    def __init__(self,root,r,folder,electric):
        self.root = root
        self.route = root/'ROUTES/RailBuilder'
        self.r = r
        self.line = r['line']
        self.electric = electric
        self.model = Elevation(folder,r['origin'],r['anchors'])
        self.world = defaultdict(list)
        self.items = []
        self.nodes = {}
        self.sections = []
        self.shapes = []
        self.cache = {}
        self.refs = defaultdict(list)
        self.tiles = set()
        self.lines = []
        for path in ['WORLD','TILES','TERRTEX','SHAPES','TEXTURES','PATHS','OpenRails',
                     'ENVFILES/TEXTURES','SOUND','ACTIVITIES','SERVICES','TRAFFIC','LO_TILES']:
            (self.route/path).mkdir(parents=True)
        for path in ['GLOBAL/SHAPES','GLOBAL/TEXTURES','TRAINS/CONSISTS','TRAINS/TRAINSET']:
            (root/path).mkdir(parents=True)

    def add(self,kind,name,point,yaw=0,pitch=0,extra=''):
        tx,tz,x,y,z = pos(point)
        lst = self.world[tx,tz]
        uid = len(lst)+1
        a,b = yaw/2,pitch/2
        q = (math.cos(a)*math.sin(b),math.sin(a)*math.cos(b),-math.sin(a)*math.sin(b),math.cos(a)*math.cos(b))
        filename = f"FileName ( {name}.s )" if kind!="Platform" else ""
        lst.append(f'{kind} ( UiD ( {uid} ) {filename} {extra} StaticFlags ( 00000000 ) '
                   f'Position ( {x:.5f} {y:.5f} {z:.5f} ) QDirection ( {" ".join("%.9f"%v for v in q)} ) VDbId ( 0 ) )')
        return uid

    def box(self,kind,texture,point,width,height,length,yaw=0,pitch=0):
        w,h,l = (max(.01,round(v,2)) for v in (width,height,length))
        key = (kind,w,h,l)
        if key not in self.cache:
            name = f'RB{kind}{len(self.cache)}'
            mesh(self.route/'SHAPES'/(name+'.s'),texture,[(-w/2,0,0,w/2,h,l)])
            self.cache[key] = name
        self.add('Static',self.cache[key],point,yaw,pitch)

    def track(self,a,b):
        length = round(math.dist(a,b),5)
        if length<.001:
            raise ValueError("Слишком короткая секция")
        if length not in self.cache:
            idx = len(self.sections)+1
            name = f'RBtrack{idx}'
            self.sections.append(f'TrackSection ( {idx} SectionSize ( 1.52 {length:.5f} ) )')
            self.shapes.append(f'TrackShape ( {idx} FileName ( {name}.s ) NumPaths ( 1 ) SectionIdx ( 1 0 0 0 0 {idx} ) )')
            boxes = [(x-.04,-.13,0,x+.04,.005,length) for x in (-.76,.76)]
            mesh(self.root/'GLOBAL/SHAPES'/(name+'.s'),'RBmetal',boxes)
            self.cache[length] = idx
        idx = self.cache[length]
        yaw,pitch = angles(a,b)
        uid = self.add('TrackObj',f'RBtrack{idx}',a,yaw,pitch,f'SectionIdx ( {idx} ) Elevation ( 0 )')
        self.box('bed','RBdark',(a[0],a[1]-.36,a[2]),3.3,.21,length,yaw,pitch)
        if self.electric:
            self.box('mast','RBmetal',(a[0]+3*math.cos(yaw),a[1]-.4,a[2]-3*math.sin(yaw)),.22,7,.22)
            self.box('arm','RBmetal',(a[0]+1.45*math.cos(yaw),a[1]+6.1,a[2]-1.45*math.sin(yaw)),3.4,.08,.09,yaw)
        tx,tz = pos(a)[:2]
        return idx,uid,f'{idx} {idx} {tx} {tz} {uid} 0 1 00 {location(a)} {pitch:.9f} {yaw:.9f} 0'

    def item(self,vec,line,s,kind,details):
        a = interpolate(line,s)
        tx,tz,x,y,z = pos(a)
        i = len(self.items)
        self.refs[vec].append((s,i))
        self.items.append(f'{kind}Item ( TrItemId ( {i} ) TrItemRData ( {x:.5f} {y:.5f} {z:.5f} {tx} {tz} ) '
                          f'TrItemSData ( {s-line[0][3]:.4f} 00000000 ) {details} )')
        return a,i

    def markers(self,vec,line,last):
        lo,hi = line[0][3],line[-1][3]
        margin = min(.5,(hi-lo)/10)
        for s in self.r['signals_m']:
            if s<lo or s>=hi and not last:
                continue
            s = min(hi-margin,max(lo+margin,s))
            x,i = self.item(vec,line,s,'Signal','TrSignalType ( 00000000 0 1 RB3 )')
            yaw,_ = angles(x,interpolate(line,min(s+.05,hi)))
            p = (x[0]+2.6*math.cos(yaw),x[1],x[2]-2.6*math.sin(yaw))
            self.add('Signal','RBsignal',p,yaw+math.pi,0,
                     f'SignalSubObj ( 00000001 ) SignalUnits ( 1 SignalUnit ( 0 TrItemId ( 0 {i} ) ) )')
        for obj in self.r['objects']:
            if obj['kind']=='station' and any(o['kind']=='platform' and abs(o['s']-obj['s'])<160 for o in self.r['objects']):
                continue
            start = max(lo+margin,obj['s']-obj['length']/2)
            end = min(hi-margin,obj['s']+obj['length']/2)
            if end-start<3:
                continue
            stations = [o for o in self.r['objects'] if o['kind']=='station' and abs(o['s']-obj['s'])<160]
            name = (stations or [obj])[0]['name'].replace('"',"'").replace('\n',' ').replace('\\',' ')
            i = len(self.items)
            for s,link in [(start,i+1),(end,i)]:
                self.item(vec,line,s,'Platform',f'PlatformTrItemData ( 00000000 {link} ) '
                          f'PlatformName ( "{name}" ) Station ( "{name}" ) PlatformMinWaitingTime ( 30 ) PlatformNumPassengersWaiting ( 8 )')
            a,b = interpolate(line,start),interpolate(line,end)
            yaw,pitch = angles(a,b)
            self.box('platform','RBstone',(a[0]-3.6*math.cos(yaw),a[1]-.45,a[2]+3.6*math.sin(yaw)),
                     3.6,1.3,math.dist(a[:3],b[:3]),yaw,pitch)
            self.add('Platform','RBplatformMarker',a,extra=f'PlatformData ( 00000000 ) TrItemId ( 0 {i} ) TrItemId ( 0 {i+1} )')

    def topology(self):
        line = self.line
        forks = {v['index']:v['branch'] for v in self.r['switches']}
        cuts = [0,*sorted(forks),len(line)-1]
        n = len(cuts)-1
        # End and junction nodes 1..n+1, vectors n+2..2n+1, then branch pairs.
        vectors = [(n+2+i,i+1,i+2,line[a:b+1]) for i,(a,b) in enumerate(zip(cuts,cuts[1:]))]
        junctions = {}
        for i,k in enumerate(cuts[1:-1],1):
            branch = forks[k]
            v = 2*n+2*i
            vectors.append((v,i+1,v+1,branch))
            junctions[i+1] = (n+1+i,n+2+i,v)
        segments = {}
        for v,left,right,track in vectors:
            pts = [p[:3] for p in track]
            self.lines.append(pts)
            for a,b in zip(pts,pts[1:]):
                for j in range(1+math.ceil(math.dist(a,b)/256)):
                    t = min(1,j*256/math.dist(a,b))
                    x,z = a[0]+(b[0]-a[0])*t,a[2]+(b[2]-a[2])*t
                    for dx in (-150,150):
                        for dz in (-150,150):
                            self.tiles.add(tile(x+dx,z+dz))
            segs = [self.track(a,b) for a,b in zip(pts,pts[1:])]
            segments[v] = segs
            if v<=2*n+1:
                self.markers(v,track,right==n+1)
            refs = ' '.join(f'TrItemRef ( {i} )' for _,i in sorted(self.refs[v]))
            self.nodes[v] = (f'TrVectorNode ( TrVectorSections ( {len(segs)} '+ ' '.join(s[2] for s in segs)+
                             f' ) TrItemRefs ( {len(self.refs[v])} {refs} ) ) TrPins ( 1 1 TrPin ( {left} 0 ) TrPin ( {right} 1 ) )')
            for node,pin,p,seg in [(left,1,pts[0],segs[0]),(right,0,pts[-1],segs[-1])]:
                if node not in junctions:
                    tx,tz = pos(pts[0] if pin else pts[-2])[:2]
                    self.nodes[node] = (f'TrEndNode ( 0 ) UiD ( {tx} {tz} {seg[1]} 0 {location(p)} 0 0 0 ) '
                                        f'TrPins ( 1 0 TrPin ( {v} {pin} ) )')
        for node,(before,after,branch) in junctions.items():
            p = line[cuts[node-1]]
            sa,uid,_ = segments[after][0]
            sb = segments[branch][0][0]
            tx,tz = pos(p)[:2]
            shape = len(self.shapes)+1
            self.shapes.append(f'TrackShape ( {shape} FileName ( RBtrack{sa}.s ) NumPaths ( 2 ) MainRoute ( 0 ) '
                               f'SectionIdx ( 1 0 0 0 0 {sa} ) SectionIdx ( 1 0 0 0 0 {sb} ) )')
            self.nodes[node] = (f'TrJunctionNode ( 0 {shape} 0 ) UiD ( {tx} {tz} {uid} 0 {location(p)} 0 0 0 ) '
                                f'TrPins ( 1 2 TrPin ( {before} 0 ) TrPin ( {after} 1 ) TrPin ( {branch} 1 ) )')
        # Pins point to the direction of travel on the *next* node.
        nodes = '\n'.join(f'TrackNode ( {i} {self.nodes[i]} )' for i in range(1,len(self.nodes)+1))
        simisa(self.route/'RailBuilder.tdb','T0t',f'TrackDB ( Serial ( 1 ) TrackNodes ( {len(self.nodes)} {nodes} ) '
               f'TrItemTable ( {len(self.items)} {" ".join(self.items)} ) )')
        simisa(self.route/'OpenRails/tsection.dat','T0t',f'TrackSections ( {len(self.sections)+1} {" ".join(self.sections)} )\n'
               f'TrackShapes ( {len(self.shapes)+1} {" ".join(self.shapes)} )')
        delta = min(5,line[-1][3]*.05)
        pdps = [interpolate(line,delta)]+[line[i] for i in cuts[1:-1]]+[interpolate(line,line[-1][3]-delta)]
        points,steps = [],[]
        for i,p in enumerate(pdps):
            points.append(f'TrackPDP ( {location(p)} {2 if 0<i<n else 1} 1 )')
            steps.append(f'TrPathNode ( 00000000 {i+1 if i<n else 4294967295} 4294967295 {i} )')
        simisa(self.route/'PATHS/Main.pat','P0t',f'TrackPDPs ( {" ".join(points)} )\nTrackPath ( TrPathName ( Main ) '
               f'Name ( "RailBuilder" ) TrPathFlags ( 00000000 ) TrPathStart ( A ) TrPathEnd ( B ) TrPathNodes ( {n+1} {" ".join(steps)} ) )')

    def scenery(self):
        def level(x,z):
            return float(self.model.sample(x,z))
        for f in self.r['features']:
            kind,pts = f['kind'],f['xy']
            if kind=='building':
                a,b,c,d = extent(pts)
                x,z = (a+c)/2,(b+d)/2
                if tile(x,z) in self.tiles:
                    self.box('building','RBstone',(x,level(x,z)-1,b),c-a,1+f['height'],d-b)
            elif kind=='road':
                for (x,z),(u,v) in zip(pts,pts[1:]):
                    if tile(x,z) not in self.tiles:
                        continue
                    a,b = (x,level(x,z)-.1,z),(u,level(u,v)-.1,v)
                    self.box('road','RBdark',a,5.5,.15,math.dist(a,b),*angles(a,b))
            elif kind=='forest':
                for x,z in trees(pts):
                    if tile(x,z) in self.tiles:
                        self.box('tree','RBgreen',(x,level(x,z)-1,z),5,13,5)

    def write(self):
        materials(self.root,self.route)
        self.topology()
        self.scenery()
        for key in sorted(self.tiles|set(self.world)):
            write_tile(self.route/'TILES',key,self.model,self.lines)
            simisa(self.route/'WORLD'/_world_filename(*key),'w0t',
                   'Tr_Worldfile (\n'+'\n'.join(self.world[key])+'\n)')
        env = ' '.join(f'{s}{w} ( RB.env )' for s in ('Spring','Summer','Autumn','Winter')
                       for w in ('Clear','Rain','Snow'))
        simisa(self.route/'ENVFILES/RB.env','w0t','world ( world_water ( world_water_layers ( 0 ) ) world_sky ( world_sky_layers ( 0 ) ) )')
        simisa(self.route/'RailBuilder.trk','r1t',f"""Tr_RouteFile (
 RouteID ( RailBuilder ) Name ( "RailBuilder" ) Description ( "RailBuilder / OSM corridor" )
 FileName ( RailBuilder ) Electrified ( {int(self.electric):08d} ) Mountains ( 00000000 )
 OverheadWireHeight ( 6 ) PassengerRuleSet ( 0 ) FreightRuleSet ( 0 ) SignalSet ( 0 )
 GantrySet ( 0 ) TrackGauge ( 1.52 ) Era ( 0 ) SpeedLimit ( 22.22 )
 Environment ( {env} ) TerrainErrorScale ( 1 ) RouteStart ( 0 0 0 0 )
 MilepostUnitsKilometers ( ) TempRestrictedSpeed ( 0 ) )""")
        summary = dict(nodes=len(self.nodes),items=len(self.items),tiles=len(self.world),
                       sections=len(self.sections),electric=self.electric,missing=sorted(self.model.missing))
        (self.root/'project.json').write_text(json.dumps(dict(self.r,export=summary),ensure_ascii=False,indent=2),encoding='utf8')
        (self.root/'CREDITS.txt').write_text(self.r['source']+'\nhttps://www.openstreetmap.org/copyright\nRailBuilder / TechNoLimitDEV\n',encoding='utf8')
        return summary


def export(route, target, folder=None, electric=True):
    target = Path(target)
    if target.exists():
        raise FileExistsError(f"Уже существует {target}. Выберите новое имя.")
    if route['terrain']=='HGT' and not folder:
        raise ValueError('Укажите исходную папку HGT')
    with TemporaryDirectory(dir=target.parent) as tmp:
        staging = Path(tmp)/'content'
        result = Content(staging,route,folder,electric).write()
        if target.exists():
            raise FileExistsError(str(target))
        staging.rename(target)
        return result


if __name__=='__main__':
    import argparse
    from engine import generate
    parser = argparse.ArgumentParser()
    parser.add_argument('osm')
    parser.add_argument('target')
    parser.add_argument('--start',type=float,nargs=2,required=True)
    parser.add_argument('--end',type=float,nargs=2,required=True)
    parser.add_argument('--block',type=int,default=1000)
    parser.add_argument('--hgt')
    parser.add_argument('--diesel',action='store_true')
    args = parser.parse_args()
    r = generate(args.osm,args.start,args.end,args.block,args.hgt)
    print(export(r,args.target,args.hgt,not args.diesel))
