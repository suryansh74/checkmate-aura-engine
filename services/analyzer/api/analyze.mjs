// Builds a WintrChess StateTree from a PGN, fills engine lines with local Stockfish,
// then runs WintrChess's own classifier (shared/lib/reporter) so labels match the website.
import { Chess } from "chess.js";
import { getGameAnalysis } from "shared/lib/reporter/report";
import { getNodeChain } from "shared/types/game/position/StateTreeNode";
import { StockfishEngine } from "./engine.mjs";

const SOURCE = "stockfish-17-single.js"; // EngineVersion value; only used for grouping lines

// Friendly names (chess.com-style) for WintrChess classifications
const FRIENDLY = {
    theory: "book", critical: "great", okay: "good", forced: "forced",
    brilliant: "brilliant", best: "best", excellent: "excellent",
    inaccuracy: "inaccuracy", mistake: "mistake", blunder: "blunder", risky: "risky"
};

export function parsePgn(pgn) {
    const chess = new Chess();
    chess.loadPgn(pgn);                       // throws on invalid PGN
    const history = chess.history({ verbose: true });
    if (!history.length) throw new Error("PGN contains no moves");
    return { history, startFen: history[0].before };
}

// uci PV -> [{san, uci}] starting from fen
function pvToMoves(fen, pv) {
    const board = new Chess(fen);
    const out = [];
    for (const uci of pv) {
        try {
            const m = board.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] });
            out.push({ san: m.san, uci: m.lan });
        } catch { break; }
    }
    return out;
}

function engineLinesFor(fen, infos) {
    const board = new Chess(fen);
    const sign = board.turn() === "w" ? 1 : -1; // UCI is side-to-move POV; WintrChess is White POV
    if (board.isGameOver()) {
        return [{
            evaluation: board.isCheckmate()
                ? { type: "mate", value: 0 }
                : { type: "centipawn", value: 0 },
            source: SOURCE, depth: 99, index: 1, moves: []
        }];
    }
    return infos.map(i => ({
        evaluation: { type: i.type, value: i.value * sign },
        source: SOURCE, depth: i.depth, index: i.multipv,
        moves: pvToMoves(fen, i.pv)
    }));
}

export async function analyzePgn(pgn, { depth = Number(process.env.DEFAULT_DEPTH || 14), onProgress } = {}) {
    const { history, startFen } = parsePgn(pgn);

    // Build mainline state tree
    const root = {
        id: "0", mainline: true, children: [],
        state: { fen: startFen, engineLines: [] }
    };
    let parent = root;
    history.forEach((m, i) => {
        const node = {
            id: String(i + 1), mainline: true, parent, children: [],
            state: {
                fen: m.after, engineLines: [],
                move: { san: m.san, uci: m.lan },
                moveColour: m.color === "w" ? "white" : "black"
            }
        };
        parent.children.push(node);
        parent = node;
    });

    // Evaluate every position with Stockfish (MultiPV 2)
    const engine = new StockfishEngine();
    let engineVersion = "unknown";
    try {
        await engine.ready();
        engineVersion = engine.version;
        if (!engineVersion.startsWith("Stockfish 17")) console.warn(`[analyzer] expected Stockfish 17.1, got ${engineVersion}`);
        const nodes = getNodeChain(root);
        for (let i = 0; i < nodes.length; i++) {
            const n = nodes[i];
            const board = new Chess(n.state.fen);
            const infos = board.isGameOver() ? [] : await engine.analyse(n.state.fen, depth);
            n.state.engineLines = engineLinesFor(n.state.fen, infos);
            onProgress?.(i + 1, nodes.length);
        }
    } finally {
        engine.quit();
    }

    // Real WintrChess classification
    getGameAnalysis(root, { includeBrilliant: true, includeCritical: true, includeTheory: true });

    const nodes = getNodeChain(root).slice(1);
    const rows = nodes.map((node, idx) => {
        const prev = node.parent;
        const top = prev.state.engineLines.sort((a, b) => a.index - b.index)[0];
        const ev = node.state.engineLines[0]?.evaluation;
        const raw = node.state.classification ?? "";
        return {
            ply: idx + 1,
            move_number: Math.floor(idx / 2) + 1 + (idx % 2 === 0 ? "." : "..."),
            side: node.state.moveColour,
            san: node.state.move.san,
            uci: node.state.move.uci,
            classification: FRIENDLY[raw] ?? raw,
            wintrchess_label: raw,
            eval: ev ? (ev.type === "mate" ? `#${ev.value}` : (ev.value / 100).toFixed(2)) : "",
            best_move: top?.moves[0]?.san ?? "",
            move_accuracy: node.state.accuracy != null ? node.state.accuracy.toFixed(1) : "",
            opening: node.state.opening ?? "",
            fen: node.state.fen,
            engine_version: engineVersion
        };
    });

    // Game-level accuracies (simple average of per-move accuracy when present)
    const whiteAcc = rows.filter(r => r.side === "white" && r.move_accuracy).map(r => parseFloat(r.move_accuracy));
    const blackAcc = rows.filter(r => r.side === "black" && r.move_accuracy).map(r => parseFloat(r.move_accuracy));
    const allAcc = [...whiteAcc, ...blackAcc];
    const avg = arr => arr.length ? (arr.reduce((a, b) => a + b, 0) / arr.length).toFixed(1) : "";

    const white_accuracy = avg(whiteAcc);
    const black_accuracy = avg(blackAcc);
    const overall_accuracy = avg(allAcc);

    // Attach game-level numbers to every row so the CSV consumer can read them easily
    return rows.map(r => ({
        ...r,
        white_accuracy,
        black_accuracy,
        overall_accuracy
    }));
}

export function toCsv(rows) {
    if (!rows.length) return "";
    const esc = v => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const headers = Object.keys(rows[0]);
    return [headers.join(","), ...rows.map(r => headers.map(h => esc(r[h])).join(","))].join("\n") + "\n";
}
