import { CircleHelp, Mail } from "lucide-react";
import "../components/workspace-tour.css";

// Add further author addresses here when the team approves them for publication.
const contacts = [["Sai Adwith Manikonda","manikondaadwith6@gmail.com"],["Manideep Kakunuru","manideepkakunuru@gmail.com"],["Sai Dhanush Gupta","saidhanushgupta@gmail.com"],["Varun","varun20610@gmail.com"],["Sanjay","szsana17@gmail.com"]];
export default function Help() {
  return <div className="page-content ad-contact-page">
    <section className="ad-contact-card" aria-labelledby="ad-contact-title">
      <CircleHelp size={27} aria-hidden="true"/>
      <h2 id="ad-contact-title">Contact the AttenDx team</h2>
      <p>Have a question about the application or your results? Ask Amoeba using the floating button, or contact the authors directly.</p>
      <div className="ad-contact-list">{contacts.map(([name,email])=><div className="ad-contact-person" key={email}><strong>{name}</strong><a className="ad-contact-email" href={`mailto:${email}`}><Mail size={17} aria-hidden="true"/>{email}</a></div>)}</div><p className="ad-contact-note">Please do not include private recordings or reports in support emails.</p>
    </section>
  </div>;
}
