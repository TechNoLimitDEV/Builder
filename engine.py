"""Single corridor editor model. All lengths are metres."""
import heapq
import math
import xml.etree.ElementTree as ET


def distance(a, b):
    lat, lon = a
    y, x = b
    return 111195 * math.hypot(y-lat, (x-lon)*math.cos(math.radians((lat+y)/2)))


def generate(filename, start, end, spacing=1000):
    if not 100 <= spacing <= 10000:
        raise ValueError("Интервал 100–10000 м")
    root = ET.parse(filename).getroot()
    coords = {p.get('id'): (float(p.get('lat')), float(p.get('lon')))
              for p in root.findall('node')}
    graph = {}
    for way in root.findall('way'):
        if way.find("tag[@k='railway'][@v='rail']") is None:
            continue
        ids = [n.get('ref') for n in way.findall('nd')]
        for a, b in zip(ids, ids[1:]):
            if a in coords and b in coords:
                d = distance(coords[a], coords[b])
                graph.setdefault(a, {})[b] = d
                graph.setdefault(b, {})[a] = d
    def snap(point):
        if not graph:
            raise ValueError("Нет путей railway=rail")
        key = min(graph, key=lambda k: distance(point, coords[k]))
        if distance(point, coords[key]) > 1500:
            raise ValueError("Путь дальше 1,5 км от заданной точки")
        return key
    a, b = snap(start), snap(end)
    queue, dist, prev = [(0, a)], {a: 0}, {}
    while queue:
        cost, node = heapq.heappop(queue)
        if node == b:
            break
        if cost > dist[node]:
            continue
        for other, length in graph[node].items():
            if cost+length < dist.get(other, math.inf):
                dist[other] = cost+length
                prev[other] = node
                heapq.heappush(queue, (dist[other], other))
    if b not in dist or not dist[b]:
        raise ValueError("Нет связного пути между разными узлами")
    path = [b]
    while path[-1] != a:
        path.append(prev[path[-1]])
    count = math.ceil(dist[b]/spacing)
    return dict(format="RailBuilder/1", source="© OpenStreetMap contributors • ODbL",
                points=[[*coords[k], dist[k]] for k in reversed(path)],
                signals_m=[dist[b]*i/count for i in range(count+1)])


def aspect(i, occupied, count):
    if i >= count or i in occupied:
        return 'red'
    if i+1 == count or i+1 in occupied:
        return 'yellow'
    return 'green'
