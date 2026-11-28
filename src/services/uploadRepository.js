const DATABASE_NAME = "attendx-participant-uploads";
const STORE_NAME = "files";
const DATABASE_VERSION = 1;

function openDatabase() {
  return new Promise((resolve, reject) => {
    if (!globalThis.indexedDB) {
      reject(new Error("This browser does not support local file storage."));
      return;
    }
    const request = indexedDB.open(DATABASE_NAME, DATABASE_VERSION);
    request.onupgradeneeded = () => {
      const database = request.result;
      if (!database.objectStoreNames.contains(STORE_NAME)) database.createObjectStore(STORE_NAME, { keyPath: "id" });
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error || new Error("Could not open local file storage."));
  });
}

export async function saveParticipantUpload({ participantId, modality, file }) {
  if (!participantId || !file) throw new Error("Participant ID and file are required.");
  const database = await openDatabase();
  const id = `${participantId}-${modality}-${globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2)}`}`;
  const record = {
    id,
    participant_id: participantId,
    modality,
    original_filename: file.name,
    content_type: file.type || "application/octet-stream",
    size_bytes: file.size,
    created_at: new Date().toISOString(),
    file,
  };
  try {
    await new Promise((resolve, reject) => {
      const transaction = database.transaction(STORE_NAME, "readwrite");
      transaction.objectStore(STORE_NAME).add(record);
      transaction.oncomplete = resolve;
      transaction.onerror = () => reject(transaction.error || new Error("Could not save the file locally."));
      transaction.onabort = () => reject(transaction.error || new Error("File storage was interrupted."));
    });
  } finally {
    database.close();
  }
  const { file: savedFile, ...metadata } = record;
  return { ...metadata, storage: "browser_indexeddb" };
}

export async function getParticipantUploadFile(id) {
  if (!id || !globalThis.indexedDB) return null;
  const database = await openDatabase();
  try {
    return await new Promise((resolve, reject) => {
      const request = database.transaction(STORE_NAME, "readonly").objectStore(STORE_NAME).get(id);
      request.onsuccess = () => resolve(request.result?.file || null);
      request.onerror = () => reject(request.error || new Error("Could not read the saved upload."));
    });
  } finally {
    database.close();
  }
}
