import { ShieldCheck } from "lucide-react";
import { useState } from "react";
import { api, type Any } from "../api";
import { Btn, Err, Inp } from "../ui";

export default function Auth({ state, done }: { state: Any; done: () => void }) {
  const [v, setV] = useState<Any>({ name: "", email: "", password: "", again: "", code: "", otp: "" });
  const [otp, setOtp] = useState(false), [e, setE] = useState<Any>(null), [busy, setBusy] = useState(false);
  const s = (k: string) => ({ value: v[k], onChange: (x: string) => setV({ ...v, [k]: x }), required: true });
  const go = async (ev: Any) => {
    ev.preventDefault();
    setE(null);
    if (state.setup && v.password !== v.again) return setE(new Error("Dono password match nahi karte."));
    setBusy(true);
    try {
      const r = await api(state.setup ? "/auth/setup" : "/auth/login", { body: state.setup ? { name: v.name, email: v.email, password: v.password, code: v.code } : { email: v.email, password: v.password, otp: v.otp } });
      if (r.otp_required) setOtp(true); else done();
    } catch (x) { setE(x); } finally { setBusy(false); }
  };
  return (
    <main className="grid min-h-dvh place-items-center p-4">
      <div className="w-full max-w-sm rounded-2xl border border-line bg-card p-6">
        <div className="mb-5 flex items-center gap-3"><img src="/icon.svg" alt="" className="h-10 w-10" /><div><h1 className="text-lg font-semibold">TradeMind AI</h1><p className="text-xs text-mute">{state.setup ? "Create the owner account" : "Sign in to your private dashboard"}</p></div></div>
        <form onSubmit={go} className="space-y-3">
          {state.setup && <Inp label="Your name" autoComplete="name" {...s("name")} />}
          <Inp label="Email" type="email" autoComplete="username" {...s("email")} />
          <Inp label="Password" type="password" autoComplete={state.setup ? "new-password" : "current-password"} minLength={state.setup ? 10 : 1} hint={state.setup ? "At least 10 characters. It cannot be recovered, so store it in a password manager." : undefined} {...s("password")} />
          {state.setup && <Inp label="Repeat password" type="password" autoComplete="new-password" {...s("again")} />}
          {state.setup && state.need_code && <Inp label="Setup code" hint="Printed in the server's terminal when it starts." {...s("code")} />}
          {otp && <Inp label="Authenticator code" inputMode="numeric" autoComplete="one-time-code" autoFocus {...s("otp")} />}
          <Err e={e} />
          <Btn kind="pri" type="submit" busy={busy} className="w-full">{state.setup ? "Create account" : "Sign in"}</Btn>
        </form>
        <p className="mt-4 flex items-start gap-2 text-[11px] text-mute"><ShieldCheck size={14} className="mt-px shrink-0" />Data stays on this server. TradeMind can read a broker account but has no code that places orders.</p>
      </div>
    </main>
  );
}
