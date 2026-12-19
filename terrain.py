"""MSTS terrain codec adapted from TechNoLimitDEV/Trainz2MSTS-Converter,
src/trainz2msts/terrain_export.py. SRTM sampling and corridor grading for RailBuilder.
"""
import math
import struct
from pathlib import Path
import numpy as np

MSTS_SAMPLES = 256
MSTS_SAMPLE_METRES = 8
MSTS_TILE_METRES = 2048
MSTS_PATCHES = 16
TerrainError = ValueError

def _tile_name(tile_x: int, tile_z: int) -> str:
    """Encode an MSTS terrain tile key using the established 15-level quadrant key."""
    x_value = tile_x + 16384
    y_value = -tile_z + 16384
    if not (0 <= x_value < 32768 and 0 <= y_value < 32768):
        raise TerrainError(
            f"Координаты MSTS tile ({tile_x},{tile_z}) выходят за поддерживаемый диапазон ±16384."
        )
    xs = ys = 16384
    number = 0
    step = 8192
    bit = 30
    while bit > 0:
        if x_value < xs and y_value < ys:
            number |= 3 << bit
            xs -= step
            ys -= step
        elif x_value < xs:
            xs -= step
            ys += step
        elif y_value < ys:
            number |= 2 << bit
            xs += step
            ys -= step
        else:
            number |= 1 << bit
            xs += step
            ys += step
        step //= 2
        bit -= 2
    return f"-{number:08x}"


def _signed_tile_component(value: int) -> str:
    sign = "-" if value < 0 else "+"
    return f"{sign}{abs(value):06d}"


def _world_filename(tile_x: int, tile_z: int) -> str:
    return f"w{_signed_tile_component(tile_x)}{_signed_tile_component(-tile_z)}.w"


def _record(token: int, payload: bytes) -> bytes:
    return struct.pack("<iIB", token, len(payload) + 1, 0) + payload


def _container(token: int, children: list[bytes], prefix: bytes = b"") -> bytes:
    return _record(token, prefix + b"".join(children))


def _wide_string(value: str) -> bytes:
    encoded = value.encode("utf-16le")
    return struct.pack("<H", len(encoded) // 2) + encoded


def _terrain_material(name: str) -> bytes:
    if name == "DetailTerrain":
        slots = [
            ("terrain.ace", 1, 0),
            ("microtex.ace", 1, 1),
        ]
        uv_values = [
            (1, 0, 0, 0),
            (2, 0, 1, 1107296256),
        ]
    else:
        slots = [("terrain.ace", 1, 0)]
        uv_values = [(1, 0, 0, 0)]
    texture_records = [
        _record(154, _wide_string(filename) + struct.pack("<ii", flag0, flag1))
        for filename, flag0, flag1 in slots
    ]
    texture_slots = _container(153, texture_records, struct.pack("<i", len(texture_records)))
    uv_records = [_record(156, struct.pack("<iiii", *values)) for values in uv_values]
    uv_calcs = _container(155, uv_records, struct.pack("<i", len(uv_records)))
    return _container(152, [texture_slots, uv_calcs], _wide_string(name))


def _terrain_descriptor(tile_name: str, floor: float, scale: float, has_flags: bool) -> bytes:
    sample_children = [
        _record(140, struct.pack("<i", MSTS_SAMPLES)),
        _record(141, struct.pack("<f", 0.0)),
        _record(142, struct.pack("<f", floor)),
        _record(143, struct.pack("<f", scale)),
        _record(144, struct.pack("<f", MSTS_SAMPLE_METRES)),
    ]
    if has_flags:
        sample_children.append(_record(145, _wide_string(f"{tile_name}_f.raw")))
    sample_children.append(_record(146, _wide_string(f"{tile_name}_y.raw")))
    samples = _container(139, sample_children)

    shaders = _container(
        151,
        [_terrain_material("DetailTerrain"), _terrain_material("AlphaTerrain")],
        struct.pack("<i", 2),
    )

    patch_records: list[bytes] = []
    patch_size = MSTS_TILE_METRES / MSTS_PATCHES
    for row in range(MSTS_PATCHES):
        for column in range(MSTS_PATCHES):
            center_x = (column + 0.5) * patch_size
            center_z = -(row + 0.5) * patch_size
            payload = struct.pack(
                "<i6fi6ff",
                0,
                center_x,
                1.0,
                center_z,
                99.48125458,
                0.0,
                patch_size / 2.0,
                0,
                0.0001,
                0.0001,
                0.0625,
                0.0,
                0.0,
                0.0625,
                1.0,
            )
            patch_records.append(_record(164, payload))
    patches = _container(163, patch_records)
    patchset = _container(
        159,
        [
            _record(160, struct.pack("<i", 0)),
            _record(161, struct.pack("<i", MSTS_PATCHES)),
            patches,
        ],
    )
    patchsets = _container(158, [patchset], struct.pack("<i", 1))
    terrain_patches = _container(157, [patchsets])

    terrain = _container(
        136,
        [
            _record(137, struct.pack("<f", 1.0)),
            _record(251, struct.pack("<4f", 0.0, 0.0, 0.0, 0.0)),
            _record(138, struct.pack("<f", 0.0)),
            samples,
            shaders,
            terrain_patches,
        ],
    )
    header = b"SIMISA@@@@@@@@@@JINX0t6b______\r\n"
    result = header + terrain
    _validate_terrain_descriptor(result)
    return result


def _validate_terrain_descriptor(data: bytes) -> None:
    header = b"SIMISA@@@@@@@@@@JINX0t6b______\r\n"
    if len(data) < 41 or not data.startswith(header):
        raise TerrainError("Внутренняя ошибка: неверная SIMISA-сигнатура terrain tile.")

    containers = {136, 139, 151, 152, 153, 155, 157, 158, 159, 163}
    counted = {151, 153, 155, 158}

    def validate_record(position: int, parent_end: int, depth: int = 0) -> tuple[int, int, list[int]]:
        if depth > 12 or position + 9 > parent_end:
            raise TerrainError("Внутренняя ошибка: обрезанный или слишком вложенный токен terrain.")
        token, length = struct.unpack_from("<iI", data, position)
        if length < 1:
            raise TerrainError(f"Внутренняя ошибка: пустая длина токена {token}.")
        record_end = position + 8 + length
        if record_end > parent_end:
            raise TerrainError(f"Внутренняя ошибка: токен {token} выходит за границы родителя.")

        payload_start = position + 9  # token flags byte follows the 8-byte record header.
        child_tokens: list[int] = []
        if token in containers:
            child_position = payload_start
            expected_children = None
            if token in counted:
                if child_position + 4 > record_end:
                    raise TerrainError(f"Внутренняя ошибка: нет счётчика в токене {token}.")
                expected_children = struct.unpack_from("<i", data, child_position)[0]
                child_position += 4
            elif token == 152:
                if child_position + 2 > record_end:
                    raise TerrainError("Внутренняя ошибка: нет длины имени terrain shader.")
                name_units = struct.unpack_from("<H", data, child_position)[0]
                child_position += 2 + name_units * 2
                if child_position > record_end:
                    raise TerrainError("Внутренняя ошибка: обрезано имя terrain shader.")

            while child_position < record_end:
                child_position, child_token, _ = validate_record(child_position, record_end, depth + 1)
                child_tokens.append(child_token)
            if child_position != record_end:
                raise TerrainError(f"Внутренняя ошибка: токены {token} не выровнены.")
            if expected_children is not None and expected_children != len(child_tokens):
                raise TerrainError(
                    f"Внутренняя ошибка: в токене {token} заявлено {expected_children} записей, "
                    f"фактически {len(child_tokens)}."
                )
        return record_end, token, child_tokens

    end, token, children = validate_record(32, len(data))
    if token != 136 or end != len(data):
        raise TerrainError("Внутренняя ошибка: неверная длина корневого контейнера terrain.")
    if children != [137, 251, 138, 139, 151, 157]:
        raise TerrainError(f"Внутренняя ошибка: неожиданный набор terrain tokens: {children}.")



def axes(origin):
    return 111195 * math.cos(math.radians(origin[0])), 111195


def local(origin, point):
    kx, kz = axes(origin)
    return (point[1]-origin[1])*kx, (point[0]-origin[0])*kz


def geographic(origin, x, z):
    kx, kz = axes(origin)
    return origin[0]+z/kz, origin[1]+x/kx


class Elevation:
    """Local .hgt big-endian samples with an explicit fallback for missing coverage."""
    def __init__(self, folder, origin, anchors):
        self.folder = Path(folder) if folder else None
        self.origin = origin
        self.anchors = anchors
        self.cache = {}
        self.missing = set()

    def sample(self, x, z):
        x, z = np.broadcast_arrays(x, z)
        field = np.zeros(x.shape)
        if self.anchors:
            weights = np.zeros(x.shape)
            for a, b, h in self.anchors:
                w = 1/((x-a)**2+(z-b)**2+1)
                field += w*h
                weights += w
            field /= weights
        if not self.folder:
            return field
        lat, lon = geographic(self.origin, x, z)
        for i in range(math.floor(lat.min()), math.floor(lat.max())+1):
            for j in range(math.floor(lon.min()), math.floor(lon.max())+1):
                mask = (lat>=i)&(lat<i+1)&(lon>=j)&(lon<j+1)
                if not mask.any():
                    continue
                key = f"{'N' if i>=0 else 'S'}{abs(i):02}{'E' if j>=0 else 'W'}{abs(j):03}.hgt"
                path = self.folder/key
                if not path.exists():
                    self.missing.add(key)
                    continue
                if key not in self.cache:
                    size = math.isqrt(path.stat().st_size//2)
                    if size not in (1201,3601) or path.stat().st_size != 2*size*size:
                        raise ValueError(f"Неверный размер {key}")
                    self.cache[key] = np.memmap(path, dtype='>i2', mode='r', shape=(size,size))
                grid = self.cache[key]
                row = (1+i-lat[mask])*(len(grid)-1)
                col = (lon[mask]-j)*(len(grid)-1)
                r, c = row.astype(int).clip(0,len(grid)-2), col.astype(int).clip(0,len(grid)-2)
                value = np.zeros_like(row)
                total = np.zeros_like(row)
                for di in (0,1):
                    for dj in (0,1):
                        h = grid[r+di,c+dj]
                        weight = (1-abs(row-r-di))*(1-abs(col-c-dj))*(h!=-32768)
                        value += h*weight
                        total += weight
                field[mask] = np.where(total>0,value/np.maximum(total,1e-12),field[mask])
        return field


def tile(x,z):
    return math.floor((x+1024)/2048), math.floor((z+1024)/2048)


def write_tile(folder, key, model, lines):
    tx,tz = key
    name = _tile_name(tx,tz)
    x = tx*2048-1024 + np.arange(256)[None,:]*8
    z = tz*2048+1024 - np.arange(256)[:,None]*8
    heights = model.sample(x,z)
    nearest = np.full(heights.shape, 36.)
    bed = heights.copy()
    for line in lines:
        for (ax,ay,az),(bx,by,bz) in zip(line,line[1:]):
            # Only evaluate cells within 36 metres of this piece of track.
            cols = np.where((x[0]>=min(ax,bx)-36)&(x[0]<=max(ax,bx)+36))[0]
            rows = np.where((z[:,0]>=min(az,bz)-36)&(z[:,0]<=max(az,bz)+36))[0]
            if not len(cols) or not len(rows):
                continue
            part = np.ix_(rows,cols)
            dx,dz = bx-ax,bz-az
            u,v = x[:,cols]-ax,z[rows,:]-az
            t = np.clip((u*dx+v*dz)/max(dx**2+dz**2,1e-9),0,1)
            d = np.hypot(u-dx*t,v-dz*t)
            bed[part] = np.where(d<nearest[part], ay+(by-ay)*t-0.24, bed[part])
            nearest[part] = np.minimum(nearest[part],d)
    heights += (bed-heights)*np.clip((36-nearest)/24,0,1)
    floor = math.floor(heights.min())
    step = max(.01,(heights.max()-floor)/65534)
    (folder/(name+'_y.raw')).write_bytes(np.rint((heights-floor)/step).astype('<u2').tobytes())
    (folder/(name+'.t')).write_bytes(_terrain_descriptor(name,floor,step,False))
