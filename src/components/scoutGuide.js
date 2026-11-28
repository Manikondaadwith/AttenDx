// Built-in guidance is also available when the chat provider is offline.
export function reportTopics(item) {
  const report = item.report || {};
  const tasks = report.behavioral?.tasks || [];
  const scores = tasks.map(task => {
    const label = task.id === "focus" ? "Focus" : "Rule Shift";
    const measures = [];
    if (Number.isFinite(task.accuracy)) measures.push(`${Math.round(task.accuracy * 100)}% accuracy`);
    if (Number.isFinite(task.median_correct_rt_ms)) measures.push(`${Math.round(task.median_correct_rt_ms)} ms median correct response time`);
    return measures.length ? `${label}: ${measures.join(", ")}.` : "";
  }).filter(Boolean).join(" ");
  const synthetic = report.simulated === true;
  return {
    intro: `Here’s how to read your report. ${synthetic ? "The imaging panels illustrate the model output using simulated data." : "The imaging panels describe the available file data."} ${scores || report.behavioral?.summary || "This report has no saved task measurements."}`,
    eeg: synthetic ? "Read the timeline from left to right. The line and electrode colors illustrate how model scores could vary over time and across scalp positions. They use generated values, so the peaks cannot tell you when anything occurred in your recording." : report.eeg?.timeline_note || "The EEG panel shows which recording information was available.",
    mri: synthetic ? "Axial, coronal and sagittal views show three ways of slicing a volume. The colored overlay illustrates how a model heat map would look. The shapes and colors are generated examples." : report.mri?.plain_language || "The MRI panel lists the available scan information.",
    behavior: `${scores || report.behavioral?.summary || "There are no task measurements in this report."} Accuracy counts correct responses. Median correct response time is the middle response time among correct trials. These numbers describe this sitting.`,
    analysis: report.adhd_interpretation || "Clinical interpretation is unavailable for this report.",
  };
}

export function builtInReply(question, page, step, topics) {
  const q = question.toLowerCase();
  if (/^(hi|hello|hey|thanks|thank you)[!. ]*$/.test(q.trim())) return "Hi! What would you like a hand with today?";
  if (/only|no (eeg|mri|files)|without|try the tasks/.test(q)) return "Choose Behavioral Assessment, then complete Focus and Rule Shift. You don’t need EEG or MRI files. Your results dialog shows accuracy, response times, and omissions.";
  if (/have.*eeg.*mri/.test(q)) return "Upload EEG on your dashboard, then MRI. Complete Focus and Rule Shift in that session, then choose Run three-modality analysis. Your report and PDF will appear in Analysis History.";
  if (topics) {
    if (/eeg|electrode|timeline|peak|wave/.test(q)) return topics.eeg;
    if (/mri|heat|slice|region|scan/.test(q)) return topics.mri;
    if (/task|behavior|focus|shift|accuracy|reaction|response time/.test(q)) return topics.behavior;
    if (/diagnos|adhd|clinical|probability/.test(q)) return topics.analysis;
    if (/overview|summary|explain|result|report/.test(q)) return topics.intro;
  }
  if (/history|past|saved report|email|mail my/.test(q)) return "Open Analysis History to revisit a saved report. After you submit all three inputs, you can close the page while the server finishes the report and sends the email.";
  if (/account|password|verification|sign in|sign up/.test(q) || page === "Account Access") return "Choose Create account, enter your email and request a code. Enter the six digits from your inbox, then set your password. If you already have an account, use Sign in.";
  if (/consent|guardian|adult|permission/.test(q) || step === "consent") return "Review the participation form before starting. At 18 or older you can acknowledge it yourself. Under 18, a guardian must give permission and the participant must agree.";
  if (/behavior|focus|rule shift|task/.test(q) || step === "behavior") return "Choose Behavioral Assessment to do Focus and Rule Shift on their own. Follow the practice instructions, finish both tasks, then review your accuracy and response times in the task summary.";
  if (/mri|scan/.test(q) || step === "mri") return "After the EEG upload, attach your structural MRI on the dashboard. When the file is saved, continue to the behavioral assessment.";
  if (/eeg|upload/.test(q) || step === "eeg") return "Start with the resting-state EEG file on your dashboard. Choose the file and submit it. The upload step shows its receipt and any available format checks, then opens the MRI step.";
  if (/analysis|report|readiness/.test(q)) return "Save the EEG and MRI files and finish both behavioral tasks in the same session. Choose Run analysis to generate the report.";
  if (/start|next|workflow|assessment|participant|dashboard/.test(q)) return "Scout helps you set up your name and choose whether you assess yourself or other participants. Your dashboard then takes you through EEG, MRI and the two behavioral tasks. You can also choose Behavioral Assessment on its own.";
  return "I can walk you through uploads, behavioral tasks, participation, or saved reports. Which part would you like help with?";
}
