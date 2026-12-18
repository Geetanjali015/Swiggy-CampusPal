import { useMemo, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Minus, Plus, Sparkles, Star, Tag } from "lucide-react";
import { cx, formatRating, rupees } from "@/lib/format";
import type { MenuItem, Restaurant, Selection, VariantGroup } from "@/lib/types";
import { Modal, Notice, SourceBadge, VegMark } from "@/components/ui";

export function RestaurantCard({ r, to }: { r: Restaurant; to: string }) {
  const closed = r.availability && r.availability !== "OPEN";
  const rating = formatRating(r.rating);
  const place = [r.area, r.distanceKm != null ? `${r.distanceKm.toFixed(1)} km` : null].filter(Boolean).join(" · ");
  return (
    <Link to={to} className="group block rounded-2xl transition duration-200 hover:scale-[0.97] focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-cp-orange">
      <div className="relative aspect-[4/3] overflow-hidden rounded-2xl bg-cp-light shadow-[0_2px_10px_rgba(40,44,63,0.10)]">
        {r.imageUrl ? (
          <img src={r.imageUrl} alt="" loading="lazy" decoding="async" className={cx("h-full w-full object-cover", closed && "grayscale")} />
        ) : (
          <div className="flex h-full items-center justify-center font-display text-4xl font-extrabold text-cp-peach">{r.name[0]}</div>
        )}
        {r.offer && (
          <div className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/85 via-black/40 to-transparent px-3 pb-2.5 pt-10">
            <p className="truncate font-display text-lg font-extrabold uppercase leading-tight tracking-tight text-white">{r.offer}</p>
          </div>
        )}
        <SourceBadge source={r.source} className="absolute left-2.5 top-2.5 shadow-sm" />
        {closed && <span className="badge absolute right-2.5 top-2.5 bg-cp-ink text-white">{r.nextOpenTime ? `Opens ${r.nextOpenTime}` : "Closed"}</span>}
      </div>
      <div className="px-1.5 pt-3">
        <p className="truncate font-display text-lg font-bold leading-snug text-cp-ink">{r.name}</p>
        <div className="mt-0.5 flex items-center gap-1.5 text-[15px] font-semibold text-cp-ink">
          {rating && (
            <span className="inline-flex items-center gap-1">
              <span className="flex h-[18px] w-[18px] items-center justify-center rounded-full bg-veg">
                <Star className="h-2.5 w-2.5 fill-white text-white" />
              </span>
              {rating}
            </span>
          )}
          {rating && r.deliveryTimeRange && <span aria-hidden className="text-cp-muted">•</span>}
          {r.deliveryTimeRange && <span>{r.deliveryTimeRange}</span>}
        </div>
        <p className="mt-0.5 truncate text-[15px] text-cp-muted">{r.cuisines.join(", ")}</p>
        {(place || r.costForTwo) && <p className="truncate text-[15px] text-cp-muted">{[place, r.costForTwo].filter(Boolean).join(" · ")}</p>}
      </div>
    </Link>
  );
}

export function ItemRow({
  item, qty = 0, onAdd, onIncrement, onDecrement, onShare, disabled, disabledReason, busy, note,
}: {
  item: MenuItem;
  /** How many of this dish the current user has in the cart being filled. */
  qty?: number;
  onAdd: () => void;
  onIncrement?: () => void;
  onDecrement?: () => void;
  onShare?: () => void;
  disabled?: boolean;
  disabledReason?: string;
  busy?: boolean;
  /** Small squad indicator under the dish, e.g. who else picked it. */
  note?: ReactNode;
}) {
  const customisable = item.hasVariants || item.hasAddons;
  const rating = formatRating(item.rating);
  // Sharing is offered only once this dish is in the user's cart.
  const canShare = !!onShare && qty > 0 && item.inStock;
  const ctrl = "relative flex h-10 w-[118px] items-center justify-center rounded-xl border border-cp-border bg-cp-white font-display text-base font-extrabold text-cp-orange shadow-[0_4px_12px_rgba(40,44,63,0.12)]";
  return (
    <div className="flex gap-4 border-b border-cp-border py-6 last:border-0 sm:gap-8">
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <VegMark veg={item.isVeg} />
          {item.isBestseller && <span className="text-[13px] font-semibold text-cp-orange">★ Bestseller</span>}
        </div>
        <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1.5">
          <p className="font-display text-lg font-bold leading-snug text-cp-ink">{item.name}</p>
          {canShare && (
            <button
              type="button"
              onClick={onShare}
              className="cp-pop inline-flex items-center gap-1 rounded-full border border-[#ffe0cc] bg-[#fff0e8] px-2.5 py-1 text-xs font-semibold text-cp-orange transition hover:border-cp-orange hover:bg-cp-orange hover:text-cp-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cp-orange active:scale-95"
            >
              <Sparkles className="h-3.5 w-3.5" aria-hidden />
              Share with your squad
              <Sparkles className="h-3.5 w-3.5" aria-hidden />
            </button>
          )}
        </div>
        <p className="text-[15px] font-semibold text-cp-ink">{item.price != null ? rupees(item.price) : "Price on Swiggy"}</p>
        {rating && (
          <p className="mt-1 inline-flex items-center gap-1 text-[13px] font-semibold text-veg">
            <Star className="h-3.5 w-3.5 fill-veg" /> {rating}
          </p>
        )}
        {item.description && <p className="mt-2 line-clamp-2 text-[15px] leading-snug text-cp-muted">{item.description}</p>}
        {note && <div className="mt-2 text-[13px] text-cp-muted">{note}</div>}
      </div>
      <div className="relative flex w-[132px] shrink-0 flex-col items-center sm:w-[156px]">
        {item.imageUrl ? (
          <img src={item.imageUrl} alt="" loading="lazy" decoding="async" className="h-[124px] w-full rounded-2xl object-cover sm:h-[144px]" />
        ) : (
          <div className="h-6 w-full" />
        )}
        <div className={cx("flex flex-col items-center", item.imageUrl ? "-mt-5" : "mt-0")}>
          {!item.inStock ? (
            <span className={cx(ctrl, "text-cp-muted shadow-none")}>Sold out</span>
          ) : qty > 0 && onIncrement && onDecrement ? (
            <div className={cx(ctrl, "justify-between px-1", busy && "opacity-60")} aria-label={`${qty} of ${item.name} in cart`}>
              <button type="button" className="flex h-9 w-9 items-center justify-center rounded-lg hover:bg-cp-cream disabled:opacity-40" onClick={onDecrement} disabled={disabled || busy} aria-label={`Remove one ${item.name}`}>
                <Minus className="h-4 w-4" />
              </button>
              <span className="min-w-6 text-center">{qty}</span>
              <button type="button" className="flex h-9 w-9 items-center justify-center rounded-lg hover:bg-cp-cream disabled:opacity-40" onClick={onIncrement} disabled={disabled || busy} aria-label={`Add one more ${item.name}`}>
                <Plus className="h-4 w-4" />
              </button>
            </div>
          ) : (
            <button
              type="button"
              className={cx(ctrl, "transition hover:bg-cp-orange hover:text-cp-white disabled:cursor-not-allowed disabled:text-cp-muted disabled:shadow-none disabled:hover:bg-cp-white")}
              onClick={onAdd}
              disabled={disabled || busy}
              title={disabledReason}
            >
              ADD
            </button>
          )}
          {customisable && item.inStock && <span className="mt-1.5 text-xs text-cp-muted">Customisable</span>}
        </div>
      </div>
    </div>
  );
}

function isDefault(v: { default: number | boolean | null }) {
  return v.default === true || v.default === 1;
}

function inStock(v: { inStock: number | boolean | null }) {
  return !(v.inStock === 0 || v.inStock === false);
}

export function defaultSelection(item: MenuItem): Selection {
  const cz = item.customizations;
  const groups: VariantGroup[] = cz.format === "variantsV2" ? cz.variantsV2 : cz.format === "variations" ? cz.variations : [];
  return {
    variants: groups
      .map((g) => {
        const v = g.variations.find((x) => isDefault(x) && inStock(x)) || g.variations.find(inStock);
        return v ? { groupId: g.groupId, variationId: String(v.id) } : null;
      })
      .filter(Boolean) as Selection["variants"],
    addons: [],
  };
}

/** Client-side preview of an additive price. The server re-validates and prices every selection. */
export function previewPrice(item: MenuItem, sel: Selection): number | null {
  if (item.price == null) return null;
  const cz = item.customizations;
  const groups = cz.format === "variantsV2" ? cz.variantsV2 : cz.format === "variations" ? cz.variations : [];
  let total = item.price;
  for (const s of sel.variants) {
    const v = groups.find((g) => g.groupId === s.groupId)?.variations.find((x) => String(x.id) === String(s.variationId));
    if (v) total += v.price || 0;
  }
  for (const a of sel.addons) {
    const c = cz.addons.find((g) => g.groupId === a.groupId)?.choices.find((x) => String(x.id) === String(a.choiceId));
    if (c) total += c.price || 0;
  }
  return total;
}

export function describeSelection(sel: Selection | null | undefined): string {
  if (!sel) return "";
  return [...(sel.variants || []).map((v) => v.name), ...(sel.addons || []).map((a) => a.name)].filter(Boolean).join(", ");
}

export function SelectionEditor({ item, value, onChange }: { item: MenuItem; value: Selection; onChange: (s: Selection) => void }) {
  const cz = item.customizations;
  const groups: VariantGroup[] = cz.format === "variantsV2" ? cz.variantsV2 : cz.format === "variations" ? cz.variations : [];
  const picked = (gid: string) => value.variants.find((v) => v.groupId === gid)?.variationId;

  const setVariant = (gid: string, vid: string) =>
    onChange({ ...value, variants: [...value.variants.filter((v) => v.groupId !== gid), { groupId: gid, variationId: vid }] });

  const toggleAddon = (gid: string, cid: string, max: number) => {
    const has = value.addons.some((a) => a.groupId === gid && a.choiceId === cid);
    if (has) return onChange({ ...value, addons: value.addons.filter((a) => !(a.groupId === gid && a.choiceId === cid)) });
    const inGroup = value.addons.filter((a) => a.groupId === gid).length;
    if (max > 0 && inGroup >= max) return;
    onChange({ ...value, addons: [...value.addons, { groupId: gid, choiceId: cid }] });
  };

  const dependsOk = (deps: VariantGroup["variations"][number]["dependsOn"]) =>
    !deps || deps.length === 0 || deps.every((d) => String(picked(d.groupId)) === String(d.variationId));

  return (
    <div className="space-y-5">
      {groups.map((g) => (
        <fieldset key={g.groupId}>
          <legend className="mb-2 text-sm font-bold">
            {g.name} <span className="font-normal text-muted">· choose 1</span>
          </legend>
          <div className="space-y-1.5">
            {g.variations.map((v) => {
              const ok = inStock(v) && dependsOk(v.dependsOn);
              return (
                <label key={v.id} className={cx("flex cursor-pointer items-center gap-3 rounded-xl border px-3 py-2.5 text-sm", String(picked(g.groupId)) === String(v.id) ? "border-brand bg-brand-50" : "border-line", !ok && "cursor-not-allowed opacity-50")}>
                  <input type="radio" className="accent-[#fc8019]" name={`g-${g.groupId}`} disabled={!ok} checked={String(picked(g.groupId)) === String(v.id)} onChange={() => setVariant(g.groupId, String(v.id))} />
                  <span className="flex-1">{v.name}</span>
                  {!inStock(v) && <span className="text-xs text-muted">Out of stock</span>}
                  {v.price ? <span className="text-muted">+{rupees(v.price)}</span> : null}
                </label>
              );
            })}
          </div>
        </fieldset>
      ))}
      {cz.addons.map((g) => {
        const count = value.addons.filter((a) => a.groupId === g.groupId).length;
        return (
          <fieldset key={g.groupId}>
            <legend className="mb-2 text-sm font-bold">
              {g.groupName}{" "}
              <span className="font-normal text-muted">
                · {g.minAddons > 0 ? `min ${g.minAddons}, ` : "optional, "}
                {g.maxAddons > 0 ? `up to ${g.maxAddons}` : "any number"}
              </span>
            </legend>
            <div className="space-y-1.5">
              {g.choices.map((c) => {
                const on = value.addons.some((a) => a.groupId === g.groupId && a.choiceId === String(c.id));
                const full = !on && g.maxAddons > 0 && count >= g.maxAddons;
                return (
                  <label key={c.id} className={cx("flex cursor-pointer items-center gap-3 rounded-xl border px-3 py-2.5 text-sm", on ? "border-brand bg-brand-50" : "border-line", full && "opacity-50")}>
                    <input type="checkbox" className="accent-[#fc8019]" checked={on} disabled={full} onChange={() => toggleAddon(g.groupId, String(c.id), g.maxAddons)} />
                    <span className="flex-1">{c.name}</span>
                    {c.price ? <span className="text-muted">+{rupees(c.price)}</span> : <span className="text-muted">Free</span>}
                  </label>
                );
              })}
            </div>
          </fieldset>
        );
      })}
    </div>
  );
}

export function selectionProblem(item: MenuItem, sel: Selection): string | null {
  const cz = item.customizations;
  const groups = cz.format === "variantsV2" ? cz.variantsV2 : cz.format === "variations" ? cz.variations : [];
  for (const g of groups) if (!sel.variants.some((v) => v.groupId === g.groupId)) return `Choose an option for ${g.name}`;
  for (const g of cz.addons) {
    const n = sel.addons.filter((a) => a.groupId === g.groupId).length;
    if (n < (g.minAddons || 0)) return `Choose at least ${g.minAddons} in ${g.groupName}`;
  }
  return null;
}

export function ItemCustomizer({
  item, open, onClose, onSubmit, busy, submitLabel = "Add item", withQuantity = true, withNote = false,
}: {
  item: MenuItem | null; open: boolean; onClose: () => void; busy?: boolean; submitLabel?: string;
  withQuantity?: boolean; withNote?: boolean;
  onSubmit: (sel: Selection | null, quantity: number, note: string) => void;
}) {
  const [sel, setSel] = useState<Selection>({ variants: [], addons: [] });
  const [qty, setQty] = useState(1);
  const [note, setNote] = useState("");
  const [lastItem, setLastItem] = useState<string | null>(null);
  if (item && lastItem !== item.id) {
    setLastItem(item.id);
    setSel(defaultSelection(item));
    setQty(1);
    setNote("");
  }
  const customizable = !!item && (item.hasVariants || item.hasAddons);
  const unit = useMemo(() => (item ? previewPrice(item, sel) : null), [item, sel]);
  if (!item) return null;
  const problem = customizable ? selectionProblem(item, sel) : null;
  return (
    <Modal open={open} onClose={onClose} title={<span className="flex items-center gap-2"><VegMark veg={item.isVeg} /> {item.name}</span>}>
      {item.description && <p className="mb-4 text-sm text-muted">{item.description}</p>}
      {customizable && !item.customizationsLoaded && (
        <Notice tone="warn" className="mb-4">Customisation details could not be loaded for this item.</Notice>
      )}
      {customizable && <SelectionEditor item={item} value={sel} onChange={setSel} />}
      {withNote && (
        <label className="mt-4 block">
          <span className="label">Note (optional)</span>
          <input className="input" maxLength={200} value={note} onChange={(e) => setNote(e.target.value)} placeholder="e.g. less spicy" />
        </label>
      )}
      <div className="sticky bottom-0 -mx-5 mt-5 flex items-center gap-3 border-t border-line bg-white px-5 pt-4">
        {withQuantity && (
          <div className="flex items-center rounded-xl border border-line">
            <button className="p-2.5" onClick={() => setQty((q) => Math.max(1, q - 1))} aria-label="Decrease"><Minus className="h-4 w-4" /></button>
            <span className="w-6 text-center text-sm font-bold">{qty}</span>
            <button className="p-2.5" onClick={() => setQty((q) => Math.min(20, q + 1))} aria-label="Increase"><Plus className="h-4 w-4" /></button>
          </div>
        )}
        <button className="btn-primary flex-1" disabled={!!problem || busy} onClick={() => onSubmit(customizable ? sel : null, qty, note)} title={problem || undefined}>
          {problem || `${submitLabel}${unit != null ? ` · ${rupees(unit * (withQuantity ? qty : 1))}` : ""}`}
        </button>
      </div>
      {item.source === "swiggy" && (
        <p className="mt-3 flex items-center gap-1 text-xs text-muted"><Tag className="h-3 w-3" /> Final price is confirmed by Swiggy when the cart is synced.</p>
      )}
    </Modal>
  );
}
