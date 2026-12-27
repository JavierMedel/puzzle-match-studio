import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Puzzle,
  Layers3,
  ScanLine,
  Check,
  Plus,
  Minus,
  ChevronDown,
  ChevronRight,
  FolderOpen,
  SlidersHorizontal,
  Upload,
  Camera,
  Crop,
  Maximize,
  Focus,
  MousePointer2,
  Hand,
  Image as Picture,
  CheckCheck,
  Flag,
  Grid2X2,
  X,
  MapPin,
  RotateCcw,
  Save,
  LoaderCircle,
  PanelRight,
  MountainSnow,
  GalleryHorizontalEnd,
  BoxSelect,
  LocateFixed,
} from "lucide-react";
import "./style.css";

type Match = {
  x: number;
  y: number;
  angle: number;
  scale: number;
  score: number;
  contour: number[][];
};
type Piece = {
  id: number;
  image: string;
  status: string;
  candidates: Match[];
  selected: number;
  color: string;
  texture: string;
  edge: boolean;
  warning: boolean;
  photo: string;
  box: number[];
};
type Project = {
  id: string;
  name: string;
  count: number;
  width: number;
  height: number;
  reference: string;
  original: string;
  corners: number[][];
  size: number[];
  pieces: Piece[];
  photos: { id: string; image: string; pending_match?: boolean; expected_count?: number | null }[];
  board?: string;
  filled?: string;
  job: {
    active: boolean;
    message: string;
    error?: boolean;
    done: number;
    total: number;
  };
};
const num = (n: number) => n.toLocaleString(),
  tag = (n: number) => String(n).padStart(3, "0");
async function api(path: string, options?: RequestInit) {
  const r = await fetch("/api/projects" + path, options);
  if (!r.ok) {
    const d = await r.json().catch(() => ({}));
    throw Object.assign(Error(
      typeof d.detail === "string"
        ? d.detail
        : Array.isArray(d.detail)
          ? d.detail.map((issue: {loc: (string | number)[]; msg: string}) => {
              const field = String(issue.loc.at(-1));
              const labels: Record<string, string> = {count: "Piece count", name: "Project name", width: "Width", height: "Height", file: "Reference artwork"};
              return (labels[field] || field) + " — " + issue.msg;
            }).join(". ")
          : "Request failed (HTTP " + r.status + ").",
    ), { status: r.status });
  }
  return r.json();
}
function App() {
  const [segmentationMethod, setSegmentationMethod] = useState("opencv");
  const [connectionError, setConnectionError] = useState("");
  const [inspectCanvas, setInspectCanvas] = useState(false);
  const [outlineWidth, setOutlineWidth] = useState(() => {
    const saved = Number(localStorage.getItem("piecework-outline"));
    return saved >= 0.5 && saved <= 10 ? saved : 3.5;
  });
  const canvasSvg = useRef<SVGSVGElement>(null);
  const zoomLevels = [0.5, 0.75, 1, 1.25, 1.5, 2, 3, 4, 6, 8, 12, 16, 24, 32];
  const [createError, setCreateError] = useState("");
  const [list, setList] = useState<{ id: string; name: string }[]>([]),
    [pid, setPid] = useState(""),
    [p, setP] = useState<Project>(),
    [id, setId] = useState(0),
    [modal, setModal] = useState(""),
    [error, err] = useState(""),
    [busy, setBusy] = useState(false),
    [filter, F] = useState(false),
    [status, S] = useState("All"),
    [color, C] = useState("All"),
    [texture, T] = useState("All"),
    [edge, E] = useState(false),
    [region, R] = useState("All"),
    [layer, L] = useState("Artwork"),
    [overlay, O] = useState(true),
    [zoom, Z] = useState(1),
    [pan, P] = useState([0, 0]),
    [hand, H] = useState(false),
    [wide, W] = useState(false),
    [manual, A] = useState(false),
    [pos, U] = useState([0, 0, 0]);
  const upload = useRef<HTMLInputElement>(null),
    camera = useRef<HTMLInputElement>(null),
    board = useRef<HTMLInputElement>(null),
    drag = useRef<number[] | null>(null);
  async function projects() {
    const rows = await api("");
    setList(rows);
    return rows;
  }
  useEffect(() => {
    projects()
      .then((rows) =>
        setPid(
          localStorage.getItem("piecework-project") &&
            rows.some(
              (v: { id: string }) =>
                v.id === localStorage.getItem("piecework-project"),
            )
            ? localStorage.getItem("piecework-project")!
            : rows[0]?.id,
        ),
      )
      .catch((e) => err(e.message));
  }, []);
  useEffect(() => {
    if (!pid) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    localStorage.setItem("piecework-project", pid);
    setP(undefined);
    setId(0);
    Z(1);
    P([0, 0]);
    L("Artwork");
    async function poll() {
      try {
        const d = await api("/" + pid);
        if (active) {
          setP(d);
          setConnectionError("");
        }
      } catch (e) {
        if (active) setConnectionError(e instanceof TypeError
          ? "Connection to Piecework Studio lost. Reconnecting…"
          : (e as Error).message);
      }
      if (active) timer = setTimeout(poll, 1250);
    }
    poll();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [pid]);
  const [minimumSimilarity, setMinimumSimilarity] = useState(0.47);
  const q = p?.pieces.find((v) => v.id === id) || p?.pieces[0];
  const candidateFor = (piece: Piece) =>
    piece.candidates[piece.status === "confirmed" ? piece.selected : 0];
  const hasViableMatch = (piece: Piece) => {
    const candidate = candidateFor(piece);
    return piece.status === "confirmed" || candidate?.score >= minimumSimilarity;
  };
  const idx = q?.status === "confirmed" ? q.selected : 0;
  const c = q?.candidates[idx];
  useEffect(() => {
    A(false);
  }, [q?.id, q?.selected, pid]);
  useEffect(() => {
    if (c) U([Math.round(c.x), Math.round(c.y), Math.round(c.angle)]);
  }, [q?.id, idx, c?.x, c?.y, c?.angle]);
  async function act(fn: () => Promise<unknown>) {
    setBusy(true);
    err("");
    try {
      await fn();
      if (pid) setP(await api("/" + pid));
    } catch (e) {
      err((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function push(file: File | undefined, route: string) {
    if (!file) return;
    const data = new FormData();
    data.append("file", file);
    await act(() =>
      api("/" + pid + "/" + route, { method: "POST", body: data }),
    );
  }
  const blocked = busy || p?.job.active;
  const awaitingMatch = p?.photos.some(photo => photo.pending_match);
  function matchPieces() {
    return act(() => api("/" + pid + "/source/match", { method: "POST" }));
  }

  function zoomCanvas(next: number, focusPiece = false, location?: Match, pointer?: DOMPoint) {
    const svg = canvasSvg.current;
    const matrix = svg?.getScreenCTM();
    const bounds = svg?.parentElement?.getBoundingClientRect();
    if (!bounds) return;
    const ratio = next / zoom;
    const center = [bounds.left + bounds.width / 2, bounds.top + bounds.height / 2];
    const target = matrix && location ? new DOMPoint(location.x, location.y).matrixTransform(matrix) : matrix && focusPiece && c
      ? new DOMPoint(manual ? pos[0] : c.x, manual ? pos[1] : c.y).matrixTransform(matrix)
      : pointer ?? new DOMPoint(...center);
    const anchor = pointer ?? new DOMPoint(...center);
    P([anchor.x - center[0] + (pan[0] + center[0] - target.x) * ratio,
       anchor.y - center[1] + (pan[1] + center[1] - target.y) * ratio]);
    Z(next);
  }
  useEffect(() => {
    const canvas = canvasSvg.current?.parentElement;
    if (!canvas) return;
    function onWheel(event: WheelEvent) {
      if (!event.deltaY) return;
      event.preventDefault();
      const next = Math.min(32, Math.max(0.5, zoom * (event.deltaY < 0 ? 1.15 : 1 / 1.15)));
      zoomCanvas(next, false, undefined, new DOMPoint(event.clientX, event.clientY));
    }
    canvas.addEventListener("wheel", onWheel, { passive: false });
    return () => canvas.removeEventListener("wheel", onWheel);
  }, [p?.id, zoom, pan]);
  useEffect(() => {
    if (wide && inspectCanvas && c) zoomCanvas(Math.max(zoom, 4), true);
  }, [wide, inspectCanvas]);
  const confirmed =
    p?.pieces.filter((v) => v.status === "confirmed").length || 0;
  const percent = p ? (100 * confirmed) / p.count : 0;
  const visible =
    p?.pieces.filter((v) => {
      const m = candidateFor(v);
      return (
        (status === "All" || v.status === status) &&
        (color === "All" || v.color === color) &&
        (texture === "All" || texture === v.texture) &&
        (!edge || v.edge) &&
        (region === "All" ||
          (m &&
            (region === "Left" ? m.x < p.size[0] / 2 : m.x >= p.size[0] / 2)))
      );
    }) || [];
  const decision = (action: string) =>
    act(async () => {
      await api("/" + pid + "/pieces/" + q!.id, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          action,
          index: idx,
          ...(manual ? { x: pos[0], y: pos[1], angle: pos[2] } : {}),
        }),
      });
      A(false);
    });
  return (
    <>
      <header>
        <div className="headin">
          <a className="brand" href="./">
            <span>
              <Puzzle size={23} />
            </span>
            Piecework
          </a>
          <div className="navline" />
          <button
            className="nav active"
            onClick={() => window.scrollTo({ top: 0, behavior: "smooth" })}
          >
            <Grid2X2 /> Workspace
          </button>
          <button className="nav" onClick={() => setModal("projects")}>
            <FolderOpen /> Projects
          </button>
          <div className="spacer" />
          <span className="local">
            <i /> Local studio
          </span>
        </div>
      </header>
      <main>
        {connectionError && <div className="alert" role="status">{connectionError}</div>}
        {(error || p?.job.error) && (
          <div role="alert" className="alert">
            {error || p?.job.message}
            <button onClick={() => err("")}>
              <X />
            </button>
          </div>
        )}
        <div className="crumb">
          <FolderOpen size={14} /> My projects <ChevronRight size={13} />{" "}
          <b>{p?.name || "Workspace"}</b>
        </div>
        <section className="intro">
          <div>
            <h1>{p?.name || "Opening workspace"}</h1>
            <p>
              <Puzzle size={15} />
              {p ? num(p.count) : "—"} pieces <i /> <BoxSelect size={15} />
              {p?.width} × {p?.height} cm
            </p>
          </div>
          <div className="actions">
            <button
              className="btn"
              onClick={() => setModal("settings")}
              disabled={!p}
            >
              <SlidersHorizontal /> Project tools
            </button>
            <button
              className="btn primary"
              onClick={() => setModal("add")}
              disabled={!p || blocked}
            >
              <Plus /> Add pieces
            </button>
          </div>
        </section>
        <div className="stats">
          {[
            [Puzzle, "Total pieces", p?.count],
            [ScanLine, "Detected", p?.pieces.length],
            [CheckCheck, "Confirmed", confirmed],
            [Layers3, "Remaining", Math.max(0, (p?.count || 0) - confirmed)],
          ].map(([Icon, label, n], i) => {
            const I = Icon as typeof Puzzle;
            return (
              <div className="metric" key={i}>
                <span className={"statIcon s" + i}>
                  <I size={20} />
                </span>
                <div>
                  <small>{String(label)}</small>
                  <strong>{num(Number(n || 0))}</strong>
                </div>
              </div>
            );
          })}
          <div className="progress">
            <div>
              <small>Completion</small>
              <b>{percent.toFixed(percent > 0 && percent < 1 ? 1 : 0)}%</b>
            </div>
            <progress max="100" value={percent} />
          </div>
        </div>
        {p && (
          <>
            {(busy || p.job.active) && (
              <div className="processing-progress" role="status">
                <span>{p.job.active ? p.job.message : "Processing request"}</span>
                <progress aria-label="Project processing progress"
                  max={p.job.active && p.job.total > 0 ? p.job.total : 1}
                  value={p.job.active && p.job.total > 0 ? p.job.done : undefined} />
              </div>
            )}
            <div className={"workspace " + (wide ? "expanded" : "") + (wide && inspectCanvas ? " inspecting" : "")}>
              <section className="card reference">
                <div className="cardhead">
                  <h2>
                    <MountainSnow /> Reference canvas
                  </h2>
                  <button className="btn inspect-toggle" disabled={!c} onClick={() => {
                    setInspectCanvas(true); W(true); O(true);
                  }}><LocateFixed/> Inspect match</button>
                  <button
                    className="icon"
                    title={wide ? "Close expanded canvas" : "Expand canvas"}
                    onClick={() => {setInspectCanvas(false); W(!wide);}}
                  >
                    {wide ? <X /> : <Maximize />}
                  </button>
                </div>
                <div className="canvasbar">
                  <div className="segment">
                    {[
                      "Artwork",
                      "Pieces",
                      ...(p.board ? ["Board", "Unfilled"] : []),
                    ].map((v) => (
                      <button
                        className={layer === v ? "on" : ""}
                        key={v}
                        onClick={() => L(v)}
                      >
                        {v === "Artwork" ? (
                          <Picture />
                        ) : v === "Pieces" ? (
                          <Puzzle />
                        ) : (
                          <Layers3 />
                        )}
                        {v}
                      </button>
                    ))}
                  </div>
                  <button
                    className={"overlay " + (overlay ? "yes" : "")}
                    onClick={() => O(!overlay)}
                  >
                    <span /> Overlays
                  </button>
                </div>
                <label className="outline-adjust">Outline thickness
                  <input type="range" min="0.5" max="10" step="0.5" value={outlineWidth} onChange={event => {
                    const width = Number(event.target.value); setOutlineWidth(width);
                    localStorage.setItem("piecework-outline", String(width));
                  }}/>
                  <output>{outlineWidth} px</output>
                </label>
                <div
                  className={"canvas " + (hand ? "grab" : "")}
                  onPointerDown={(e) => {
                    if (hand) {
                      drag.current = [e.clientX - pan[0], e.clientY - pan[1]];
                      e.currentTarget.setPointerCapture(e.pointerId);
                    }
                  }}
                  onPointerMove={(e) => {
                    if (drag.current)
                      P([
                        e.clientX - drag.current[0],
                        e.clientY - drag.current[1],
                      ]);
                  }}
                  onPointerUp={() => (drag.current = null)}
                  onPointerCancel={() => (drag.current = null)}
                >
                  <svg
                    ref={canvasSvg}
                    onClick={(e) => {
                      if (!manual || hand) return;
                      const el = e.currentTarget;
                      const m = el.getScreenCTM();
                      if (!m) return;
                      const pt = new DOMPoint(
                        e.clientX,
                        e.clientY,
                      ).matrixTransform(m.inverse());
                      U([
                        Math.round(Math.max(0, Math.min(p.size[0] - 1, pt.x))),
                        Math.round(Math.max(0, Math.min(p.size[1] - 1, pt.y))),
                        pos[2],
                      ]);
                    }}
                    aria-label="Puzzle reference and candidate outlines"
                    viewBox={"0 0 " + p.size.join(" ")}
                    style={{
                      transform:
                        "translate(" +
                        pan[0] +
                        "px," +
                        pan[1] +
                        "px) scale(" +
                        zoom +
                        ")",
                    }}
                  >
                    <image
                      href={layer === "Board" ? p.board : p.reference}
                      width={p.size[0]}
                      height={p.size[1]}
                      opacity={layer === "Pieces" ? 0.15 : 1}
                    />
                    {layer === "Unfilled" && (
                      <image
                        href={p.filled}
                        width={p.size[0]}
                        height={p.size[1]}
                        style={{
                          mixBlendMode: "multiply",
                          filter: "invert(1)",
                        }}
                        opacity=".60"
                      />
                    )}
                    {p.pieces.filter(v => v.id !== q?.id).concat(q ? [q] : []).map((v) => {
                      const m = v.id === q?.id ? c : hasViableMatch(v) ? candidateFor(v) : undefined;
                      if (!m) return null;
                      const selected = v.id === q?.id;
                      const anchor = m.contour
                        .map((pt) => pt.join(","))
                        .join(" ");
                      return (
                        <g
                          key={v.id}
                          onClick={() => {
                            if (!hand) setId(v.id);
                          }}
                        >
                          {layer === "Pieces" && (
                            <PieceOverlay piece={v} match={m} />
                          )}
                          {overlay &&
                            (selected || v.status === "confirmed") && (
                              <>
                                <g
                                  transform={
                                    selected && manual
                                      ? "translate(" +
                                        (pos[0] - m.x) +
                                        " " +
                                        (pos[1] - m.y) +
                                        ") rotate(" +
                                        (m.angle - pos[2]) +
                                        " " +
                                        m.x +
                                        " " +
                                        m.y +
                                        ")"
                                      : undefined
                                  }
                                >
                                  {selected && <polygon points={anchor} fill="none" stroke="#192d27" strokeWidth={outlineWidth * 1.7} strokeLinejoin="round" vectorEffect="non-scaling-stroke" />}
                                  <polygon points={anchor} stroke={selected ? "#ffe347" : "#a4ffce"} fill={selected ? "#ffe34740" : "#88efac40"} strokeWidth={selected ? outlineWidth : 2} strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
                                </g>
                                <g
                                  transform={
                                    "translate(" +
                                    m.x +
                                    "," +
                                    (Math.min(...m.contour.map((z) => z[1])) -
                                      8) +
                                    ")"
                                  }
                                >
                                  <rect
                                    x="-29"
                                    y="-23"
                                    width="58"
                                    height="23"
                                    rx="6"
                                    fill="#204e40"
                                  />
                                  <text
                                    textAnchor="middle"
                                    y="-6"
                                    fontSize="15"
                                    fontWeight="bold"
                                    fill="white"
                                  >
                                    #{tag(v.id)}
                                  </text>
                                </g>
                              </>
                            )}
                        </g>
                      );
                    })}
                  </svg>
                  <div className="canvasTools">
                    <button
                      title="Select piece"
                      className={!hand ? "chosen" : ""}
                      onClick={() => H(false)}
                    >
                      <MousePointer2 />
                    </button>
                    <button
                      title="Pan"
                      className={hand ? "chosen" : ""}
                      onClick={() => H(true)}
                    >
                      <Hand />
                    </button>
                    <em />
                    <button
                      title="Zoom out"
                      disabled={zoom <= zoomLevels[0]}
                      onClick={() => zoomCanvas(zoomLevels.filter(level => level < zoom).pop() ?? zoomLevels[0])}
                    >
                      <Minus />
                    </button>
                    <b>{Math.round(zoom * 100)}%</b>
                    <button
                      title="Zoom in"
                      disabled={zoom >= 32}
                      onClick={() => zoomCanvas(zoomLevels.find(level => level > zoom) ?? 32, !!c && !hand)}
                    >
                      <Plus />
                    </button>
                    <em />
                    <button title="Zoom to selected piece" disabled={!c} onClick={() => { O(true); zoomCanvas(Math.max(6, zoom), true); }}>
                      <LocateFixed />
                    </button>
                    <button
                      title="Fit artwork"
                      onClick={() => {
                        Z(1);
                        P([0, 0]);
                      }}
                    >
                      <Focus />
                    </button>
                  </div>
                </div>
                <div className="canvasfoot">
                  <label className="canvas-zoom">
                    Zoom
                    <input
                      type="range"
                      min={0}
                      max={zoomLevels.length - 1}
                      step={1}
                      value={zoomLevels.reduce((nearest, level, index) =>
                        Math.abs(level - zoom) < Math.abs(zoomLevels[nearest] - zoom) ? index : nearest, 0)}
                      onChange={event => zoomCanvas(zoomLevels[Number(event.target.value)], !!c && !hand)}
                      aria-valuetext={Math.round(zoom * 100) + "%"}
                    />
                  </label>
                  <span>
                    <i className="dot amber" /> Selected piece
                  </span>
                  <span>
                    <i className="dot green" /> Confirmed
                  </span>
                  <small>{p.size.join(" × ")} px</small>
                </div>
              </section>
              <InputCanvas key={p.photos[0]?.id ?? p.id} project={p} piece={q} blocked={!!blocked}
                method={segmentationMethod} onMethodChange={setSegmentationMethod}
                onCrop={(photo, box) => act(async () => {
                  try {
                    await api("/" + pid + "/source/crop", {
                      method: "PUT", headers: { "Content-Type": "application/json" },
                      body: JSON.stringify({ photo_id: photo.id, ...box }),
                    });
                  } catch (error) {
                    if (!(error instanceof Error) || !("status" in error) || error.status !== 405) throw error;
                    const project: Project = await api("/" + pid);
                    if (project.photos[0]?.id !== photo.id) throw Error("The source image has changed. Select the crop again.");
                    const data = new FormData();
                    data.append("file", await cropSourceImage(photo.image, box), "cropped-source.png");
                    await api("/" + pid + "/photos", { method: "POST", body: data });
                  }
                })}
                onSegment={expectedCount => {
                  const data = new FormData();
                  data.append("method", segmentationMethod);
                  if (expectedCount) data.append("expected_count", expectedCount);
                  return act(() => api("/" + pid + "/source/segment", { method: "POST", body: data }));
                }}
                onMatch={matchPieces}
                onUpload={() => upload.current?.click()}
                onCamera={() => camera.current?.click()} onSelect={v => {
                setId(v.id); O(true);
                const match = candidateFor(v);
                if (match && zoom > 1) zoomCanvas(zoom, true, match);
              }} />

            <section className="card inspector">
              <div className="cardhead">
                <h2>
                  <LocateFixed /> Match inspector
                </h2>
                {q && <span className="pill">Piece {tag(q.id)}</span>}
              </div>
              <label className="outline-adjust pt-3">
                Minimum similarity
                <input type="range" min="-0.5" max="1" step="0.01"
                  value={minimumSimilarity}
                  onChange={event => setMinimumSimilarity(Number(event.target.value))} />
                <output>{minimumSimilarity.toFixed(2)}</output>
              </label>
              {q && c ? (
                <div className="inspectbody">
                  <div className="pair">
                    <figure>
                      <div className="checker">
                        <img
                          src={q.image}
                          style={{ transform: "rotate(" + -pos[2] + "deg)" }}
                        />
                      </div>
                      <figcaption>Extracted piece</figcaption>
                    </figure>
                    <MatchBlend project={p} piece={q} candidate={c}
                      placement={manual ? { ...c, x: pos[0], y: pos[1], angle: pos[2] } : c}
                      outlineWidth={outlineWidth} />
                  </div>
                  <div className="ranking">
                    <h3>{q.status === "confirmed" ? "Confirmed placement" : "Candidate #1"}</h3>
                    <small>Similarity {c.score.toFixed(2)}</small>
                    {q.warning && (
                      <p className="warn">
                        Possible overlap. Review the photo mask.
                      </p>
                    )}
                  </div>
                  <div className="decide">
                    <span>
                      <MapPin />
                      {Math.round(c.x)}, {Math.round(c.y)} px <RotateCcw />
                      {Math.round(c.angle)}°
                    </span>
                    <div>
                      <button
                        className="btn primary"
                        disabled={blocked}
                        onClick={() => decision("confirm")}
                      >
                        <Check /> Confirm
                      </button>
                      <button
                        className="btn"
                        disabled={blocked}
                        onClick={() => decision("reject")}
                      >
                        Reject
                      </button>
                    </div>
                    <button className="textbtn" onClick={() => A(!manual)}>
                      Adjust placement
                    </button>
                  </div>
                  {manual && (
                    <div className="adjust">
                      {["X (px)", "Y (px)", "Rotation (°)"].map((v, i) => (
                        <label key={v}>
                          {v}
                          <input
                            type="number"
                            value={pos[i]}
                            onChange={(e) =>
                              U(
                                pos.map((a, j) =>
                                  i === j ? Number(e.target.value) : a,
                                ),
                              )
                            }
                          />
                        </label>
                      ))}
                    </div>
                  )}
                </div>
              ) : (
                <p className="empty">
                  {awaitingMatch ? "Segmentation is ready for review. Match the pieces to find candidate locations." : q ? "This piece has no candidate." : "Select a piece to inspect its placement."}
                  {awaitingMatch && (
                    <button className="btn primary ml-3" disabled={blocked || !p.pieces.length} onClick={matchPieces}>
                      Match pieces
                    </button>
                  )}
                </p>
              )}
            </section>
            </div>
              <section className="card tray">
                <div className="cardhead">
                  <h2>
                    <Puzzle /> Piece tray <sup>{p.pieces.length}</sup>
                  </h2>
                  <button className="icon ml-auto" title="View full piece" disabled={!q} onClick={() => setModal("piece")}>
                    <Maximize />
                  </button>
                  <button
                    className={"icon " + (filter ? "chosen" : "")}
                    title="Filter pieces"
                    onClick={() => F(!filter)}
                  >
                    <SlidersHorizontal />
                  </button>
                </div>
                <div className="traybar">
                  <label>
                    Status{" "}
                    <select value={status} onChange={(e) => S(e.target.value)}>
                      {[
                        "All",
                        "matched",
                        "uncertain",
                        "unmatched",
                        "confirmed",
                      ].map((v) => (
                        <option key={v} value={v}>
                          {v === "All" ? "All pieces" : v}
                        </option>
                      ))}
                    </select>
                  </label>
                  <span>{visible.length} pieces</span>
                </div>
                {filter && (
                  <div className="filters">
                    {[
                      [
                        color,
                        C,
                        ["All", ...new Set(p.pieces.map((v) => v.color))],
                        "Color",
                      ],
                      [texture, T, ["All", "Smooth", "Detailed"], "Texture"],
                      [region, R, ["All", "Left", "Right"], "Region"],
                    ].map(([v, f, opts, label]) => (
                      <label key={String(label)}>
                        {String(label)}{" "}
                        <select
                          value={String(v)}
                          onChange={(e) => (f as typeof C)(e.target.value)}
                        >
                          {(opts as string[]).map((o) => (
                            <option key={o}>{o}</option>
                          ))}
                        </select>
                      </label>
                    ))}
                    <label>
                      <input
                        type="checkbox"
                        checked={edge}
                        onChange={(e) => E(e.target.checked)}
                      />{" "}
                      Edge pieces
                    </label>
                  </div>
                )}
                <div className="tiles">
                  {visible.map((v) => {
                    const inspecting = q?.id === v.id;
                    const candidate = inspecting ? c : hasViableMatch(v) ? candidateFor(v) : undefined;
                    return (
                    <button
                      className={"tile " + (q?.id === v.id ? "sel" : "")}
                      key={v.id}
                      aria-pressed={inspecting}
                      onClick={() => {
                        setId(v.id);
                        if (candidate) {
                          L("Artwork"); O(true);
                          if (zoom > 1) zoomCanvas(zoom, true, candidate);
                          else { Z(1); P([0, 0]); }
                        }
                      }}
                    >
                      <div className="checker">
                        {candidate ? <ReferenceThumbnail project={p} candidate={candidate} selected={inspecting} /> :
                          <img src={v.image} alt={"Piece " + tag(v.id)} />}
                        {q?.id === v.id && (
                          <span>
                            <Check size={12} />
                          </span>
                        )}
                      </div>
                      <b>
                        Piece {tag(v.id)}
                        <span className="tileScore" title="Match similarity">
                          {candidate?.score.toFixed(2)}
                        </span>
                      </b>
                      <small className={v.status}>
                        <i />
                        {v.status}
                      </small>
                    </button>
                  );})}
                </div>
                {!visible.length && !p.job.active && (
                  <p className="empty">
                    {p.pieces.length
                      ? "No pieces match these filters."
                      : "Add a photograph to detect pieces."}
                  </p>
                )}
                <button
                  className="trayadd"
                  disabled={blocked}
                  onClick={() => setModal("add")}
                >
                  <Plus /> Add piece photo
                </button>
              </section>
            <footer>
              <Save /> Saved locally <span>Piecework Studio</span>
            </footer>
          </>
        )}
      </main>
      <input
        hidden
        type="file"
        accept="image/*"
        ref={upload}
        onChange={(e) => {
          push(e.target.files?.[0], "photos");
          e.target.value = "";
        }}
      />
      <input
        hidden
        type="file"
        accept="image/*"
        capture="environment"
        ref={camera}
        onChange={(e) => {
          push(e.target.files?.[0], "photos");
          e.target.value = "";
        }}
      />
      <input
        hidden
        type="file"
        accept="image/*"
        ref={board}
        onChange={(e) => {
          push(e.target.files?.[0], "board");
          e.target.value = "";
        }}
      />
      {modal && (
        <div className="back" onClick={() => setModal("")}>
          <section
            role="dialog"
            aria-modal="true"
            className="dialog"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="cardhead">
              <h2>
                {
                  {
                    projects: "My projects",
                    new: "Create project",
                    settings: "Project tools",
                    add: "Add loose pieces",
                    corners: "Adjust reference corners",
                    mask: "Correct photo mask",
                    piece: q ? "Piece " + tag(q.id) : "Piece preview",
                  }[modal]
                }
              </h2>
              <button
                className="icon"
                aria-label="Close dialog"
                onClick={() => setModal("")}
              >
                <X />
              </button>
            </div>
            <div className="dialogbody">
              {modal === "piece" && q && (
                <div className="checker piece-preview">
                  <img src={q.image} alt={"Full view of piece " + tag(q.id)} />
                </div>
              )}
              {modal === "projects" && (
                <>
                  {list.map((v) => (
                    <button
                      className="choice"
                      key={v.id}
                      onClick={() => {
                        setPid(v.id);
                        setModal("");
                      }}
                    >
                      <FolderOpen />
                      {v.name}
                      <ChevronRight />
                    </button>
                  ))}
                  <button
                    className="btn primary"
                    onClick={() => setModal("new")}
                  >
                    <Plus /> New project
                  </button>
                </>
              )}
              {modal === "new" && (
                <form
                  onSubmit={async (e) => {
                    e.preventDefault();
                    const data = new FormData(e.currentTarget);
                    setCreateError("");
                    setBusy(true);
                    try {
                      const d = await api("", { method: "POST", body: data });
                      await projects();
                      setPid(d.id);
                      setModal("");
                    } catch (e) {
                      setCreateError((e as Error).message);
                    } finally {
                      setBusy(false);
                    }
                  }}
                >
                  <label>
                    Project name
                    <input name="name" required maxLength={100} />
                  </label>
                  <label>
                    Reference artwork
                    <input type="file" name="file" accept="image/*" required />
                  </label>
                  {[
                    ["count", "Piece count", 1000],
                    ["width", "Width (cm)", 68],
                    ["height", "Height (cm)", 48],
                  ].map(([key, label, n]) => (
                    <label key={key}>
                      {label}
                      <input
                        type="number"
                        name={String(key)}
                        defaultValue={n}
                        min={key === "count" ? 1 : ".1"}
                        max={key === "count" ? 10000 : undefined}
                        step={key === "count" ? "1" : ".1"}
                        required
                      />
                    </label>
                  ))}
                  {busy && <div className="processing-progress" role="status">
                    <span>Processing reference artwork</span>
                    <progress aria-label="Reference artwork processing" />
                  </div>}
                  {createError && <p className="alert" role="alert">{createError}</p>}
                  <button disabled={busy} className="btn primary">
                    Create project
                  </button>
                </form>
              )}
              {modal === "add" && (
                <>
                  <p>
                    Photograph up to 50 separated pieces on a plain, contrasting
                    background.
                  </p>
                  <button
                    className="choice"
                    onClick={() => {
                      setModal("");
                      upload.current?.click();
                    }}
                  >
                    <Upload /> Upload photograph <ChevronRight />
                  </button>
                  <button
                    className="choice"
                    onClick={() => {
                      setModal("");
                      camera.current?.click();
                    }}
                  >
                    <Camera /> Use camera <ChevronRight />
                  </button>
                </>
              )}
              {modal === "settings" && p && (
                <>
                  <button
                    className="choice"
                    disabled={blocked || !!p.pieces.length || !!p.board}
                    onClick={() => setModal("corners")}
                  >
                    <ScanLine /> Adjust reference corners
                  </button>
                  <small>Adjust corners before adding pieces or a board.</small>
                  <button
                    className="choice"
                    disabled={blocked}
                    onClick={() => {
                      setModal("");
                      board.current?.click();
                    }}
                  >
                    <GalleryHorizontalEnd /> Align board photograph
                  </button>
                  <button
                    className="choice"
                    disabled={blocked || !p.photos.length}
                    onClick={() => setModal("mask")}
                  >
                    <PanelRight /> Correct segmentation
                  </button>
                </>
              )}
              {modal === "corners" && p && (
                <CornerEditor
                  p={p}
                  save={(points) => {
                    setModal("");
                    act(() =>
                      api("/" + pid + "/corners", {
                        method: "PUT",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({ points }),
                      }),
                    );
                  }}
                />
              )}
              {modal === "mask" && p && (
                <MaskEditor
                  p={p}
                  save={(file, photo) => {
                    setModal("");
                    const data = new FormData();
                    data.append("file", file);
                    act(() =>
                      api("/" + pid + "/photos/" + photo + "/mask", {
                        method: "PUT",
                        body: data,
                      }),
                    );
                  }}
                />
              )}
            </div>
          </section>
        </div>
      )}
    </>
  );
}
type CropBox = { x: number; y: number; width: number; height: number };

async function cropSourceImage(url: string, box: CropBox) {
  const response = await fetch(url);
  if (!response.ok) throw Error("Could not load the source image.");
  const bitmap = await createImageBitmap(await response.blob());
  const canvas = document.createElement("canvas");
  canvas.width = box.width;
  canvas.height = box.height;
  try {
    const context = canvas.getContext("2d");
    if (!context) throw Error("Could not open the crop preview.");
    context.drawImage(bitmap, box.x, box.y, box.width, box.height, 0, 0, box.width, box.height);
  } finally {
    bitmap.close();
  }
  return new Promise<Blob>((resolve, reject) => {
    canvas.toBlob(blob => {
      if (blob) resolve(blob);
      else reject(Error("Could not save the cropped image."));
    }, "image/png");
  });
}

function InputCanvas({ project, piece, blocked, method, onMethodChange, onSegment, onMatch, onCrop, onUpload, onCamera, onSelect }: {
  project: Project; piece?: Piece; blocked: boolean; onUpload: () => void; onSelect: (value: Piece) => void;
  method: string; onMethodChange: (value: string) => void; onMatch: () => void;
  onSegment: (expectedCount: string) => void; onCamera: () => void;
  onCrop: (photo: Project["photos"][number], box: CropBox) => void;
}) {
  const [highlight, showHighlight] = useState(true);
  const [size, setSize] = useState({url: "", width: 1, height: 1});
  const [cropping, setCropping] = useState(false);
  const [cropBox, setCropBox] = useState<CropBox>();
  const cropStart = useRef<{ x: number; y: number; pointerId: number } | null>(null);
  const masks = useRef(new Map<string, ImageData>());
  const photo = project.photos.find(item => item.id === piece?.photo) ?? project.photos[0];
  const [expectedCount, setExpectedCount] = useState(String(photo?.expected_count ?? ""));
  const count = Number(expectedCount);
  const invalidCount = method === "opencv" && expectedCount !== "" &&
    (!Number.isInteger(count) || count < 1 || count > 50);
  const showPhoto = !!photo;
  const url = photo?.image ?? "";
  const segments = project.pieces.filter(item => item.photo === photo?.id);
  const imageList = JSON.stringify(showPhoto ? segments.map(v => v.image) : []);
  function cropPoint(event: React.PointerEvent<SVGSVGElement>) {
    const matrix = event.currentTarget.getScreenCTM();
    if (!matrix) return;
    const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix.inverse());
    return {
      x: Math.round(Math.min(size.width, Math.max(0, point.x))),
      y: Math.round(Math.min(size.height, Math.max(0, point.y))),
    };
  }
  function resizeCrop(event: React.PointerEvent<SVGSVGElement>) {
    const start = cropStart.current;
    if (start?.pointerId !== event.pointerId) return;
    const point = cropPoint(event);
    if (!point) return;
    setCropBox({
      x: Math.min(start.x, point.x), y: Math.min(start.y, point.y),
      width: Math.abs(start.x - point.x), height: Math.abs(start.y - point.y),
    });
  }
  useEffect(() => {
    let active = true;
    const cache = masks.current;
    const urls: string[] = JSON.parse(imageList);
    for (const key of cache.keys()) if (!urls.includes(key)) cache.delete(key);
    for (const key of urls) {
      if (cache.has(key)) continue;
      const img = new Image();
      img.onload = () => {
        if (!active) return;
        const canvas = document.createElement("canvas");
        canvas.width = img.naturalWidth; canvas.height = img.naturalHeight;
        const ctx = canvas.getContext("2d")!;
        ctx.drawImage(img, 0, 0);
        cache.set(key, ctx.getImageData(0, 0, canvas.width, canvas.height));
      };
      img.src = key;
    }
    return () => { active = false; };
  }, [imageList]);
  return <section className="card input-panel">
    <div className="cardhead"><h2><Picture /> Source Image</h2>
      <div className="source-image-actions">
        {photo && <button className="btn" disabled={blocked || cropping || size.url !== url}
          onClick={() => { setCropBox(undefined); setCropping(true); }}><Crop />Crop source image</button>}
        <button className="btn" disabled={blocked || cropping} onClick={onCamera}><Camera />Take photo</button>
        <button className="btn" disabled={blocked || cropping} onClick={onUpload}><Upload />{photo ? "Replace source image" : "Upload source image"}</button>
      </div>
    </div>
    {cropping && photo ? <div className="canvasbar source-controls">
      <span>Drag around the area to keep.{segments.length > 0 && " Applying the crop clears this photo's segments and matches."}</span>
      <button className="btn" disabled={blocked} onClick={() => setCropping(false)}>Cancel</button>
      <button className="btn primary" disabled={blocked || !cropBox || cropBox.width < 16 || cropBox.height < 16}
        onClick={() => { if (cropBox) onCrop(photo, cropBox); }}>Apply crop</button>
    </div> : <div className="canvasbar source-controls">
      <label>Segmentation <select value={method} disabled={blocked} onChange={event => onMethodChange(event.target.value)}>
        <option value="opencv">OpenCV</option>
        <option value="ideogram">Ideogram 4.6 (local ComfyUI)</option>
      </select></label>
      {method === "opencv" && <label>Expected pieces (optional) <input type="number"
        min={1} max={50} step={1} value={expectedCount} disabled={blocked || !photo}
        aria-invalid={invalidCount} onChange={event => setExpectedCount(event.target.value)} /></label>}
      <button className="btn" disabled={blocked || !photo || invalidCount}
        onClick={() => onSegment(method === "opencv" ? expectedCount : "")}>Segment pieces</button>
      {showPhoto && <button className={"overlay " + (highlight ? "yes" : "")} aria-pressed={highlight} onClick={() => showHighlight(!highlight)}><span/>Segments</button>}
      {photo?.pending_match && <button className="btn primary" disabled={blocked || !segments.length} onClick={onMatch}>Match pieces</button>}
    </div>}
    {!cropping && invalidCount && <p className="source-count-notice" role="status">Enter a whole number from 1 to 50.</p>}
    {!cropping && photo?.expected_count && photo.expected_count !== segments.length &&
      <p className="source-count-notice" role="status">
        Found {segments.length} of {photo.expected_count} expected pieces. Review the segmentation.
      </p>}
    <div className="input-canvas">{photo ? <img key={url} src={url}
      onLoad={e => setSize({url, width:e.currentTarget.naturalWidth,height:e.currentTarget.naturalHeight})}
      alt="Uploaded photograph of loose puzzle pieces" /> : <p className="empty">Upload a photo of loose pieces to analyze.</p>}
      {cropping && size.url === url && <svg className="source-segments source-crop"
        viewBox={`0 0 ${size.width} ${size.height}`} aria-label="Source image crop preview"
        onPointerDown={event => {
          if (blocked || event.button !== 0 || cropStart.current) return;
          const point = cropPoint(event);
          if (!point) return;
          event.currentTarget.setPointerCapture(event.pointerId);
          cropStart.current = { ...point, pointerId: event.pointerId };
          resizeCrop(event);
        }}
        onPointerMove={resizeCrop}
        onPointerUp={event => {
          resizeCrop(event);
          if (cropStart.current?.pointerId === event.pointerId) cropStart.current = null;
        }}
        onLostPointerCapture={event => {
          if (cropStart.current?.pointerId === event.pointerId) cropStart.current = null;
        }}>
        {cropBox && <>
          <path fill="#10181088" fillRule="evenodd"
            d={`M0 0H${size.width}V${size.height}H0Z M${cropBox.x} ${cropBox.y}h${cropBox.width}v${cropBox.height}h-${cropBox.width}Z`}/>
          <rect {...cropBox} fill="none" stroke="white" strokeWidth={2} vectorEffect="non-scaling-stroke"/>
        </>}
      </svg>}
      {!cropping && showPhoto && highlight && size.url === url &&
        <svg className="source-segments" viewBox={`0 0 ${size.width} ${size.height}`} aria-label="Detected piece segments"
          onClick={e => {
            const matrix = e.currentTarget.getScreenCTM();
            if (!matrix) return;
            const point = new DOMPoint(e.clientX, e.clientY).matrixTransform(matrix.inverse());
            for (const item of segments) {
              const mask = masks.current.get(item.image);
              const x = Math.floor(point.x - item.box[0]), y = Math.floor(point.y - item.box[1]);
              if (mask && x >= 0 && y >= 0 && x < mask.width && y < mask.height && mask.data[(y * mask.width + x) * 4 + 3] > 0) {
                onSelect(item); break;
              }
            }
          }}>
          <defs>{["normal", "selected"].map(state =>
            <filter key={state} id={"segment-" + state} x="-20%" y="-20%" width="140%" height="140%">
              <feMorphology in="SourceAlpha" operator="dilate" radius={Math.max(1, size.width / 350)} result="grown"/>
              <feComposite in="grown" in2="SourceAlpha" operator="out" result="edge"/>
              <feFlood floodColor={state === "selected" ? "#ffe347" : "#2ee4c2"} result="color"/>
              <feComposite in="color" in2="edge" operator="in" result="outline"/>
              <feFlood floodColor={state === "selected" ? "#ffe347" : "#2ee4c2"} floodOpacity={state === "selected" ? ".4" : ".2"}/>
              <feComposite in2="SourceAlpha" operator="in"/>
              <feMerge><feMergeNode/><feMergeNode in="outline"/></feMerge>
            </filter>)}</defs>
          {segments.map(item => <image key={item.id} href={item.image} x={item.box[0]} y={item.box[1]} width={item.box[2]} height={item.box[3]}
            filter={"url(#segment-" + (item.id === piece?.id ? "selected" : "normal") + ")"}
            role="button" tabIndex={0} aria-label={"Inspect piece " + tag(item.id)} aria-pressed={item.id === piece?.id}
            onKeyDown={e => {if (e.key === "Enter" || e.key === " ") {e.preventDefault(); onSelect(item);}}}>
            <title>Piece {tag(item.id)}</title></image>)}
        </svg>}
    </div>
  </section>;
}

function ReferenceThumbnail({ project, candidate, selected }: { project: Project; candidate: Match; selected: boolean }) {
  const xs = candidate.contour.map(([x]) => x), ys = candidate.contour.map(([, y]) => y);
  const left = Math.min(...xs), right = Math.max(...xs), top = Math.min(...ys), bottom = Math.max(...ys);
  const height = Math.max(1, bottom - top, (right - left) * 0.75) * 1.35;
  const width = height * 4 / 3;
  const bounds = [(left + right - width) / 2, (top + bottom - height) / 2, width, height];
  const points = candidate.contour.map(pt => pt.join(",")).join(" ");
  return <svg className="reference-thumbnail" viewBox={bounds.join(" ")} role="img" aria-label="Candidate location on reference artwork">
    <image href={project.reference} width={project.size[0]} height={project.size[1]} />
    <polygon points={points} fill="none" stroke="#20362c" strokeWidth={selected ? 5 : 3} vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
    <polygon points={points} fill="none" stroke={selected ? "#ffe347" : "white"} strokeWidth={selected ? 3 : 1.5} vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
  </svg>;
}
function MatchBlend({ project, piece, candidate, placement, outlineWidth }: {
  project: Project;
  piece: Piece;
  candidate: Match;
  placement: Match;
  outlineWidth: number;
}) {
  const [opacity, setOpacity] = useState(50);
  const [difference, setDifference] = useState(false);
  const radius = Math.max(1, Math.hypot(piece.box[2], piece.box[3]) * placement.scale * 0.85);
  return (
    <figure className="match-blend">
      <svg viewBox={`${placement.x-radius} ${placement.y-radius} ${2*radius} ${2*radius}`}
        aria-label={difference ? "Masked color difference" : "Piece blended onto the candidate artwork"}>
        <image href={project.reference} width={project.size[0]} height={project.size[1]} />
        <PieceOverlay piece={piece} match={placement} opacity={difference ? 1 : opacity / 100}
          difference={difference} />
        <polygon
          points={candidate.contour.map(point => point.join(",")).join(" ")}
          transform={`translate(${placement.x-candidate.x} ${placement.y-candidate.y}) rotate(${candidate.angle-placement.angle} ${candidate.x} ${candidate.y})`}
          fill="none" stroke="#ffe347" strokeWidth={outlineWidth} vectorEffect="non-scaling-stroke"
        />
      </svg>
      <figcaption>Candidate overlay</figcaption>
      <div className="blend-controls">
        <label>Piece opacity <input type="range" min="0" max="100" value={opacity}
          disabled={difference} onChange={event => setOpacity(Number(event.target.value))} /> {opacity}%</label>
        <label><input type="checkbox" checked={difference}
          onChange={event => setDifference(event.target.checked)} /> Show differences</label>
      </div>
      {difference && <small>Darker areas inside the outline have closer pixel colors.</small>}
    </figure>
  );
}

function PieceOverlay({ piece, match: m, opacity = 1, difference = false }: {
  piece: Piece; match: Match; opacity?: number; difference?: boolean;
}) {
  // Derive centroid from alpha pixels, matching the backend's transform origin.
  const [center, setCenter] = useState([piece.box[2] / 2, piece.box[3] / 2]);
  useEffect(() => {
    const image = new Image();
    image.onload = () => {
      const cv = document.createElement("canvas");
      cv.width = image.width;
      cv.height = image.height;
      const ctx = cv.getContext("2d")!;
      ctx.drawImage(image, 0, 0);
      const b = ctx.getImageData(0, 0, cv.width, cv.height).data;
      let x = 0,
        y = 0,
        n = 0;
      for (let i = 3; i < b.length; i += 4)
        if (b[i]) {
          const j = (i - 3) / 4;
          x += j % cv.width;
          y += Math.floor(j / cv.width);
          n++;
        }
      if (n) setCenter([x / n, y / n]);
    };
    image.src = piece.image;
  }, [piece.image]);
  return (
    <image
      opacity={opacity}
      style={difference ? { mixBlendMode: "difference" } : undefined}
      href={piece.image}
      width={piece.box[2]}
      height={piece.box[3]}
      transform={`translate(${m.x} ${m.y}) rotate(${-m.angle}) scale(${m.scale}) translate(${-center[0]} ${-center[1]})`}
    />
  );
}
function CornerEditor({
  p,
  save,
}: {
  p: Project;
  save: (points: number[][]) => void;
}) {
  const [pts, set] = useState(p.corners),
    [size, sz] = useState(p.size),
    [selected, S] = useState(0);
  return (
    <>
      <p>
        Select a corner, then click its position on the original photograph.
      </p>
      <div className="ranks">
        {["Top left", "Top right", "Bottom right", "Bottom left"].map(
          (s, i) => (
            <button
              key={s}
              className={i === selected ? "on" : ""}
              onClick={() => S(i)}
            >
              {s}
            </button>
          ),
        )}
      </div>
      <div
        className="editor"
        onClick={(e) => {
          const r = e.currentTarget.getBoundingClientRect();
          set(
            pts.map((pt, i) =>
              i === selected
                ? [
                    ((e.clientX - r.left) * size[0]) / r.width,
                    ((e.clientY - r.top) * size[1]) / r.height,
                  ]
                : pt,
            ),
          );
          S((selected + 1) % 4);
        }}
      >
        <img
          src={p.original}
          onLoad={(e) =>
            sz([e.currentTarget.naturalWidth, e.currentTarget.naturalHeight])
          }
        />
        <svg viewBox={"0 0 " + size.join(" ")}>
          <polygon
            points={pts.map((pt) => pt.join(",")).join(" ")}
            stroke="yellow"
            fill="#ffff0033"
            strokeWidth="4"
          />
        </svg>
      </div>
      <button className="btn primary" onClick={() => save(pts)}>
        Apply crop
      </button>
    </>
  );
}
function MaskEditor({
  p,
  save,
}: {
  p: Project;
  save: (file: Blob, id: string) => void;
}) {
  const [id, I] = useState(p.photos[0].id),
    [add, A] = useState(false),
    [brush, B] = useState(10),
    [ready, R] = useState(false);
  const cv = useRef<HTMLCanvasElement>(null),
    down = useRef(false);
  const photo = p.photos.find((v) => v.id === id)!;
  useEffect(() => {
    let live = true;
    R(false);
    const load = (url: string) =>
      new Promise<HTMLImageElement>((ok, fail) => {
        const im = new Image();
        im.onload = () => ok(im);
        im.onerror = fail;
        im.src = url;
      });
    (async () => {
      const base = await load(photo.image);
      const parts = await Promise.all(
        p.pieces
          .filter((q) => q.photo === id)
          .map(async (q) => ({ q, img: await load(q.image) })),
      );
      if (!live) return;
      const el = cv.current!;
      el.width = base.width;
      el.height = base.height;
      const ctx = el.getContext("2d")!;
      for (const { q, img } of parts) ctx.drawImage(img, q.box[0], q.box[1]);
      ctx.globalCompositeOperation = "source-in";
      ctx.fillStyle = "white";
      ctx.fillRect(0, 0, el.width, el.height);
      ctx.globalCompositeOperation = "source-over";
      R(true);
    })();
    return () => {
      live = false;
    };
  }, [id, photo.image]);
  function paint(e: React.PointerEvent<HTMLCanvasElement>) {
    if (!down.current || !ready) return;
    const el = e.currentTarget,
      r = el.getBoundingClientRect(),
      ctx = el.getContext("2d")!;
    ctx.globalCompositeOperation = add ? "source-over" : "destination-out";
    ctx.fillStyle = "white";
    ctx.beginPath();
    ctx.arc(
      ((e.clientX - r.left) * el.width) / r.width,
      ((e.clientY - r.top) * el.height) / r.height,
      brush,
      0,
      2 * Math.PI,
    );
    ctx.fill();
  }
  return (
    <>
      <p>
        Paint foreground or erase a gap between touching pieces. Applying a mask
        replaces this photo’s placements.
      </p>
      <select value={id} onChange={(e) => I(e.target.value)}>
        {p.photos.map((v, i) => (
          <option value={v.id} key={v.id}>
            Photo {i + 1}
          </option>
        ))}
      </select>
      <div className="editor">
        <img src={photo.image} />
        <canvas
          ref={cv}
          onPointerDown={(e) => {
            down.current = true;
            e.currentTarget.setPointerCapture(e.pointerId);
            paint(e);
          }}
          onPointerMove={paint}
          onPointerUp={() => (down.current = false)}
          onPointerCancel={() => (down.current = false)}
        />
      </div>
      <label>
        Brush radius{" "}
        <input
          type="range"
          min="1"
          max="80"
          value={brush}
          onChange={(e) => B(+e.target.value)}
        />
      </label>
      <div className="ranks">
        <button className={add ? "on" : ""} onClick={() => A(true)}>
          Paint
        </button>
        <button className={!add ? "on" : ""} onClick={() => A(false)}>
          Erase
        </button>
      </div>
      <button
        disabled={!ready}
        className="btn primary"
        onClick={() => {
          const el = cv.current!,
            out = document.createElement("canvas");
          out.width = el.width;
          out.height = el.height;
          const ctx = out.getContext("2d")!;
          ctx.fillStyle = "black";
          ctx.fillRect(0, 0, out.width, out.height);
          ctx.drawImage(el, 0, 0);
          out.toBlob((b) => b && save(b, id));
        }}
      >
        Apply mask and match
      </button>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
