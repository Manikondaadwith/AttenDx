# Amoeba

Amoeba is AttenDx’s in-app guide. It helps people find their next step, explains EEG, MRI and cognitive assessment concepts, and answers supported questions about saved reports. It does not run the classification model, modify records or provide a diagnosis.

Amoeba can explain the project’s research, *Multimodal Neuroimaging and Behavioral Feature Fusion for ADHD Classification*, and its AMFN Model 3 classification approach.

## Saved reports and general chat

- **Saved-report questions** use a local explanation in AttenDx. The server checks that the signed-in account owns the report. The explanation uses saved measurements and their provenance; it does not run the assessment again or send the report to Groq.
- **General chat** uses Groq for questions about the app and its research. Keep participant information and private measurements out of typed messages. The app supplies a limited set of verified workflow and research facts. Identifier checks do not de-identify a message. The chat composer links to the [AttenDx privacy policy](https://atten-dx.vercel.app/privacy-policy.html) before you send a message.

## Conversation behavior

Amoeba streams responses through the authenticated `/api/amoeba` gateway. The chat can reconnect after a reload, and interrupted answers retain the text already received. The conversation and unsent draft are held in temporary server memory for the signed-in session. A backend restart clears that memory. Drafts are not included in provider prompts.

The conversation does not share data between accounts. Users can move and resize the panel on desktop or use the compact view on smaller screens.
