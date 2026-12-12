// Minimal UCI wrapper around a local Stockfish binary.
import { spawn } from "node:child_process";
import { createInterface } from "node:readline";

const WAIT_MS = Number(process.env.ENGINE_TIMEOUT_MS || 90000);   // longest we wait for one engine answer

export class StockfishEngine {
    // Threads=1 on purpose: a multi-threaded search is not repeatable, so the same game could get different move types on
    // every run. Raise ENGINE_THREADS only if speed matters more than reproducible labels.
    constructor({ path = process.env.STOCKFISH_PATH || "stockfish", threads = Number(process.env.ENGINE_THREADS || 1), hash = 128 } = {}) {
        this.proc = spawn(path, [], { stdio: ["pipe", "pipe", "inherit"] });
        this.rl = createInterface({ input: this.proc.stdout });
        this.waiters = [];
        this.exited = false;
        this.proc.stdin.on("error", () => {});                  // writing to a dead engine must not crash the API
        this.proc.on("exit", (code, sig) => {
            this.exited = true;
            const err = new Error(`stockfish exited unexpectedly (${sig || code})`);
            this.waiters.splice(0).forEach(w => w(null, err));
        });
        this.rl.on("line", line => {
            for (const w of [...this.waiters]) if (w(line)) this.waiters.splice(this.waiters.indexOf(w), 1);
        });
        this.proc.on("error", err => { this.spawnError = err; this.waiters.forEach(w => w(null, err)); });
        this.send(`setoption name Threads value ${threads}`);
        this.send(`setoption name Hash value ${hash}`);
        this.send("setoption name MultiPV value 2");
    }

    send(cmd) { this.proc.stdin.write(cmd + "\n"); }

    waitFor(predicate) {
        return new Promise((resolve, reject) => {
            if (this.spawnError) return reject(this.spawnError);
            if (this.exited) return reject(new Error("stockfish is not running"));
            const timer = setTimeout(() => {
                const i = this.waiters.indexOf(waiter);
                if (i >= 0) this.waiters.splice(i, 1);
                this.proc.kill();
                reject(new Error(`stockfish did not answer within ${WAIT_MS} ms`));
            }, WAIT_MS);
            const waiter = (line, err) => {
                if (err) { clearTimeout(timer); reject(err); return true; }
                if (predicate(line)) { clearTimeout(timer); resolve(line); return true; }
                return false;
            };
            this.waiters.push(waiter);
        });
    }

    async ready() { this.send("ucinewgame"); this.send("isready"); await this.waitFor(l => l === "readyok"); }

    /** Analyse a FEN; returns [{multipv, depth, type, value (side-to-move POV), pv: uci[]}] */
    async analyse(fen, depth) {
        const best = new Map();
        const collect = line => {
            if (!line || !line.startsWith("info") || !line.includes(" pv ")) return false;
            const m = line.match(/depth (\d+).* multipv (\d+) score (cp|mate) (-?\d+).* pv (.+)$/);
            if (!m) return false;
            best.set(Number(m[2]), {
                multipv: Number(m[2]), depth: Number(m[1]),
                type: m[3] === "cp" ? "centipawn" : "mate",
                value: Number(m[4]), pv: m[5].trim().split(" ")
            });
            return false; // keep listening
        };
        this.waiters.push(collect);
        this.send(`position fen ${fen}`);
        this.send(`go depth ${depth}`);
        try {
            await this.waitFor(l => l.startsWith("bestmove"));
        } finally {
            const i = this.waiters.indexOf(collect);
            if (i >= 0) this.waiters.splice(i, 1);
        }
        return [...best.values()].sort((a, b) => a.multipv - b.multipv);
    }

    quit() { try { this.send("quit"); } catch {} this.proc.kill(); }
}
