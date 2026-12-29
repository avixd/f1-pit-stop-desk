import react from "@vitejs/plugin-react-swc";
import { resolve } from "node:path";
import { defineConfig, loadEnv, type Plugin } from "vite";

/**
 * Tells the browser which addresses the app may contact: its own files and its own backend, nothing else.
 *
 * Fabric's outbound access protection doesn't cover Fabric Apps yet. Without this rule, one careless line of
 * code could post race data or decisions to any website. With it, the browser refuses.
 * It covers code running in the page. It can't cover server functions, so the app has none (see test_security.py).
 */
export function contentPolicy(api: string): string {
    return [
        "default-src 'none'", "script-src 'self'", "style-src 'self'", "font-src 'self'", "img-src 'self' data:",
        `connect-src 'self' ${new URL(api).origin}`, "base-uri 'none'", "form-action 'none'", "object-src 'none'",
        // Even if someone later writes code that turns text into markup, the browser refuses to run it.
        "require-trusted-types-for 'script'", "trusted-types 'none'",
    ].join("; ");
}

function lockOutbound(mode: string): Plugin {
    return {
        name: "lock-outbound",
        apply: "build", // the development server needs inline scripts, and never handles real data
        transformIndexHtml() {
            const api = { ...loadEnv(mode, import.meta.dirname, "VITE_"), ...process.env }.VITE_RAYFIN_API_URL;
            // A build with no backend address is only ever a compile check, so it may contact nothing but itself.
            const content = contentPolicy(api ?? "http://localhost");
            return [
                { tag: "meta", attrs: { "http-equiv": "Content-Security-Policy", content }, injectTo: "head-prepend" as const },
                { tag: "meta", attrs: { name: "referrer", content: "no-referrer" }, injectTo: "head-prepend" as const },
            ];
        },
    };
}

export default defineConfig(({ mode }) => ({
    plugins: [react({ tsDecorators: true }), lockOutbound(mode)],
    resolve: { alias: { "@": resolve(import.meta.dirname, "src") } },
}));
