import { num, type Value } from "@/lib/queries";

/**
 * Tyre wear against the range where one more stop breaks even.
 * Left of the band the stop costs more than it saves; right of it, it pays.
 */
export function WearScale({ wear, low, high, small }: { wear: Value; low: Value; high: Value; small?: boolean }) {
    const [w, a, b] = [num(wear), num(low), num(high)];
    if (a == null || b == null) return null;
    const max = !small && Math.max(w ?? 0, b) > 0.2 ? 0.3 : 0.2; // every race on the small scales shares one length
    const at = (v: number) => (Math.max(0, Math.min(v, max)) / max) * 100;
    const label = `Break-even from ${a.toFixed(3)} to ${b.toFixed(3)}. ${w == null ? "No wear figure." : `Wear ${w.toFixed(3)}.`}`;
    // Labels are text on the page, not in the drawing, so they stay readable on a phone.
    const place = (v: number) => ({ left: `${at(v)}%`, transform: `translateX(-${at(v)}%)` });
    return (
        <div className={small ? "scale small-scale" : "scale"} role="img" aria-label={label}>
            {!small && <div className="scale-line">{w != null && <strong style={place(w)}>Wear {w.toFixed(3)}</strong>}</div>}
            <div className="scale-track">
                <i className="scale-band" style={{ left: `${at(a)}%`, width: `max(4px, ${at(b) - at(a)}%)` }} />
                {w != null && <i className="scale-wear" style={{ left: `${at(w)}%` }} />}
            </div>
            {!small && <><div className="scale-line"><span style={place((a + b) / 2)}>Break-even {a.toFixed(3)} to {b.toFixed(3)}</span></div>
                <div className="scale-ends"><span>0</span><span>{max.toFixed(1)} seconds per lap of tyre age</span></div></>}
        </div>
    );
}
