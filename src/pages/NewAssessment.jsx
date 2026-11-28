import { useState } from "react";
import { ArrowRight } from "lucide-react";
import ConsentForm from "../components/ConsentForm.jsx";
import { createAssessmentSession, createParticipant, getAssessmentSession, recordConsent } from "../services/participantRepository.js";

export default function NewAssessment({participants,workflowSession,onSessionCreated,onSessionUpdated,onCancel}){
  const [id,setId]=useState(participants[0]?.participant_id || "");
  const [created,setCreated]=useState(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  async function start(event){
    event.preventDefault();if(busy)return;
    setBusy(true);setError("");
    try{
      const participant=id?participants.find(p=>p.participant_id===id):(created || await createParticipant());
      setCreated(participant);
      const session=await createAssessmentSession(participant.participant_id);
      onSessionCreated({participant,session});
    }catch(reason){setError(reason.message);}finally{setBusy(false);}
  }
  async function consent(record){
    setBusy(true);setError("");
    try{
      await recordConsent(workflowSession.session_id,record);
      onSessionUpdated(await getAssessmentSession(workflowSession.session_id));
    }catch(reason){setError(reason.message);}finally{setBusy(false);}
  }
  return <div className="flow-dashboard"><section className="flow-panel">
    {workflowSession?.consent_status==="declined"?<><h2>Participation declined</h2><button className="secondary-button" onClick={onCancel}>Return to dashboard</button></>
      :workflowSession?<ConsentForm key={workflowSession.session_id} participantId={workflowSession.participant_id} sessionId={workflowSession.session_id} onAccept={consent} onDecline={consent} onCancel={onCancel} busy={busy}/>
      :<form className="guided-participant-form" onSubmit={start}><h2>Start an assessment session</h2><label className="participant-form-label">Participant<select value={id} onChange={e=>{setId(e.target.value);setCreated(null);}}><option value="">New participant</option>{participants.map(p=><option key={p.participant_id} value={p.participant_id}>{p.participant_id}</option>)}</select></label><div className="flow-actions"><button className="primary-button" disabled={busy}>{busy?"Creating session…":"Create session"}<ArrowRight size={15}/></button><button className="text-button" type="button" onClick={onCancel}>Cancel</button></div></form>}
    {error && <p className="upload-error" role="alert">{error}</p>}
  </section></div>;
}
