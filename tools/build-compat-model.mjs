import { readFileSync, writeFileSync } from 'node:fs';
import { gunzipSync, gzipSync } from 'node:zlib';
import { MeshoptDecoder, MeshoptSimplifier } from 'meshoptimizer';

const asset = name => new URL(`../assets/${name}`, import.meta.url);
const base = gunzipSync(Buffer.concat([
  readFileSync(asset('campus.glb.gz.part1')),
  readFileSync(asset('campus.glb.gz.part2')),
]));
const survey = gunzipSync(readFileSync(asset('survey.glb.gz')));
const { contextExclusionsXZ = [] } = JSON.parse(readFileSync(asset('layout.json'), 'utf8'));

await Promise.all([MeshoptDecoder.ready, MeshoptSimplifier.ready]);

const components = {
  5121: [1, 'getUint8'], 5122: [2, 'getInt16'], 5123: [2, 'getUint16'],
  5125: [4, 'getUint32'], 5126: [4, 'getFloat32'],
};

function openGlb(file) {
  const jsonLength = file.readUInt32LE(12);
  if (file.toString('ascii', 0, 4) !== 'glTF' || file.readUInt32LE(4) !== 2
      || file.readUInt32LE(8) !== file.length
      || file.toString('ascii', 16, 20) !== 'JSON'
      || file.readUInt32LE(20 + jsonLength) !== file.length - 28 - jsonLength) {
    throw new Error('Invalid campus GLB');
  }
  const scene = JSON.parse(file.subarray(20, 20 + jsonLength).toString('utf-8'));
  const binary = file.subarray(28 + jsonLength);
  const cache = new Map();

  function unpackView(index) {
    if (cache.has(index)) return cache.get(index);
    const view = scene.bufferViews[index];
    const meshopt = view.extensions?.EXT_meshopt_compression;
    if ((meshopt?.buffer ?? view.buffer) !== 0) {
      throw new Error('External GLB buffers are unsupported');
    }
    const start = (meshopt ?? view).byteOffset ?? 0;
    const input = binary.subarray(start, start + (meshopt ?? view).byteLength);
    let unpacked = input;
    if (meshopt) {
      unpacked = new Uint8Array(view.byteLength);
      MeshoptDecoder.decodeGltfBuffer(
        unpacked, meshopt.count, meshopt.byteStride, input, meshopt.mode, meshopt.filter,
      );
    }
    const result = new DataView(unpacked.buffer, unpacked.byteOffset, unpacked.byteLength);
    cache.set(index, result);
    return result;
  }

  function accessor(index, width, ArrayType) {
    const spec = scene.accessors[index];
    const [bytes, method] = components[spec.componentType];
    const stride = scene.bufferViews[spec.bufferView].byteStride ?? bytes * width;
    const data = unpackView(spec.bufferView);
    const raw = new ArrayType(spec.count * width);
    for (let i = 0; i < spec.count; i++) {
      const offset = (spec.byteOffset ?? 0) + i * stride;
      for (let component = 0; component < width; component++) {
        const value = data[method](offset + component * bytes, true);
        raw[i * width + component] = spec.normalized ? Math.max(-1, value / 32767) : value;
      }
    }
    return raw;
  }

  function unpackNode(node) {
    const { translation = [0, 0, 0], scale = [1, 1, 1] } = node;
    if (node.rotation || node.matrix || node.children) {
      throw new Error(`Unsupported transform on ${node.name}`);
    }
    return scene.meshes[node.mesh].primitives.map(primitive => {
      if ((primitive.mode ?? 4) !== 4) throw new Error('Campus geometry must use triangles');
      const positions = accessor(primitive.attributes.POSITION, 3, Float32Array);
      for (let i = 0; i < positions.length; i++) {
        const axis = i % 3;
        positions[i] = positions[i] * scale[axis] + translation[axis];
      }
      const indices = primitive.indices === undefined
        ? Uint32Array.from({ length: positions.length / 3 }, (_, index) => index)
        : accessor(primitive.indices, 1, Uint32Array);
      const material = scene.materials[primitive.material].pbrMetallicRoughness;
      return {
        positions, indices, color: material.baseColorFactor ?? [1, 1, 1],
        materialName: scene.materials[primitive.material].name,
      };
    });
  }

  const nodes = scene.scenes[scene.scene ?? 0].nodes.map(index => scene.nodes[index]);
  return { nodes, unpackNode };
}

function weld(positions, indices, spacing) {
  const unique = new Map();
  const vertices = [];
  const remap = new Uint32Array(positions.length / 3);
  for (let i = 0; i < remap.length; i++) {
    const point = positions.subarray(i * 3, i * 3 + 3);
    const key = Array.from(point, value => Math.round(value / spacing)).join(',');
    if (!unique.has(key)) {
      unique.set(key, vertices.length / 3);
      vertices.push(...point);
    }
    remap[i] = unique.get(key);
  }
  const triangles = [];
  for (let i = 0; i < indices.length; i += 3) {
    const a = remap[indices[i]];
    const b = remap[indices[i + 1]];
    const c = remap[indices[i + 2]];
    if (a !== b && b !== c && a !== c) triangles.push(a, b, c);
  }
  return [Float32Array.from(vertices), Uint32Array.from(triangles)];
}

const context = new Map([
  ['周邊街廓（示意）', [.34, .4]],
  ['校園景觀', [.27, .23]],
]);
const quantize = [50, 1000, 50];
const vertexIndex = new Map();
const packedVertices = [];
const packedFaces = [];
const view = [0.32, 0.83, -0.45];

function putVertex(point) {
  const packed = Array.from(point, (value, axis) => Math.round(value * quantize[axis]));
  if (packed.some(value => value < -32768 || value > 32767)) {
    throw new Error(`Point exceeds compatibility model world bounds: ${point}`);
  }
  const key = packed.join(',');
  if (!vertexIndex.has(key)) {
    vertexIndex.set(key, packedVertices.length / 3);
    packedVertices.push(...packed);
  }
  return vertexIndex.get(key);
}

function shade(color, [a, b, c]) {
  const [ux, uy, uz] = a.map((value, axis) => b[axis] - value);
  const [vx, vy, vz] = a.map((value, axis) => c[axis] - value);
  const normal = [uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx];
  const length = Math.hypot(...normal);
  if (length < 1e-8) return null;

  const diffuse = Math.abs(normal.reduce((total, value, axis) => total + value * view[axis], 0)) / length;
  const light = 0.67 + 0.37 * diffuse;
  const rgb = color.slice(0, 3).map(value => {
    const lit = Math.min(1, value * light);
    return Math.round(255 * (lit <= 0.0031308 ? 12.92 * lit : 1.055 * lit ** (1 / 2.4) - 0.055));
  });
  return (0xff000000 | rgb[0] | rgb[1] << 8 | rgb[2] << 16) >>> 0;
}

function addPrimitive(name, { positions, indices, color, materialName }) {
  if (name === '周邊街廓（示意）') {
    // Nearby façades are illustration in this renderer. Keep the city
    // silhouettes and omit its repetitive window geometry.
    if (materialName === 'cityWindow') return;
    const retained = [];
    for (let i = 0; i < indices.length; i += 3) {
      const [a, b, c] = indices.subarray(i, i + 3).map(index => index * 3);
      const x = (positions[a] + positions[b] + positions[c]) / 3;
      const z = (positions[a + 2] + positions[b + 2] + positions[c + 2]) / 3;
      if (!contextExclusionsXZ.some(([west, east, north, south]) =>
        x >= west && x <= east && z >= north && z <= south)) {
        retained.push(indices[i], indices[i + 1], indices[i + 2]);
      }
    }
    indices = Uint32Array.from(retained);
  }
  const settings = context.get(name);
  if (settings) {
    const [spacing, fraction] = settings;
    [positions, indices] = weld(positions, indices, spacing);
    if (indices.length >= 24) {
      const target = Math.max(12, Math.floor(indices.length / 3 * fraction) * 3);
      [indices] = MeshoptSimplifier.simplify(indices, positions, 3, target, 0.003);
    }
  }
  for (let i = 0; i < indices.length; i += 3) {
    const points = Array.from(indices.subarray(i, i + 3),
      index => positions.subarray(index * 3, index * 3 + 3));
    const rgba = shade(color, points);
    if (rgba === null) continue;
    const [a, b, c] = points.map(putVertex);
    if (a !== b && b !== c && a !== c) packedFaces.push(a, b, c, rgba);
  }
}

const original = openGlb(base);
const rebuilt = openGlb(survey);
const replacements = new Set(rebuilt.nodes.map(node => node.name));
for (const source of [original, rebuilt]) {
  for (const node of source.nodes) {
    if (source === original && replacements.has(node.name)) continue;
    for (const primitive of source.unpackNode(node)) addPrimitive(node.name, primitive);
  }
}

const vertexCount = packedVertices.length / 3;
const faceCount = packedFaces.length / 4;
const vertexBytes = vertexCount * 6 + (vertexCount % 2) * 2;
const file = Buffer.alloc(8 + vertexBytes + faceCount * 16);
file.writeUInt32LE(vertexCount);
file.writeUInt32LE(faceCount, 4);
packedVertices.forEach((value, i) => file.writeInt16LE(value, 8 + i * 2));
packedFaces.forEach((value, i) => file.writeUInt32LE(value, 8 + vertexBytes + i * 4));
const compressed = gzipSync(file, { level: 9 });
writeFileSync(asset('geometry-survey.bin.gz'), compressed);
console.log(`Compatibility model: ${vertexCount} vertices, ${faceCount} triangles, ${compressed.length} bytes`);
