// Minimal UCI wrapper around a local Stockfish binary.
import { spawn } from "node:child_process";
import { createInterface } from "node:readline";

export class StockfishEngine {
    constructor({ path = process.env.STOCKFISH_PATH || "stockfish",
                  threads = Number(process.env.SF_THREADS || 1), hash = Number(process.env.SF_HASH || 256) } = {}) {
        this.version = "unknown";
        this.proc = spawn(path, [], { stdio: ["pipe", "pipe", "inherit"] });
        this.rl = createInterface({ input: this.proc.stdout });
        this.waiters = [];
        this.rl.on("line", line => {
            for (const w of [...this.waiters]) if (w(line)) this.waiters.splice(this.waiters.indexOf(w), 1);
        });
        this.proc.on("error", err => { this.spawnError = err; this.waiters.forEach(w => w(null, err)); });
        // "id name Stockfish 17.1" arrives after "uci"; keep it for the CSV
        this.waiters.push(line => {
            if (line?.startsWith("id name ")) { this.version = line.slice(8).trim(); return true; }
            return false;
        });
        this.send("uci");
        this.send(`setoption name Threads value ${threads}`);
        this.send(`setoption name Hash value ${hash}`);
        this.send("setoption name MultiPV value 2");
    }

    send(cmd) { this.proc.stdin.write(cmd + "\n"); }

    waitFor(predicate) {
        return new Promise((resolve, reject) => {
            if (this.spawnError) return reject(this.spawnError);
            this.waiters.push((line, err) => {
                if (err) { reject(err); return true; }
                if (predicate(line)) { resolve(line); return true; }
                return false;
            });
        });
    }

    async ready() { this.send("isready"); await this.waitFor(l => l === "readyok"); }

    /** Analyse a FEN; returns [{multipv, depth, type, value (side-to-move POV), pv: uci[]}] */
    async analyse(fen, depth) {
        const best = new Map();
        const collect = line => {
            if (!line.startsWith("info") || !line.includes(" pv ")) return false;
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
        await this.waitFor(l => l.startsWith("bestmove"));
        this.waiters.splice(this.waiters.indexOf(collect), 1);
        return [...best.values()].sort((a, b) => a.multipv - b.multipv);
    }

    quit() { try { this.send("quit"); } catch {} this.proc.kill(); }
}
