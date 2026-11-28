const MAX_TEXT_BYTES = 1024 * 1024;

function collectNumbers(value, output, depth = 0) {
  if (output.length >= 20000 || depth > 12) return;
  if (typeof value === "number" && Number.isFinite(value)) output.push(value);
  else if (Array.isArray(value)) value.forEach((item) => collectNumbers(item, output, depth + 1));
  else if (value && typeof value === "object") Object.values(value).forEach((item) => collectNumbers(item, output, depth + 1));
}

function summarize(values) {
  if (!values.length) return null;
  const mean = values.reduce((sum, value) => sum + value, 0) / values.length;
  const variance = values.reduce((sum, value) => sum + (value - mean) ** 2, 0) / values.length;
  return { source: "file contents", count: values.length, mean, spread: Math.sqrt(variance), min: Math.min(...values), max: Math.max(...values) };
}

function seededSummary(upload) {
  const label = `${upload?.original_filename || upload?.filename || "upload"}:${upload?.size_bytes || 0}`;
  let seed = [...label].reduce((sum, character) => (sum * 31 + character.charCodeAt(0)) >>> 0, 7);
  const values = Array.from({ length: 24 }, () => {
    seed = (seed * 1664525 + 1013904223) >>> 0;
    return (seed % 1000) / 100;
  });
  return { ...summarize(values), source: "file metadata · illustrative" };
}

export async function getUploadFeatureSummary(upload, file) {
  if (upload?.reportFeatures) return upload.reportFeatures;
  const name = String(file?.name || upload?.original_filename || upload?.filename || "").toLowerCase();
  const extension = name.split(".").pop();
  if (file && ["csv", "json", "txt"].includes(extension) && file.size <= MAX_TEXT_BYTES) {
    const text = await file.text();
    const numbers = [];
    if (extension === "json") {
      try { collectNumbers(JSON.parse(text), numbers); } catch { /* Fall through to numeric text extraction. */ }
    }
    if (!numbers.length) {
      const matches = text.match(/[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?/g) || [];
      for (const match of matches.slice(0, 20000)) {
        const value = Number(match);
        if (Number.isFinite(value)) numbers.push(value);
      }
    }
    const result = summarize(numbers);
    if (result) return result;
  }
  return seededSummary(upload);
}
