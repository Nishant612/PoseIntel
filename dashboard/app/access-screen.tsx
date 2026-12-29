import { useState, type FormEvent } from "react";
import {
  Activity,
  ArrowRight,
  Eye,
  EyeOff,
  KeyRound,
  LockKeyhole,
  Mail,
  ShieldCheck,
} from "lucide-react";
import "./access.css";

function PoseGraphic() {
  const skeleton =
    "M235 71 L222 109 L202 189 M196 103 L250 115 L219 192 L184 184 Z M196 103 L147 142 L102 125 M250 115 L296 150 L342 98 M184 184 L151 255 L76 272 M219 192 L289 216 L317 296";
  const joints = [
    [235, 71],
    [196, 103],
    [250, 115],
    [147, 142],
    [102, 125],
    [296, 150],
    [342, 98],
    [184, 184],
    [219, 192],
    [151, 255],
    [76, 272],
    [289, 216],
    [317, 296],
  ];
  return (
    <svg viewBox="0 0 420 360" aria-hidden="true" className="pose-art">
      <defs>
        <pattern id="grid" width="30" height="30" patternUnits="userSpaceOnUse">
          <path d="M0 30 V0 H30" fill="none" stroke="#87aac9" opacity=".22" />
        </pattern>
        <g id="pose">
          <path
            d={skeleton}
            stroke="currentColor"
            fill="none"
            strokeWidth="3.5"
            strokeLinejoin="round"
          />
          {joints.map(([x, y]) => (
            <circle
              key={x}
              cx={x}
              cy={y}
              r={x === 235 ? 14 : 5.5}
              fill="#112949"
              stroke="currentColor"
              strokeWidth="3"
            />
          ))}
        </g>
      </defs>
      <rect x="30" y="30" width="360" height="300" fill="url(#grid)" />
      <path
        d="M30 59 V30 H59 M361 30 H390 V59 M30 301 V330 H59 M361 330 H390 V301"
        stroke="#87a8d5"
        fill="none"
        strokeWidth="2"
      />
      <use
        href="#pose"
        color="#689bff"
        opacity=".16"
        transform="translate(-39 0)"
      />
      <use
        href="#pose"
        color="#689bff"
        opacity=".38"
        transform="translate(-20 0)"
      />
      <use href="#pose" color="#72edd8" />
    </svg>
  );
}

export function AccessScreen({
  onLogin,
  initialMessage,
}: {
  onLogin: (token: string) => void;
  initialMessage: string;
}) {
  const [join, mode] = useState(false),
    [visible, reveal] = useState(false),
    [busy, wait] = useState(false),
    [message, report] = useState(initialMessage);
  function switchMode() {
    mode(!join);
    reveal(false);
    report("");
  }
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const password = String(data.get("password"));
    if (join && password !== data.get("confirm"))
      return report("Passwords don’t match. Enter the same password twice.");
    const body = {
      email: data.get("email"),
      password,
      ...(join ? { inviteCode: String(data.get("inviteCode")).trim() } : {}),
    };
    wait(true);
    report("");
    try {
      const res = await fetch("/api/auth/" + (join ? "join" : "login"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        signal: AbortSignal.timeout(15000),
      });
      if (!res.ok) {
        const errors: Record<number, string> = {
          400: join
            ? "Check your email, password length and invitation code."
            : "Check your email and password.",
          401: "Check your email and password.",
          403: "This invitation is invalid or disabled. Ask your administrator for a new code.",
          409: "This email is already registered. Sign in instead.",
          429: "Too many attempts. Wait a minute and try again.",
        };
        return report(
          errors[res.status] ||
            "The sign-in service is unavailable. Try again shortly.",
        );
      }
      const { accessToken } = await res.json();
      if (!accessToken) throw Error();
      onLogin(accessToken);
    } catch {
      report("Cannot reach PoseIntel. Check your connection and try again.");
    } finally {
      wait(false);
    }
  }
  const Toggle = visible ? EyeOff : Eye;
  return (
    <main className="access">
      <aside>
        <div className="wordmark">
          <Activity size={28} strokeWidth={2.5} />
          PoseIntel
        </div>
        <PoseGraphic />
        <div className="caption">
          <p>Video operations</p>
          <strong>
            From recording to
            <br />
            posture analysis.
          </strong>
        </div>
      </aside>
      <div className="access-body">
        <form onSubmit={submit} key={join ? "join" : "login"}>
          <div className="access-heading">
            <h1>{join ? "Create an account" : "Welcome back"}</h1>
            <p>
              {join
                ? "Use your invitation to join as a viewer."
                : "Sign in to your PoseIntel workspace."}
            </p>
          </div>
          <label>
            Email
            <span className="field">
              <Mail />
              <input
                type="email"
                autoComplete="username"
                name="email"
                placeholder="you@example.com"
                maxLength={254}
                required
              />
            </span>
          </label>
          {join && (
            <label>
              Invitation code
              <span className="field">
                <KeyRound />
                <input
                  name="inviteCode"
                  type="password"
                  autoComplete="off"
                  placeholder="Code from your administrator"
                  required
                  maxLength={128}
                />
              </span>
            </label>
          )}
          <div>
            <label htmlFor="access-password">Password</label>
            <div className="field">
              <LockKeyhole />
              <input
                id="access-password"
                type={visible ? "text" : "password"}
                name="password"
                autoComplete={join ? "new-password" : "current-password"}
                placeholder={join ? "12–128 characters" : "Enter your password"}
                minLength={join ? 12 : undefined}
                maxLength={128}
                required
              />
              <button
                type="button"
                aria-label={visible ? "Hide characters" : "Show characters"}
                aria-pressed={visible}
                onClick={() => reveal(!visible)}
              >
                <Toggle />
              </button>
            </div>
            {join && <small>Use 12 to 128 characters.</small>}
          </div>
          {join && (
            <label>
              Confirm password
              <span className="field">
                <LockKeyhole />
                <input
                  name="confirm"
                  autoComplete="new-password"
                  type={visible ? "text" : "password"}
                  required
                  maxLength={128}
                  placeholder="Re-enter your password"
                />
              </span>
            </label>
          )}
          {message && <p role="alert">{message}</p>}
          <button type="submit" className="primary" disabled={busy}>
            {busy ? "Please wait…" : join ? "Create account" : "Sign in"}
            <ArrowRight size={18} />
          </button>
          <p className="swap">
            {join ? "Already registered?" : "Have an invitation?"}{" "}
            <button disabled={busy} type="button" onClick={switchMode}>
              {join ? "Sign in" : "Register"}
            </button>
          </p>
          <p className="privacy">
            <ShieldCheck size={16} />
            Private workspace
          </p>
        </form>
      </div>
    </main>
  );
}
