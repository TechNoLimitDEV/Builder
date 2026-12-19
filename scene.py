"""Common scene for the plan, 3D preview and simulator export."""
import math
import numpy as np
from terrain import Elevation, local


def tags(element):
    return {t.get('k'): t.get('v') for t in element.findall('tag')}


def interpolate(line, s):
    for a,b in zip(line,line[1:]):
        if b[3] >= s:
            t = (s-a[3])/max(1e-9,b[3]-a[3])
            return tuple(u+(v-u)*t for u,v in zip(a,b))
    return line[-1]


def scene(root, coords, graph, path, route, folder):
    origin = route['points'][0][:2]
    if abs(origin[0])>89:
        raise ValueError("Выберите участок вне полярной зоны")
    xy = {k:local(origin,p) for k,p in coords.items()}
    data = {n.get('id'): tags(n) for n in root.findall('node') if n.find('tag') is not None}
    anchors = []
    for k, values in data.items():
        try:
            h = float(values.get('ele',''))
            if -500<h<9000:
                anchors.append([*xy[k],h])
        except ValueError:
            pass
    anchors = anchors[:64]
    model = Elevation(folder,origin,anchors)
    route.update(origin=origin, anchors=anchors, switches=[], objects=[], features=[],
                 terrain='HGT' if folder else ('OSM ele' if anchors else 'Плоскость'))
    stations = []
    for k, values in data.items():
        if values.get('railway') in ('station','halt','platform'):
            stations.append((values,[xy[k]]))
    for way in root.findall('way'):
        t = tags(way)
        rail = t.get('railway')
        kind = ('platform' if rail=='platform' or t.get('public_transport')=='platform' else
                'building' if 'building' in t else 'road' if 'highway' in t else
                'forest' if t.get('natural')=='wood' or t.get('landuse')=='forest' else
                'rail' if rail=='rail' else None)
        if not kind:
            continue
        pts = [xy[n.get('ref')] for n in way.findall('nd') if n.get('ref') in xy]
        if len(pts)<2:
            continue
        if kind=='platform':
            stations.append((t,pts))
        feature = dict(kind=kind, xy=pts)
        if kind=='building':
            try:
                h = float(t['height']) if 'height' in t else 3*float(t.get('building:levels',3))
                feature['height'] = min(120,max(3,h))
            except ValueError:
                feature['height'] = 9
        route['features'].append(feature)
    # Split long chords for terrain sampling, keeping every OSM junction.
    samples = [[0.,0.,0.]]
    forks = []
    main = set(path)
    for i,k in enumerate(path[1:],1):
        x,z = xy[k]
        a,b,d = samples[-1]
        length = route['points'][i][2]-d
        steps = max(1,math.ceil(length/60))
        for j in range(1,steps+1):
            samples.append([a+(x-a)*j/steps,b+(z-b)*j/steps,d+length*j/steps])
        if i==len(path)-1:
            continue
        options = sorted(set(graph[k])-main)
        if options:
            forks.append((len(samples)-1,k,options[0]))
    samples = np.array(samples)
    h = model.sample(samples[:,0],samples[:,1])
    line = []
    for (x,z,s),y in zip(samples.tolist(),h.tolist()):
        if line:
            dy = .025*(s-line[-1][3])
            y = min(line[-1][1]+dy,max(line[-1][1]-dy,y))
        line.append([x,y,z,s])
    route['line'] = line
    for idx,k,other in forks:
        branch = [line[idx][:3]]
        seen = {k}
        while other not in main and other not in seen:
            seen.add(other)
            x,z = xy[other]
            a,y,b = branch[-1]
            length = math.hypot(x-a,z-b)
            if length<.05:
                break
            step = min(1,600/length)
            branch.append([a+step*(x-a),y,b+step*(z-b)])
            options = sorted(set(graph[other])-seen)
            if len(options)!=1 or step<1 or len(branch)>16:
                break
            other = options[0]
        if len(branch)>1:
            route['switches'].append(dict(index=idx,branch=branch))
    route['missing'] = sorted(model.missing)
    for t,pts in stations:
        x,z = np.mean(pts,axis=0)
        best = (math.inf,0)
        for (a,_,b,d),(c,_,e,f) in zip(line,line[1:]):
            dx,dz = c-a,e-b
            u = min(1,max(0,((x-a)*dx+(z-b)*dz)/max(1e-9,dx*dx+dz*dz)))
            best = min(best,(math.hypot(x-a-u*dx,z-b-u*dz),d+(f-d)*u))
        if best[0] < 220:
            size = max(20,min(400,math.dist(pts[0],pts[-1]))) if len(pts)>1 else 120
            route['objects'].append(dict(name=t.get('name',t.get('ref','Платформа')),s=float(best[1]),
                                         length=size,kind='platform' if len(pts)>1 or t.get('railway')=='platform' else 'station'))
    return route
