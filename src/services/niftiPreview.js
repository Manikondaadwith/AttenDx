const DATATYPES = { 2: [1, "getUint8"], 4: [2, "getInt16"], 8: [4, "getInt32"], 16: [4, "getFloat32"], 64: [8, "getFloat64"], 256: [1, "getInt8"], 512: [2, "getUint16"], 768: [4, "getUint32"] };

function readNifti(file) {
  if (!file || !String(file.name).toLowerCase().endsWith(".nii")) return Promise.resolve(null);
  return file.arrayBuffer().then((buffer) => {
    const view = new DataView(buffer);
    if (buffer.byteLength < 352) return null;
    let littleEndian = true;
    if (view.getInt32(0, true) !== 348) {
      if (view.getInt32(0, false) !== 348) return null;
      littleEndian = false;
    }
    const [width, height, depth] = Array.from({ length: 3 }, (_, index) => view.getInt16(42 + index * 2, littleEndian));
    const datatype = view.getInt16(70, littleEndian);
    const [bytesPerVoxel, getter] = DATATYPES[datatype] || [];
    const offset = Math.max(352, Math.floor(view.getFloat32(108, littleEndian)));
    if (!width || !height || !depth || !bytesPerVoxel || offset + width * height * depth * bytesPerVoxel > buffer.byteLength) return null;
    return { view, width, height, depth, bytesPerVoxel, getter, offset, littleEndian };
  }).catch(() => null);
}

function voxelReader(scan) {
  const { view, bytesPerVoxel, getter, offset, littleEndian } = scan;
  return (index) => bytesPerVoxel === 1 ? view[getter](offset + index) : view[getter](offset + index * bytesPerVoxel, littleEndian);
}

function intensityRange(scan, read) {
  const values = [];
  const count = scan.width * scan.height * scan.depth;
  const stride = Math.max(1, Math.floor(count / 50000));
  for (let index = 0; index < count; index += stride) {
    const value = read(index);
    if (Number.isFinite(value) && value > 0) values.push(value);
  }
  if (!values.length) return null;
  values.sort((a, b) => a - b);
  return {
    low: values[Math.floor((values.length - 1) * 0.02)],
    high: values[Math.floor((values.length - 1) * 0.98)],
  };
}

function renderPlane(label, planeWidth, planeHeight, readValue, range) {
  const canvas = document.createElement("canvas");
  canvas.width = planeWidth;
  canvas.height = planeHeight;
  const context = canvas.getContext("2d");
  const image = context.createImageData(planeWidth, planeHeight);
  for (let y = 0; y < planeHeight; y++) for (let x = 0; x < planeWidth; x++) {
    const value = readValue(x, y);
    const gray = value > 0 ? Math.round(Math.max(0, Math.min(255, ((value - range.low) / Math.max(1e-8, range.high - range.low)) * 255))) : 0;
    const targetIndex = (x + planeWidth * (planeHeight - 1 - y)) * 4;
    image.data[targetIndex] = gray;
    image.data[targetIndex + 1] = gray;
    image.data[targetIndex + 2] = gray;
    image.data[targetIndex + 3] = 255;
  }
  context.putImageData(image, 0, 0);
  return { label, dataUrl: canvas.toDataURL("image/png") };
}

function makeViews(scan, read, range) {
  const { width, height, depth } = scan;
  const middleX = Math.floor(width / 2);
  const middleY = Math.floor(height / 2);
  const middleZ = Math.floor(depth / 2);
  return [
    renderPlane("Top view · looking down", width, height, (x, y) => read(x + width * (y + height * middleZ)), range),
    renderPlane("Front view · looking toward the scan", width, depth, (x, z) => read(x + width * (middleY + height * z)), range),
    renderPlane("Side view · looking from the left", height, depth, (y, z) => read(middleX + width * (y + height * z)), range),
  ];
}

export async function renderNiftiPreview(file) {
  const scan = await readNifti(file);
  if (!scan) return { slices: [], dimensions: null };
  const read = voxelReader(scan);
  const range = intensityRange(scan, read);
  if (!range) return { slices: [], dimensions: null };
  return { slices: makeViews(scan, read, range), dimensions: [scan.width, scan.height, scan.depth] };
}
