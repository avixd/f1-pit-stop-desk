import { createRoot } from "react-dom/client";
import { ErrorBoundary } from "react-error-boundary";
import { App } from "./App";
import { SignIn } from "./components/SignIn";
import "./theme.css";

const crash = ({ error }: { error: unknown }) => (
    <main>
        <div className="notice bad" role="alert">The app couldn’t start: {error instanceof Error ? error.message : String(error)}</div>
    </main>
);

createRoot(document.getElementById("root")!).render(
    <ErrorBoundary fallbackRender={crash}>
        <SignIn>
            <App />
        </SignIn>
    </ErrorBoundary>,
);
