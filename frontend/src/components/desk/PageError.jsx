import React from "react";
import { AlertTriangle, RefreshCw } from "lucide-react";

// One page failing must not blank the whole site. Until 23 Dec 2026 nothing caught an error in a page: one bad value, or a page script
// that was replaced by an update while the tab was open, left an empty screen. Now the menu and the top bar stay, and this panel says what to do.
const isMissingScript = (e) => /Loading (CSS )?chunk|ChunkLoadError|dynamically imported module|Importing a module script failed/i.test(`${e?.name || ""} ${e?.message || e || ""}`);

/** A page's script can be gone after an update (file names change with every version). Reload once to get the new version;
 *  never in a loop: only when online, and at most once in 30 seconds. */
export function reloadForNewVersion() {
  const k = "vb-reload-at";
  try {
    if (!navigator.onLine) return false;
    const last = Number(sessionStorage.getItem(k)) || 0;
    if (Date.now() - last < 30000) return false;
    sessionStorage.setItem(k, String(Date.now()));
    if (Number(sessionStorage.getItem(k)) <= last) return false;      // storage did not keep it: no automatic reload
  } catch (e) { return false; }
  window.location.reload();
  return true;
}

/** For React.lazy: load the page; if its script is missing, get the new version of the site instead of failing. */
export const loadPage = (load) => () => load().catch((e) => {
  if (isMissingScript(e) && reloadForNewVersion()) return new Promise(() => {});   // the page is reloading: keep showing "Loading…"
  throw e;
});

export default class PageError extends React.Component {
  constructor(props) { super(props); this.state = { error: null }; }

  static getDerivedStateFromError(error) { return { error }; }

  componentDidCatch(error, info) { console.error("Page failed:", error, info?.componentStack); }

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;
    const { full, detail } = this.props;
    const missing = isMissingScript(error);
    return (
      <div role="alert" data-testid="page-error" className={full ? "grid min-h-screen place-items-center bg-[#0a0d11] p-4" : "grid min-h-[50vh] place-items-center"}>
        <div className="w-full max-w-md rounded-sm border border-amber-500/40 bg-amber-500/[0.06] p-4 text-[13px] leading-relaxed text-slate-200">
          <div className="flex items-center gap-2 text-[14px] font-semibold text-amber-200"><AlertTriangle size={16} />{missing ? "The site was updated" : "This page could not be shown"}</div>
          <p className="mt-2 text-slate-300">{missing
            ? "This tab still has the previous version. Reload to get the new one."
            : "Something on this page failed. Your data and the trading bots are not affected: they run on the server. Reload the page; if it happens again, the other pages still work from the menu."}</p>
          {detail && !missing && <p className="mt-2 break-words rounded-sm border border-line bg-black/30 px-2 py-1 font-mono text-[11px] text-slate-400">{String(error?.message || error).slice(0, 300)}</p>}
          <button type="button" onClick={() => window.location.reload()} data-testid="page-error-reload"
            className="mt-3 inline-flex items-center gap-1.5 rounded-sm border border-amber-500/50 px-2.5 py-1 text-[12.5px] font-semibold text-amber-200 hover:bg-amber-500/10"><RefreshCw size={13} /> Reload</button>
        </div>
      </div>
    );
  }
}
