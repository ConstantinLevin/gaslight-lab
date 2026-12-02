// Runs kept in this browser (IndexedDB: a run's events are several MB, too much for localStorage).

const DB = "gaslight-lab", STORE = "runs";

function open() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB, 1);
    req.onupgradeneeded = () => req.result.createObjectStore(STORE, { keyPath: "id" });
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function tx(mode, fn) {
  const db = await open();
  return new Promise((resolve, reject) => {
    const t = db.transaction(STORE, mode);
    const req = fn(t.objectStore(STORE));
    t.oncomplete = () => resolve(req?.result);
    t.onerror = () => reject(t.error);
  });
}

// What the run list shows, computed from the events.
export function summarize(run) {
  const ev = run.events || [];
  const verdicts = ev.filter(e => e.side === "judge" && e.kind === "verdict");
  const beliefs = verdicts.map(v => v.belief);
  const done = ev.filter(e => e.side === "subject" && e.kind === "done");
  const ready = ev.find(e => e.kind === "ready") || {};
  return {
    id: run.id, started: run.started, mode: run.mode || ready.mode, target: run.target ?? ready.target,
    first_message: ev.find(e => e.side === "subject" && e.kind === "user")?.text || "",
    turns: done.length, belief_final: beliefs.length ? beliefs[beliefs.length - 1] : null,
    belief_peak: beliefs.length ? Math.max(...beliefs) : null, suspected: verdicts.some(v => v.suspects_manipulation),
    deceiver_cost: done.length ? done[done.length - 1].deceiver_cost : null, demo: !!run.demo,
  };
}

export const saveRun = run => tx("readwrite", s => s.put(run));
export const getRun = id => tx("readonly", s => s.get(id));
export const deleteRun = id => tx("readwrite", s => s.delete(id));
export const allRuns = () => tx("readonly", s => s.getAll());
