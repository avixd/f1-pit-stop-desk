/// <reference types="vite/client" />

interface ImportMetaEnv {
    readonly VITE_RAYFIN_API_URL?: string;
    readonly VITE_RAYFIN_PUBLISHABLE_KEY?: string;
    readonly VITE_FABRIC_WORKSPACE_ID?: string;
    readonly VITE_FABRIC_ITEM_ID?: string;
    readonly VITE_FABRIC_PORTAL_URL?: string;
    /** "1" runs the app on simulated data, without Fabric. Never set in a deployment. */
    readonly VITE_SAMPLE?: string;
}

interface ImportMeta {
    readonly env: ImportMetaEnv;
}
