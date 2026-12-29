import type { ReactNode } from "react";
import type { Loaded } from "@/lib/queries";

/** One place decides what loading, failing and having nothing look like, so every panel does it the same way. */
export function Ready({ data, empty, children }: { data: Loaded; empty: ReactNode; children: ReactNode }) {
    if (data.error) return (
        <div className="notice bad stack tight" role="alert">
            <p>This couldn’t be loaded: {data.error}</p>
            <div><button className="btn plain" onClick={data.retry}>Try again</button></div>
        </div>
    );
    // Keep the last answer on screen while a what-if recalculates, so the page doesn't jump.
    if (data.loading && !data.rows.length) return <div className="skeleton" role="status" aria-label="Loading" />;
    if (!data.rows.length) return <p className="soft">{empty}</p>;
    return <div aria-busy={data.loading}>{children}</div>;
}

export function Tyre({ name }: { name: string }) {
    const known = ["soft", "medium", "hard"].includes(name.toLowerCase());
    return <span className="tyre" role="img" aria-label={`${name} tyre`} title={name} style={known ? { ["--c" as string]: `var(--tyre-${name.toLowerCase()})` } : undefined}>{name[0]}</span>;
}

export function Panel({ title, note, children }: { title: string; note?: ReactNode; children: ReactNode }) {
    return (
        <section className="panel stack">
            <div className="stack tight"><h2>{title}</h2>{note && <p className="soft small">{note}</p>}</div>
            {children}
        </section>
    );
}
