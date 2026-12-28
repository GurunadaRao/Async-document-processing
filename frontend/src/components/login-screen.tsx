import { ListChecks, RotateCcw, SquarePen } from "lucide-react";
import type { ReactNode } from "react";

const STEPS = [
  { icon: SquarePen, title: "Report it", text: "Describe the problem or ask a question. Add a photo if it helps." },
  { icon: ListChecks, title: "Track it", text: "You get a tracking number and hear when the work moves." },
  { icon: RotateCcw, title: "Not fixed?", text: "Dispute the resolution and the case opens again." },
];

function Mark({ className }: { className: string }) {
  return <span className={`block h-7 w-9 rounded-bl-md rounded-br-2xl rounded-tl-2xl rounded-tr-md ${className}`} />;
}

/** What the service is on the left, the one way in on the right. Phones get the right side only. */
export function LoginScreen({ title, about, children }: { title: string; about: string; children: ReactNode }) {
  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <aside className="hidden flex-col justify-between gap-10 bg-accent p-12 text-on-accent lg:flex">
        <div className="flex items-center gap-3 text-lg font-semibold">
          <Mark className="bg-on-accent" />
          NagarSethu
        </div>
        <div className="max-w-md">
          <p className="!mt-0 text-4xl font-semibold leading-tight tracking-tight">
            Civic problems, followed through to the end.
          </p>
          <ul className="mt-10 flex flex-col gap-6">
            {STEPS.map(({ icon: Icon, title: name, text }) => (
              <li key={name} className="flex gap-4">
                <Icon className="mt-0.5 h-5 w-5 flex-shrink-0" />
                <span>
                  <span className="block font-semibold">{name}</span>
                  {text}
                </span>
              </li>
            ))}
          </ul>
        </div>
        <span className="text-xs">Citizen grievance redressal</span>
      </aside>
      <main className="flex !max-w-sm flex-col justify-center px-6 py-10">
        <div className="mb-10 flex items-center gap-3 text-lg font-semibold lg:hidden">
          <Mark className="bg-accent" />
          NagarSethu
        </div>
        <h1>{title}</h1>
        <p className="!mb-8 !mt-2 text-muted">{about}</p>
        {children}
      </main>
    </div>
  );
}

export function PasswordForm({
  disabled,
  onSubmit,
}: {
  disabled: boolean;
  onSubmit: (email: string, password: string) => void;
}) {
  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={(event) => {
        event.preventDefault();
        const data = new FormData(event.currentTarget);
        onSubmit(String(data.get("email")), String(data.get("password")));
      }}
    >
      <label>
        Email
        <input name="email" type="email" autoComplete="username" required />
      </label>
      <label>
        Password
        <input name="password" type="password" autoComplete="current-password" required />
      </label>
      <button type="submit" disabled={disabled}>
        Sign in
      </button>
    </form>
  );
}

/** Google's branding rules fix the colours, the logo and its padding, so this is not themed by us. */
export function GoogleButton({ disabled, onClick }: { disabled: boolean; onClick: () => void }) {
  return (
    <button type="button" className="google" disabled={disabled} onClick={onClick}>
      <svg aria-hidden="true" viewBox="0 0 48 48" className="h-5 w-5">
        <path
          fill="#EA4335"
          d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z"
        />
        <path
          fill="#4285F4"
          d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z"
        />
        <path
          fill="#FBBC05"
          d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z"
        />
        <path
          fill="#34A853"
          d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z"
        />
      </svg>
      Sign in with Google
    </button>
  );
}
