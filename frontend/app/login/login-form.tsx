"use client";

import { clientFetch } from "@/lib/client-transport";
import { BackendTransportError } from "@/lib/transport-errors";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";
import Link from "next/link";
import { Activity, ArrowRight, Building2, Check, ClipboardList, Eye, EyeOff, FileText, LockKeyhole, Mail, ShieldCheck, Stethoscope } from "lucide-react";
import styles from "./login.module.css";

export interface LoginFormProps {
  /** Where "Sign in with single sign-on" goes; `null` hides it (SSO not configured). */
  singleSignOnHref?: string | null;
  /** A message to show on arrival, e.g. after a failed single sign-on. */
  initialError?: string | null;
}

export function LoginForm({ singleSignOnHref = null, initialError = null }: LoginFormProps) {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(initialError);
  const [submitting, setSubmitting] = useState(false);
  const [showPassword, setShowPassword] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;
    setSubmitting(true);
    setError(null);

    try {
      const response = await clientFetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password }),
      }, true);

      const body = await response.json().catch(() => null);
      if (!response.ok) {
        setError(body?.message ?? "Sign-in could not be confirmed. Try again later.");
        return;
      }

      if (body?.ok !== true) {
        setError("Sign-in could not be confirmed. Try again later.");
        return;
      }
      router.push("/dashboard");
      router.refresh();
    } catch (error) {
      if (!(error instanceof BackendTransportError)) throw error;
      setError("The sign-in service could not be reached. Your session has not been cleared. Try again later.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className={styles.shell}>
      <section className={styles.story} aria-label="About MediFlow">
        <Link href="/" className={styles.brand} aria-label="MediFlow home">
          <span className={styles.brandMark}><Activity size={25} strokeWidth={2.4} aria-hidden="true" /></span>
          <span>MediFlow<span className={styles.brandDot}>.</span></span>
        </Link>

        <div className={styles.storyBody}>
          <div className={styles.eyebrow}><span /> A CONNECTED CARE WORKSPACE</div>
          <h2>Less paperwork.<br /> More room<br /> for <span>care.</span></h2>
          <p className={styles.intro}>From the first patient conversation to the final reviewed note. Bring every step into one thoughtful workflow.</p>

          <div className={styles.workflow} aria-label="Patient intake, AI-assisted draft, clinician review">
            <div className={styles.workflowTop}><span>THE CARE JOURNEY</span><span className={styles.workflowTag}>Human-led. AI-assisted.</span></div>
            <div className={styles.workflowSteps}>
              <div><span className={styles.stepIcon}><ClipboardList size={22} aria-hidden="true" /></span><strong>Patient intake</strong><small>Capture the context</small></div>
              <ArrowRight className={styles.connector} size={17} aria-hidden="true" />
              <div><span className={styles.stepIcon}><FileText size={22} aria-hidden="true" /></span><strong>Assisted draft</strong><small>Connect the details</small></div>
              <ArrowRight className={styles.connector} size={17} aria-hidden="true" />
              <div><span className={`${styles.stepIcon} ${styles.reviewIcon}`}><Check size={22} aria-hidden="true" /></span><strong>Doctor review</strong><small>Keep care human</small></div>
            </div>
          </div>
        </div>

        <div className={styles.storyFooter}><ShieldCheck size={17} aria-hidden="true" /><span>Clinical decisions stay with the clinician.</span><span className={styles.footerLine} /></div>
      </section>

      <section className={styles.signIn} aria-labelledby="sign-in-title">
        <div className={styles.topNote}><span className={styles.smallDot} /> YOUR CLINICAL WORKSPACE</div>
        <div className={styles.formPanel}>
          <div className={styles.welcomeIcon}><Stethoscope size={27} strokeWidth={1.7} aria-hidden="true" /></div>
          <p className={styles.kicker}>WELCOME BACK</p>
          <h1 id="sign-in-title">Good care starts here.</h1>
          <p className={styles.subtitle}>Sign in to your MediFlow workspace.</p>

      <form className={styles.form} method="post" onSubmit={handleSubmit} aria-busy={submitting}>
        <label htmlFor="email">Email</label>
        <div className={styles.inputWrap}>
          <Mail size={18} aria-hidden="true" />
          <input
            id="email"
            type="email"
            name="email"
            autoComplete="email"
            required
            placeholder="you@example.com"
            disabled={submitting}
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
        </div>

        <label htmlFor="password">Password</label>
        <div className={styles.inputWrap}>
          <LockKeyhole size={18} aria-hidden="true" />
          <input
            id="password"
            type={showPassword ? "text" : "password"}
            name="password"
            autoComplete="current-password"
            required
            placeholder="Enter your password"
            disabled={submitting}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
          <button type="button" className={styles.reveal} onClick={() => setShowPassword((value) => !value)} aria-label={showPassword ? "Hide password" : "Show password"} aria-pressed={showPassword} disabled={submitting}>
            {showPassword ? <EyeOff size={18} aria-hidden="true" /> : <Eye size={18} aria-hidden="true" />}
          </button>
        </div>

        {error && <p role="alert" className={styles.error}>{error}</p>}

        <button type="submit" className={styles.submit} disabled={submitting}>
          {submitting ? "Signing in…" : "Sign in"}
          {submitting ? <span className={styles.spinner} aria-hidden="true" /> : <ArrowRight size={19} aria-hidden="true" />}
        </button>
      </form>

          {singleSignOnHref && (
            <>
              <div className={styles.divider}><span>OR</span></div>
              {/* A plain link, not a form: a top-level navigation may leave for the
                  identity provider, a form would be stopped by CSP form-action 'self'. */}
              <a className={styles.sso} href={singleSignOnHref}>
                <Building2 size={18} aria-hidden="true" />
                Sign in with single sign-on
              </a>
            </>
          )}

          <div className={styles.accountNote}><span className={styles.noteRule} /><span>FOR YOUR CARE TEAM</span><span className={styles.noteRule} /></div>
          <p className={styles.accessNote}>Use your doctor or administrator account.<br />Need access? Contact your administrator.</p>
        </div>
        <footer className={styles.formFooter}><span>MediFlow · Academic prototype</span><span>Thoughtfully connected.</span></footer>
      </section>
    </main>
  );
}
