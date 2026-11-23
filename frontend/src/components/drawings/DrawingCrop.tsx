/* eslint-disable @next/next/no-img-element -- plain img so the sheet can be cropped with CSS */
import { cx } from "@/components/ui";
import type { BBox, Sheet } from "@/lib/types";

/** Shows one region of a rendered sheet, centered on a member, with the member outlined.
 *  The crop follows the member's shape, square for a beam drawn up the sheet and wide for one
 *  drawn across, so its labels are shown as large as the panel allows. */
export function DrawingCrop({
  sheet,
  bbox,
  tone,
  padding = 36,
}: {
  sheet: Sheet;
  bbox: BBox;
  tone: "design" | "shop";
  padding?: number;
}) {
  const [x0, top, x1, bottom] = bbox;
  const naturalW = x1 - x0 + 2 * padding;
  const naturalH = bottom - top + 2 * padding;
  const aspect = Math.min(2, Math.max(1, naturalW / naturalH));
  const width = Math.max(naturalW, naturalH * aspect);
  const height = width / aspect;
  const left = (x0 + x1) / 2 - width / 2;
  const regionTop = (top + bottom) / 2 - height / 2;
  const pct = (value: number, of: number) => `${(value / of) * 100}%`;

  return (
    <div
      className="relative w-full overflow-hidden rounded-lg border border-slate-200 bg-white"
      style={{ aspectRatio: aspect }}
    >
      <img
        src={sheet.image}
        alt={`Sheet ${sheet.sheet}`}
        className="absolute max-w-none select-none"
        style={{
          width: pct(sheet.width, width),
          left: pct(-left, width),
          top: pct(-regionTop, height),
        }}
        draggable={false}
      />
      <div
        className={cx(
          "absolute rounded-md ring-2",
          tone === "design" ? "bg-sky-400/10 ring-sky-500" : "bg-rose-400/10 ring-rose-500",
        )}
        style={{
          left: pct(x0 - left - 6, width),
          top: pct(top - regionTop - 6, height),
          width: pct(x1 - x0 + 12, width),
          height: pct(bottom - top + 12, height),
        }}
      />
      <span
        className={cx(
          "absolute top-2 left-2 rounded-md px-2 py-0.5 text-xs font-semibold text-white shadow",
          tone === "design" ? "bg-sky-600" : "bg-rose-600",
        )}
      >
        {sheet.sheet}
      </span>
    </div>
  );
}

/** A whole sheet with a marker on every member an issue points at. */
export function SheetViewer({
  sheet,
  markers,
  activeId,
  onSelect,
}: {
  sheet: Sheet;
  markers: { id: string; bbox: BBox; label: string }[];
  activeId: string | null;
  onSelect: (id: string) => void;
}) {
  const pct = (value: number, of: number) => `${(value / of) * 100}%`;
  return (
    <div
      className="relative w-full overflow-hidden rounded-lg border border-slate-200 bg-white"
      style={{ aspectRatio: sheet.width / sheet.height }}
    >
      <img src={sheet.image} alt={`Sheet ${sheet.sheet}`} className="absolute inset-0 h-full w-full" />
      {markers.map((marker) => {
        const [x0, top, x1, bottom] = marker.bbox;
        return (
          <button
            key={marker.id}
            onClick={() => onSelect(marker.id)}
            title={marker.label}
            className={cx(
              "absolute rounded ring-2 transition",
              marker.id === activeId
                ? "bg-rose-500/25 ring-rose-600"
                : "bg-amber-300/25 ring-amber-500 hover:bg-amber-300/40",
            )}
            style={{
              left: pct(x0 - 8, sheet.width),
              top: pct(top - 8, sheet.height),
              width: pct(x1 - x0 + 16, sheet.width),
              height: pct(bottom - top + 16, sheet.height),
            }}
          />
        );
      })}
    </div>
  );
}
