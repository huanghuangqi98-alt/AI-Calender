import { createFileRoute } from "@tanstack/react-router";
import { useEffect, useMemo, useState } from "react";
import {
  addMonths,
  addWeeks,
  addYears,
  eachDayOfInterval,
  eachMonthOfInterval,
  endOfMonth,
  endOfWeek,
  endOfYear,
  format,
  isSameDay,
  isSameMonth,
  startOfMonth,
  startOfWeek,
  startOfYear,
} from "date-fns";
import { ChevronLeft, ChevronRight, Plus, X } from "lucide-react";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/")({
  head: () => ({
    meta: [
      { title: "Terra — Warm Calendar" },
      {
        name: "description",
        content:
          "Plan your month in warm ink, stone, cream and coral tones.",
      },
      { property: "og:title", content: "Terra — Warm Calendar" },
      {
        property: "og:description",
        content: "Plan your month in warm ink, stone, cream and coral tones.",
      },
    ],
  }),
  component: Index,
});

type Material = "coral" | "stone" | "ink";

type Event = {
  id: string;
  date: string; // yyyy-MM-dd
  title: string;
  time: string;
  material: Material;
};

const MATERIALS: { key: Material; label: string; dot: string; chip: string }[] = [
  {
    key: "coral",
    label: "Coral",
    dot: "bg-coral",
    chip: "bg-coral text-cream",
  },
  {
    key: "stone",
    label: "Stone",
    dot: "bg-stone",
    chip: "surface-metal",
  },
  {
    key: "ink",
    label: "Ink",
    dot: "bg-ink",
    chip: "surface-wood",
  },
];

type Palette = {
  id: string;
  label: string;
  swatches: string[];
  roles: { ink: string; stone: string; cream: string; coral: string };
};

const PALETTES: Palette[] = [
  {
    id: "terra",
    label: "Terra",
    swatches: ["#524646", "#A8A492", "#FCF2E5", "#EC5B38"],
    roles: { ink: "#524646", stone: "#A8A492", cream: "#FCF2E5", coral: "#EC5B38" },
  },
  {
    id: "sage",
    label: "Sage",
    swatches: ["#8FA28A", "#C7D3C0", "#F7F4ED", "#C8A96B"],
    roles: { ink: "#8FA28A", stone: "#C7D3C0", cream: "#F7F4ED", coral: "#C8A96B" },
  },
  {
    id: "moss",
    label: "Moss",
    swatches: ["#778873", "#A1BC98", "#DCCFC0", "#FDF6ED"],
    roles: { ink: "#778873", stone: "#DCCFC0", cream: "#FDF6ED", coral: "#A1BC98" },
  },
  {
    id: "ember",
    label: "Ember",
    swatches: ["#FFFAF3", "#FFF2DB", "#FFE5BF", "#F62440"],
    roles: { ink: "#F62440", stone: "#FFE5BF", cream: "#FFFAF3", coral: "#F62440" },
  },
];

const PALETTE_VARS = [
  "--ink", "--stone", "--cream", "--coral",
  "--background", "--foreground", "--card", "--card-foreground",
  "--popover", "--popover-foreground", "--primary", "--primary-foreground",
  "--secondary", "--secondary-foreground", "--muted", "--muted-foreground",
  "--accent", "--accent-foreground", "--border", "--input", "--ring",
];

function hexToRgb(h: string): [number, number, number] {
  const n = parseInt(h.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

function mixHex(a: string, b: string, t: number): string {
  const [r1, g1, b1] = hexToRgb(a);
  const [r2, g2, b2] = hexToRgb(b);
  const ch = (c: number) => Math.round(c).toString(16).padStart(2, "0");
  return `#${ch(r1 + (r2 - r1) * t)}${ch(g1 + (g2 - g1) * t)}${ch(b1 + (b2 - b1) * t)}`;
}

function relLuminance(h: string): number {
  const [r0, g0, b0] = hexToRgb(h);
  const lin = (c: number) => {
    const v = c / 255;
    return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
  };
  return 0.2126 * lin(r0) + 0.7152 * lin(g0) + 0.0722 * lin(b0);
}

function applyPalette(p: Palette) {
  const root = document.documentElement;
  if (p.id === "terra") {
    PALETTE_VARS.forEach((v) => root.style.removeProperty(v));
    return;
  }
  const { ink, stone, cream, coral } = p.roles;
  // Sage / moss / ember inks sit in the mid range — darken into a readable
  // foreground while keeping the swatch ink for dots and chips.
  const fg = relLuminance(ink) < 0.18 ? ink : mixHex(ink, "#1f1f1f", 0.6);
  const mutedFg = mixHex(fg, stone, 0.3);
  const primaryFg = relLuminance(coral) > 0.6 ? fg : cream;
  // Ember: push the background to pure white and cards to a clearer tan so
  // the white surfaces read with more contrast.
  const bg = p.id === "ember" ? "#FFFFFF" : cream;
  const cardMix = p.id === "ember" ? 0.6 : 0.3;
  const set = (k: string, v: string) => root.style.setProperty(k, v);
  set("--ink", ink);
  set("--stone", stone);
  set("--cream", cream);
  set("--coral", coral);
  set("--background", bg);
  set("--foreground", fg);
  set("--card", mixHex(bg, stone, cardMix));
  set("--card-foreground", fg);
  set("--popover", bg);
  set("--popover-foreground", fg);
  set("--primary", coral);
  set("--primary-foreground", primaryFg);
  set("--secondary", stone);
  set("--secondary-foreground", fg);
  set("--muted", mixHex(bg, stone, 0.5));
  set("--muted-foreground", mutedFg);
  set("--accent", coral);
  set("--accent-foreground", primaryFg);
  set("--border", mixHex(stone, fg, 0.15));
  set("--input", stone);
  set("--ring", coral);
}

const key = (d: Date) => format(d, "yyyy-MM-dd");

const today = new Date();
const seed: Event[] = [
  {
    id: "1",
    date: key(today),
    title: "Site survey — north façade",
    time: "09:00",
    material: "stone",
  },
  {
    id: "2",
    date: key(today),
    title: "Material samples review",
    time: "14:30",
    material: "coral",
  },
  {
    id: "3",
    date: key(addDays(today, 3)),
    title: "Client walkthrough",
    time: "11:00",
    material: "ink",
  },
  {
    id: "4",
    date: key(addDays(today, 6)),
    title: "Concrete pour, level 2",
    time: "07:15",
    material: "stone",
  },
];

function addDays(d: Date, n: number) {
  const copy = new Date(d);
  copy.setDate(copy.getDate() + n);
  return copy;
}

type ViewMode = "year" | "month" | "week";

const VIEWS: { key: ViewMode; label: string }[] = [
  { key: "year", label: "Year" },
  { key: "month", label: "Month" },
  { key: "week", label: "Week" },
];

const HOUR_H = 48; // px per hour — one slot
const SLOT_MINUTES = 60; // default event length

const minutesOf = (t: string) => {
  const [h, m] = t.split(":").map(Number);
  return (h || 0) * 60 + (m || 0);
};

const chipOf = (m: Material) => MATERIALS.find((x) => x.key === m)?.chip;

function Index() {
  const [view, setView] = useState<ViewMode>("month");
  const [cursor, setCursor] = useState(startOfMonth(today));
  const [selected, setSelected] = useState<Date>(today);
  const [events, setEvents] = useState<Event[]>(seed);
  const [title, setTitle] = useState("");
  const [time, setTime] = useState("09:00");
  const [material, setMaterial] = useState<Material>("coral");
  const [paletteId, setPaletteId] = useState<string>("terra");

  useEffect(() => {
    const saved = localStorage.getItem("terra-palette");
    if (saved && PALETTES.some((p) => p.id === saved)) setPaletteId(saved);
  }, []);

  useEffect(() => {
    const p = PALETTES.find((x) => x.id === paletteId);
    if (p) applyPalette(p);
    localStorage.setItem("terra-palette", paletteId);
  }, [paletteId]);


  const days = useMemo(() => {
    const start = startOfWeek(startOfMonth(cursor), { weekStartsOn: 1 });
    const end = endOfWeek(endOfMonth(cursor), { weekStartsOn: 1 });
    return eachDayOfInterval({ start, end });
  }, [cursor]);

  const weekDays = useMemo(
    () =>
      eachDayOfInterval({
        start: startOfWeek(cursor, { weekStartsOn: 1 }),
        end: endOfWeek(cursor, { weekStartsOn: 1 }),
      }),
    [cursor],
  );

  const months = useMemo(
    () =>
      eachMonthOfInterval({
        start: startOfYear(cursor),
        end: endOfYear(cursor),
      }),
    [cursor],
  );

  const step = (dir: number) => {
    setCursor((c) =>
      view === "year"
        ? addYears(c, dir)
        : view === "week"
          ? addWeeks(c, dir)
          : addMonths(c, dir),
    );
  };

  const rangeLabel =
    view === "year"
      ? format(cursor, "yyyy")
      : view === "week"
        ? `${format(weekDays[0]!, "d MMM")} — ${format(weekDays[6]!, "d MMM yyyy")}`
        : format(cursor, "MMMM yyyy");

  const byDay = useMemo(() => {
    const map = new Map<string, Event[]>();
    for (const e of events) {
      const list = map.get(e.date) ?? [];
      list.push(e);
      map.set(
        e.date,
        list.sort((a, b) => a.time.localeCompare(b.time)),
      );
    }
    return map;
  }, [events]);

  const selectedEvents = byDay.get(key(selected)) ?? [];

  const addEvent = () => {
    if (!title.trim()) return;
    setEvents((prev) => [
      ...prev,
      { id: crypto.randomUUID(), date: key(selected), title: title.trim(), time, material },
    ]);
    setTitle("");
  };

  return (
    <main className="min-h-screen px-4 py-10 sm:px-8 lg:px-12">
      <div className="mx-auto max-w-6xl">
        <header className="flex items-center justify-between border-b-2 border-foreground/80 pb-6">
          <button
            aria-label="Previous"
            onClick={() => step(-1)}
            className="surface-metal flex size-11 items-center justify-center rounded-md transition-transform active:translate-y-px"
          >
            <ChevronLeft className="size-5" />
          </button>
          <h1 className="text-center text-2xl font-semibold uppercase tracking-tight sm:text-3xl">
            {rangeLabel}
          </h1>
          <button
            aria-label="Next"
            onClick={() => step(1)}
            className="surface-metal flex size-11 items-center justify-center rounded-md transition-transform active:translate-y-px"
          >
            <ChevronRight className="size-5" />
          </button>
        </header>

        <div className="mt-6 mr-3 inline-flex rounded-md border-2 border-foreground/80 p-0.5 align-top">
          {VIEWS.map((v, i) => (
            <button
              key={v.key}
              onClick={() => {
                setView(v.key);
                setCursor(
                  v.key === "week"
                    ? startOfWeek(selected, { weekStartsOn: 1 })
                    : v.key === "year"
                      ? startOfYear(selected)
                      : startOfMonth(selected),
                );
              }}
              aria-pressed={view === v.key}
              className={cn(
                "rule-mono px-4 py-1.5 text-[0.65rem] uppercase transition-colors",
                i > 0 && "border-l border-border",
                view === v.key ? "bg-secondary/60" : "hover:bg-secondary/30",
              )}
            >
              {v.label}
            </button>
          ))}
        </div>


        <div className="mt-6 inline-flex rounded-md border-2 border-foreground/80 p-0.5">
          {PALETTES.map((p, i) => (
            <button
              key={p.id}
              onClick={() => setPaletteId(p.id)}
              aria-label={`${p.label} palette`}
              aria-pressed={paletteId === p.id}
              className={cn(
                "flex items-center gap-2 px-3 py-1.5 transition-colors",
                i > 0 && "border-l border-border",
                paletteId === p.id
                  ? "bg-secondary/60"
                  : "hover:bg-secondary/30",
              )}
            >
              <span className="flex overflow-hidden rounded-sm">
                {p.swatches.map((s) => (
                  <span
                    key={s}
                    className="size-3.5"
                    style={{ backgroundColor: s }}
                  />
                ))}
              </span>
              <span className="rule-mono text-[0.65rem] uppercase">{p.label}</span>
            </button>
          ))}
        </div>

        <div className="mt-8 grid gap-8 lg:grid-cols-[1fr_20rem]">

          {/* Grid */}
          {view === "month" && (
            <section className="surface-slab rounded-sm p-1">
              <div className="grid grid-cols-7 border-b border-border">
                {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => (
                  <div
                    key={d}
                    className="rule-mono py-3 text-center text-[0.65rem] uppercase text-muted-foreground"
                  >
                    {d}
                  </div>
                ))}
              </div>
              <div className="grid grid-cols-7 gap-px bg-border">
                {days.map((day) => {
                  const dayEvents = byDay.get(key(day)) ?? [];
                  const outside = !isSameMonth(day, cursor);
                  const isSelected = isSameDay(day, selected);
                  const isToday = isSameDay(day, today);
                  return (
                    <button
                      key={day.toISOString()}
                      onClick={() => setSelected(day)}
                      className={cn(
                        "relative flex h-24 flex-col items-start gap-1 bg-card p-2 text-left transition-colors sm:h-28",
                        outside && "bg-muted/60 text-muted-foreground",
                        isSelected && "bg-secondary/50",
                      )}
                    >
                      <span
                        className={cn(
                          "rule-mono text-sm font-medium",
                          isToday &&
                            "surface-wood -ml-0.5 rounded-sm px-1.5 py-0.5 text-[0.8rem] leading-tight",
                        )}
                      >
                        {format(day, "d")}
                      </span>
                      <div className="flex w-full flex-col gap-1 overflow-hidden">
                        {dayEvents.slice(0, 2).map((e) => (
                          <span
                            key={e.id}
                            className={cn(
                              "truncate rounded-sm px-1.5 py-0.5 text-[0.7rem] font-medium",
                              chipOf(e.material),
                            )}
                          >
                            {e.title}
                          </span>
                        ))}
                        {dayEvents.length > 2 && (
                          <span className="rule-mono text-[0.6rem] text-muted-foreground">
                            +{dayEvents.length - 2}
                          </span>
                        )}
                      </div>
                      {isSelected && (
                        <span className="absolute inset-x-0 bottom-0 h-1 bg-primary" aria-hidden />
                      )}
                    </button>
                  );
                })}
              </div>
            </section>
          )}

          {view === "week" && (
            <section className="surface-slab overflow-hidden rounded-sm">
              {/* Day headers */}
              <div className="grid grid-cols-[3.5rem_repeat(7,1fr)] border-b border-border">
                <div />
                {weekDays.map((day) => (
                  <button
                    key={day.toISOString()}
                    onClick={() => setSelected(day)}
                    className={cn(
                      "border-l border-border px-1 py-2 text-center transition-colors",
                      isSameDay(day, selected) && "bg-secondary/50",
                    )}
                  >
                    <div className="rule-mono text-[0.6rem] uppercase text-muted-foreground">
                      {format(day, "EEE")}
                    </div>
                    <div
                      className={cn(
                        "rule-mono text-sm font-semibold",
                        isSameDay(day, today) && "text-primary",
                      )}
                    >
                      {format(day, "d")}
                    </div>
                  </button>
                ))}
              </div>

              {/* Time slots */}
              <div
                ref={(el) => {
                  if (el && el.scrollTop === 0) el.scrollTop = HOUR_H * 7;
                }}
                className="max-h-[32rem] overflow-y-auto"
              >
                <div className="grid grid-cols-[3.5rem_repeat(7,1fr)]">
                  {/* Hour gutter */}
                  <div>
                    {Array.from({ length: 24 }, (_, h) => (
                      <div
                        key={h}
                        style={{ height: HOUR_H }}
                        className="rule-mono border-b border-border/60 pr-2 pt-0.5 text-right text-[0.6rem] text-muted-foreground"
                      >
                        {String(h).padStart(2, "0")}:00
                      </div>
                    ))}
                  </div>

                  {weekDays.map((day) => {
                    const dayEvents = byDay.get(key(day)) ?? [];
                    return (
                      <div
                        key={day.toISOString()}
                        className={cn(
                          "relative border-l border-border",
                          isSameDay(day, selected) && "bg-secondary/20",
                        )}
                        style={{ height: HOUR_H * 24 }}
                        onClick={() => setSelected(day)}
                      >
                        {Array.from({ length: 24 }, (_, h) => (
                          <div
                            key={h}
                            style={{ height: HOUR_H }}
                            className="border-b border-border/60"
                          />
                        ))}
                        {dayEvents.map((e) => {
                          const start = minutesOf(e.time);
                          return (
                            <div
                              key={e.id}
                              className={cn(
                                "absolute inset-x-0.5 overflow-hidden rounded-sm px-1.5 py-0.5 text-[0.7rem] font-medium",
                                chipOf(e.material),
                              )}
                              style={{
                                top: (start / 60) * HOUR_H,
                                height: (SLOT_MINUTES / 60) * HOUR_H - 2,
                              }}
                            >
                              <div className="rule-mono text-[0.6rem] opacity-80">{e.time}</div>
                              <div className="truncate">{e.title}</div>
                            </div>
                          );
                        })}
                      </div>
                    );
                  })}
                </div>
              </div>
            </section>
          )}

          {view === "year" && (
            <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
              {months.map((m) => {
                const mDays = eachDayOfInterval({
                  start: startOfWeek(startOfMonth(m), { weekStartsOn: 1 }),
                  end: endOfWeek(endOfMonth(m), { weekStartsOn: 1 }),
                });
                return (
                  <div key={m.toISOString()} className="surface-slab rounded-sm p-3">
                    <button
                      onClick={() => {
                        setCursor(startOfMonth(m));
                        setView("month");
                      }}
                      className="rule-mono mb-2 text-[0.7rem] font-semibold uppercase hover:text-primary"
                    >
                      {format(m, "MMMM")}
                    </button>
                    <div className="grid grid-cols-7 gap-y-0.5">
                      {["M", "T", "W", "T", "F", "S", "S"].map((d, i) => (
                        <div
                          key={`${d}${i}`}
                          className="rule-mono text-center text-[0.55rem] uppercase text-muted-foreground"
                        >
                          {d}
                        </div>
                      ))}
                      {mDays.map((day) => {
                        const has = (byDay.get(key(day)) ?? []).length > 0;
                        const outside = !isSameMonth(day, m);
                        return (
                          <button
                            key={day.toISOString()}
                            onClick={() => {
                              setSelected(day);
                              setCursor(startOfMonth(day));
                              setView("month");
                            }}
                            className={cn(
                              "relative mx-auto flex size-5 items-center justify-center rounded-sm text-[0.6rem] transition-colors hover:bg-secondary/50",
                              outside && "text-muted-foreground/60",
                              isSameDay(day, today) && "surface-wood",
                              isSameDay(day, selected) && !isSameDay(day, today) && "bg-secondary/60",
                            )}
                          >
                            {format(day, "d")}
                            {has && !outside && (
                              <span
                                className="absolute bottom-0 size-1 rounded-full bg-primary"
                                aria-hidden
                              />
                            )}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                );
              })}
            </section>
          )}


          {/* Panel */}
          <aside className="flex flex-col gap-6">
            <div className="surface-slab rounded-sm">
              <div className="surface-wood rounded-t-sm px-4 py-3">
                <div className="rule-mono text-[0.65rem] uppercase opacity-80">
                  {format(selected, "EEEE")}
                </div>
                <div className="text-xl font-bold">{format(selected, "d MMMM yyyy")}</div>
              </div>
              <ul className="divide-y divide-border">
                {selectedEvents.length === 0 && (
                  <li className="px-4 py-6 text-sm text-muted-foreground">
                    Nothing scheduled. Lay the first block below.
                  </li>
                )}
                {selectedEvents.map((e) => (
                  <li key={e.id} className="group flex items-center gap-3 px-4 py-3">
                    <span
                      className={cn(
                        "size-2.5 shrink-0 rounded-full",
                        MATERIALS.find((m) => m.key === e.material)?.dot,
                      )}
                      aria-hidden
                    />
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-sm font-semibold">{e.title}</div>
                      <div className="rule-mono text-[0.7rem] text-muted-foreground">{e.time}</div>
                    </div>
                    <button
                      aria-label={`Remove ${e.title}`}
                      onClick={() => setEvents((prev) => prev.filter((x) => x.id !== e.id))}
                      className="text-muted-foreground opacity-0 transition-opacity hover:text-destructive focus-visible:opacity-100 group-hover:opacity-100"
                    >
                      <X className="size-4" />
                    </button>
                  </li>
                ))}
              </ul>
            </div>

            <div className="surface-slab rounded-sm p-4">
              <h2 className="rule-mono text-[0.65rem] uppercase text-muted-foreground">
                New entry
              </h2>
              <input
                value={title}
                onChange={(ev) => setTitle(ev.target.value)}
                onKeyDown={(ev) => ev.key === "Enter" && addEvent()}
                placeholder="Pour, review, survey…"
                className="mt-3 w-full border-b-2 border-border bg-transparent py-2 text-sm outline-none placeholder:text-muted-foreground focus:border-primary"
              />
              <div className="mt-4 flex items-center gap-3">
                <input
                  type="time"
                  value={time}
                  onChange={(ev) => setTime(ev.target.value)}
                  className="rule-mono border border-border bg-background px-2 py-1.5 text-xs outline-none focus:border-primary"
                />
                <div className="flex gap-1.5">
                  {MATERIALS.map((m) => (
                    <button
                      key={m.key}
                      onClick={() => setMaterial(m.key)}
                      aria-label={m.label}
                      className={cn(
                        "size-7 rounded-sm border-2 border-transparent transition-transform",
                        m.chip,
                        material === m.key && "scale-110 border-foreground",
                      )}
                    />
                  ))}
                </div>
              </div>
              <button
                onClick={addEvent}
                className="mt-5 flex w-full items-center justify-center gap-2 rounded-sm bg-primary px-4 py-2.5 text-sm font-semibold uppercase tracking-wide text-primary-foreground transition-transform active:translate-y-px"
              >
                <Plus className="size-4" /> Add to {format(selected, "d MMM")}
              </button>
            </div>
          </aside>
        </div>
      </div>
    </main>
  );
}
