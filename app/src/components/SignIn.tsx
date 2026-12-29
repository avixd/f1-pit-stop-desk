import { useState, type ReactNode } from "react";
import { useAuth } from "@/hooks/auth.context";
import { AuthProvider } from "@/hooks/use-auth";
import { bootstrapAuth } from "@/services/rayfin-auth.service";

/** Shows the app only to someone signed in to Fabric. Simulated data needs no sign-in, because it holds nothing real. */
export function SignIn({ children }: { children: ReactNode }) {
    if (import.meta.env.VITE_SAMPLE === "1") return children;
    return <Real>{children}</Real>;
}

function Real({ children }: { children: ReactNode }) {
    const [service] = useState(bootstrapAuth);
    return <AuthProvider rayfinAuthService={service}><Gate>{children}</Gate></AuthProvider>;
}

function Gate({ children }: { children: ReactNode }) {
    const { isLoading, isAuthenticated, signIn, isSigningIn, signInError } = useAuth();
    if (isAuthenticated) return children;
    return (
        <main>
            <section className="panel stack">
                <h1>Pit Stop Desk</h1>
                {isLoading ? <p role="status">Connecting to Fabric…</p> : (
                    <>
                        <p>Sign in with the Microsoft account you use for Fabric.</p>
                        <div><button className="btn" onClick={signIn} disabled={isSigningIn}>{isSigningIn ? "Signing in…" : "Sign in"}</button></div>
                        {signInError && <p className="notice bad" role="alert">Sign-in failed: {signInError.message} Allow pop-ups for this site and try again.</p>}
                    </>
                )}
            </section>
        </main>
    );
}
