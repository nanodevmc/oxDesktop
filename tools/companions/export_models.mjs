import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const source = await fs.readFile(path.join(root,
  'Telegram/SourceFiles/oxdesk/oxdesk_companion_model.cpp'), 'utf8').then(s => s.replace(/\r\n/g, '\n'));
const names = ['fox', 'cat', 'rabbit', 'bear', 'panda', 'wolf', 'dog',
  'raccoon', 'otter', 'owl', 'penguin', 'frog', 'dragon', 'axolotl', 'capybara'];
const outfits = [1, 1, 3, 2, 4, 6, 1, 3, 7, 5, 2, 2, 4, 5, 3];
const palettesByModel = [1, 7, 5, 8, 7, 3, 8, 7, 8, 4, 3, 6, 2, 5, 8];
const parts = ['Body', 'Head', 'Eyes', 'LeftArm', 'RightArm', 'Tail'];
const pivots = [[0, 0, 0], [0, .29, 0], [0, .43, 0],
  [-.38, -.11, 0], [.38, -.11, 0], [.34, -.62, -.22]];
const pi = Math.PI;
const segments = Number(source.match(/constexpr auto kSegments = (\d+);/)?.[1]);
const rings = Number(source.match(/constexpr auto kRings = (\d+);/)?.[1]);
if (!Number.isInteger(segments) || segments < 3 || !Number.isInteger(rings) || rings < 2) {
  throw Error('Unsupported model tessellation');
}

const specText = source.match(/constexpr Species kSpecies\[\] = \{([\s\S]*?)\n\};/)?.[1];
const paletteText = source.match(/constexpr uint32 kPalettes\[\] = \{([\s\S]*?)\n\};/)?.[1];
const body = source.match(/const auto &spec = kSpecies\[appearance\.model\];([\s\S]*?)\n\}\n\nCompanionAppearance CompanionForBadge/);
if (!specText || !paletteText || !body) throw Error('Unsupported model source');
const parseNumber = s => Number(s.trim().replace(/f$/, ''));
const species = [...specText.matchAll(/\{([^{}]+)\}/g)].map(m => {
  const [primary, light, accent, width, height] = m[1].split(',').map(parseNumber);
  return { primary, light, accent, width, height };
});
const palettes = paletteText.split(',').filter(s => s.trim()).map(parseNumber);
if (species.length !== names.length || palettes.length !== 9) throw Error('Catalog changed');

let js = 'const spec = kSpecies[appearance.model];' + body[1];
js = js.replace(/for \(const auto (\w+) : \{([^{}]+)\}\)/g, 'for (const $1 of [$2])')
  .replace(/\bconst auto\b/g, 'const')
  .replace(/\bauto (\w+)/g, 'let $1')
  .replace(/\bPart::/g, 'Part.')
  .replace(/(?<![\w.])(\d+(?:\.\d*)?|\.\d+)f\b/g, '$1')
  .replace(/\{([^{}\n]+)\}/g, '[$1]');
if (/::|\bauto\b|\bfloat\b/.test(js)) throw Error('Unsupported C++ syntax in model');

const add = (a, b) => a.map((v, i) => v + b[i]);
const sub = (a, b) => a.map((v, i) => v - b[i]);
const mul = (a, n) => a.map(v => v * n);
const cross = (a, b) => [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]];
const norm = a => mul(a, 1 / (Math.hypot(...a) || 1));
const rgb = n => [(n >> 16) & 255, (n >> 8) & 255, n & 255];
const Color = rgb;
const QColor = (r, g, b) => [r, g, b];
const Blend = (a, b, t) => a.map((v, i) => Math.round(v + (b[i] - v) * t));

function geometry(model, outfit, color, palette) {
  const faces = [];
  const Part = Object.fromEntries(parts.map((p, i) => [p, i]));
  const appearance = { model, outfit, palette, customColor: color };
  function ellipsoid(center, radius, color, part, tilt = 0) {
    const c = Math.cos(tilt*pi/180), s = Math.sin(tilt*pi/180);
    const point = (r, i) => {
      const t = -pi/2 + pi*r/rings, a = 2*pi*i/segments;
      const x = radius[0]*Math.cos(t)*Math.cos(a);
      const y = radius[1]*Math.sin(t);
      const z = radius[2]*Math.cos(t)*Math.sin(a);
      return add(center, [x*c-y*s, x*s+y*c, z]);
    };
    const normal = (r, i) => {
      const t = -pi/2 + pi*r/rings, a = 2*pi*i/segments;
      const x = Math.cos(t)*Math.cos(a)/radius[0], y = Math.sin(t)/radius[1];
      const z = Math.cos(t)*Math.sin(a)/radius[2];
      return norm([x*c-y*s, x*s+y*c, z]);
    };
    for (let r = 0; r < rings; ++r) for (let i = 0; i < segments; ++i) {
      faces.push({ part, color, points: [point(r,i), point(r+1,i), point(r+1,i+1), point(r,i+1)],
        normals: [normal(r,i), normal(r+1,i), normal(r+1,i+1), normal(r,i+1)] });
    }
  }
  function cone(bottom, top, r0, r1, color, part) {
    const axis = norm(sub(top, bottom));
    const side = norm(cross(axis, Math.abs(axis[1]) < .9 ? [0,1,0] : [1,0,0]));
    const other = cross(axis, side);
    const point = (center, radius, i) => {
      const a = 2*pi*i/segments;
      return add(center, mul(add(mul(side, Math.cos(a)), mul(other, Math.sin(a))), radius));
    };
    const normal = i => {
      const a = 2*pi*i/segments;
      const radial = add(mul(side, Math.cos(a)), mul(other, Math.sin(a)));
      return norm(add(mul(radial, Math.hypot(...sub(top,bottom))), mul(axis, r0-r1)));
    };
    for (let i = 0; i < segments; ++i) faces.push({ part, color, points: [
      point(bottom,r0,i), point(bottom,r0,i+1), point(top,r1,i+1), point(top,r1,i)],
      normals: [normal(i), normal(i+1), normal(i+1), normal(i)] });
  }
  const kSpecies = species, kPalettes = palettes;
  new Function('Part','appearance','kSpecies','kPalettes','Color','QColor','Blend',
    'ellipsoid','cone', js)(Part, appearance, kSpecies, kPalettes, Color, QColor, Blend, ellipsoid, cone);
  return faces;
}

function exportGlb(faces, model) {
  const chunks = [], views = [], accessors = [], materials = [], meshes = [];
  let length = 0;
  function bytes(data) {
    const buf = Buffer.from(data.buffer, data.byteOffset, data.byteLength);
    const offset = length;
    chunks.push(buf); length += buf.length;
    const pad = (4 - length % 4) % 4;
    if (pad) { chunks.push(Buffer.alloc(pad)); length += pad; }
    views.push({ buffer: 0, byteOffset: offset, byteLength: buf.length });
    return views.length - 1;
  }
  function accessor(data, type, count, componentType = 5126, bounds = false) {
    const bufferView = bytes(data);
    const item = { bufferView, componentType, count, type };
    if (bounds) {
      const n = type === 'VEC3' ? 3 : 1;
      item.min = Array(n).fill(Infinity); item.max = Array(n).fill(-Infinity);
      for (let i = 0; i < data.length; ++i) {
        const k = i % n;
        item.min[k] = Math.min(item.min[k], data[i]);
        item.max[k] = Math.max(item.max[k], data[i]);
      }
    }
    accessors.push(item);
    return accessors.length - 1;
  }
  const materialMap = new Map();
  function material(color) {
    const key = color.join(',');
    if (!materialMap.has(key)) {
      const linear = color.map(v => {
        const c = v / 255;
        return c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4;
      });
      materials.push({ pbrMetallicRoughness: { baseColorFactor: [...linear, 1],
        metallicFactor: 0, roughnessFactor: .8 } });
      materialMap.set(key, materials.length - 1);
    }
    return materialMap.get(key);
  }
  const nodes = [{ name: 'Companion', children: [1,2,4,5,6] }];
  for (let part = 0; part < parts.length; ++part) {
    const groups = new Map();
    for (const face of faces.filter(f => f.part === part)) {
      const key = face.color.join(',');
      if (!groups.has(key)) groups.set(key, { color: face.color, positions: [], normals: [] });
      const group = groups.get(key);
      const p = face.points;
      for (const i of [0,1,2,0,2,3]) {
        group.positions.push(...sub(p[i], pivots[part]));
        group.normals.push(...face.normals[i]);
      }
    }
    const primitives = [];
    for (const group of groups.values()) {
      const pos = new Float32Array(group.positions), nor = new Float32Array(group.normals);
      primitives.push({ attributes: {
        POSITION: accessor(pos, 'VEC3', pos.length / 3, 5126, true),
        NORMAL: accessor(nor, 'VEC3', nor.length / 3) }, material: material(group.color) });
    }
    const node = { name: parts[part], translation: pivots[part] };
    if (primitives.length) { node.mesh = meshes.length; meshes.push({ primitives }); }
    if (part === 1) node.children = [3];
    if (part === 2) node.translation = sub(pivots[2], pivots[1]);
    nodes.push(node);
  }
  function animation(name, times, tracks) {
    const input = accessor(new Float32Array(times), 'SCALAR', times.length, 5126, true);
    const samplers = [], channels = [];
    for (const [node, property, values, type] of tracks) {
      const output = accessor(new Float32Array(values.flat()), type, times.length);
      samplers.push({ input, output, interpolation: 'LINEAR' });
      channels.push({ sampler: samplers.length - 1, target: { node, path: property } });
    }
    return { name, samplers, channels };
  }
  const quaternion = (axis, degrees) => {
    const a = degrees*pi/360;
    return [...axis.map(v => v*Math.sin(a)), Math.cos(a)];
  };
  const multiply = (a, b) => [
    a[3]*b[0]+a[0]*b[3]+a[1]*b[2]-a[2]*b[1],
    a[3]*b[1]-a[0]*b[2]+a[1]*b[3]+a[2]*b[0],
    a[3]*b[2]+a[0]*b[1]-a[1]*b[0]+a[2]*b[3],
    a[3]*b[3]-a[0]*b[0]-a[1]*b[1]-a[2]*b[2],
  ];
  const times = Array.from({length: 141}, (_, i) => i / 10);
  const sway = t => Math.sin(t * 2 * pi / 3.5);
  const glance = t => Math.sin(Math.max(0, Math.min(1, (t % 7 - 2) / 2)) * pi)
    * (t % 14 < 7 ? 1 : -1);
  const wave = t => Math.sin(Math.max(0, Math.min(1, (t % 14 - 9) / 2)) * pi) ** 2;
  const idle = animation('Idle', times, [
    [0, 'translation', times.map(t => [0, (1 - Math.cos(t * 2 * pi / 3.5)) * .004
      + ([2,11].includes(model) ? .07 * wave(t) : 0), 0]), 'VEC3'],
    [2, 'rotation', times.map(t => multiply(
      quaternion([0,0,1], sway(t)*2 + glance(t)*4),
      quaternion([0,1,0], glance(t)*13))), 'VEC4'],
    [3, 'scale', times.map(t => [1, t % 5.2 > 5.06 ? .08 : 1, 1]), 'VEC3'],
    [4, 'rotation', times.map(t => quaternion([0,0,1], sway(t)*4
      + ([9,10,12].includes(model) ? wave(t)*(34 + 9*Math.sin((t % 14)*11)) : 0))), 'VEC4'],
    [5, 'rotation', times.map(t => quaternion([0,0,1],
      -sway(t)*4 - wave(t)*(72 + 15*Math.sin(t*11)))), 'VEC4'],
    [6, 'rotation', times.map(t => quaternion([0,1,0], sway(t)*10 + wave(t)*14)), 'VEC4'],
  ]);
  const waveTimes = Array.from({length: 21}, (_, i) => i / 10);
  const greeting = animation('Wave', waveTimes, [
    [0, 'translation', waveTimes.map(t => [0,
      [2,11].includes(model) ? .07 * Math.sin(t*pi/2)**2 : 0, 0]), 'VEC3'],
    [4, 'rotation', waveTimes.map(t => quaternion([0,0,1],
      [9,10,12].includes(model) ? Math.sin(t*pi/2)**2 * (34 + 9*Math.sin(t*pi*4)) : 0)), 'VEC4'],
    [5, 'rotation', waveTimes.map(t => quaternion([0,0,1],
      -(Math.sin(t*pi/2)**2) * (72 + 15*Math.sin(t*pi*4)))), 'VEC4'],
    [2, 'rotation', waveTimes.map(t => quaternion([0,0,1],
      8*Math.sin(t*pi/2))), 'VEC4'],
  ]);
  const bin = Buffer.concat(chunks);
  const doc = { asset: { version: '2.0', generator: 'oxDesktop companions' },
    scene: 0, scenes: [{ nodes: [0] }], nodes, meshes, materials,
    animations: [idle, greeting], buffers: [{ byteLength: bin.length }],
    bufferViews: views, accessors };
  const json = Buffer.from(JSON.stringify(doc));
  const jsonPad = (4 - json.length % 4) % 4;
  const header = Buffer.alloc(20);
  header.writeUInt32LE(0x46546c67,0); header.writeUInt32LE(2,4);
  header.writeUInt32LE(12 + 8 + json.length + jsonPad + 8 + bin.length,8);
  header.writeUInt32LE(json.length + jsonPad,12); header.writeUInt32LE(0x4e4f534a,16);
  const binHeader = Buffer.alloc(8);
  binHeader.writeUInt32LE(bin.length,0); binHeader.writeUInt32LE(0x004e4942,4);
  return Buffer.concat([header,json,Buffer.alloc(jsonPad,0x20),binHeader,bin]);
}

const output = path.join(root, 'models/companions');
await fs.mkdir(output, { recursive: true });
for (let i = 0; i < names.length; ++i) {
  const glb = exportGlb(geometry(i, outfits[i], -1, palettesByModel[i]), i);
  await fs.writeFile(path.join(output, names[i] + '.glb'), glb);
  process.stdout.write(names[i] + '\n');
}
