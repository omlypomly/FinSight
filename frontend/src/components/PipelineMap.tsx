import { EDGES, NODES, edgeLit, lineage, type NodeId } from "../lib/lab";

// The map is drawn in a 1000 x 380 box; HTML nodes sit on top at the same percentages.
const W = 1000;
const H = 380;
const NODE_W = 168;
const NODE_H = 54;
const x = (col: number) => 12 + col * 204;
const y = (row: number) => 22 + row * 92;
const byId = new Map(NODES.map((n) => [n.id, n]));

function path(a: NodeId, b: NodeId): string {
  const from = byId.get(a)!;
  const to = byId.get(b)!;
  const x1 = x(from.col) + NODE_W;
  const y1 = y(from.row) + NODE_H / 2;
  const x2 = x(to.col);
  const y2 = y(to.row) + NODE_H / 2;
  const mid = (x1 + x2) / 2;
  return `M${x1},${y1} C${mid},${y1} ${mid},${y2} ${x2},${y2}`;
}

interface Props {
  selected: NodeId;
  hovered: NodeId | null;
  onSelect: (id: NodeId) => void;
  onHover: (id: NodeId | null) => void;
}

/** Every AI component in FinSight and how data flows between them. Click a node for its numbers. */
export function PipelineMap({ selected, hovered, onSelect, onHover }: Props) {
  const focus = hovered ?? selected;
  const on = lineage(focus);
  return (
    <div className="pipe-scroll">
      <div className="pipe" style={{ aspectRatio: `${W} / ${H}` }}>
        <svg viewBox={`0 0 ${W} ${H}`} className="pipe-edges" aria-hidden>
          <defs>
            <linearGradient id="pipe-glow" x1="0" x2="1">
              <stop offset="0" stopColor="#1f5cff" />
              <stop offset="0.5" stopColor="#b026ff" />
              <stop offset="1" stopColor="#ff2d8a" />
            </linearGradient>
          </defs>
          {EDGES.map((e) => {
            const lit = edgeLit(e, focus);
            return (
              <g key={e.join(">")} className={lit ? "edge edge--lit" : "edge"}>
                <path d={path(...e)} className="edge-base" />
                {lit && <path d={path(...e)} className="edge-flow" />}
              </g>
            );
          })}
        </svg>
        {NODES.map((n) => (
          <button
            key={n.id}
            type="button"
            className={[
              "pipe-node",
              `pipe-node--${n.kind}`,
              n.id === selected ? "pipe-node--selected" : "",
              on.has(n.id) ? "" : "pipe-node--dim",
            ].join(" ")}
            style={{
              left: `${(x(n.col) / W) * 100}%`,
              top: `${(y(n.row) / H) * 100}%`,
              width: `${(NODE_W / W) * 100}%`,
              height: `${(NODE_H / H) * 100}%`,
            }}
            aria-pressed={n.id === selected}
            onClick={() => onSelect(n.id)}
            onMouseEnter={() => onHover(n.id)}
            onMouseLeave={() => onHover(null)}
            onFocus={() => onHover(n.id)}
            onBlur={() => onHover(null)}
          >
            <span className="pipe-label">{n.label}</span>
            <span className="pipe-sub">{n.sub}</span>
          </button>
        ))}
      </div>
    </div>
  );
}
