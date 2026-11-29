import { pilotAuthUrl } from "../services/pilotAuthUrl.js";
import { useEffect, useRef, useState } from "react";
import "./public-research-tokens.css";
import "./account-access.css";
import AccessSignal from "../components/AccessSignal.jsx";
import VerificationCode from "../components/VerificationCode.jsx";
import { clearSignupDraft, readSignupDraft, writeSignupDraft } from "../services/signupDraft.js";
import { ArrowUpRight, Check, Eye, EyeOff, LockKeyhole, Mail, X } from "lucide-react";

export default function Login({ onLogin, onResearch }) {
  const [initialDraft] = useState(readSignupDraft);
  const [mode, setMode] = useState(initialDraft ? "signup" : "signin");
  const [signupStage, setSignupStage] = useState(initialDraft ? "otp" : "email");
  const [email, setEmail] = useState(initialDraft?.email || "");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [verificationCode, setVerificationCode] = useState("");
  const [verificationToken, setVerificationToken] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmation, setShowConfirmation] = useState(false);
  const [challenge, setChallenge] = useState(initialDraft?.challenge || "");
  const [resendAt, setResendAt] = useState(initialDraft?.resendAt || 0);
  const [clock, setClock] = useState(Date.now);
  const pending = useRef(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [fieldErrors, setFieldErrors] = useState({});
  const [submitting, setSubmitting] = useState(false);
  const [termsAccepted, setTermsAccepted] = useState(false);
  const termsDialog = useRef(null);
  const termsTrigger = useRef(null);
  const backdropPress = useRef(false);
  const codeRef = useRef(null);
  const emailRef = useRef(null);
  const passwordRef = useRef(null);
  const confirmRef = useRef(null);
  const focusAfterStage = useRef(Boolean(initialDraft));
  useEffect(() => {
    if (!focusAfterStage.current) return;
    focusAfterStage.current = false;
    const field = mode === "signin" || signupStage === "email" ? emailRef : signupStage === "otp" ? codeRef : passwordRef;
    field.current?.focus();
  }, [mode, signupStage]);

  useEffect(() => {
    if (!resendAt) return;
    const timer = window.setInterval(() => {
      const now = Date.now();
      setClock(now);
      if (now >= resendAt) window.clearInterval(timer);
    }, 250);
    return () => window.clearInterval(timer);
  }, [resendAt]);

  const resetting = mode === "reset";
  const codeFlow = resetting ? "/api/auth/password-reset" : "/api/auth/signup";
  const resendSeconds = Math.max(0, Math.ceil((resendAt - clock) / 1000));
  const requirements = [
    ["8 or more characters", Array.from(password).length >= 8],
    ["One uppercase letter (A–Z)", /[A-Z]/.test(password)],
    ["One number (0–9)", /[0-9]/.test(password)],
  ];

  function applyCooldown(seconds) {
    if (!Number.isFinite(seconds) || seconds <= 0) return;
    const now = Date.now();
    setClock(now);
    const deadline = now + seconds * 1000;
    setResendAt(deadline);
    if (mode === "signup" && signupStage === "otp") {
      const draft = readSignupDraft();
      if (draft?.challenge === challenge) writeSignupDraft({...draft, resendAt: deadline});
    }
  }

  function receiveCode(result) {
    setChallenge(result.challenge);
    setEmail(result.email);
    setVerificationCode("");
    const now = Date.now();
    const deadline = now + result.resendAvailableIn * 1000;
    setClock(now);
    setResendAt(deadline);
    if (mode === "signup") writeSignupDraft({
      email: result.email, challenge: result.challenge, resendAt: deadline,
      expiresAt: now + result.codeExpiresIn * 1000,
    });
  }

  function isTermsBackdrop(event) {
    if (event.target !== event.currentTarget) return false;
    const { left, right, top, bottom } = event.currentTarget.getBoundingClientRect();
    return event.clientX < left || event.clientX > right || event.clientY < top || event.clientY > bottom;
  }

  function openTerms(event) {
    const dialog = termsDialog.current;
    if (dialog?.open) return;
    termsTrigger.current = event.currentTarget;
    backdropPress.current = false;
    dialog?.showModal();
    dialog?.querySelector("button")?.focus();
  }
  function changeMode(nextMode) {
    clearSignupDraft();
    focusAfterStage.current = true;
    setMode(nextMode);
    setSignupStage("email");
    setVerificationToken("");
    setVerificationCode("");
    setError("");
    setNotice("");
    setFieldErrors({});
    setShowPassword(false);
    setShowConfirmation(false);
    setChallenge("");
    setResendAt(0);
    setPassword("");
    setConfirmPassword("");
    setTermsAccepted(false);
  }

  function showDuplicateEmail(normalizedEmail, message) {
    changeMode("signup");
    setEmail(normalizedEmail);
    setFieldErrors({ email: message, duplicateEmail: true });
  }

  async function postJson(path, body) {
    const response = await fetch(pilotAuthUrl(path), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const text = await response.text();
    let result = {};
    try { result = text ? JSON.parse(text) : {}; }
    catch { throw new Error("The account service returned an invalid response. Please try again."); }
    if (!response.ok) {
      const error = new Error(typeof result.detail === "string" ? result.detail : response.status >= 500 ? "The account service is unavailable. Please try again shortly." : "Check the information you entered and try again.");
      error.status = response.status;
      error.retryAfter = Number(response.headers.get("Retry-After"));
      throw error;
    }
    return result;
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (pending.current || duplicateEmail) return;
    pending.current = true;
    setError("");
    setNotice("");
    setFieldErrors({});
    const normalizedEmail = email.trim().toLowerCase();
    const validEmail = /^[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+$/.test(normalizedEmail);
    try {
      setSubmitting(true);
      if (mode === "signin") {
        if (!validEmail || !password) {
          setFieldErrors({email: validEmail ? undefined : "Enter a valid email address.",
            password: password ? undefined : "Enter your password."});
          (validEmail ? passwordRef : emailRef).current?.focus();
          return;
        }
        onLogin(await postJson("/api/auth/signin", { email: normalizedEmail, password }));
        return;
      }

      if (signupStage === "email") {
        if (!validEmail) {
          setFieldErrors({ email: "Please enter a valid email address." });
          emailRef.current?.focus();
          return;
        }
        const result = await postJson(codeFlow + "/request-code", { email: normalizedEmail });
        receiveCode(result);
        focusAfterStage.current = true;
        setSignupStage("otp");
        return;
      }

      if (signupStage === "otp") {
        if (!/^\d{6}$/.test(verificationCode)) {
          setFieldErrors({ code: "Enter all six digits from your email." });
          codeRef.current?.focus();
          return;
        }
        const result = await postJson(codeFlow + "/verify-code", { email: normalizedEmail, code: verificationCode, challenge });
        clearSignupDraft();
        setVerificationCode("");
        setChallenge("");
        setResendAt(0);
        setVerificationToken(result.verificationToken);
        focusAfterStage.current = true;
        setSignupStage("details");
        return;
      }

      const errors = {};
      const passwordLength = Array.from(password).length;
      if (passwordLength > 128) errors.password = "Password must be 128 characters or fewer.";
      else if (!requirements.every(([, met]) => met)) errors.password = "Meet all three password requirements.";
      if (password !== confirmPassword) errors.confirm = "Passwords do not match.";
      if (Object.keys(errors).length) {
        setFieldErrors(errors);
        (errors.password ? passwordRef : confirmRef).current?.focus();
        return;
      }
      if (resetting) {
        const result = await postJson(codeFlow, {email: normalizedEmail, password, verification_token: verificationToken});
        changeMode("signin");
        setNotice(result.message);
        return;
      }
      if (!termsAccepted) throw new Error("Review and accept the terms to create your account.");
      const account = await postJson("/api/auth/signup", {
        email: normalizedEmail,
        password,
        verification_token: verificationToken,
        terms_accepted: true,
      });
      changeMode("signin");
      onLogin(account);
    } catch (requestError) {
      if (mode === "signup" && signupStage === "email" && requestError.status === 409) {
        showDuplicateEmail(normalizedEmail, requestError.message);
      } else if (mode !== "signin" && signupStage === "otp" && requestError.status < 500) {
        setFieldErrors({code: requestError.message});
        applyCooldown(requestError.retryAfter);
        window.requestAnimationFrame(() => codeRef.current?.focus());
      } else {
        if (mode !== "signin" && signupStage === "details" && requestError.status === 403) setVerificationToken("");
        applyCooldown(requestError.retryAfter);
        setError(requestError instanceof TypeError ? "Could not connect to AttenDx. Check your connection and try again." : requestError.message);
      }
    } finally {
      pending.current = false;
      setSubmitting(false);
    }
  }

  async function resendVerificationCode() {
    if (pending.current || resendSeconds) return;
    pending.current = true;
    setError("");
    setNotice("");
    try {
      setSubmitting(true);
      const result = await postJson(codeFlow + "/resend-code", { email: email.trim().toLowerCase() });
      receiveCode(result);
      setFieldErrors({});
      window.requestAnimationFrame(() => codeRef.current?.focus());
    } catch (requestError) {
      if (mode === "signup" && requestError.status === 409) {
        showDuplicateEmail(email.trim().toLowerCase(), requestError.message);
      } else {
        applyCooldown(requestError.retryAfter);
        setError(requestError instanceof TypeError ? "Could not connect to AttenDx. Check your connection and try again." : requestError.message);
      }
    } finally {
      pending.current = false;
      setSubmitting(false);
    }
  }

  const otpStage = mode !== "signin" && signupStage === "otp";
  const detailsStage = mode !== "signin" && signupStage === "details";
  const title = mode === "signin" ? "Welcome back" : otpStage ? "Verify your email" : detailsStage ? (resetting ? "Choose a new password" : "Set your password") : (resetting ? "Reset your password" : "Create your account");

  const stages = [["email", "Email"], ["otp", "Verification"], ["details", "Password"]];
  const currentStage = stages.findIndex(([stage]) => stage === signupStage);
  const signingIn = mode === "signin";
  const duplicateEmail = mode === "signup" && signupStage === "email" && fieldErrors.duplicateEmail;
  const completeCode = /^[0-9]{6}$/.test(verificationCode);
  const passwordsMatch = Boolean(confirmPassword) && password === confirmPassword;
  const validPassword = requirements.every(([, met]) => met) && Array.from(password).length <= 128;
  const canSubmit = otpStage ? completeCode : !detailsStage ||
    (Boolean(verificationToken) && validPassword && passwordsMatch && (resetting || termsAccepted));
  const passwordHint = !verificationToken ? "Request a new code to verify your email again."
    : Array.from(password).length > 128 ? "Use 128 characters or fewer."
    : !validPassword ? "Meet the password requirements to continue."
    : !passwordsMatch ? "Enter the same password in both fields."
    : !resetting && !termsAccepted ? "Accept the terms and conditions to create your account." : "";
  const action = signingIn ? "Sign in" : otpStage ? "Verify code" : detailsStage ? (resetting ? "Reset password" : "Create account") : "Send verification code";

  return <div className="attendx-access">
    <header className="ad-public-header">
      <button type="button" className="ad-public-brand ad-brand-button" disabled={submitting} onClick={() => changeMode("signin")} aria-label="AttenDx home"><img src="/assets/attendx-logo-symbol.png" alt=""/>AttenDx</button>
      <button type="button" className="ad-public-link" onClick={onResearch} disabled={submitting}>Research brief <ArrowUpRight size={15} aria-hidden="true"/></button>
    </header>
    <main className="ad-access-layout">
      <section className="ad-access-intro" aria-labelledby="access-intro-title">
        <div className="ad-access-intro-content">
          <p className="ad-access-category">Multimodal ADHD research</p>
          <h2 id="access-intro-title">Understanding attention, beyond a single measure.</h2>
          <p className="ad-access-description">Bringing brain activity, structural imaging and cognitive performance together.</p>
          <AccessSignal/>
          <ul className="ad-access-modalities" aria-label="Modalities">
            <li>EEG</li><li>MRI</li><li>Cognition</li>
          </ul>
          <p className="ad-access-research-note">AttenDx · Research use only</p>
        </div>
      </section>
      <section className="ad-access-panel" aria-labelledby="login-title">
        <div className="ad-access-inner">
          {!signingIn && <ol className="ad-access-progress" aria-label="Account setup steps">
            {stages.map(([stage, label], index) => <li key={stage} aria-current={index === currentStage ? "step" : undefined}
              data-state={index < currentStage ? "completed" : index === currentStage ? "current" : "upcoming"}>
              <span className="ad-stage-marker" aria-hidden="true">{index < currentStage ? <Check size={14}/> : index + 1}</span>
              <span>{label}{index < currentStage && <span className="ad-visually-hidden"> completed</span>}</span>
            </li>)}
          </ol>}
          <div className="ad-access-stage" data-stage={signingIn ? mode : signupStage} key={signingIn ? mode : signupStage}>
            <h1 id="login-title">{title}</h1>
            <p className="ad-access-subtitle">{signingIn ? "Sign in to open your research workspace." : otpStage
              ? <><strong>{email}</strong> · Codes expire 10 minutes after issue.</>
              : detailsStage ? <><Check size={15} aria-hidden="true"/> Email verified</>
              : "Enter your email to receive a verification code."}</p>
            <form className="ad-access-form" noValidate onSubmit={handleSubmit} aria-busy={submitting}>
              {(signingIn || signupStage === "email") && <div className="ad-access-field">
                <label htmlFor="access-email">Email address</label>
                <div className="ad-access-input"><Mail size={18} aria-hidden="true"/>
                  <input id="access-email" ref={emailRef} type="email" autoComplete={signingIn ? "username" : "email"} required disabled={submitting} autoCapitalize="none" spellCheck={false}
                    placeholder="you@example.com" aria-invalid={Boolean(fieldErrors.email)} aria-describedby={fieldErrors.email ? "access-email-error" : undefined}
                    value={email} onChange={event => {setEmail(event.target.value); setFieldErrors(current => ({...current,email:undefined,duplicateEmail:false}));}}/>
                </div>
                {fieldErrors.email && <p id="access-email-error" className="ad-field-error" role="alert">{fieldErrors.email}</p>}
              </div>}
              {otpStage && <>
                <VerificationCode value={verificationCode} onChange={value => {setVerificationCode(value); setFieldErrors(current => ({...current,code:undefined}));}}
                  firstInputRef={codeRef} disabled={submitting} invalid={Boolean(fieldErrors.code)} describedBy={fieldErrors.code ? "access-code-error" : "access-code-guidance"}/>
                {fieldErrors.code && <p id="access-code-error" className="ad-field-error" role="alert">{fieldErrors.code}</p>}
              </>}
              {(signingIn || detailsStage) && <div className="ad-access-field">
                <label htmlFor="access-password">{signingIn ? "Password" : resetting ? "New password" : "Create password"}</label>
                <div className="ad-access-input"><LockKeyhole size={17} aria-hidden="true"/>
                  <input id="access-password" ref={passwordRef} type={showPassword ? "text" : "password"} autoComplete={signingIn ? "current-password" : "new-password"}
                    placeholder={signingIn ? "Enter your password" : "Enter a new password"} required disabled={submitting} autoCapitalize="none" spellCheck={false} aria-invalid={Boolean(fieldErrors.password)} aria-describedby={[detailsStage && "access-password-help", fieldErrors.password && "access-password-error"].filter(Boolean).join(" ") || undefined}
                    value={password} onChange={event => {setPassword(event.target.value); setFieldErrors(current => ({...current,password:undefined,confirm:undefined}));}}/>
                  <button className="ad-access-visibility" type="button" disabled={submitting} onClick={() => setShowPassword(value => !value)} aria-label={showPassword ? "Hide password" : "Show password"}>
                    {showPassword ? <EyeOff size={19} aria-hidden="true"/> : <Eye size={19} aria-hidden="true"/>}
                  </button>
                </div>
                {detailsStage && <ul id="access-password-help" className="ad-password-rules" aria-label="Password requirements">
                  {requirements.map(([label, met]) => <li key={label} data-met={met}>
                    <span aria-hidden="true">{met ? <Check size={14}/> : "○"}</span>
                    {label}<span className="ad-visually-hidden">{met ? " · Met" : " · Required"}</span>
                  </li>)}
                </ul>}
                {fieldErrors.password && <p id="access-password-error" className="ad-field-error" role="alert">{fieldErrors.password}</p>}
              </div>}
              {detailsStage && <>
                <div className="ad-access-field">
                  <label htmlFor="access-confirm">Confirm password</label>
                  <div className="ad-access-input"><LockKeyhole size={17} aria-hidden="true"/>
                    <input id="access-confirm" placeholder="Re-enter your password" ref={confirmRef} type={showConfirmation ? "text" : "password"} autoComplete="new-password" required disabled={submitting} autoCapitalize="none" spellCheck={false}
                      aria-invalid={Boolean(fieldErrors.confirm || (confirmPassword && confirmPassword !== password))} aria-describedby={confirmPassword ? "access-confirm-error" : undefined}
                      value={confirmPassword} onChange={event => {setConfirmPassword(event.target.value); setFieldErrors(current => ({...current,confirm:undefined}));}}/>
                    <button className="ad-access-visibility" type="button" disabled={submitting} onClick={() => setShowConfirmation(value => !value)}
                      aria-label={showConfirmation ? "Hide password confirmation" : "Show password confirmation"}>
                      {showConfirmation ? <EyeOff size={19} aria-hidden="true"/> : <Eye size={19} aria-hidden="true"/>}
                    </button>
                  </div>
                  {confirmPassword && <p id="access-confirm-error" className={passwordsMatch ? "ad-password-match" : "ad-field-error"} aria-live="polite">
                    {passwordsMatch ? "Passwords match." : "Passwords do not match."}
                  </p>}
                </div>
                {!resetting && <div className="ad-terms-check">
                  <input type="checkbox" id="access-agreement" disabled={submitting} checked={termsAccepted} onChange={event => setTermsAccepted(event.target.checked)}/>
                  <div><label htmlFor="access-agreement">I agree to the<span className="ad-visually-hidden"> Terms and conditions</span></label>{" "}<button type="button" className="ad-public-link" onClick={openTerms}>Terms and conditions</button>.</div>
                </div>}
              </>}
              {error && <p className="ad-access-message ad-field-error" role="alert">{error}</p>}
              {notice && <p className="ad-access-message" role="status">{notice}</p>}
              {duplicateEmail
                ? <button type="button" className="ad-access-submit" onClick={() => changeMode("signin")}>Sign in</button>
                : <button type="submit" className="ad-access-submit" disabled={submitting || !canSubmit}
                aria-describedby={detailsStage && passwordHint ? "access-submit-hint" : undefined}>{submitting ? "Please wait…" : action}</button>}
              {detailsStage && passwordHint && <p id="access-submit-hint" className="ad-access-help">{passwordHint}</p>}
            </form>
            <div className="ad-access-actions">
              {duplicateEmail ? null : signingIn || signupStage === "email" ? <p>{signingIn ? "New to AttenDx?" : resetting ? "Remember your password?" : "Already have an account?"}{" "}
                <button type="button" className="ad-public-link" disabled={submitting} onClick={() => changeMode(signingIn ? "signup" : "signin")}>{signingIn ? "Create account" : "Sign in"}</button>
              </p> : <>
                {otpStage && <p className="ad-code-guidance" id="access-code-guidance">{resetting
                  ? "If this address has an account, check your inbox for a reset code."
                  : "If you’re creating a new account, check your inbox for a verification code."}</p>}
                <div className="ad-access-recovery">
                  {otpStage && <button type="button" className="ad-public-link" disabled={submitting || resendSeconds > 0} onClick={resendVerificationCode}>{resendSeconds ? `Resend code in ${resendSeconds}s` : "Resend code"}</button>}
                  <button type="button" className="ad-public-link" disabled={submitting} onClick={() => changeMode(mode)}>{detailsStage && !verificationToken ? "Request a new code" : "Change email"}</button>
                </div>
                <div className="ad-access-return">
                  {mode === "signup" && <span>Already registered?</span>}
                  <button type="button" className="ad-public-link" disabled={submitting} onClick={() => changeMode("signin")}>Sign in</button>
                  {mode === "signup" && <button type="button" className="ad-public-link" disabled={submitting} onClick={() => changeMode("reset")}>Forgot password?</button>}
                </div>
              </>}
              {signingIn && <button type="button" className="ad-public-link ad-access-recovery-link" disabled={submitting} onClick={() => changeMode("reset")}>Forgot password?</button>}
              {!detailsStage && <button type="button" className="ad-public-link ad-access-terms-link" onClick={openTerms}>Terms and conditions</button>}
              <div data-attendx-public-legal="true" style={{display:"flex",flexWrap:"wrap",justifyContent:"center",gap:"4px 14px",fontSize:"0.78rem",marginTop:"8px"}}><a className="ad-public-link" href="/about.html">About</a><a className="ad-public-link" href="/privacy-policy.html">Privacy policy</a><a className="ad-public-link" href="/terms-of-service.html">Terms of service</a></div>
            </div>
          </div>
        </div>
      </section>
    </main>
    <dialog ref={termsDialog} className="ad-terms-dialog" aria-labelledby="access-terms-title"
      onClose={() => termsTrigger.current?.focus()}
      onPointerDown={event => {backdropPress.current = isTermsBackdrop(event);}}
      onClick={event => {
        if (backdropPress.current && isTermsBackdrop(event)) event.currentTarget.close();
        backdropPress.current = false;
      }}>
      <header>
        <h2 id="access-terms-title">Terms and conditions</h2>
        <button type="button" className="ad-terms-close-icon" aria-label="Close terms" onClick={() => termsDialog.current?.close()}><X size={20} aria-hidden="true"/></button>
      </header>
      <div className="ad-terms-copy" tabIndex={0} role="region" aria-label="Terms text">
        <h3>Purpose and research use</h3>
        <p>AttenDx is a research prototype for exploring EEG, structural MRI and cognitive performance in ADHD research.</p>
        <h3>Participant information and consent</h3>
        <p>Review the participant information before collecting data. When assessing someone else, obtain their permission and any required guardian consent and assent. Participants may stop an activity at any time.</p>
        <h3>Data handling and privacy</h3>
        <p>The workspace stores account details and the recordings, task responses and reports linked to a session. If email delivery is enabled, a report PDF may be sent to the verified account address.</p>
        <h3>Interpretation and limitations</h3>
        <p>Session reports describe available measurements. The research results apply to the studied cohorts. Use both for research and educational purposes. Clinical diagnosis requires an independent professional assessment. AttenDx is unsuitable for standalone clinical diagnosis.</p>
        <h3>User responsibilities</h3>
        <p>Use an account you control. Upload only data you have permission to share, and follow the study and institutional rules that apply to those data.</p>
      </div>
      <footer><button type="button" className="ad-access-submit" onClick={() => termsDialog.current?.close()}>Close</button></footer>
    </dialog>
  </div>;
}
