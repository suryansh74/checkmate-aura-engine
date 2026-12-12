import express from "express";
import { analyzePgn, toCsv } from "./analyze.mjs";

const app = express();
app.use(express.json({ limit: "2mb" }));
app.use(express.text({ type: ["text/plain", "application/x-chess-pgn"], limit: "2mb" }));

// Simple concurrency limiter (each request spawns its own Stockfish process)
const MAX_CONCURRENT = Number(process.env.MAX_CONCURRENT || 8);
let running = 0;

app.post("/analyze", async (req, res) => {
    // Accept JSON {"pgn": "...", "depth": 14} or a raw PGN text body
    const pgn = typeof req.body === "string" ? req.body : req.body?.pgn;
    if (!pgn || !pgn.trim()) return res.status(400).type("text/plain").send("Missing pgn");

    const rawDepth = Number(req.body?.depth ?? req.query.depth ?? 14);
    const depth = Number.isFinite(rawDepth) ? Math.min(Math.max(Math.round(rawDepth), 6), 22) : 14;

    if (running >= MAX_CONCURRENT) return res.status(429).type("text/plain").send("Analyzer busy, retry shortly");
    running++;
    try {
        const rows = await analyzePgn(pgn, { depth });
        if (req.query.format === "json") return res.json({ moves: rows, total: rows.length });
        res.setHeader("Content-Type", "text/csv; charset=utf-8");
        res.setHeader("Content-Disposition", 'attachment; filename="analysis.csv"');
        res.send(toCsv(rows));
    } catch (err) {
        const msg = String(err?.message || err);
        const bad = /pgn|move|illegal|invalid/i.test(msg);
        res.status(bad ? 400 : 500).type("text/plain").send(bad ? `Invalid PGN: ${msg}` : `Analysis failed: ${msg}`);
    } finally {
        running--;
    }
});

app.get("/health", (_req, res) => res.json({ status: "ok" }));

const PORT = process.env.PORT || 3001;
app.listen(PORT, () => console.log(`Analyzer API listening on ${PORT}`));
