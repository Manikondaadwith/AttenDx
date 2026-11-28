import UploadPage from "./UploadPage.jsx";

export default function EEGUpload(props) {
  return (
    <UploadPage
      modality="eeg"
      title="Resting-state EEG"
      description="Upload the participant's resting-state EEG recording for file-structure checks."
      {...props}
    />
  );
}
