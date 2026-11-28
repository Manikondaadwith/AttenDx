import UploadPage from "./UploadPage.jsx";

export default function MRIUpload(props) {
  return (
    <UploadPage
      modality="mri"
      title="T1-weighted MRI"
      description="Upload the participant's structural MRI recording for NIfTI file checks."
      {...props}
    />
  );
}
