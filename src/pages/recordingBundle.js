// Match the frozen server-side recording manifest; never rename or invent sidecars.
export function recordingSlots(modality) {
  return modality === 'eeg' ? [
    { key:'primary', label:'EEG recording (.set)', accepts:'.set', required:true },
    { key:'metadata', label:'Channel metadata (channels.tsv)', accepts:'.tsv', required:true },
    { key:'fdt', label:'Signal data (.fdt, if referenced)', accepts:'.fdt', required:false },
  ] : [
    { key:'primary', label:'MRI recording (.nii or .nii.gz)', accepts:'.nii,.nii.gz', required:true },
    { key:'metadata', label:'Acquisition metadata (.json)', accepts:'.json', required:true },
  ];
}
export function slotFor(modality, name) {
  const lower = name.toLowerCase();
  if (modality === 'eeg') {
    if (lower.endsWith('.set')) return 'primary';
    if (name.endsWith('_channels.tsv')) return 'metadata';
    if (lower.endsWith('.fdt')) return 'fdt';
  } else if (modality === 'mri') {
    if (lower.endsWith('.nii') || lower.endsWith('.nii.gz')) return 'primary';
    if (lower.endsWith('.json')) return 'metadata';
  }
  return null;
}
export function addRecordingFiles(modality, previous, files, onlySlot = null) {
  const next = {...previous};
  const seen = new Set();
  for (const file of files) {
    const slot = slotFor(modality,file.name);
    if (!slot || (onlySlot && slot !== onlySlot)) throw new Error('Choose the matching recording or sidecar for this field.');
    if (seen.has(slot)) throw new Error('Choose only one file of each required type.');
    if (!/^[A-Za-z0-9][A-Za-z0-9._-]{0,199}$/.test(file.name)) throw new Error('Use the original matching file names with simple letters, numbers, dots, underscores or hyphens.');
    const limit = slot === 'metadata' ? 1024**2 : 200*1024**2;
    if (!Number.isSafeInteger(file.size) || file.size <= 0 || file.size > limit) throw new Error(slot === 'metadata' ? 'Metadata must be nonempty and at most 1 MiB.' : 'Recording or FDT must be nonempty and at most 200 MiB.');
    seen.add(slot); next[slot] = file;
  }
  return next;
}
export function recordingBundle(modality, selected) {
  const {primary,metadata,fdt} = selected;
  if (!primary || !metadata) return {files:null, message:'Select the recording and its required metadata before uploading.'};
  const name = primary.name;
  const stem = modality === 'eeg' ? name.slice(0,-4) : name.slice(0,name.toLowerCase().endsWith('.nii.gz') ? -7 : -4);
  const required = modality === 'eeg' ? stem.replace(/_eeg$/,'')+'_channels.tsv' : stem+'.json';
  if (metadata.name !== required) return {files:null,message:`Metadata must match: ${required}`};
  if (modality === 'eeg' && fdt && fdt.name !== stem+'.fdt') return {files:null,message:`FDT must match: ${stem}.fdt`};
  return {files:[primary,metadata,...(modality === 'eeg' && fdt ? [fdt] : [])],message:''};
}
